"""Seating service: plan job (preview), confirm (bulk write), lookups (cached), PDFs, staleness."""

import gzip
import hashlib
import json
from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy import and_, delete, func, insert, select
from sqlalchemy.orm import Session

from app.core.cache import cached_json, invalidate_prefix
from app.core.pdf import get_renderer
from app.core.rules_store import load_rules
from app.core.storage import get_storage
from app.core.timefmt import fmt_time, session_label
from app.models import (
    Block,
    Building,
    Course,
    DutyAssignment,
    Exam,
    PlanStatus,
    Room,
    RoomAvailability,
    SeatAssignment,
    SeatingPlan,
    Shift,
    Student,
    User,
)
from app.modules.audit import service as audit
from app.modules.seating import engine, ledger
from app.modules.seating.engine import CourseGroup, RoomSpec
from app.modules.students import service as students_service
from app.modules.timetable import service as tt


class ConflictError(Exception):
    pass


SHIFT_CODE = {Shift.MORNING: "FN", Shift.AFTERNOON: "AN"}
CODE_SHIFT = {
    "FN": Shift.MORNING,
    "AN": Shift.AFTERNOON,
    "MORNING": Shift.MORNING,
    "AFTERNOON": Shift.AFTERNOON,
}
PUBLISHED = ("PUBLISHED", "RESCHEDULED")


def skey(d: date, shift: Shift) -> str:
    return f"{d.isoformat()}|{shift.value}"


def timetable_signature(session: Session, inst: int, year: str, scope: str = "") -> str:
    """Fingerprint of this semester's published exams (Phase 12B: other semesters do not stale it)."""
    rows = session.execute(
        select(Exam.course_code, Exam.date, Exam.shift).where(
            Exam.institution_id == inst,
            Exam.academic_year == year,
            Exam.scope == scope,
            Exam.status.in_(PUBLISHED),
        )
    ).all()
    text = "\n".join(sorted(f"{c}|{d}|{s.value}" for c, d, s in rows))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def rooms_signature(session: Session, inst: int) -> str:
    """Fingerprint of room capacities + per-session availability (a change makes a generated plan stale)."""
    rooms = session.execute(
        select(Room.id, Room.usable_capacity).where(Room.institution_id == inst).order_by(Room.id)
    ).all()
    av = session.execute(
        select(
            RoomAvailability.room_id,
            RoomAvailability.exam_date,
            RoomAvailability.shift,
            RoomAvailability.available,
            RoomAvailability.usable_capacity,
        ).where(RoomAvailability.institution_id == inst)
    ).all()
    text = "\n".join(
        [f"R{i}|{u}" for i, u in rooms]
        + sorted(f"A{r}|{d}|{s.value}|{a}|{u}" for r, d, s, a, u in av)
    )
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def others_signature(session: Session, inst: int, year: str, scope: str) -> str:
    """Ids of confirmed plans of other semesters: their claims change this plan's free rooms (ADR 0019).
    Empty string when there are none, so ESA plans keep their existing signature."""
    others = sorted(
        f"{pid}:{sc}"
        for pid, sc in session.execute(
            select(SeatingPlan.id, SeatingPlan.scope).where(
                SeatingPlan.institution_id == inst,
                SeatingPlan.academic_year == year,
                SeatingPlan.scope != scope,
                SeatingPlan.status == PlanStatus.CONFIRMED,
            )
        )
    )
    return hashlib.sha256("\n".join(others).encode()).hexdigest()[:8] if others else ""


def plan_signature(session: Session, inst: int, year: str, scope: str = "") -> str:
    base = f"{timetable_signature(session, inst, year, scope)}-{rooms_signature(session, inst)}"
    other = others_signature(session, inst, year, scope)
    return f"{base}-{other}" if other else base


# ---------------- plan job (preview) ----------------


def create_plan(session: Session, user: User, year: str, scope: str = "") -> SeatingPlan:
    if not session.scalar(
        select(func.count())
        .select_from(Exam)
        .where(
            Exam.institution_id == user.institution_id,
            Exam.academic_year == year,
            Exam.scope == scope,
            Exam.status.in_(PUBLISHED),
        )
    ):
        raise ConflictError(
            "No published timetable for this academic year and scope; publish the timetable first."
        )
    p = SeatingPlan(
        institution_id=user.institution_id, academic_year=year, scope=scope, created_by=user.id
    )
    session.add(p)
    session.flush()
    audit.record(
        session,
        user,
        "seating.plan.create",
        f"seating_plan:{p.id}",
        None,
        {"academic_year": year, "scope": scope},
    )
    session.commit()
    return p


