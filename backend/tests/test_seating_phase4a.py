"""Phase 4a: soft branch rule, empty-seat report, last-resort toggle, room availability / usable capacity."""

import csv
import io
from datetime import date, time

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    Block,
    Course,
    CourseRegistration,
    Exam,
    PlanStatus,
    Room,
    RoomAvailability,
    RuleConfig,
    SeatAssignment,
    SeatingPlan,
    Shift,
    Student,
)
from app.modules.seating import engine, service
from app.modules.timetable import service as tt
from tests.conftest import login
from tests.test_seating import publish_timetable

API = "/api/v1"
ADMIN, FAC, STU = "examsection@demo.edu", "faculty10@demo.edu", "1ke23cs001@demo.edu"
YEAR = "2025-26"
SOLO = "2040-41"
SOLO_DAY = date(2026, 12, 1)


@pytest.fixture
def solo(client, db: Session):  # type: ignore[no-untyped-def]
    """An isolated year with ONE course of 100 students in one session (the classic 'single course left' case)."""
    db.add(Course(institution_id=1, course_code="ZZ100", name="Solo", department="CSE", credits=3))
    db.flush()
    for n in range(1, 101):
        db.add(
            CourseRegistration(
                institution_id=1,
                usn=f"1KE23CS{n:03d}",
                course_code="ZZ100",
                semester=5,
                academic_year=SOLO,
            )
        )
    db.add(
        Exam(
            institution_id=1,
            course_code="ZZ100",
            date=SOLO_DAY,
            shift=Shift.MORNING,
            start_time=time(9, 30),
            end_time=time(12, 30),
            duration_hours=3.0,
            max_marks=100,
            status="PUBLISHED",
            academic_year=SOLO,
        )
    )
    db.commit()
    yield login(client, ADMIN)
    db.rollback()
    db.execute(delete(SeatAssignment).where(SeatAssignment.course_code == "ZZ100"))
    db.execute(delete(Block).where(Block.exam_date == SOLO_DAY))
    db.execute(delete(SeatingPlan).where(SeatingPlan.academic_year == SOLO))
    db.execute(delete(RoomAvailability))
    db.execute(update(Room).values(usable_capacity=None))
    db.execute(delete(RuleConfig).where(RuleConfig.key.like("seating.%")))
    db.execute(delete(Exam).where(Exam.academic_year == SOLO))
    db.execute(delete(CourseRegistration).where(CourseRegistration.academic_year == SOLO))
    db.execute(delete(Course).where(Course.course_code == "ZZ100"))
    db.commit()


def put_rule(client, h, key: str, value: str) -> None:  # type: ignore[no-untyped-def]
    assert (
        client.put(f"{API}/admin/rules/{key}", headers=h, json={"value": value}).status_code == 200
    )


def plan_for(client, h, year: str):  # type: ignore[no-untyped-def]
    r = client.post(f"{API}/seating/plans", headers=h, json={"academic_year": year})
    assert r.status_code == 202, r.text
    return client.get(f"{API}/seating/plans/{r.json()['id']}", headers=h).json()


def same_course_pairs_in_db(db: Session, day: date) -> int:
    n = 0
    for b in db.scalars(select(Block).where(Block.exam_date == day)):
        seats = db.execute(
            select(
                SeatAssignment.usn,
                SeatAssignment.course_code,
                SeatAssignment.row,
                SeatAssignment.col,
            ).where(SeatAssignment.block_id == b.id)
        ).all()
        n += engine.neighbours_same_course(
            engine.BlockPlan(b.block_no, engine.RoomSpec(0, "", 0, 0), list(seats))
        )
    return n


# ---------------- last resort: default OFF, flagged + audited when ON ----------------


