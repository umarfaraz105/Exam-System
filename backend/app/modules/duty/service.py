"""Duty service: plan job (preview + fairness), publish / clear, leave, staleness, faculty view."""

import hashlib
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, insert, select
from sqlalchemy.orm import Session

from app.core.cache import invalidate_prefix
from app.core.rules_store import load_rules
from app.core.timefmt import fmt_time, session_label
from app.models import (
    Block,
    Building,
    DutyAssignment,
    DutyPlan,
    DutyPlanStatus,
    DutyType,
    Exam,
    FacultyLeave,
    Role,
    Room,
    SeatingPlan,
    Shift,
    User,
)
from app.modules.audit import service as audit
from app.modules.duty import engine as E
from app.modules.duty import rules as R
from app.modules.seating import service as seating

SHIFT_CODE = {"MORNING": "FN", "AFTERNOON": "AN"}


class ConflictError(Exception):
    pass


def duty_config(cfg: dict[str, str]) -> E.DutyConfig:
    """DutyConfig from RuleConfig values (all editable by the admin)."""
    return E.DutyConfig(
        blocks_per_reliever=int(cfg["duty.blocks_per_reliever"]),
        reliever_rounding=cfg["duty.reliever_rounding"],
        squad_size=int(cfg["duty.squad_size"]),
        dcs_count=int(cfg["duty.dcs_count"]),
        senior_min_years=int(cfg["duty.senior_min_years"]),
        mode=cfg["duty.allocation_mode"],
        fairness_slack=int(cfg["duty.fairness_slack"]),
        fairness_max_spread=int(cfg["duty.fairness_max_spread"]),
        max_per_shift=int(cfg["duty.max_duties_per_shift"]),
    )


def load_faculty(session: Session, inst: int) -> list[E.Faculty]:
    q = (
        select(User)
        .where(User.institution_id == inst, User.role == Role.FACULTY, User.is_active.is_(True))
        .order_by(User.id)
    )
    return [
        E.Faculty(u.id, u.name, u.department, u.years_of_experience, u.is_phd, u.is_hod, u.is_dean)
        for u in session.scalars(q)
    ]


def leave_by_date(session: Session, inst: int, days: set[date]) -> dict[int, set[date]]:
    """faculty_id -> the session dates (within `days`) on which they have APPROVED leave."""
    out: dict[int, set[date]] = defaultdict(set)
    if not days:
        return out
    lo, hi = min(days), max(days)
    for lv in session.scalars(
        select(FacultyLeave).where(
            FacultyLeave.institution_id == inst,
            FacultyLeave.status == "APPROVED",
            FacultyLeave.start_date <= hi,
            FacultyLeave.end_date >= lo,
        )
    ):
        d = max(lv.start_date, lo)
        while d <= min(lv.end_date, hi):
            if d in days:
                out[lv.faculty_id].add(d)
            d += timedelta(days=1)
    return out


def duty_signature(session: Session, inst: int, seating_plan_id: int) -> str:
    """Fingerprint of everything an allocation depends on besides settings: seating plan, leave, faculty data."""
    fac = session.execute(
        select(
            User.id,
            User.years_of_experience,
            User.is_phd,
            User.is_hod,
            User.is_dean,
            User.is_active,
        )
        .where(User.institution_id == inst, User.role == Role.FACULTY)
        .order_by(User.id)
    ).all()
    lv = session.execute(
        select(
            FacultyLeave.faculty_id,
            FacultyLeave.start_date,
            FacultyLeave.end_date,
            FacultyLeave.status,
        )
        .where(FacultyLeave.institution_id == inst)
        .order_by(FacultyLeave.id)
    ).all()
    text = f"S{seating_plan_id}|" + "|".join(map(str, fac)) + "|" + "|".join(map(str, lv))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def basis_plan(session: Session, inst: int, year: str, scope: str = "") -> SeatingPlan:
    """Get or verify the current confirmed seating plan for the given academic year and scope."""
    p = seating.current_plan(session, inst, year, scope)
    if p is None:
        raise ConflictError(
            "No confirmed seating for this academic year and scope; confirm the seating plan first."
        )
    if p.stale:
        raise ConflictError(
            f"The confirmed seating is out of date ({p.stale_reason}); regenerate and confirm seating first."
        )
    return p


