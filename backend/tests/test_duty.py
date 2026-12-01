"""Duty engine integration: timetable -> seating -> duty plan -> publish, leave, clear, staleness, RBAC."""

import math
from collections import Counter, defaultdict

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    Block,
    DutyAssignment,
    DutyPlan,
    DutyPlanStatus,
    FacultyLeave,
    RuleConfig,
    User,
)
from tests.conftest import login
from tests.test_seating import make_plan, publish_timetable

API = "/api/v1"
ADMIN, FAC, FAC2, STU = (
    "examsection@demo.edu",
    "faculty10@demo.edu",
    "faculty7@demo.edu",
    "1ke23cs001@demo.edu",
)
YEAR = "2025-26"


@pytest.fixture
def env(client, db: Session):  # type: ignore[no-untyped-def]
    """Published timetable + confirmed seating. Cleans up duty state afterwards (shared test database)."""
    h = login(client, ADMIN)
    publish_timetable(client, h)
    sp = make_plan(client, h)
    assert sp["summary"]["ok"]
    assert client.post(f"{API}/seating/plans/{sp['id']}/confirm", headers=h).status_code == 200
    yield h, sp["id"]
    db.rollback()
    db.execute(delete(DutyAssignment))
    db.execute(delete(DutyPlan))
    db.execute(delete(FacultyLeave))
    db.execute(delete(RuleConfig).where(RuleConfig.key.like("duty.%")))
    db.commit()


def put_rule(client, h, key: str, value: str) -> None:  # type: ignore[no-untyped-def]
    assert (
        client.put(f"{API}/admin/rules/{key}", headers=h, json={"value": value}).status_code == 200
    )


def gen(client, h):  # type: ignore[no-untyped-def]
    r = client.post(f"{API}/duty/plans", headers=h, json={"academic_year": YEAR})
    assert r.status_code == 202, r.text
    return client.get(f"{API}/duty/plans/{r.json()['id']}", headers=h).json()


def rosters(client, h, plan):  # type: ignore[no-untyped-def]
    out = []
    for s in plan["summary"]["sessions"]:
        out.append(
            client.get(
                f"{API}/duty/plans/{plan['id']}/sessions/{s['date']}/{s['session']}", headers=h
            ).json()
        )
    return out


# ---------------- prerequisites ----------------


