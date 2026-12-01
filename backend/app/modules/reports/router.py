"""Report downloads (ADMIN + STAFF), the student's own hall ticket, and the Exam Office checklist.

Principals (ADMIN with is_principal=True) can view and download existing reports, but operational
report generation (attendance sheets, hall tickets) is restricted to non-principal admins."""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models import Block, Role, Shift, User
from app.modules.auth.deps import require_perm
from app.modules.auth.permissions import Perm
from app.modules.reports import ops, service

router = APIRouter(tags=["reports"])
View = Depends(require_perm(Perm.REPORTS_VIEW))
Ops = Depends(require_perm(Perm.OPS_MANAGE))
YEAR = Query(..., pattern=r"^\d{4}-\d{2}$")
SHIFTS = {
    "FN": Shift.MORNING,
    "AN": Shift.AFTERNOON,
    "MORNING": Shift.MORNING,
    "AFTERNOON": Shift.AFTERNOON,
}
MEDIA = {"csv": "text/csv; charset=utf-8", "pdf": "application/pdf", "zip": "application/zip"}


def _shift(code: str) -> Shift:
    sh = SHIFTS.get(code.upper())
    if sh is None:
        raise HTTPException(422, "shift must be FN or AN")
    return sh


def _file(data: bytes, name: str) -> Response:
    ext = name.rsplit(".", 1)[-1]
    return Response(
        data,
        media_type=MEDIA[ext],
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/reports/timetable.{fmt}")
def timetable(
    fmt: str,
    academic_year: str = YEAR,
    group_by: str = Query("semester", pattern="^(semester|year|none)$"),
    user: User = View,
    session: Session = Depends(get_session),
) -> Response:
    """Download the published timetable. ``group_by`` controls the PDF layout:
    - ``semester`` (default): one section per semester, page-break between them.
    - ``year``: semesters 1-2, 3-4, 5-6, 7-8 share a section.
    - ``none``: flat chronological list (legacy behaviour).
    CSV always includes a semester column regardless of ``group_by``."""
    if fmt == "csv":
        return _file(
            service.timetable_csv(session, user.institution_id, academic_year),
            f"timetable-{academic_year}.csv",
        )
    if fmt == "pdf":
        effective_group = group_by if group_by != "none" else ""
        return _file(
            service.timetable_pdf(session, user.institution_id, academic_year, effective_group),
            f"timetable-{academic_year}.pdf",
        )
    raise HTTPException(404, "format must be csv or pdf")


@router.get("/reports/duty-roster.{fmt}")
def duty_roster(
    fmt: str, academic_year: str = YEAR, user: User = View, session: Session = Depends(get_session)
) -> Response:
    if fmt == "csv":
        return _file(
            service.duty_csv(session, user.institution_id, academic_year),
            f"duty-roster-{academic_year}.csv",
        )
    if fmt == "pdf":
        return _file(
            service.duty_pdf(session, user.institution_id, academic_year),
            f"duty-roster-{academic_year}.pdf",
        )
    raise HTTPException(404, "format must be csv or pdf")


@router.get("/reports/faculty-workload.csv")
def workload(
    academic_year: str = YEAR, user: User = View, session: Session = Depends(get_session)
) -> Response:
    return _file(
        service.workload_csv(session, user.institution_id, academic_year),
        f"faculty-workload-{academic_year}.csv",
    )


@router.get("/reports/seating.{fmt}")
def seating(
    fmt: str, academic_year: str = YEAR, user: User = View, session: Session = Depends(get_session)
) -> Response:
    if fmt == "csv":
        return _file(
            service.seating_csv(session, user.institution_id, academic_year),
            f"seating-{academic_year}.csv",
        )
    if fmt == "pdf":
        try:
            return _file(
                service.seating_pdf(session, user.institution_id, academic_year),
                f"seating-{academic_year}.pdf",
            )
        except service.TooLarge as exc:
            raise HTTPException(413, str(exc)) from exc
    raise HTTPException(404, "format must be csv or pdf")


@router.get("/reports/exchanges.csv")
def exchanges(
    academic_year: str = YEAR, user: User = View, session: Session = Depends(get_session)
) -> Response:
    return _file(
        service.exchange_csv(session, user.institution_id, academic_year),
        f"exchange-history-{academic_year}.csv",
    )


@router.get("/reports/rule-violations.{fmt}")
def rule_violations(
    fmt: str, academic_year: str = YEAR, user: User = View, session: Session = Depends(get_session)
) -> Response:
    if fmt != "csv":
        raise HTTPException(404, "format must be csv")
    return _file(
        service.violations_csv(session, user.institution_id, academic_year),
        f"rule-violations-{academic_year}.csv",
    )


@router.get("/reports/audit-trail.csv")
def audit_trail(
    since: str | None = Query(None, description="ISO date/time, inclusive"),
    until: str | None = Query(None, description="ISO date/time, exclusive"),
    action: str | None = Query(None, description="action prefix, e.g. 'exchange.'"),
    user: User = Depends(require_perm(Perm.AUDIT_READ)),
    session: Session = Depends(get_session),
) -> Response:
    return _file(
        service.audit_csv(session, user.institution_id, since, until, action), "audit-trail.csv"
    )


@router.get("/reports/bundle.zip")
def bundle(
    academic_year: str = YEAR, user: User = View, session: Session = Depends(get_session)
) -> Response:
    return _file(
        service.bundle_zip(session, user.institution_id, academic_year),
        f"exam-deliverables-{academic_year}.zip",
    )


def _block(session: Session, user: User, block_id: int) -> Block:
    b = session.get(Block, block_id)
    if b is None or b.institution_id != user.institution_id:
        raise HTTPException(404, "Block not found")
    return b


SeatView = Depends(require_perm(Perm.SEATING_VIEW))


@router.get("/reports/attendance.pdf")
def attendance(
    day: date | None = None,
    shift: str | None = None,
    block_id: int | None = None,
    user: User = SeatView,
    session: Session = Depends(get_session),
) -> Response:
    """Block-wise attendance sheets: one block (`block_id`) or every block of a session (`day` + `shift`)."""
    if block_id is not None:
        b = _block(session, user, block_id)
        return _file(
            service.attendance_pdf(session, user.institution_id, [b.id]),
            f"attendance-block-{b.block_no}.pdf",
        )
    if day is None or shift is None:
        raise HTTPException(422, "Pass block_id, or day and shift")
    ids = service.session_block_ids(session, user.institution_id, day, _shift(shift))
    if not ids:
        raise HTTPException(404, "No seated blocks in that session")
    return _file(
        service.attendance_pdf(session, user.institution_id, ids),
        f"attendance-{day}-{shift.upper()}.pdf",
    )


@router.get("/reports/hall-tickets.pdf")
def hall_tickets(
    block_id: int,
    academic_year: str = YEAR,
    user: User = SeatView,
    session: Session = Depends(get_session),
) -> Response:
    """Hall tickets for every student seated in one block."""
    b = _block(session, user, block_id)
    usns = service.block_usns(session, b.id)
    return _file(
        service.hall_tickets_pdf(session, user.institution_id, usns, academic_year),
        f"hall-tickets-block-{b.block_no}.pdf",
    )


@router.get("/me/hall-ticket.pdf")
def my_hall_ticket(
    academic_year: str = YEAR,
    user: User = Depends(require_perm(Perm.SEAT_VIEW_OWN)),
    session: Session = Depends(get_session),
) -> Response:
    if user.role != Role.STUDENT or not user.usn:
        raise HTTPException(404, "Only students have hall tickets")
    if not service.has_seats(session, user.institution_id, user.usn):
        raise HTTPException(404, "Your seats are not allocated yet")
    return _file(
        service.hall_tickets_pdf(session, user.institution_id, [user.usn], academic_year),
        f"hall-ticket-{user.usn}.pdf",
    )


# ---------------- exam office checklist ----------------


@router.get("/ops/sessions")
def ops_sessions(
    academic_year: str = YEAR, user: User = Ops, session: Session = Depends(get_session)
) -> dict[str, Any]:
    return {"items": ops.sessions(session, user.institution_id, academic_year)}


@router.get("/ops/overview")
def ops_overview(
    day: date,
    shift: str,
    academic_year: str = YEAR,
    user: User = Ops,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    return ops.overview(session, user.institution_id, academic_year, day, _shift(shift))


class HallFlagsIn(BaseModel):
    date: date
    shift: str
    room_ids: list[int] = Field(min_length=1, max_length=500)
    ready: bool | None = None
    seating_printed: bool | None = None
    attendance_printed: bool | None = None


@router.put("/ops/halls")
def ops_set(
    body: HallFlagsIn, user: User = Ops, session: Session = Depends(get_session)
) -> dict[str, Any]:
    changes = {k: v for k, v in body.model_dump(include=set(ops.FLAGS)).items() if v is not None}
    try:
        return ops.set_flags(session, user, body.room_ids, body.date, _shift(body.shift), changes)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
