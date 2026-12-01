"""Role-scoped read endpoints used to prove RBAC: student list (admin/faculty), my seat (student)."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models import Student, User
from app.modules.auth.deps import require_perm
from app.modules.auth.permissions import Perm

router = APIRouter(tags=["data"])


@router.get("/students")
def list_students(
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    department: str | None = None,
    user: User = Depends(require_perm(Perm.STUDENTS_LIST)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    q = select(Student).where(Student.institution_id == user.institution_id)
    if department:
        q = q.where(Student.department == department)
    total = session.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = session.scalars(q.order_by(Student.usn).offset((page - 1) * size).limit(size)).all()
    return {
        "total": total,
        "page": page,
        "size": size,
        "items": [
            {
                "usn": s.usn,
                "srn": s.srn,
                "name": s.name,
                "department": s.department,
                "branch": s.branch,
                "semester": s.semester,
            }
            for s in rows
        ],
    }
