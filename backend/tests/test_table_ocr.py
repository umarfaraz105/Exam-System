"""Tests for the line-based table OCR (app/modules/timetable/table_ocr.py).

Unit tests are pure. The synthetic-table test renders its own image (no real PDF). The golden test
runs the Hubballi ESA timetable fixture cell by cell and fails below the agreed thresholds.
"""

from __future__ import annotations

import csv
import datetime as dt
import difflib
import shutil
from pathlib import Path

import numpy as np
import pytest

from app.modules.timetable import table_ocr as T

FIXTURES = Path(__file__).parent / "fixtures"
FONT = Path(__file__).resolve().parents[1] / "app" / "assets" / "fonts" / "DejaVuSans.ttf"
needs_tesseract = pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="tesseract not installed"
)


# ---------------------------------------------------------------- pure helpers


def test_fix_code_repairs_positional_ocr_confusions() -> None:
    assert T.fix_code("I7EARE4O1") == "17EARE401"
    assert T.fix_code("15EHSA4O1") == "15EHSA401"
    assert T.fix_code("24EBTE406") == "24EBTE406"
    assert T.fix_code("ABCDEFGHI") is None
    assert T.fix_code("24EBTE40") is None


def test_parse_time_override_handles_am_pm_and_noon() -> None:
    assert T.parse_time_override("Data and Decisions (2.00PM to 4.00PM)") == ("14:00", "16:00")
    assert T.parse_time_override("2.00PM to 5.00PM") == ("14:00", "17:00")
    assert T.parse_time_override("12.00PM to 1.00PM") == ("12:00", "13:00")
    assert T.parse_time_override("no time here") is None


def test_parse_date_text_rejects_impossible_dates() -> None:
    assert T.parse_date_text("25/11/2025 (Tuesday)") == dt.date(2025, 11, 25)
    assert T.parse_date_text("31/02/2025") is None


def test_one_digit_neighbours_cover_common_ocr_errors() -> None:
    assert "2025-11-27" in T._one_digit_neighbours("2025-01-27")
    assert "2025-12-01" in T._one_digit_neighbours("2025-02-01")


def test_resolve_prefers_printed_weekday_and_dominant_month() -> None:
    def row(page: int, iso_votes: dict[str, int], weekday: str | None, code: str) -> dict:
        return {
            "page": page,
            "department": "",
            "semester": 7,
            "date_votes": iso_votes,
            "date": None,
            "weekday": weekday,
            "code": code,
            "code_votes": 6,
            "subject_name": code,
            "start_time": "14:00",
            "end_time": "17:00",
            "session": "Afternoon",
        }

    rows = [
        row(2, {"2025-11-25": 3}, "Tuesday", "24EARC401"),
        row(2, {"2025-11-27": 3}, "Thursday", "17EARE401"),
        row(2, {"2025-01-27": 5}, "Thursday", "15EHSA401"),  # OCR dropped one '1'
    ]
    out = T.resolve(rows)
    assert out[2]["date"] == "2025-11-27"
    assert out[2]["weekday_ok"] is True


def test_resolve_corrects_one_char_code_misread_only_by_name() -> None:
    def row(code: str) -> dict:
        return {
            "page": 1,
            "department": "",
            "semester": 5,
            "date_votes": {},
            "date": None,
            "weekday": None,
            "code": code,
            "code_votes": 6,
            "subject_name": "Multivariable Calculus",
            "start_time": "14:00",
            "end_time": "17:00",
            "session": "Afternoon",
        }

    out = T.resolve([row("18EMAB102"), row("18EMAB102"), row("18FMAB102")])
    assert [r["code"] for r in out] == ["18EMAB102", "18EMAB102", "18EMAB102"]

    other = [row("18EMAB102"), row("18EMAB102")]
    other[1]["subject_name"] = "Something Else"
    out2 = T.resolve(other + [row("18FMAB102")])
    assert out2[2]["code"] == "18FMAB102"  # a different subject name is never merged


def test_rows_to_lines_feed_the_timetable_parser() -> None:
    from app.modules.timetable import ocr

    rows = [
        {
            "page": 2,
            "date": "2025-11-25",
            "code": "24EARC401",
            "subject_name": "Industrial Data Networks",
            "start_time": "14:00",
            "end_time": "17:00",
            "confidence": 0.9,
        }
    ]
    lines = T.rows_to_lines(rows)
    assert lines[0]["text"].startswith("25/11/2025 (Tuesday) 2.00PM to 5.00PM")
    entries = ocr.parse_timetable_lines(lines, set(), 0.75, accept_pattern_codes=True)
    assert [(e["course_code"], e["date"], e["shift"]) for e in entries] == [
        ("24EARC401", "2025-11-25", "AFTERNOON")
    ]


# ---------------------------------------------------------------- OCR on a synthetic table