def _all_rooms(session: Session, inst: int) -> list[tuple[Room, str]]:
    q = (
        select(Room, Building.name)
        .join(Building, Building.id == Room.building_id)
        .where(Room.institution_id == inst)
        .order_by(Building.name, Room.room_no)
    )
    return [(r, b) for r, b in session.execute(q)]


def rooms_for_session(
    all_rooms: list[tuple[Room, str]],
    avail: dict[tuple[int, date, Shift], RoomAvailability],
    d: date,
    sh: Shift,
    claimed: dict[tuple[int, date, Shift], int] | None = None,
) -> list[RoomSpec]:
    """Rooms usable in one session: skip rooms marked unavailable; usable capacity = session override, else the
    room's override, else rows x columns (the default)."""
    out = []
    for r, b in all_rooms:
        a = avail.get((r.id, d, sh))
        if a is not None and not a.available:
            continue
        usable = (
            a.usable_capacity
            if a is not None and a.usable_capacity is not None
            else r.usable_capacity
        )
        if (
            claimed
        ):  # Phase 12B: seats already claimed by other confirmed plans are not offered again
            base = usable if usable is not None else r.rows * r.columns
            usable = ledger.reduced_usable(base, claimed.get((r.id, d, sh), 0))
            if usable == 0:
                continue
        out.append(RoomSpec(r.id, f"{b} / {r.room_no}", r.rows, r.columns, usable))
    return out


def _settings(cfg: dict[str, str]) -> dict[str, Any]:
    return {
        "minimize_same_branch": cfg["seating.minimize_same_branch"].lower() == "true",
        "branch_penalty_weight": float(cfg["seating.branch_penalty_weight"]),
        "allow_same_course_adjacency_last_resort": cfg[
            "seating.allow_same_course_adjacency_last_resort"
        ].lower()
        == "true",
        "max_blocks_per_session": int(cfg["seating.max_blocks_per_session"]),
    }


def _seat_label(r: int, c: int) -> str:
    return f"R{r}-S{c}"


def _empty_reasons(e: dict[str, Any], courses: list[str]) -> list[str]:
    out = []
    if e["unusable"]:
        out.append(
            f"{e['unusable']} seat(s) unusable (usable capacity {e['usable']} of {e['rows'] * e['cols']})"
        )
    if e["no_partner"]:
        out.append(
            f"{e['no_partner']} seat(s) left empty: only one course ({', '.join(courses)}) was left, and its "
            "students may not sit next to each other"
        )
    if e["tail"]:
        out.append(
            f"{e['tail']} seat(s) unused at the end of the last block (every student is already seated)"
        )
    return out


def _suggestions(
    sessions: list[dict[str, Any]], by_size: list[tuple[str, int, str]], settings: dict[str, Any]
) -> list[dict[str, Any]]:
    """Concrete fixes per session: move a smaller course in, add rooms, last resort, restore blocked seats."""
    out: list[dict[str, Any]] = []
    for s in sessions:
        where = f"{s['date']} {session_label(s['session'], short=True)}"
        if s["wasted_seats"] > 0:
            cands = [
                {"course_code": c, "students": n, "now_in": w}
                for c, n, w in by_size
                if w != where and 0 < n <= s["wasted_seats"]
            ][:3]
            out.append(
                {
                    "date": s["date"],
                    "session": s["session"],
                    "kind": "MOVE_COURSE",
                    "text": f"{where}: {s['wasted_seats']} seat(s) stay empty because a single course is left in "
                    "the last blocks. Move a smaller course into this session so both lanes fill "
                    "(verify student clashes with the timetable rules / postponement first).",
                    "candidates": cands,
                }
            )
        if not s["ok"]:
            out.append(
                {
                    "date": s["date"],
                    "session": s["session"],
                    "kind": "ADD_ROOMS",
                    "text": f"{where}: add {s['blocks_needed'] - s['blocks_available']} more room(s), or move "
                    "courses to another session.",
                }
            )
            if not settings["allow_same_course_adjacency_last_resort"] and s["wasted_seats"] > 0:
                out.append(
                    {
                        "date": s["date"],
                        "session": s["session"],
                        "kind": "LAST_RESORT",
                        "text": f"{where}: as a last resort enable 'allow same-course adjacency as last resort' "
                        "(default off). Every such pair is flagged in the report and the audit log.",
                    }
                )
        if s["unusable_seats"] > 0:
            out.append(
                {
                    "date": s["date"],
                    "session": s["session"],
                    "kind": "RESTORE_SEATS",
                    "text": f"{where}: {s['unusable_seats']} seat(s) are blocked by room availability/usable "
                    "capacity settings; repairing benches or releasing reserved seats adds capacity.",
                }
            )
    return out


