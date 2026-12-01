"""Pure tests on the integration test data (tests/fixtures/integration). Real Hubballi timetable codes and names,
58 synthetic students with SRNs, and registrations that load in the order the app expects:
1 course catalog, 2 student list, 3 registrations. Every bad file must fail with the row and column named.
No database. Run with: pytest --noconftest tests/test_integration_data.py"""

from __future__ import annotations

import pathlib

import pytest

from app.modules.registration import catalog, parsing
from app.modules.students import csv_import as students_csv

FIX = pathlib.Path(__file__).parent / "fixtures" / "integration"
SELECTED_YEAR = "2026-27"  # the cycle selected on the Registration page (as in the app)


def read(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _catalog() -> list[dict]:
    result = catalog.parse_catalog_csv(read("01_course_catalog.csv"))
    assert result.errors == []
    return result.rows


def _students() -> list[dict]:
    result = students_csv.parse_students_csv(read("02_student_list.csv"))
    assert result.errors == []
    return result.rows


def _student_map() -> dict[str, tuple[str, int]]:
    return {s["srn"]: (s["department"], int(s["semester"])) for s in _students()}


# ---- valid data, in import order ----

def test_course_catalog_loads_every_timetable_code_once() -> None:
    rows = _catalog()
    codes = [r["course_code"] for r in rows]
    assert len(rows) == 105
    assert len(set(codes)) == len(codes)
    assert all(r["credits"] == 3 and r["is_design"] is False for r in rows)


def test_student_list_loads_58_students_with_unique_srns() -> None:
    rows = _students()
    srns = [s["srn"] for s in rows]
    assert len(rows) == 58
    assert len(set(srns)) == len(srns)
    assert {s["department"] for s in rows} <= {r["department"] for r in _catalog()} | {
        "Electronics and Communication Engineering (Industry Integrated)"
    }


def test_registrations_validate_cleanly_against_students_and_catalog() -> None:
    courses = {r["course_code"]: r["name"] for r in _catalog()}
    raw = parsing.parse_csv(read("03_registrations_2026-27.csv").encode("utf-8"))
    rows = parsing.apply_selected_year(parsing.validate_rows(raw, parsing.ALL_DEPARTMENTS, _student_map(), courses), SELECTED_YEAR)
    assert len(rows) == 466
    assert [r for r in rows if r["errors"]] == []
    assert [r for r in rows if r["registration_type"] == "REGULAR" and r["warnings"]] == []


def test_backlog_rows_are_accepted_silently() -> None:
    courses = {r["course_code"]: r["name"] for r in _catalog()}
    raw = parsing.parse_csv(read("03_registrations_2026-27.csv").encode("utf-8"))
    rows = parsing.apply_selected_year(parsing.validate_rows(raw, parsing.ALL_DEPARTMENTS, _student_map(), courses), SELECTED_YEAR)
    backlog = [r for r in rows if r["registration_type"] == "BACKLOG"]
    assert len(backlog) == 2
    assert all(not r["errors"] and not r["warnings"] for r in backlog)


def test_hod_upload_is_limited_to_own_department() -> None:
    courses = {r["course_code"]: r["name"] for r in _catalog()}
    raw = parsing.parse_csv(read("03_registrations_2026-27.csv").encode("utf-8"))
    rows = parsing.apply_selected_year(parsing.validate_rows(raw, "Civil Engineering", _student_map(), courses), SELECTED_YEAR)
    wrong = [r for r in rows if any("belongs to department" in e for e in r["errors"])]
    assert len(wrong) > 0
    assert all(not r["errors"] for r in rows if r["usn"] in {s["srn"] for s in _students() if s["department"] == "Civil Engineering"})


# ---- bad files: each must fail with the row and column named ----

@pytest.mark.parametrize(
    ("name", "column", "text"),
    [
        ("c01_catalog_duplicate_code.csv", "course_code", "duplicate of row 2"),
        ("c02_catalog_missing_department.csv", "department", "required value is missing"),
        ("c03_catalog_credits_not_number.csv", "credits", "whole number"),
        ("c04_catalog_bad_yes_no.csv", "is_elective", "use yes or no"),
    ],
)
def test_bad_catalog_rows_are_rejected_with_row_and_column(name: str, column: str, text: str) -> None:
    result = catalog.parse_catalog_csv(read(name))
    assert result.rows == []
    hits = [e for e in result.errors if e.column == column]
    assert hits, [(e.row, e.column, e.message) for e in result.errors]
    assert text in hits[0].message
    assert hits[0].row == 3 if name.startswith("c01") else hits[0].row == 2


def test_catalog_with_wrong_header_is_rejected() -> None:
    result = catalog.parse_catalog_csv(read("c05_catalog_wrong_header.csv"))
    assert result.rows == []
    assert result.errors[0].column == "header"
    assert "course_code" in result.errors[0].message or "name" in result.errors[0].message


def test_unknown_course_code_is_an_error() -> None:
    courses = {r["course_code"]: r["name"] for r in _catalog()}
    raw = parsing.parse_csv(read("r01_unknown_course_code.csv").encode("utf-8"))
    rows = parsing.apply_selected_year(parsing.validate_rows(raw, parsing.ALL_DEPARTMENTS, _student_map(), courses), SELECTED_YEAR)
    assert any("course_code: ZZZ999 not found" in e for e in rows[0]["errors"])


def test_unknown_usn_is_an_error() -> None:
    courses = {r["course_code"]: r["name"] for r in _catalog()}
    raw = parsing.parse_csv(read("r02_unknown_usn.csv").encode("utf-8"))
    rows = parsing.apply_selected_year(parsing.validate_rows(raw, parsing.ALL_DEPARTMENTS, _student_map(), courses), SELECTED_YEAR)
    assert any("not found" in e for e in rows[0]["errors"])


def test_course_name_is_rejected_with_the_code_hint() -> None:
    courses = {r["course_code"]: r["name"] for r in _catalog()}
    raw = parsing.parse_csv(read("r03_course_name_instead_of_code.csv").encode("utf-8"))
    rows = parsing.apply_selected_year(parsing.validate_rows(raw, parsing.ALL_DEPARTMENTS, _student_map(), courses), SELECTED_YEAR)
    assert any("looks like a course name; use course code 24EARC401" in e for e in rows[0]["errors"])


def test_semester_out_of_range_is_an_error() -> None:
    courses = {r["course_code"]: r["name"] for r in _catalog()}
    raw = parsing.parse_csv(read("r04_semester_out_of_range.csv").encode("utf-8"))
    rows = parsing.apply_selected_year(parsing.validate_rows(raw, parsing.ALL_DEPARTMENTS, _student_map(), courses), SELECTED_YEAR)
    assert any("semester: '9' must be a number 1-8" in e for e in rows[0]["errors"])


def test_missing_academic_year_column_is_rejected_at_parse() -> None:
    with pytest.raises(parsing.FileError) as exc:
        parsing.parse_csv(read("r05_missing_academic_year_column.csv").encode("utf-8"))
    assert "academic_year" in str(exc.value)


def test_rows_from_another_year_are_rejected_like_the_service_does() -> None:
    courses = {r["course_code"]: r["name"] for r in _catalog()}
    raw = parsing.parse_csv(read("03_registrations_2026-27.csv").encode("utf-8"))
    rows = parsing.apply_selected_year(parsing.validate_rows(raw, parsing.ALL_DEPARTMENTS, _student_map(), courses), "2025-26")
    assert all(any("differs from selected 2025-26" in e for e in r["errors"]) for r in rows)
