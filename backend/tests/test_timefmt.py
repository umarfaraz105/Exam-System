"""Phase 10D: the shared 12-hour format table (same file as the frontend test)."""

import json
from datetime import time
from pathlib import Path

import pytest

from app.core.timefmt import fmt_range, fmt_time, session_label
from app.models import Shift

CASES = json.loads(
    (Path(__file__).resolve().parents[2] / "shared" / "time_format_cases.json").read_text("utf-8")
)


@pytest.mark.parametrize(("raw", "want"), CASES["time"])
def test_fmt_time_table(raw, want) -> None:  # type: ignore[no-untyped-def]
    assert fmt_time(raw) == want


@pytest.mark.parametrize(("start", "end", "want"), CASES["range"])
def test_fmt_range_table(start, end, want) -> None:  # type: ignore[no-untyped-def]
    assert fmt_range(start, end) == want


@pytest.mark.parametrize(("raw", "short", "want"), CASES["session"])
def test_session_label_table(raw, short, want) -> None:  # type: ignore[no-untyped-def]
    assert session_label(raw, short) == want


def test_real_time_objects_and_the_shift_enum() -> None:
    assert fmt_time(time(0, 0)) == "12:00 AM" and fmt_time(time(12, 0)) == "12:00 PM"
    assert fmt_time(time(23, 59)) == "11:59 PM" and fmt_time(time(9, 5)) == "9:05 AM"
    assert fmt_range(time(9, 30), time(12, 30)) == "9:30 AM – 12:30 PM"
    assert (
        session_label(Shift.MORNING) == "AM session"
        and session_label(Shift.AFTERNOON, True) == "PM"
    )


def test_table_covers_the_required_edge_cases() -> None:
    times = {r for r, _ in CASES["time"]}
    assert {"00:00", "12:00", "12:05", "09:05", "23:59"} <= times
    assert any(
        r[0] < "12:00" < r[1] for r in CASES["range"] if r[0] and r[1]
    )  # a range crossing noon
