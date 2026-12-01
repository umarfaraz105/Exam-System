"""Room administration: usable-capacity override and per-session availability (defaults: every room available,
capacity = rows x columns). Real availability data can be loaded into these tables later without engine changes."""

from datetime import date
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.models import Block, Building, PlanStatus, Room, RoomAvailability, SeatingPlan, Shift, User
from app.modules.audit import service as audit


def _full(r: Room) -> int:
    return r.rows * r.columns


def _check_capacity(r: Room, v: int | None) -> None:
    if v is not None and not 0 <= v <= _full(r):
        raise ValueError(
            f"usable_capacity must be between 0 and {_full(r)} (rows x columns) or empty"
        )


def _clamp_capacity(r: Room, v: int | None) -> int | None:
    """Clamp usable_capacity to [0, rows × columns]. If above max, silently reduce to max."""
    if v is None:
        return None
    return max(0, min(v, _full(r)))


def list_rooms(session: Session, inst: int) -> list[dict[str, Any]]:
    q = (
        select(Room, Building.name)
        .join(Building, Building.id == Room.building_id)
        .where(Room.institution_id == inst)
        .order_by(Building.name, Room.room_no)
    )
    return [
        {
            "id": r.id,
            "building": b,
            "room_no": r.room_no,
            "rows": r.rows,
            "columns": r.columns,
            "capacity": _full(r),
            "usable_capacity": r.usable_capacity,
            "effective_capacity": _full(r) if r.usable_capacity is None else r.usable_capacity,
        }
        for r, b in session.execute(q)
    ]


def _flag_plans_stale(
    session: Session, inst: int, reason: str, d: date | None = None, sh: Shift | None = None
) -> int:
    """Flag confirmed plans stale (seats are kept; the admin regenerates). Limited to a session when given."""
    q = select(SeatingPlan.id).where(
        SeatingPlan.institution_id == inst, SeatingPlan.status == PlanStatus.CONFIRMED
    )
    if d is not None and sh is not None:
        q = q.where(
            SeatingPlan.id.in_(
                select(Block.plan_id).where(
                    Block.institution_id == inst,
                    Block.exam_date == d,
                    Block.shift == sh,
                    Block.plan_id.is_not(None),
                )
            )
        )
    ids = list(session.scalars(q))
    if ids:
        session.execute(
            update(SeatingPlan)
            .where(SeatingPlan.id.in_(ids))
            .values(stale=True, stale_reason=reason)
        )
        from app.modules.duty import service as duty  # local import: duty depends on seating

        duty.mark_stale(session, inst, f"Seating is out of date: {reason}")
    return len(ids)


def update_room(
    session: Session, user: User, room_id: int, usable_capacity: int | None
) -> dict[str, Any]:
    r = session.get(Room, room_id)
    if r is None or r.institution_id != user.institution_id:
        raise LookupError("Room not found")
    # Clamp to valid range instead of raising an error
    usable_capacity = _clamp_capacity(r, usable_capacity)
    before = {"usable_capacity": r.usable_capacity}
    r.usable_capacity = usable_capacity
    audit.record(
        session,
        user,
        "room.usable_capacity",
        f"room:{r.id}:{r.room_no}",
        before,
        {"usable_capacity": usable_capacity},
    )
    flagged = _flag_plans_stale(
        session, user.institution_id, f"Usable capacity of room {r.room_no} changed"
    )
    session.commit()
    return {"id": r.id, "usable_capacity": usable_capacity, "plans_flagged_stale": flagged}


def session_availability(session: Session, inst: int, d: date, sh: Shift) -> list[dict[str, Any]]:
    """Every room with its effective availability/capacity for one session and where that value comes from."""
    ex = {
        a.room_id: a
        for a in session.scalars(
            select(RoomAvailability).where(
                RoomAvailability.institution_id == inst,
                RoomAvailability.exam_date == d,
                RoomAvailability.shift == sh,
            )
        )
    }
    out = []
    for room in list_rooms(session, inst):
        a = ex.get(room["id"])
        usable = (
            a.usable_capacity
            if a is not None and a.usable_capacity is not None
            else room["usable_capacity"]
        )
        out.append(
            {
                **room,
                "available": True if a is None else a.available,
                "session_usable_capacity": None if a is None else a.usable_capacity,
                "note": None if a is None else a.note,
                "effective_capacity": room["capacity"] if usable is None else usable,
                "source": "session"
                if a is not None
                else ("room" if room["usable_capacity"] is not None else "default"),
            }
        )
    return out


