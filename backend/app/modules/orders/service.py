"""Formal orders (Phase 8): question paper setting, supervision duty, and valuation.

Inputs
  * SUPERVISION: the published duty roster; one order per faculty member, itemised by day and session timing.
  * QP_SETTING / VALUATION: `order_assignment` rows (course -> faculty) entered by the admin; one order per faculty
    member listing their courses (valuation adds the script count and exam date).

Generation (background job, `order_batch`)
  For every faculty member the order's details plus the effective template are hashed. Unchanged -> nothing happens.
  Changed -> the previous order is SUPERSEDED and a new revision is created (same number with -R<n>). Faculty who no
  longer qualify -> their order is SUPERSEDED (and they are told if it had been issued). Then every new order's PDF is
  rendered and stored. The job is idempotent and safe to retry: a rerun only renders what is still GENERATING/FAILED.

Issue -> ISSUED and an `ORDER_ISSUED` notification through the notification layer (once per order).
Viewed -> the first download by the faculty member sets VIEWED (admin downloads do not count).
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from datetime import UTC, date, datetime, time
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.rules_store import load_rules
from app.core.storage import get_storage
from app.core.timefmt import fmt_time, session_label
from app.models import (
    Block,
    Building,
    Course,
    CourseRegistration,
    DutyAssignment,
    DutyPlan,
    DutyPlanStatus,
    Exam,
    Institution,
    Notification,
    Order,
    OrderAssignment,
    OrderBatch,
    OrderTemplate,
    OrderType,
    Role,
    Room,
    Shift,
    User,
)
from app.modules.audit import service as audit
from app.modules.orders import templates as T
from app.modules.timetable.params import course_params

CODE = {OrderType.SUPERVISION: "SUP", OrderType.QP_SETTING: "QPS", OrderType.VALUATION: "VAL"}
SHIFT_CODE = {Shift.MORNING: "FN", Shift.AFTERNOON: "AN"}
DUTY_LABEL = {
    "DCS": "DCS",
    "SQUAD": "Squad",
    "RELIEVER": "Reliever",
    "SUPERVISOR": "Room supervisor",
}
ACTIVE = ("GENERATING", "GENERATED", "ISSUED", "VIEWED", "FAILED")


class OrderError(Exception):
    """Invalid request for the current state (HTTP 409)."""


def _now() -> datetime:
    return datetime.now(UTC)


def _d(x: date) -> str:
    return x.strftime("%d %b %Y")


def _t(x: time | None) -> str:
    return x.strftime("%H:%M") if x else ""


# ---------------------------------------------------------------- assignments (QP setting / valuation)


def list_assignments(
    session: Session, inst: int, year: str, otype: OrderType
) -> list[dict[str, Any]]:
    q = (
        select(OrderAssignment, User.name, User.department, Course.name)
        .join(User, User.id == OrderAssignment.faculty_id)
        .join(Course, Course.course_code == OrderAssignment.course_code)
        .where(
            OrderAssignment.institution_id == inst,
            OrderAssignment.academic_year == year,
            OrderAssignment.order_type == otype,
        )
        .order_by(OrderAssignment.course_code, User.name)
    )
    return [
        {
            "id": a.id,
            "course_code": a.course_code,
            "course_name": cname,
            "faculty_id": a.faculty_id,
            "faculty": fname,
            "department": dept,
            "due_date": a.due_date.isoformat() if a.due_date else None,
            "remarks": a.remarks,
        }
        for a, fname, dept, cname in session.execute(q)
    ]


def add_assignment(
    session: Session,
    user: User,
    year: str,
    otype: OrderType,
    course: str,
    faculty_id: int,
    due: date | None,
    remarks: str | None,
) -> dict[str, Any]:
    if otype == OrderType.SUPERVISION:
        raise ValueError(
            "Supervision orders come from the published duty roster, not from assignments"
        )
    c = session.get(Course, course.upper())
    if c is None or c.institution_id != user.institution_id:
        raise LookupError(f"Course {course} not found")
    f = session.get(User, faculty_id)
    if (
        f is None
        or f.institution_id != user.institution_id
        or f.role != Role.FACULTY
        or not f.is_active
    ):
        raise LookupError("Faculty member not found")
    exists = session.scalar(
        select(OrderAssignment.id).where(
            OrderAssignment.institution_id == user.institution_id,
            OrderAssignment.academic_year == year,
            OrderAssignment.order_type == otype,
            OrderAssignment.course_code == c.course_code,
            OrderAssignment.faculty_id == f.id,
        )
    )
    if exists:
        raise OrderError(f"{f.name} is already assigned to {c.course_code}")
    a = OrderAssignment(
        institution_id=user.institution_id,
        academic_year=year,
        order_type=otype,
        course_code=c.course_code,
        faculty_id=f.id,
        due_date=due,
        remarks=(remarks or "").strip() or None,
    )
    session.add(a)
    session.flush()
    audit.record(
        session,
        user,
        "order.assignment_add",
        f"order_assignment:{a.id}",
        None,
        {"type": otype.value, "course": c.course_code, "faculty_id": f.id, "year": year},
    )
    session.commit()
    return {"id": a.id}


def remove_assignment(session: Session, user: User, aid: int) -> None:
    a = session.get(OrderAssignment, aid)
    if a is None or a.institution_id != user.institution_id:
        raise LookupError("Assignment not found")
    audit.record(
        session,
        user,
        "order.assignment_remove",
        f"order_assignment:{a.id}",
        {"type": a.order_type.value, "course": a.course_code, "faculty_id": a.faculty_id},
        None,
    )
    session.delete(a)
    session.commit()


# ---------------------------------------------------------------- details per faculty


def _published_plan(session: Session, inst: int, year: str) -> DutyPlan | None:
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


def _supervision(session: Session, inst: int, year: str) -> dict[int, dict[str, Any]]:
    plan = _published_plan(session, inst, year)
    if plan is None:
        return {}
    times = {
        (d, sh): (st, en)
        for d, sh, st, en in session.execute(
            select(Exam.date, Exam.shift, func.min(Exam.start_time), func.max(Exam.end_time))
            .where(Exam.institution_id == inst, Exam.academic_year == year)
            .group_by(Exam.date, Exam.shift)
        )
    }
    rows = session.execute(
        select(DutyAssignment, Block.block_no, Room.room_no, Building.name)
        .outerjoin(Block, Block.id == DutyAssignment.block_id)
        .outerjoin(Room, Room.id == Block.room_id)
        .outerjoin(Building, Building.id == Room.building_id)
        .where(DutyAssignment.plan_id == plan.id)
        .order_by(DutyAssignment.exam_date, DutyAssignment.shift, DutyAssignment.id)
    )
    out: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for (
        d,
        bno,
        rno,
        bname,
    ) in rows:
        st, en = times.get((d.exam_date, d.shift), (None, None))
        out[d.faculty_id].append(
            {
                "date": d.exam_date.isoformat(),
                "date_text": _d(d.exam_date),
                "day": d.exam_date.strftime("%A"),
                "session": SHIFT_CODE[d.shift],
                "session_label": session_label(d.shift),
                "start_time": _t(st),
                "end_time": _t(en),
                "start_time_label": fmt_time(st),
                "end_time_label": fmt_time(en),
                "duty_type": d.duty_type.value,
                "duty_label": DUTY_LABEL[d.duty_type.value],
                "block_no": bno,
                "room_no": rno,
                "building": bname,
                "scope": d.scope,
                "where": f"Block {bno} · {bname} {rno}"
                if bno is not None
                else (d.scope or "All blocks"),
            }
        )
    return {fid: {"duties": duties, "total_duties": len(duties)} for fid, duties in out.items()}


def _course_orders(
    session: Session, inst: int, year: str, otype: OrderType
) -> dict[int, dict[str, Any]]:
    cfg = load_rules(session, inst)
    rows = list(
        session.execute(
            select(OrderAssignment, Course)
            .join(Course, Course.course_code == OrderAssignment.course_code)
            .where(
                OrderAssignment.institution_id == inst,
                OrderAssignment.academic_year == year,
                OrderAssignment.order_type == otype,
            )
            .order_by(OrderAssignment.course_code)
        )
    )
    if not rows:
        return {}
    codes = {a.course_code for a, _ in rows}
    students = dict(
        session.execute(
            select(CourseRegistration.course_code, func.count())
            .where(
                CourseRegistration.institution_id == inst,
                CourseRegistration.academic_year == year,
                CourseRegistration.status == "APPROVED",
                CourseRegistration.course_code.in_(codes),
            )
            .group_by(CourseRegistration.course_code)
        ).all()
    )
    evaluators: dict[str, int] = defaultdict(int)
    for a, _ in rows:
        evaluators[a.course_code] += 1
    exams = {
        e.course_code: e
        for e in session.scalars(
            select(Exam).where(
                Exam.institution_id == inst, Exam.academic_year == year, Exam.course_code.in_(codes)
            )
        )
    }
    out: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for a, c in rows:
        hours, marks = course_params(c.credits, c.is_design, c.marks, cfg)[:2]
        e = exams.get(c.course_code)
        n = int(students.get(c.course_code, 0))
        out[a.faculty_id].append(
            {
                "course_code": c.course_code,
                "course_name": c.name,
                "department": c.department,
                "credits": c.credits,
                "max_marks": marks,
                "duration": f"{hours:g} h",
                "due_date": _d(a.due_date) if a.due_date else "",
                "remarks": a.remarks or "",
                "scripts": math.ceil(n / evaluators[c.course_code]) if n else 0,
                "exam_date": _d(e.date) if e else "",
            }
        )
    result: dict[int, dict[str, Any]] = {}
    for fid, courses in out.items():
        d: dict[str, Any] = {"courses": courses, "total": len(courses)}
        if otype == OrderType.VALUATION:
            d["total_scripts"] = sum(x["scripts"] for x in courses)
        result[fid] = d
    return result


def desired_details(
    session: Session, inst: int, year: str, otype: OrderType
) -> dict[int, dict[str, Any]]:
    if otype == OrderType.SUPERVISION:
        return _supervision(session, inst, year)
    return _course_orders(session, inst, year, otype)


def _common(session: Session, inst: int, year: str) -> dict[str, Any]:
    cfg = load_rules(session, inst)
    name = session.scalar(select(Institution.name).where(Institution.id == inst)) or "Exam Section"
    signatory = (
        cfg["orders.signatory_name"]
        or session.scalar(
            select(User.name)
            .where(
                User.institution_id == inst, User.is_principal.is_(True), User.is_active.is_(True)
            )
            .limit(1)
        )
        or "Principal"
    )
    return {
        "institution": name,
        "college": {"name": name, "address": cfg["orders.college_address"]},
        "academic_year": year,
        "signatory": {"name": signatory, "title": cfg["orders.signatory_title"]},
        "reference_prefix": cfg["orders.reference_prefix"],
        "report_minutes_before": int(cfg["orders.report_minutes_before"]),
    }


def _faculty(u: User) -> dict[str, Any]:
    return {
        "name": u.name,
        "department": u.department or "",
        "email": u.email,
        "years": u.years_of_experience,
        "is_hod": u.is_hod,
        "is_dean": u.is_dean,
        "is_phd": u.is_phd,
    }


def _hash(details: dict[str, Any], common: dict[str, Any], fac: dict[str, Any], th: str) -> str:
    blob = json.dumps({"d": details, "c": common, "f": fac, "t": th}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


def context(order: Order, common: dict[str, Any], fac: dict[str, Any]) -> dict[str, Any]:
    issued = order.issued_at or order.created_at or _now()
    return {
        **common,
        **(order.details or {}),
        "faculty": fac,
        "order_no": order.order_no,
        "revision": order.revision,
        "revised": order.revision > 0,
        "issue_date": _d(issued.date()),
    }


# ---------------------------------------------------------------- generation


def _next_seq(session: Session, inst: int, year: str, otype: OrderType) -> int:
    nos = session.scalars(
        select(Order.order_no).where(
            Order.institution_id == inst,
            Order.academic_year == year,
            Order.type == otype,
            Order.revision == 0,
        )
    )
    best = 0
    for no in nos:
        try:
            best = max(best, int(str(no).rsplit("/", 1)[-1]))
        except ValueError:
            continue
    return best + 1


def start_batch(session: Session, user: User, year: str, otype: OrderType) -> OrderBatch:
    inst = user.institution_id
    running = session.scalar(
        select(OrderBatch.id).where(
            OrderBatch.institution_id == inst,
            OrderBatch.academic_year == year,
            OrderBatch.order_type == otype,
            OrderBatch.status.in_(("PENDING", "RUNNING")),
        )
    )
    if running:
        raise OrderError(f"Generation #{running} for these orders is still running")
    if otype == OrderType.SUPERVISION and _published_plan(session, inst, year) is None:
        raise OrderError("Publish the duty roster first: supervision orders are built from it")
    if otype != OrderType.SUPERVISION and not session.scalar(
        select(OrderAssignment.id)
        .where(
            OrderAssignment.institution_id == inst,
            OrderAssignment.academic_year == year,
            OrderAssignment.order_type == otype,
        )
        .limit(1)
    ):
        raise OrderError("Add at least one course assignment first")
    b = OrderBatch(
        institution_id=inst,
        academic_year=year,
        order_type=otype,
        status="PENDING",
        total=0,
        done=0,
        failed=0,
        created=0,
        superseded=0,
        unchanged=0,
        created_by=user.id,
    )
    session.add(b)
    session.flush()
    audit.record(
        session,
        user,
        "order.generate",
        f"order_batch:{b.id}",
        None,
        {"type": otype.value, "year": year},
    )
    session.commit()
    return b


def _withdraw_notice(session: Session, o: Order) -> None:
    session.add(
        Notification(
            institution_id=o.institution_id,
            user_id=o.faculty_id,
            type="ORDER_WITHDRAWN",
            payload={
                "order_id": o.id,
                "order_no": o.order_no,
                "title": f"Order withdrawn: {o.order_no}",
                "text": f"{T.TITLE[o.type]} {o.order_no} no longer applies and has been withdrawn.",
            },
            status="PENDING",
            idempotency_key=f"order-withdrawn:{o.id}",
        )
    )


def run_batch(session: Session, batch_id: int) -> OrderBatch:
    """The background job: plan (hash compare), then render every order still GENERATING. Idempotent."""
    b = session.get(OrderBatch, batch_id)
    if b is None:
        raise LookupError("Batch not found")
    if b.status == "DONE":
        return b
    b.status = "RUNNING"
    session.commit()
    inst, year, otype = b.institution_id, b.academic_year, b.order_type
    try:
        srcs = T.sources(session, inst)
        th = T.template_hash(srcs, otype)
        common = _common(session, inst, year)
        desired = desired_details(session, inst, year, otype)
        users = {
            u.id: u for u in session.scalars(select(User).where(User.id.in_(set(desired) | {0})))
        }
        current = {
            o.faculty_id: o
            for o in session.scalars(
                select(Order)
                .where(
                    Order.institution_id == inst,
                    Order.academic_year == year,
                    Order.type == otype,
                    Order.status.in_(ACTIVE),
                )
                .order_by(Order.id)
            )
        }
        seq = _next_seq(session, inst, year, otype)
        prefix = common["reference_prefix"]
        for fid, details in sorted(desired.items()):
            u = users.get(fid)
            if u is None:
                continue
            h = _hash(details, common, _faculty(u), th)
            cur = current.get(fid)
            if cur is not None and cur.content_hash == h:
                if cur.status == "FAILED":
                    cur.status, cur.error, cur.batch_id = (
                        "GENERATING",
                        None,
                        b.id,
                    )  # retry the render
                else:
                    b.unchanged += 1
                continue
            if cur is not None:
                cur.status = "SUPERSEDED"
                b.superseded += 1
                base = str(cur.order_no).split("-R")[0]
                rev = cur.revision + 1
                no = f"{base}-R{rev}"
            else:
                rev, no = 0, f"{prefix}/{year}/{CODE[otype]}/{seq:04d}"
                seq += 1
            session.add(
                Order(
                    institution_id=inst,
                    type=otype,
                    faculty_id=fid,
                    status="GENERATING",
                    academic_year=year,
                    order_no=no,
                    revision=rev,
                    details=details,
                    content_hash=h,
                    batch_id=b.id,
                )
            )
            b.created += 1
        for fid, cur in current.items():
            if fid not in desired:
                if cur.status in ("ISSUED", "VIEWED"):
                    _withdraw_notice(session, cur)
                cur.status = "SUPERSEDED"
                b.superseded += 1
        session.commit()
        todo = list(
            session.scalars(
                select(Order)
                .where(
                    Order.institution_id == inst,
                    Order.academic_year == year,
                    Order.type == otype,
                    Order.status == "GENERATING",
                )
                .order_by(Order.id)
            )
        )
        b.total = len(todo)
        session.commit()
        storage = get_storage()
        users = {
            u.id: u
            for u in session.scalars(
                select(User).where(User.id.in_({o.faculty_id for o in todo} | {0}))
            )
        }
        for o in todo:
            try:
                pdf = T.render_pdf(srcs, otype, context(o, common, _faculty(users[o.faculty_id])))
                o.pdf_path = storage.save(
                    f"orders/{inst}/{year}/{otype.value.lower()}/{o.id}.pdf", pdf
                )
                o.status, o.error = "GENERATED", None
                b.done += 1
            except Exception as exc:  # one bad order must not stop the batch
                o.status, o.error = "FAILED", f"{exc.__class__.__name__}: {exc}"[:300]
                b.failed += 1
            session.commit()
        b.status = "DONE"
        session.commit()
    except Exception as exc:
        session.rollback()
        failed = session.get(OrderBatch, batch_id)
        if failed is not None:
            failed.status, failed.error = "FAILED", f"{exc.__class__.__name__}: {exc}"[:300]
            session.commit()
        raise
    return b


def batch_out(b: OrderBatch) -> dict[str, Any]:
    pct = 100 if b.status == "DONE" else int(100 * (b.done + b.failed) / b.total) if b.total else 5
    return {
        "id": b.id,
        "academic_year": b.academic_year,
        "order_type": b.order_type.value,
        "status": b.status,
        "total": b.total,
        "done": b.done,
        "failed": b.failed,
        "created": b.created,
        "superseded": b.superseded,
        "unchanged": b.unchanged,
        "progress": pct,
        "error": b.error,
    }


# ---------------------------------------------------------------- issue and view


def issue(session: Session, user: User, year: str, otype: OrderType) -> dict[str, int]:
    """Issue every GENERATED order of the type: status ISSUED and one ORDER_ISSUED notification each (idempotent)."""
    orders = list(
        session.scalars(
            select(Order).where(
                Order.institution_id == user.institution_id,
                Order.academic_year == year,
                Order.type == otype,
                Order.status == "GENERATED",
            )
        )
    )
    now = _now()
    for o in orders:
        o.status, o.issued_at = "ISSUED", now
        title = f"{'Revised order' if o.revision else 'New order'}: {T.TITLE[otype].removesuffix(' order')}"
        session.add(
            Notification(
                institution_id=o.institution_id,
                user_id=o.faculty_id,
                type="ORDER_ISSUED",
                payload={
                    "order_id": o.id,
                    "order_no": o.order_no,
                    "order_type": otype.value,
                    "revision": o.revision,
                    "title": title,
                    "text": f"Order {o.order_no} is ready. Download it from My orders in the faculty portal.",
                },
                status="PENDING",
                idempotency_key=f"order-issued:{o.id}",
            )
        )
    audit.record(
        session, user, "order.issue", f"orders:{year}:{otype.value}", None, {"issued": len(orders)}
    )
    session.commit()
    return {"issued": len(orders)}


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def _row(o: Order, names: dict[int, tuple[str, str | None]]) -> dict[str, Any]:
    nm = names.get(o.faculty_id, ("?", None))
    return {
        "id": o.id,
        "type": o.type.value,
        "order_no": o.order_no,
        "revision": o.revision,
        "status": o.status,
        "faculty_id": o.faculty_id,
        "faculty": nm[0],
        "department": nm[1],
        "created_at": _iso(o.created_at),
        "issued_at": _iso(o.issued_at),
        "viewed_at": _iso(o.viewed_at),
        "error": o.error,
        "items": len((o.details or {}).get("duties") or (o.details or {}).get("courses") or []),
    }


def admin_list(
    session: Session,
    inst: int,
    year: str,
    otype: OrderType,
    status: str | None,
    q: str | None,
    page: int,
    size: int,
) -> dict[str, Any]:
    base = select(Order).where(
        Order.institution_id == inst, Order.academic_year == year, Order.type == otype
    )
    if status:
        base = base.where(Order.status == status)
    else:
        base = base.where(Order.status != "SUPERSEDED")
    if q:
        base = base.where(
            Order.faculty_id.in_(
                select(User.id).where(or_(User.name.ilike(f"%{q}%"), User.email.ilike(f"%{q}%")))
            )
        )
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = list(
        session.scalars(base.order_by(Order.order_no).offset((page - 1) * size).limit(size))
    )
    names = dict(
        (uid, (n, d))
        for uid, n, d in session.execute(
            select(User.id, User.name, User.department).where(
                User.id.in_({o.faculty_id for o in rows} | {0})
            )
        )
    )
    counts = dict(
        session.execute(
            select(Order.status, func.count())
            .where(Order.institution_id == inst, Order.academic_year == year, Order.type == otype)
            .group_by(Order.status)
        ).all()
    )
    latest = session.scalar(
        select(OrderBatch)
        .where(
            OrderBatch.institution_id == inst,
            OrderBatch.academic_year == year,
            OrderBatch.order_type == otype,
        )
        .order_by(OrderBatch.id.desc())
        .limit(1)
    )
    return {
        "counts": {s: int(counts.get(s, 0)) for s in (*ACTIVE, "SUPERSEDED")},
        "total": total,
        "page": page,
        "size": size,
        "items": [_row(o, names) for o in rows],
        "batch": batch_out(latest) if latest else None,
    }


def my_orders(session: Session, user: User) -> list[dict[str, Any]]:
    rows = list(
        session.scalars(
            select(Order)
            .where(Order.faculty_id == user.id, Order.status.in_(("ISSUED", "VIEWED")))
            .order_by(Order.issued_at.desc(), Order.id.desc())
        )
    )
    out = []
    for o in rows:
        r = _row(o, {user.id: (user.name, user.department)})
        r["title"] = T.TITLE[o.type]
        r["academic_year"] = o.academic_year
        out.append(r)
    return out


def _pdf(o: Order) -> bytes:
    if not o.pdf_path:
        raise OrderError("The PDF for this order is not ready")
    return get_storage().load(o.pdf_path)


def download_own(session: Session, user: User, oid: int) -> tuple[bytes, str]:
    o = session.get(Order, oid)
    if o is None or o.faculty_id != user.id or o.status not in ("ISSUED", "VIEWED"):
        raise LookupError("Order not found")
    data = _pdf(o)
    if o.status == "ISSUED":
        o.status, o.viewed_at = "VIEWED", _now()
        session.commit()
    return data, f"{str(o.order_no).replace('/', '-')}.pdf"


def download_admin(session: Session, inst: int, oid: int) -> tuple[bytes, str]:
    o = session.get(Order, oid)
    if o is None or o.institution_id != inst:
        raise LookupError("Order not found")
    return _pdf(o), f"{str(o.order_no).replace('/', '-')}.pdf"


def preview(
    session: Session, user: User, year: str, otype: OrderType, faculty_id: int | None
) -> bytes:
    """Render one order with the current templates and data, without saving anything (sample data if none yet)."""
    inst = user.institution_id
    srcs = T.sources(session, inst)
    desired = desired_details(session, inst, year, otype)
    fid = faculty_id if faculty_id in desired else next(iter(sorted(desired)), None)
    if fid is None:
        return T.render_pdf(srcs, otype, T.sample_context(otype))
    u = session.get(User, fid)
    assert u is not None
    common = _common(session, inst, year)
    fake = Order(
        type=otype,
        faculty_id=fid,
        order_no=f"{common['reference_prefix']}/{year}/{CODE[otype]}/PREVIEW",
        revision=0,
        details=desired[fid],
    )
    return T.render_pdf(srcs, otype, context(fake, common, _faculty(u)))


# ---------------------------------------------------------------- template management


def list_templates(session: Session, inst: int) -> list[dict[str, Any]]:
    over = T.overrides(session, inst)
    names = dict(
        session.execute(
            select(User.id, User.name).where(
                User.id.in_({o.updated_by for o in over.values() if o.updated_by} | {0})
            )
        ).all()
    )
    used = {
        "base": "all orders",
        "supervision": "supervision",
        "qp_setting": "question paper setting",
        "valuation": "valuation",
    }
    out = []
    for n in T.NAMES:
        o = over.get(n)
        out.append(
            {
                "name": n,
                "used_by": used[n],
                "source": "custom" if o else "default",
                "updated_at": o.updated_at.isoformat() if o and o.updated_at else None,
                "updated_by": names.get(o.updated_by) if o and o.updated_by else None,
                "bytes": len((o.content if o else T.default_source(n)).encode()),
            }
        )
    return out


def get_template(session: Session, inst: int, name: str) -> dict[str, Any]:
    if name not in T.NAMES:
        raise LookupError("Unknown template")
    over = T.overrides(session, inst).get(name)
    return {
        "name": name,
        "source": "custom" if over else "default",
        "content": over.content if over else T.default_source(name),
        "default": T.default_source(name),
    }


def save_template(session: Session, user: User, name: str, content: str) -> dict[str, Any]:
    """Validate, then store the admin's replacement. Takes effect at the next generation (no code change)."""
    T.validate(session, user.institution_id, name, content)
    row = session.scalar(
        select(OrderTemplate).where(
            OrderTemplate.institution_id == user.institution_id, OrderTemplate.name == name
        )
    )
    before = hashlib.sha256((row.content if row else T.default_source(name)).encode()).hexdigest()[
        :12
    ]
    if row is None:
        session.add(
            OrderTemplate(
                institution_id=user.institution_id, name=name, content=content, updated_by=user.id
            )
        )
    else:
        row.content, row.updated_by = content, user.id
    audit.record(
        session,
        user,
        "order.template_replace",
        f"order_template:{name}",
        {"sha": before},
        {"sha": hashlib.sha256(content.encode()).hexdigest()[:12], "bytes": len(content.encode())},
    )
    session.commit()
    return {"name": name, "source": "custom"}


def reset_template(session: Session, user: User, name: str) -> dict[str, Any]:
    if name not in T.NAMES:
        raise LookupError("Unknown template")
    row = session.scalar(
        select(OrderTemplate).where(
            OrderTemplate.institution_id == user.institution_id, OrderTemplate.name == name
        )
    )
    if row is not None:
        audit.record(session, user, "order.template_reset", f"order_template:{name}", None, None)
        session.delete(row)
        session.commit()
    return {"name": name, "source": "default"}
