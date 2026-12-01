# ruff: noqa: F811  (the world / mock fixtures are imported from test_notifications and then used as parameters)
"""Phase 10D: every output a person reads shows 12-hour times and AM/PM sessions, and nothing machine-facing changed.

Renders the main outputs from the seeded demo data (timetable, duty roster, seating chart, attendance sheet, hall tickets,
a supervision order, an exam reminder and a duty reminder) and fails if any of them shows a 24-hour time, "Forenoon",
"Noon", "Afternoon", "Morning" or the codes FN / AN. Also proves reminder de-duplication never depends on displayed text.
"""

import io
import re
from typing import Any

import pdfplumber
import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    Block,
    Notification,
    Order,
    OrderAssignment,
    OrderBatch,
    OrderTemplate,
)
from app.modules.exchange import service as exchange
from app.modules.notifications import service
from tests.conftest import login
from tests.test_notifications import (  # noqa: F401, F811  (fixtures: world needs mock)
    STUDENT,
    YEAR,
    _first_exam,
    _run_worker,
    _sent_reminders,
    _times,
    mock,
    world,
)
from tests.test_orders import generate, orders

API = "/api/v1"
# a 24-hour clock time that is not followed by AM/PM (9:30 AM and 12:30 PM are fine; "09:30", "14:00", "17:00" are not)
TIME_24H = re.compile(r"(?<![\d:])(?:[01]?\d|2[0-3]):[0-5]\d(?!\d|\s?[AP]M\b)")
OLD_WORDS = re.compile(r"forenoon|\bnoon\b|afternoon|morning", re.I)
OLD_CODES = re.compile(r"\bFN\b|\bAN\b")
AM_PM_TIME = re.compile(r"\b(?:[1-9]|1[0-2]):[0-5]\d [AP]M\b")
SESSION_AFTER_DATE = re.compile(r"\d{4}-\d{2}-\d{2} · (?:AM|PM)\b")


def text_of(pdf: bytes) -> str:
    assert pdf[:5] == b"%PDF-"
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        return "\n".join(p.extract_text() or "" for p in doc.pages)


def assert_people_friendly(name: str, text: str) -> None:
    assert text.strip(), name
    assert not TIME_24H.findall(text), (name, TIME_24H.findall(text)[:5])
    assert not OLD_WORDS.findall(text), (name, OLD_WORDS.findall(text)[:5])
    assert not OLD_CODES.findall(text), (name, OLD_CODES.findall(text)[:5])


@pytest.fixture
def shown(client, db: Session, world):  # type: ignore[no-untyped-def]
    yield world
    db.rollback()
    db.execute(delete(Order))
    db.execute(delete(OrderBatch))
    db.execute(delete(OrderAssignment))
    db.execute(delete(OrderTemplate))
    db.execute(delete(AuditLog).where(AuditLog.action.like("order.%")))
    db.commit()


def test_pdfs_and_orders_show_12_hour_times_and_am_pm_sessions(client, db: Session, shown) -> None:  # type: ignore[no-untyped-def]
    h = shown["admin"]
    blk = db.scalar(select(Block).order_by(Block.exam_date, Block.shift, Block.id).limit(1))
    assert blk is not None
    got: dict[str, str] = {}

    def fetch(name: str, url: str, headers: dict[str, str]) -> None:
        r = client.get(f"{API}{url}", headers=headers)
        assert r.status_code == 200, (name, r.status_code, r.text[:200])
        got[name] = text_of(r.content)

    fetch("timetable pdf", f"/reports/timetable.pdf?academic_year={YEAR}", h)
    fetch("duty roster pdf", f"/reports/duty-roster.pdf?academic_year={YEAR}", h)
    fetch("seating chart pdf", f"/seating/blocks/{blk.id}/chart.pdf", h)
    fetch("attendance sheet pdf", f"/reports/attendance.pdf?block_id={blk.id}", h)
    fetch(
        "hall tickets pdf", f"/reports/hall-tickets.pdf?block_id={blk.id}&academic_year={YEAR}", h
    )
    fetch(
        "student hall ticket pdf",
        f"/me/hall-ticket.pdf?academic_year={YEAR}",
        login(client, STUDENT),
    )
    generate(client, h)
    order = orders(db)[0]
    fetch("supervision order pdf", f"/admin/orders/{order.id}/pdf", h)

    for name, text in got.items():
        assert_people_friendly(name, text)

    for name in ("timetable pdf", "hall tickets pdf", "student hall ticket pdf"):
        assert AM_PM_TIME.search(got[name]), (name, "no 9:30 AM style time")
    assert re.search(r"\b(?:AM|PM)\b", got["timetable pdf"])
    for name in ("duty roster pdf", "seating chart pdf", "attendance sheet pdf"):
        assert SESSION_AFTER_DATE.search(got[name]), (name, "no 'date · AM/PM'")
    assert re.search(r"\b(?:AM|PM) session\b", got["supervision order pdf"])
    assert AM_PM_TIME.search(got["supervision order pdf"])


