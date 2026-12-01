"""Parse + validate registration files (CSV, text PDF) into row dicts with row-level errors.

Template columns: usn, course_code, semester, academic_year, registration_type (optional; REGULAR default).
Rules enforced: required fields, USN exists and belongs to the upload department, course_code exists
(course NAMES are rejected with a hint; Course Code is the only key), semester 1-8, academic_year
'YYYY-YY' consecutive, no duplicate (usn, course_code) within the file.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # annotations only; the runtime import is local (keeps the CSV parser DB-free)
    from app.models import Shift

COLUMNS = ["usn", "course_code", "semester", "academic_year"]
OPTIONAL = ["registration_type"]
TYPES = ("REGULAR", "BACKLOG", "REPEAT")
ALL_DEPARTMENTS = "*"  # admin cross-department upload
TEMPLATE_CSV = (
    "usn,course_code,semester,academic_year,registration_type\n"
    "1KE23CS001,CSE301,5,2026-27,REGULAR\n"
)
_YEAR = re.compile(r"^(\d{4})-(\d{2})$")
_LINE = re.compile(r"^\s*(\S+)[\s,|]+(\S+)[\s,|]+(\d+)[\s,|]+(\d{4}-\d{2})\s*$")
_MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"],
        start=1,
    )
}
_NUM_DATE = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4}|\d{2})\b")
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_TXT_DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?[\s\-,]*([A-Za-z]{3,9})[\s\-,.]*(\d{4})\b")
_TOKEN = re.compile(r"[A-Za-z0-9]{4,10}")
_SHIFT_AM = re.compile(r"\b(FN|forenoon|morning)\b", re.I)
_SHIFT_PM = re.compile(r"\b(AN|afternoon|noon)\b", re.I)  # includes bare "Noon"
_TIME = re.compile(r"\b(\d{1,2})[:.](\d{2})\s*(am|pm)?", re.I)


class FileError(Exception):
    """File-level problem (bad headers, unreadable, scanned PDF)."""


def _norm(v: object) -> str:
    return str(v or "").strip()


def parse_csv(data: bytes) -> list[dict[str, str]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FileError("File is not valid UTF-8 text; export the CSV as UTF-8.") from exc
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in COLUMNS if c not in headers]
    if missing:
        raise FileError(
            f"Missing required column(s): {', '.join(missing)}. Expected: {', '.join(COLUMNS)}."
        )
    out: list[dict[str, str]] = []
    for rec in reader:
        norm = {(k or "").strip().lower(): _norm(v) for k, v in rec.items()}
        if not any(norm.values()):
            continue
        out.append({c: norm.get(c, "") for c in [*COLUMNS, *OPTIONAL]})
    return out


def parse_pdf(data: bytes) -> list[dict[str, str]]:
    """Extract rows from a text-layer PDF (tables first, then line regex). Scanned PDFs -> FileError."""
    import pdfplumber  # local: PDF-only dependency


    # First check if PDF is valid using PyMuPDF
    try:
        import fitz

        doc = fitz.open(stream=data, filetype="pdf")
        if doc.page_count == 0:
            raise FileError("PDF has no pages")
    except FileError:
        raise
    except ValueError as e:
        raise FileError(f"PDF is corrupted or unreadable: {e}") from e
    except Exception as e:
        raise FileError(f"Failed to read PDF: {e}") from e

    rows: list[dict[str, str]] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        has_text = False
        for page in pdf.pages:
            text = page.extract_text() or ""
            has_text = has_text or bool(text.strip())
            tables = page.extract_tables()
            for table in tables:
                if not table:
                    continue
                head = [_norm(c).lower() for c in table[0]]
                if all(c in head for c in COLUMNS):
                    cols = [c for c in [*COLUMNS, *OPTIONAL] if c in head]
                    idx = {c: head.index(c) for c in cols}
                    for r in table[1:]:
                        rows.append(
                            {c: _norm(r[idx[c]]) if c in idx else "" for c in [*COLUMNS, *OPTIONAL]}
                        )
            if not tables:
                for line in text.splitlines():
                    m = _LINE.match(line)
                    if m:
                        rows.append(
                            {**dict(zip(COLUMNS, m.groups(), strict=True)), "registration_type": ""}
                        )
        if not has_text:
            raise FileError(
                "PDF has no text layer (scanned). OCR extraction arrives with the timetable OCR module; "
                "use CSV for now."
            )
    if not rows:
        raise FileError(
            "No registration rows found in PDF. Expected a table with columns: "
            + ", ".join(COLUMNS)
        )
    return rows


def parse_date(text: str) -> date | None:
    """Extract date from text using multiple formats."""
    try:
        if m := _ISO_DATE.search(text):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := _NUM_DATE.search(text):
            y = int(m[3])
            return date(y + 2000 if y < 100 else y, int(m[2]), int(m[1]))
        if m := _TXT_DATE.search(text):
            mon = _MONTHS.get(m[2][:3].lower())
            if mon:
                return date(int(m[3]), mon, int(m[1]))
    except ValueError:
        return None
    return None


def parse_shift(text: str) -> Shift | None:
    """Extract shift from text. Morning: before 12:00 PM. Afternoon: >= 12:00 PM (includes bare 'Noon')."""
    from app.models import Shift  # local: keeps the CSV parser DB-free

    if _SHIFT_AM.search(text):
        return Shift.MORNING
    if _SHIFT_PM.search(text):
        return Shift.AFTERNOON  # bare "Noon" maps to Afternoon
    if m := _TIME.search(text):
        hour, ap = int(m[1]), (m[3] or "").lower()
        if ap == "pm" and hour < 12:
            hour += 12
        return Shift.MORNING if hour < 12 else Shift.AFTERNOON
    return None


def match_code(token: str, known: set[str]) -> tuple[str, float] | None:
    """Exact match -> (code, 1.0); close OCR-confusable match -> (code, <1). Needs a letter and a digit."""
    import difflib

    t = token.upper()
    if t in known:
        return t, 1.0
    if not (any(c.isdigit() for c in t) and any(c.isalpha() for c in t)):
        return None
    # Try O->0 substitution (OCR confusable)
    fixed_o = t.replace("O", "0")
    if fixed_o != t and fixed_o in known:
        return fixed_o, 0.75
    # Try 0->O substitution
    fixed_zero = t.replace("0", "O")
    if fixed_zero != t and fixed_zero in known:
        return fixed_zero, 0.75
    # Fuzzy match as last resort
    close = difflib.get_close_matches(t, known, n=1, cutoff=0.8)
    if close:
        return close[0], min(0.7, difflib.SequenceMatcher(None, t, close[0]).ratio() - 0.1)
    return None


def parse_timetable_lines(
    lines: list[dict[str, Any]],
    known_codes: set[str],
    low_threshold: float = 0.8,
    confidence_entries: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Lines -> entries with {course_code, date, shift, confidence, low_confidence, accuracy, accuracy_alert, source_text}.

    If confidence_entries is provided (per-cell from OcrV2), use those with per-cell confidence scoring.
    Otherwise use lines (line-level from v1).
    """
    if confidence_entries is not None:
        return _parse_from_confidence_entries(confidence_entries, known_codes, low_threshold)
    return _parse_from_lines(lines, known_codes, low_threshold)


