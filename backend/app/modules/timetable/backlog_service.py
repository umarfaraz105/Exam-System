"""Backlog ESA scheduling service: loads one exam cycle, runs the pure scheduler, stores the batch.

One cycle is (academic year, term). Generating a schedule writes one ``BacklogBatch`` and one ``BacklogSchedule``
row per backlog (student, subject). A cycle has at most one ACTIVE batch. Generating again needs ``replace=True``,
which marks the old batch SUPERSEDED. Batches of other cycles are never read or changed by a generation.
"""

from __future__ import annotations

from datetime import time, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.rules_store import load_rules
from app.models import (
    BacklogBatch,
    BacklogSchedule,
    Building,
    Course,
    DutyAssignment,
    Exam,
    ExamSession,
    FacultyLeave,
    Role,
    Room,
    RoomAvailability,
    Student,
    User,
)
from app.modules.audit import service as audit
from app.modules.timetable import backlog as bl
from app.modules.timetable import service as tt
from app.modules.timetable import terms
from app.modules.timetable.params import course_params

ACTIVE = "ACTIVE"
SUPERSEDED = "SUPERSEDED"
RULE_LABELS = {
    1: "Concurrent with the regular paper",
    2: "Gap day",
    3: "Same day, other slot",
    4: "Escalated",
}
DEFAULT_SLOT_START = {bl.MORNING: 9 * 60 + 30, bl.AFTERNOON: 14 * 60}  # used only if no ExamSession row exists


def _minutes(t: time | None) -> int | None:
    return None if t is None else t.hour * 60 + t.minute