def test_default_is_strict_session_does_not_fit_and_advice_names_the_options(
    client, db, solo
) -> None:  # type: ignore[no-untyped-def]
    h = solo
    put_rule(client, h, "seating.max_blocks_per_session", "4")
    plan = plan_for(client, h, SOLO)
    s = plan["summary"]["sessions"][0]
    assert plan["summary"]["ok"] is False and s["blocks_needed"] == 5 and s["blocks_available"] == 4
    assert "add 1 more room" in s["explanation"] and "last resort" in s["explanation"]
    assert plan["summary"]["settings"]["allow_same_course_adjacency_last_resort"] is False
    kinds = {
        x["kind"]
        for x in client.get(f"{API}/seating/plans/{plan['id']}/report", headers=h).json()[
            "suggestions"
        ]
    }
    assert {"ADD_ROOMS", "LAST_RESORT"} <= kinds
    assert client.post(f"{API}/seating/plans/{plan['id']}/confirm", headers=h).status_code == 409
    # a strict plan never records a last-resort audit entry
    pid = f"seating_plan:{plan['id']}"
    assert (
        db.scalar(
            select(AuditLog.id).where(
                AuditLog.action == "seating.last_resort_adjacency", AuditLog.entity == pid
            )
        )
        is None
    )


def test_last_resort_on_flags_every_pair_and_writes_the_audit_log(
    client, db: Session, solo
) -> None:  # type: ignore[no-untyped-def]
    h = solo
    put_rule(client, h, "seating.max_blocks_per_session", "4")
    put_rule(client, h, "seating.allow_same_course_adjacency_last_resort", "true")
    before = db.scalars(
        select(AuditLog.id).where(AuditLog.action == "seating.last_resort_adjacency")
    ).all()
    plan = plan_for(client, h, SOLO)
    s = plan["summary"]["sessions"][0]
    assert plan["summary"]["ok"] and s["last_resort_used"] is True and s["blocks_needed"] == 3
    n = s["last_resort_adjacencies"]
    assert n > 0 and plan["summary"]["totals"]["last_resort_adjacencies"] == n
    rep = client.get(
        f"{API}/seating/plans/{plan['id']}/report/last_resort?size=500", headers=h
    ).json()
    assert rep["total"] == n and rep["items"][0]["course"] == "ZZ100"
    assert {
        "building",
        "room_no",
        "block_no",
        "seat_a",
        "seat_b",
        "usn_a",
        "usn_b",
        "session",
    } <= set(rep["items"][0])
    db.expire_all()
    new = [
        a
        for a in db.scalars(
            select(AuditLog).where(AuditLog.action == "seating.last_resort_adjacency")
        )
        if a.id not in before
    ]
    assert len(new) == 1 and new[0].after["same_course_adjacent_pairs"] == n
    c = client.post(f"{API}/seating/plans/{plan['id']}/confirm", headers=h)
    assert c.status_code == 200, c.text
    db.expire_all()
    assert same_course_pairs_in_db(db, SOLO_DAY) == n  # what is stored is exactly what was reported
    conf = db.scalars(
        select(AuditLog)
        .where(AuditLog.action == "seating.plan.confirm")
        .order_by(AuditLog.id.desc())
    ).first()
    assert conf is not None and conf.after["last_resort_adjacencies"] == n
    assert (
        client.get(f"{API}/seating/plans/{plan['id']}/report", headers=h).json()["totals"][
            "last_resort"
        ]
        == n
    )


def test_last_resort_does_nothing_when_the_session_fits(client, db: Session, solo) -> None:  # type: ignore[no-untyped-def]
    h = solo
    put_rule(
        client, h, "seating.allow_same_course_adjacency_last_resort", "true"
    )  # ON, but 5 rooms are available
    plan = plan_for(client, h, SOLO)
    s = plan["summary"]["sessions"][0]
    assert (
        plan["summary"]["ok"]
        and s["last_resort_used"] is False
        and s["last_resort_adjacencies"] == 0
    )
    assert client.post(f"{API}/seating/plans/{plan['id']}/confirm", headers=h).status_code == 200
    db.expire_all()
    assert (
        same_course_pairs_in_db(db, SOLO_DAY) == 0
    )  # the hard rule held: it is only a LAST resort


# ---------------- empty seats: reported per hall and session, with reasons and fixes ----------------


