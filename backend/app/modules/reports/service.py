"""Exports (Engine 4, first slice): timetable, seating, duty roster, faculty workload, attendance sheets, hall tickets.

Every export reads only committed data: the published timetable (`exam`), the confirmed seating plan's blocks and seats,
and the published duty roster (`duty_assignment`). CSVs stream from one query each; PDFs are drawn by the ReportLab
renderer in `app.core.pdf` (report names: timetable, duty_roster, seating, attendance, hall_ticket).

Size guard: the synchronous year-wide seating PDF is limited to `SEATING_PDF_MAX_BLOCKS`; larger plans use the
per-session background job on the Seating screen (`POST /seating/plans/{id}/pdf/...`).
"""

import csv
import io
import zipfile
from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.pdf import get_renderer
from app.models import (
    Block,
    Building,
    Course,
    CourseAlias,
    CourseRegistration,
    DutyAssignment,
    DutyPlan,
    DutyPlanStatus,
    Exam,
    Institution,
    PlanStatus,
    Room,
    SeatAssignment,
    SeatingPlan,
    Shift,
    Student,
    User,
)
from app.modules.seating.service import student_seats
from app.modules.timetable import terms

SHIFT_CODE = {Shift.MORNING: "FN", Shift.AFTERNOON: "AN"}
DUTY_LABEL = {
    "DCS": "DCS",
    "SQUAD": "Squad",
    "RELIEVER": "Reliever",
    "SUPERVISOR": "Room supervisor",
}
SEATING_PDF_MAX_BLOCKS = 400


class TooLarge(Exception):
    """The synchronous export would be too big; use the background job instead."""


def _institution(session: Session, inst: int) -> str:
    return session.scalar(select(Institution.name).where(Institution.id == inst)) or "Exam Section"


