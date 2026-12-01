"""Cycle history: each exam cycle with its status changes, oldest first. Pure: no database.

The service loads cycles and their audit rows; this module only joins them, so the rules can be
tested without a database.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

ACTION_LABELS = {
    "cycle.create": "Created",
    "cycle.close": "Closed",
    "cycle.archive": "Archived",
}


TERM_RANK = {"ODD": 1, "EVEN": 2}


def cycle_id_from_entity(entity: str) -> int | None:
    """'exam_cycle:12' -> 12. Anything else is None."""
    prefix, _, number = entity.partition(":")
    if prefix != "exam_cycle" or not number.isdigit():
        return None
    return int(number)


def build_history(
    cycles: list[dict[str, Any]], events: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Attach each cycle's events (oldest first). Events for other entities are ignored.

    cycles: dicts with id, academic_year, term, status, created_at, closed_at, note.
    events: dicts with entity, action, at, actor, before, after.
    """
    by_cycle: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for ev in events:
        cid = cycle_id_from_entity(str(ev.get("entity", "")))
        if cid is None or not str(ev.get("action", "")).startswith("cycle."):
            continue
        by_cycle[cid].append(
            {
                "action": ev["action"],
                "label": ACTION_LABELS.get(ev["action"], ev["action"]),
                "at": ev.get("at"),
                "actor": ev.get("actor"),
                "before": ev.get("before"),
                "after": ev.get("after"),
            }
        )
    out: list[dict[str, Any]] = []
    # Newest first. Within an academic year the EVEN term runs after ODD, so it ranks higher.
    for cycle in sorted(
        cycles, key=lambda c: (c["academic_year"], TERM_RANK.get(c["term"], 0)), reverse=True
    ):
        trail = sorted(by_cycle.get(cycle["id"], []), key=lambda e: str(e.get("at") or ""))
        out.append({**cycle, "events": trail})
    return out