def test_empty_seats_are_reported_per_hall_with_reasons(client, solo) -> None:  # type: ignore[no-untyped-def]
    h = solo
    plan = plan_for(client, h, SOLO)
    assert plan["summary"]["ok"]
    s = plan["summary"]["sessions"][0]
    assert s["students"] == 100 and s["blocks_needed"] == 5 and s["wasted_seats"] > 0
    rows = client.get(f"{API}/seating/plans/{plan['id']}/report/empty_seats", headers=h).json()[
        "items"
    ]
    assert len(rows) == 5 and all(
        r["session"] == "FN" and r["date"] == SOLO_DAY.isoformat() for r in rows
    )
    for r in rows:
        assert (
            r["seated"] + r["empty"] == 48
            and r["no_partner"] + r["tail"] + r["unusable"] == r["empty"]
        )
        assert r["building"] and r["room_no"] and r["grid"] == "6x8" and r["reasons"]
    assert any("only one course (ZZ100)" in x for r in rows for x in r["reasons"])
    assert any("end of the last block" in x for r in rows for x in r["reasons"])
    over = client.get(f"{API}/seating/plans/{plan['id']}/report", headers=h).json()
    assert over["totals"]["empty_seat_total"] == sum(r["empty"] for r in rows) == 5 * 48 - 100
    assert any(
        x["kind"] == "MOVE_COURSE" and "Move a smaller course" in x["text"]
        for x in over["suggestions"]
    )


def test_report_csv_downloads(client, solo) -> None:  # type: ignore[no-untyped-def]
    h = solo
    plan = plan_for(client, h, SOLO)
    r = client.get(f"{API}/seating/plans/{plan['id']}/report/empty_seats.csv", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.text)))
    assert (
        rows[0][:6] == ["date", "session", "block_no", "building", "room_no", "grid"]
        and len(rows) == 6
    )
    assert (
        client.get(f"{API}/seating/plans/{plan['id']}/report/nope.csv", headers=h).status_code
        == 404
    )
    assert client.get(f"{API}/seating/plans/{plan['id']}/report/nope", headers=h).status_code == 404


def test_report_is_admin_only(client, solo) -> None:  # type: ignore[no-untyped-def]
    plan = plan_for(client, solo, SOLO)
    for who in (FAC, STU):
        h = login(client, who)
        assert client.get(f"{API}/seating/plans/{plan['id']}/report", headers=h).status_code == 403
        assert (
            client.get(
                f"{API}/seating/plans/{plan['id']}/report/same_branch.csv", headers=h
            ).status_code
            == 403
        )
    assert client.get(f"{API}/seating/plans/{plan['id']}/report").status_code == 401


# ---------------- soft branch rule: listed in full, tunable, never forbidden ----------------


def test_same_branch_report_matches_the_stored_plan_and_rule_is_tunable(
    client, db: Session
) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    publish_timetable(client, h)
    branch = dict(db.execute(select(Student.usn, Student.branch)).all())

    def run() -> tuple[dict, int]:  # type: ignore[type-arg]
        plan = plan_for(client, h, YEAR)
        assert plan["summary"]["ok"]
        rep = client.get(
            f"{API}/seating/plans/{plan['id']}/report/same_branch?size=500", headers=h
        ).json()
        db.expire_all()
        data = service.load_plan_data(db.get(SeatingPlan, plan["id"]))["sessions"]  # type: ignore[arg-type]
        recount = hard = 0
        for sess in data.values():
            for b in sess["blocks"]:
                bp = engine.BlockPlan(
                    b["block_no"], engine.RoomSpec(0, "", 0, 0), [tuple(x) for x in b["seats"]]
                )  # type: ignore[misc]
                recount += engine.neighbours_same_branch(bp, branch)
                hard += engine.neighbours_same_course(bp)
        assert (
            hard == 0
        )  # same-course neighbours never appear (HARD) whatever the soft settings are
        assert rep["total"] == recount == plan["summary"]["totals"]["same_branch_adjacencies"]
        return rep, recount

    try:
        rep_on, on = run()
        if rep_on["items"]:
            it = rep_on["items"][0]
            assert {
                "date",
                "session",
                "building",
                "room_no",
                "block_no",
                "branch",
                "seat_a",
                "seat_b",
            } <= set(it)
        put_rule(client, h, "seating.minimize_same_branch", "false")
        _, off = run()
        assert on <= off  # minimising never makes it worse than ignoring the soft rule
        put_rule(client, h, "seating.minimize_same_branch", "true")
        put_rule(client, h, "seating.branch_penalty_weight", "0")
        _, w0 = run()
        put_rule(client, h, "seating.branch_penalty_weight", "5")
        _, w5 = run()
    finally:
        put_rule(client, h, "seating.minimize_same_branch", "true")
        put_rule(client, h, "seating.branch_penalty_weight", "1.0")


