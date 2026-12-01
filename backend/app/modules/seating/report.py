"""Seating report: same-branch adjacencies, empty seats with reasons, last-resort pairs, fix suggestions."""

import csv
import io
from typing import Any

from app.models import SeatingPlan
from app.modules.seating import service

SECTIONS: dict[str, list[str]] = {
    "same_branch": [
        "date",
        "session",
        "block_no",
        "building",
        "room_no",
        "branch",
        "seat_a",
        "usn_a",
        "course_a",
        "seat_b",
        "usn_b",
        "course_b",
    ],
    "empty_seats": [
        "date",
        "session",
        "block_no",
        "building",
        "room_no",
        "grid",
        "usable",
        "seated",
        "empty",
        "no_partner",
        "tail",
        "unusable",
        "reasons",
    ],
    "last_resort": [
        "date",
        "session",
        "block_no",
        "building",
        "room_no",
        "course",
        "seat_a",
        "usn_a",
        "seat_b",
        "usn_b",
    ],
}


def load(plan: SeatingPlan) -> dict[str, Any]:
    rep = service.load_plan_data(plan).get("report")
    if rep is None:
        raise service.ConflictError("This plan has no report")
    return dict(rep)


def overview(plan: SeatingPlan) -> dict[str, Any]:
    rep = load(plan)
    return {
        "plan_id": plan.id,
        "status": plan.status.value,
        "settings": rep["settings"],
        "totals": {k: len(rep[k]) for k in SECTIONS}
        | {"empty_seat_total": sum(r["empty"] for r in rep["empty_seats"])},
        "suggestions": rep["suggestions"],
        "sessions": [
            {
                k: s[k]
                for k in (
                    "date",
                    "session",
                    "students",
                    "ok",
                    "same_branch_neighbours",
                    "last_resort_adjacencies",
                    "last_resort_used",
                    "wasted_seats",
                    "tail_seats",
                    "unusable_seats",
                )
            }
            for s in (plan.summary or {}).get("sessions", [])
        ],
    }


def section(
    plan: SeatingPlan, name: str, page: int, size: int, day: str | None, session: str | None
) -> dict[str, Any]:
    if name not in SECTIONS:
        raise LookupError(f"Unknown report section; use one of {', '.join(SECTIONS)}")
    items = [
        r
        for r in load(plan)[name]
        if (day is None or r["date"] == day) and (session is None or r["session"] == session)
    ]
    return {
        "section": name,
        "total": len(items),
        "page": page,
        "size": size,
        "items": items[(page - 1) * size : page * size],
    }


def to_csv(plan: SeatingPlan, name: str) -> str:
    if name not in SECTIONS:
        raise LookupError(f"Unknown report section; use one of {', '.join(SECTIONS)}")
    buf = io.StringIO()
    w = csv.writer(buf)
    cols = SECTIONS[name]
    w.writerow(cols)
    for r in load(plan)[name]:
        w.writerow(["; ".join(v) if isinstance(v, list) else v for v in (r[c] for c in cols)])
    return buf.getvalue()
