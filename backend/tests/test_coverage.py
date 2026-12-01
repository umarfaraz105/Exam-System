"""Pure tests for department and semester coverage. No database."""

from __future__ import annotations

from app.modules.timetable import coverage


def _row(department: str, semester: int) -> dict:
    return {"department": department, "semester": semester}


def test_department_options_group_and_sort_semesters() -> None:
    pairs = [
        ("Civil Engineering", 7),
        ("civil engineering ", 5),
        ("Computer Science and Engineering", 3),
        ("", 4),
        ("Mechanical Engineering", 0),
    ]
    options = coverage.department_options(pairs)
    assert options == [
        {"department": "Civil Engineering", "semesters": [5, 7]},
        {"department": "Computer Science and Engineering", "semesters": [3]},
    ]


def test_complete_coverage_has_no_missing_pairs() -> None:
    expected = [("Civil Engineering", 5), ("Civil Engineering", 7)]
    rows = [_row("Civil Engineering", 5), _row("Civil Engineering", 7)]
    result = coverage.compute_coverage(rows, expected)
    assert result["applicable"] is True
    assert result["complete"] is True
    assert result["missing"] == []


def test_missing_semester_is_reported_per_department() -> None:
    expected = [("Civil Engineering", 5), ("Civil Engineering", 7), ("Mechanical Engineering", 5)]
    rows = [_row("Civil Engineering", 7)]
    result = coverage.compute_coverage(rows, expected)
    assert result["complete"] is False
    assert {"department": "Civil Engineering", "semester": 5} in result["missing"]
    assert {"department": "Mechanical Engineering", "semester": 5} in result["missing"]
    civil = next(d for d in result["departments"] if d["department"] == "Civil Engineering")
    assert civil["semesters_present"] == [7]
    assert civil["missing_semesters"] == [5]


def test_department_match_ignores_case_and_spaces() -> None:
    expected = [("Civil Engineering", 7)]
    rows = [_row("  CIVIL ENGINEERING ", 7)]
    assert coverage.compute_coverage(rows, expected)["complete"] is True


def test_lightweight_rows_without_department_are_not_applicable() -> None:
    rows = [{"course_code": "24ECSC404", "date": "2025-11-25", "shift": "AFTERNOON"}]
    result = coverage.compute_coverage(rows, [("Civil Engineering", 7)])
    assert result == {"applicable": False, "departments": [], "missing": [], "complete": True}


def test_rows_outside_expected_pairs_are_listed_as_departments_without_missing() -> None:
    rows = [_row("Biotechnology", 3)]
    result = coverage.compute_coverage(rows, [])
    assert result["applicable"] is True
    assert result["complete"] is True
    assert result["departments"][0]["semesters_present"] == [3]


def test_merge_replaces_only_the_covered_department_semester() -> None:
    base = [
        {"department": "Civil Engineering", "semester": 5, "course_code": "A"},
        {"department": "Civil Engineering", "semester": 7, "course_code": "B"},
        {"department": "Mechanical Engineering", "semester": 5, "course_code": "C"},
    ]
    new = [{"department": "civil engineering", "semester": 7, "course_code": "D"}]
    merged = coverage.merge_rows(base, new)
    assert [e["course_code"] for e in merged] == ["A", "C", "D"]


def test_merge_keeps_rows_without_department() -> None:
    base = [{"course_code": "A", "date": "2025-11-25", "shift": "MORNING"}]
    new = [{"department": "Civil Engineering", "semester": 7, "course_code": "D"}]
    assert [e["course_code"] for e in coverage.merge_rows(base, new)] == ["A", "D"]