def create_plan(session: Session, user: User, year: str, scope: str = "") -> DutyPlan:
    sp = basis_plan(session, user.institution_id, year, scope)
    plan = DutyPlan(
        institution_id=user.institution_id,
        academic_year=year,
        scope=scope,
        created_by=user.id,
        seating_plan_id=sp.id,
    )
    session.add(plan)
    session.flush()
    audit.record(
        session,
        user,
        "duty.plan.create",
        f"duty_plan:{plan.id}",
        None,
        {"academic_year": year, "scope": scope, "seating_plan_id": sp.id},
    )
    session.commit()
    return plan


def _sessions_from_blocks(session: Session, sp: SeatingPlan) -> list[E.SessionInput]:
    rows = session.execute(
        select(Block.id, Block.exam_date, Block.shift, Block.block_no, Room.room_no, Building.name)
        .join(Room, Room.id == Block.room_id)
        .join(Building, Building.id == Room.building_id)
        .where(Block.plan_id == sp.id)
        .order_by(Block.exam_date, Block.shift, Block.block_no)
    ).all()
    grouped: dict[tuple[date, str], list[E.BlockRef]] = defaultdict(list)
    for bid, d, sh, bno, rno, bname in rows:
        grouped[(d, sh.value)].append(E.BlockRef(bid, bno, f"{bname} / {rno}"))
    return [E.SessionInput(d, sh, bl) for (d, sh), bl in grouped.items()]


def run_plan_job(session: Session, plan_id: int) -> DutyPlan:
    """Background job. Idempotent: READY/PUBLISHED plans are returned unchanged; FAILED ones recompute."""
    plan = session.get(DutyPlan, plan_id)
    if plan is None:
        raise ValueError(f"duty plan {plan_id} not found")
    if plan.status in (DutyPlanStatus.READY, DutyPlanStatus.PUBLISHED, DutyPlanStatus.CLEARED):
        return plan
    plan.status, plan.error, plan.progress = DutyPlanStatus.RUNNING, None, 10
    session.commit()
    inst = plan.institution_id
    try:
        sp = session.get(SeatingPlan, plan.seating_plan_id)
        if sp is None:
            raise ConflictError("The seating plan this allocation was based on no longer exists")
        cfg_values = load_rules(session, inst)
        cfg = duty_config(cfg_values)
        sessions = _sessions_from_blocks(session, sp)
        faculty = load_faculty(session, inst)
        if not sessions:
            raise ConflictError("The confirmed seating plan has no blocks")
        if not faculty:
            raise ConflictError("There is no active faculty to allocate")
        leave = leave_by_date(session, inst, {s.date for s in sessions})
        plan.progress = 30
        session.commit()
        alloc = E.allocate(sessions, faculty, leave, cfg)
        plan.progress = 70
        fmap = {f.id: f for f in faculty}
        report = R.run_rules(
            R.DutyContext(
                alloc.rosters,
                {(s.date, s.shift): len(s.blocks) for s in sessions},
                fmap,
                leave,
                cfg,
                alloc.cap,
            ),
            cfg_values,
        )
        fair = E.fairness(faculty, alloc, cfg)
        blocks_of = {(s.date, s.shift): s.blocks for s in sessions}
        rosters = []
        summary_sessions = []
        for r in alloc.rosters:
            on_leave = sum(1 for fid, days in leave.items() if r.date in days and fid in fmap)
            rosters.append(
                {
                    "date": r.date.isoformat(),
                    "shift": r.shift,
                    "session": SHIFT_CODE[r.shift],
                    "blocks": [
                        {"block_id": b.block_id, "block_no": b.block_no, "label": b.label}
                        for b in blocks_of[(r.date, r.shift)]
                    ],
                    "assignments": [
                        {
                            "faculty_id": a.faculty_id,
                            "name": fmap[a.faculty_id].name,
                            "duty_type": a.duty_type,
                            "block_id": a.block_id,
                            "block_no": a.block_no,
                            "scope": a.scope,
                        }
                        for a in r.assignments
                    ],
                }
            )
            summary_sessions.append(
                {
                    "date": r.date.isoformat(),
                    "shift": r.shift,
                    "session": SHIFT_CODE[r.shift],
                    "blocks": len(blocks_of[(r.date, r.shift)]),
                    "required": r.required,
                    "filled": {k: r.required[k] - r.unfilled.get(k, 0) for k in r.required},
                    "unfilled": r.unfilled,
                    "ok": r.ok,
                    "people_available": r.candidates,
                    "people_on_leave": on_leave,
                    "explanation": _explain(r, len(faculty), on_leave),
                }
            )
        plan.result = {"rosters": rosters}
        plan.summary = {
            "ok": report["ok"] and all(r.ok for r in alloc.rosters),
            "sessions": summary_sessions,
            "fairness": {k: v for k, v in fair.items() if k != "rows"},
            "faculty": fair["rows"],
            "validation": report,
            "signature": duty_signature(session, inst, sp.id),
            "settings": {
                "mode": cfg.mode,
                "blocks_per_reliever": cfg.blocks_per_reliever,
                "reliever_rounding": cfg.reliever_rounding,
                "squad_size": cfg.squad_size,
                "dcs_count": cfg.dcs_count,
                "senior_min_years": cfg.senior_min_years,
                "fairness_slack": cfg.fairness_slack,
            },
        }
        plan.status, plan.progress = DutyPlanStatus.READY, 100
    except ConflictError as exc:
        plan.status, plan.error = DutyPlanStatus.FAILED, str(exc)
    session.commit()
    return plan


