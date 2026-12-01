"""Registration endpoints. HODs upload for their own department; ADMIN for any."""

from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_session
from app.models import RegistrationUpload, Role, UploadStatus, User
from app.modules.auth.deps import require_perm
from app.modules.auth.permissions import Perm
from app.modules.registration import catalog, catalog_service, parsing, service, tasks

router = APIRouter(tags=["registration"])


def _resolve_department(user: User, department: str | None) -> str:
    if user.role == Role.ADMIN:
        # ADMIN may upload for one department, or for ALL departments (cross-department electives)
        return department or parsing.ALL_DEPARTMENTS
    if not user.is_hod or not user.department:
        raise HTTPException(403, "Only HODs can upload registration data")
    if department and department != user.department:
        raise HTTPException(403, "HODs can upload only for their own department")
    return user.department


def _owned(session: Session, user: User, upload_id: int) -> RegistrationUpload:
    up = session.get(RegistrationUpload, upload_id)
    if up is None or up.institution_id != user.institution_id:
        raise HTTPException(404, "Upload not found")
    if user.role != Role.ADMIN and up.department != user.department:
        raise HTTPException(403, "Not your department's upload")
    return up


def _summary(up: RegistrationUpload) -> dict[str, Any]:
    return {
        "id": up.id,
        "department": up.department,
        "academic_year": up.academic_year,
        "filename": up.filename,
        "status": up.status.value,
        "total_rows": up.total_rows,
        "valid_rows": up.valid_rows,
        "error_rows": up.error_rows,
        "warning_rows": up.warning_rows,
        "warnings_confirmed_by": up.warnings_confirmed_by,
        "file_error": up.file_error,
    }


@router.get("/registration/template.csv")
def template(user: User = Depends(require_perm(Perm.REGISTRATION_UPLOAD))) -> Response:
    return Response(
        parsing.TEMPLATE_CSV,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=registration_template.csv"},
    )


