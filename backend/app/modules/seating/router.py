"""Seating endpoints: plan (generate/preview/confirm), blocks, PDFs, student lookup."""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.storage import get_storage
from app.models import PlanStatus, Role, SeatingPlan, Shift, User
from app.modules.auth.deps import require_perm
from app.modules.auth.permissions import Perm
from app.modules.seating import report, rooms, service, tasks
from app.modules.students import service as students_service

router = APIRouter(tags=["seating"])
Manage = Depends(require_perm(Perm.SEATING_MANAGE))
View = Depends(require_perm(Perm.SEATING_VIEW))


class PlanIn(BaseModel):
    academic_year: str
    scope: str = ""  # Semester scope: "" (whole year) or "1"-"8"


def _plan(session: Session, user: User, plan_id: int) -> SeatingPlan:
    p = session.get(SeatingPlan, plan_id)
    if p is None or p.institution_id != user.institution_id:
        raise HTTPException(404, "Seating plan not found")
    return p


def _shift(code: str) -> Shift:
    sh = service.CODE_SHIFT.get(code.upper())
    if sh is None:
        raise HTTPException(422, "shift must be FN, AN, MORNING or AFTERNOON")
    return sh


def _out(p: SeatingPlan) -> dict[str, Any]:
    return {
        "id": p.id,
        "academic_year": p.academic_year,
        "scope": p.scope,
        "status": p.status.value,
        "progress": p.progress,
        "summary": p.summary,
        "stale": p.stale,
        "stale_reason": p.stale_reason,
        "error": p.error,
        "pdfs": {
            k: {"status": v["status"], "pages": v.get("pages")} for k, v in (p.pdfs or {}).items()
        },
    }


@router.post("/seating/plans", status_code=202)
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