def _parse_from_lines(
    lines: list[dict[str, Any]], known_codes: set[str], low_threshold: float
) -> list[dict[str, Any]]:
    """Original line-level parsing logic."""
    cur_date: date | None = None
    cur_shift: Shift | None = None
    entries: list[dict[str, Any]] = []
    for ln in lines:
        text, lconf = str(ln["text"]), float(ln["confidence"])
        d, sh = parse_date(text), parse_shift(text)
        codes: list[tuple[str, float]] = []
        for tok in _TOKEN.findall(text):
            if (mc := match_code(tok, known_codes)) and mc[0] not in [c for c, _ in codes]:
                codes.append(mc)
        if not codes:
            cur_date = d or cur_date
            cur_shift = sh or cur_shift
            continue
        if d:
            cur_date = d
        if sh:
            cur_shift = sh
        for code, cmult in codes:
            ed, es = d or cur_date, sh or cur_shift
            conf = round(lconf * cmult * (1.0 if (ed and es) else 0.5), 3)
            accuracy = score_entry_accuracy(conf, cmult, ed is not None, es is not None)
            entries.append(
                {
                    "course_code": code,
                    "date": ed.isoformat() if ed else None,
                    "shift": es.value if es else None,
                    "confidence": conf,
                    "low_confidence": conf < low_threshold or not (ed and es),
                    "accuracy": accuracy,
                    "accuracy_alert": accuracy < 0.70,
                    "cell_confidence": conf,
                    "source_text": text[:200],
                }
            )
    return entries