def _explain(r: E.SessionRoster, total_faculty: int, on_leave: int) -> str:
    """Why a role could not be filled and what to do about it."""
    if not r.unfilled:
        return ""
    need = sum(r.required.values())
    parts = [
        f"{r.date} {session_label(r.shift, short=True)} needs {need} people ({', '.join(f'{k} {v}' for k, v in r.required.items() if v)}) "
        f"but only {r.candidates} of {total_faculty} are available ({on_leave} on leave)."
    ]
    if r.unfilled.get("DCS"):
        parts.append(
            "No Dean or HOD is available for DCS: shift leave of Deans/HODs or lower duty.dcs_count."
        )
    if r.unfilled.get("SQUAD"):
        parts.append(
            "Not enough senior or PhD faculty for the single squad: lower duty.squad_size or duty.senior_min_years."
        )
    short = r.unfilled.get("SUPERVISOR", 0) + r.unfilled.get("RELIEVER", 0)
    if short:
        parts.append(
            f"Short by {short} supervisor/reliever slot(s): add faculty, reduce leave on that date, or use fewer blocks."
        )
    return " ".join(parts)


# ---------------- publish / clear ----------------


def current_plan(session: Session, inst: int, year: str) -> DutyPlan | None:
    return session.scalars(
        select(DutyPlan)
        .where(
            DutyPlan.institution_id == inst,
            DutyPlan.academic_year == year,
            DutyPlan.status == DutyPlanStatus.PUBLISHED,
        )
        .order_by(DutyPlan.id.desc())
    ).first()


