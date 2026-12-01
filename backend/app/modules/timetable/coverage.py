"""Department and semester coverage for a timetable draft. Pure: no database, no OCR.

Expected pairs come from the student records (every department that has students, with the
semesters those students are in). A draft covers a pair when at least one of its rows has the
same department and semester. Anything missing is reported so the admin can confirm it
before publishing. Lightweight CSV rows carry no department, so they are not checked here.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any


def _norm(text: Any) -> str:
    return str(text or "").strip().lower()


def department_options(pairs: Iterable[tuple[str, int]]) -> list[dict[str, Any]]:
    """Selector data: each department (display name kept) with its sorted semesters."""
    names: dict[str, str] = {}
    semesters: dict[str, set[int]] = defaultdict(set)
    for department, semester in pairs:
        key = _norm(department)
        if not key or not semester:
            continue
        names.setdefault(key, str(department).strip())
        semesters[key].add(int(semester))
    return [
        {"department": names[key], "semesters": sorted(semesters[key])} for key in sorted(names)
    ]


def compute_coverage(
    rows: Iterable[dict[str, Any]], expected: Iterable[tuple[str, int]]
) -> dict[str, Any]:
    """Compare draft rows with expected (department, semester) pairs.

    Returns applicable=False when no row names a department (for example a lightweight CSV),
    so the caller can skip the check instead of reporting everything as missing.
    """
    present: dict[str, set[int]] = defaultdict(set)
    names: dict[str, str] = {}
    applicable = False
    for row in rows:
        department, semester = row.get("department"), row.get("semester")
        if not _norm(department) or not semester:
            continue
        applicable = True
        key = _norm(department)
        names.setdefault(key, str(department).strip())
        present[key].add(int(semester))

    expected_map: dict[str, set[int]] = defaultdict(set)
    for department, semester in expected:
        key = _norm(department)
        if key and semester:
            expected_map[key].add(int(semester))
            names.setdefault(key, str(department).strip())

    if not applicable:
        return {"applicable": False, "departments": [], "missing": [], "complete": True}

    departments: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    for key in sorted(set(expected_map) | set(present)):
        want = expected_map.get(key, set())
        have = present.get(key, set())
        gap = sorted(want - have)
        departments.append(
            {
                "department": names[key],
                "semesters_expected": sorted(want),
                "semesters_present": sorted(have),
                "missing_semesters": gap,
            }
        )
        missing.extend({"department": names[key], "semester": s} for s in gap)
    return {
        "applicable": True,
        "departments": departments,
        "missing": missing,
        "complete": not missing,
    }


def merge_rows(base: Iterable[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Append an upload to an existing draft. Base rows for a (department, semester) that the new
    upload covers are dropped; all other base rows, and rows without a department, are kept."""
    replaced = {
        (_norm(e.get("department")), e.get("semester"))
        for e in new
        if _norm(e.get("department")) and e.get("semester")
    }
    kept = [e for e in base if (_norm(e.get("department")), e.get("semester")) not in replaced]
    return kept + new
