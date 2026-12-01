import io
from collections import defaultdict
from datetime import date
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, Exam, Holiday, Notification, Shift
from app.modules.timetable import ocr, service, solver
from app.modules.timetable.params import exam_params
from app.modules.timetable.rules import REGISTRY, Rule, TimetableContext, Violation, register_rule
from tests.conftest import login

API = "/api/v1"
ADMIN, FAC, STU = "examsection@demo.edu", "faculty10@demo.edu", "1ke23cs001@demo.edu"
YEAR = "2025-26"
RANGE = {"academic_year": YEAR, "start_date": "2026-11-02", "end_date": "2026-11-20"}


def auto(client, h, **over):  # type: ignore[no-untyped-def]
    r = client.post(f"{API}/timetable/drafts/auto", headers=h, json={**RANGE, **over})
    assert r.status_code == 202, r.text
    return client.get(f"{API}/timetable/drafts/{r.json()['id']}", headers=h).json()


@pytest.fixture
def published(client, db: Session):  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    d = auto(client, h)
    assert d["status"] == "READY", d
    r = client.post(f"{API}/timetable/drafts/{d['id']}/publish", headers=h)
    assert r.status_code == 200, r.text
    db.expire_all()
    return h


def exam_entries(db: Session) -> list[dict]:  # type: ignore[type-arg]
    db.expire_all()
    return [
        {"course_code": e.course_code, "date": e.date.isoformat(), "shift": e.shift.value}
        for e in db.scalars(select(Exam).where(Exam.academic_year == YEAR))
    ]


# ---------------- credits -> duration / marks ----------------


@pytest.mark.parametrize(
    ("credits", "design", "dur", "marks"),
    [(2, False, 2.0, 60), (3, False, 3.0, 100), (4, False, 3.0, 100), (2, True, 4.0, 100)],
)
def test_credits_mapping(credits: int, design: bool, dur: float, marks: int) -> None:
    from app.core.rules_store import DEFAULT_RULES

    cfg = {k: v[0] for k, v in DEFAULT_RULES.items()}
    assert exam_params(credits, design, cfg) == (dur, marks)


def test_mapping_comes_only_from_config() -> None:
    from app.core.rules_store import DEFAULT_RULES

    cfg = {k: v[0] for k, v in DEFAULT_RULES.items()} | {
        "exam.duration.standard_3cr": "2.5",
        "exam.marks.3cr": "80",
        "exam.credits_short_max": "3",
    }
    assert exam_params(3, False, cfg) == (2.0, 60)  # threshold moved by config alone
    assert exam_params(4, False, cfg) == (2.5, 80)


# ---------------- auto-generate ----------------