def _synthetic_table() -> np.ndarray:
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype(str(FONT), 46)
    small = ImageFont.truetype(str(FONT), 40)
    img = Image.new("L", (1500, 1000), 255)
    d = ImageDraw.Draw(img)
    xs, ys = [60, 560, 1440], [60, 260, 500, 740, 960]
    for x in xs:
        d.line([(x, ys[0]), (x, ys[-1])], fill=0, width=5)
    for y in ys:
        d.line([(xs[0], y), (xs[-1], y)], fill=0, width=5)
    d.text((120, 110), "Date", font=font, fill=0)
    d.text((620, 110), "Course (Course Code)", font=font, fill=0)
    rows = [
        ("25/11/2025", "Tuesday", "Industrial Data Networks", "24EARC401"),
        ("27/11/2025", "Thursday", "Mobile Robotics", "17EARE401"),
        ("29/11/2025", "Saturday", "Design of Machinery", "17EARE402"),
    ]
    for i, (date, wd, name, code) in enumerate(rows):
        top = ys[i + 1]
        d.text((90, top + 40), date, font=small, fill=0)
        d.text((120, top + 110), f"({wd})", font=small, fill=0)
        d.text((640, top + 40), name, font=font, fill=0)
        d.text((640, top + 120), code, font=font, fill=0)
    return np.array(img)


@needs_tesseract
def test_synthetic_table_codes_and_dates_are_read() -> None:
    gray = _synthetic_table()
    rep = T.parse_page(gray, 1)
    codes = {e["code"] for e in rep["entries"] if e["code"]}
    assert {"24EARC401", "17EARE401", "17EARE402"} <= codes, rep["entries"]
    dates = {e["code"]: e["date_votes"] for e in rep["entries"] if e["code"]}
    assert "2025-11-25" in dates["24EARC401"]


# ---------------------------------------------------------------- golden Hubballi fixture


@needs_tesseract
@pytest.mark.skipif(not (FIXTURES / "hubballi_esa_nov2025.pdf").exists(), reason="fixture missing")
def test_hubballi_golden_accuracy_cell_by_cell() -> None:
    """Measured on the Hubballi PDF: code recall 91%, code precision 89%, fully correct rows 77%.
    Thresholds sit a few points below that so normal OCR jitter does not fail the build."""
    data = (FIXTURES / "hubballi_esa_nov2025.pdf").read_bytes()
    expected = list(csv.DictReader(open(FIXTURES / "hubballi_expected.csv", encoding="utf-8")))
    rows, _ = T.extract_rows(data)
    coded = [r for r in rows if r["code"]]
    ek = {(int(e["page"]), e["code"]) for e in expected}
    by_key: dict[tuple[int, str], dict] = {}
    for r in coded:
        by_key.setdefault((r["page"], r["code"]), r)

    code_recall = sum((int(e["page"]), e["code"]) in by_key for e in expected) / len(expected)
    code_precision = sum((r["page"], r["code"]) in ek for r in coded) / max(1, len(coded))
    full = 0
    for e in expected:
        r = by_key.get((int(e["page"]), e["code"]))
        if not r:
            continue
        d, m, y = e["date"].split("/")
        name_ok = (
            difflib.SequenceMatcher(
                None, r["subject_name"].lower(), e["subject_name"].lower()
            ).ratio()
            >= 0.9
        )
        full += (
            r["date"] == f"{y}-{m}-{d}"
            and (r["start_time"], r["end_time"]) == (e["start_time"], e["end_time"])
            and name_ok
            and r["session"] == e["session"]
        )
    full_rate = full / len(expected)

    assert code_recall >= 0.88, f"code recall {code_recall:.3f}"
    assert code_precision >= 0.85, f"code precision {code_precision:.3f}"
    assert full_rate >= 0.72, f"fully correct rows {full_rate:.3f}"


# ---------------------------------------------------------------- accuracy estimate (drives the admin alert)


def test_accuracy_estimate_counts_verified_rows_only() -> None:
    good = {"code": "24EARC401", "weekday_ok": True, "code_votes": 6, "subject_name": "Data"}
    weekday_bad = {**good, "weekday_ok": False}
    weak_vote = {**good, "code_votes": 1}
    no_name = {**good, "subject_name": ""}
    no_code = {"code": None, "weekday_ok": True, "code_votes": 9, "subject_name": "Ignored"}
    assert T.accuracy_estimate(
        [good, good, weekday_bad, weak_vote, no_name, no_code]
    ) == pytest.approx(2 / 5)
    assert T.accuracy_estimate([]) == 0.0


