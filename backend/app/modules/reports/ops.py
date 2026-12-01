"""Exam Office operations checklist (STAFF portal): per hall and session, is the hall set up, are the seating chart and
attendance sheet printed. Halls come from the confirmed seating (blocks); the checklist lives in `hall_readiness`."""

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Block,
    Building,
    DutyPlan,
    DutyPlanStatus,
    HallReadiness,
    Room,
    SeatAssignment,
    Shift,
    User,
)
from app.modules.audit import service as audit
from app.modules.reports.service import SHIFT_CODE, confirmed_plan

FLAGS = ("ready", "seating_printed", "attendance_printed")


def sessions(session: Session, inst: int, year: str) -> list[dict[str, Any]]:
    from app.core.cycle import is_cycle_accessible
    from app.models import Role

    if not is_cycle_accessible(session, inst, year, Role.STAFF):
        return []

    plan = confirmed_plan(session, inst, year)
    if plan is None:
        return []
    rows = session.execute(
        select(Block.exam_date, Block.shift, func.count())
        .where(Block.plan_id == plan.id)
        .group_by(Block.exam_date, Block.shift)
        .order_by(Block.exam_date, Block.shift)
    ).all()
    return [{"date": d.isoformat(), "session": SHIFT_CODE[sh], "halls": n} for d, sh, n in rows]


def overview(session: Session, inst: int, year: str, day: date, shift: Shift) -> dict[str, Any]:
    from app.core.cycle import is_cycle_accessible
    from app.models import Role

    if not is_cycle_accessible(session, inst, year, Role.STAFF):
        return {"halls": [], "duty_plan": None}

    plan = confirmed_plan(session, inst, year)
    halls: list[dict[str, Any]] = []
    if plan is not None:
        q = (
            select(
                Block.id,
                Block.block_no,
                Room.id,
                Room.room_no,
                Building.name,
                Room.rows * Room.columns,
                func.count(SeatAssignment.id),
            )
            .join(Room, Room.id == Block.room_id)
            .join(Building, Building.id == Room.building_id)
            .outerjoin(SeatAssignment, SeatAssignment.block_id == Block.id)
            .where(Block.plan_id == plan.id, Block.exam_date == day, Block.shift == shift)
            .group_by(
                Block.id,
                Block.block_no,
                Room.id,
                Room.room_no,
                Building.name,
                Room.rows,
                Room.columns,
            )
            .order_by(Block.block_no)
        )
        state = {
            h.room_id: h
            for h in session.scalars(
                select(HallReadiness).where(
                    HallReadiness.institution_id == inst,
                    HallReadiness.exam_date == day,
                    HallReadiness.shift == shift,
                )
            )
        }
        for bid, bno, rid, rno, bname, seats, students in session.execute(q):
            h = state.get(rid)
            halls.append(
                {
                    "block_id": bid,
                    "block_no": bno,
                    "room_id": rid,
                    "room_no": rno,
                    "building": bname,
                    "seats": seats,
                    "students": students,
                    **{f: bool(h and getattr(h, f)) for f in FLAGS},
                }
            )
    duty = session.scalar(
        select(DutyPlan)
        .where(
            DutyPlan.institution_id == inst,
            DutyPlan.academic_year == year,
            DutyPlan.status == DutyPlanStatus.PUBLISHED,
        )
        .order_by(DutyPlan.id.desc())
        .limit(1)
    )
    n = len(halls)
    return {
        "date": day.isoformat(),
        "session": SHIFT_CODE[shift],
        "seating_confirmed": plan is not None,
        "stats": {
            "halls": n,
            "ready": sum(h["ready"] for h in halls),
            "seating_printed": sum(h["seating_printed"] for h in halls),
            "attendance_printed": sum(h["attendance_printed"] for h in halls),
            "students": sum(h["students"] for h in halls),
            "duty_roster": "PUBLISHED"
            if duty and not duty.stale
            else "STALE"
            if duty
            else "NOT_PUBLISHED",
        },
        "halls": halls,
    }


def set_flags(
    session: Session,
    user: User,
    room_ids: list[int],
    day: date,
    shift: Shift,
    changes: dict[str, bool],
) -> dict[str, Any]:
    """Set checklist flags for one or more halls of a session (upsert). Audited as one action."""
    bad = [k for k in changes if k not in FLAGS]
    if bad or not changes:
        raise ValueError(f"flags must be among {', '.join(FLAGS)}")
    rooms = set(
        session.scalars(
            select(Room.id).where(Room.id.in_(room_ids), Room.institution_id == user.institution_id)
        )
    )
    if len(rooms) != len(set(room_ids)):
        raise LookupError("Unknown room")
    existing = {
        h.room_id: h
        for h in session.scalars(
            select(HallReadiness).where(
                HallReadiness.room_id.in_(rooms),
                HallReadiness.exam_date == day,
                HallReadiness.shift == shift,
            )
        )
    }
    for rid in rooms:
        h = existing.get(rid)
        if h is None:
            h = HallReadiness(
                institution_id=user.institution_id, room_id=rid, exam_date=day, shift=shift
            )
            session.add(h)
        for k, v in changes.items():
            setattr(h, k, v)
        h.updated_by = user.id
    audit.record(
        session,
        user,
        "ops.hall_update",
        f"session:{day.isoformat()}:{SHIFT_CODE[shift]}",
        None,
        {"rooms": sorted(rooms), **changes},
    )
    session.commit()
    return {"updated": len(rooms), **changes}