@router.get("/seating/plans")
def list_plans(
    academic_year: str,
    scope: str = "",
    user: User = Manage,
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    """List seating plans for year, optionally filtered by scope."""
    plans = session.scalars(
        select(SeatingPlan)
        .where(
            SeatingPlan.institution_id == user.institution_id,
            SeatingPlan.academic_year == academic_year,
            SeatingPlan.scope == scope,
        )
        .order_by(SeatingPlan.id.desc())
    )
    return [_out(p) for p in plans]


@router.get("/seating/plans/current")
def current(
    academic_year: str, user: User = Manage, session: Session = Depends(get_session)
) -> dict[str, Any]:
    p = service.current_plan(session, user.institution_id, academic_year)
    if p is None:
        raise HTTPException(404, "No confirmed seating for this academic year")
    return _out(p)


@router.get("/seating/plans/{plan_id}")
def get_plan(
    plan_id: int, user: User = Manage, session: Session = Depends(get_session)
) -> dict[str, Any]:
    return _out(_plan(session, user, plan_id))


@router.get("/seating/plans/{plan_id}/sessions/{day}/{shift}")
def preview(
    plan_id: int,
    day: date,
    shift: str,
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=50),
    user: User = Manage,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    p = _plan(session, user, plan_id)
    try:
        return service.session_preview(p, day, _shift(shift), page, size)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except service.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/seating/plans/{plan_id}/confirm")
def confirm(
    plan_id: int, user: User = Manage, session: Session = Depends(get_session)
) -> dict[str, Any]:
    p = _plan(session, user, plan_id)
    try:
        return service.confirm_plan(session, user, p)
    except service.ConflictError as exc:
        session.rollback()
        raise HTTPException(409, str(exc)) from exc


@router.post("/seating/plans/{plan_id}/pdf/{day}/{shift}", status_code=202)
def start_pdf(
    plan_id: int,
    day: date,
    shift: str,
    user: User = Manage,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    p = _plan(session, user, plan_id)
    if p.status != PlanStatus.CONFIRMED:
        raise HTTPException(409, "Confirm the seating plan before generating charts")
    tasks.enqueue_pdf(p.id, day, _shift(shift))
    session.refresh(p)
    return _out(p)


@router.get("/seating/plans/{plan_id}/pdf/{day}/{shift}")
def get_pdf(
    plan_id: int, day: date, shift: str, user: User = View, session: Session = Depends(get_session)
) -> Response:
    p = _plan(session, user, plan_id)
    entry = (p.pdfs or {}).get(service.skey(day, _shift(shift)))
    if entry is None:
        raise HTTPException(404, "Charts not generated yet")
    if entry["status"] != "READY":
        return Response(
            status_code=202,
            content=f'{{"status":"{entry["status"]}"}}',
            media_type="application/json",
        )
    return Response(
        get_storage().load(entry["key"]),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="seating-{day}-{shift.upper()}.pdf"'
        },
    )


@router.get("/seating/blocks")
def blocks(
    day: date, shift: str, user: User = View, session: Session = Depends(get_session)
) -> list[dict[str, Any]]:
    return service.list_blocks(session, user.institution_id, day, _shift(shift))


@router.get("/seating/free-rooms")
def free_rooms(
    day: date, shift: str, user: User = Manage, session: Session = Depends(get_session)
) -> list[dict[str, Any]]:
    """Phase 12B free-room query: usable seats still unclaimed by confirmed plans (ADR 0019)."""
    return service.free_rooms(session, user.institution_id, day, _shift(shift))


@router.get("/seating/blocks/{block_id}")
def block(
    block_id: int, user: User = View, session: Session = Depends(get_session)
) -> dict[str, Any]:
    try:
        return service.block_grid(session, user.institution_id, block_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/seating/blocks/{block_id}/chart.pdf")
def block_pdf(
    block_id: int, user: User = View, session: Session = Depends(get_session)
) -> Response:
    try:
        g = service.block_grid(session, user.institution_id, block_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    display = students_service.display_map(session, {u for u, *_ in g["seats"]})
    return Response(
        service.render_chart_pdf([g], display),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="block-{g["block_no"]}.pdf"'},
    )


@router.get("/seating/lookup")
def lookup(usn: str, user: User = View, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Seats for a typed SRN or legacy USN."""
    stored = students_service.resolve_usn(session, user.institution_id, usn) or usn.strip().upper()
    seats, cached = service.student_seats_cached(session, user.institution_id, stored)
    shown = students_service.display_map(session, [stored]).get(stored, stored)
    return {"display_id": shown, "usn": stored, "seats": seats, "cached": cached}


@router.get("/me/seat")
def my_seat(
    user: User = Depends(require_perm(Perm.SEAT_VIEW_OWN)), session: Session = Depends(get_session)
) -> dict[str, Any]:
    """Student: my block / room / building / seat for every exam (Redis-cached)."""
    shown = user.srn or user.usn
    if user.role != Role.STUDENT or not user.usn:
        return {"display_id": shown, "usn": user.usn, "seats": [], "cached": False}
    seats, cached = service.student_seats_cached(session, user.institution_id, user.usn)
    return {"display_id": shown, "usn": user.usn, "seats": seats, "cached": cached}


# ---------------- report (same-branch adjacencies, empty seats + reasons, last resort, suggestions) ----------------


@router.get("/seating/plans/{plan_id}/report")
def report_overview(
    plan_id: int, user: User = Manage, session: Session = Depends(get_session)
) -> dict[str, Any]:
    try:
        return report.overview(_plan(session, user, plan_id))
    except service.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/seating/plans/{plan_id}/report/{name}.csv")
def report_csv(
    plan_id: int, name: str, user: User = Manage, session: Session = Depends(get_session)
) -> Response:
    try:
        text = report.to_csv(_plan(session, user, plan_id), name)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except service.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    return Response(
        text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="seating-{name}-plan{plan_id}.csv"'},
    )


@router.get("/seating/plans/{plan_id}/report/{name}")
def report_section(
    plan_id: int,
    name: str,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=500),
    day: str | None = None,
    session_code: str | None = Query(None, alias="session"),
    user: User = Manage,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    try:
        return report.section(_plan(session, user, plan_id), name, page, size, day, session_code)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except service.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc


# ---------------- rooms: usable capacity + per-session availability (ADMIN) ----------------


class RoomIn(BaseModel):
    usable_capacity: int | None = None


class AvailabilityIn(BaseModel):
    date: date
    shift: str
    available: bool = True
    usable_capacity: int | None = None
    note: str | None = None


@router.get("/admin/rooms")
def list_rooms(
    user: User = Depends(require_perm(Perm.ROOMS_MANAGE)), session: Session = Depends(get_session)
) -> list[dict[str, Any]]:
    return rooms.list_rooms(session, user.institution_id)


@router.put("/admin/rooms/{room_id}")
def edit_room(
    room_id: int,
    body: RoomIn,
    user: User = Depends(require_perm(Perm.ROOMS_MANAGE)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    try:
        return rooms.update_room(session, user, room_id, body.usable_capacity)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class NewRoomIn(BaseModel):
    building: str = Field(min_length=1, max_length=100)
    room_no: str = Field(min_length=1, max_length=20)
    rows: int
    columns: int
    usable_capacity: int | None = None


class LayoutIn(BaseModel):
    building: str = Field(min_length=1, max_length=100)
    room_no: str = Field(min_length=1, max_length=20)
    rows: int
    columns: int


@router.post("/admin/rooms", status_code=201)
def add_room(
    body: NewRoomIn,
    user: User = Depends(require_perm(Perm.ROOMS_MANAGE)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    try:
        return rooms.create_room(
            session,
            user,
            body.building,
            body.room_no,
            body.rows,
            body.columns,
            body.usable_capacity,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.put("/admin/rooms/{room_id}/layout")
def edit_layout(
    room_id: int,
    body: LayoutIn,
    user: User = Depends(require_perm(Perm.ROOMS_MANAGE)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    try:
        return rooms.edit_layout(
            session, user, room_id, body.building, body.room_no, body.rows, body.columns
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/admin/rooms/{room_id}")
def remove_room(
    room_id: int,
    user: User = Depends(require_perm(Perm.ROOMS_MANAGE)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    try:
        return rooms.delete_room(session, user, room_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/admin/rooms/availability-map")
def availability_map(
    academic_year: str,
    user: User = Depends(require_perm(Perm.ROOMS_MANAGE)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    return rooms.availability_map(session, user.institution_id, academic_year)


@router.get("/admin/rooms/availability")
def room_availability(
    day: date,
    shift: str,
    user: User = Depends(require_perm(Perm.ROOMS_MANAGE)),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    return rooms.session_availability(session, user.institution_id, day, _shift(shift))


@router.put("/admin/rooms/{room_id}/availability")
def set_room_availability(
    room_id: int,
    body: AvailabilityIn,
    user: User = Depends(require_perm(Perm.ROOMS_MANAGE)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    try:
        return rooms.set_availability(
            session,
            user,
            room_id,
            body.date,
            _shift(body.shift),
            body.available,
            body.usable_capacity,
            body.note,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
