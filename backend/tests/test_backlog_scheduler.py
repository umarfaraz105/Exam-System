"""Pure tests for the ESA backlog scheduler (the 12 cases in the Backlog ESA Scheduling Rules document).
No database. Run with: pytest --noconftest tests/test_backlog_scheduler.py"""

from __future__ import annotations

from datetime import date

from app.modules.timetable import backlog as bl
from app.modules.timetable.backlog import (
    AFTERNOON,
    CONCURRENT,
    ESCALATED,
    GAP_DAY,
    MORNING,
    SAME_DAY,
    Hall,
    Paper,
    Policy,
    Resources,
    Subject,
    place_subject,
    schedule,
)

D10, D11, D12, D13, D14, D15 = (date(2025, 12, d) for d in range(10, 16))
SLOT_START = {MORNING: 9 * 60 + 30, AFTERNOON: 14 * 60}  # 09:30 and 14:00
DURATION = 180  # 3 hours: 09:30-12:30 and 14:00-17:00
POLICY = Policy(min_break_min=90, gap_mode=bl.GAP_FULL_DAY)


def reg(code: str, day: date, shift: str) -> Paper:
    start = SLOT_START[shift]
    return Paper(code, day, shift, start, start + DURATION)


def subject(code: str, usn: str = "U1") -> Subject:
    return Subject(usn, code, f"Subject {code}", DURATION, 5)


def resources(days: list[date], halls=None, invigs=None, budget: int = 100) -> Resources:
    halls = halls if halls is not None else [Hall(1, "L101", 60)]
    invigs = invigs if invigs is not None else [(7, "Dr. A. Rao")]
    keys = [(d, s) for d in days for s in (MORNING, AFTERNOON)]
    return Resources(
        halls={k: [Hall(h.room_id, h.label, h.seats_left) for h in halls] for k in keys},
        invigilators={k: list(invigs) for k in keys},
        budget={k: budget for k in keys},
    )


def run(
    subj: Subject,
    own: list[Paper],
    regular: dict[str, list[Paper]],
    window: list[date],
    res: Resources,
    policy: Policy = POLICY,
) -> bl.Decision:
    return place_subject(subj, own, regular, window, SLOT_START, policy, res)


# 1. Same subject code, no clash -> concurrent, same date and slot as the regular batch.
def test_same_code_without_clash_is_concurrent() -> None:
    regular = {"23CSE301": [reg("23CSE301", D12, MORNING)]}
    own = [reg("23CSE205", D10, MORNING)]
    res = resources([D12])
    d = run(subject("23CSE301"), own, regular, [D10, D11, D12], res)
    assert d.status == CONCURRENT
    assert d.rule == bl.RULE_CONCURRENT
    assert (d.day, d.shift, d.start) == (D12, MORNING, SLOT_START[MORNING])
    assert d.matched_code == "23CSE301"
    assert d.booking is not None and d.booking.room_label == "L101"


# 2. Same code, but the student's own paper is in that slot -> escalated; no gap-day fallback.
def test_same_code_clash_escalates_and_does_not_fall_back_to_gap_day() -> None:
    regular = {"23CSE301": [reg("23CSE301", D12, MORNING)]}
    own = [reg("23CSE205", D12, MORNING)]  # the student's own exam is at the same time
    res = resources([D10, D11, D13])  # free gap days exist and must not be used
    d = run(subject("23CSE301"), own, regular, [D10, D11, D12, D13], res)
    assert d.status == ESCALATED
    assert d.rule == bl.RULE_ESCALATE
    assert d.day is None and d.booking is None
    assert d.reason is not None and "overlaps" in d.reason


# 3. Old code with a valid gap day -> the first gap day (not a same-day slot).
def test_old_code_uses_first_gap_day() -> None:
    own = [reg("23CSE201", D10, MORNING), reg("23CSE202", D13, AFTERNOON), reg("23CSE203", D15, MORNING)]
    window = [D10, D11, D12, D13, D14, D15]
    res = resources(window)
    d = run(subject("21CSE203"), own, {}, window, res)
    assert d.status == GAP_DAY
    assert d.rule == bl.RULE_GAP_DAY
    assert (d.day, d.shift) == (D11, MORNING)
    assert d.matched_code is None


# 4. Old code, no gap day -> same day in the other slot, with the minimum break.
def test_old_code_without_gap_uses_other_slot_on_an_exam_day() -> None:
    own = [reg("23CSE201", D10, MORNING), reg("23CSE202", D11, MORNING)]
    window = [D10, D11]
    res = resources(window)
    d = run(subject("21CSE203"), own, {}, window, res)
    assert d.status == SAME_DAY
    assert d.rule == bl.RULE_SAME_DAY
    assert (d.day, d.shift) == (D10, AFTERNOON)
    assert d.start == SLOT_START[AFTERNOON]


# 5. Old code, no gap day and both slots unavailable -> escalated with the reason.
def test_no_gap_and_no_free_slot_escalates() -> None:
    # Every day already has two papers, so there is no gap and no day with a free other slot.
    own = [
        reg("23CSE201", D10, MORNING),
        reg("23CSE202", D10, AFTERNOON),
        reg("23CSE203", D11, MORNING),
        reg("23CSE204", D11, AFTERNOON),
    ]
    window = [D10, D11]
    d = run(subject("21CSE203"), own, {}, window, resources(window))
    assert d.status == ESCALATED
    assert d.reason is not None and "no gap day" in d.reason

    # One paper a day, but the other slot has no hall: still escalated.
    own2 = [reg("23CSE201", D10, MORNING)]
    res = resources([D10], halls=[])
    d2 = run(subject("21CSE203"), own2, {}, [D10], res)
    assert d2.status == ESCALATED
    assert d2.reason is not None and "no hall" in d2.reason


