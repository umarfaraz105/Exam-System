"""Portals and workflow (wireframe screens): login portals + lockout, STAFF role, dashboard, review, rule catalog,
presets, sign-offs, hall inventory, reports, exam-office checklist, student/HOD portals."""

import csv
import io
import zipfile

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    Course,
    DutyAssignment,
    DutyPlan,
    FacultyLeave,
    HallReadiness,
    Notification,
    Room,
    RuleConfig,
    RulePreset,
    User,
    WorkflowStep,
)
from app.seed.run import SEED_PASSWORD
from tests.conftest import login
from tests.test_seating import make_plan, publish_timetable

API = "/api/v1"
ADMIN, HOD, FAC, STU, STAFF = (
    "examsection@demo.edu",
    "faculty1@demo.edu",
    "faculty10@demo.edu",
    "1ke23cs001@demo.edu",
    "staff@demo.edu",
)
YEAR = "2025-26"


def _login(client, ident: str, portal: str | None = None, password: str = SEED_PASSWORD):  # type: ignore[no-untyped-def]
    body = {"email": ident, "password": password}
    if portal:
        body["portal"] = portal
    return client.post(f"{API}/auth/login", json=body)


# ---------------- login ----------------


def test_student_logs_in_with_usn_and_portal(client) -> None:  # type: ignore[no-untyped-def]
    r = _login(client, "1KE23CS001", "student")
    assert r.status_code == 200 and r.json()["redirect"] == "/student"


@pytest.mark.parametrize(
    ("ident", "portal", "redirect"),
    [
        (HOD, "hod", "/hod"),
        (HOD, "faculty", "/faculty"),
        (STAFF, "staff", "/staff"),
        (ADMIN, "admin", "/admin"),
    ],
)
def test_portal_redirects(client, ident: str, portal: str, redirect: str) -> None:  # type: ignore[no-untyped-def]
    r = _login(client, ident, portal)
    assert r.status_code == 200 and r.json()["redirect"] == redirect


@pytest.mark.parametrize(
    ("ident", "portal"),
    [(ADMIN, "staff"), (ADMIN, "faculty"), (FAC, "hod"), (STU, "faculty"), (STAFF, "admin")],
)
def test_wrong_portal_is_refused_without_revealing_the_role(
    client, ident: str, portal: str
) -> None:  # type: ignore[no-untyped-def]
    r = _login(client, ident, portal)
    assert r.status_code == 401 and "Invalid credentials" in r.json()["detail"]


