"""Registration upload workflow: create upload -> parse/validate (preview) -> confirm (idempotent bulk save)."""

import hashlib
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.core.storage import get_storage
from app.models import (
    Course,
    CourseRegistration,
    RegistrationUpload,
    Role,
    Student,
    UploadStatus,
    User,
)
from app.modules.audit import service as audit
from app.modules.registration import parsing


def create_upload(
    session: Session, user: User, department: str, academic_year: str, filename: str, data: bytes
) -> tuple[RegistrationUpload, bool]:
    """Store file and create the upload row. Returns (upload, is_duplicate).

    Identical file (same department + year + content hash) returns the existing upload: idempotent.
    """
    digest = hashlib.sha256(data).hexdigest()
    existing = session.scalar(
        select(RegistrationUpload).where(
            RegistrationUpload.institution_id == user.institution_id,
            RegistrationUpload.department == department,
            RegistrationUpload.academic_year == academic_year,
            RegistrationUpload.file_hash == digest,
        )
    )
    if existing is not None:
        return existing, True
    key = f"registration/{user.institution_id}/{digest}{'.pdf' if filename.lower().endswith('.pdf') else '.csv'}"
    get_storage().save(key, data)
    up = RegistrationUpload(
        institution_id=user.institution_id,
        department=department,
        academic_year=academic_year,
        uploaded_by=user.id,
        filename=filename,
        file_hash=digest,
        storage_key=key,
        status=UploadStatus.PROCESSING,
    )
    session.add(up)
    session.flush()
    audit.record(
        session,
        user,
        "registration.upload",
        f"registration_upload:{up.id}",
        None,
        {"department": department, "filename": filename, "academic_year": academic_year},
    )
    session.commit()
    return up, False


def process_upload(
    session: Session, upload_id: int, data: bytes | None = None
) -> RegistrationUpload:
    """Parse + validate the stored file. Safe to retry (recomputes the preview). Runs inline or in a worker."""
    up = session.get(RegistrationUpload, upload_id)
    if up is None:
        raise ValueError(f"upload {upload_id} not found")
    if up.status == UploadStatus.SAVED:
        return up
    blob = data if data is not None else get_storage().load(up.storage_key)
    try:
        raw = (
            parsing.parse_pdf(blob) if up.storage_key.endswith(".pdf") else parsing.parse_csv(blob)
        )
    except parsing.FileError as exc:
        up.status, up.file_error = UploadStatus.FAILED, str(exc)
        session.commit()
        return up
    students: dict[str, tuple[str, int]] = {
        usn: (dept, sem)
        for usn, dept, sem in session.execute(
            select(Student.usn, Student.department, Student.semester).where(
                Student.institution_id == up.institution_id
            )
        ).all()
    }
    courses = dict(
        session.execute(
            select(Course.course_code, Course.name).where(
                Course.institution_id == up.institution_id
            )
        ).all()
    )
    rows = parsing.validate_rows(raw, up.department, students, courses)
    # rows whose academic_year differs from the cycle selected for the upload are errors too
    rows = parsing.apply_selected_year(rows, up.academic_year)
    up.rows = rows
    up.total_rows = len(rows)
    up.error_rows = sum(1 for r in rows if r["errors"])
    up.warning_rows = sum(1 for r in rows if r["warnings"] and not r["errors"])
    up.valid_rows = up.total_rows - up.error_rows

    # Compute accuracy metadata
    per_entry_accuracy = [float(r.get("accuracy", 0.5)) for r in rows if not r["errors"]]
    overall_accuracy = (
        (sum(per_entry_accuracy) / len(per_entry_accuracy)) if per_entry_accuracy else 0.0
    )
    up.accuracy_metadata = {
        "per_entry_accuracy": [round(acc, 3) for acc in per_entry_accuracy],
        "overall_accuracy": round(overall_accuracy, 3),
    }

    up.status, up.file_error = UploadStatus.PREVIEW, None
    session.commit()
    return up