# 6. Student with three backlogs -> never more than two exams in a day.
def test_three_backlogs_never_exceed_two_exams_a_day() -> None:
    # The student's own window runs from D10 to D13, so D11 and D12 are gap days.
    window = [D10, D11, D12, D13]
    own = [reg("23CSE201", D10, MORNING), reg("23CSE202", D13, AFTERNOON)]
    subjects = [subject("21CSE202"), subject("21CSE203"), subject("21CSE204")]
    res = resources(window)
    result = schedule(subjects, {}, {"U1": own}, window, SLOT_START, POLICY, res)
    placed = [d for d in result.decisions if d.status != ESCALATED]
    assert len(placed) == 3
    per_day: dict[date, list[str]] = {}
    for p in own + [Paper(d.code, d.day, d.shift, d.start or 0, d.end or 0) for d in placed]:
        per_day.setdefault(p.day, []).append(p.shift)
    for shifts in per_day.values():
        assert len(shifts) <= 2
        assert len(set(shifts)) == len(shifts)  # two papers in one day use different slots


# 7. Overlapping regular and backlog paper -> rejected by the hard constraint.
def test_overlapping_papers_are_rejected() -> None:
    existing = [reg("23CSE201", D10, MORNING)]
    overlapping = Paper("21CSE203", D10, AFTERNOON, SLOT_START[MORNING] + 60, SLOT_START[MORNING] + 240)
    problem = bl._check(overlapping, existing, POLICY)
    assert problem is not None and "overlaps" in problem


# 8. Insufficient break between two papers on the same day -> rejected.
def test_insufficient_break_is_rejected() -> None:
    existing = [reg("23CSE201", D10, MORNING)]  # ends 12:30
    too_soon = Paper("21CSE203", D10, AFTERNOON, 13 * 60 + 20, 16 * 60 + 20)  # starts 13:20: 50 minutes
    problem = bl._check(too_soon, existing, POLICY)
    assert problem is not None and "minimum break" in problem
    ok = Paper("21CSE203", D10, AFTERNOON, 14 * 60, 17 * 60)  # 90 minutes: allowed
    assert bl._check(ok, existing, POLICY) is None


# 9. Hall unavailable -> another hall is chosen, or the case is escalated. Never a double-booked seat.
def test_full_hall_is_skipped_for_another_hall() -> None:
    res = resources([D10], halls=[Hall(1, "L101", 0), Hall(2, "L102", 5)])
    booking, why = res.reserve(D10, MORNING)
    assert booking is not None and booking.room_label == "L102" and why == ""
    empty = resources([D10], halls=[Hall(1, "L101", 0)])
    assert empty.reserve(D10, MORNING) == (None, "no hall has a free seat in this slot")


# 10. Invigilator unavailable -> no second room without an invigilator; escalation or other slot.
def test_invigilator_is_not_double_booked_across_rooms() -> None:
    res = resources([D10], halls=[Hall(1, "L101", 1), Hall(2, "L102", 1)], invigs=[(7, "Dr. A. Rao")])
    first, _ = res.reserve(D10, MORNING)
    assert first is not None and first.invigilator_id == 7
    second, why = res.reserve(D10, MORNING)  # L101 is full, L102 needs a second invigilator
    assert second is None and why == "no invigilator is free in this slot"
    no_one = resources([D10], invigs=[])
    assert no_one.reserve(D10, MORNING)[0] is None


def test_budget_protects_regular_seats() -> None:
    res = resources([D10], budget=0)
    assert res.reserve(D10, MORNING) == (None, "every seat in this slot is taken by regular students")


# 11. Duplicate scheduling attempt for the same student and paper -> prevented.
def test_duplicate_subject_is_placed_once() -> None:
    window = [D10, D11]
    subjects = [subject("21CSE203"), subject("21CSE203")]
    result = schedule(subjects, {}, {"U1": [reg("23CSE201", D10, MORNING)]}, window, SLOT_START, POLICY, resources(window))
    assert len(result.decisions) == 1
    assert result.duplicates == [("U1", "21CSE203")]


# 12. Multiple cycles -> each cycle is scheduled on its own data; the earlier result is not changed.
def test_each_cycle_is_scheduled_on_its_own_data() -> None:
    window = [D10, D11, D12]
    cycle1 = schedule(
        [subject("21CSE203")],
        {"23CSE301": [reg("23CSE301", D12, MORNING)]},
        {"U1": [reg("23CSE201", D10, MORNING)]},
        window,
        SLOT_START,
        POLICY,
        resources(window),
    )
    snapshot = [(d.status, d.day, d.shift, d.start) for d in cycle1.decisions]
    cycle2 = schedule(
        [subject("21CSE203")],
        {},
        {"U1": []},
        window,
        SLOT_START,
        POLICY,
        resources(window),
    )
    assert [(d.status, d.day, d.shift, d.start) for d in cycle1.decisions] == snapshot
    assert cycle2.decisions[0].day == D10  # cycle 2 has no papers: first day of its own window


def test_free_slot_mode_allows_a_day_with_one_paper_as_gap() -> None:
    policy = Policy(min_break_min=90, gap_mode=bl.GAP_FREE_SLOT)
    own = [reg("23CSE201", D10, MORNING), reg("23CSE202", D11, MORNING)]
    d = run(subject("21CSE203"), own, {}, [D10, D11], resources([D10, D11]), policy)
    assert d.status == GAP_DAY
    assert (d.day, d.shift) == (D10, AFTERNOON)