def test_lockout_after_five_failures_and_reset_on_success(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    ident = "faculty30@demo.edu"
    for _ in range(4):
        assert _login(client, ident, password="wrong").status_code == 401
    assert _login(client, ident).status_code == 200  # success resets the counter
    for _ in range(5):
        assert _login(client, ident, password="wrong").status_code == 401
    r = _login(client, ident)  # correct password, but locked now
    assert r.status_code == 423 and "locked" in r.json()["detail"].lower()
    db.execute(update(User).where(User.email == ident).values(locked_until=None, failed_logins=0))
    db.commit()
    assert _login(client, ident).status_code == 200


def test_staff_permissions(client) -> None:  # type: ignore[no-untyped-def]
    h = login(client, STAFF)
    assert client.get(f"{API}/auth/me", headers=h).json()["role"] == "STAFF"
    assert client.get(f"{API}/ops/sessions?academic_year={YEAR}", headers=h).status_code == 200
    assert (
        client.get(f"{API}/reports/timetable.csv?academic_year={YEAR}", headers=h).status_code
        == 200
    )
    for path in (
        "/admin/dashboard?academic_year=2025-26",
        "/admin/rules",
        "/duty/plans/current?academic_year=2025-26",
    ):
        assert client.get(API + path, headers=h).status_code == 403, path
    assert (
        client.get(
            f"{API}/reports/timetable.csv?academic_year={YEAR}", headers=login(client, STU)
        ).status_code
        == 403
    )


# ---------------- dashboard, review, sign-offs ----------------


@pytest.fixture
def clean_workflow(db: Session):  # type: ignore[no-untyped-def]
    yield
    db.rollback()
    db.execute(delete(WorkflowStep))
    db.execute(delete(RulePreset))
    db.execute(delete(Notification).where(Notification.type == "registration.reminder"))
    db.execute(delete(AuditLog).where(AuditLog.action == "registration.remind"))
    db.commit()


def test_dashboard_steps_and_next_action(client, clean_workflow) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    d = client.get(f"{API}/admin/dashboard?academic_year={YEAR}", headers=h).json()
    keys = [s["key"] for s in d["steps"]]
    assert keys == ["registration", "review", "rules", "timetable", "rooms", "seating", "duty"]
    st = {s["key"]: s["status"] for s in d["steps"]}
    assert st["registration"] == "DONE" and st["review"] == "IN_PROGRESS"
    assert d["next_action"]["step"] == "review" and d["active"]
    assert {x["department"] for x in d["departments"]} == {"CSE", "ECE", "CIVIL"}
    empty = client.get(f"{API}/admin/dashboard?academic_year=2099-00", headers=h).json()
    assert not empty["active"] and empty["next_action"]["step"] == "registration"
    assert {s["key"]: s["status"] for s in empty["steps"]}["timetable"] == "BLOCKED"


def test_sign_off_review_moves_the_next_action(client, clean_workflow) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    r = client.put(f"{API}/admin/workflow/steps/review", headers=h, json={"academic_year": YEAR})
    assert r.status_code == 200
    d = client.get(f"{API}/admin/dashboard?academic_year={YEAR}", headers=h).json()
    assert {s["key"]: s["status"] for s in d["steps"]}["review"] == "DONE"
    assert d["next_action"]["step"] == "rules"
    assert (
        client.put(
            f"{API}/admin/workflow/steps/review", headers=h, json={"academic_year": "2099-00"}
        ).status_code
        == 409
    )
    assert (
        client.put(
            f"{API}/admin/workflow/steps/bogus", headers=h, json={"academic_year": YEAR}
        ).status_code
        == 422
    )
    assert (
        client.put(
            f"{API}/admin/workflow/steps/review",
            headers=login(client, FAC),
            json={"academic_year": YEAR},
        ).status_code
        == 403
    )


def test_remind_queues_one_notification_per_day(client, db: Session, clean_workflow) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    body = {"academic_year": YEAR, "department": "CSE"}
    assert (
        client.post(f"{API}/admin/registration/remind", headers=h, json=body).json()["queued"] == 1
    )
    assert (
        client.post(f"{API}/admin/registration/remind", headers=h, json=body).json()["queued"] == 0
    )
    hod = login(client, HOD)
    items = client.get(f"{API}/me/notifications", headers=hod).json()["items"]
    assert items[0]["title"] == "Registration upload pending"
    assert (
        client.post(
            f"{API}/admin/registration/remind",
            headers=h,
            json={"academic_year": YEAR, "department": "NOPE"},
        ).status_code
        == 404
    )


def test_review_summary_and_clash_matrix(client) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    r = client.get(f"{API}/admin/review?academic_year={YEAR}", headers=h).json()
    assert r["totals"] == {"students": 330, "courses": 18, "departments": 3}
    c = next(x for x in r["courses"] if x["code"] == "CSE304")
    assert c["type"] == "DESIGN" and c["duration_minutes"] == 240 and c["students"] == 110
    m = client.get(
        f"{API}/admin/review/clashes?academic_year={YEAR}&codes=CSE301,CSE302,ECE301", headers=h
    ).json()
    codes = [x["code"] for x in m["courses"]]
    i, j, k = codes.index("CSE301"), codes.index("CSE302"), codes.index("ECE301")
    assert m["matrix"][i][j] == m["matrix"][j][i] == 110  # every CSE student takes both cores
    assert m["matrix"][i][k] == 0 and m["matrix"][i][i] is None


def test_course_edit_changes_duration_and_is_audited(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    assert (
        client.put(f"{API}/admin/courses/CSE302", headers=h, json={"credits": 4}).status_code == 200
    )
    r = client.get(f"{API}/admin/review?academic_year={YEAR}", headers=h).json()
    assert next(x for x in r["courses"] if x["code"] == "CSE302")["duration_minutes"] == 180
    logs = client.get(f"{API}/admin/audit-logs?action=course.update", headers=h).json()["items"]
    assert logs[0]["actor_name"] == "Exam Section" and logs[0]["before"] == {"credits": 2}
    db.execute(update(Course).where(Course.course_code == "CSE302").values(credits=2))
    db.commit()
    assert (
        client.put(f"{API}/admin/courses/NOPE", headers=h, json={"credits": 3}).status_code == 404
    )
    assert client.put(f"{API}/admin/courses/CSE302", headers=h, json={}).status_code == 422


# ---------------- rules ----------------


def test_rule_catalog_lists_the_nine_timetable_rules(client) -> None:  # type: ignore[no-untyped-def]
    cat = client.get(f"{API}/admin/rule-catalog", headers=login(client, ADMIN)).json()
    assert len(cat["rules"]) == 9 and cat["active"] == 9
    gap = next(r for r in cat["rules"] if r["key"] == "min_gap_between_papers")
    assert gap["severity"] == "soft" and gap["params"][0]["key"] == "exam.min_gap_days"
    keys = {s["key"] for s in cat["settings"]}
    assert "duty.blocks_per_reliever" in keys and "rule.one_paper_per_day.enabled" not in keys


def test_presets_save_and_load(client, db: Session, clean_workflow) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    assert (
        client.put(
            f"{API}/admin/rules/exam.min_gap_days", headers=h, json={"value": "2"}
        ).status_code
        == 200
    )
    assert (
        client.post(f"{API}/admin/rule-presets", headers=h, json={"name": "Wide gaps"}).status_code
        == 201
    )
    r = client.post(f"{API}/admin/rule-presets/load", headers=h, json={"name": "Standard rules"})
    assert r.status_code == 200 and r.json()["changed"] >= 1
    assert db.scalar(select(RuleConfig.value).where(RuleConfig.key == "exam.min_gap_days")) == "1"
    client.post(f"{API}/admin/rule-presets/load", headers=h, json={"name": "Wide gaps"})
    db.expire_all()
    assert db.scalar(select(RuleConfig.value).where(RuleConfig.key == "exam.min_gap_days")) == "2"
    names = [p["name"] for p in client.get(f"{API}/admin/rule-presets", headers=h).json()]
    assert names == ["Standard rules", "Wide gaps"]
    assert (
        client.post(
            f"{API}/admin/rule-presets", headers=h, json={"name": "standard rules"}
        ).status_code
        == 422
    )
    client.post(f"{API}/admin/rule-presets/load", headers=h, json={"name": "Standard rules"})


# ---------------- rooms ----------------


def test_room_create_edit_delete(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    r = client.post(
        f"{API}/admin/rooms",
        headers=h,
        json={
            "building": "EC",
            "room_no": "l901",
            "rows": 10,
            "columns": 8,
            "usable_capacity": 70,
        },
    )
    assert r.status_code == 201
    rid = r.json()["id"]
    room = next(x for x in client.get(f"{API}/admin/rooms", headers=h).json() if x["id"] == rid)
    assert room["room_no"] == "L901" and room["capacity"] == 80 and room["effective_capacity"] == 70
    dup = client.post(
        f"{API}/admin/rooms",
        headers=h,
        json={"building": "EC", "room_no": "L901", "rows": 2, "columns": 2},
    )
    assert dup.status_code == 422
    assert (
        client.post(
            f"{API}/admin/rooms",
            headers=h,
            json={"building": "EC", "room_no": "Z1", "rows": 0, "columns": 8},
        ).status_code
        == 422
    )
    e = client.put(
        f"{API}/admin/rooms/{rid}/layout",
        headers=h,
        json={"building": "EC", "room_no": "L901", "rows": 5, "columns": 8},
    )
    assert e.status_code == 200
    db.expire_all()
    assert db.get(Room, rid).usable_capacity == 40  # clipped to the new grid
    assert client.delete(f"{API}/admin/rooms/{rid}", headers=h).status_code == 200
    assert client.delete(f"{API}/admin/rooms/{rid}", headers=h).status_code == 404
    used = db.scalar(select(Room.id).order_by(Room.id).limit(1))  # seed blocks use the first rooms
    assert client.delete(f"{API}/admin/rooms/{used}", headers=h).status_code == 409


# ---------------- reports, ops, portals (with a published timetable + confirmed seating + roster) ----------------


@pytest.fixture
def pipeline(client, db: Session):  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    publish_timetable(client, h)
    sp = make_plan(client, h)
    assert client.post(f"{API}/seating/plans/{sp['id']}/confirm", headers=h).status_code == 200
    r = client.post(f"{API}/duty/plans", headers=h, json={"academic_year": YEAR})
    dp = client.get(f"{API}/duty/plans/{r.json()['id']}", headers=h).json()
    assert client.post(f"{API}/duty/plans/{dp['id']}/publish", headers=h).status_code == 200
    yield h, dp
    db.rollback()
    db.execute(delete(DutyAssignment))
    db.execute(delete(DutyPlan))
    db.execute(delete(FacultyLeave))
    db.execute(delete(HallReadiness))
    db.commit()


def test_reports_with_data(client, pipeline) -> None:  # type: ignore[no-untyped-def]
    h, _ = pipeline
    tt = client.get(f"{API}/reports/timetable.csv?academic_year={YEAR}", headers=h)
    rows = list(csv.DictReader(io.StringIO(tt.content.decode("utf-8-sig"))))
    assert len(rows) == 18 and all(r["session"] in ("FN", "AN") for r in rows)
    duty = list(
        csv.DictReader(
            io.StringIO(
                client.get(
                    f"{API}/reports/duty-roster.csv?academic_year={YEAR}", headers=h
                ).content.decode("utf-8-sig")
            )
        )
    )
    assert duty and {"DCS", "SUPERVISOR"} <= {r["duty_type"] for r in duty}
    seats = client.get(f"{API}/reports/seating.csv?academic_year={YEAR}", headers=h).content.decode(
        "utf-8-sig"
    )
    assert seats.count("\n") - 1 == sum(int(r["students"]) for r in rows)
    for path in ("timetable.pdf", "duty-roster.pdf", "seating.pdf"):
        r = client.get(f"{API}/reports/{path}?academic_year={YEAR}", headers=h)
        assert r.status_code == 200 and r.content[:4] == b"%PDF", path
    z = zipfile.ZipFile(
        io.BytesIO(client.get(f"{API}/reports/bundle.zip?academic_year={YEAR}", headers=h).content)
    )
    assert {
        "timetable.csv",
        "timetable.pdf",
        "seating.csv",
        "duty-roster.csv",
        "faculty-workload.csv",
    } <= set(z.namelist())
    assert (
        client.get(f"{API}/reports/timetable.xml?academic_year={YEAR}", headers=h).status_code
        == 404
    )


def test_duty_matrix(client, pipeline) -> None:  # type: ignore[no-untyped-def]
    h, dp = pipeline
    m = client.get(f"{API}/duty/plans/{dp['id']}/matrix?size=500", headers=h).json()
    assert m["total"] == 40 and len(m["sessions"]) == len(dp["summary"]["sessions"])
    cells = sum(len(v) for row in m["items"] for v in row["cells"].values())
    assert cells == dp["summary"]["fairness"]["total_duties"]


def test_ops_checklist_and_attendance(client, pipeline) -> None:  # type: ignore[no-untyped-def]
    staff = login(client, STAFF)
    s = client.get(f"{API}/ops/sessions?academic_year={YEAR}", headers=staff).json()["items"][0]
    o = client.get(
        f"{API}/ops/overview?academic_year={YEAR}&day={s['date']}&shift={s['session']}",
        headers=staff,
    ).json()
    assert (
        o["stats"]["halls"] == s["halls"]
        and o["stats"]["ready"] == 0
        and o["stats"]["duty_roster"] == "PUBLISHED"
    )
    hall = o["halls"][0]
    r = client.put(
        f"{API}/ops/halls",
        headers=staff,
        json={
            "date": s["date"],
            "shift": s["session"],
            "room_ids": [hall["room_id"]],
            "ready": True,
        },
    )
    assert r.status_code == 200
    o2 = client.get(
        f"{API}/ops/overview?academic_year={YEAR}&day={s['date']}&shift={s['session']}",
        headers=staff,
    ).json()
    assert o2["stats"]["ready"] == 1
    bad = client.put(
        f"{API}/ops/halls",
        headers=staff,
        json={"date": s["date"], "shift": "FN", "room_ids": [hall["room_id"]]},
    )
    assert bad.status_code == 422
    pdf = client.get(f"{API}/reports/attendance.pdf?block_id={hall['block_id']}", headers=staff)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    sess = client.get(
        f"{API}/reports/attendance.pdf?day={s['date']}&shift={s['session']}", headers=staff
    )
    assert sess.status_code == 200
    tickets = client.get(
        f"{API}/reports/hall-tickets.pdf?block_id={hall['block_id']}&academic_year={YEAR}",
        headers=staff,
    )
    assert tickets.status_code == 200 and tickets.content[:4] == b"%PDF"


def test_student_portal(client, pipeline) -> None:  # type: ignore[no-untyped-def]
    h = login(client, STU)
    courses = client.get(f"{API}/me/courses?academic_year={YEAR}", headers=h).json()["items"]
    assert len(courses) == 5 and all(c["name"] for c in courses)
    r = client.get(f"{API}/me/hall-ticket.pdf?academic_year={YEAR}", headers=h)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    titles = [n["title"] for n in client.get(f"{API}/me/notifications", headers=h).json()["items"]]
    assert "Timetable published" in titles
    assert (
        client.get(
            f"{API}/me/hall-ticket.pdf?academic_year={YEAR}", headers=login(client, FAC)
        ).status_code
        == 403
    )


def test_hod_portal(client, pipeline) -> None:  # type: ignore[no-untyped-def]
    o = client.get(f"{API}/hod/overview?academic_year={YEAR}", headers=login(client, HOD)).json()
    assert o["department"] == "CSE" and o["roster_published"]
    assert o["faculty"] and all(f["email"].endswith("@demo.edu") for f in o["faculty"])
    assert sum(len(f["duties"]) for f in o["faculty"]) > 0
    assert o["exams"] and all(e["course_code"].startswith("CSE") for e in o["exams"])
    assert (
        client.get(
            f"{API}/hod/overview?academic_year={YEAR}", headers=login(client, FAC)
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"{API}/hod/overview?academic_year={YEAR}", headers=login(client, STU)
        ).status_code
        == 403
    )


def test_academic_years(client) -> None:  # type: ignore[no-untyped-def]
    assert (
        YEAR in client.get(f"{API}/meta/academic-years", headers=login(client, STU)).json()["items"]
    )