def test_rule_settings_are_exposed_with_defaults(client) -> None:  # type: ignore[no-untyped-def]
    r = client.get(f"{API}/admin/rules", headers=login(client, ADMIN)).json()
    assert r["seating.minimize_same_branch"]["value"] in ("true", "false")
    assert "seating.branch_penalty_weight" in r and "seating.prefer_mixed_departments" not in r
    assert r["seating.allow_same_course_adjacency_last_resort"]["description"].startswith(
        "Allow same-course"
    )


# ---------------- room availability + usable capacity ----------------


def test_rooms_api_rbac_and_defaults(client, db: Session, solo) -> None:  # type: ignore[no-untyped-def]
    h = solo
    rooms = client.get(f"{API}/admin/rooms", headers=h).json()
    assert len(rooms) == 24 and rooms[0]["capacity"] == 48 and rooms[0]["usable_capacity"] is None
    av = client.get(f"{API}/admin/rooms/availability?day={SOLO_DAY}&shift=FN", headers=h).json()
    assert all(
        r["available"] is True and r["source"] == "default" and r["effective_capacity"] == 48
        for r in av
    )
    rid = rooms[0]["id"]
    body = {"date": SOLO_DAY.isoformat(), "shift": "FN", "available": False}
    for who in (FAC, STU):
        lo = login(client, who)
        assert client.get(f"{API}/admin/rooms", headers=lo).status_code == 403
        assert (
            client.put(
                f"{API}/admin/rooms/{rid}", headers=lo, json={"usable_capacity": 10}
            ).status_code
            == 403
        )
        assert (
            client.put(f"{API}/admin/rooms/{rid}/availability", headers=lo, json=body).status_code
            == 403
        )
        assert (
            client.get(
                f"{API}/admin/rooms/availability?day={SOLO_DAY}&shift=FN", headers=lo
            ).status_code
            == 403
        )
    assert client.get(f"{API}/admin/rooms").status_code == 401


def test_room_validation(client, solo) -> None:  # type: ignore[no-untyped-def]
    h = solo
    rid = client.get(f"{API}/admin/rooms", headers=h).json()[0]["id"]
    assert (
        client.put(f"{API}/admin/rooms/{rid}", headers=h, json={"usable_capacity": 49}).status_code
        == 422
    )
    assert (
        client.put(f"{API}/admin/rooms/{rid}", headers=h, json={"usable_capacity": -1}).status_code
        == 422
    )
    assert (
        client.put(f"{API}/admin/rooms/999999", headers=h, json={"usable_capacity": 5}).status_code
        == 404
    )
    bad = {"date": SOLO_DAY.isoformat(), "shift": "FN", "available": True, "usable_capacity": 99}
    assert (
        client.put(f"{API}/admin/rooms/{rid}/availability", headers=h, json=bad).status_code == 422
    )
    assert (
        client.put(
            f"{API}/admin/rooms/{rid}/availability",
            headers=h,
            json={**bad, "usable_capacity": 5, "shift": "XX"},
        ).status_code
        == 422
    )