def run_plan_job(session: Session, plan_id: int) -> SeatingPlan:
    """Background job. Idempotent: READY/CONFIRMED plans are returned unchanged; FAILED ones recompute."""
    plan = session.get(SeatingPlan, plan_id)
    if plan is None:
        raise ValueError(f"plan {plan_id} not found")
    if plan.status in (PlanStatus.READY, PlanStatus.CONFIRMED, PlanStatus.SUPERSEDED):
        return plan
    plan.status, plan.error, plan.progress = PlanStatus.RUNNING, None, 5
    session.commit()
    inst, year = plan.institution_id, plan.academic_year
    cfg = load_rules(session, inst)
    settings = _settings(cfg)
    opts = engine.EngineOptions(
        minimize_branch=settings["minimize_same_branch"],
        branch_weight=settings["branch_penalty_weight"],
        last_resort=settings["allow_same_course_adjacency_last_resort"],
    )
    enrol = tt.load_enrolment(session, inst, year)
    course_dept = dict(
        session.execute(
            select(Course.course_code, Course.department).where(Course.institution_id == inst)
        ).all()
    )
    branch_of = dict(
        session.execute(
            select(Student.usn, Student.branch).where(Student.institution_id == inst)
        ).all()
    )
    exams = session.execute(
        select(Exam.course_code, Exam.date, Exam.shift).where(
            Exam.institution_id == inst,
            Exam.academic_year == year,
            Exam.scope == plan.scope,  # Phase 12B: a semester plan seats only its own papers
            Exam.status.in_(PUBLISHED),
        )
    ).all()
    by_session: dict[tuple[date, Shift], list[str]] = defaultdict(list)
    for code, d, sh in exams:
        by_session[(d, sh)].append(code)
    all_rooms = _all_rooms(session, inst)
    avail = {
        (a.room_id, a.exam_date, a.shift): a
        for a in session.scalars(
            select(RoomAvailability).where(RoomAvailability.institution_id == inst)
        )
    }
    claimed = _claimed_by_other_plans(session, plan, sorted({d for _, d, _ in exams}))
    max_blocks = settings["max_blocks_per_session"]
    plan.progress = 15
    session.commit()

    data: dict[str, Any] = {"sessions": {}}
    report: dict[str, Any] = {
        "same_branch": [],
        "empty_seats": [],
        "last_resort": [],
        "suggestions": [],
        "settings": settings,
    }
    sessions_summary: list[dict[str, Any]] = []
    sizes: list[tuple[str, int, str]] = []
    ordered = sorted(by_session, key=lambda k: (k[0], k[1].value))
    for i, (d, sh) in enumerate(ordered):
        groups = [
            CourseGroup(
                c,
                course_dept.get(c, ""),
                sorted(enrol.get(c, set())),
                {u: branch_of.get(u, "") for u in enrol.get(c, set())},
            )
            for c in sorted(by_session[(d, sh)])
        ]
        specs = rooms_for_session(all_rooms, avail, d, sh, claimed)
        meta = {r.id: (b, r.room_no) for r, b in all_rooms}
        res = engine.seat_session(groups, specs, max_blocks, opts)
        used_cells = res.stats.get("seats_in_used_blocks", 0.0)
        sess = SHIFT_CODE[sh]
        sizes += [
            (g.code, len(g.students), f"{d.isoformat()} {session_label(sh, short=True)}")
            for g in groups
        ]
        sessions_summary.append(
            {
                "date": d.isoformat(),
                "shift": sh.value,
                "session": sess,
                "students": int(res.stats.get("students", 0)),
                "courses": [{"code": g.code, "students": len(g.students)} for g in groups],
                "blocks_needed": res.needed_blocks,
                "blocks_available": res.available_blocks,
                "ok": res.ok,
                "explanation": res.explanation,
                "wasted_seats": int(res.stats.get("wasted_seats", 0)),
                "tail_seats": int(res.stats.get("tail_seats", 0)),
                "unusable_seats": int(res.stats.get("unusable_seats", 0)),
                "utilization": round(res.stats.get("students", 0) / used_cells, 3)
                if used_cells
                else 0.0,
                "same_branch_neighbours": int(res.stats.get("same_branch_pairs", 0)),
                "last_resort_adjacencies": int(res.stats.get("same_course_pairs", 0)),
                "last_resort_used": res.relaxed,
            }
        )
        if res.ok:
            data["sessions"][skey(d, sh)] = {
                "blocks": [
                    {
                        "block_no": b.block_no,
                        "room_id": b.room.room_id,
                        "building": meta[b.room.room_id][0],
                        "room_no": meta[b.room.room_id][1],
                        "rows": b.room.rows,
                        "cols": b.room.cols,
                        "seats": [list(s) for s in b.seats],
                    }
                    for b in res.blocks
                ]
            }
            by_no = {b.block_no: b for b in res.blocks}
            for adj in res.same_branch:
                b = by_no[adj["block_no"]]
                report["same_branch"].append(
                    {
                        "date": d.isoformat(),
                        "session": sess,
                        "block_no": b.block_no,
                        "building": meta[b.room.room_id][0],
                        "room_no": meta[b.room.room_id][1],
                        "branch": adj["branch"],
                        "seat_a": _seat_label(adj["a"][0], adj["a"][1]),
                        "usn_a": adj["a"][2],
                        "course_a": adj["a"][3],
                        "seat_b": _seat_label(adj["b"][0], adj["b"][1]),
                        "usn_b": adj["b"][2],
                        "course_b": adj["b"][3],
                    }
                )
            for adj in res.same_course:
                b = by_no[adj["block_no"]]
                report["last_resort"].append(
                    {
                        "date": d.isoformat(),
                        "session": sess,
                        "block_no": b.block_no,
                        "building": meta[b.room.room_id][0],
                        "room_no": meta[b.room.room_id][1],
                        "course": adj["course"],
                        "seat_a": _seat_label(adj["a"][0], adj["a"][1]),
                        "usn_a": adj["a"][2],
                        "seat_b": _seat_label(adj["b"][0], adj["b"][1]),
                        "usn_b": adj["b"][2],
                    }
                )
            for e in res.empty_by_block:
                if e["empty"] == 0:
                    continue
                b = by_no[e["block_no"]]
                courses = sorted({st[1] for st in b.seats})
                report["empty_seats"].append(
                    {
                        "date": d.isoformat(),
                        "session": sess,
                        "block_no": b.block_no,
                        "building": meta[b.room.room_id][0],
                        "room_no": meta[b.room.room_id][1],
                        "grid": f"{e['rows']}x{e['cols']}",
                        "usable": e["usable"],
                        "seated": e["seated"],
                        "empty": e["empty"],
                        "no_partner": e["no_partner"],
                        "tail": e["tail"],
                        "unusable": e["unusable"],
                        "reasons": _empty_reasons(e, courses),
                    }
                )
        plan.progress = 15 + int(80 * (i + 1) / len(ordered))
        session.commit()
    report["suggestions"] = _suggestions(
        sessions_summary, sorted(sizes, key=lambda t: -t[1]), settings
    )
    data["report"] = report
    plan.storage_key = get_storage().save(
        f"seating/{inst}/plan{plan.id}.json.gz",
        gzip.compress(json.dumps(data, separators=(",", ":")).encode()),
    )
    ok = all(s["ok"] for s in sessions_summary)
    n_last = sum(s["last_resort_adjacencies"] for s in sessions_summary)
    plan.summary = {
        "ok": ok,
        "sessions": sessions_summary,
        "signature": plan_signature(session, inst, year, plan.scope),
        "settings": settings,
        "students_total": sum(s["students"] for s in sessions_summary),
        "infeasible_sessions": [
            f"{s['date']} {s['session']}" for s in sessions_summary if not s["ok"]
        ],
        "totals": {
            "same_branch_adjacencies": len(report["same_branch"]),
            "last_resort_adjacencies": n_last,
            "empty_seats": sum(e["empty"] for e in report["empty_seats"]),
        },
    }
    if n_last:
        creator = session.get(User, plan.created_by)
        audit.record(
            session,
            creator,
            "seating.last_resort_adjacency",
            f"seating_plan:{plan.id}",
            None,
            {
                "same_course_adjacent_pairs": n_last,
                "sessions": {
                    f"{s['date']} {s['session']}": s["last_resort_adjacencies"]
                    for s in sessions_summary
                    if s["last_resort_adjacencies"]
                },
            },
        )
    plan.status, plan.progress = PlanStatus.READY, 100
    session.commit()
    return plan


