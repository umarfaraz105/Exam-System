"""Pure tests for the exam-cycle history builder. No database."""

from __future__ import annotations

from app.modules.cycle import history


def _cycle(cid: int, year: str, term: str, status: str = "OPEN") -> dict:
    return {
        "id": cid,
        "academic_year": year,
        "term": term,
        "status": status,
        "created_at": None,
        "closed_at": None,
        "note": None,
    }


def test_entity_parsing() -> None:
    assert history.cycle_id_from_entity("exam_cycle:12") == 12
    assert history.cycle_id_from_entity("exam_cycle:x") is None
    assert history.cycle_id_from_entity("timetable_draft:3") is None
    assert history.cycle_id_from_entity("exam_cycle:") is None


def test_events_attach_to_their_cycle_oldest_first() -> None:
    cycles = [_cycle(1, "2025-26", "ODD", "ARCHIVED")]
    events = [
        {
            "entity": "exam_cycle:1",
            "action": "cycle.archive",
            "at": "2026-01-10T09:00",
            "actor": "Dean",
        },
        {
            "entity": "exam_cycle:1",
            "action": "cycle.create",
            "at": "2025-11-01T09:00",
            "actor": "Admin",
        },
        {
            "entity": "exam_cycle:1",
            "action": "cycle.close",
            "at": "2025-12-20T09:00",
            "actor": "Admin",
        },
    ]
    out = history.build_history(cycles, events)
    assert [e["label"] for e in out[0]["events"]] == ["Created", "Closed", "Archived"]
    assert out[0]["events"][0]["actor"] == "Admin"


def test_events_for_other_entities_and_actions_are_ignored() -> None:
    cycles = [_cycle(1, "2025-26", "ODD")]
    events = [
        {"entity": "exam_cycle:99", "action": "cycle.close", "at": "x", "actor": "A"},
        {"entity": "exam_cycle:1", "action": "exam.create", "at": "x", "actor": "A"},
        {"entity": "timetable_draft:1", "action": "cycle.close", "at": "x", "actor": "A"},
    ]
    assert history.build_history(cycles, events)[0]["events"] == []


def test_cycles_sorted_newest_year_first_then_term() -> None:
    cycles = [
        _cycle(1, "2024-25", "EVEN"),
        _cycle(2, "2025-26", "ODD"),
        _cycle(3, "2025-26", "EVEN"),
    ]
    order = [c["id"] for c in history.build_history(cycles, [])]
    assert order == [3, 2, 1]


def test_cycle_without_events_still_listed() -> None:
    out = history.build_history([_cycle(5, "2025-26", "ODD")], [])
    assert out == [{**_cycle(5, "2025-26", "ODD"), "events": []}]