def test_hubballi_like_run_is_above_alert_threshold() -> None:
    from app.core.ocr_config import OCR_ACCURACY_THRESHOLD

    rows = [{"code": "24EARC401", "weekday_ok": True, "code_votes": 5, "subject_name": "Data"}] * 9
    rows.append(
        {"code": "17EARE401", "weekday_ok": False, "code_votes": 2, "subject_name": "Robotics"}
    )
    assert T.accuracy_estimate(rows) >= OCR_ACCURACY_THRESHOLD
    assert T.accuracy_estimate(rows[-1:]) < OCR_ACCURACY_THRESHOLD


# ---------------------------------------------------------------- 12A: allow-list, tags, merge, duration


def _row(code: str, dept: str, sem: int = 7, date: str | None = "2025-11-25", **kw) -> dict:
    base = {
        "page": 2,
        "campus": "Hubballi",
        "joint": False,
        "time_override": False,
        "default_times": ("14:00", "17:00"),
        "department": dept,
        "semester": sem,
        "code": code,
        "subject_name": f"Subject {code}",
        "start_time": "14:00",
        "end_time": "17:00",
        "date": date,
        "weekday_ok": True,
        "code_votes": 6,
        "confidence": 0.9,
    }
    return base | kw


def test_match_program_uses_longest_allowed_key() -> None:
    allow = T.DEFAULT_ALLOW_LIST
    assert T.match_program("Computer Science and Engineering (AI)", allow) == (
        "Computer Science and Engineering",
        True,
    )
    assert (
        T.match_program("Electronics and Communication Engineering (Industry Integrated)", allow)[1]
        is True
    )
    assert T.match_program("Bachelor of Commerce", allow) == ("Bachelor of Commerce", False)
    assert T.match_program("Automation and Robotics", allow) == (
        None,
        False,
    )  # not seeded -> not allowed


def test_paper_duration_from_marks_and_warning() -> None:
    by_marks = {"100": 3.0, "60": 2.0}
    assert T.paper_duration_hours(100, by_marks, 2.0) == 3.0
    assert T.paper_duration_hours(60, by_marks, 3.0) == 2.0
    assert (
        T.paper_duration_hours(None, by_marks, 3.0) == 3.0
    )  # credits fallback when marks are missing
    assert (
        T.duration_warning(("14:00", "16:00"), 3.0) == "printed time is 2 h; paper marks give 3 h"
    )
    assert T.duration_warning(("14:00", "17:00"), 3.0) is None


def test_plan_rows_filters_tags_and_merges() -> None:
    rows = [
        _row("24EARC401", "Automation and Robotics"),  # off-list -> import log
        _row("23ECSC305", "Computer Science and Engineering (AI)", sem=7),
        _row("15EHSA401", "Computer Science and Engineering", sem=7, date="2025-11-29"),
        _row(
            "15EHSA401", "Civil Engineering", sem=7, date="2025-11-29"
        ),  # same paper, same slot -> merged
        _row("99XXXX999", "Mechanical Engineering", sem=5),  # unknown to course list -> #unmatched
        _row(
            "22ECSE415",
            "Electronics and Communication Engineering",
            sem=7,
            joint=True,
            time_override=True,
            start_time="14:00",
            end_time="16:00",
        ),
        _row("23MBCC301", "Master of Business Administration", sem=1),  # first year -> #common
    ]
    known = {"23ECSC305", "15EHSA401", "22ECSE415", "23MBCC301"}
    entries, log = T.plan_rows(
        rows,
        T.DEFAULT_ALLOW_LIST,
        known,
        academic_year="2025-26",
        registration_semesters={"23ECSC305": {5}, "22ECSE415": {7}},
    )
    assert [x["course_code"] for x in log] == ["24EARC401"] and log[0]["reason"].startswith(
        "program not"
    )
    by = {x["course_code"]: x for x in entries}
    assert set(by) == {"23ECSC305", "15EHSA401", "99XXXX999", "22ECSE415", "23MBCC301"}
    assert by["15EHSA401"]["departments"] == [
        "Computer Science and Engineering",
        "Civil Engineering",
    ]
    assert "#common" in by["15EHSA401"]["tags"]
    assert "#unmatched" in by["99XXXX999"]["tags"]
    assert "#joint" in by["22ECSE415"]["tags"] and "#time-override" in by["22ECSE415"]["tags"]
    assert "#backlog-candidate" in by["23ECSC305"]["tags"]  # registered only in sem 5 < paper sem 7
    assert (
        "#backlog-candidate" not in by["22ECSE415"]["tags"]
    )  # registered in sem 7, the paper's own term
    assert "#common" in by["23MBCC301"]["tags"]
    assert by["23ECSC305"]["shift"] == "AFTERNOON" and by["23ECSC305"]["semester"] == "VII"
    assert (
        "#campus:Hubballi" in by["23ECSC305"]["tags"]
        and "#cycle:2025-26" in by["23ECSC305"]["tags"]
    )
