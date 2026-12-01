"""Cycle registry service: lifecycle management (create, close, archive)."""

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, ExamCycle, ExamCycleStatus, ExamCycleTerm, Notification, User
from app.modules.audit import service as audit
from app.modules.cycle import history


class ConflictError(Exception):
    """Cycle operation failed (status constraint violated)."""

    pass


def verify_cycle_open(
    session: Session, institution_id: int, academic_year: str, term: str
) -> ExamCycle | None:
    """Verify that a cycle, if registered, is OPEN.

    If no cycle exists for this (institution, year, term), the operation is allowed
    (permissive legacy behaviour).  Only an explicitly registered cycle in CLOSED or
    ARCHIVED status blocks publish operations.

    Args:
        session: SQLAlchemy session
        institution_id: Institution ID
        academic_year: Academic year
        term: Term ("ODD" or "EVEN")

    Returns:
        ExamCycle if OPEN, None if not registered.

    Raises:
        ConflictError: If a cycle exists and is not OPEN.
    """
    term_enum = ExamCycleTerm(term.upper())

    cycle = session.scalar(
        select(ExamCycle).where(
            ExamCycle.institution_id == institution_id,
            ExamCycle.academic_year == academic_year,
            ExamCycle.term == term_enum,
        )
    )

    if cycle is None:
        # No cycle registered for this term yet — allow the operation (permissive legacy behaviour).
        # Enforcement only applies when a cycle has been explicitly created and then closed.
        return None

    if cycle.status != ExamCycleStatus.OPEN:
        raise ConflictError(
            f"Cycle is {cycle.status.value}, not OPEN. Only OPEN cycles can have data published."
        )

    return cycle


def list_cycles(session: Session, institution_id: int, academic_year: str) -> list[ExamCycle]:
    """List all cycles for an institution and academic year, ordered by term."""
    return list(
        session.scalars(
            select(ExamCycle)
            .where(
                ExamCycle.institution_id == institution_id,
                ExamCycle.academic_year == academic_year,
            )
            .order_by(ExamCycle.term)
        )
    )


def create_cycle(
    session: Session,
    institution_id: int,
    academic_year: str,
    term: str,
    created_by_id: int,
    actor: Any | None = None,
) -> ExamCycle:
    """Create or return existing cycle for the given institution, year, and term.

    Enforces unique constraint: only one cycle per (institution, year, term).
    If a cycle already exists with the same key, returns it unchanged.

    Args:
        session: SQLAlchemy session
        institution_id: Institution ID
        academic_year: Academic year (e.g. "2025-26")
        term: Term value ("ODD" or "EVEN")
        created_by_id: User ID of the creator

    Returns:
        ExamCycle object (created or existing)
    """
    term_enum = ExamCycleTerm(term.upper())

    # Try to find existing cycle
    existing = session.scalar(
        select(ExamCycle).where(
            ExamCycle.institution_id == institution_id,
            ExamCycle.academic_year == academic_year,
            ExamCycle.term == term_enum,
        )
    )

    if existing:
        return existing

    # Create new cycle
    cycle = ExamCycle(
        institution_id=institution_id,
        academic_year=academic_year,
        term=term_enum,
        status=ExamCycleStatus.OPEN,
        created_by=created_by_id,
    )
    session.add(cycle)
    session.flush()

    audit.record(
        session,
        actor,
        "cycle.create",
        f"exam_cycle:{cycle.id}",
        None,
        {"academic_year": academic_year, "term": term, "created_by": created_by_id},
    )
    session.commit()
    return cycle


def close_cycle(session: Session, cycle_id: int, actor: Any | None = None) -> ExamCycle:
    """Close a cycle (transition from OPEN to CLOSED).

    Only OPEN cycles can be closed. Sets closed_at timestamp.
    Sends notifications to all active users of the institution.

    Raises:
        ConflictError: If cycle is not OPEN
    """
    cycle = session.get(ExamCycle, cycle_id)
    if cycle is None:
        raise ValueError(f"Cycle {cycle_id} not found")

    if cycle.status != ExamCycleStatus.OPEN:
        raise ConflictError(f"Cycle is {cycle.status.value}, not OPEN")

    cycle.status = ExamCycleStatus.CLOSED
    cycle.closed_at = datetime.now()
    session.commit()

    # Flush portal caches so closed-cycle data is not served from Redis
    from app.core.cache import invalidate_prefix
    invalidate_prefix("seat:")

    audit.record(
        session,
        actor,
        "cycle.close",
        f"exam_cycle:{cycle.id}",
        {"status": ExamCycleStatus.OPEN.value},
        {"status": ExamCycleStatus.CLOSED.value},
    )

    # Send notifications to all active users of the institution
    _notify_cycle_closed(session, cycle)

    return cycle