def load_plan_data(plan: SeatingPlan) -> dict[str, Any]:
    if not plan.storage_key:
        raise ConflictError("Plan has no data yet")
    return dict(json.loads(gzip.decompress(get_storage().load(plan.storage_key))))


def session_preview(
    plan: SeatingPlan, d: date, shift: Shift, page: int, size: int
) -> dict[str, Any]:
    data = load_plan_data(plan)["sessions"].get(skey(d, shift))
    if data is None:
        raise LookupError("No seating for that session (infeasible or unknown)")
    blocks = data["blocks"]
    out = []
    for b in blocks[(page - 1) * size : page * size]:
        out.append(
            {
                **{k: b[k] for k in ("block_no", "room_id", "building", "room_no", "rows", "cols")},
                "count": len(b["seats"]),
                "courses": sorted({s[1] for s in b["seats"]}),
                "seats": b["seats"],
            }
        )
    return {
        "date": d.isoformat(),
        "shift": shift.value,
        "blocks_total": len(blocks),
        "page": page,
        "size": size,
        "blocks": out,
    }


# ---------------- confirm ----------------


def confirm_plan(session: Session, user: User, plan: SeatingPlan) -> dict[str, Any]:
    """Write blocks + seats for every session in one transaction; replaces earlier seating for those sessions."""
    if plan.status == PlanStatus.CONFIRMED:
        return {"status": "CONFIRMED", "already_confirmed": True}
    if plan.status != PlanStatus.READY or not plan.summary:
        raise ConflictError(f"Plan is {plan.status.value}, not READY")

    # Check cycle status before confirming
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
        raise ConflictError(
            "Some sessions do not fit: "
            + ", ".join(plan.summary["infeasible_sessions"])
            + ". Follow the advice in the plan, then regenerate."
        )
    inst, year = plan.institution_id, plan.academic_year
    if plan.summary["signature"] != plan_signature(session, inst, year, plan.scope):
        raise ConflictError(
            "The timetable or room availability changed after this plan was generated; regenerate seating."
        )
    data = load_plan_data(plan)["sessions"]
    keys = [(date.fromisoformat(k.split("|")[0]), Shift(k.split("|")[1])) for k in data]
    old_ids: set[int] = set()
    for d, sh in keys:  # blocks already planned for these sessions
        old_ids |= set(
            session.scalars(
                select(Block.id).where(
                    Block.institution_id == inst, Block.exam_date == d, Block.shift == sh
                )
            )
        )
    # placeholders (seed data, no plan) and blocks of this year's previous confirmed plan(s)
    # Only delete blocks from plans with the same scope
    old_ids |= set(
        session.scalars(
            select(Block.id).where(Block.institution_id == inst, Block.plan_id.is_(None))
        )
    )
    prev_plans = select(SeatingPlan.id).where(
        SeatingPlan.institution_id == inst,
        SeatingPlan.academic_year == year,
        SeatingPlan.scope == plan.scope,
        SeatingPlan.status.in_((PlanStatus.CONFIRMED, PlanStatus.SUPERSEDED)),
    )
    old_ids |= set(session.scalars(select(Block.id).where(Block.plan_id.in_(prev_plans))))
    # Phase 12B room ledger (ADR 0019): seats claimed by the blocks that stay (other plans) plus this
    # plan's blocks must fit each room's usable capacity for the session. Checked before anything is deleted.
    dates = sorted({d for d, _ in keys})
    kept = _kept_claims(session, inst, dates, sorted(old_ids))
    new_claims = [
        ledger.Claim(b["room_id"], d, sh.value, len(b["seats"]), plan.id)
        for (d, sh) in keys
        for b in data[skey(d, sh)]["blocks"]
    ]
    clashes = ledger.find_clashes(kept + new_claims, _capacity_fn(session, inst, dates))
    if clashes:
        raise ConflictError(
            f"{len(clashes)} room-session(s) would be over-claimed by another confirmed plan",
            {
                "clashes": [
                    {
                        "room_id": c.room_id,
                        "date": c.day.isoformat(),
                        "shift": c.shift,
                        "needed_seats": c.needed,
                        "capacity": c.capacity,
                        "plan_ids": list(c.plan_ids),
                    }
                    for c in clashes
                ]
            },
        )
    old_list = sorted(old_ids)
    if old_list and session.scalar(
        select(func.count())
        .select_from(DutyAssignment)
        .where(DutyAssignment.block_id.in_(old_list))
    ):
        raise ConflictError(
            "Duties are already assigned to existing blocks; clear the published duty roster (POST /duty/plans/{id}/clear) before re-seating."
        )
    for i in range(0, len(old_list), 5000):
        chunk = old_list[i : i + 5000]
        session.execute(delete(SeatAssignment).where(SeatAssignment.block_id.in_(chunk)))
        session.execute(delete(Block).where(Block.id.in_(chunk)))
    block_rows = [
        {
            "institution_id": inst,
            "exam_date": d,
            "shift": sh,
            "room_id": b["room_id"],
            "block_no": b["block_no"],
            "plan_id": plan.id,
        }
        for (d, sh) in keys
        for b in data[skey(d, sh)]["blocks"]
    ]
    ids = {}
    for i in range(0, len(block_rows), 1000):
        res = session.execute(
            insert(Block).returning(Block.id, Block.exam_date, Block.shift, Block.block_no),
            block_rows[i : i + 1000],
        )
        for bid, d, sh, bn in res:
            ids[(d, sh, bn)] = bid
    seats: list[dict[str, Any]] = []
    total = 0
    for d, sh in keys:
        for b in data[skey(d, sh)]["blocks"]:
            bid = ids[(d, sh, b["block_no"])]
            seats += [
                {
                    "institution_id": inst,
                    "block_id": bid,
                    "usn": u,
                    "course_code": c,
                    "row": r,
                    "col": col,
                }
                for u, c, r, col in b["seats"]
            ]
        while len(seats) >= 5000:
            session.execute(insert(SeatAssignment), seats[:5000])
            total += 5000
            seats = seats[5000:]
    if seats:
        session.execute(insert(SeatAssignment), seats)
        total += len(seats)
    for other in session.scalars(
        select(SeatingPlan).where(
            SeatingPlan.institution_id == inst,
            SeatingPlan.academic_year == year,
            SeatingPlan.scope
            == plan.scope,  # Phase 12B: a semester's confirm leaves other semesters alone
            SeatingPlan.status == PlanStatus.CONFIRMED,
        )
    ):
        other.status = PlanStatus.SUPERSEDED
    plan.status, plan.stale, plan.stale_reason = PlanStatus.CONFIRMED, False, None
    audit.record(
        session,
        user,
        "seating.plan.confirm",
        f"seating_plan:{plan.id}",
        {"blocks_replaced": len(old_list)},
        {
            "blocks": len(block_rows),
            "seats": total,
            "last_resort_adjacencies": (plan.summary or {})
            .get("totals", {})
            .get("last_resort_adjacencies", 0),
        },
    )
    session.commit()
    invalidate_prefix("seat:")
    return {
        "status": "CONFIRMED",
        "blocks": len(block_rows),
        "seats": total,
        "blocks_replaced": len(old_list),
    }