def test_needs_confirmed_seating(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    r = client.post(
        f"{API}/duty/plans", headers=login(client, ADMIN), json={"academic_year": "2099-00"}
    )
    assert r.status_code == 409 and "confirm the seating plan" in r.json()["detail"]


def test_stale_seating_blocks_a_new_allocation(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, _ = env
    client.post(
        f"{API}/admin/exams/postpone",
        headers=h,
        json={"academic_year": YEAR, "course_codes": ["CSE301"], "reason": "Faculty unavailable"},
    )
    r = client.post(f"{API}/duty/plans", headers=h, json={"academic_year": YEAR})
    assert r.status_code == 409 and "out of date" in r.json()["detail"]


# ---------------- allocation rules on real data ----------------


def test_roster_counts_eligibility_and_one_duty_per_shift(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, sp_id = env
    plan = gen(client, h)
    assert (
        plan["status"] == "READY"
        and plan["summary"]["ok"] is True
        and plan["summary"]["validation"]["errors"] == 0
    )
    users = {u.id: u for u in db.scalars(select(User))}
    blocks_per = Counter()
    for b in db.scalars(select(Block).where(Block.plan_id == sp_id)):
        blocks_per[(b.exam_date.isoformat(), b.shift.value)] += 1
    assert plan["summary"]["sessions"] and len(plan["summary"]["sessions"]) == len(blocks_per)
    for r in rosters(client, h, plan):
        n = blocks_per[(r["date"], r["shift"])]
        by = defaultdict(list)
        for a in r["assignments"]:
            by[a["duty_type"]].append(a)
        assert sorted(a["block_no"] for a in by["SUPERVISOR"]) == list(
            range(1, n + 1)
        )  # exactly 1 supervisor per block
        assert len(by["RELIEVER"]) == math.ceil(n / 5)  # 1 reliever per 5 blocks
        assert len(by["SQUAD"]) == 2 and len(by["DCS"]) == 1  # a single squad; one DCS
        assert all(
            users[a["faculty_id"]].is_dean or users[a["faculty_id"]].is_hod for a in by["DCS"]
        )
        assert all(
            users[a["faculty_id"]].is_phd or users[a["faculty_id"]].years_of_experience >= 10
            for a in by["SQUAD"]
        )
        ids = [a["faculty_id"] for a in r["assignments"]]
        assert len(ids) == len(set(ids))  # no two duties in one shift
        assert {b["block_id"] for b in r["blocks"]} >= {a["block_id"] for a in by["SUPERVISOR"]}


def test_seniors_first_in_the_first_session(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, _ = env
    plan = gen(client, h)
    first = rosters(client, h, plan)[0]
    users = {u.id: u for u in db.scalars(select(User))}
    dcs = next(a for a in first["assignments"] if a["duty_type"] == "DCS")
    best = max(
        u.years_of_experience
        for u in users.values()
        if u.role.value == "FACULTY" and (u.is_dean or u.is_hod)
    )
    assert users[dcs["faculty_id"]].years_of_experience == best
    working = {a["faculty_id"] for a in first["assignments"]}
    idle = [
        u.years_of_experience
        for u in users.values()
        if u.role.value == "FACULTY" and u.id not in working
    ]
    doing_relief_or_supervision = [
        users[a["faculty_id"]].years_of_experience
        for a in first["assignments"]
        if a["duty_type"] in ("RELIEVER", "SUPERVISOR")
    ]
    assert min(doing_relief_or_supervision) >= max(idle)  # nobody more senior was left idle


def test_fairness_summary_is_in_the_preview(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, _ = env
    plan = gen(client, h)
    f = plan["summary"]["fairness"]
    total = sum(len(r["assignments"]) for r in rosters(client, h, plan))
    assert f["total_duties"] == total and f["people"] == 40 and f["min"] <= f["mean"] <= f["max"]
    assert f["spread"] == f["max"] - f["min"] and f["mode"] == "seniority_first" and f["cap"] >= 1
    page = client.get(f"{API}/duty/plans/{plan['id']}/faculty?size=10", headers=h).json()
    assert page["total"] == 40 and len(page["items"]) == 10
    assert page["items"][0]["years"] >= page["items"][-1]["years"]  # most senior first
    assert (
        sum(
            r["total"]
            for r in client.get(
                f"{API}/duty/plans/{plan['id']}/faculty?size=100", headers=h
            ).json()["items"]
        )
        == total
    )
    assert "faculty" not in plan["summary"]  # heavy rows only via the paged endpoint


# ---------------- settings are real config ----------------


def test_settings_change_the_roster(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, _ = env
    base = rosters(client, h, gen(client, h))
    n = len([a for a in base[0]["assignments"] if a["duty_type"] == "SUPERVISOR"])
    put_rule(client, h, "duty.squad_size", "3")
    put_rule(client, h, "duty.blocks_per_reliever", "2")
    put_rule(client, h, "duty.reliever_rounding", "floor")
    plan = gen(client, h)
    r0 = rosters(client, h, plan)[0]
    by = Counter(a["duty_type"] for a in r0["assignments"])
    assert by["SQUAD"] == 3 and by["RELIEVER"] == n // 2 and by["SUPERVISOR"] == n
    assert plan["summary"]["settings"]["squad_size"] == 3


def test_balanced_mode_is_less_concentrated_than_seniority_first(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, _ = env
    first = gen(client, h)["summary"]["fairness"]
    put_rule(client, h, "duty.allocation_mode", "balanced")
    bal = gen(client, h)["summary"]["fairness"]
    assert bal["mode"] == "balanced" and bal["total_duties"] == first["total_duties"]
    assert bal["spread"] <= first["spread"]


# ---------------- publish / clear ----------------


def test_publish_writes_duties_and_is_idempotent(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, sp_id = env
    plan = gen(client, h)
    want = sum(len(r["assignments"]) for r in rosters(client, h, plan))
    out = client.post(f"{API}/duty/plans/{plan['id']}/publish", headers=h)
    assert out.status_code == 200 and out.json()["duties"] == want
    again = client.post(f"{API}/duty/plans/{plan['id']}/publish", headers=h).json()
    assert again["already_published"] is True
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(DutyAssignment)) == want
    valid = set(db.scalars(select(Block.id).where(Block.plan_id == sp_id)))
    sup = db.scalars(select(DutyAssignment).where(DutyAssignment.duty_type == "SUPERVISOR")).all()
    assert sup and all(d.block_id in valid for d in sup)
    rel = db.scalars(select(DutyAssignment).where(DutyAssignment.duty_type == "RELIEVER")).all()
    assert rel and all(d.block_id is None and d.scope.startswith("Block") for d in rel)
    cur = client.get(f"{API}/duty/plans/current?academic_year={YEAR}", headers=h).json()
    assert cur["id"] == plan["id"] and cur["status"] == "PUBLISHED"
    acts = set(db.scalars(select(AuditLog.action).where(AuditLog.action.like("duty.%"))))
    assert {"duty.plan.create", "duty.plan.publish"} <= acts


def test_republishing_replaces_the_previous_roster(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, _ = env
    p1 = gen(client, h)
    client.post(f"{API}/duty/plans/{p1['id']}/publish", headers=h)
    n = db.scalar(select(func.count()).select_from(DutyAssignment))
    p2 = gen(client, h)
    assert client.post(f"{API}/duty/plans/{p2['id']}/publish", headers=h).status_code == 200
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(DutyAssignment)) == n  # replaced, not doubled
    assert db.get(DutyPlan, p1["id"]).status == DutyPlanStatus.CLEARED  # type: ignore[union-attr]


def test_clear_roster_unblocks_reseating(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, _ = env
    plan = gen(client, h)
    client.post(f"{API}/duty/plans/{plan['id']}/publish", headers=h)
    sp2 = make_plan(client, h)
    blocked = client.post(f"{API}/seating/plans/{sp2['id']}/confirm", headers=h)
    assert (
        blocked.status_code == 409 and "clear the published duty roster" in blocked.json()["detail"]
    )
    cleared = client.post(f"{API}/duty/plans/{plan['id']}/clear", headers=h)
    assert cleared.status_code == 200 and cleared.json()["duties_removed"] > 0
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(DutyAssignment)) == 0
    assert (
        client.post(f"{API}/duty/plans/{plan['id']}/clear", headers=h).status_code == 409
    )  # only PUBLISHED can be cleared
    assert client.post(f"{API}/seating/plans/{sp2['id']}/confirm", headers=h).status_code == 200


def test_postponement_flags_the_published_roster_stale(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, _ = env
    plan = gen(client, h)
    client.post(f"{API}/duty/plans/{plan['id']}/publish", headers=h)
    r = client.post(
        f"{API}/admin/exams/postpone",
        headers=h,
        json={"academic_year": YEAR, "course_codes": ["CSE302"], "reason": "Faculty unavailable"},
    )
    assert r.status_code == 200
    cur = client.get(f"{API}/duty/plans/current?academic_year={YEAR}", headers=h).json()
    assert cur["stale"] is True and "Seating is out of date" in cur["stale_reason"]


# ---------------- leave ----------------


def test_leave_excludes_a_person_from_the_roster(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, _ = env
    base = gen(client, h)
    first = rosters(client, h, base)[0]
    dcs = next(a for a in first["assignments"] if a["duty_type"] == "DCS")
    lv = client.post(
        f"{API}/admin/leave",
        headers=h,
        json={
            "faculty_id": dcs["faculty_id"],
            "start_date": first["date"],
            "end_date": first["date"],
            "reason": "Conference",
        },
    )
    assert lv.status_code == 201 and lv.json()["affected_duties"] == []  # nothing published yet
    plan = gen(client, h)
    r0 = rosters(client, h, plan)[0]
    assert dcs["faculty_id"] not in {a["faculty_id"] for a in r0["assignments"]}
    new_dcs = next(a for a in r0["assignments"] if a["duty_type"] == "DCS")
    assert new_dcs["faculty_id"] != dcs["faculty_id"]
    assert plan["summary"]["sessions"][0]["people_on_leave"] >= 1
    # on a different date the person is available again
    other_days = [r for r in rosters(client, h, plan) if r["date"] != first["date"]]
    assert other_days  # (may or may not be selected again, but is not excluded)


def test_leave_after_publish_reports_affected_duties_and_flags_stale(
    client, db: Session, env
) -> None:  # type: ignore[no-untyped-def]
    h, _ = env
    plan = gen(client, h)
    client.post(f"{API}/duty/plans/{plan['id']}/publish", headers=h)
    mine = db.scalars(select(DutyAssignment)).first()
    assert mine is not None
    r = client.post(
        f"{API}/admin/leave",
        headers=h,
        json={
            "faculty_id": mine.faculty_id,
            "start_date": mine.exam_date.isoformat(),
            "end_date": mine.exam_date.isoformat(),
        },
    )
    assert r.status_code == 201 and len(r.json()["affected_duties"]) >= 1
    cur = client.get(f"{API}/duty/plans/current?academic_year={YEAR}", headers=h).json()
    assert cur["stale"] is True and "on leave" in cur["stale_reason"]
    # an allocation generated BEFORE a leave change cannot be published afterwards
    p2 = gen(client, h)
    other = db.scalars(
        select(User).where(User.role == "FACULTY", User.id != mine.faculty_id)
    ).first()
    client.post(
        f"{API}/admin/leave",
        headers=h,
        json={"faculty_id": other.id, "start_date": "2026-11-02", "end_date": "2026-11-03"},
    )  # type: ignore[union-attr]
    blocked = client.post(f"{API}/duty/plans/{p2['id']}/publish", headers=h)
    assert (
        blocked.status_code == 409 and "changed after this allocation" in blocked.json()["detail"]
    )


def test_leave_api_validation_rbac_and_audit(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, _ = env
    fid = db.scalars(select(User.id).where(User.role == "FACULTY")).first()
    body = {
        "faculty_id": fid,
        "start_date": "2026-11-05",
        "end_date": "2026-11-06",
        "reason": "Medical",
    }
    assert (
        client.post(
            f"{API}/admin/leave", headers=h, json={**body, "end_date": "2026-11-01"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"{API}/admin/leave", headers=h, json={**body, "faculty_id": 999999}
        ).status_code
        == 404
    )
    adm = db.scalars(select(User.id).where(User.role == "ADMIN")).first()
    assert (
        client.post(f"{API}/admin/leave", headers=h, json={**body, "faculty_id": adm}).status_code
        == 404
    )  # only faculty
    for who in (FAC, STU):
        lo = login(client, who)
        assert client.post(f"{API}/admin/leave", headers=lo, json=body).status_code == 403
        assert client.get(f"{API}/admin/leave", headers=lo).status_code == 403
        assert client.get(f"{API}/admin/faculty", headers=lo).status_code == 403
    lid = client.post(f"{API}/admin/leave", headers=h, json=body).json()["id"]
    assert [
        x["id"] for x in client.get(f"{API}/admin/leave?faculty_id={fid}", headers=h).json()
    ] == [lid]
    assert client.delete(f"{API}/admin/leave/{lid}", headers=h).json() == {"deleted": True}
    assert client.delete(f"{API}/admin/leave/{lid}", headers=h).status_code == 404
    acts = set(db.scalars(select(AuditLog.action).where(AuditLog.action.like("leave.%"))))
    assert {"leave.add", "leave.delete"} <= acts
    fac = client.get(f"{API}/admin/faculty?size=5", headers=h).json()
    assert (
        fac["total"] == 40
        and len(fac["items"]) == 5
        and {"years", "is_phd", "is_hod", "is_dean"} <= set(fac["items"][0])
    )


# ---------------- infeasible rosters are explained and cannot be published ----------------


def test_not_enough_faculty_is_explained_and_blocks_publishing(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, _ = env
    ids = list(db.scalars(select(User.id).where(User.role == "FACULTY").order_by(User.id)))
    for fid in ids[:36]:  # only 4 faculty left for every date
        client.post(
            f"{API}/admin/leave",
            headers=h,
            json={"faculty_id": fid, "start_date": "2026-10-01", "end_date": "2027-01-31"},
        )
    plan = gen(client, h)
    assert plan["status"] == "READY" and plan["summary"]["ok"] is False
    s = plan["summary"]["sessions"][0]
    assert (
        s["ok"] is False
        and s["unfilled"]
        and s["people_available"] == 4
        and s["people_on_leave"] == 36
    )
    assert "needs" in s["explanation"] and "only 4 of 40" in s["explanation"]
    pub = client.post(f"{API}/duty/plans/{plan['id']}/publish", headers=h)
    assert pub.status_code == 409 and "blocking problem" in pub.json()["detail"]
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(DutyAssignment)) == 0


# ---------------- my duties + RBAC ----------------


def test_my_duties_for_faculty_and_rbac(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, _ = env
    plan = gen(client, h)
    client.post(f"{API}/duty/plans/{plan['id']}/publish", headers=h)
    d = db.scalars(select(DutyAssignment).where(DutyAssignment.duty_type == "SUPERVISOR")).first()
    assert d is not None
    email = db.get(User, d.faculty_id).email  # type: ignore[union-attr]
    mine = client.get(f"{API}/me/duties", headers=login(client, email)).json()["duties"]
    assert mine and all(x["duty_type"] in ("DCS", "SQUAD", "RELIEVER", "SUPERVISOR") for x in mine)
    sup = next(x for x in mine if x["duty_type"] == "SUPERVISOR")
    assert (
        sup["block_no"]
        and sup["room_no"]
        and sup["building"]
        and sup["session"] in ("FN", "AN")
        and sup["start_time"]
    )
    assert [x["date"] for x in mine] == sorted(x["date"] for x in mine)
    other = client.get(
        f"{API}/me/duties", headers=login(client, FAC2 if email != FAC2 else FAC)
    ).json()["duties"]
    assert all(x["id"] not in {y["id"] for y in mine} for x in other)  # only my own duties
    assert client.get(f"{API}/me/duties", headers=login(client, STU)).status_code == 403
    assert client.get(f"{API}/me/duties", headers=h).json() == {"duties": []}  # admins have none
    assert client.get(f"{API}/me/duties").status_code == 401


def test_duty_management_is_admin_only(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    h, _ = env
    plan = gen(client, h)
    for who in (FAC, STU):
        lo = login(client, who)
        assert (
            client.post(f"{API}/duty/plans", headers=lo, json={"academic_year": YEAR}).status_code
            == 403
        )
        for path in (
            f"/duty/plans/{plan['id']}",
            f"/duty/plans/{plan['id']}/faculty",
            f"/duty/plans/current?academic_year={YEAR}",
        ):
            assert client.get(API + path, headers=lo).status_code == 403
        assert client.post(f"{API}/duty/plans/{plan['id']}/publish", headers=lo).status_code == 403
        assert client.post(f"{API}/duty/plans/{plan['id']}/clear", headers=lo).status_code == 403
    assert client.get(f"{API}/duty/plans/999999", headers=h).status_code == 404
    assert (
        client.get(f"{API}/duty/plans/{plan['id']}/sessions/2026-11-02/XX", headers=h).status_code
        == 422
    )


def test_plan_job_is_idempotent(client, db: Session, env) -> None:  # type: ignore[no-untyped-def]
    from app.modules.duty import service

    h, _ = env
    plan = gen(client, h)
    before = db.get(DutyPlan, plan["id"]).result  # type: ignore[union-attr]
    again = service.run_plan_job(db, plan["id"])
    assert again.status == DutyPlanStatus.READY and again.result == before
