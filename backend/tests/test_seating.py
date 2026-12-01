import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import cache
from app.models import AuditLog, Block, Exam, SeatAssignment, SeatingPlan
from app.modules.seating import engine
from tests.conftest import login

API = "/api/v1"
ADMIN, FAC, STU, STU2 = (
    "examsection@demo.edu",
    "faculty10@demo.edu",
    "1ke23cs001@demo.edu",
    "1ke23ec005@demo.edu",
)
YEAR = "2025-26"
RANGE = {"academic_year": YEAR, "start_date": "2026-11-02", "end_date": "2026-11-20"}


def publish_timetable(client, h):  # type: ignore[no-untyped-def]
    d = client.post(f"{API}/timetable/drafts/auto", headers=h, json=RANGE).json()
    d = client.get(f"{API}/timetable/drafts/{d['id']}", headers=h).json()
    assert d["status"] == "READY", d
    assert client.post(f"{API}/timetable/drafts/{d['id']}/publish", headers=h).status_code == 200


def make_plan(client, h):  # type: ignore[no-untyped-def]
    r = client.post(f"{API}/seating/plans", headers=h, json={"academic_year": YEAR})
    assert r.status_code == 202, r.text
    return client.get(f"{API}/seating/plans/{r.json()['id']}", headers=h).json()


@pytest.fixture
def seated(client, db: Session):  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    publish_timetable(client, h)
    plan = make_plan(client, h)
    assert plan["status"] == "READY" and plan["summary"]["ok"], plan
    r = client.post(f"{API}/seating/plans/{plan['id']}/confirm", headers=h)
    assert r.status_code == 200, r.text
    db.expire_all()
    return h, plan["id"]


