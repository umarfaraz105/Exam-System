"""Course catalog import: upserts validated catalog rows. The parser is in catalog.py (pure)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Course, User
from app.modules.audit import service as audit


def import_courses(session: Session, user: User, rows: list[dict[str, Any]]) -> dict[str, int]:
    """Create or update every course in ``rows``. The caller commits. Existing codes keep their registrations;
    only the catalog fields (name, department, credits, flags, marks) change."""
    inst = user.institution_id
    existing = {c.course_code: c for c in session.scalars(select(Course))}
    created = updated = 0
    for r in rows:
        course = existing.get(r["course_code"])
        if course is None:
            session.add(
                Course(
                    institution_id=inst,
                    course_code=r["course_code"],
                    name=r["name"],
                    department=r["department"],
                    credits=r["credits"],
                    is_elective=r["is_elective"],
                    is_design=r["is_design"],
                    marks=r["marks"],
                )
            )
            created += 1
            continue
        course.name = r["name"]
        course.department = r["department"]
        course.credits = r["credits"]
        course.is_elective = r["is_elective"]
        course.is_design = r["is_design"]
        course.marks = r["marks"]
        updated += 1
    audit.record(
        session,
        user,
        "courses.import",
        "course_catalog",
        None,
        {"total": len(rows), "created": created, "updated": updated},
    )
    return {"total": len(rows), "created": created, "updated": updated}