def publish(session: Session, user: User, plan: DutyPlan) -> dict[str, Any]:
    """Write duty_assignment rows in one transaction (bulk) and replace the year's earlier published duties."""
    if plan.status == DutyPlanStatus.PUBLISHED:
        return {"status": "PUBLISHED", "already_published": True}
    if plan.status != DutyPlanStatus.READY or not plan.summary or not plan.result:
        raise ConflictError(f"Plan is {plan.status.value}, not READY")

    # Check cycle status before publishing
    if plan.scope:
        from app.core.cycle import Cycle
        from app.modules.cycle import service as cycle_service

        cycle_obj = Cycle(plan.academic_year, plan.scope)
        term = cycle_obj.term()
        if term:  # Only check if scope maps to a term
            try:
                cycle_service.verify_cycle_open(
                    session, plan.institution_id, plan.academic_year, term
                )
            except cycle_service.ConflictError as exc:
                raise ConflictError(str(exc)) from exc

    if not plan.summary["ok"]:
        n = plan.summary["validation"]["errors"] + sum(
            1 for s in plan.summary["sessions"] if not s["ok"]
        )
        raise ConflictError(
            f"The roster has {n} blocking problem(s); fix them (see the sessions table) and regenerate."
        )
    inst = plan.institution_id
    sp = basis_plan(session, inst, plan.academic_year)
    if sp.id != plan.seating_plan_id or plan.summary["signature"] != duty_signature(
        session, inst, sp.id
    ):
        raise ConflictError(
            "Seating, leave or faculty data changed after this allocation was generated; regenerate it."
        )
    for old in session.scalars(
        select(DutyPlan).where(
            DutyPlan.institution_id == inst,
            DutyPlan.academic_year == plan.academic_year,
            DutyPlan.scope == plan.scope,
            DutyPlan.status == DutyPlanStatus.PUBLISHED,
        )
    ):
        from app.modules.exchange.service import close_for_plan  # local: exchange depends on duty

        close_for_plan(session, old.id, "The duty roster was replaced by a new allocation")
        session.execute(delete(DutyAssignment).where(DutyAssignment.plan_id == old.id))
        old.status = DutyPlanStatus.CLEARED
    rows = []
    for r in plan.result["rosters"]:
        d, sh = date.fromisoformat(r["date"]), Shift(r["shift"])
        for a in r["assignments"]:
            rows.append(
                {
                    "institution_id": inst,
                    "faculty_id": a["faculty_id"],
                    "exam_date": d,
                    "shift": sh,
                    "block_id": a["block_id"],
                    "duty_type": DutyType(a["duty_type"]),
                    "plan_id": plan.id,
                    "scope": a["scope"],
                }
            )
    for i in range(0, len(rows), 5000):
        session.execute(insert(DutyAssignment), rows[i : i + 5000])
    plan.status, plan.stale, plan.stale_reason = DutyPlanStatus.PUBLISHED, False, None
    audit.record(
        session,
        user,
        "duty.plan.publish",
        f"duty_plan:{plan.id}",
        None,
        {"duties": len(rows), "warnings": plan.summary["validation"]["warnings"]},
    )
    session.commit()
    invalidate_prefix("duty:")
    from app.modules.notifications.tasks import (
        enqueue_reconcile,  # local: notifications reads duties
    )

    enqueue_reconcile(plan.institution_id, plan.academic_year)
    return {
        "status": "PUBLISHED",
        "duties": len(rows),
        "warnings": plan.summary["validation"]["warnings"],
    }


def clear(session: Session, user: User, plan: DutyPlan) -> dict[str, Any]:
    """Remove a published roster (e.g. before re-seating). The plan stays for reference as CLEARED."""
    if plan.status != DutyPlanStatus.PUBLISHED:
        raise ConflictError(f"Only a PUBLISHED roster can be cleared (plan is {plan.status.value})")
    n = int(
        session.scalar(
            select(func.count())
            .select_from(DutyAssignment)
            .where(DutyAssignment.plan_id == plan.id)
        )
        or 0
    )
    from app.modules.exchange.service import close_for_plan  # local: exchange depends on duty

    close_for_plan(session, plan.id, "The published duty roster was cleared")
    session.execute(delete(DutyAssignment).where(DutyAssignment.plan_id == plan.id))
    plan.status = DutyPlanStatus.CLEARED
    audit.record(session, user, "duty.plan.clear", f"duty_plan:{plan.id}", {"duties": n}, None)
    session.commit()
    invalidate_prefix("duty:")
    from app.modules.notifications.tasks import (
        enqueue_reconcile,  # local: notifications reads duties
    )

    enqueue_reconcile(
        plan.institution_id, plan.academic_year
    )  # duty reminders of the cleared roster stop
    return {"status": "CLEARED", "duties_removed": n}


