"""Pure tests: SRN structure and the student list CSV parser. No database."""

from __future__ import annotations

from app.core.identity import decode_srn, is_srn, normalize
from app.modules.students import csv_import

HEADER = "srn,name,department,branch,semester,email"


def _csv(*rows: str) -> str:
    return "\n".join([HEADER, *rows]) + "\n"


def test_srn_structure() -> None:
    assert is_srn("02FE25BCS414")  # the reference example
    assert is_srn(" 02fe26bar001 ")  # case and spaces normalised
    assert is_srn("02FE24BFA003")  # department code FA under programme B
    assert not is_srn("02FE2BCS001")  # admission year must be two digits
    assert not is_srn("02FE24BCS01")  # serial must be three digits
    assert not is_srn("02FE24CS001")  # programme letter is missing
    assert not is_srn("1KS24CS001")  # legacy-style USN is not an SRN
    assert normalize("  abc ") == "ABC"


def test_decode_example_srn_names_each_part_correctly() -> None:
    parts = decode_srn("02FE25BCS414")
    assert parts is not None
    assert parts["campus_code"] == "02"
    assert parts["study_mode"] == "Full-time"
    # E is the academic faculty the student is enrolled in, not a staff or teaching designation.
    assert parts["faculty_code"] == "E"
    assert parts["faculty"] == "Faculty of Engineering"
    assert parts["admission_year"] == 2025
    assert parts["programme"] == "Bachelor's programme"
    assert parts["department_code"] == "CS"
    assert parts["serial"] == "414"


def test_decode_rejects_non_srn() -> None:
    assert decode_srn("hello") is None


def test_valid_row_is_parsed_and_normalised() -> None:
    result = csv_import.parse_students_csv(
        _csv(
            "02fe24bcs001,Aarav Sample,Computer Science and Engineering,General,V,Aarav@Example.TEST"
        )
    )
    assert result.errors == []
    row = result.rows[0]
    assert row["srn"] == "02FE24BCS001"
    assert row["semester"] == 5
    assert row["email"] == "aarav@example.test"
    assert row["branch"] == "General"


def test_branch_defaults_to_department() -> None:
    result = csv_import.parse_students_csv(
        _csv("02FE24BCS001,Aarav,Computer Science and Engineering,,5,a@b.test")
    )
    assert result.rows[0]["branch"] == "Computer Science and Engineering"


def test_bad_srn_duplicate_semester_and_email_are_reported() -> None:
    text = _csv(
        "02FE24BCS001,A,CSE,General,5,a@b.test",
        "bad-id,B,CSE,General,5,b@b.test",
        "02FE24BCS001,C,CSE,General,5,c@b.test",
        "02FE24BCS002,D,CSE,General,9,d@b.test",
        "02FE24BCS003,E,CSE,General,3,not-an-email",
    )
    result = csv_import.parse_students_csv(text)
    found = {(e.row, e.column) for e in result.errors}
    assert (3, "srn") in found  # invalid SRN
    assert (4, "srn") in found  # duplicate of row 2
    assert (5, "semester") in found
    assert (6, "email") in found
    assert result.rows == []  # one bad row rejects the file's rows


def test_missing_required_column_is_a_header_error() -> None:
    result = csv_import.parse_students_csv("name,email\na,b@c.test\n")
    assert len(result.errors) == 1
    assert result.errors[0].column == "header"
    assert "srn" in result.errors[0].message


def test_mock_student_file_format_parses() -> None:
    text = (
        "srn,name,department,branch,semester,email\n"
        "02FE26BAR001,Aarav Sample BAR-001,Automation and Robotics,General,1,02fe26bar001@example.test\n"
        "02FE25BCS002,Ananya Test BCS-002,Computer Science and Engineering,Artificial Intelligence,3,02fe25bcs002@example.test\n"
    )
    result = csv_import.parse_students_csv(text)
    assert result.errors == []
    assert [r["semester"] for r in result.rows] == [1, 3]


def test_generated_passwords_are_long_alphanumeric_and_distinct() -> None:
    from app.modules.students.accounts import generate_password

    values = {generate_password() for _ in range(200)}
    assert len(values) == 200
    for value in values:
        assert len(value) == 16
        assert value.isalnum()


def test_generated_password_rejects_short_length() -> None:
    import pytest

    from app.modules.students.accounts import generate_password

    with pytest.raises(ValueError):
        generate_password(8)