@router.post("/registration/uploads", status_code=201)
async def upload(
    response: Response,
    file: UploadFile = File(...),
    academic_year: str = Form(...),
    department: str | None = Form(None),
    user: User = Depends(require_perm(Perm.REGISTRATION_UPLOAD)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    dept = _resolve_department(user, department)
    data = await file.read()
    if not data:
        raise HTTPException(422, "Empty file")
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, "File too large")
    name = file.filename or "upload.csv"
    if not name.lower().endswith((".csv", ".pdf")):
        raise HTTPException(422, "Only .csv or .pdf files are accepted")
    up, duplicate = service.create_upload(session, user, dept, academic_year, name, data)
    if duplicate:
        response.status_code = 200
        return {**_summary(up), "duplicate": True}
    if len(data) > settings.registration_async_bytes:
        tasks.enqueue(up.id)
        response.status_code = 202
        return {**_summary(up), "duplicate": False}
    up = service.process_upload(session, up.id, data)
    return {**_summary(up), "duplicate": False}


@router.get("/registration/uploads/{upload_id}")
def preview(
    upload_id: int,
    page: int = Query(1, ge=1),
    size: int = Query(100, ge=1, le=500),
    errors_only: bool = False,
    warnings_only: bool = False,
    user: User = Depends(require_perm(Perm.REGISTRATION_UPLOAD)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    up = _owned(session, user, upload_id)
    rows = up.rows or []
    if errors_only:
        rows = [r for r in rows if r["errors"]]
    elif warnings_only:
        rows = [r for r in rows if r["warnings"]]

    # Extract accuracy metadata
    accuracy_metadata = up.accuracy_metadata or {}
    overall_accuracy = accuracy_metadata.get("overall_accuracy")
    per_entry_accuracy = accuracy_metadata.get("per_entry_accuracy", [])

    # Add per-entry accuracy to rows for display
    rows_with_accuracy = []
    for i, r in enumerate(rows):
        r_copy = dict(r)
        if i < len(per_entry_accuracy):
            r_copy["accuracy_display"] = per_entry_accuracy[i]
            r_copy["accuracy_alert"] = per_entry_accuracy[i] < 0.70
        rows_with_accuracy.append(r_copy)

    return {
        **_summary(up),
        "page": page,
        "size": size,
        "rows_total": len(rows),
        "overall_accuracy": overall_accuracy,
        "accuracy_per_entry": per_entry_accuracy,
        "rows": rows_with_accuracy[(page - 1) * size : page * size],
    }


@router.post("/registration/uploads/{upload_id}/confirm")
def confirm(
    upload_id: int,
    allow_partial: bool = False,
    confirm_warnings: bool = False,
    user: User = Depends(require_perm(Perm.REGISTRATION_UPLOAD)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    up = _owned(session, user, upload_id)

    # Check for accuracy alerts if not confirmed
    if not confirm_warnings and up.rows:
        flagged = [r for r in up.rows if r.get("accuracy_alert", False) and not r["errors"]]
        if flagged:
            raise HTTPException(
                409,
                f"{len(flagged)} row(s) have accuracy < 70%. Review them and confirm with confirm_warnings=true.",
            )

    try:
        return service.confirm_upload(session, user, up, allow_partial, confirm_warnings)
    except PermissionError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        status = 409 if up.status in (UploadStatus.PROCESSING, UploadStatus.FAILED) else 400
        raise HTTPException(status, str(exc)) from exc


@router.get("/admin/registration/status")
def status(
    academic_year: str,
    user: User = Depends(require_perm(Perm.REGISTRATION_STATUS)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    return {
        "academic_year": academic_year,
        "departments": service.department_status(session, user.institution_id, academic_year),
    }


class ManualRow(BaseModel):
    usn: str
    course_code: str
    semester: str
    registration_type: str = ""


class ManualIn(BaseModel):
    academic_year: str
    rows: list[ManualRow] = Field(min_length=1, max_length=5000)
    allow_partial: bool = False
    confirm_warnings: bool = False


@router.post("/admin/registrations")
def admin_add(
    body: ManualIn,
    response: Response,
    user: User = Depends(require_perm(Perm.REGISTRATION_MANAGE)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """ADMIN-only: add registrations directly (e.g. cross-department electives). Same validation as uploads."""
    result = service.admin_add_registrations(
        session,
        user,
        body.academic_year,
        [r.model_dump() for r in body.rows],
        body.allow_partial,
        body.confirm_warnings,
    )
    if not result["saved"]:
        response.status_code = 422 if result["reason"] == "invalid_rows" else 409
    return result


@router.get("/admin/registration/uploads")
def admin_uploads(
    academic_year: str | None = None,
    with_warnings: bool = False,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    user: User = Depends(require_perm(Perm.REGISTRATION_STATUS)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    return service.list_uploads(
        session, user.institution_id, academic_year, with_warnings, page, size
    )


@router.get("/admin/courses/template")
def course_catalog_template(user: User = Depends(require_perm(Perm.STUDENTS_IMPORT))) -> Response:
    return Response(
        catalog.TEMPLATE,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="course-catalog-template.csv"'},
    )


@router.post("/admin/courses/import")
async def import_course_catalog(
    file: UploadFile = File(...),
    user: User = Depends(require_perm(Perm.STUDENTS_IMPORT)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Import the course catalog CSV. Any row error rejects the whole file (422, row and column named)."""
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(422, "Upload a .csv file")
    data = await file.read()
    if not data or len(data) > settings.max_upload_bytes:
        raise HTTPException(413, "Empty or too-large file")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(422, "The file must be UTF-8 text (save it as CSV UTF-8)") from exc
    parsed = catalog.parse_catalog_csv(text)
    if parsed.errors:
        raise HTTPException(422, catalog.summarize(parsed.errors))
    counts = catalog_service.import_courses(session, user, parsed.rows)
    session.commit()
    return {"status": "IMPORTED", **counts}