def _csv(header: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return ("\ufeff" + buf.getvalue()).encode()  # BOM so Excel opens UTF-8 correctly


# ---------------------------------------------------------------- timetable


def _semester_of_exam(e: Exam, reg_semesters: dict[str, int]) -> int | None:
    """The semester an exam belongs to: the draft scope when the timetable was generated per
    semester, else the semester students registered for that course this year."""
    if e.scope:
        try:
            return int(e.scope)
        except ValueError:
            return None
    return reg_semesters.get(e.course_code)


def _registration_semesters(session: Session, inst: int, year: str) -> dict[str, int]:
    """Course code -> the REGULAR semester students registered it under this year (most common)."""
    rows = session.execute(
        select(
            CourseRegistration.course_code, CourseRegistration.semester, func.count()
        )
        .where(
            CourseRegistration.institution_id == inst,
            CourseRegistration.academic_year == year,
            CourseRegistration.status == "APPROVED",
            CourseRegistration.registration_type == "REGULAR",
        )
        .group_by(CourseRegistration.course_code, CourseRegistration.semester)
    ).all()
    best: dict[str, tuple[int, int]] = {}
    for code, sem, n in rows:
        if sem >= 1 and (code not in best or n > best[code][1]):
            best[code] = (int(sem), int(n))
    return {c: s for c, (s, _) in best.items()}


def timetable_rows(session: Session, inst: int, year: str) -> list[dict[str, Any]]:
    counts = dict(
        session.execute(
            select(CourseRegistration.course_code, func.count())
            .where(
                CourseRegistration.institution_id == inst,
                CourseRegistration.academic_year == year,
                CourseRegistration.status == "APPROVED",
            )
            .group_by(CourseRegistration.course_code)
        ).all()
    )
    reg_semesters = _registration_semesters(session, inst, year)
    q = (
        select(Exam, Course.name, Course.department)
        .join(Course, Course.course_code == Exam.course_code)
        .where(Exam.institution_id == inst, Exam.academic_year == year)
        .order_by(Exam.date, Exam.shift, Exam.course_code)
    )
    return [
        {
            "date": e.date.isoformat(),
            "session": SHIFT_CODE[e.shift],
            "start_time": e.start_time.strftime("%H:%M"),
            "end_time": e.end_time.strftime("%H:%M") if e.end_time else "",
            "course_code": e.course_code,
            "name": name,
            "department": dept,
            "duration_minutes": round(e.duration_hours * 60),
            "max_marks": e.max_marks,
            "students": counts.get(e.course_code, 0),
            "semester": _semester_of_exam(e, reg_semesters),
        }
        for e, name, dept in session.execute(q)
    ]


YEAR_LABELS = {
    1: "First year (semesters 1-2)",
    2: "First year (semesters 1-2)",
    3: "Second year (semesters 3-4)",
    4: "Second year (semesters 3-4)",
    5: "Third year (semesters 5-6)",
    6: "Third year (semesters 5-6)",
    7: "Fourth year (semesters 7-8)",
    8: "Fourth year (semesters 7-8)",
}


def _ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def timetable_sections(
    rows: list[dict[str, Any]], group_by: str = "semester"
) -> list[dict[str, Any]]:
    """Group timetable rows into PDF sections. ``semester`` -> one section per semester;
    ``year`` -> semesters 1-2, 3-4, 5-6, 7-8 share a section. Rows without a semester
    (e.g. backlog papers of students from several batches) go to a shared section."""
    buckets: dict[int, list[dict[str, Any]]] = {}
    unassigned: list[dict[str, Any]] = []
    for r in rows:
        sem = r.get("semester")
        if isinstance(sem, int) and 1 <= sem <= 8:
            buckets.setdefault(sem, []).append(r)
        else:
            unassigned.append(r)
    sections: list[dict[str, Any]] = []
    if group_by == "year":
        grouped: dict[int, list[dict[str, Any]]] = {}
        for sem in sorted(buckets):
            grouped.setdefault(2 * ((sem - 1) // 2) + 1, []).extend(buckets[sem])
        for base in sorted(grouped):
            sections.append(
                {"label": YEAR_LABELS[base], "rows": grouped[base]}
            )
    else:
        for sem in sorted(buckets):
            sections.append(
                {"label": f"{_ordinal(sem)} semester", "rows": buckets[sem]}
            )
    if unassigned:
        sections.append(
            {"label": "Other exams (cross-semester papers)", "rows": unassigned}
        )
    return sections


def timetable_csv(session: Session, inst: int, year: str) -> bytes:
    rows = timetable_rows(session, inst, year)
    keys = [
        "date",
        "session",
        "start_time",
        "end_time",
        "course_code",
        "name",
        "department",
        "semester",
        "duration_minutes",
        "max_marks",
        "students",
    ]
    return _csv(keys, [[r[k] for k in keys] for r in rows])


def timetable_pdf(session: Session, inst: int, year: str, group_by: str = "semester") -> bytes:
    rows = timetable_rows(session, inst, year)
    return get_renderer().render(
        "timetable",
        {
            "institution": _institution(session, inst),
            "academic_year": year,
            "rows": rows,
            "group_by": group_by,
            "sections": timetable_sections(rows, group_by),
        },
    )


# ---------------------------------------------------------------- duty roster + workload


def _published_duty_plan(session: Session, inst: int, year: str) -> DutyPlan | None:
    return session.scalar(
        select(DutyPlan)
        .where(
            DutyPlan.institution_id == inst,
            DutyPlan.academic_year == year,
            DutyPlan.status == DutyPlanStatus.PUBLISHED,
        )
        .order_by(DutyPlan.id.desc())
        .limit(1)
    )


def duty_rows(session: Session, inst: int, year: str) -> list[dict[str, Any]]:
    plan = _published_duty_plan(session, inst, year)
    if plan is None:
        return []
    order = {"DCS": 0, "SQUAD": 1, "RELIEVER": 2, "SUPERVISOR": 3}
    q = (
        select(
            DutyAssignment, User.name, User.department, Block.block_no, Room.room_no, Building.name
        )
        .join(User, User.id == DutyAssignment.faculty_id)
        .outerjoin(Block, Block.id == DutyAssignment.block_id)
        .outerjoin(Room, Room.id == Block.room_id)
        .outerjoin(Building, Building.id == Room.building_id)
        .where(DutyAssignment.plan_id == plan.id)
    )
    out = []
    for d, name, dept, bno, rno, bname in session.execute(q):
        where = f"Block {bno} · {bname} {rno}" if bno is not None else (d.scope or "All blocks")
        out.append(
            {
                "date": d.exam_date.isoformat(),
                "session": SHIFT_CODE[d.shift],
                "duty_type": d.duty_type.value,
                "duty_label": DUTY_LABEL[d.duty_type.value],
                "faculty_id": d.faculty_id,
                "name": name,
                "department": dept,
                "block_no": bno,
                "room_no": rno,
                "building": bname,
                "scope": d.scope,
                "where": where,
            }
        )
    out.sort(
        key=lambda r: (
            r["date"],
            r["session"],
            order[str(r["duty_type"])],
            r["block_no"] or 0,
            r["name"],
        )
    )
    return out


def duty_csv(session: Session, inst: int, year: str) -> bytes:
    rows = duty_rows(session, inst, year)
    keys = [
        "date",
        "session",
        "duty_type",
        "name",
        "department",
        "block_no",
        "building",
        "room_no",
        "scope",
    ]
    return _csv(keys, [[r[k] if r[k] is not None else "" for k in keys] for r in rows])


def duty_pdf(session: Session, inst: int, year: str) -> bytes:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in duty_rows(session, inst, year):
        groups[(r["date"], r["session"])].append(r)
    sessions = [{"date": d, "session": s, "rows": rows} for (d, s), rows in sorted(groups.items())]
    return get_renderer().render(
        "duty_roster",
        {"institution": _institution(session, inst), "academic_year": year, "sessions": sessions},
    )


def workload_csv(session: Session, inst: int, year: str) -> bytes:
    per: dict[int, dict[str, Any]] = {}
    for r in duty_rows(session, inst, year):
        p = per.setdefault(
            r["faculty_id"],
            {
                "name": r["name"],
                "department": r["department"] or "",
                "DCS": 0,
                "SQUAD": 0,
                "RELIEVER": 0,
                "SUPERVISOR": 0,
            },
        )
        p[r["duty_type"]] += 1
    rows = sorted(per.values(), key=lambda p: p["name"])
    return _csv(
        ["name", "department", "total", "DCS", "SQUAD", "RELIEVER", "SUPERVISOR"],
        [
            [
                p["name"],
                p["department"],
                p["DCS"] + p["SQUAD"] + p["RELIEVER"] + p["SUPERVISOR"],
                p["DCS"],
                p["SQUAD"],
                p["RELIEVER"],
                p["SUPERVISOR"],
            ]
            for p in rows
        ],
    )


# ---------------------------------------------------------------- seating, attendance, hall tickets


def confirmed_plan(session: Session, inst: int, year: str) -> SeatingPlan | None:
    return session.scalar(
        select(SeatingPlan)
        .where(
            SeatingPlan.institution_id == inst,
            SeatingPlan.academic_year == year,
            SeatingPlan.status == PlanStatus.CONFIRMED,
        )
        .order_by(SeatingPlan.id.desc())
        .limit(1)
    )


def _blocks(session: Session, inst: int, block_ids: list[int]) -> list[dict[str, Any]]:
    """Blocks with room data and their seated students (USN, name, course, row, col), in block order."""
    if not block_ids:
        return []
    meta = session.execute(
        select(Block, Room, Building.name)
        .join(Room, Room.id == Block.room_id)
        .join(Building, Building.id == Room.building_id)
        .where(Block.id.in_(block_ids), Block.institution_id == inst)
        .order_by(Block.exam_date, Block.shift, Block.block_no)
    ).all()
    seats: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for bid, usn, course, r, c, name, srn in session.execute(
        select(
            SeatAssignment.block_id,
            SeatAssignment.usn,
            SeatAssignment.course_code,
            SeatAssignment.row,
            SeatAssignment.col,
            Student.name,
            Student.srn,
        )
        .join(Student, Student.usn == SeatAssignment.usn)
        .where(SeatAssignment.block_id.in_(block_ids))
        .order_by(SeatAssignment.row, SeatAssignment.col)
    ):
        seats[bid].append(
            {"display_id": srn or usn, "course": course, "row": r, "col": c, "name": name}
        )
    out = []
    for b, room, bname in meta:
        grid: list[list[dict[str, Any] | None]] = [[None] * room.columns for _ in range(room.rows)]
        for s in seats[b.id]:
            if 1 <= s["row"] <= room.rows and 1 <= s["col"] <= room.columns:
                grid[s["row"] - 1][s["col"] - 1] = s
        out.append(
            {
                "id": b.id,
                "block_no": b.block_no,
                "date": b.exam_date.isoformat(),
                "session": SHIFT_CODE[b.shift],
                "room_no": room.room_no,
                "building": bname,
                "count": len(seats[b.id]),
                "courses": sorted({s["course"] for s in seats[b.id]}),
                "students": seats[b.id],
                "grid": grid,
            }
        )
    return out


def plan_block_ids(session: Session, inst: int, year: str) -> list[int]:
    plan = confirmed_plan(session, inst, year)
    if plan is None:
        return []
    return list(
        session.scalars(
            select(Block.id).where(Block.plan_id == plan.id, Block.institution_id == inst)
        )
    )


def seating_csv(session: Session, inst: int, year: str) -> bytes:
    rows = []
    for b in _blocks(session, inst, plan_block_ids(session, inst, year)):
        for s in b["students"]:
            rows.append(
                [
                    b["date"],
                    b["session"],
                    b["block_no"],
                    b["building"],
                    b["room_no"],
                    s["row"],
                    s["col"],
                    s["display_id"],
                    s["name"],
                    s["course"],
                ]
            )
    return _csv(
        [
            "date",
            "session",
            "block_no",
            "building",
            "room_no",
            "row",
            "seat",
            "srn",
            "name",
            "course_code",
        ],
        rows,
    )


def seating_pdf(session: Session, inst: int, year: str) -> bytes:
    ids = plan_block_ids(session, inst, year)
    if len(ids) > SEATING_PDF_MAX_BLOCKS:
        raise TooLarge(f"{len(ids)} blocks: use the per-session chart export on the Seating screen")
    return get_renderer().render(
        "seating",
        {
            "institution": _institution(session, inst),
            "page_size": "A4 landscape",
            "blocks": _blocks(session, inst, ids),
        },
    )


def session_block_ids(session: Session, inst: int, day: Any, shift: Shift) -> list[int]:
    return list(
        session.scalars(
            select(Block.id).where(
                Block.institution_id == inst, Block.exam_date == day, Block.shift == shift
            )
        )
    )


def attendance_pdf(session: Session, inst: int, block_ids: list[int]) -> bytes:
    return get_renderer().render(
        "attendance",
        {"institution": _institution(session, inst), "blocks": _blocks(session, inst, block_ids)},
    )


def hall_tickets_pdf(session: Session, inst: int, usns: list[str], year: str) -> bytes:
    students = {s.usn: s for s in session.scalars(select(Student).where(Student.usn.in_(usns)))}
    aliases = [
        terms.Alias(a.old_code, a.new_code, a.effective_from_year)
        for a in session.scalars(select(CourseAlias).where(CourseAlias.institution_id == inst))
    ]
    start_year = int(year[:4])
    tickets = []
    for usn in sorted(usns):
        st = students.get(usn)
        seats = student_seats(session, inst, usn)
        if st is None or not seats:
            continue
        # Phase 12B: "formerly CS201" on the hall ticket (ADR 0018)
        for seat in seats:
            seat["formerly"] = (
                terms.formerly_codes(seat["course_code"], start_year, aliases) if aliases else []
            )
        tickets.append(
            {
                "display_id": st.srn or st.usn,
                "name": st.name,
                "department": st.department,
                "seats": seats,
            }
        )
    return get_renderer().render(
        "hall_ticket",
        {"institution": _institution(session, inst), "academic_year": year, "tickets": tickets},
    )


def has_seats(session: Session, inst: int, usn: str) -> bool:
    return bool(student_seats(session, inst, usn))


def block_usns(session: Session, block_id: int) -> list[str]:
    return list(
        session.scalars(select(SeatAssignment.usn).where(SeatAssignment.block_id == block_id))
    )


# ---------------------------------------------------------------- bundle


def bundle_zip(session: Session, inst: int, year: str) -> bytes:
    """Every deliverable of the year in one zip. PDFs that cannot be built are listed in README.txt instead."""
    buf = io.BytesIO()
    notes = [f"Exam deliverables for {year}", ""]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("timetable.csv", timetable_csv(session, inst, year))
        z.writestr("timetable.pdf", timetable_pdf(session, inst, year))
        z.writestr("seating.csv", seating_csv(session, inst, year))
        try:
            z.writestr("seating.pdf", seating_pdf(session, inst, year))
        except TooLarge as exc:
            notes.append(f"seating.pdf skipped: {exc}")
        z.writestr("duty-roster.csv", duty_csv(session, inst, year))
        z.writestr("duty-roster.pdf", duty_pdf(session, inst, year))
        z.writestr("faculty-workload.csv", workload_csv(session, inst, year))
        z.writestr("exchange-history.csv", exchange_csv(session, inst, year))
        z.writestr("rule-violations.csv", violations_csv(session, inst, year))
        z.writestr("README.txt", "\n".join(notes) + "\n")
    return buf.getvalue()


# ---------------------------------------------------------------- Phase 9 reports: exchanges, rule violations, audit trail


def exchange_history(session: Session, inst: int, year: str) -> list[dict[str, Any]]:
    """Every duty exchange whose duty falls in the year's exam window, with the outcome and who decided."""
    from app.models import DutyExchange  # local: keeps the module's import list focused

    names = dict(session.execute(select(User.id, User.name)).all())
    # an academic year spans two calendar years, so match duties by the year's exam window, not the label
    lo, hi = session.execute(
        select(func.min(Exam.date), func.max(Exam.date)).where(
            Exam.institution_id == inst, Exam.academic_year == year
        )
    ).one()
    out = []
    for x in session.scalars(
        select(DutyExchange).where(DutyExchange.institution_id == inst).order_by(DutyExchange.id)
    ):
        if lo is not None and x.duty_date is not None and not (lo <= x.duty_date <= hi):
            continue
        out.append(
            {
                "id": x.id,
                "status": x.status.value,
                "duty_date": x.duty_date.isoformat() if x.duty_date else "",
                "session": SHIFT_CODE.get(Shift(x.duty_shift)) if x.duty_shift else "",
                "duty_type": x.duty_type or "",
                "duty_label": x.duty_label or "",
                "requester": names.get(x.requester_id, ""),
                "peer": names.get(x.peer_id, ""),
                "reason": x.reason or "",
                "requested_at": x.created_at.isoformat() if x.created_at else "",
                "peer_responded_at": x.peer_responded_at.isoformat() if x.peer_responded_at else "",
                "decided_at": x.decided_at.isoformat() if x.decided_at else "",
                "decided_by": names.get(x.decided_by, "") if x.decided_by else "",
                "decision_note": x.decision_note or "",
            }
        )
    return out


def exchange_csv(session: Session, inst: int, year: str) -> bytes:
    keys = [
        "id",
        "status",
        "duty_date",
        "session",
        "duty_type",
        "duty_label",
        "requester",
        "peer",
        "reason",
        "requested_at",
        "peer_responded_at",
        "decided_at",
        "decided_by",
        "decision_note",
    ]
    return _csv(keys, [[r[k] for k in keys] for r in exchange_history(session, inst, year)])


def violations(session: Session, inst: int, year: str) -> dict[str, Any]:
    """Timetable rules applied to the published exams: every blocking and warning violation, with the rule name."""
    from app.modules.timetable.service import (
        validate_entries,  # local: timetable depends on reports indirectly
    )

    entries = [
        {"course_code": e.course_code, "date": e.date.isoformat(), "shift": e.shift.value}
        for e in session.scalars(
            select(Exam).where(Exam.institution_id == inst, Exam.academic_year == year)
        )
    ]
    if not entries:
        return {"ok": True, "violations": [], "checked": 0}
    rep = validate_entries(session, inst, year, entries)
    return {"ok": rep["ok"], "violations": rep["violations"], "checked": len(entries)}


def violations_csv(session: Session, inst: int, year: str) -> bytes:
    rep = violations(session, inst, year)
    rows = [
        [v.get("severity", ""), v.get("rule", ""), v.get("course_code", ""), v.get("message", "")]
        for v in rep["violations"]
    ]
    return _csv(["severity", "rule", "course_code", "message"], rows)


def audit_csv(
    session: Session, inst: int, since: str | None, until: str | None, action_prefix: str | None
) -> bytes:
    """Full audit trail (who, what, when, before/after), optionally filtered by date range and action prefix."""
    from app.models import AuditLog  # local

    q = (
        select(AuditLog, User.name)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(AuditLog.institution_id == inst)
    )
    if since:
        q = q.where(AuditLog.timestamp >= since)
    if until:
        q = q.where(AuditLog.timestamp < until)
    if action_prefix:
        q = q.where(AuditLog.action.startswith(action_prefix))
    rows = []
    for a, actor in session.execute(q.order_by(AuditLog.id)):
        rows.append(
            [
                a.id,
                a.timestamp.isoformat() if a.timestamp else "",
                actor or ("system" if a.actor_id is None else f"user {a.actor_id}"),
                a.action,
                a.entity,
                _json(a.before),
                _json(a.after),
            ]
        )
    return _csv(["id", "timestamp", "actor", "action", "entity", "before", "after"], rows)


def _json(v: Any) -> str:
    import json

    return "" if v is None else json.dumps(v, default=str, sort_keys=True)
