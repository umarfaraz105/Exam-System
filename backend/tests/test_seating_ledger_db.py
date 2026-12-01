"""Phase 12B DB tests: room ledger claims across semester plans, free seats, and per-semester signatures.

Uses the conftest in-memory database, following tests/test_seating_phase4a.py. These tests were written in
an environment without SQLAlchemy, so they have NOT been run; run them in CI before relying on them.
Dates and the academic year are far in the future so seeded data does not interfere.
"""

from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Block,
    Building,
    PlanStatus,
    Role,
    Room,
    SeatAssignment,
    SeatingPlan,
    Shift,
    Student,
    User,
)
from app.modules.seating import ledger, service

YEAR = "2041-42"
DAY = date(2041, 12, 1)


@pytest.fixture
def room_40(db: Session):  # type: ignore[no-untyped-def]
    """A fresh room with 5 x 8 = 40 seats (no override), in a fresh building."""
    b = Building(institution_id=1, name="Ledger Test Block")
    db.add(b)
    db.flush()
    r = Room(institution_id=1, room_no="LT-1", building_id=b.id, rows=5, columns=8, capacity=40)
    db.add(r)
    db.flush()
    return r


def _admin(db: Session) -> User:
    u = db.scalars(select(User).where(User.role == Role.ADMIN)).first()
    assert u is not None
    return u


def _usn(db: Session) -> str:
    s = db.scalars(select(Student)).first()
    assert s is not None
    return s.usn


def _confirmed_plan(
    db: Session, scope: str, room: Room, seats: int, day: date = DAY
) -> SeatingPlan:
    """A confirmed plan with one block in ``room`` holding ``seats`` seat rows."""
    plan = SeatingPlan(
        institution_id=1,
        academic_year=YEAR,
        scope=scope,
        status=PlanStatus.CONFIRMED,
        created_by=_admin(db).id,
    )
    db.add(plan)
    db.flush()
    blk = Block(
        institution_id=1,
        exam_date=day,
        shift=Shift.MORNING,
        room_id=room.id,
        block_no=1,
        plan_id=plan.id,
    )
    db.add(blk)
    db.flush()
    usn, code = _usn(db), _course(db)
    for i in range(seats):
        db.add(
            SeatAssignment(
                institution_id=1, block_id=blk.id, usn=usn, course_code=code, row=i // 8, col=i % 8
            )
        )
    db.flush()
    return plan


def _course(db: Session) -> str:
    from app.models import Course

    c = db.scalars(select(Course)).first()
    assert c is not None
    return c.course_code


def _draft_plan(db: Session, scope: str) -> SeatingPlan:
    plan = SeatingPlan(
        institution_id=1,
        academic_year=YEAR,
        scope=scope,
        status=PlanStatus.READY,
        created_by=_admin(db).id,
    )
    db.add(plan)
    db.flush()
    return plan


def test_other_semester_claims_reduce_what_a_new_plan_can_use(db: Session, room_40: Room) -> None:
    _confirmed_plan(db, scope="1", room=room_40, seats=25)
    new = _draft_plan(db, scope="2")
    claimed = service._claimed_by_other_plans(db, new, [DAY])
    assert claimed == {(room_40.id, DAY, Shift.MORNING): 25}

    free = service.free_rooms(db, 1, DAY, Shift.MORNING)
    by_room = {row["room_id"]: row["free_seats"] for row in free}
    assert by_room[room_40.id] == 15


def test_same_scope_claims_are_not_counted_for_replanning(db: Session, room_40: Room) -> None:
    # A plan replaces blocks of its own scope at confirm, so those must not reduce its own capacity.
    _confirmed_plan(db, scope="1", room=room_40, seats=25)
    same = _draft_plan(db, scope="1")
    assert service._claimed_by_other_plans(db, same, [DAY]) == {}


def test_combined_seats_over_capacity_is_a_clash_naming_both_plans(
    db: Session, room_40: Room
) -> None:
    a = _confirmed_plan(db, scope="1", room=room_40, seats=25)
    claims = [
        ledger.Claim(room_40.id, DAY, "MORNING", 25, plan_id=a.id),
        ledger.Claim(room_40.id, DAY, "MORNING", 20, plan_id=999),
    ]
    clashes = ledger.find_clashes(claims, service._capacity_fn(db, 1, [DAY]))
    assert len(clashes) == 1
    assert clashes[0].needed == 45 and clashes[0].capacity == 40
    assert a.id in clashes[0].plan_ids


def test_signature_only_changes_when_another_semester_has_a_confirmed_plan(
    db: Session, room_40: Room
) -> None:
    assert service.others_signature(db, 1, YEAR, "1") == ""
    base = service.plan_signature(db, 1, YEAR, "1")
    _confirmed_plan(db, scope="2", room=room_40, seats=10)
    assert service.others_signature(db, 1, YEAR, "1") != ""
    assert service.plan_signature(db, 1, YEAR, "1") != base
