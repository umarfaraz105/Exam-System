# ruff: noqa: F811  (the world / mock fixtures are imported from test_notifications and then used as parameters)
"""Phase 10D: what machines read and write is unchanged. Uploaded files may still use the old session words and 24-hour
times; API fields, CSV exports and codes stay 24-hour / FN / AN / MORNING / AFTERNOON; the new *_label fields are additive."""

import re
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timefmt import fmt_time
from app.models import DutyAssignment, Shift, User
from app.modules.timetable import ocr
from tests.conftest import login
from tests.test_notifications import STUDENT, YEAR, mock, world  # noqa: F401
from tests.test_timetable import ADMIN

API = "/api/v1"


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("FN", Shift.MORNING),
        ("Forenoon", Shift.MORNING),
        ("forenoon", Shift.MORNING),
        ("Morning", Shift.MORNING),
        ("AN", Shift.AFTERNOON),
        ("Afternoon", Shift.AFTERNOON),
        ("afternoon", Shift.AFTERNOON),
        ("09:30", Shift.MORNING),
        ("11:59", Shift.MORNING),
        ("12:00", Shift.AFTERNOON),
        ("14:00", Shift.AFTERNOON),
        ("17:00", Shift.AFTERNOON),
        ("9:30 AM", Shift.MORNING),
        ("2:00 PM", Shift.AFTERNOON),
        ("12:00 Noon", Shift.AFTERNOON),  # decided by the time, as before
    ],
)
def test_ocr_parser_still_reads_old_words_and_24_hour_times(text: str, want: Shift) -> None:
    assert ocr.parse_shift(text) == want


def test_a_bare_noon_is_not_a_session_word_and_that_is_unchanged() -> None:
    # "Noon" alone has never been recognised by the parser: the row is left empty and flagged for review (not changed in 10D)
    assert ocr.parse_shift("Noon") is None


def test_ocr_lines_with_old_words_and_24_hour_times_still_parse() -> None:
    lines = [
        {"text": "02/11/2026 Forenoon CSE301 Data Structures", "confidence": 0.95},
        {"text": "02/11/2026 Afternoon ECE301 Signals", "confidence": 0.95},
        {"text": "03/11/2026 14:00 CSE302 Algorithms", "confidence": 0.95},
        {"text": "04/11/2026 09:30 CSEE1 Elective", "confidence": 0.95},
        {"text": "05/11/2026 AN CIVIL301 Structures", "confidence": 0.95},
    ]
    got = ocr.parse_timetable_lines(lines, {"CSE301", "ECE301", "CSE302", "CSEE1", "CIVIL301"})
    assert {e["course_code"]: e["shift"] for e in got} == {
        "CSE301": Shift.MORNING.value,
        "ECE301": Shift.AFTERNOON.value,
        "CSE302": Shift.AFTERNOON.value,
        "CSEE1": Shift.MORNING.value,
        "CIVIL301": Shift.AFTERNOON.value,
    }


def test_csv_timetable_upload_accepts_old_words_codes_and_24_hour_times(client) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    rows = [
        ("CSE301", "FN", "MORNING"),
        ("CSE302", "Forenoon", "MORNING"),
        ("ECE301", "AN", "AFTERNOON"),
        ("ECE302", "Afternoon", "AFTERNOON"),
        ("CSE303", "09:30", "MORNING"),
        ("ECE303", "14:00", "AFTERNOON"),
        ("CIVIL301", "MORNING", "MORNING"),
        ("CIVIL302", "AFTERNOON", "AFTERNOON"),
    ]
    csv = "course_code,date,shift\n" + "".join(f"{c},2026-11-02,{s}\n" for c, s, _ in rows)
    r = client.post(
        f"{API}/timetable/drafts/upload",
        headers=h,
        files={"file": ("t.csv", csv.encode(), "text/csv")},
        data={"academic_year": YEAR},
    )
    assert r.status_code in (200, 202), r.text
    d = client.get(f"{API}/timetable/drafts/{r.json()['id']}", headers=h).json()
    assert d["method"] == "csv"
    assert [e["shift"] for e in d["entries"]] == [w for _, _, w in rows]
    assert not any(e["low_confidence"] for e in d["entries"])


def _timed(obj: Any) -> Iterator[dict[str, Any]]:
    if isinstance(obj, dict):
        if "start_time" in obj:
            yield obj
        for v in obj.values():
            yield from _timed(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _timed(v)


def _check_machine_fields(name: str, payload: Any) -> int:
    n = 0
    for row in _timed(payload):
        raw, end = row["start_time"], row.get("end_time")
        assert raw is None or re.fullmatch(r"\d{2}:\d{2}", raw), (name, raw)  # still HH:MM
        assert end in (None, "") or re.fullmatch(r"\d{2}:\d{2}", end), (name, end)
        assert row["start_time_label"] == (fmt_time(raw) if raw else None), (
            name,
            row,
        )  # additive label
        if end:
            assert row["end_time_label"] == fmt_time(end), (name, row)
        if "session" in row and row["session"]:
            assert row["session"] in ("FN", "AN"), (name, row["session"])  # code unchanged
        if "shift" in row and row["shift"]:
            assert row["shift"] in ("MORNING", "AFTERNOON"), (name, row["shift"])
        n += 1
    return n


def test_api_fields_stay_24_hour_and_gain_labels_and_csv_stays_machine_readable(
    client, db: Session, world
) -> None:  # type: ignore[no-untyped-def]
    admin = world["admin"]
    duty = db.scalar(select(DutyAssignment).limit(1))
    assert duty is not None
    fac = db.get(User, duty.faculty_id)
    assert fac is not None
    seen = {
        "me/timetable": client.get(
            f"{API}/me/timetable?academic_year={YEAR}", headers=login(client, STUDENT)
        ),
        "me/seat": client.get(
            f"{API}/me/seat?academic_year={YEAR}", headers=login(client, STUDENT)
        ),
        "me/duties": client.get(
            f"{API}/me/duties?academic_year={YEAR}", headers=login(client, fac.email)
        ),
    }
    for name, r in seen.items():
        assert r.status_code == 200, (name, r.status_code, r.text[:200])
        assert _check_machine_fields(name, r.json()) > 0, name
    # the admin session editor is an input form: it keeps exactly {code, shift, start_time} (24-hour)
    editor = client.get(f"{API}/admin/sessions", headers=admin).json()
    assert editor == [
        {"code": "FN", "shift": "MORNING", "start_time": "09:30"},
        {"code": "AN", "shift": "AFTERNOON", "start_time": "14:00"},
    ]
    csv = client.get(f"{API}/reports/timetable.csv?academic_year={YEAR}", headers=admin)
    assert csv.status_code == 200
    body = csv.text
    assert re.search(r"\b(?:09:30|14:00)\b", body), body[:300]  # 24-hour, parseable by machines
    assert re.search(r"\b(?:FN|AN)\b", body)  # session codes unchanged
    assert not re.search(r"\b[AP]M\b", body)  # no display text in the export
