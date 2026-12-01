"""Direct CSV timetable import. Never imports or calls OCR, PDF rendering or Tesseract.

Two header formats are recognised; the header decides which one is used:

- full (department-wise):
  Date,Day,Department,Branch/Tag,Semester,Exam Name,Exam Code,Start Time,End Time,Session
- lightweight (per semester), handled by the existing path in service.py:
  course_code,date,shift

Nothing is guessed. A bad cell is reported with its row number and column name, and a
row with any error is never imported. Unknown course codes are kept but flagged, so they
are visible in the preview and can be fixed before publishing.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

FULL_HEADER = ("date", "day", "department", "semester", "exam code", "start time", "end time")
LIGHT_HEADER = ("course_code", "date", "shift")
REQUIRED_FULL = ("Date", "Department", "Semester", "Exam Code", "Start Time", "End Time")

ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8}
SESSION_SHIFT = {"morning": "MORNING", "afternoon": "AFTERNOON", "noon": "AFTERNOON"}
_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


@dataclass(frozen=True)
class CsvIssue:
    row: int
    column: str
    message: str


@dataclass
class CsvParseResult:
    format: str
    rows: list[dict[str, Any]] = field(default_factory=list)
    errors: list[CsvIssue] = field(default_factory=list)
    warnings: list[CsvIssue] = field(default_factory=list)
    skipped_blank: int = 0


def detect_format(fieldnames: Iterable[str | None] | None) -> str | None:
    """'full', 'lightweight', or None when the header matches neither."""
    names = {(n or "").strip().lower() for n in fieldnames or []}
    if set(FULL_HEADER) <= names:
        return "full"
    if set(LIGHT_HEADER) <= names:
        return "lightweight"
    return None


def parse_date(text: str) -> dt.date | None:
    """Accepts DD/MM/YYYY and ISO YYYY-MM-DD. Anything else is None."""
    value = text.strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def parse_semester(text: str) -> int | None:
    """Roman I-VIII or Arabic 1-8."""
    value = text.strip().upper()
    if value.isdigit() and 1 <= int(value) <= 8:
        return int(value)
    return ROMAN.get(value)


def parse_time(text: str) -> str | None:
    """24-hour HH:MM, returned zero-padded. Anything else is None."""
    match = _TIME.match(text.strip())
    if match is None:
        return None
    return f"{int(match.group(1)):02d}:{match.group(2)}"


def _issue(result: CsvParseResult, row: int, column: str, message: str) -> None:
    result.errors.append(CsvIssue(row, column, message))


def parse_full_csv(text: str, known_codes: set[str] | None = None) -> CsvParseResult:
    """Parse the 10-column department-wise format. Pure: no database, no OCR."""
    reader = csv.DictReader(io.StringIO(text))
    fmt = detect_format(reader.fieldnames)
    result = CsvParseResult(format=fmt or "unknown")
    if fmt != "full":
        expected = ",".join(h.title() for h in FULL_HEADER)
        _issue(
            result,
            1,
            "header",
            f"Header does not match the department timetable format. Expected: {expected}",
        )
        return result

    seen: dict[tuple[str, str, str, str], int] = {}
    for raw in reader:
        line = reader.line_num
        cells = {
            (key or "").strip().lower(): (value or "").strip()
            for key, value in raw.items()
            if key is not None
        }
        if not any(cells.values()):
            result.skipped_blank += 1
            continue

        before = len(result.errors)
        for column in REQUIRED_FULL:
            if not cells.get(column.lower(), ""):
                _issue(result, line, column, "required value is missing")
        if len(result.errors) > before:
            continue

        exam_date = parse_date(cells["date"])
        if exam_date is None:
            _issue(result, line, "Date", f"'{cells['date']}' is not a valid date (use DD/MM/YYYY)")
            continue

        weekday = cells.get("day", "")
        if weekday and weekday.lower() != exam_date.strftime("%A").lower():
            _issue(
                result,
                line,
                "Day",
                f"'{weekday}' does not match {exam_date.isoformat()}, which is a {exam_date.strftime('%A')}",
            )

        semester = parse_semester(cells["semester"])
        if semester is None:
            _issue(
                result,
                line,
                "Semester",
                f"'{cells['semester']}' is not a semester (use I-VIII or 1-8)",
            )

        raw_code = cells["exam code"]
        code = raw_code.upper()
        if "/" in code:
            _issue(
                result,
                line,
                "Exam Code",
                f"'{raw_code}' holds several codes; enter one row per code",
            )

        start = parse_time(cells["start time"])
        end = parse_time(cells["end time"])
        if start is None:
            _issue(
                result, line, "Start Time", f"'{cells['start time']}' is not a 24-hour time (HH:MM)"
            )
        if end is None:
            _issue(result, line, "End Time", f"'{cells['end time']}' is not a 24-hour time (HH:MM)")
        if start and end and end <= start:
            _issue(result, line, "End Time", f"end time {end} is not after start time {start}")

        derived_shift = None
        if start:
            derived_shift = "MORNING" if int(start[:2]) < 12 else "AFTERNOON"
        session_text = cells.get("session", "").lower()
        shift = derived_shift
        if session_text:
            session_shift = SESSION_SHIFT.get(session_text)
            if session_shift is None:
                _issue(result, line, "Session", f"'{cells['session']}' is not Morning or Afternoon")
            elif derived_shift is not None and session_shift != derived_shift:
                _issue(
                    result,
                    line,
                    "Session",
                    f"session '{cells['session']}' does not match start time {start}",
                )
            else:
                shift = session_shift

        if len(result.errors) > before:
            continue

        department = cells["department"]
        branch = cells.get("branch/tag", "")
        key = (exam_date.isoformat(), code, department.lower(), branch.lower())
        if key in seen:
            _issue(
                result,
                line,
                "Exam Code",
                f"duplicate of row {seen[key]} (same date, code, department and branch)",
            )
            continue
        seen[key] = line

        low_confidence = False
        if known_codes is not None and code not in known_codes:
            low_confidence = True
            result.warnings.append(
                CsvIssue(
                    line,
                    "Exam Code",
                    f"'{code}' is not in the course catalog; add it before publishing",
                )
            )

        result.rows.append(
            {
                "course_code": code,
                "date": exam_date.isoformat(),
                "shift": shift,
                "start_time": start,
                "end_time": end,
                "department": department,
                "branch": branch,
                "semester": semester,
                "exam_name": cells.get("exam name", ""),
                "source_row": line,
                "source_code": raw_code,
                "confidence": 1.0,
                "low_confidence": low_confidence,
                "source": "csv",
            }
        )
    return result


def summarize(issues: list[CsvIssue], limit: int = 25) -> str:
    """One readable message for a rejected upload, with row numbers and column names."""
    shown = [f"Row {i.row}, {i.column}: {i.message}" for i in issues[:limit]]
    text = "CSV rejected; nothing was imported. " + "; ".join(shown)
    if len(issues) > limit:
        text += f"; ... and {len(issues) - limit} more"
    return text


def restrict(
    rows: list[dict[str, Any]], department: str = "", semesters: Iterable[int] = ()
) -> list[CsvIssue]:
    """Rows outside the department or semester the admin selected. Empty selection allows all."""
    wanted_dept = department.strip().lower()
    wanted_sems = set(semesters)
    issues: list[CsvIssue] = []
    for row in rows:
        line = row.get("source_row", 0)
        if wanted_dept and str(row.get("department", "")).strip().lower() != wanted_dept:
            issues.append(
                CsvIssue(
                    line,
                    "Department",
                    f"'{row.get('department')}' is not the selected department '{department}'",
                )
            )
        if wanted_sems and row.get("semester") not in wanted_sems:
            issues.append(
                CsvIssue(
                    line,
                    "Semester",
                    f"semester {row.get('semester')} is not one of the selected semesters",
                )
            )
    return issues