def mark_stale(session: Session, inst: int, reason: str, year: str | None = None) -> int:
    """Flag published rosters stale (caller commits). Called when seating, timetable, leave or rooms change."""
    q = select(DutyPlan).where(
        DutyPlan.institution_id == inst, DutyPlan.status == DutyPlanStatus.PUBLISHED
    )
    if year:
        q = q.where(DutyPlan.academic_year == year)
    plans = list(session.scalars(q))
    for p in plans:
        p.stale, p.stale_reason = True, reason
    return len(plans)


# ---------------- leave ----------------


def add_leave(
    session: Session, user: User, faculty_id: int, start: date, end: date, reason: str | None
) -> dict[str, Any]:
    if end < start:
        raise ValueError("end_date is before start_date")
    f = session.get(User, faculty_id)
    if f is None or f.institution_id != user.institution_id or f.role != Role.FACULTY:
        raise LookupError("Faculty member not found")
    lv = FacultyLeave(
        institution_id=user.institution_id,
        faculty_id=faculty_id,
        start_date=start,
        end_date=end,
        status="APPROVED",
        reason=reason,
        created_by=user.id,
    )
    session.add(lv)
    session.flush()
    affected = _affected_duties(session, user.institution_id, faculty_id, start, end)
    audit.record(
        session,
        user,
        "leave.add",
        f"leave:{lv.id}:{f.name}",
        None,
        {"start": start.isoformat(), "end": end.isoformat(), "reason": reason},
    )
    if affected:
        mark_stale(
            session,
            user.institution_id,
            f"{f.name} is on leave {start} to {end} but has published duties",
        )
    session.commit()
    return {"id": lv.id, "affected_duties": affected}


def delete_leave(session: Session, user: User, leave_id: int) -> dict[str, Any]:
    lv = session.get(FacultyLeave, leave_id)
    if lv is None or lv.institution_id != user.institution_id:
        raise LookupError("Leave not found")
    audit.record(
        session,
        user,
        "leave.delete",
        f"leave:{lv.id}",
        {"start": lv.start_date.isoformat(), "end": lv.end_date.isoformat()},
        None,
    )
    session.delete(lv)
    session.commit()
    return {"deleted": True}


def list_leave(session: Session, inst: int, faculty_id: int | None) -> list[dict[str, Any]]:
    q = (
        select(FacultyLeave, User.name)
        .join(User, User.id == FacultyLeave.faculty_id)
        .where(FacultyLeave.institution_id == inst)
        .order_by(FacultyLeave.start_date, FacultyLeave.id)
    )
    if faculty_id is not None:
        q = q.where(FacultyLeave.faculty_id == faculty_id)
    return [
        {
            "id": lv.id,
            "faculty_id": lv.faculty_id,
            "name": n,
            "start_date": lv.start_date.isoformat(),
            "end_date": lv.end_date.isoformat(),
            "status": lv.status,
            "reason": lv.reason,
        }
        for lv, n in session.execute(q)
    ]


def _affected_duties(
    session: Session, inst: int, faculty_id: int, start: date, end: date
) -> list[dict[str, Any]]:
    q = select(DutyAssignment.exam_date, DutyAssignment.shift, DutyAssignment.duty_type).where(
        DutyAssignment.institution_id == inst,
        DutyAssignment.faculty_id == faculty_id,
        DutyAssignment.exam_date >= start,
        DutyAssignment.exam_date <= end,
    )
    return [
        {"date": d.isoformat(), "session": SHIFT_CODE[sh.value], "duty_type": t.value}
        for d, sh, t in session.execute(q)
    ]


# ---------------- views ----------------


