"""Student list import: create or update students by SRN, and give each one a login account.

Accounts get a random password (see accounts.py). An existing account keeps its password.
Emails are checked for conflicts before anything is written, so a failed import changes nothing.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.identity import normalize
from app.core.security import hash_password
from app.models import Role, Student, User
from app.modules.students.accounts import generate_password


def display_map(session: Session, usns: Iterable[str]) -> dict[str, str]:
    """usn -> the identifier to print: the student's SRN, or the legacy USN when no SRN is set."""
    wanted = {u for u in usns if u}
    if not wanted:
        return {}
    rows = session.execute(select(Student.usn, Student.srn).where(Student.usn.in_(wanted))).all()
    return {usn: (srn or usn) for usn, srn in rows}


def resolve_usn(session: Session, institution_id: int, ident: str) -> str | None:
    """Typed SRN or legacy USN -> the stored usn used by seat and registration rows."""
    value = normalize(ident)
    return session.scalar(
        select(Student.usn).where(
            Student.institution_id == institution_id,
            or_(Student.srn == value, Student.usn == value),
        )
    )


def find_email_conflicts(
    session: Session, institution_id: int, rows: list[dict[str, Any]]
) -> list[tuple[int, str]]:
    """(source_row, email) for every row whose email belongs to a different account."""
    conflicts: list[tuple[int, str]] = []
    for r in rows:
        owner = session.scalar(select(User).where(User.email == r["email"]))
        if owner is None or owner.institution_id != institution_id:
            if owner is not None:
                conflicts.append((r["source_row"], r["email"]))
            continue
        if owner.srn != r["srn"] and owner.usn != r["srn"]:
            conflicts.append((r["source_row"], r["email"]))
    return conflicts


def import_rows(
    session: Session, institution_id: int, rows: list[dict[str, Any]]
) -> dict[str, Any]:
    """Upsert students by SRN and create missing login accounts. Returns counts and the new
    accounts' initial passwords (shown once to the admin, never stored in plain text)."""
    conflicts = find_email_conflicts(session, institution_id, rows)
    if conflicts:
        raise ValueError(
            "Emails already used by another account: "
            + "; ".join(f"row {row} ({email})" for row, email in conflicts[:25])
        )
    created = updated = accounts = 0
    initial: list[dict[str, str]] = []
    for r in rows:
        srn = r["srn"]
        student = session.scalar(
            select(Student).where(
                Student.institution_id == institution_id,
                or_(Student.srn == srn, Student.usn == srn),
            )
        )
        if student is None:
            session.add(
                Student(
                    institution_id=institution_id,
                    usn=srn,
                    srn=srn,
                    name=r["name"],
                    department=r["department"],
                    branch=r["branch"],
                    semester=r["semester"],
                    email=r["email"],
                )
            )
            created += 1
        else:
            student.srn = srn
            student.name = r["name"]
            student.department = r["department"]
            student.branch = r["branch"]
            student.semester = r["semester"]
            student.email = r["email"]
            updated += 1

        account = session.scalar(select(User).where(or_(User.srn == srn, User.usn == srn)))
        if account is None:
            password = generate_password()
            session.add(
                User(
                    institution_id=institution_id,
                    name=r["name"],
                    email=r["email"],
                    password_hash=hash_password(password),
                    role=Role.STUDENT,
                    department=r["department"],
                    usn=srn,
                    srn=srn,
                )
            )
            accounts += 1
            initial.append({"srn": srn, "email": r["email"], "password": password})
        else:
            account.srn = srn
            account.name = r["name"]
            account.department = r["department"]
    session.commit()
    return {
        "created": created,
        "updated": updated,
        "total": created + updated,
        "accounts_created": accounts,
        "initial_passwords": initial,
    }
