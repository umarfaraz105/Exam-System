"""Student list CSV: srn,name,department,branch,semester,email. Pure: no database.

A bad row rejects the whole file, and the message names the row and column. Duplicate SRNs in
one file are rejected. Nothing is guessed.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Any

from app.core.identity import is_srn, normalize

REQUIRED = ("srn", "name", "department", "semester", "email")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8}


@dataclass(frozen=True)
class StudentIssue:
    row: int
    column: str
    message: str


@dataclass
class StudentParseResult:
    rows: list[dict[str, Any]] = field(default_factory=list)
    errors: list[StudentIssue] = field(default_factory=list)


def _semester(text: str) -> int | None:
    value = text.strip().upper()
    if value.isdigit() and 1 <= int(value) <= 8:
        return int(value)
    return _ROMAN.get(value)


def parse_students_csv(text: str) -> StudentParseResult:
    result = StudentParseResult()
    reader = csv.DictReader(io.StringIO(text))
    header = {(h or "").strip().lower() for h in reader.fieldnames or []}
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        result.errors.append(StudentIssue(1, "header", f"missing column(s): {', '.join(missing)}"))
        return result

    seen: dict[str, int] = {}
    for raw in reader:
        line = reader.line_num
        cells = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items() if k}
        if not any(cells.values()):
            continue
        before = len(result.errors)

        srn = normalize(cells.get("srn", ""))
        if not srn:
            result.errors.append(StudentIssue(line, "srn", "required value is missing"))
        elif not is_srn(srn):
            result.errors.append(
                StudentIssue(line, "srn", f"'{srn}' is not a valid SRN (for example 02FE24BCS001)")
            )
        elif srn in seen:
            result.errors.append(
                StudentIssue(line, "srn", f"'{srn}' repeats row {seen[srn]} in this file")
            )
        if not cells.get("name"):
            result.errors.append(StudentIssue(line, "name", "required value is missing"))
        if not cells.get("department"):
            result.errors.append(StudentIssue(line, "department", "required value is missing"))
        semester = _semester(cells.get("semester", ""))
        if semester is None:
            result.errors.append(
                StudentIssue(
                    line, "semester", f"'{cells.get('semester', '')}' is not I-VIII or 1-8"
                )
            )
        email = cells.get("email", "")
        if not _EMAIL.match(email):
            result.errors.append(StudentIssue(line, "email", f"'{email}' is not an email address"))

        if len(result.errors) > before:
            continue
        seen[srn] = line
        result.rows.append(
            {
                "srn": srn,
                "name": cells["name"],
                "department": cells["department"],
                "branch": cells.get("branch") or cells["department"],
                "semester": semester,
                "email": email.lower(),
                "source_row": line,
            }
        )
    if result.errors:
        result.rows = []  # one bad row rejects the whole file
    return result


def summarize(errors: list[StudentIssue], limit: int = 25) -> str:
    shown = [f"Row {e.row}, {e.column}: {e.message}" for e in errors[:limit]]
    text = "Student list rejected; nothing was imported. " + "; ".join(shown)
    if len(errors) > limit:
        text += f"; ... and {len(errors) - limit} more"
    return text
