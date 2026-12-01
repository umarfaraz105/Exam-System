"""Duty endpoints: allocation plan (generate / preview / publish / clear), rosters, leave, my duties."""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models import DutyPlan, Role, User
from app.modules.auth.deps import require_perm
from app.modules.auth.permissions import Perm
from app.modules.duty import service, tasks

router = APIRouter(tags=["duty"])
Manage = Depends(require_perm(Perm.DUTY_PUBLISH))
LeaveAdmin = Depends(require_perm(Perm.LEAVE_MANAGE))
SHIFTS = {"FN": "MORNING", "AN": "AFTERNOON", "MORNING": "MORNING", "AFTERNOON": "AFTERNOON"}


class PlanIn(BaseModel):
    academic_year: str
    scope: str = ""  # Semester scope: "" (whole year) or "1"-"8"


class LeaveIn(BaseModel):
    faculty_id: int
    start_date: date
    end_date: date
    reason: str | None = Field(default=None, max_length=300)


def _plan(session: Session, user: User, plan_id: int) -> DutyPlan:
    p = session.get(DutyPlan, plan_id)
    if p is None or p.institution_id != user.institution_id:
        raise HTTPException(404, "Duty plan not found")
    return p


def _out(p: DutyPlan) -> dict[str, Any]:
    summary = None if p.summary is None else {k: v for k, v in p.summary.items() if k != "faculty"}
    return {
        "id": p.id,
        "academic_year": p.academic_year,
        "scope": p.scope,
        "status": p.status.value,
        "progress": p.progress,
        "seating_plan_id": p.seating_plan_id,
        "stale": p.stale,
        "stale_reason": p.stale_reason,
        "error": p.error,
        "summary": summary,
    }


@router.post("/duty/plans", status_code=202)
def create_plan(
    body: PlanIn, user: User = Manage, session: Session = Depends(get_session)
) -> dict[str, Any]:
    try:
        p = service.create_plan(session, user, body.academic_year, body.scope)
    except service.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    tasks.enqueue_plan(p.id)
    session.refresh(p)
    return _out(p)


@router.get("/duty/plans")
def list_plans(
    academic_year: str,
    scope: str = "",
    user: User = Manage,
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    """List duty plans for year, optionally filtered by scope."""
    plans = session.scalars(
        select(DutyPlan)
        .where(
            DutyPlan.institution_id == user.institution_id,
            DutyPlan.academic_year == academic_year,
            DutyPlan.scope == scope,
        )
        .order_by(DutyPlan.id.desc())
    )
    return [_out(p) for p in plans]


@router.get("/duty/plans/current")
def current(
    academic_year: str, user: User = Manage, session: Session = Depends(get_session)
) -> dict[str, Any]:
    p = service.current_plan(session, user.institution_id, academic_year)
    if p is None:
        raise HTTPException(404, "No published duty roster for this academic year")
    return _out(p)


@router.get("/duty/plans/{plan_id}")
def get_plan(
    plan_id: int, user: User = Manage, session: Session = Depends(get_session)
) -> dict[str, Any]:
    return _out(_plan(session, user, plan_id))


@router.get("/duty/plans/{plan_id}/faculty")
def faculty_load(
    plan_id: int,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=500),
    user: User = Manage,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    rows = (_plan(session, user, plan_id).summary or {}).get("faculty", [])
    return {
        "total": len(rows),
        "page": page,
        "size": size,
        "items": rows[(page - 1) * size : page * size],
    }


@router.get("/duty/plans/{plan_id}/matrix")
def matrix(
    plan_id: int,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=500),
    q: str | None = None,
    user: User = Manage,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Master allocation roster: faculty x session grid of duties (paged by faculty, most senior first)."""
    return service.roster_matrix(_plan(session, user, plan_id), page, size, q)


@router.get("/duty/plans/{plan_id}/sessions/{day}/{shift}")
def roster(
    plan_id: int,
    day: date,
    shift: str,
    user: User = Manage,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    sh = SHIFTS.get(shift.upper())
    if sh is None:
        raise HTTPException(422, "shift must be FN, AN, MORNING or AFTERNOON")
    try:
        return service.session_roster(_plan(session, user, plan_id), day, sh)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/duty/plans/{plan_id}/publish")
def publish(
    plan_id: int, user: User = Manage, session: Session = Depends(get_session)
) -> dict[str, Any]:
    p = _plan(session, user, plan_id)
    try:
        return service.publish(session, user, p)
    except service.ConflictError as exc:
        session.rollback()
        raise HTTPException(409, str(exc)) from exc


@router.post("/duty/plans/{plan_id}/clear")
def clear(
    plan_id: int, user: User = Manage, session: Session = Depends(get_session)
) -> dict[str, Any]:
    p = _plan(session, user, plan_id)
    try:
        return service.clear(session, user, p)
    except service.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/me/duties")
def my_duties(
    user: User = Depends(require_perm(Perm.DUTY_VIEW_OWN)), session: Session = Depends(get_session)
) -> dict[str, Any]:
    """A faculty member's published duties (date, session, time, duty type, block / room / building)."""
    if user.role != Role.FACULTY:
        return {"duties": []}
    return {"duties": service.my_duties(session, user.institution_id, user.id)}


# ---------------- leave (ADMIN) ----------------


@router.get("/admin/faculty")
def faculty_list(
    page: int = Query(1, ge=1),
    size: int = Query(100, ge=1, le=500),
    user: User = LeaveAdmin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    q = (
        select(User)
        .where(User.institution_id == user.institution_id, User.role == Role.FACULTY)
        .order_by(User.name)
    )
    rows = list(session.scalars(q))
    return {
        "total": len(rows),
        "page": page,
        "size": size,
        "items": [
            {
                "id": u.id,
                "name": u.name,
                "department": u.department,
                "years": u.years_of_experience,
                "is_phd": u.is_phd,
                "is_hod": u.is_hod,
                "is_dean": u.is_dean,
            }
            for u in rows[(page - 1) * size : page * size]
        ],
    }


@router.post("/admin/leave", status_code=201)
def add_leave(
    body: LeaveIn, user: User = LeaveAdmin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    try:
        return service.add_leave(
            session, user, body.faculty_id, body.start_date, body.end_date, body.reason
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/admin/leave")
def list_leave(
    faculty_id: int | None = None, user: User = LeaveAdmin, session: Session = Depends(get_session)
) -> list[dict[str, Any]]:
    return service.list_leave(session, user.institution_id, faculty_id)


@router.delete("/admin/leave/{leave_id}")
def delete_leave(
    leave_id: int, user: User = LeaveAdmin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    try:
        return service.delete_leave(session, user, leave_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
