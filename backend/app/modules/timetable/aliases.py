"""Phase 12B: course alias admin (add, delete, CSV import). Aliases are data: registrations are
never rewritten, and every change re-validates the whole alias table first."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CourseAlias, User
from app.modules.audit import service as audit
from app.modules.timetable import terms
from app.modules.timetable.service import ConflictError


def list_aliases(session: Session, inst: int) -> list[CourseAlias]:
    return list(
        session.scalars(
            select(CourseAlias)
            .where(CourseAlias.institution_id == inst)
            .order_by(CourseAlias.old_code, CourseAlias.effective_from_year)
        )
    )


def _as_terms(rows: list[CourseAlias]) -> list[terms.Alias]:
    return [terms.Alias(r.old_code, r.new_code, r.effective_from_year) for r in rows]


def _check_table(session: Session, inst: int, extra: list[terms.Alias]) -> None:
    """Reject the change if the alias table with the extra rows would be ambiguous."""
    errs = terms.check_aliases(_as_terms(list_aliases(session, inst)) + extra)
    if errs:
        raise ConflictError("Alias table would be invalid", {"errors": errs})


def add_alias(session: Session, user: User, old: str, new: str, year: int) -> CourseAlias:
    old, new = old.strip().upper(), new.strip().upper()
    inst = user.institution_id
    if session.scalar(
        select(CourseAlias.id).where(
            CourseAlias.institution_id == inst,
            CourseAlias.old_code == old,
            CourseAlias.effective_from_year == year,
        )
    ):
        raise ConflictError(f"{old} already has an alias from {year}")
    _check_table(session, inst, [terms.Alias(old, new, year)])
    row = CourseAlias(institution_id=inst, old_code=old, new_code=new, effective_from_year=year)
    session.add(row)
    session.flush()
    audit.record(
        session,
        user,
        "timetable.alias.add",
        f"course_alias:{row.id}",
        None,
        {"old_code": old, "new_code": new, "effective_from_year": year},
    )
    return row


def delete_alias(session: Session, user: User, alias_id: int) -> bool:
    row = session.scalar(
        select(CourseAlias).where(
            CourseAlias.id == alias_id, CourseAlias.institution_id == user.institution_id
        )
    )
    if row is None:
        return False
    audit.record(
        session,
        user,
        "timetable.alias.delete",
        f"course_alias:{row.id}",
        {
            "old_code": row.old_code,
            "new_code": row.new_code,
            "effective_from_year": row.effective_from_year,
        },
        None,
    )
    session.delete(row)
    session.flush()
    return True


def import_aliases(session: Session, user: User, data: bytes) -> dict[str, int]:
    """All-or-nothing: a bad row or a conflict with the existing table rejects the whole file."""
    aliases, errs = terms.parse_alias_csv(data)
    inst = user.institution_id
    if not errs:
        existing = {(r.old_code, r.effective_from_year) for r in list_aliases(session, inst)}
        for a in aliases:
            if (a.old_code, a.effective_from_year) in existing:
                errs.append(f"{a.old_code} already has an alias from {a.effective_from_year}")
        if not errs:
            _check_table(session, inst, aliases)
    if errs:
        raise ConflictError("Alias CSV rejected; nothing was imported", {"errors": errs})
    for a in aliases:
        session.add(
            CourseAlias(
                institution_id=inst,
                old_code=a.old_code,
                new_code=a.new_code,
                effective_from_year=a.effective_from_year,
            )
        )
    session.flush()
    audit.record(
        session, user, "timetable.alias.import", "course_alias", None, {"added": len(aliases)}
    )
    return {"added": len(aliases)}