def test_needs_published_timetable(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    r = client.post(
        f"{API}/seating/plans", headers=login(client, ADMIN), json={"academic_year": "2099-00"}
    )
    assert r.status_code == 409 and "publish the timetable" in r.json()["detail"]


def test_preview_then_confirm_writes_blocks_and_seats(client, db: Session, seated) -> None:  # type: ignore[no-untyped-def]
    h, pid = seated
    plan = db.get(SeatingPlan, pid)
    assert plan is not None and plan.status.value == "CONFIRMED" and plan.stale is False
    n_exam_papers = db.scalar(select(func.count()).select_from(SeatAssignment))
    # every student has exactly one seat per paper they write
    assert n_exam_papers == 330 * 5
    pairs = db.execute(select(SeatAssignment.usn, SeatAssignment.course_code)).all()
    assert len(pairs) == len(set(pairs))
    # old seed blocks (all 24 on 2026-11-02 FN) were replaced by plan blocks
    assert db.scalar(select(func.count()).select_from(Block).where(Block.plan_id.is_(None))) == 0
    again = client.post(f"{API}/seating/plans/{pid}/confirm", headers=h).json()
    assert (
        again["already_confirmed"] is True
        and db.scalar(select(func.count()).select_from(SeatAssignment)) == n_exam_papers
    )


def test_no_same_course_neighbours_in_saved_data_and_blocks_are_continuous(
    client, db: Session, seated
) -> None:  # type: ignore[no-untyped-def]
    blocks = db.scalars(select(Block).order_by(Block.exam_date, Block.shift, Block.block_no)).all()
    by_session: dict[tuple, list[Block]] = {}
    for b in blocks:
        by_session.setdefault((b.exam_date, b.shift), []).append(b)
    for (_d, _s), bl in by_session.items():
        assert [b.block_no for b in bl] == list(range(1, len(bl) + 1))
        ranges: dict[str, set[int]] = {}
        for b in bl:
            seats = db.execute(
                select(
                    SeatAssignment.usn,
                    SeatAssignment.course_code,
                    SeatAssignment.row,
                    SeatAssignment.col,
                ).where(SeatAssignment.block_id == b.id)
            ).all()
            bp = engine.BlockPlan(
                b.block_no, engine.RoomSpec(0, "", 0, 0), [(u, c, r, col) for u, c, r, col in seats]
            )
            assert engine.neighbours_same_course(bp) == 0
            for c in {s[1] for s in seats}:
                ranges.setdefault(c, set()).add(b.block_no)
        for c, nos in ranges.items():
            assert nos == set(range(min(nos), max(nos) + 1)), f"{c} not contiguous"


def test_seat_lookup_for_student_has_block_room_building(client, db: Session, seated) -> None:  # type: ignore[no-untyped-def]
    r = client.get(f"{API}/me/seat", headers=login(client, STU)).json()
    assert r["usn"] == "1KE23CS001" and len(r["seats"]) == 5
    s = r["seats"][0]
    assert {
        "block_no",
        "room_no",
        "building",
        "row",
        "col",
        "date",
        "session",
        "start_time",
        "end_time",
    } <= set(s)
    assert s["building"] in {"EC", "Civil", "MBA"} and s["session"] in ("FN", "AN")
    assert [x["date"] for x in r["seats"]] == sorted(x["date"] for x in r["seats"])
    other = client.get(f"{API}/me/seat", headers=login(client, STU2)).json()
    assert other["usn"] == "1KE23EC005" and all(
        x["course_code"].startswith(("ECE", "ECEE")) for x in other["seats"]
    )


def test_staff_lookup_and_rbac(client, seated) -> None:  # type: ignore[no-untyped-def]
    f = login(client, FAC)
    assert len(client.get(f"{API}/seating/lookup?usn=1ke23cs001", headers=f).json()["seats"]) == 5
    s = login(client, STU)
    assert client.get(f"{API}/seating/lookup?usn=1KE23CS001", headers=s).status_code == 403
    assert client.get(f"{API}/seating/blocks?day=2026-11-02&shift=FN", headers=s).status_code == 403
    for h in (f, s):
        assert (
            client.post(f"{API}/seating/plans", headers=h, json={"academic_year": YEAR}).status_code
            == 403
        )
        assert client.post(f"{API}/seating/plans/1/confirm", headers=h).status_code == 403
    assert client.get(f"{API}/me/seat", headers=f).status_code == 403
    assert client.get(f"{API}/me/seat").status_code == 401


def test_blocks_and_grid_endpoints(client, db: Session, seated) -> None:  # type: ignore[no-untyped-def]
    h, _ = seated
    day = db.scalars(select(Exam.date).order_by(Exam.date)).first()
    sh = db.scalars(select(Exam.shift).where(Exam.date == day)).first()
    lst = client.get(f"{API}/seating/blocks?day={day}&shift={sh.value}", headers=h).json()
    assert lst and lst[0]["block_no"] == 1 and sum(b["students"] for b in lst) > 0
    g = client.get(f"{API}/seating/blocks/{lst[0]['id']}", headers=h).json()
    assert g["rows"] == 6 and g["cols"] == 8 and len(g["seats"]) == lst[0]["students"]
    assert client.get(f"{API}/seating/blocks/999999", headers=h).status_code == 404


def test_pdf_chart_single_block_and_background_session_pdf(client, db: Session, seated) -> None:  # type: ignore[no-untyped-def]
    h, pid = seated
    day = db.scalars(select(Exam.date).order_by(Exam.date)).first()
    sh = db.scalars(select(Exam.shift).where(Exam.date == day)).first()
    blk = client.get(f"{API}/seating/blocks?day={day}&shift={sh.value}", headers=h).json()[0]
    one = client.get(f"{API}/seating/blocks/{blk['id']}/chart.pdf", headers=h)
    assert one.status_code == 200 and one.content[:5] == b"%PDF-"
    assert (
        client.get(f"{API}/seating/plans/{pid}/pdf/{day}/{sh.value}", headers=h).status_code == 404
    )  # not generated
    r = client.post(f"{API}/seating/plans/{pid}/pdf/{day}/{sh.value}", headers=h)
    assert r.status_code == 202
    got = client.get(f"{API}/seating/plans/{pid}/pdf/{day}/{sh.value}", headers=login(client, FAC))
    assert got.status_code == 200 and got.content[:5] == b"%PDF-" and len(got.content) > 5000
    # retry-safe: rendering again just overwrites
    assert (
        client.post(f"{API}/seating/plans/{pid}/pdf/{day}/{sh.value}", headers=h).status_code == 202
    )
    assert (
        client.get(f"{API}/seating/plans/{pid}", headers=h).json()["pdfs"][f"{day}|{sh.value}"][
            "status"
        ]
        == "READY"
    )


def test_pdf_requires_confirmed_plan(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    publish_timetable(client, h)
    plan = make_plan(client, h)
    assert (
        client.post(f"{API}/seating/plans/{plan['id']}/pdf/2026-11-02/FN", headers=h).status_code
        == 409
    )


def test_postponement_makes_seating_stale_and_drops_those_seats(
    client, db: Session, seated
) -> None:  # type: ignore[no-untyped-def]
    h, pid = seated
    before = db.scalar(
        select(func.count())
        .select_from(SeatAssignment)
        .where(SeatAssignment.course_code == "CSE301")
    )
    assert before == 110
    r = client.post(
        f"{API}/admin/exams/postpone",
        headers=h,
        json={"academic_year": YEAR, "course_codes": ["CSE301"], "reason": "Faculty unavailable"},
    )
    assert r.status_code == 200
    db.expire_all()
    assert (
        db.scalar(
            select(func.count())
            .select_from(SeatAssignment)
            .where(SeatAssignment.course_code == "CSE301")
        )
        == 0
    )
    cur = client.get(f"{API}/seating/plans/current?academic_year={YEAR}", headers=h).json()
    assert cur["stale"] is True and "CSE301" in cur["stale_reason"]
    seats = client.get(f"{API}/me/seat", headers=login(client, STU)).json()["seats"]
    assert "CSE301" not in {s["course_code"] for s in seats} and len(seats) == 4
    # regenerate + confirm repairs it
    plan = make_plan(client, h)
    assert plan["summary"]["ok"]
    assert client.post(f"{API}/seating/plans/{plan['id']}/confirm", headers=h).status_code == 200
    assert len(client.get(f"{API}/me/seat", headers=login(client, STU)).json()["seats"]) == 5
    assert (
        client.get(f"{API}/seating/plans/current?academic_year={YEAR}", headers=h).json()["stale"]
        is False
    )


def test_confirm_rejected_if_timetable_changed_after_generation(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    publish_timetable(client, h)
    plan = make_plan(client, h)
    client.post(
        f"{API}/admin/exams/postpone",
        headers=h,
        json={"academic_year": YEAR, "course_codes": ["CSE302"], "reason": "Test reason"},
    )
    r = client.post(f"{API}/seating/plans/{plan['id']}/confirm", headers=h)
    assert r.status_code == 409 and "regenerate" in r.json()["detail"]


def test_infeasible_session_is_explained_and_blocks_confirm(
    client, db: Session, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    publish_timetable(client, h)
    try:
        client.put(
            f"{API}/admin/rules/seating.max_blocks_per_session", headers=h, json={"value": "2"}
        )
        plan = make_plan(client, h)
        assert plan["status"] == "READY" and plan["summary"]["ok"] is False
        bad = [s for s in plan["summary"]["sessions"] if not s["ok"]]
        assert (
            bad
            and "limit 2 blocks" in bad[0]["explanation"]
            and "Fix: add" in bad[0]["explanation"]
        )
        assert bad[0]["blocks_needed"] > 2
        c = client.post(f"{API}/seating/plans/{plan['id']}/confirm", headers=h)
        assert c.status_code == 409 and "do not fit" in c.json()["detail"]
        assert (
            client.get(
                f"{API}/seating/plans/{plan['id']}/sessions/{bad[0]['date']}/{bad[0]['session']}",
                headers=h,
            ).status_code
            == 404
        )
    finally:
        client.put(
            f"{API}/admin/rules/seating.max_blocks_per_session", headers=h, json={"value": "200"}
        )


def test_plan_job_is_idempotent(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    from app.modules.seating import service

    h = login(client, ADMIN)
    publish_timetable(client, h)
    plan = make_plan(client, h)
    first = db.get(SeatingPlan, plan["id"]).storage_key  # type: ignore[union-attr]
    again = service.run_plan_job(db, plan["id"])
    assert again.status.value == "READY" and again.storage_key == first


def test_session_preview_paging(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    publish_timetable(client, h)
    plan = make_plan(client, h)
    s = plan["summary"]["sessions"][0]
    p = client.get(
        f"{API}/seating/plans/{plan['id']}/sessions/{s['date']}/{s['session']}?size=1", headers=h
    ).json()
    assert (
        len(p["blocks"]) == 1
        and p["blocks_total"] == s["blocks_needed"]
        and p["blocks"][0]["seats"]
    )


# ---------------- Redis cache for student lookups ----------------


class FakeRedis:
    def __init__(self) -> None:
        self.d: dict[str, str] = {}
        self.gets = 0

    def get(self, k: str) -> str | None:
        self.gets += 1
        return self.d.get(k)

    def setex(self, k: str, _ttl: int, v: str) -> None:
        self.d[k] = v

    def scan_iter(self, match: str, count: int = 0):  # type: ignore[no-untyped-def]
        pre = match.rstrip("*")
        return [k for k in self.d if k.startswith(pre)]

    def delete(self, *keys: str) -> int:
        return sum(1 for k in keys if self.d.pop(k, None) is not None)


def test_lookup_is_cached_and_invalidated_on_change(
    client, db: Session, seated, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    h, _ = seated
    fake = FakeRedis()
    monkeypatch.setattr(cache, "_client", lambda: fake)
    s = login(client, STU)
    first = client.get(f"{API}/me/seat", headers=s).json()
    second = client.get(f"{API}/me/seat", headers=s).json()
    assert (
        first["cached"] is False and second["cached"] is True and second["seats"] == first["seats"]
    )
    assert "seat:1:1KE23CS001" in fake.d
    client.post(
        f"{API}/admin/exams/postpone",
        headers=h,
        json={"academic_year": YEAR, "course_codes": ["CSE301"], "reason": "Faculty unavailable"},
    )
    assert fake.d == {} or "seat:1:1KE23CS001" not in fake.d  # invalidated on postponement
    third = client.get(f"{API}/me/seat", headers=s).json()
    assert third["cached"] is False and len(third["seats"]) == 4


def test_cache_failure_never_breaks_lookup(client, seated, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import redis

    class Broken(FakeRedis):
        def get(self, k: str):  # type: ignore[no-untyped-def]
            raise redis.ConnectionError("down")

        def setex(self, *a):  # type: ignore[no-untyped-def]
            raise redis.ConnectionError("down")

    monkeypatch.setattr(cache, "_client", lambda: Broken())
    r = client.get(f"{API}/me/seat", headers=login(client, STU))
    assert r.status_code == 200 and len(r.json()["seats"]) == 5


def test_audit_trail(client, db: Session, seated) -> None:  # type: ignore[no-untyped-def]
    acts = set(db.scalars(select(AuditLog.action).where(AuditLog.action.like("seating.%"))))
    assert {"seating.plan.create", "seating.plan.confirm"} <= acts