def test_unavailable_room_is_skipped_for_that_session_only(client, db: Session, solo) -> None:  # type: ignore[no-untyped-def]
    h = solo
    rooms = client.get(f"{API}/admin/rooms", headers=h).json()
    first, second = rooms[0], rooms[1]
    r = client.put(
        f"{API}/admin/rooms/{first['id']}/availability",
        headers=h,
        json={
            "date": SOLO_DAY.isoformat(),
            "shift": "FN",
            "available": False,
            "note": "Ceiling repair",
        },
    )
    assert r.status_code == 200 and r.json()["reset_to_default"] is False
    av = {
        x["id"]: x
        for x in client.get(
            f"{API}/admin/rooms/availability?day={SOLO_DAY}&shift=FN", headers=h
        ).json()
    }
    assert av[first["id"]]["available"] is False and av[first["id"]]["source"] == "session"
    assert av[first["id"]]["note"] == "Ceiling repair"
    other_session = client.get(
        f"{API}/admin/rooms/availability?day={SOLO_DAY}&shift=AN", headers=h
    ).json()
    assert all(x["available"] for x in other_session)  # other sessions untouched
    plan = plan_for(client, h, SOLO)
    data = service.load_plan_data(db.get(SeatingPlan, plan["id"]))["sessions"]  # type: ignore[arg-type]
    rooms_used = [b["room_id"] for b in data[f"{SOLO_DAY.isoformat()}|MORNING"]["blocks"]]
    assert first["id"] not in rooms_used and rooms_used[0] == second["id"] and len(rooms_used) == 5
    # reset to default removes the exception
    r = client.put(
        f"{API}/admin/rooms/{first['id']}/availability",
        headers=h,
        json={"date": SOLO_DAY.isoformat(), "shift": "FN", "available": True},
    )
    assert r.json()["reset_to_default"] is True
    assert db.scalar(select(RoomAvailability.id)) is None
    acts = [
        a.action for a in db.scalars(select(AuditLog).where(AuditLog.action == "room.availability"))
    ]
    assert len(acts) >= 2


def test_usable_capacity_blocks_benches_and_is_reported(client, db: Session, solo) -> None:  # type: ignore[no-untyped-def]
    h = solo
    rooms = client.get(f"{API}/admin/rooms", headers=h).json()
    assert (
        client.put(
            f"{API}/admin/rooms/{rooms[0]['id']}", headers=h, json={"usable_capacity": 20}
        ).status_code
        == 200
    )
    # a session-level override beats the room-level one
    client.put(
        f"{API}/admin/rooms/{rooms[1]['id']}/availability",
        headers=h,
        json={
            "date": SOLO_DAY.isoformat(),
            "shift": "FN",
            "available": True,
            "usable_capacity": 10,
        },
    )
    av = {
        x["id"]: x
        for x in client.get(
            f"{API}/admin/rooms/availability?day={SOLO_DAY}&shift=FN", headers=h
        ).json()
    }
    assert av[rooms[0]["id"]]["source"] == "room" and av[rooms[0]["id"]]["effective_capacity"] == 20
    assert (
        av[rooms[1]["id"]]["source"] == "session" and av[rooms[1]["id"]]["effective_capacity"] == 10
    )
    plan = plan_for(client, h, SOLO)
    assert plan["summary"]["ok"] and plan["summary"]["sessions"][0]["unusable_seats"] >= 28 + 38
    data = service.load_plan_data(db.get(SeatingPlan, plan["id"]))["sessions"]  # type: ignore[arg-type]
    blocks = data[f"{SOLO_DAY.isoformat()}|MORNING"]["blocks"]
    assert len(blocks[0]["seats"]) <= 20 and len(blocks[1]["seats"]) <= 10
    order = [(r, c) for r in range(1, 7) for c in range(1, 9)]
    for b, cap in zip(blocks[:2], (20, 10), strict=False):
        allowed = set(order[:cap])
        assert all((s[2], s[3]) in allowed for s in b["seats"])  # nobody sits on a blocked bench
    rep = client.get(f"{API}/seating/plans/{plan['id']}/report/empty_seats", headers=h).json()[
        "items"
    ]
    assert any(r["unusable"] > 0 and any("unusable" in x for x in r["reasons"]) for r in rep)
    assert any(
        x["kind"] == "RESTORE_SEATS"
        for x in client.get(f"{API}/seating/plans/{plan['id']}/report", headers=h).json()[
            "suggestions"
        ]
    )