def set_availability(
    session: Session,
    user: User,
    room_id: int,
    d: date,
    sh: Shift,
    available: bool,
    usable_capacity: int | None,
    note: str | None,
) -> dict[str, Any]:
    """Upsert the exception row; available + no override + no note resets the room to the default (row removed)."""
    r = session.get(Room, room_id)
    if r is None or r.institution_id != user.institution_id:
        raise LookupError("Room not found")
    # Clamp to valid range instead of raising an error
    usable_capacity = _clamp_capacity(r, usable_capacity)
    row = session.scalar(
        select(RoomAvailability).where(
            RoomAvailability.room_id == room_id,
            RoomAvailability.exam_date == d,
            RoomAvailability.shift == sh,
        )
    )
    before = (
        None
        if row is None
        else {"available": row.available, "usable_capacity": row.usable_capacity, "note": row.note}
    )
    reset = available and usable_capacity is None and not note
    if reset:
        if row is not None:
            session.delete(row)
    elif row is None:
        session.add(
            RoomAvailability(
                institution_id=user.institution_id,
                room_id=room_id,
                exam_date=d,
                shift=sh,
                available=available,
                usable_capacity=usable_capacity,
                note=note,
                updated_by=user.id,
            )
        )
    else:
        row.available, row.usable_capacity, row.note, row.updated_by = (
            available,
            usable_capacity,
            note,
            user.id,
        )
    after = (
        None
        if reset
        else {"available": available, "usable_capacity": usable_capacity, "note": note}
    )
    audit.record(
        session, user, "room.availability", f"room:{r.id}:{r.room_no}:{d}:{sh.value}", before, after
    )
    flagged = _flag_plans_stale(
        session,
        user.institution_id,
        f"Availability of room {r.room_no} changed for {d} {sh.value}",
        d,
        sh,
    )
    session.commit()
    return {
        "room_id": room_id,
        "date": d.isoformat(),
        "shift": sh.value,
        "reset_to_default": reset,
        "plans_flagged_stale": flagged,
    }


# ---------------- hall inventory: add / edit layout / delete, availability map ----------------


def _building(session: Session, inst: int, name: str) -> Building:
    b = session.scalar(
        select(Building).where(Building.institution_id == inst, Building.name == name)
    )
    if b is None:
        b = Building(institution_id=inst, name=name)
        session.add(b)
        session.flush()
    return b


def _check_layout(rows: int, columns: int) -> None:
    if not (1 <= rows <= 50 and 1 <= columns <= 50):
        raise ValueError("rows and columns must each be between 1 and 50")


def create_room(
    session: Session,
    user: User,
    building: str,
    room_no: str,
    rows: int,
    columns: int,
    usable: int | None,
) -> dict[str, Any]:
    """Add an exam hall. Room numbers are unique within a building. Audited."""
    inst = user.institution_id
    building, room_no = building.strip(), room_no.strip().upper()
    if not building or not room_no:
        raise ValueError("building and room number are required")
    _check_layout(rows, columns)
    b = _building(session, inst, building)
    if session.scalar(select(Room.id).where(Room.building_id == b.id, Room.room_no == room_no)):
        raise ValueError(f"Room {room_no} already exists in {building}")
    r = Room(
        institution_id=inst,
        room_no=room_no,
        building_id=b.id,
        rows=rows,
        columns=columns,
        capacity=rows * columns,
    )
    _check_capacity(r, usable)
    r.usable_capacity = usable
    session.add(r)
    session.flush()
    audit.record(
        session,
        user,
        "room.create",
        f"room:{r.id}:{room_no}",
        None,
        {"building": building, "rows": rows, "columns": columns, "usable_capacity": usable},
    )
    session.commit()
    return {"id": r.id, "room_no": room_no, "building": building}