def test_auto_no_student_has_two_papers_in_a_day(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    d = auto(client, login(client, ADMIN))
    assert d["status"] == "READY" and d["validation"]["ok"] is True and d["progress"] == 100
    assert d["method"].startswith("cp-sat")
    assert len(d["entries"]) == 18
    enrol = service.load_enrolment(db, 1, YEAR)
    per_day: dict[tuple[str, str], int] = defaultdict(int)
    for e in d["entries"]:
        for usn in enrol[e["course_code"]]:
            per_day[(usn, e["date"])] += 1
    assert max(per_day.values()) == 1
    assert all(date.fromisoformat(e["date"]).weekday() != 6 for e in d["entries"])  # no Sundays


def test_infeasible_explained(client) -> None:  # type: ignore[no-untyped-def]
    d = auto(client, login(client, ADMIN), end_date="2026-11-04")  # 3 days, students have 5 papers
    assert d["status"] == "FAILED"
    assert "5 papers" in d["error"] or "pairwise share students" in d["error"]
    assert "Extend" in d["error"]


def test_job_is_idempotent(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    d = auto(client, login(client, ADMIN))
    first = db.get(service.TimetableDraft, d["id"]).entries  # type: ignore[union-attr]
    again = service.run_draft_job(db, d["id"])
    assert again.entries == first and again.status.value == "READY"


def test_solver_capacity_and_clique_explanations() -> None:
    enrol = {"A": {"1", "2"}, "B": {"1", "3"}, "C": {"1", "4"}}
    r = solver.solve(enrol, [date(2026, 11, 2), date(2026, 11, 3)], 0)
    assert r.status == "INFEASIBLE" and "3" in r.explanation
    big = solver.solve({"A": set(map(str, range(100)))}, [date(2026, 11, 2)], 50)
    assert big.status == "INFEASIBLE" and "seats only 50" in big.explanation


# ---------------- validation report ----------------


def test_validation_lists_every_violating_student(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    d = auto(client, h)
    entries = d["entries"]
    a = next(e for e in entries if e["course_code"] == "CSE301")
    for e in entries:
        if e["course_code"] == "CSE302":
            e["date"], e["shift"] = (
                a["date"],
                "AFTERNOON",
            )  # same day, other shift -> still a double
    r = client.put(f"{API}/timetable/drafts/{d['id']}/entries", headers=h, json=entries)
    rep = r.json()["validation"]
    assert rep["ok"] is False and rep["by_rule"]["one_paper_per_day"] == 110  # every CSE student
    v = rep["violations"][0]
    assert v["usn"].startswith("1KE23CS") and "CSE301" in v["message"] and "CSE302" in v["message"]
    # publish blocked with the report
    p = client.post(f"{API}/timetable/drafts/{d['id']}/publish", headers=h)
    assert p.status_code == 409 and p.json()["detail"]["report"]["ok"] is False


def test_missing_course_and_unknown_course_reported(client) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    d = auto(client, h)
    entries = [e for e in d["entries"] if e["course_code"] != "ECE301"] + [
        {"course_code": "ZZZ999", "date": "2026-11-09", "shift": "MORNING"}
    ]
    rep = client.put(f"{API}/timetable/drafts/{d['id']}/entries", headers=h, json=entries).json()[
        "validation"
    ]
    assert {"all_courses_scheduled", "known_course"} <= set(rep["by_rule"])


# ---------------- publish ----------------


def test_publish_writes_exams_from_credit_config_and_notifies(
    client, db: Session, published
) -> None:  # type: ignore[no-untyped-def]
    ex = {e.course_code: e for e in db.scalars(select(Exam).where(Exam.academic_year == YEAR))}
    assert (ex["CSE301"].duration_hours, ex["CSE301"].max_marks) == (3.0, 100)  # 3 credits
    assert (ex["CSE302"].duration_hours, ex["CSE302"].max_marks) == (2.0, 60)  # 2 credits
    assert (ex["CSE304"].duration_hours, ex["CSE304"].max_marks) == (4.0, 100)  # design
    assert ex["CSE301"].start_time.strftime("%H:%M") in ("09:30", "14:00")
    n = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.type == "TIMETABLE_PUBLISHED")
    )
    assert n >= 330


def test_publish_idempotent_and_replaces(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    d = auto(client, h)
    assert (
        client.post(f"{API}/timetable/drafts/{d['id']}/publish", headers=h).json()["status"]
        == "PUBLISHED"
    )
    again = client.post(f"{API}/timetable/drafts/{d['id']}/publish", headers=h).json()
    assert again["already_published"] is True
    assert db.scalar(select(func.count()).select_from(Exam).where(Exam.academic_year == YEAR)) == 18
    d2 = auto(client, h)  # a newer timetable replaces the old one; the old draft is superseded
    client.post(f"{API}/timetable/drafts/{d2['id']}/publish", headers=h)
    assert (
        client.get(f"{API}/timetable/drafts/{d['id']}", headers=h).json()["status"] == "SUPERSEDED"
    )
    assert db.scalar(select(func.count()).select_from(Exam).where(Exam.academic_year == YEAR)) == 18


def test_changing_config_changes_published_output(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    client.put(f"{API}/admin/rules/exam.duration.standard_3cr", headers=h, json={"value": "2.5"})
    try:
        d = auto(client, h)
        client.post(f"{API}/timetable/drafts/{d['id']}/publish", headers=h)
        db.expire_all()
        assert (
            db.scalar(
                select(Exam.duration_hours).where(
                    Exam.course_code == "CSE301", Exam.academic_year == YEAR
                )
            )
            == 2.5
        )
    finally:
        client.put(f"{API}/admin/rules/exam.duration.standard_3cr", headers=h, json={"value": "3"})


def test_my_timetable_student_sees_own_courses(client, published) -> None:  # type: ignore[no-untyped-def]
    r = client.get(f"{API}/me/timetable?academic_year={YEAR}", headers=login(client, STU)).json()
    assert {i["course_code"] for i in r["items"]} == {
        "CSE301",
        "CSE302",
        "CSE303",
        "CSE304",
        "CSEE2",
    }


# ---------------- postponement / emergency holiday ----------------


def test_postpone_auto_reschedules_without_double_papers(client, db: Session, published) -> None:  # type: ignore[no-untyped-def]
    before = {e["course_code"]: e for e in exam_entries(db)}["CSE301"]
    r = client.post(
        f"{API}/admin/exams/postpone",
        headers=published,
        json={"academic_year": YEAR, "course_codes": ["CSE301"], "reason": "Faculty bereavement"},
    )
    assert r.status_code == 200, r.text
    moved = r.json()["rescheduled"][0]
    assert moved["to"]["date"] > before["date"] and moved["students_notified"] == 110
    rep = service.validate_entries(db, 1, YEAR, exam_entries(db))
    assert rep["ok"], rep["violations"][:3]
    assert (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.type == "EXAM_RESCHEDULED")
        )
        >= 110
    )
    assert (
        db.scalar(
            select(Exam.status).where(Exam.course_code == "CSE301", Exam.academic_year == YEAR)
        )
        == "RESCHEDULED"
    )
    assert (
        db.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.action == "exam.postpone")
        )
        >= 1
    )


