"""Admin: upload the faculty list (CSV) and download a template."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.security import hash_password
from app.modules.audit import service as audit
from app.modules.auth.deps import require_perm
from app.modules.auth.permissions import Perm
from app.models import Role, User
from app.modules.faculty import csv_import

router = APIRouter(prefix="/admin/faculty", tags=["faculty"])
Admin = Depends(require_perm(Perm.FACULTY_IMPORT))
MAX_BYTES = 2 * 1024 * 1024

TEMPLATE = (
    "name,email,department,years_of_experience,is_hod,is_phd,is_dean,phone\n"
    "Dr. Rajesh Kumar,rajesh.kumar@kletech.ac.in,Computer Science and Engineering,22,yes,yes,no,9876543210\n"
    "Prof. Meena Joshi,meena.joshi@kletech.ac.in,Computer Science and Engineering,15,no,no,no,9876543211\n"
    "Dr. Priya Sharma,priya.sharma@kletech.ac.in,Bachelor of Computer Applications,20,yes,yes,no,9876543212\n"
    "Prof. Ravi Kamath,ravi.kamath@kletech.ac.in,Bachelor of Computer Applications,13,no,no,no,9876543213\n"
    "Dr. Mahesh Angadi,mahesh.angadi@kletech.ac.in,Civil Engineering,24,yes,yes,no,9876543214\n"
    "Prof. Rekha Patkar,rekha.patkar@kletech.ac.in,Civil Engineering,14,no,no,no,9876543215\n"
)


@router.get("/template")
def faculty_template() -> Response:
    """Download a filled example CSV for the faculty import."""
    return Response(
        content=TEMPLATE,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="faculty-list-template.csv"'},
    )


@router.post("/import")
async def import_faculty(
    file: UploadFile = File(...),
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(422, "Upload a .csv file")
    data = await file.read()
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(422, "Empty or too-large file")

    parsed = csv_import.parse_faculty_csv(data.decode("utf-8-sig"))
    if parsed.errors:
        raise HTTPException(422, csv_import.summarize(parsed.errors))

    # HODs can only upload faculty for their own department
    is_hod = user.role == Role.FACULTY and user.is_hod
    if is_hod:
        wrong_dept = [r for r in parsed.rows if r["department"].strip().lower() != (user.department or "").strip().lower()]
        if wrong_dept:
            depts = ", ".join({r["department"] for r in wrong_dept})
            raise HTTPException(422, f"HOD can only upload faculty for their own department ({user.department}). Found: {depts}")

    created = 0
    updated = 0
    default_pw = hash_password("Passw0rd!")

    for row in parsed.rows:
        existing = session.scalar(
            select(User).where(
                User.institution_id == user.institution_id,
                User.email == row["email"],
            )
        )
        if existing:
            # Update fields but never overwrite an existing password
            existing.name = row["name"]
            existing.department = row["department"]
            existing.years_of_experience = row["years_of_experience"]
            existing.is_hod = row["is_hod"]
            existing.is_phd = row["is_phd"]
            existing.is_dean = row["is_dean"]
            existing.is_principal = row["is_principal"]
            existing.role = Role.FACULTY
            existing.phone = row.get("phone")
            updated += 1
        else:
            session.add(User(
                institution_id=user.institution_id,
                name=row["name"],
                email=row["email"],
                password_hash=default_pw,
                role=Role.FACULTY,
                department=row["department"],
                years_of_experience=row["years_of_experience"],
                is_hod=row["is_hod"],
                is_phd=row["is_phd"],
                is_dean=row["is_dean"],
                is_principal=row["is_principal"],
                phone=row.get("phone"),
            ))
            created += 1

    session.flush()
    audit.record(
        session, user, "faculty.import", "faculty_list", None,
        {"created": created, "updated": updated, "total": created + updated},
    )
    session.commit()
    return {
        "status": "IMPORTED",
        "total": created + updated,
        "created": created,
        "updated": updated,
    }
