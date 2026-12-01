"""Course catalog CSV: the course codes that registrations and the timetable may use. Pure: no database.

Columns: course_code, name, department, credits, is_elective, is_design, marks (marks optional).
Any error rejects the whole file, and each error names the row and the column. Re-importing a code updates it.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Any

REQUIRED = ("course_code", "name", "department", "credits")
COLUMNS = ("course_code", "name", "department", "credits", "is_elective", "is_design", "marks")
TEMPLATE = ",".join(COLUMNS) + "\n24EARC401,Industrial Data Networks,Automation and Robotics,3,no,no,\n"
_CODE = re.compile(r"^[A-Z0-9]{3,20}$")
_YES = {"yes", "y", "true", "1"}
_NO = {"no", "n", "false", "0", ""}


@dataclass(frozen=True)
class CatalogIssue:
    row: int
    column: str
    message: str


@dataclass
class CatalogParseResult:
    rows: list[dict[str, Any]] = field(default_factory=list)
    errors: list[CatalogIssue] = field(default_factory=list)


def _flag(text: str) -> bool | None:
    t = text.strip().lower()
    if t in _YES:
        return True
    if t in _NO:
        return False
    return None


def parse_catalog_csv(text: str) -> CatalogParseResult:
    result = CatalogParseResult()
    reader = csv.DictReader(io.StringIO(text))
    fields = [(f or "").strip().lower() for f in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in fields]
    if missing:
        result.errors.append(CatalogIssue(1, "header", f"missing column(s): {', '.join(missing)}"))
        return result
    seen: dict[str, int] = {}
    for row_no, raw in enumerate(reader, start=2):
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        if not any(r.values()):
            continue
        errs: list[CatalogIssue] = []
        code = r.get("course_code", "").upper()
        if not code:
            errs.append(CatalogIssue(row_no, "course_code", "required value is missing"))
        elif not _CODE.match(code):
            errs.append(CatalogIssue(row_no, "course_code", f"'{code}' must be 3-20 letters or digits"))
        elif code in seen:
            errs.append(CatalogIssue(row_no, "course_code", f"duplicate of row {seen[code]}"))
        else:
            seen[code] = row_no
        name = r.get("name", "")
        if not name:
            errs.append(CatalogIssue(row_no, "name", "required value is missing"))
        elif len(name) > 200:
            errs.append(CatalogIssue(row_no, "name", "longer than 200 characters"))
        dept = r.get("department", "")
        if not dept:
            errs.append(CatalogIssue(row_no, "department", "required value is missing"))
        credits: int | None = None
        try:
            credits = int(r.get("credits", ""))
            if not 1 <= credits <= 6:
                errs.append(CatalogIssue(row_no, "credits", f"{credits} is outside 1-6"))
        except ValueError:
            errs.append(CatalogIssue(row_no, "credits", "must be a whole number such as 3"))
        flags: dict[str, bool] = {}
        for col in ("is_elective", "is_design"):
            value = _flag(r.get(col, ""))
            if value is None:
                errs.append(CatalogIssue(row_no, col, "use yes or no"))
            else:
                flags[col] = value
        marks: int | None = None
        if r.get("marks", ""):
            try:
                marks = int(r["marks"])
                if not 1 <= marks <= 500:
                    errs.append(CatalogIssue(row_no, "marks", f"{marks} is outside 1-500"))
            except ValueError:
                errs.append(CatalogIssue(row_no, "marks", "must be a whole number, or leave blank"))
        if errs:
            result.errors.extend(errs)
            continue
        result.rows.append(
            {
                "course_code": code,
                "name": name,
                "department": dept,
                "credits": credits,
                "is_elective": flags["is_elective"],
                "is_design": flags["is_design"],
                "marks": marks,
                "row": row_no,
            }
        )
    if result.errors:
        result.rows = []
    return result


def summarize(errors: list[CatalogIssue], limit: int = 25) -> str:
    shown = "; ".join(f"row {e.row}, {e.column}: {e.message}" for e in errors[:limit])
    more = f" and {len(errors) - limit} more" if len(errors) > limit else ""
    return f"Catalog rejected; nothing was imported. {shown}{more}"