def test_postpone_manual_conflict_rejected_and_atomic(client, db: Session, published) -> None:  # type: ignore[no-untyped-def]
    ex = {e["course_code"]: e for e in exam_entries(db)}
    r = client.post(
        f"{API}/admin/exams/postpone",
        headers=published,
        json={
            "academic_year": YEAR,
            "course_codes": ["CSE301"],
            "reason": "Test reason",
            "new_date": ex["CSE302"]["date"],
            "new_shift": "AFTERNOON",
        },
    )
    assert r.status_code == 409 and "already have a paper" in r.json()["detail"]
    assert {e["course_code"]: e for e in exam_entries(db)}["CSE301"] == ex["CSE301"]  # unchanged


def test_postpone_manual_valid_slot(client, db: Session, published) -> None:  # type: ignore[no-untyped-def]
    r = client.post(
        f"{API}/admin/exams/postpone",
        headers=published,
        json={
            "academic_year": YEAR,
            "course_codes": ["CSE301"],
            "reason": "Test reason",
            "new_date": "2026-11-19",
            "new_shift": "MORNING",
        },
    )
    assert r.status_code == 200 and r.json()["rescheduled"][0]["to"] == {
        "date": "2026-11-19",
        "shift": "MORNING",
    }


def test_postpone_validation(client, published) -> None:  # type: ignore[no-untyped-def]
    base = {"academic_year": YEAR, "reason": "Test reason"}
    assert (
        client.post(
            f"{API}/admin/exams/postpone",
            headers=published,
            json={**base, "course_codes": ["NOPE"]},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"{API}/admin/exams/postpone",
            headers=published,
            json={**base, "course_codes": ["CSE301"], "new_date": "2026-11-19"},
        ).status_code
        == 422
    )


def test_emergency_holiday_moves_exams_and_is_idempotent(client, db: Session, published) -> None:  # type: ignore[no-untyped-def]
    day = next(e["date"] for e in exam_entries(db))
    try:
        r = client.post(
            f"{API}/admin/holidays", headers=published, json={"date": day, "reason": "Heavy rain"}
        )
        assert r.status_code == 200 and r.json()["rescheduled"], r.text
        assert not any(e["date"] == day for e in exam_entries(db))
        assert service.validate_entries(db, 1, YEAR, exam_entries(db))["ok"]
        again = client.post(
            f"{API}/admin/holidays", headers=published, json={"date": day, "reason": "Heavy rain"}
        ).json()
        assert again["already_declared"] is True and again["rescheduled"] == []
        assert any(
            h["date"] == day for h in client.get(f"{API}/admin/holidays", headers=published).json()
        )
    finally:
        for h in db.scalars(select(Holiday)):
            db.delete(h)
        db.commit()