def test_reminders_and_notifications_show_12_hour_times(client, db: Session, shown, mock) -> None:  # type: ignore[no-untyped-def]
    e = _first_exam(db)
    t = _times(db, e)
    shown["clock"].t = t["eve"]
    _run_worker()
    shown["clock"].t = t["pre"]
    _run_worker()
    exam = _sent_reminders(mock, db, "EXAM_REMINDER")
    duty = _sent_reminders(mock, db, "DUTY_REMINDER")
    assert exam and duty
    for m in exam + duty:
        assert_people_friendly(f"reminder {m.title}", f"{m.title}\n{m.body}")
    assert any(
        AM_PM_TIME.search(m.body) for m in exam
    )  # "Mon 02 Nov 2026, 9:30 AM – 12:30 PM (AM session)"
    assert any(
        AM_PM_TIME.search(m.body) and " session" in m.body for m in duty
    )  # "(starts 9:30 AM)"
    # event notifications and exchange texts
    title, body = service.notification_text(
        "EXAM_RESCHEDULED",
        {
            "course_code": "CSE301",
            "to": {"date": "2026-11-05", "shift": "AFTERNOON"},
            "reason": "Hall",
        },
    )
    assert body.startswith("Moved to 2026-11-05 PM session"), body
    assert_people_friendly("rescheduled", f"{title}\n{body}")


def test_reminder_keys_and_dedupe_never_depend_on_displayed_text(
    client, db: Session, shown, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    keys = set(
        db.scalars(
            select(Notification.idempotency_key).where(Notification.idempotency_key.like("rem:%"))
        )
    )
    assert keys
    shape = re.compile(r"^rem:[^:]+:(?:exam|duty):\d+:(?:eve|pre):\d{8}T\d{4}:\d+$")
    assert all(shape.match(k or "") for k in keys), [k for k in keys if not shape.match(k or "")][
        :3
    ]

    def boom(*_a: Any, **_k: Any) -> str:
        raise AssertionError("display text was used while building a key")

    # if scheduling touched the display helpers the run would raise; if it keyed on their text, rows would be added
    for name in ("fmt_time", "fmt_range", "session_label"):
        monkeypatch.setattr(service, name, boom)
    service.reconcile_reminders(db, 1, YEAR)
    db.commit()
    after = set(
        db.scalars(
            select(Notification.idempotency_key).where(Notification.idempotency_key.like("rem:%"))
        )
    )
    assert (
        after == keys
    )  # nothing created, nothing cancelled and recreated: de-duplication is by key, not by text


def test_exchange_label_uses_the_short_session_and_keys_stay_machine_readable() -> None:
    class X:
        duty_date = None
        duty_shift = "AFTERNOON"

    assert exchange._when(X()) == "PM"  # type: ignore[arg-type]
    X.duty_shift = "MORNING"
    assert exchange._when(X()) == "AM"  # type: ignore[arg-type]