def _capacity_fn(session: Session, inst: int, dates: Any) -> ledger.Capacity:
    """Usable seats per (room, date, shift), the same rule as rooms_for_session. 0 when unavailable."""
    rooms = {r.id: r for r, _ in _all_rooms(session, inst)}
    avail: dict[tuple[int, date, str], RoomAvailability] = {}
    if dates:
        for a in session.scalars(
            select(RoomAvailability).where(
                RoomAvailability.institution_id == inst,
                RoomAvailability.exam_date.in_(list(dates)),
            )
        ):
            avail[(a.room_id, a.exam_date, getattr(a.shift, "value", a.shift))] = a

    def capacity(room_id: int, day: date, shift: str) -> int:
        r = rooms.get(room_id)
        if r is None:
            return 0
        a = avail.get((room_id, day, shift))
        if a is not None and not a.available:
            return 0
        if a is not None and a.usable_capacity is not None:
            return int(a.usable_capacity)
        if r.usable_capacity is not None:
            return int(r.usable_capacity)
        return int(r.rows) * int(r.columns)

    return capacity


def _kept_claims(
    session: Session, inst: int, dates: list[date], exclude: list[int]
) -> list[ledger.Claim]:
    """Claims of blocks that stay in place: one per block, seats = seat rows in that block."""
    q = (
        select(
            Block.room_id,
            Block.exam_date,
            Block.shift,
            Block.plan_id,
            func.count(SeatAssignment.id),
        )
        .select_from(Block)
        .outerjoin(SeatAssignment, SeatAssignment.block_id == Block.id)
        .where(Block.institution_id == inst, Block.exam_date.in_(dates))
        .group_by(Block.id, Block.room_id, Block.exam_date, Block.shift, Block.plan_id)
    )
    if exclude:
        q = q.where(Block.id.not_in(exclude))
    return [
        ledger.Claim(room, d, sh.value, int(n), pid) for room, d, sh, pid, n in session.execute(q)
    ]