def test_availability_change_makes_plans_stale(client, db: Session, solo) -> None:  # type: ignore[no-untyped-def]
    h = solo
    plan = plan_for(client, h, SOLO)
    rid = client.get(f"{API}/admin/rooms", headers=h).json()[3]["id"]
    # (1) a READY plan generated before the change cannot be confirmed afterwards
    client.put(
        f"{API}/admin/rooms/{rid}/availability",
        headers=h,
        json={"date": SOLO_DAY.isoformat(), "shift": "FN", "available": False},
    )
    c = client.post(f"{API}/seating/plans/{plan['id']}/confirm", headers=h)
    assert c.status_code == 409 and "room availability changed" in c.json()["detail"]
    # (2) a CONFIRMED plan is flagged stale (seats are kept until the admin regenerates)
    client.put(
        f"{API}/admin/rooms/{rid}/availability",
        headers=h,
        json={"date": SOLO_DAY.isoformat(), "shift": "FN", "available": True},
    )
    plan = plan_for(client, h, SOLO)
    assert client.post(f"{API}/seating/plans/{plan['id']}/confirm", headers=h).status_code == 200
    out = client.put(
        f"{API}/admin/rooms/{rid}/availability",
        headers=h,
        json={"date": SOLO_DAY.isoformat(), "shift": "FN", "available": False, "note": "Flooded"},
    ).json()
    assert out["plans_flagged_stale"] == 1
    cur = client.get(f"{API}/seating/plans/current?academic_year={SOLO}", headers=h).json()
    assert cur["stale"] is True and "Availability of room" in cur["stale_reason"]
    assert (
        db.scalar(select(SeatAssignment.id).where(SeatAssignment.course_code == "ZZ100"))
        is not None
    )
    # a change for a DIFFERENT session does not flag it
    plan2 = plan_for(client, h, SOLO)
    assert client.post(f"{API}/seating/plans/{plan2['id']}/confirm", headers=h).status_code == 200
    other = client.put(
        f"{API}/admin/rooms/{rid}/availability",
        headers=h,
        json={"date": SOLO_DAY.isoformat(), "shift": "AN", "available": False},
    ).json()
    assert other["plans_flagged_stale"] == 0
    # (3) a room-level capacity change flags EVERY confirmed plan (other tests may have left their own)
    expected = len(
        db.scalars(select(SeatingPlan.id).where(SeatingPlan.status == PlanStatus.CONFIRMED)).all()
    )
    out = client.put(f"{API}/admin/rooms/{rid}", headers=h, json={"usable_capacity": 30}).json()
    assert out["plans_flagged_stale"] == expected >= 1
    db.expire_all()
    assert (
        db.scalars(
            select(SeatingPlan.stale).where(SeatingPlan.status == PlanStatus.CONFIRMED)
        ).all()
        == [True] * expected
    )


def test_timetable_capacity_uses_usable_capacity(client, db: Session, solo) -> None:  # type: ignore[no-untyped-def]
    base = tt.slot_capacity(db, 1)
    rid = client.get(f"{API}/admin/rooms", headers=solo).json()[0]["id"]
    client.put(f"{API}/admin/rooms/{rid}", headers=solo, json={"usable_capacity": 8})
    db.expire_all()
    assert tt.slot_capacity(db, 1) == base - 40


def test_room_and_rule_changes_are_audited(client, db: Session, solo) -> None:  # type: ignore[no-untyped-def]
    rid = client.get(f"{API}/admin/rooms", headers=solo).json()[0]["id"]
    client.put(f"{API}/admin/rooms/{rid}", headers=solo, json={"usable_capacity": 40})
    row = db.scalars(
        select(AuditLog)
        .where(AuditLog.action == "room.usable_capacity")
        .order_by(AuditLog.id.desc())
    ).first()
    assert (
        row is not None
        and row.before == {"usable_capacity": None}
        and row.after == {"usable_capacity": 40}
    )
