"""Cycle registry endpoints: CRUD operations for exam cycles."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models import ExamCycle, User
from app.modules.auth.deps import require_perm
from app.modules.auth.permissions import Perm
from app.modules.cycle import service

router = APIRouter(tags=["cycle"])
Admin = Depends(require_perm(Perm.CYCLE_MANAGE))


class CycleIn(BaseModel):
    """Input for creating a new cycle."""

    academic_year: str = Field(..., description="Academic year (e.g. '2025-26')")
    term: str = Field(..., description="Term: ODD or EVEN")


class CycleUpdateIn(BaseModel):
    """Input for updating cycle note."""

    note: str | None = Field(None, description="Optional note about the cycle")


class CycleOut(BaseModel):
    """Output schema for a cycle."""

    id: int
    academic_year: str
    term: str
    status: str
    created_at: datetime
    closed_at: datetime | None
    note: str | None

    model_config = {"from_attributes": True}


def _cycle(session: Session, user: User, cycle_id: int) -> ExamCycle:
    """Get cycle and verify it belongs to the user's institution."""
    c = session.get(ExamCycle, cycle_id)
    if c is None or c.institution_id != user.institution_id:
        raise HTTPException(404, "Cycle not found")
    return c


def _out(c: ExamCycle) -> dict[str, Any]:
    """Convert cycle to JSON output."""
    return {
        "id": c.id,
        "academic_year": c.academic_year,
        "term": c.term.value,
        "status": c.status.value,
        "created_at": c.created_at,
        "closed_at": c.closed_at,
        "note": c.note,
    }


@router.get("/cycles")
def list_cycles(
    academic_year: str,
    user: User = Admin,
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    """List all cycles for an academic year."""
    cycles = service.list_cycles(session, user.institution_id, academic_year)
    return [_out(c) for c in cycles]


@router.get("/cycles/accessible")
def list_accessible_cycles(
    user: User = Depends(require_perm(Perm.STUDENTS_LIST)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """List all cycles accessible to the current user based on their role and cycle status.
    
    - ADMIN users see all cycles (OPEN, CLOSED, ARCHIVED)
    - Other users only see OPEN cycles
    
    Returns cycles with their status for use in cycle selector dropdown.
    """
    from app.models import ExamCycleStatus, Role
    from sqlalchemy import select
    
    query = select(ExamCycle).where(
        ExamCycle.institution_id == user.institution_id
    )
    
    # Non-admin users can only see OPEN cycles
    if user.role != Role.ADMIN:
        query = query.where(ExamCycle.status == ExamCycleStatus.OPEN)
    
    cycles = session.scalars(
        query.order_by(ExamCycle.academic_year.desc(), ExamCycle.term)
    ).all()
    
    return {
        "cycles": [
            {
                "id": c.id,
                "academic_year": c.academic_year,
                "term": c.term.value,
                "status": c.status.value,
                "created_at": c.created_at.isoformat() if c.created_at else None,
                "closed_at": c.closed_at.isoformat() if c.closed_at else None,
            }
            for c in cycles
        ]
    }


@router.post("/cycles", status_code=201)
def create_cycle(
    body: CycleIn,
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Create a new cycle (or return existing if already created).

    Returns 201 if created, same structure if already exists.
    """
    try:
        c = service.create_cycle(
            session, user.institution_id, body.academic_year, body.term, user.id, actor=user
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _out(c)


@router.get("/cycles/history")
def cycle_history(
    academic_year: str | None = None,
    user: User = Admin,
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    """Every cycle of this institution (optionally one year), with its status changes and who made them."""
    return service.cycle_history(session, user.institution_id, academic_year)


@router.get("/cycles/{cycle_id}")
def get_cycle(
    cycle_id: int, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """Get details of a specific cycle."""
    return _out(_cycle(session, user, cycle_id))


@router.patch("/cycles/{cycle_id}")
def update_cycle(
    cycle_id: int,
    body: CycleUpdateIn,
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Update cycle note field."""
    c = _cycle(session, user, cycle_id)
    c.note = body.note
    session.commit()
    return _out(c)


@router.post("/cycles/{cycle_id}/close", status_code=200)
def close_cycle(
    cycle_id: int, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """Close a cycle (OPEN -> CLOSED)."""
    c = _cycle(session, user, cycle_id)
    try:
        c = service.close_cycle(session, c.id, actor=user)
    except service.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    return _out(c)


@router.post("/cycles/{cycle_id}/archive", status_code=200)
def archive_cycle(
    cycle_id: int, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """Archive a cycle (CLOSED -> ARCHIVED)."""
    c = _cycle(session, user, cycle_id)
    try:
        c = service.archive_cycle(session, c.id, actor=user)
    except service.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    return _out(c)