def _save_rows(
    session: Session, inst: int, year: str, good: list[dict[str, Any]], source: str, user: User
) -> tuple[int, int]:
    """Bulk-insert rows whose (usn, course_code) is not yet registered for `year`. Returns (inserted, existing)."""
    usns = {r["usn"] for r in good}
    existing = (
        set(
            session.execute(
                select(CourseRegistration.usn, CourseRegistration.course_code).where(
                    CourseRegistration.institution_id == inst,
                    CourseRegistration.academic_year == year,
                    CourseRegistration.usn.in_(usns),
                )
            ).all()
        )
        if usns
        else set()
    )
    new = [
        {
            "institution_id": inst,
            "usn": r["usn"],
            "course_code": r["course_code"],
            "semester": int(r["semester"]),
            "academic_year": year,
            "registration_type": r["registration_type"],
            "semester_mismatch": bool(r["semester_mismatch"]),
            "status": "APPROVED",
            "source": source,
            "requested_by": user.id,
        }
        for r in good
        if (r["usn"], r["course_code"]) not in existing
    ]
    if new:
        session.execute(insert(CourseRegistration), new)
    return len(new), len(good) - len(new)


def confirm_upload(
    session: Session,
    user: User,
    up: RegistrationUpload,
    allow_partial: bool,
    confirm_warnings: bool = False,
) -> dict[str, Any]:
    """Save valid rows with one bulk insert, skipping rows that already exist. Idempotent.

    Rows with warnings (e.g. semester mismatch on a REGULAR row) need confirm_warnings=true from the
    confirming user (the HOD for HOD uploads); who confirmed and when is stored on the upload.
    """
    if up.status == UploadStatus.SAVED:
        return {
            "status": "SAVED",
            "inserted": 0,
            "already_present": up.saved_rows or 0,
            "skipped_invalid": up.error_rows,
        }
    if up.status != UploadStatus.PREVIEW:
        raise ValueError(f"upload is {up.status.value}, not ready to confirm")
    if up.error_rows and not allow_partial:
        raise PermissionError(
            "Upload has invalid rows; fix the file or confirm with allow_partial=true"
        )
    if up.warning_rows and not confirm_warnings:
        raise PermissionError(
            f"{up.warning_rows} row(s) have warnings (semester mismatch). Review them and confirm "
            "with confirm_warnings=true, or mark those rows BACKLOG/REPEAT."
        )
    good = [r for r in (up.rows or []) if not r["errors"]]
    source = "ADMIN_UPLOAD" if user.role == Role.ADMIN else "HOD_UPLOAD"
    inserted, present = _save_rows(session, up.institution_id, up.academic_year, good, source, user)
    up.status = UploadStatus.SAVED
    up.saved_rows = len(good)
    if up.warning_rows:
        up.warnings_confirmed_by, up.warnings_confirmed_at = user.id, datetime.now(UTC)
    audit.record(
        session,
        user,
        "registration.confirm",
        f"registration_upload:{up.id}",
        None,
        {
            "inserted": inserted,
            "already_present": present,
            "skipped_invalid": up.error_rows,
            "warnings_confirmed": up.warning_rows,
        },
    )
    session.commit()
    return {
        "status": "SAVED",
        "inserted": inserted,
        "already_present": present,
        "skipped_invalid": up.error_rows,
    }


def admin_add_registrations(
    session: Session,
    user: User,
    academic_year: str,
    rows: list[dict[str, str]],
    allow_partial: bool,
    confirm_warnings: bool,
) -> dict[str, Any]:
    """ADMIN-only manual / cross-department registration (no preview step). Same validation as uploads."""
    students: dict[str, tuple[str, int]] = {
        usn: (dept, sem)
        for usn, dept, sem in session.execute(
            select(Student.usn, Student.department, Student.semester).where(
                Student.institution_id == user.institution_id
            )
        ).all()
    }
    courses = dict(
        session.execute(
            select(Course.course_code, Course.name).where(
                Course.institution_id == user.institution_id
            )
        ).all()
    )
    raw = [{**r, "academic_year": academic_year} for r in rows]
    checked = parsing.validate_rows(raw, parsing.ALL_DEPARTMENTS, students, courses)
    errors = [r for r in checked if r["errors"]]
    warned = [r for r in checked if r["warnings"] and not r["errors"]]
    if errors and not allow_partial:
        return {"saved": False, "reason": "invalid_rows", "errors": errors}
    if warned and not confirm_warnings:
        return {"saved": False, "reason": "needs_confirmation", "warnings": warned}
    good = [r for r in checked if not r["errors"]]
    inserted, present = _save_rows(
        session, user.institution_id, academic_year, good, "ADMIN_MANUAL", user
    )
    audit.record(
        session,
        user,
        "registration.admin_add",
        f"registrations:{academic_year}",
        None,
        {"inserted": inserted, "already_present": present, "skipped_invalid": len(errors)},
    )
    session.commit()
    return {
        "saved": True,
        "inserted": inserted,
        "already_present": present,
        "skipped_invalid": len(errors),
        "errors": errors,
    }