def _parse_from_confidence_entries(
    conf_entries: list[dict[str, Any]], known_codes: set[str], low_threshold: float
) -> list[dict[str, Any]]:
    """Parse per-cell confidence entries from OcrV2Engine."""
    cur_date: date | None = None
    cur_shift: Shift | None = None
    entries: list[dict[str, Any]] = []

    for entry in conf_entries:
        text = entry.get("text", "").strip()
        cell_conf = entry.get("confidence", 0.0)
        if not text or cell_conf <= 0:
            continue

        d, sh = parse_date(text), parse_shift(text)
        codes: list[tuple[str, float]] = []
        for tok in _TOKEN.findall(text):
            if (mc := match_code(tok, known_codes)) and mc[0] not in [c for c, _ in codes]:
                codes.append(mc)

        if not codes:
            cur_date = d or cur_date
            cur_shift = sh or cur_shift
            continue

        if d:
            cur_date = d
        if sh:
            cur_shift = sh

        for code, match_weight in codes:
            ed, es = d or cur_date, sh or cur_shift
            final_conf = round(cell_conf * match_weight * (1.0 if (ed and es) else 0.5), 3)
            accuracy = score_entry_accuracy(
                final_conf, match_weight, ed is not None, es is not None
            )
            entries.append(
                {
                    "course_code": code,
                    "date": ed.isoformat() if ed else None,
                    "shift": es.value if es else None,
                    "confidence": final_conf,
                    "low_confidence": final_conf < low_threshold or not (ed and es),
                    "accuracy": accuracy,
                    "accuracy_alert": accuracy < 0.70,
                    "cell_confidence": cell_conf,
                    "source_text": text[:200],
                }
            )

    return entries


def score_entry_accuracy(
    cell_conf: float, match_weight: float, has_date: bool, has_shift: bool
) -> float:
    """Compute entry accuracy as: cell_conf * match_weight * completeness_factor.

    Completeness: 1.0 if both date and shift present, 0.5 if missing one or both.
    Result clamped to [0, 1].
    """
    completeness = 1.0 if (has_date and has_shift) else 0.5
    acc = cell_conf * match_weight * completeness
    return round(min(1.0, max(0.0, acc)), 3)


def apply_selected_year(rows: list[dict[str, Any]], selected: str) -> list[dict[str, Any]]:
    """Rows whose academic_year differs from the cycle the file was uploaded for get an error.
    Rows that already have an error keep their first message."""
    for r in rows:
        if r["academic_year"] != selected and not r["errors"]:
            r["errors"].append(f"academic_year: {r['academic_year']} differs from selected {selected}")
    return rows


def validate_rows(
    raw: list[dict[str, str]],
    department: str,
    students: dict[str, tuple[str, int]],
    courses: dict[str, str],
) -> list[dict[str, Any]]:
    """Return rows enriched with 'row' (1-based), 'errors' (block saving) and 'warnings' (need confirmation).

    students: usn -> (department, current semester). department '*' skips the department check (admin upload).
    Semester mismatch: registration semester != student's current semester.
      REGULAR + mismatch -> WARNING (HOD must confirm; admin can see it)
      BACKLOG / REPEAT + mismatch -> accepted silently
    """
    name_to_code = {n.lower(): c for c, n in courses.items()}
    seen: dict[tuple[str, str], int] = {}
    out: list[dict[str, Any]] = []
    for i, r in enumerate(raw, start=1):
        errs: list[str] = []
        warns: list[str] = []
        usn = r["usn"].upper()
        code = r["course_code"].upper()
        rtype = (r.get("registration_type") or "").strip().upper() or "REGULAR"
        info = students.get(usn)
        if not usn:
            errs.append("usn: required")
        elif info is None:
            errs.append(f"usn: {usn} not found")
        elif department != ALL_DEPARTMENTS and info[0] != department:
            errs.append(f"usn: {usn} belongs to department {info[0]}, not {department}")
        if not code:
            errs.append("course_code: required")
        elif code not in courses:
            hint = name_to_code.get(r["course_code"].lower())
            msg = f"course_code: {code} not found"
            if hint:
                msg += f" (looks like a course name; use course code {hint})"
            errs.append(msg)
        sem = r["semester"]
        if not sem.isdigit() or not 1 <= int(sem) <= 8:
            errs.append(f"semester: '{sem}' must be a number 1-8")
        m = _YEAR.match(r["academic_year"])
        if not m or (int(m.group(1)) + 1) % 100 != int(m.group(2)):
            errs.append(f"academic_year: '{r['academic_year']}' must look like 2026-27")
        if rtype not in TYPES:
            errs.append(f"registration_type: '{rtype}' must be one of {', '.join(TYPES)}")
        mismatch = False
        if info is not None and sem.isdigit() and int(sem) != info[1] and rtype == "REGULAR":
            mismatch = True
            warns.append(
                f"semester mismatch: registered for semester {sem} but {usn} is currently in "
                f"semester {info[1]} (REGULAR). Confirm, or mark the row BACKLOG/REPEAT."
            )
        if usn and code and not errs:
            key = (usn, code)
            if key in seen:
                errs.append(f"duplicate of row {seen[key]}")
            else:
                seen[key] = i
        out.append(
            {
                "row": i,
                "usn": usn,
                "course_code": code,
                "semester": sem,
                "academic_year": r["academic_year"],
                "registration_type": rtype,
                "semester_mismatch": mismatch,
                "errors": errs,
                "warnings": warns,
            }
        )
    return out