def my_duties(session: Session, inst: int, faculty_id: int) -> list[dict[str, Any]]:
    """A faculty member's published duties with block/room/building and session times.
    Only returns duties from OPEN cycles; closed/archived cycles are hidden from portal users."""
    from app.models import ExamCycle, ExamCycleStatus

    q = (
        select(DutyAssignment, Block.block_no, Room.room_no, Building.name)
        .join(DutyPlan, DutyPlan.id == DutyAssignment.plan_id)
        .join(
            ExamCycle,
            and_(
                ExamCycle.institution_id == DutyPlan.institution_id,
                ExamCycle.academic_year == DutyPlan.academic_year,
                ExamCycle.status == ExamCycleStatus.OPEN,
            ),
        )
        .outerjoin(Block, Block.id == DutyAssignment.block_id)
        .outerjoin(Room, Room.id == Block.room_id)
        .outerjoin(Building, Building.id == Room.building_id)
        .where(DutyAssignment.institution_id == inst, DutyAssignment.faculty_id == faculty_id)
        .order_by(DutyAssignment.exam_date, DutyAssignment.shift)
    )
    rows = session.execute(q).all()
    times = {
        (d, sh): (a, b)
        for d, sh, a, b in session.execute(
            select(Exam.date, Exam.shift, func.min(Exam.start_time), func.max(Exam.end_time))
            .where(Exam.institution_id == inst)
            .group_by(Exam.date, Exam.shift)
        )
    }
    out = []
    for d, bno, rno, bname in rows:
        st, en = times.get((d.exam_date, d.shift), (None, None))
        out.append(
            {
                "id": d.id,
                "duty_type": d.duty_type.value,
                "date": d.exam_date.isoformat(),
                "session": SHIFT_CODE[d.shift.value],
                "start_time": st.strftime("%H:%M") if st else None,
                "end_time": en.strftime("%H:%M") if en else None,
                "start_time_label": fmt_time(st) if st else None,
                "end_time_label": fmt_time(en) if en else None,
                "block_no": bno,
                "room_no": rno,
                "building": bname,
                "scope": d.scope,
            }
        )
    return out


def roster_matrix(plan: DutyPlan, page: int, size: int, q: str | None) -> dict[str, Any]:
    """Faculty x session grid from the plan result. Faculty order follows the workload summary (most senior first);
    people without any duty are included so the grid shows the whole pool."""
    rosters = (plan.result or {}).get("rosters", [])
    sessions = [
        {
            "date": r["date"],
            "session": SHIFT_CODE[r["shift"]],
            "key": f"{r['date']}|{SHIFT_CODE[r['shift']]}",
        }
        for r in rosters
    ]
    cells: dict[int, dict[str, list[dict[str, Any]]]] = {}
    for r in rosters:
        k = f"{r['date']}|{SHIFT_CODE[r['shift']]}"
        labels = {b["block_no"]: b["label"] for b in r.get("blocks", [])}
        for a in r["assignments"]:
            where = (
                labels.get(a.get("block_no")) if a.get("block_no") is not None else a.get("scope")
            )
            cells.setdefault(a["faculty_id"], {}).setdefault(k, []).append(
                {"duty_type": a["duty_type"], "block_no": a.get("block_no"), "where": where}
            )
    people = (plan.summary or {}).get("faculty", [])
    if q:
        people = [p for p in people if q.lower() in p["name"].lower()]
    rows = [
        {
            "faculty_id": p["faculty_id"],
            "name": p["name"],
            "department": p.get("department"),
            "total": p.get("total", 0),
            "cells": cells.get(p["faculty_id"], {}),
        }
        for p in people[(page - 1) * size : page * size]
    ]
    return {"sessions": sessions, "total": len(people), "page": page, "size": size, "items": rows}


def session_roster(plan: DutyPlan, day: date, shift: str) -> dict[str, Any]:
    for r in (plan.result or {}).get("rosters", []):
        if r["date"] == day.isoformat() and r["shift"] == shift:
            return dict(r)
    raise LookupError("No roster for that session")