def list_uploads(
    session: Session,
    institution_id: int,
    academic_year: str | None,
    with_warnings: bool,
    page: int,
    size: int,
) -> dict[str, Any]:
    """Admin view of uploads (counts + who confirmed semester-mismatch warnings)."""
    q = select(RegistrationUpload).where(RegistrationUpload.institution_id == institution_id)
    if academic_year:
        q = q.where(RegistrationUpload.academic_year == academic_year)
    if with_warnings:
        q = q.where(RegistrationUpload.warning_rows > 0)
    total = session.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = session.scalars(
        q.order_by(RegistrationUpload.id.desc()).offset((page - 1) * size).limit(size)
    )
    return {
        "total": total,
        "page": page,
        "size": size,
        "items": [
            {
                "id": u.id,
                "department": u.department,
                "academic_year": u.academic_year,
                "filename": u.filename,
                "status": u.status.value,
                "total_rows": u.total_rows,
                "error_rows": u.error_rows,
                "warning_rows": u.warning_rows,
                "warnings_confirmed_by": u.warnings_confirmed_by,
                "warnings_confirmed_at": u.warnings_confirmed_at.isoformat()
                if u.warnings_confirmed_at
                else None,
                "uploaded_by": u.uploaded_by,
            }
            for u in rows
        ],
    }


def department_status(
    session: Session, institution_id: int, academic_year: str,
    sem_filter: list[int] | None = None,
) -> list[dict[str, Any]]:
    """Per-department registration status for an academic year (2 grouped queries, no N+1).

    When sem_filter is provided (e.g. [1,3,5,7] for ODD, [2,4,6,8] for EVEN), only registrations
    for those semesters are counted, so a fresh cycle sees only its own data.
    """
    totals = dict(
        session.execute(
            select(Student.department, func.count())
            .where(Student.institution_id == institution_id)
            .group_by(Student.department)
        ).all()
    )
    reg_q = (
        select(Student.department, func.count(func.distinct(CourseRegistration.usn)))
        .join(CourseRegistration, CourseRegistration.usn == Student.usn)
        .where(
            Student.institution_id == institution_id,
            CourseRegistration.academic_year == academic_year,
            CourseRegistration.status == "APPROVED",
        )
    )
    if sem_filter:
        reg_q = reg_q.where(CourseRegistration.semester.in_(sem_filter))
    registered = dict(session.execute(reg_q.group_by(Student.department)).all())
    last = dict(
        session.execute(
            select(RegistrationUpload.department, func.max(RegistrationUpload.updated_at))
            .where(
                RegistrationUpload.institution_id == institution_id,
                RegistrationUpload.academic_year == academic_year,
                RegistrationUpload.status == UploadStatus.SAVED,
            )
            .group_by(RegistrationUpload.department)
        ).all()
    )
    out = []
    for dept in sorted(totals):
        reg, tot = registered.get(dept, 0), totals[dept]
        out.append(
            {
                "department": dept,
                "students": tot,
                "students_registered": reg,
                "status": "COMPLETE" if reg >= tot else "PARTIAL" if reg else "NOT_STARTED",
                "last_saved_at": last[dept].isoformat() if dept in last else None,
            }
        )
    return out
