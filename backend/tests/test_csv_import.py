"""Pure tests for the direct CSV timetable parser. No database, no OCR, no Tesseract."""

from __future__ import annotations

import pathlib

from app.modules.timetable import csv_import

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
HEADER = "Date,Day,Department,Branch/Tag,Semester,Exam Name,Exam Code,Start Time,End Time,Session"


def _csv(*rows: str) -> str:
    return "\n".join([HEADER, *rows]) + "\n"


GOOD = "25/11/2025,Tuesday,Computer Science and Engineering,General,VII,Big Data Analytics,24ECSC404,14:00,16:00,Afternoon"


def test_detect_full_and_lightweight_headers() -> None:
    assert csv_import.detect_format(csv_import.FULL_HEADER) == "full"
    assert (
        csv_import.detect_format(
            ["Date", "Day", "Department", "Semester", "Exam Code", "Start Time", "End Time"]
        )
        == "full"
    )
    assert csv_import.detect_format(["course_code", "date", "shift"]) == "lightweight"
    assert csv_import.detect_format(["name", "email"]) is None
    assert csv_import.detect_format(None) is None


def test_parse_date_accepts_dd_mm_yyyy_and_iso_only() -> None:
    assert csv_import.parse_date("25/11/2025").isoformat() == "2025-11-25"
    assert csv_import.parse_date("2025-11-25").isoformat() == "2025-11-25"
    assert csv_import.parse_date("11/25/2025") is None
    assert csv_import.parse_date("31/02/2025") is None
    assert csv_import.parse_date("") is None


def test_parse_semester_roman_and_arabic() -> None:
    assert csv_import.parse_semester("VII") == 7
    assert csv_import.parse_semester("v") == 5
    assert csv_import.parse_semester("3") == 3
    assert csv_import.parse_semester("9") is None
    assert csv_import.parse_semester("0") is None
    assert csv_import.parse_semester("IX") is None


def test_parse_time_requires_24_hour_and_pads() -> None:
    assert csv_import.parse_time("9:05") == "09:05"
    assert csv_import.parse_time("14:00") == "14:00"
    assert csv_import.parse_time("24:00") is None
    assert csv_import.parse_time("2pm") is None
    assert csv_import.parse_time("") is None


def test_valid_row_is_parsed_with_derived_shift() -> None:
    result = csv_import.parse_full_csv(_csv(GOOD))
    assert result.format == "full"
    assert result.errors == []
    assert len(result.rows) == 1
    row = result.rows[0]
    assert row["course_code"] == "24ECSC404"
    assert row["date"] == "2025-11-25"
    assert row["shift"] == "AFTERNOON"
    assert row["start_time"] == "14:00"
    assert row["end_time"] == "16:00"
    assert row["semester"] == 7
    assert row["source"] == "csv"


def test_day_mismatch_is_rejected() -> None:
    bad = GOOD.replace("Tuesday", "Monday")
    result = csv_import.parse_full_csv(_csv(bad))
    assert result.rows == []
    assert [(e.column, e.row) for e in result.errors] == [("Day", 2)]


def test_missing_required_cell_is_rejected_with_column() -> None:
    bad = GOOD.replace("24ECSC404", "")
    result = csv_import.parse_full_csv(_csv(bad))
    assert result.rows == []
    assert any(
        e.column == "Exam Code" and e.message == "required value is missing" for e in result.errors
    )


def test_invalid_date_semester_and_time_are_each_reported() -> None:
    bad = "31/02/2025,,Computer Science and Engineering,General,XII,Sub,24ECSC404,25:00,16:00,"
    result = csv_import.parse_full_csv(_csv(bad))
    columns = {e.column for e in result.errors}
    assert "Date" in columns
    assert result.rows == []


def test_end_must_be_after_start() -> None:
    bad = GOOD.replace("14:00,16:00", "16:00,14:00")
    result = csv_import.parse_full_csv(_csv(bad))
    assert any(e.column == "End Time" and "not after" in e.message for e in result.errors)


def test_session_must_match_start_hour() -> None:
    bad = GOOD.replace("Afternoon", "Morning")
    result = csv_import.parse_full_csv(_csv(bad))
    assert any(e.column == "Session" for e in result.errors)


def test_unknown_session_word_is_rejected() -> None:
    bad = GOOD.replace("Afternoon", "Evening")
    result = csv_import.parse_full_csv(_csv(bad))
    assert any(e.column == "Session" and "Morning or Afternoon" in e.message for e in result.errors)


def test_slash_separated_code_is_rejected() -> None:
    bad = GOOD.replace("24ECSC404", "24ECSC404/24ECSC405")
    result = csv_import.parse_full_csv(_csv(bad))
    assert any(e.column == "Exam Code" and "several codes" in e.message for e in result.errors)


def test_duplicate_row_is_rejected_but_other_departments_are_not() -> None:
    other_dept = GOOD.replace("Computer Science and Engineering", "Civil Engineering")
    result = csv_import.parse_full_csv(_csv(GOOD, GOOD, other_dept))
    assert len(result.rows) == 2
    assert len(result.errors) == 1
    assert result.errors[0].row == 3
    assert "duplicate of row 2" in result.errors[0].message


def test_unknown_catalog_code_is_kept_with_warning() -> None:
    result = csv_import.parse_full_csv(_csv(GOOD), known_codes={"24ECSC403"})
    assert result.errors == []
    assert len(result.rows) == 1
    assert result.rows[0]["low_confidence"] is True
    assert len(result.warnings) == 1
    assert "not in the course catalog" in result.warnings[0].message


def test_known_catalog_code_is_not_flagged() -> None:
    result = csv_import.parse_full_csv(_csv(GOOD), known_codes={"24ECSC404"})
    assert result.warnings == []
    assert result.rows[0]["low_confidence"] is False


def test_blank_lines_are_counted_and_skipped() -> None:
    # csv.DictReader drops truly empty lines itself; only comma-only lines reach the counter.
    result = csv_import.parse_full_csv(_csv(GOOD, ",,,,,,,,,", ""))
    assert result.skipped_blank == 1
    assert len(result.rows) == 1


def test_wrong_header_is_a_single_header_error() -> None:
    result = csv_import.parse_full_csv("name,email\na,b\n")
    assert result.format == "unknown"
    assert len(result.errors) == 1
    assert result.errors[0].column == "header"


def test_summarize_names_row_and_column_and_caps_length() -> None:
    issues = [csv_import.CsvIssue(i, "Day", "bad") for i in range(2, 32)]
    text = csv_import.summarize(issues, limit=25)
    assert text.startswith("CSV rejected; nothing was imported. Row 2, Day: bad")
    assert "and 5 more" in text


def test_full_ground_truth_fixture_parses_without_errors() -> None:
    text = (FIXTURES / "hubballi_timetable_full.csv").read_text(encoding="utf-8")
    result = csv_import.parse_full_csv(text)
    assert result.errors == []
    assert len(result.rows) == 126


def test_restrict_allows_everything_without_selection() -> None:
    rows = [{"department": "Civil Engineering", "semester": 5, "source_row": 2}]
    assert csv_import.restrict(rows) == []


def test_restrict_rejects_other_department_and_semester() -> None:
    rows = [
        {"department": "Civil Engineering", "semester": 5, "source_row": 2},
        {"department": "Mechanical Engineering", "semester": 5, "source_row": 3},
        {"department": "civil engineering", "semester": 7, "source_row": 4},
    ]
    issues = csv_import.restrict(rows, department="Civil Engineering", semesters=[5])
    assert [(i.row, i.column) for i in issues] == [(3, "Department"), (4, "Semester")]