def _claimed_by_other_plans(
    session: Session, plan: SeatingPlan, dates: list[date]
) -> dict[tuple[int, date, Shift], int]:
    """Seats already claimed in each (room, date, shift) by confirmed blocks of other scopes (ADR 0019).
    Blocks of this plan's own scope are replaced at confirm, and seed blocks (no plan) are deleted then,
    so neither counts."""
    if not dates:
        return {}
    same_scope = set(
        session.scalars(
            select(SeatingPlan.id).where(
                SeatingPlan.institution_id == plan.institution_id,
                SeatingPlan.academic_year == plan.academic_year,
                SeatingPlan.scope == plan.scope,
            )
        )
    )
    out: dict[tuple[int, date, Shift], int] = defaultdict(int)
    for c in _kept_claims(session, plan.institution_id, dates, []):
        if c.plan_id is None or c.plan_id in same_scope:
            continue
        out[(c.room_id, c.day, Shift(c.shift))] += c.seats
    return dict(out)


def free_rooms(session: Session, inst: int, day: date, shift: Shift) -> list[dict[str, Any]]:
    """Free-room query (ADR 0019): usable seats still unclaimed in each room for one session."""
    cap = _capacity_fn(session, inst, [day])
    claims = [c for c in _kept_claims(session, inst, [day], []) if c.shift == shift.value]
    rooms = [r.id for r, _ in _all_rooms(session, inst)]
    free = ledger.free_seats(claims, cap, rooms, day, shift.value)
    return [{"room_id": rid, "free_seats": n} for rid, n in sorted(free.items())]