def _in_use(session: Session, room_id: int) -> bool:
    return session.scalar(select(Block.id).where(Block.room_id == room_id).limit(1)) is not None


def edit_layout(
    session: Session, user: User, room_id: int, building: str, room_no: str, rows: int, columns: int
) -> dict[str, Any]:
    """Change a hall's building, number or grid. The grid cannot change while seating uses the room."""
    r = session.get(Room, room_id)
    if r is None or r.institution_id != user.institution_id:
        raise LookupError("Room not found")
    _check_layout(rows, columns)
    if (rows, columns) != (r.rows, r.columns) and _in_use(session, r.id):
        raise PermissionError(
            "Seating already uses this room; its grid cannot change. Clear or regenerate seating first."
        )
    b = _building(session, user.institution_id, building.strip())
    room_no = room_no.strip().upper()
    clash = session.scalar(
        select(Room.id).where(Room.building_id == b.id, Room.room_no == room_no, Room.id != r.id)
    )
    if clash:
        raise ValueError(f"Room {room_no} already exists in {b.name}")
    before = {
        "building_id": r.building_id,
        "room_no": r.room_no,
        "rows": r.rows,
        "columns": r.columns,
    }
    r.building_id, r.room_no, r.rows, r.columns, r.capacity = (
        b.id,
        room_no,
        rows,
        columns,
        rows * columns,
    )
    if r.usable_capacity is not None and r.usable_capacity > rows * columns:
        r.usable_capacity = rows * columns
    audit.record(
        session,
        user,
        "room.update",
        f"room:{r.id}:{room_no}",
        before,
        {"building_id": b.id, "room_no": room_no, "rows": rows, "columns": columns},
    )
    session.commit()
    return {"id": r.id, "room_no": room_no, "building": b.name, "rows": rows, "columns": columns}


def delete_room(session: Session, user: User, room_id: int) -> dict[str, Any]:
    r = session.get(Room, room_id)
    if r is None or r.institution_id != user.institution_id:
        raise LookupError("Room not found")
    if _in_use(session, r.id):
        raise PermissionError(
            "Seating uses this room, so it cannot be deleted. Mark it unavailable for a session instead."
        )
    session.execute(delete(RoomAvailability).where(RoomAvailability.room_id == r.id))
    audit.record(
        session,
        user,
        "room.delete",
        f"room:{r.id}:{r.room_no}",
        {"rows": r.rows, "columns": r.columns},
        None,
    )
    session.delete(r)
    session.commit()
    return {"deleted": room_id}


def availability_map(
    session: Session, inst: int, academic_year: str, limit: int = 10
) -> dict[str, Any]:
    """Per room, availability in each published exam session of the year (first `limit` sessions)."""
    from app.models import Exam  # local: keep the module's import list focused on rooms

    sess = session.execute(
        select(Exam.date, Exam.shift)
        .where(Exam.institution_id == inst, Exam.academic_year == academic_year)
        .distinct()
        .order_by(Exam.date, Exam.shift)
        .limit(limit)
    ).all()
    keys = [(d, sh) for d, sh in sess]
    off: set[tuple[int, date, Shift]] = set()
    if keys:
        for rid, d, sh in session.execute(
            select(
                RoomAvailability.room_id, RoomAvailability.exam_date, RoomAvailability.shift
            ).where(
                RoomAvailability.institution_id == inst,
                RoomAvailability.available.is_(False),
                RoomAvailability.exam_date.in_({d for d, _ in keys}),
            )
        ):
            off.add((rid, d, sh))
    room_ids = list(session.scalars(select(Room.id).where(Room.institution_id == inst)))
    return {
        "sessions": [
            {"date": d.isoformat(), "session": "FN" if sh == Shift.MORNING else "AN"}
            for d, sh in keys
        ],
        "rooms": {str(rid): [(rid, d, sh) not in off for d, sh in keys] for rid in room_ids},
    }
