"""Admin: upload the student list (CSV with an srn column)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.identity import normalize
from app.core.security import hash_password
from app.models import Role, User
from app.modules.audit import service as audit
from app.modules.auth.deps import require_perm
from app.modules.auth.permissions import Perm
from app.modules.students import csv_import, service
from app.modules.students.accounts import generate_password

router = APIRouter(prefix="/admin/students", tags=["students"])
Admin = Depends(require_perm(Perm.STUDENTS_IMPORT))
MAX_BYTES = 2 * 1024 * 1024


@router.post("/import")
async def import_students(
    file: UploadFile = File(...),
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(422, "Upload a .csv file")
    data = await file.read()
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(422, "Empty or too-large file")
    parsed = csv_import.parse_students_csv(data.decode("utf-8-sig"))
    if parsed.errors:
        raise HTTPException(422, csv_import.summarize(parsed.errors))
    try:
        counts = service.import_rows(session, user.institution_id, parsed.rows)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    audit.record(
        session,
        user,
        "students.import",
        "student_list",
        None,
        {"total": counts["total"], "accounts_created": counts["accounts_created"]},
    )
    session.commit()
    return {"status": "IMPORTED", **counts}


@router.post("/{srn}/reset-password")
def reset_password(
    srn: str,
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Give a student a new random password. Shown once; only its hash is stored."""
    ident = normalize(srn)
    account = session.scalar(
        select(User).where(
            User.institution_id == user.institution_id,
            User.role == Role.STUDENT,
            or_(User.srn == ident, User.usn == ident),
        )
    )
    if account is None:
        raise HTTPException(404, "No student account for that SRN")
    password = generate_password()
    account.password_hash = hash_password(password)
    account.failed_logins = 0
    account.locked_until = None
    audit.record(
        session, user, "student.password.reset", f"user:{account.id}", None, {"srn": ident}
    )
    session.commit()
    return {
        "srn": ident,
        "password": password,
        "note": "Shown once. Give it to the student and do not store it.",
    }