def _notify_cycle_closed(session: Session, cycle: ExamCycle) -> None:
    """Send cycle-closed notifications to all active users of the institution."""
    from app.models import Notification, Role

    term_label = cycle.term.value.capitalize() if cycle.term else ""
    year = cycle.academic_year

    # Get all active users of this institution
    users = list(
        session.scalars(
            select(User).where(
                User.institution_id == cycle.institution_id,
                User.is_active.is_(True),
            )
        )
    )

    for user in users:
        # Portal link based on role
        link_map = {
            Role.ADMIN: "/admin",
            Role.STAFF: "/staff",
            Role.FACULTY: "/faculty",
            Role.STUDENT: "/student",
        }
        link = link_map.get(user.role, "/")
        # HOD goes to HOD portal
        if user.role == Role.FACULTY and getattr(user, "is_hod", False):
            link = "/hod"

        idem_key = f"cycle.closed:{cycle.id}:user:{user.id}"
        # Skip if already sent
        existing = session.scalar(
            select(Notification.id).where(Notification.idempotency_key == idem_key)
        )
        if existing:
            continue

        session.add(
            Notification(
                institution_id=cycle.institution_id,
                user_id=user.id,
                type="cycle.closed",
                payload={
                    "cycle_id": cycle.id,
                    "academic_year": year,
                    "term": term_label,
                    "message": {
                        "title": f"{year} exam cycle has been closed",
                        "body": (
                            f"The {year} ({term_label} term) exam cycle has been officially closed. "
                            f"Your exam data for this cycle is no longer accessible. "
                            f"For any queries, contact the exam section."
                        ),
                    },
                    "link": link,
                },
                status="PENDING",
                idempotency_key=idem_key,
            )
        )
    session.commit()


def archive_cycle(session: Session, cycle_id: int, actor: Any | None = None) -> ExamCycle:
    """Archive a cycle (transition to ARCHIVED).

    Only CLOSED cycles can be archived.
    Sends notifications to all admins of the institution.

    Raises:
        ConflictError: If cycle is not CLOSED
    """
    cycle = session.get(ExamCycle, cycle_id)
    if cycle is None:
        raise ValueError(f"Cycle {cycle_id} not found")

    if cycle.status != ExamCycleStatus.CLOSED:
        raise ConflictError(f"Cycle is {cycle.status.value}, not CLOSED")

    cycle.status = ExamCycleStatus.ARCHIVED
    session.commit()

    audit.record(
        session,
        actor,
        "cycle.archive",
        f"exam_cycle:{cycle.id}",
        {"status": ExamCycleStatus.CLOSED.value},
        {"status": ExamCycleStatus.ARCHIVED.value},
    )

    # Notify admins only about archival
    _notify_cycle_archived(session, cycle)

    return cycle


def _notify_cycle_archived(session: Session, cycle: ExamCycle) -> None:
    """Send cycle-archived notifications to all admins of the institution."""
    from app.models import Notification, Role

    term_label = cycle.term.value.capitalize() if cycle.term else ""
    year = cycle.academic_year

    admins = list(
        session.scalars(
            select(User).where(
                User.institution_id == cycle.institution_id,
                User.is_active.is_(True),
                User.role == Role.ADMIN,
            )
        )
    )

    for user in admins:
        idem_key = f"cycle.archived:{cycle.id}:user:{user.id}"
        existing = session.scalar(
            select(Notification.id).where(Notification.idempotency_key == idem_key)
        )
        if existing:
            continue

        session.add(
            Notification(
                institution_id=cycle.institution_id,
                user_id=user.id,
                type="cycle.archived",
                payload={
                    "cycle_id": cycle.id,
                    "academic_year": year,
                    "term": term_label,
                    "message": {
                        "title": f"{year} cycle archived",
                        "body": (
                            f"The {year} ({term_label} term) exam cycle has been archived. "
                            f"All data is preserved for reference in the admin portal."
                        ),
                    },
                    "link": "/admin/cycles",
                },
                status="PENDING",
                idempotency_key=idem_key,
            )
        )
    session.commit()


def cycle_history(
    session: Session, institution_id: int, academic_year: str | None = None
) -> list[dict[str, Any]]:
    """Cycles of one institution (optionally one year), each with its audit trail."""
    query = select(ExamCycle).where(ExamCycle.institution_id == institution_id)
    if academic_year:
        query = query.where(ExamCycle.academic_year == academic_year)
    cycles = list(session.scalars(query))
    if not cycles:
        return []
    entities = [f"exam_cycle:{c.id}" for c in cycles]
    rows = session.scalars(
        select(AuditLog)
        .where(
            AuditLog.institution_id == institution_id,
            AuditLog.entity.in_(entities),
        )
        .order_by(AuditLog.timestamp, AuditLog.id)
    ).all()
    actor_ids = {r.actor_id for r in rows if r.actor_id is not None}
    names = (
        dict(session.execute(select(User.id, User.name).where(User.id.in_(actor_ids))).all())
        if actor_ids
        else {}
    )
    events = [
        {
            "entity": r.entity,
            "action": r.action,
            "at": r.timestamp.isoformat() if r.timestamp else None,
            "actor": names.get(r.actor_id),
            "before": r.before,
            "after": r.after,
        }
        for r in rows
    ]
    cycle_rows = [
        {
            "id": c.id,
            "academic_year": c.academic_year,
            "term": c.term.value,
            "status": c.status.value,
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "closed_at": c.closed_at.isoformat() if c.closed_at else None,
            "note": c.note,
        }
        for c in cycles
    ]
    return history.build_history(cycle_rows, events)