def current_plan(session: Session, inst: int, year: str, scope: str = "") -> SeatingPlan | None:
    return session.scalars(
        select(SeatingPlan)
        .where(
            SeatingPlan.institution_id == inst,
            SeatingPlan.academic_year == year,
            SeatingPlan.scope == scope,
            SeatingPlan.status == PlanStatus.CONFIRMED,
        )
        .order_by(SeatingPlan.id.desc())
    ).first()


def mark_stale(
    session: Session, inst: int, year: str, reason: str, courses: set[str] | None = None
) -> int:
    """A timetable change invalidates seating: drop affected seats and flag the confirmed plan (caller commits)."""
    plan = current_plan(session, inst, year)
    if plan is None:
        return 0
    block_ids = select(Block.id).where(Block.plan_id == plan.id)
    q = delete(SeatAssignment).where(SeatAssignment.block_id.in_(block_ids))
    if courses is not None:
        q = q.where(SeatAssignment.course_code.in_(courses))
    removed = int(getattr(session.execute(q), "rowcount", 0) or 0)
    plan.stale = True
    plan.stale_reason = reason
    from app.modules.duty import service as duty  # local import: duty depends on this module

    duty.mark_stale(session, inst, f"Seating is out of date: {reason}", year)
    invalidate_prefix("seat:")
    return removed


# ---------------- lookups ----------------


def student_seats(session: Session, inst: int, usn: str) -> list[dict[str, Any]]:
    """Every seat of a student (block, room, building, row/col) with exam date/time. One joined query.
    Only returns seats from OPEN cycles; closed/archived cycles are hidden from portal users."""
    from app.models import ExamCycle, ExamCycleStatus, SeatingPlan

    q = (
        select(
            SeatAssignment.course_code,
            SeatAssignment.row,
            SeatAssignment.col,
            Block.block_no,
            Block.exam_date,
            Block.shift,
            Room.room_no,
            Building.name,
            Exam.start_time,
            Exam.end_time,
        )
        .join(Block, Block.id == SeatAssignment.block_id)
        .join(SeatingPlan, SeatingPlan.id == Block.plan_id)
        .join(
            ExamCycle,
            and_(
                ExamCycle.institution_id == SeatingPlan.institution_id,
                ExamCycle.academic_year == SeatingPlan.academic_year,
                ExamCycle.status == ExamCycleStatus.OPEN,
            ),
        )
        .join(Room, Room.id == Block.room_id)
        .join(Building, Building.id == Room.building_id)
        .outerjoin(
            Exam,
            and_(
                Exam.course_code == SeatAssignment.course_code,
                Exam.date == Block.exam_date,
                Exam.shift == Block.shift,
                Exam.institution_id == inst,
            ),
        )
        .where(SeatAssignment.usn == usn, SeatAssignment.institution_id == inst)
        .order_by(Block.exam_date, Block.shift)
    )
    return [
        {
            "course_code": c,
            "row": r,
            "col": col,
            "block_no": bn,
            "date": d.isoformat(),
            "shift": sh.value,
            "session": SHIFT_CODE[sh],
            "room_no": rn,
            "building": bname,
            "start_time": st.strftime("%H:%M") if st else None,
            "end_time": en.strftime("%H:%M") if en else None,
            "start_time_label": fmt_time(st) if st else None,
            "end_time_label": fmt_time(en) if en else None,
        }
        for c, r, col, bn, d, sh, rn, bname, st, en in session.execute(q)
    ]