def test_postpone_and_holiday_rbac(client, published) -> None:  # type: ignore[no-untyped-def]
    for who in (FAC, STU):
        h = login(client, who)
        assert (
            client.post(
                f"{API}/admin/holidays",
                headers=h,
                json={"date": "2026-11-10", "reason": "Test reason"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"{API}/admin/exams/postpone",
                headers=h,
                json={"academic_year": YEAR, "course_codes": ["CSE301"], "reason": "Test reason"},
            ).status_code
            == 403
        )
        assert client.post(f"{API}/timetable/drafts/auto", headers=h, json=RANGE).status_code == 403
    assert client.get(f"{API}/me/timetable").status_code == 401


# ---------------- OCR upload ----------------


_BUNDLED_FONT = Path(__file__).resolve().parents[1] / "app" / "assets" / "fonts" / "DejaVuSans.ttf"


def _scanned_pdf(lines: list[str]) -> bytes:
    font = ImageFont.truetype(str(_BUNDLED_FONT), 34)
    img = Image.new("RGB", (1700, 90 + 70 * len(lines)), "white")
    dr = ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        dr.text((60, 50 + 70 * i), ln, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, "PDF", resolution=200)
    return buf.getvalue()


def test_scanned_pdf_extracts_and_can_be_corrected(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    pdf = _scanned_pdf(
        [
            "University Examination Timetable",
            "02/11/2026 FN CSE301 Data Structures",
            "02/11/2026 AN ECE301 Signals",
            "03/11/2026 FN CSE302 Algorithms",
            "03/11/2026 AN CIVIL301 Structures",
            "04/11/2026 FN CSEE1 Elective One",
        ]
    )
    assert not ocr.has_text_layer(pdf)
    h = login(client, ADMIN)
    r = client.post(
        f"{API}/timetable/drafts/upload",
        headers=h,
        files={"file": ("tt.pdf", pdf, "application/pdf")},
        data={"academic_year": YEAR},
    )
    assert r.status_code == 202
    d = client.get(f"{API}/timetable/drafts/{r.json()['id']}", headers=h).json()
    assert d["status"] == "READY" and d["method"] == "ocr", d
    got = {e["course_code"]: e for e in d["entries"]}
    assert {"CSE301", "ECE301", "CSE302", "CIVIL301", "CSEE1"} <= set(got)
    assert (got["CSE301"]["date"], got["CSE301"]["shift"]) == ("2026-11-02", "MORNING")
    assert (got["ECE301"]["date"], got["ECE301"]["shift"]) == ("2026-11-02", "AFTERNOON")
    # review/correct: fix one cell; the edited cell is high-confidence + marked edited
    entries = d["entries"]
    i = next(k for k, e in enumerate(entries) if e["course_code"] == "CSE302")
    entries[i]["date"] = "2026-11-10"
    out = client.put(f"{API}/timetable/drafts/{d['id']}/entries", headers=h, json=entries).json()
    fixed = out["entries"][i]
    assert (
        fixed["date"] == "2026-11-10"
        and fixed["edited"] is True
        and fixed["low_confidence"] is False
    )
    assert (
        "all_courses_scheduled" in out["validation"]["by_rule"]
    )  # remaining courses not in the upload


class FakeOcr:
    def extract(self, data: bytes) -> list[dict]:  # type: ignore[type-arg]
        return [
            {"text": "Date: 05/11/2026", "confidence": 0.9},
            {"text": "FN", "confidence": 0.9},
            {"text": "CSE3O1 Data Structures", "confidence": 0.9},  # O for 0 -> fuzzy
            {"text": "ECE301", "confidence": 0.5},  # low line confidence
            {"text": "AN CSE302 12/11/2026", "confidence": 0.95},
            {"text": "CIVIL301 no date here", "confidence": 0.95},
        ]


def test_low_confidence_cells_flagged(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    from app.models import User as U

    admin = db.scalars(select(U).where(U.email == ADMIN)).one()
    d = service.create_upload_draft(db, admin, YEAR, "scan.pdf", b"%PDF-1.4 fake")
    done = service.run_draft_job(db, d.id, ocr_engine=FakeOcr())
    got = {e["course_code"]: e for e in done.entries}  # type: ignore[union-attr]
    assert (
        got["CSE301"]["low_confidence"] is True and got["CSE301"]["date"] == "2026-11-05"
    )  # fuzzy-matched
    assert got["ECE301"]["low_confidence"] is True  # 0.5 line confidence
    assert got["CSE302"]["low_confidence"] is False and got["CSE302"]["shift"] == "AFTERNOON"
    assert got["CIVIL301"]["date"] == "2026-11-12" or got["CIVIL301"]["date"] is None
    assert done.validation["by_rule"].get("complete_entries", 0) >= 0  # type: ignore[index]


def test_csv_timetable_upload(client) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    csv = "course_code,date,shift\nCSE301,2026-11-02,MORNING\nCSE302,03/11/2026,AFTERNOON\n"
    r = client.post(
        f"{API}/timetable/drafts/upload",
        headers=h,
        files={"file": ("t.csv", csv.encode(), "text/csv")},
        data={"academic_year": YEAR},
    )
    d = client.get(f"{API}/timetable/drafts/{r.json()['id']}", headers=h).json()
    assert (
        d["status"] == "READY" and d["entries"][1]["date"] == "2026-11-03" and d["method"] == "csv"
    )
    assert (
        client.post(
            f"{API}/timetable/drafts/upload",
            headers=h,
            files={"file": ("t.txt", b"x", "text/plain")},
            data={"academic_year": YEAR},
        ).status_code
        == 422
    )


def test_text_pdf_uses_text_layer() -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    buf = io.BytesIO()
    st = getSampleStyleSheet()["Normal"]
    SimpleDocTemplate(buf, pagesize=A4).build(
        [Paragraph("02/11/2026 FN CSE301", st), Paragraph("03/11/2026 AN CSE302", st)]
    )
    lines, method = ocr.extract_lines(buf.getvalue())
    assert method == "text"
    es = ocr.parse_timetable_lines(lines, {"CSE301", "CSE302"})
    assert [(e["course_code"], e["date"], e["shift"]) for e in es] == [
        ("CSE301", "2026-11-02", "MORNING"),
        ("CSE302", "2026-11-03", "AFTERNOON"),
    ]


# ---------------- rule plug-in (docs/ADDING_A_RULE.md) ----------------


def test_new_rule_plugs_in_without_touching_existing(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    @register_rule
    class NoMorningOnFirstDay(Rule):
        key = "demo_no_first_day_morning"
        description = "Demo rule"

        def validate(self, ctx: TimetableContext) -> list[Violation]:
            return [
                Violation(self.key, f"{p.course_code} on first morning", course_code=p.course_code)
                for p in ctx.placements
                if p.date.isoformat() == "2026-11-02" and p.shift == Shift.MORNING
            ]

    try:
        h = login(client, ADMIN)
        assert (
            "rule.demo_no_first_day_morning.enabled"
            in client.get(f"{API}/admin/rules", headers=h).json()
        )
        rep = service.validate_entries(
            db, 1, YEAR, [{"course_code": "CSE301", "date": "2026-11-02", "shift": "MORNING"}]
        )
        assert (
            rep["by_rule"]["demo_no_first_day_morning"] == 1
            and "one_paper_per_day" in rep["rules_run"]
        )
        client.put(
            f"{API}/admin/rules/rule.demo_no_first_day_morning.enabled",
            headers=h,
            json={"value": "false"},
        )
        rep = service.validate_entries(
            db, 1, YEAR, [{"course_code": "CSE301", "date": "2026-11-02", "shift": "MORNING"}]
        )
        assert "demo_no_first_day_morning" not in rep["by_rule"]
    finally:
        REGISTRY.pop("demo_no_first_day_morning", None)


def test_weekday_rule_example(db: Session) -> None:
    rep = service.validate_entries(
        db, 1, YEAR, [{"course_code": "CSE301", "date": "2026-11-01", "shift": "MORNING"}]
    )
    assert rep["by_rule"]["no_exam_on_weekdays"] == 1  # 2026-11-01 is a Sunday


# ---------------- soft gap (answer 6) ----------------


def _back_to_back(rep: dict) -> list[dict]:  # type: ignore[type-arg]
    return [v for v in rep["violations"] if v["rule"] == "min_gap_between_papers"]


def test_gap_is_soft_warning_not_blocker(db: Session) -> None:
    a = [
        {"course_code": "CSE301", "date": "2026-11-02", "shift": "MORNING"},
        {"course_code": "CSE302", "date": "2026-11-03", "shift": "MORNING"},
    ]  # back-to-back days
    rep = service.validate_entries(db, 1, YEAR, a)
    b2b = _back_to_back(rep)
    assert len(b2b) == 110 and all(
        v["severity"] == "warning" for v in b2b
    )  # every CSE student listed
    assert "back-to-back" in b2b[0]["message"] and rep["warnings"] >= 110
    assert not any(
        v["rule"] == "one_paper_per_day" for v in rep["violations"]
    )  # hard rule still satisfied
    a[1]["date"] = "2026-11-04"  # one free day between -> OK for default gap=1
    assert _back_to_back(service.validate_entries(db, 1, YEAR, a)) == []


def test_gap_parameter_is_configurable(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    entries = [
        {"course_code": "CSE301", "date": "2026-11-02", "shift": "MORNING"},
        {"course_code": "CSE302", "date": "2026-11-04", "shift": "MORNING"},
    ]
    try:
        client.put(f"{API}/admin/rules/exam.min_gap_days", headers=h, json={"value": "2"})
        assert len(_back_to_back(service.validate_entries(db, 1, YEAR, entries))) == 110
        client.put(
            f"{API}/admin/rules/exam.min_gap_days", headers=h, json={"value": "0"}
        )  # ISA: allow back-to-back
        assert _back_to_back(service.validate_entries(db, 1, YEAR, entries)) == []
        client.put(f"{API}/admin/rules/exam.min_gap_days", headers=h, json={"value": "1"})
        client.put(
            f"{API}/admin/rules/rule.min_gap_between_papers.enabled",
            headers=h,
            json={"value": "false"},
        )
        entries[1]["date"] = "2026-11-03"
        assert (
            "min_gap_between_papers"
            not in service.validate_entries(db, 1, YEAR, entries)["rules_run"]
        )
    finally:
        client.put(f"{API}/admin/rules/exam.min_gap_days", headers=h, json={"value": "1"})
        client.put(
            f"{API}/admin/rules/rule.min_gap_between_papers.enabled",
            headers=h,
            json={"value": "true"},
        )


def test_auto_honours_gap_when_window_allows(client) -> None:  # type: ignore[no-untyped-def]
    d = auto(client, login(client, ADMIN))
    assert d["validation"]["ok"] and _back_to_back(d["validation"]) == []


def test_short_window_still_produces_timetable_and_lists_back_to_back(client) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    d = auto(
        client, h, end_date="2026-11-07"
    )  # 6 exam days: 5 papers fit, but not all with a free day between
    assert d["status"] == "READY", d["error"]
    rep = d["validation"]
    assert rep["ok"] is True and rep["errors"] == 0  # hard rules hold
    assert _back_to_back(rep), "back-to-back cases must be listed in the conflict report"
    assert all(v["severity"] == "warning" and v["usn"] for v in _back_to_back(rep))
    p = client.post(f"{API}/timetable/drafts/{d['id']}/publish", headers=h)
    assert p.status_code == 200  # warnings do not block publishing


def test_window_too_short_for_hard_rule_still_fails_with_explanation(client) -> None:  # type: ignore[no-untyped-def]
    d = auto(client, login(client, ADMIN), end_date="2026-11-05")  # 4 days < 5 papers
    assert d["status"] == "FAILED" and "Extend" in d["error"]


# ---------------- session times table + end time (answer 4) ----------------


def test_sessions_seeded_and_editable(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    a = login(client, ADMIN)
    assert client.get(f"{API}/admin/sessions", headers=a).json() == [
        {"code": "FN", "shift": "MORNING", "start_time": "09:30"},
        {"code": "AN", "shift": "AFTERNOON", "start_time": "14:00"},
    ]
    assert (
        client.put(
            f"{API}/admin/sessions/FN", headers=login(client, FAC), json={"start_time": "09:00"}
        ).status_code
        == 403
    )
    assert (
        client.put(f"{API}/admin/sessions/FN", headers=a, json={"start_time": "9am"}).status_code
        == 422
    )
    assert (
        client.put(f"{API}/admin/sessions/XX", headers=a, json={"start_time": "09:00"}).status_code
        == 404
    )
    try:
        assert (
            client.put(
                f"{API}/admin/sessions/FN", headers=a, json={"start_time": "09:00"}
            ).status_code
            == 200
        )
        d = auto(client, a)
        client.post(f"{API}/timetable/drafts/{d['id']}/publish", headers=a)
        db.expire_all()
        fn = db.scalars(
            select(Exam).where(Exam.academic_year == YEAR, Exam.shift == Shift.MORNING)
        ).first()
        assert fn is not None and fn.start_time.strftime("%H:%M") == "09:00"
        dur_min = round(fn.duration_hours * 60)
        assert (
            fn.end_time is not None
            and (fn.end_time.hour * 60 + fn.end_time.minute) == 9 * 60 + dur_min
        )
        r = client.get(
            f"{API}/me/timetable?academic_year={YEAR}", headers=login(client, STU)
        ).json()["items"][0]
        assert {"end_time", "duration_minutes"} <= set(r)
        # re-time already published exams only when asked
        up = client.put(
            f"{API}/admin/sessions/FN",
            headers=a,
            json={"start_time": "10:00", "apply_to_published": True},
        )
        assert up.json()["applied_to_published_exams"] >= 1
        db.expire_all()
        assert db.get(Exam, fn.id).start_time.strftime("%H:%M") == "10:00"  # type: ignore[union-attr]
    finally:
        client.put(f"{API}/admin/sessions/FN", headers=a, json={"start_time": "09:30"})
    assert (
        db.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.action == "session.update")
        )
        >= 2
    )


# ---------------- same-day postponement + later-date rule (answer 5) ----------------


def _first(db: Session, code: str = "CSE301") -> Exam:
    db.expire_all()
    return db.scalars(
        select(Exam).where(Exam.course_code == code, Exam.academic_year == YEAR)
    ).one()


def test_postponement_must_move_to_a_later_date(client, db: Session, published) -> None:  # type: ignore[no-untyped-def]
    ex = _first(db)
    r = client.post(
        f"{API}/admin/exams/postpone",
        headers=published,
        json={
            "academic_year": YEAR,
            "course_codes": ["CSE301"],
            "reason": "Test reason",
            "new_date": "2026-11-01",
            "new_shift": "MORNING",
        },
    )
    assert r.status_code == 409 and "must be later" in r.json()["detail"]
    assert _first(db).date == ex.date


def test_same_day_postponement_default_off_then_explicit_override(
    client, db: Session, published
) -> None:  # type: ignore[no-untyped-def]
    ex = _first(db)
    other = "AFTERNOON" if ex.shift == Shift.MORNING else "MORNING"
    body = {
        "academic_year": YEAR,
        "course_codes": ["CSE301"],
        "reason": "Hall flooded in FN",
        "new_date": ex.date.isoformat(),
        "new_shift": other,
    }
    off = client.post(
        f"{API}/admin/exams/postpone", headers=published, json={**body, "same_day_override": True}
    )
    assert off.status_code == 409 and "disabled" in off.json()["detail"]  # toggle OFF by default
    try:
        client.put(
            f"{API}/admin/rules/exam.allow_same_day_postponement",
            headers=published,
            json={"value": "true"},
        )
        no_flag = client.post(f"{API}/admin/exams/postpone", headers=published, json=body)
        assert (
            no_flag.status_code == 409 and "explicit same_day_override" in no_flag.json()["detail"]
        )
        auto_mode = client.post(
            f"{API}/admin/exams/postpone",
            headers=published,
            json={
                "academic_year": YEAR,
                "course_codes": ["CSE301"],
                "reason": "Hall flooded",
                "same_day_override": True,
            },
        )
        assert auto_mode.status_code == 422
        short = client.post(
            f"{API}/admin/exams/postpone",
            headers=published,
            json={**body, "reason": "x", "same_day_override": True},
        )
        assert short.status_code == 422
        ok = client.post(
            f"{API}/admin/exams/postpone",
            headers=published,
            json={**body, "same_day_override": True},
        )
        assert ok.status_code == 200, ok.text
        moved = ok.json()["rescheduled"][0]
        assert moved["same_day_override"] is True and moved["to"] == {
            "date": ex.date.isoformat(),
            "shift": other,
        }
        new = _first(db)
        assert new.shift.value == other and new.status == "RESCHEDULED"
        actions = set(
            db.scalars(select(AuditLog.action).where(AuditLog.entity.like("exam:%:CSE301")))
        )
        assert {"exam.postpone", "exam.postpone.same_day_override"} <= actions
        row = db.scalars(
            select(AuditLog)
            .where(AuditLog.action == "exam.postpone.same_day_override")
            .order_by(AuditLog.id.desc())
        ).first()
        assert row is not None and row.after["reason"] == "Hall flooded in FN"  # type: ignore[index]
        same = client.post(
            f"{API}/admin/exams/postpone",
            headers=published,
            json={**body, "new_shift": other, "same_day_override": True},
        )
        assert same.status_code == 409 and "already in that session" in same.json()["detail"]
    finally:
        client.put(
            f"{API}/admin/rules/exam.allow_same_day_postponement",
            headers=published,
            json={"value": "false"},
        )


def test_same_day_override_blocked_by_student_clash(client, db: Session, published) -> None:  # type: ignore[no-untyped-def]
    """Clash safety: if another paper with shared students were on that day, the override is refused."""
    ex = _first(db)
    try:
        client.put(
            f"{API}/admin/rules/exam.allow_same_day_postponement",
            headers=published,
            json={"value": "true"},
        )
        other = _first(db, "CSE302")
        other.date = ex.date  # force a same-day clash for the shared CSE cohort
        db.commit()
        r = client.post(
            f"{API}/admin/exams/postpone",
            headers=published,
            json={
                "academic_year": YEAR,
                "course_codes": ["CSE301"],
                "reason": "Test reason",
                "same_day_override": True,
                "new_date": ex.date.isoformat(),
                "new_shift": "AFTERNOON" if ex.shift == Shift.MORNING else "MORNING",
            },
        )
        assert r.status_code == 409 and "already have a paper" in r.json()["detail"]
    finally:
        client.put(
            f"{API}/admin/rules/exam.allow_same_day_postponement",
            headers=published,
            json={"value": "false"},
        )


def test_auto_postpone_reports_back_to_back_but_never_blocks(
    client, db: Session, published
) -> None:  # type: ignore[no-untyped-def]
    r = client.post(
        f"{API}/admin/exams/postpone",
        headers=published,
        json={"academic_year": YEAR, "course_codes": ["CSE301"], "reason": "Faculty unavailable"},
    )
    m = r.json()["rescheduled"][0]
    assert r.status_code == 200 and "back_to_back_students" in m and m["same_day_override"] is False
    assert _first(db).date.isoformat() > "2026-11-02"


class LowAccuracyOcr:
    """Engine stand-in that reports an OCR accuracy estimate the way OcrV2Engine does."""

    def __init__(self, accuracy: float) -> None:
        self.last_accuracy = accuracy

    def extract(self, data: bytes) -> list[dict]:  # type: ignore[type-arg]
        return FakeOcr().extract(data)


def test_low_ocr_accuracy_alerts_admins(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    from app.models import Notification
    from app.models import User as U

    admin = db.scalars(select(U).where(U.email == ADMIN)).one()
    d = service.create_upload_draft(db, admin, YEAR, "scan.pdf", b"%PDF-1.4 fake")
    done = service.run_draft_job(db, d.id, ocr_engine=LowAccuracyOcr(0.42))
    assert done.params["ocr_accuracy"] == 0.42  # type: ignore[index]
    alerts = db.scalars(
        select(Notification).where(Notification.type == "timetable.ocr_low_accuracy")
    ).all()
    assert any(a.user_id == admin.id and a.payload["draft_id"] == d.id for a in alerts)  # type: ignore[index]
    # a second run of the same draft does not duplicate the alert
    service.run_draft_job(db, d.id, ocr_engine=LowAccuracyOcr(0.42))
    again = db.scalars(
        select(Notification).where(Notification.type == "timetable.ocr_low_accuracy")
    ).all()
    assert len(again) == len(alerts)


def test_good_ocr_accuracy_does_not_alert(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    from app.models import Notification
    from app.models import User as U

    admin = db.scalars(select(U).where(U.email == ADMIN)).one()
    d = service.create_upload_draft(db, admin, YEAR, "scan.pdf", b"%PDF-1.4 fake")
    service.run_draft_job(db, d.id, ocr_engine=LowAccuracyOcr(0.91))
    assert not db.scalars(
        select(Notification)
        .where(Notification.type == "timetable.ocr_low_accuracy")
        .where(Notification.payload["draft_id"].as_integer() == d.id)  # type: ignore[attr-defined]
    ).all()