def _clock(minutes: int | None) -> time | None:
    return None if minutes is None else time(minutes // 60, minutes % 60)


def _term_scopes(term: str) -> list[str]:
    return [str(s) for s in range(1, 9) if terms.term_of(s) == term]


def _shift_value(shift: Any) -> str:
    return shift.value if hasattr(shift, "value") else str(shift)


def policy_from_rules(cfg: dict[str, str]) -> bl.Policy:
    mode = cfg.get("backlog.gap_mode", "FULL_DAY").strip().upper()
    if mode not in bl.GAP_MODES:
        raise tt.ConflictError(f"backlog.gap_mode must be FULL_DAY or FREE_SLOT, not '{mode}'")
    minutes = int(cfg.get("backlog.min_break_minutes", "90"))
    if minutes < 0:
        raise tt.ConflictError("backlog.min_break_minutes cannot be negative")
    return bl.Policy(min_break_min=minutes, gap_mode=mode)


def _regular_papers(exams: list[Exam]) -> dict[str, list[bl.Paper]]:
    out: dict[str, list[bl.Paper]] = {}
    for e in exams:
        start = _minutes(e.start_time) or 0
        end = _minutes(e.end_time) if e.end_time else start + round(e.duration_hours * 60)
        out.setdefault(e.course_code, []).append(
            bl.Paper(e.course_code, e.date, _shift_value(e.shift), start, end or start)
        )
    return out


def _halls(session: Session, inst: int, keys: list[tuple[Any, str]]) -> dict[tuple[Any, str], list[bl.Hall]]:
    rooms = list(
        session.scalars(select(Room).where(Room.institution_id == inst).order_by(Room.room_no, Room.id))
    )
    buildings = {
        b.id: b.name for b in session.scalars(select(Building).where(Building.institution_id == inst))
    }
    dates = sorted({d for d, _ in keys})
    avail = {
        (a.room_id, a.exam_date, _shift_value(a.shift)): a
        for a in session.scalars(
            select(RoomAvailability).where(
                RoomAvailability.institution_id == inst, RoomAvailability.exam_date.in_(dates)
            )
        )
    }
    halls: dict[tuple[Any, str], list[bl.Hall]] = {}
    for key in keys:
        day, shift = key
        bucket: list[bl.Hall] = []
        for room in rooms:
            a = avail.get((room.id, day, shift))
            if a is not None and not a.available:
                continue
            if a is not None and a.usable_capacity is not None:
                seats = a.usable_capacity
            elif room.usable_capacity is not None:
                seats = room.usable_capacity
            else:
                seats = room.capacity
            if seats > 0:
                label = f"{buildings.get(room.building_id, 'Building')} {room.room_no}"
                bucket.append(bl.Hall(room.id, label, seats))
        halls[key] = bucket
    return halls


def _invigilators(
    session: Session, inst: int, keys: list[tuple[Any, str]], first: Any, last: Any
) -> dict[tuple[Any, str], list[tuple[int, str]]]:
    faculty = list(
        session.scalars(
            select(User)
            .where(User.institution_id == inst, User.role == Role.FACULTY, User.is_active.is_(True))
            .order_by(User.name, User.id)
        )
    )
    busy = {
        (fid, d, _shift_value(sh))
        for fid, d, sh in session.execute(
            select(DutyAssignment.faculty_id, DutyAssignment.exam_date, DutyAssignment.shift).where(
                DutyAssignment.institution_id == inst,
                DutyAssignment.exam_date >= first,
                DutyAssignment.exam_date <= last,
            )
        )
    }
    leave_days: set[tuple[int, Any]] = set()
    for lv in session.scalars(
        select(FacultyLeave).where(
            FacultyLeave.institution_id == inst,
            FacultyLeave.status == "APPROVED",
            FacultyLeave.start_date <= last,
            FacultyLeave.end_date >= first,
        )
    ):
        d = lv.start_date
        while d <= lv.end_date:
            leave_days.add((lv.faculty_id, d))
            d += timedelta(days=1)
    out: dict[tuple[Any, str], list[tuple[int, str]]] = {}
    for key in keys:
        day, shift = key
        out[key] = [
            (u.id, u.name)
            for u in faculty
            if (u.id, day, shift) not in busy and (u.id, day) not in leave_days
        ]
    return out


def generate(
    session: Session, user: User, academic_year: str, term: str, replace: bool = False
) -> dict[str, Any]:
    """Schedule every approved backlog of one cycle. Raises tt.ConflictError (HTTP 409) when the cycle is not
    ready, an active schedule exists and replace is False, or the rules are invalid. Nothing is written then."""
    from app.modules.cycle import service as cycle_service  # local: keeps the import graph acyclic

    inst = user.institution_id
    term = term.strip().upper()
    if term not in (terms.ODD, terms.EVEN):
        raise tt.ConflictError("term must be ODD or EVEN")
    try:
        cycle_service.verify_cycle_open(session, inst, academic_year, term)
    except cycle_service.ConflictError as exc:
        raise tt.ConflictError(str(exc)) from exc

    active = session.scalar(
        select(BacklogBatch).where(
            BacklogBatch.institution_id == inst,
            BacklogBatch.academic_year == academic_year,
            BacklogBatch.term == term,
            BacklogBatch.status == ACTIVE,
        )
    )
    if active is not None and not replace:
        raise tt.ConflictError(
            f"A backlog schedule already exists for {academic_year} {term}. Generate with replace=true to "
            "supersede it; the earlier schedule is kept as history.",
            {"batch_id": active.id},
        )

    cfg = load_rules(session, inst)
    policy = policy_from_rules(cfg)

    exams = list(
        session.scalars(
            select(Exam).where(
                Exam.institution_id == inst,
                Exam.academic_year == academic_year,
                Exam.scope.in_(_term_scopes(term)),
                Exam.status == "PUBLISHED",
            )
        )
    )
    if not exams:
        raise tt.ConflictError(
            "Publish the regular timetable for this cycle first; there are no published papers to schedule against."
        )
    regular = _regular_papers(exams)
    first = min(e.date for e in exams)
    last = max(e.date for e in exams)
    window = tt.allowed_dates(cfg, first, last, tt.load_holidays(session, inst))
    if not window:
        raise tt.ConflictError("The regular timetable window has no usable days (holidays or blocked weekdays).")

    slot_start = dict(DEFAULT_SLOT_START)
    for sess in session.scalars(select(ExamSession).where(ExamSession.institution_id == inst)):
        start_min = _minutes(sess.start_time)
        if start_min is not None:
            slot_start[_shift_value(sess.shift)] = start_min

    students = {s.usn: s for s in session.scalars(select(Student).where(Student.institution_id == inst))}
    courses = {c.course_code: c for c in session.scalars(select(Course).where(Course.institution_id == inst))}
    regs = tt.load_term_regs(session, inst, academic_year)

    own: dict[str, list[bl.Paper]] = {}
    subjects: list[bl.Subject] = []
    regular_students: dict[str, set[str]] = {}
    for r in regs:
        if terms.term_of(r.semester) != term:
            continue
        st = students.get(r.usn)
        if st is None:
            continue
        if r.reg_type == terms.REGULAR:
            regular_students.setdefault(r.course_code, set()).add(r.usn)
            if r.semester == st.semester and r.course_code in regular:
                own.setdefault(r.usn, []).extend(regular[r.course_code])
        elif r.reg_type in terms.BACKLOG_TYPES:
            course = courses.get(r.course_code)
            duration = 180
            name = r.course_code
            if course is not None:
                name = course.name
                hours, _marks, _src = course_params(course.credits, course.is_design, course.marks, cfg)
                duration = round(hours * 60)
            subjects.append(bl.Subject(r.usn, r.course_code, name, duration, st.semester))

    keys = [(d, sh) for d in window for sh in (bl.MORNING, bl.AFTERNOON)]
    halls = _halls(session, inst, keys)
    # Regular students already take seats in their slot; backlog students only get what is left.
    load: dict[tuple[Any, str], int] = {}
    for e in exams:
        k = (e.date, _shift_value(e.shift))
        load[k] = load.get(k, 0) + len(regular_students.get(e.course_code, ()))
    budget = {
        k: max(0, sum(h.seats_left for h in halls.get(k, [])) - load.get(k, 0)) for k in keys
    }
    res = bl.Resources(
        halls=halls,
        invigilators=_invigilators(session, inst, keys, window[0], window[-1]),
        budget=budget,
    )
    result = bl.schedule(subjects, regular, own, window, slot_start, policy, res)

    counts = {status: 0 for status in bl.STATUSES}
    for dec in result.decisions:
        counts[dec.status] += 1

    batch = BacklogBatch(
        institution_id=inst,
        academic_year=academic_year,
        term=term,
        status=ACTIVE,
        created_by=user.id,
        summary={
            "counts": counts,
            "total": len(result.decisions),
            "duplicates": [{"usn": u, "course_code": c} for u, c in result.duplicates],
            "window": [first.isoformat(), last.isoformat()],
            "window_days": len(window),
        },
        policy={"min_break_minutes": policy.min_break_min, "gap_mode": policy.gap_mode},
    )
    if active is not None:
        active.status = SUPERSEDED
    session.add(batch)
    session.flush()
    for dec in result.decisions:
        booking = dec.booking
        session.add(
            BacklogSchedule(
                institution_id=inst,
                batch_id=batch.id,
                academic_year=academic_year,
                term=term,
                usn=dec.usn,
                course_code=dec.code,
                subject_name=dec.name,
                regular_semester=dec.regular_semester,
                status=dec.status,
                rule_used=dec.rule,
                matched_code=dec.matched_code,
                exam_date=dec.day,
                shift=dec.shift,
                start_time=_clock(dec.start),
                end_time=_clock(dec.end),
                room_id=booking.room_id if booking else None,
                room_label=booking.room_label if booking else None,
                invigilator_id=booking.invigilator_id if booking else None,
                escalation_reason=dec.reason,
            )
        )
    audit.record(
        session,
        user,
        "backlog.generate",
        f"backlog_batch:{batch.id}",
        {"superseded_batch_id": active.id if active else None},
        {"academic_year": academic_year, "term": term, "counts": counts, "total": len(result.decisions)},
    )
    session.commit()
    return {
        "batch_id": batch.id,
        "academic_year": academic_year,
        "term": term,
        "counts": counts,
        "total": len(result.decisions),
        "duplicates": len(result.duplicates),
        "superseded_batch_id": active.id if active else None,
    }


def batch_view(session: Session, inst: int, batch: BacklogBatch) -> dict[str, Any]:
    """One batch with every row, for the admin page. Every field the admin needs, joined from its tables."""
    rows = session.execute(
        select(BacklogSchedule, Student, Room, User)
        .join(Student, Student.usn == BacklogSchedule.usn)
        .outerjoin(Room, Room.id == BacklogSchedule.room_id)
        .outerjoin(User, User.id == BacklogSchedule.invigilator_id)
        .where(BacklogSchedule.batch_id == batch.id, BacklogSchedule.institution_id == inst)
        .order_by(BacklogSchedule.usn, BacklogSchedule.course_code)
    ).all()
    out_rows = []
    for row, student, _room, inv in rows:
        out_rows.append(
            {
                "usn": row.usn,
                "srn": student.srn,
                "name": student.name,
                "regular_semester": row.regular_semester,
                "course_code": row.course_code,
                "subject_name": row.subject_name,
                "status": row.status,
                "rule_used": row.rule_used,
                "rule_label": RULE_LABELS.get(row.rule_used, ""),
                "matched_code": row.matched_code,
                "exam_date": row.exam_date.isoformat() if row.exam_date else None,
                "shift": row.shift,
                "start_time": row.start_time.strftime("%H:%M") if row.start_time else None,
                "end_time": row.end_time.strftime("%H:%M") if row.end_time else None,
                "room": row.room_label,
                "invigilator": inv.name if inv else None,
                "escalation_reason": row.escalation_reason,
            }
        )
    return {
        "batch_id": batch.id,
        "academic_year": batch.academic_year,
        "term": batch.term,
        "status": batch.status,
        "created_at": batch.created_at.isoformat() if batch.created_at else None,
        "summary": batch.summary or {},
        "policy": batch.policy or {},
        "rows": out_rows,
    }


def current_batch(session: Session, inst: int, academic_year: str, term: str) -> BacklogBatch | None:
    return session.scalar(
        select(BacklogBatch).where(
            BacklogBatch.institution_id == inst,
            BacklogBatch.academic_year == academic_year,
            BacklogBatch.term == term.upper(),
            BacklogBatch.status == ACTIVE,
        )
    )


def history(session: Session, inst: int, academic_year: str) -> list[dict[str, Any]]:
    """Every batch of one academic year (both terms, active and superseded), newest first."""
    batches = session.scalars(
        select(BacklogBatch)
        .where(BacklogBatch.institution_id == inst, BacklogBatch.academic_year == academic_year)
        .order_by(BacklogBatch.id.desc())
    )
    return [
        {
            "batch_id": b.id,
            "term": b.term,
            "status": b.status,
            "created_at": b.created_at.isoformat() if b.created_at else None,
            "counts": (b.summary or {}).get("counts", {}),
            "total": (b.summary or {}).get("total", 0),
        }
        for b in batches
    ]
