"""ESA backlog scheduler: places each backlog (student, subject) by the four priority rules.

Pure: no database, no app imports. The service loads the cycle's data and persists the result.

Priority, never reordered:
  1. CONCURRENT  The subject code is a regular paper in this cycle. The student writes it on the same
                 date and slot as that paper. No separate paper is created. If the student's own papers
                 clash with that slot, the case is ESCALATED. There is no fallback to a gap day.
  2. GAP_DAY     The code differs (syllabus change) or the subject is not running this cycle. The first
                 valid gap day in the student's own regular window gets the paper.
  3. SAME_DAY    No gap day exists. A day that already has one paper gets a second paper in the other slot.
  4. ESCALATED   Nothing above is valid. The case is flagged for the exam cell with the reasons.

Hard constraints, checked for every placement:
  - no overlap with any other paper of the student,
  - at most two papers in one day,
  - two papers on one day in different slots,
  - at least ``Policy.min_break_min`` minutes between two papers on one day,
  - a hall seat and an invigilator are free for the slot.

Hall and invigilator model: ``Resources`` holds the seats and invigilators that are free for each slot. A
booking takes one seat and reuses the invigilator already assigned to that hall in that slot. A slot-level
budget (total seats minus the regular students already seated there) is checked as well, so backlog students
never take a seat the regular batch needs.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

MORNING = "MORNING"
AFTERNOON = "AFTERNOON"

CONCURRENT = "CONCURRENTLY_SCHEDULED"
GAP_DAY = "GAP_DAY_SCHEDULED"
SAME_DAY = "SAME_DAY_SCHEDULED"
ESCALATED = "ESCALATED"
STATUSES = (CONCURRENT, GAP_DAY, SAME_DAY, ESCALATED)

RULE_CONCURRENT = 1
RULE_GAP_DAY = 2
RULE_SAME_DAY = 3
RULE_ESCALATE = 4

MAX_PAPERS_PER_DAY = 2
GAP_FULL_DAY = "FULL_DAY"
GAP_FREE_SLOT = "FREE_SLOT"
GAP_MODES = (GAP_FULL_DAY, GAP_FREE_SLOT)


@dataclass(frozen=True)
class Paper:
    """One exam of one student. Times are minutes from midnight."""

    code: str
    day: date
    shift: str
    start: int
    end: int

    def overlaps(self, other: Paper) -> bool:
        return self.day == other.day and self.start < other.end and other.start < self.end


@dataclass(frozen=True)
class Policy:
    min_break_min: int = 90
    gap_mode: str = GAP_FULL_DAY


@dataclass(frozen=True)
class Subject:
    """A backlog (student, subject). ``code`` is the canonical code, after course aliases are applied."""

    usn: str
    code: str
    name: str
    duration_min: int
    regular_semester: int


@dataclass(frozen=True)
class Booking:
    room_id: int
    room_label: str
    invigilator_id: int
    invigilator_name: str


@dataclass
class Hall:
    room_id: int
    label: str
    seats_left: int


@dataclass
class Resources:
    """Seats and invigilators free for each (day, shift). ``budget`` is the slot-level seat count left
    after the regular students are seated. Reservations are kept in call order."""

    halls: dict[tuple[date, str], list[Hall]]
    invigilators: dict[tuple[date, str], list[tuple[int, str]]]
    budget: dict[tuple[date, str], int]
    _room_invigilator: dict[tuple[date, str, int], tuple[int, str]] = field(default_factory=dict)
    _used_invigilators: dict[tuple[date, str], set[int]] = field(default_factory=dict)

    def reserve(self, day: date, shift: str) -> tuple[Booking | None, str]:
        """Take one seat and an invigilator for this slot. Returns (booking, "") or (None, reason).
        Nothing changes when the reservation fails."""
        key = (day, shift)
        if self.budget.get(key, 0) <= 0:
            return None, "every seat in this slot is taken by regular students"
        hall = next((h for h in self.halls.get(key, []) if h.seats_left > 0), None)
        if hall is None:
            return None, "no hall has a free seat in this slot"
        inv = self._room_invigilator.get((day, shift, hall.room_id))
        if inv is None:
            used = self._used_invigilators.get(key, set())
            free = [i for i in self.invigilators.get(key, []) if i[0] not in used]
            if not free:
                return None, "no invigilator is free in this slot"
            inv = free[0]
            self._used_invigilators.setdefault(key, set()).add(inv[0])
            self._room_invigilator[(day, shift, hall.room_id)] = inv
        hall.seats_left -= 1
        self.budget[key] -= 1
        return Booking(hall.room_id, hall.label, inv[0], inv[1]), ""


@dataclass
class Decision:
    usn: str
    code: str
    name: str
    regular_semester: int
    status: str
    rule: int
    matched_code: str | None = None
    day: date | None = None
    shift: str | None = None
    start: int | None = None
    end: int | None = None
    booking: Booking | None = None
    reason: str | None = None


@dataclass
class ScheduleResult:
    decisions: list[Decision]
    duplicates: list[tuple[str, str]]


def _check(new: Paper, papers: Iterable[Paper], policy: Policy) -> str | None:
    """First hard constraint the new paper breaks, or None when it is valid for this student."""
    same_day = [p for p in papers if p.day == new.day]
    for p in same_day:
        if p.overlaps(new):
            return f"overlaps {p.code} on {p.day.isoformat()}"
    if len(same_day) + 1 > MAX_PAPERS_PER_DAY:
        return "the student would have more than two papers that day"
    for p in same_day:
        if p.shift == new.shift:
            return "both papers would be in the same slot"
        gap = max(new.start - p.end, p.start - new.end)
        if gap < policy.min_break_min:
            return (
                f"only {gap} minutes between {p.code} and this paper; "
                f"the minimum break is {policy.min_break_min} minutes"
            )
    return None


def _paper(subject: Subject, day: date, shift: str, slot_start: dict[str, int]) -> Paper:
    start = slot_start[shift]
    return Paper(subject.code, day, shift, start, start + subject.duration_min)


def _try_slot(
    subject: Subject,
    day: date,
    shift: str,
    papers: list[Paper],
    slot_start: dict[str, int],
    policy: Policy,
    res: Resources,
    failures: list[str],
) -> tuple[Paper, Booking] | None:
    paper = _paper(subject, day, shift, slot_start)
    problem = _check(paper, papers, policy)
    if problem:
        failures.append(f"{day.isoformat()} {shift.lower()}: {problem}")
        return None
    booking, why = res.reserve(day, shift)
    if booking is None:
        failures.append(f"{day.isoformat()} {shift.lower()}: {why}")
        return None
    return paper, booking


def _decide(
    subject: Subject, status: str, rule: int, paper: Paper, booking: Booking, matched: str | None
) -> Decision:
    return Decision(
        subject.usn,
        subject.code,
        subject.name,
        subject.regular_semester,
        status,
        rule,
        matched_code=matched,
        day=paper.day,
        shift=paper.shift,
        start=paper.start,
        end=paper.end,
        booking=booking,
    )


def _escalate(subject: Subject, reason: str, matched: str | None = None) -> Decision:
    return Decision(
        subject.usn,
        subject.code,
        subject.name,
        subject.regular_semester,
        ESCALATED,
        RULE_ESCALATE,
        matched_code=matched,
        reason=reason,
    )


def _student_window(papers: list[Paper], window: list[date]) -> list[date]:
    """The student's own exam window: the days from their first to last regular paper. A student with no
    papers uses the whole cycle window."""
    if not papers:
        return list(window)
    first = min(p.day for p in papers)
    last = max(p.day for p in papers)
    return [d for d in window if first <= d <= last]


def place_subject(
    subject: Subject,
    papers: list[Paper],
    regular: dict[str, list[Paper]],
    window: list[date],
    slot_start: dict[str, int],
    policy: Policy,
    res: Resources,
) -> Decision:
    """Place one backlog for one student. ``papers`` is the student's papers so far (regular and already
    booked backlogs) and is not changed here; the caller appends an accepted paper."""
    matched_papers = regular.get(subject.code, [])
    if len(matched_papers) > 1:
        return _escalate(
            subject,
            f"{subject.code} is set as more than one regular paper this cycle; fix the timetable first",
            subject.code,
        )

    # Rule 1: concurrent. Escalate on any clash; never fall back to a gap day.
    if matched_papers:
        m = matched_papers[0]
        slot = Paper(subject.code, m.day, m.shift, m.start, m.end)
        problem = _check(slot, papers, policy)
        if problem:
            return _escalate(
                subject,
                f"{subject.code} is written on {m.day.isoformat()} {m.shift.lower()}, but {problem}",
                subject.code,
            )
        booking, why = res.reserve(m.day, m.shift)
        if booking is None:
            return _escalate(
                subject,
                f"{subject.code} is written on {m.day.isoformat()} {m.shift.lower()}, but {why}",
                subject.code,
            )
        return _decide(subject, CONCURRENT, RULE_CONCURRENT, slot, booking, subject.code)

    # Rule 2: gap day. First valid day in the window, morning before afternoon.
    failures: list[str] = []
    own = _student_window(papers, window)
    for day in own:
        taken = [p for p in papers if p.day == day]
        if policy.gap_mode == GAP_FULL_DAY and taken:
            continue
        if policy.gap_mode == GAP_FREE_SLOT and len(taken) >= 2:
            continue
        for shift in (MORNING, AFTERNOON):
            if taken and taken[0].shift == shift:
                continue
            hit = _try_slot(subject, day, shift, papers, slot_start, policy, res, failures)
            if hit:
                paper, booking = hit
                return _decide(subject, GAP_DAY, RULE_GAP_DAY, paper, booking, None)

    # Rule 3: same day, other slot, on a day that already has exactly one paper.
    for day in own:
        taken = [p for p in papers if p.day == day]
        if len(taken) != 1:
            continue
        for shift in (MORNING, AFTERNOON):
            if shift == taken[0].shift:
                continue
            hit = _try_slot(subject, day, shift, papers, slot_start, policy, res, failures)
            if hit:
                paper, booking = hit
                return _decide(subject, SAME_DAY, RULE_SAME_DAY, paper, booking, None)

    # Rule 4: escalate with the reasons.
    if not own:
        detail = "the student has no regular papers and the cycle has no usable day"
    elif not failures:
        detail = "no day in the student's exam window is free"
    else:
        detail = "; ".join(failures[-3:])
    return _escalate(
        subject,
        f"{subject.code} has no gap day and no same-day slot: {detail}",
    )


def schedule(
    subjects: Iterable[Subject],
    regular: dict[str, list[Paper]],
    own_papers: dict[str, list[Paper]],
    window: list[date],
    slot_start: dict[str, int],
    policy: Policy,
    res: Resources,
) -> ScheduleResult:
    """Place every backlog. Subjects are processed in (usn, code) order so the result is deterministic.
    A repeated (usn, code) is reported in ``duplicates`` and placed only once."""
    seen: set[tuple[str, str]] = set()
    duplicates: list[tuple[str, str]] = []
    decisions: list[Decision] = []
    papers_by_student: dict[str, list[Paper]] = {u: list(p) for u, p in own_papers.items()}
    ordered = sorted(subjects, key=lambda s: (s.usn, s.code))
    for subject in ordered:
        key = (subject.usn, subject.code)
        if key in seen:
            duplicates.append(key)
            continue
        seen.add(key)
        papers = papers_by_student.setdefault(subject.usn, [])
        decision = place_subject(subject, papers, regular, window, slot_start, policy, res)
        decisions.append(decision)
        if decision.status != ESCALATED and decision.day is not None and decision.shift is not None:
            papers.append(Paper(subject.code, decision.day, decision.shift, decision.start or 0, decision.end or 0))
    return ScheduleResult(decisions, duplicates)