def student_seats_cached(
    session: Session, inst: int, usn: str
) -> tuple[list[dict[str, Any]], bool]:
    """Redis-cached student lookup (key seat:<inst>:<usn>); invalidated on confirm/postpone/publish."""
    return cached_json(f"seat:{inst}:{usn}", lambda: student_seats(session, inst, usn), ttl_s=3600)


def list_blocks(session: Session, inst: int, d: date, shift: Shift) -> list[dict[str, Any]]:
    q = (
        select(
            Block.id,
            Block.block_no,
            Room.room_no,
            Building.name,
            Room.rows,
            Room.columns,
            func.count(SeatAssignment.id),
        )
        .join(Room, Room.id == Block.room_id)
        .join(Building, Building.id == Room.building_id)
        .outerjoin(SeatAssignment, SeatAssignment.block_id == Block.id)
        .where(Block.institution_id == inst, Block.exam_date == d, Block.shift == shift)
        .group_by(Block.id, Block.block_no, Room.room_no, Building.name, Room.rows, Room.columns)
        .order_by(Block.block_no)
    )
    return [
        {"id": i, "block_no": bn, "room_no": rn, "building": b, "rows": r, "cols": c, "students": n}
        for i, bn, rn, b, r, c, n in session.execute(q)
    ]


def block_grid(session: Session, inst: int, block_id: int) -> dict[str, Any]:
    row = session.execute(
        select(Block, Room, Building.name)
        .join(Room, Room.id == Block.room_id)
        .join(Building, Building.id == Room.building_id)
        .where(Block.id == block_id, Block.institution_id == inst)
    ).first()
    if row is None:
        raise LookupError("Block not found")
    blk, room, bname = row
    seats = session.execute(
        select(
            SeatAssignment.usn, SeatAssignment.course_code, SeatAssignment.row, SeatAssignment.col
        ).where(SeatAssignment.block_id == block_id)
    ).all()
    return {
        "id": blk.id,
        "block_no": blk.block_no,
        "date": blk.exam_date.isoformat(),
        "shift": blk.shift.value,
        "session": SHIFT_CODE[blk.shift],
        "room_no": room.room_no,
        "building": bname,
        "rows": room.rows,
        "cols": room.columns,
        "seats": [list(s) for s in seats],
    }


# ---------------- PDFs ----------------


def _pdf_blocks(grids: list[dict[str, Any]], display: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for g in grids:
        grid: list[list[dict[str, str] | None]] = [[None] * g["cols"] for _ in range(g["rows"])]
        for usn, course, r, c in g["seats"]:
            grid[r - 1][c - 1] = {"display_id": display.get(usn, usn), "course": course}
        out.append(
            {
                "block_no": g["block_no"],
                "room_no": g["room_no"],
                "building": g["building"],
                "count": len(g["seats"]),
                "courses": sorted({s[1] for s in g["seats"]}),
                "grid": grid,
            }
        )
    return out


def render_chart_pdf(
    grids: list[dict[str, Any]], display: dict[str, str], institution: str = "Exam Section"
) -> bytes:
    """display: usn -> SRN (or legacy USN) as printed on the chart. Build it with students.service.display_map."""
    first = grids[0]
    return get_renderer().render(
        "seating_chart",
        {
            "institution": institution,
            "date": first["date"],
            "session": first["session"],
            "blocks": _pdf_blocks(grids, display),
        },
    )


def pdf_job(session: Session, plan_id: int, d: date, shift: Shift) -> SeatingPlan:
    """Render the whole session's charts (all blocks) to Storage. Idempotent, retry-safe."""
    plan = session.get(SeatingPlan, plan_id)
    if plan is None or plan.status != PlanStatus.CONFIRMED:
        raise ValueError("Seating plan must be confirmed before charts are generated")
    key = skey(d, shift)
    pdfs = dict(plan.pdfs or {})
    pdfs[key] = {"status": "RUNNING"}
    plan.pdfs = pdfs
    session.commit()
    blocks = list_blocks(session, plan.institution_id, d, shift)
    if not blocks:
        plan.pdfs = {**pdfs, key: {"status": "FAILED", "error": "No blocks for that session"}}
        session.commit()
        return plan
    grids = [block_grid(session, plan.institution_id, b["id"]) for b in blocks]
    display = students_service.display_map(session, {u for g in grids for u, *_ in g["seats"]})
    stored = get_storage().save(
        f"seating/{plan.institution_id}/plan{plan.id}/{d.isoformat()}-{SHIFT_CODE[shift]}.pdf",
        render_chart_pdf(grids, display),
    )
    plan.pdfs = {**pdfs, key: {"status": "READY", "key": stored, "pages": len(grids)}}
    session.commit()
    return plan
