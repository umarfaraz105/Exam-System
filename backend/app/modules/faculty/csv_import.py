"""Faculty list CSV parser. Pure: no database.

Expected columns (case-insensitive, extra columns ignored):
  name, email, department, years_of_experience, is_hod, is_phd

Optional columns: is_dean, is_principal
A bad row rejects the whole file; the message names the row and the column.
Duplicate emails in one file are rejected.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Any

REQUIRED = ("name", "email", "department")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_YES = {"yes", "true", "1", "y"}
_NO = {"no", "false", "0", "n", ""}


@dataclass(frozen=True)
class FacultyIssue:
    row: int
    column: str
    message: str


@dataclass
class FacultyParseResult:
    rows: list[dict[str, Any]] = field(default_factory=list)
    errors: list[FacultyIssue] = field(default_factory=list)


def _bool_col(text: str) -> bool | None:
    v = text.strip().lower()
    if v in _YES:
        return True
    if v in _NO:
        return False
    return None


def _years(text: str) -> int | None:
    v = text.strip()
    if not v:
        return 0
    if v.isdigit():
        return int(v)
    return None


def parse_faculty_csv(text: str) -> FacultyParseResult:
    reader = csv.DictReader(io.StringIO(text))
    result = FacultyParseResult()
    if not reader.fieldnames:
        result.errors.append(FacultyIssue(1, "header", "File has no header row"))
        return result

    headers = {(f or "").strip().lower() for f in reader.fieldnames}
    missing = [c for c in REQUIRED if c not in headers]
    if missing:
        result.errors.append(FacultyIssue(1, "header", f"Missing required columns: {', '.join(missing)}"))
        return result

    seen_emails: dict[str, int] = {}

    for raw in reader:
        line = reader.line_num
        cells = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items() if k}

        if not any(cells.values()):
            continue

        before = len(result.errors)

        # Required fields
        for col in REQUIRED:
            if not cells.get(col, ""):
                result.errors.append(FacultyIssue(line, col, "required value is missing"))

        if len(result.errors) > before:
            continue

        # Email
        email = cells["email"].lower()
        if not _EMAIL.match(email):
            result.errors.append(FacultyIssue(line, "email", f"'{cells['email']}' is not a valid email address"))
            continue
        if email in seen_emails:
            result.errors.append(FacultyIssue(line, "email", f"duplicate of row {seen_emails[email]}"))
            continue
        seen_emails[email] = line

        # Years of experience (optional, default 0)
        years_raw = cells.get("years_of_experience", cells.get("years", ""))
        years = _years(years_raw)
        if years is None:
            result.errors.append(FacultyIssue(line, "years_of_experience", f"'{years_raw}' must be a whole number"))
            continue

        # Boolean flags
        def parse_flag(col: str, default: bool = False) -> bool | str:
            raw_val = cells.get(col, "")
            if raw_val == "":
                return default
            v = _bool_col(raw_val)
            if v is None:
                return f"'{raw_val}' — use yes or no"
            return v

        is_hod = parse_flag("is_hod")
        is_phd = parse_flag("is_phd")
        is_dean = parse_flag("is_dean")
        is_principal = parse_flag("is_principal")

        for flag_name, flag_val in [("is_hod", is_hod), ("is_phd", is_phd), ("is_dean", is_dean), ("is_principal", is_principal)]:
            if isinstance(flag_val, str):
                result.errors.append(FacultyIssue(line, flag_name, flag_val))

        if len(result.errors) > before:
            continue

        result.rows.append({
            "name": cells["name"],
            "email": email,
            "department": cells["department"],
            "years_of_experience": years,
            "is_hod": bool(is_hod),
            "is_phd": bool(is_phd),
            "is_dean": bool(is_dean),
            "is_principal": bool(is_principal),
            "phone": cells.get("phone", "").strip() or None,
        })

    return result


def summarize(errors: list[FacultyIssue], limit: int = 25) -> str:
    shown = [f"Row {e.row}, {e.column}: {e.message}" for e in errors[:limit]]
    text = "Faculty CSV rejected; nothing was imported. " + "; ".join(shown)
    if len(errors) > limit:
        text += f"; ... and {len(errors) - limit} more"
    return text
