"""Notifications (Phase 7): reminder scheduling, send-time rendering, and the delivery dispatcher.

Reminders
  Two per exam per registered student (EXAM_REMINDER) and two per published duty (DUTY_REMINDER): the evening before
  at `notify.reminder_evening_hour` (default 18:00) and `notify.reminder_hours_before` (default 2) hours before the
  start, in `settings.timezone`. `reconcile_reminders()` makes the stored reminders match the current timetable and
  roster: it creates missing ones, cancels ones whose exam/duty moved or disappeared, and reactivates a cancelled one
  that applies again. It is idempotent and runs after every publish, reschedule, roster publish/clear (as a job).
  Reminders whose time has already passed are not created.

Content
  Built when the message is sent, not when it is scheduled, so it always shows the current seat (block, room,
  building) or duty location. A reminder whose exam moved or whose duty now belongs to someone else is cancelled at
  send time instead of being delivered (second line of defence behind reconcile).

Delivery
  `dispatch_due()` takes due messages in batches (`notify.batch_size` per run; the beat runs it every minute, which
  is the rate limit). Each message is claimed with a compare-and-set (PENDING/RETRY -> SENDING), so two workers never
  send the same message. Every configured channel is tried; channels that succeeded are remembered in
  `delivered_via`, so a retry only re-tries the channels that failed. Transient failures back off exponentially;
  after `notify.max_attempts` the message is dead-lettered (DEAD). A message stuck in SENDING (worker died) is
  released after 10 minutes.
"""

from __future__ import annotations

import logging
import time as _time
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, insert, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rules_store import load_rules
from app.core.timefmt import fmt_range, fmt_time, session_label
from app.models import (
    Block,
    Building,
    Course,
    CourseRegistration,
    DutyAssignment,
    DutyPlan,
    DutyPlanStatus,
    Exam,
    Notification,
    PushSubscription,
    Room,
    SeatAssignment,
    Shift,
    User,
)
from app.modules.notifications import providers as P

log = logging.getLogger(__name__)

EXAM_REMINDER, DUTY_REMINDER = "EXAM_REMINDER", "DUTY_REMINDER"
REMINDER_TYPES = (EXAM_REMINDER, DUTY_REMINDER)
OPEN = ("PENDING", "RETRY")
KINDS = ("eve", "pre")
SHIFT_CODE = {Shift.MORNING: "FN", Shift.AFTERNOON: "AN"}
DUTY_LABEL = {
    "DCS": "DCS",
    "SQUAD": "Squad",
    "RELIEVER": "Reliever",
    "SUPERVISOR": "Room supervisor",
}
STUCK_AFTER = timedelta(minutes=10)


def _now() -> datetime:
    """The clock. Tests replace this to travel in time."""
    return datetime.now(UTC)


def _tz() -> ZoneInfo:
    return ZoneInfo(settings.timezone)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)  # SQLite returns naive UTC


# ---------------------------------------------------------------- reminder times and keys


def reminder_times(day: date, start: time, cfg: dict[str, str]) -> dict[str, datetime]:
    """UTC send times for one exam/duty: evening before and N hours before the start (both computed locally)."""
    tz = _tz()
    eve_local = datetime.combine(
        day - timedelta(days=1), time(int(cfg["notify.reminder_evening_hour"]), 0), tz
    )
    pre_local = datetime.combine(day, start, tz) - timedelta(
        hours=float(cfg["notify.reminder_hours_before"])
    )
    return {"eve": eve_local.astimezone(UTC), "pre": pre_local.astimezone(UTC)}


def reminder_key(year: str, ref: str, kind: str, when: datetime, user_id: int) -> str:
    """Idempotency key of one reminder. Includes the send time, so a moved exam gets new keys (old ones cancelled)."""
    return f"rem:{year}:{ref}:{kind}:{when.strftime('%Y%m%dT%H%M')}:{user_id}"


def _session_starts(session: Session, inst: int, year: str) -> dict[tuple[date, Shift], time]:
    rows = session.execute(
        select(Exam.date, Exam.shift, func.min(Exam.start_time))
        .where(Exam.institution_id == inst, Exam.academic_year == year)
        .group_by(Exam.date, Exam.shift)
    )
    return {(d, sh): st for d, sh, st in rows}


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


def _desired(session: Session, inst: int, year: str, now: datetime) -> dict[str, dict[str, Any]]:
    """Every reminder that should exist right now: key -> row values."""
    cfg = load_rules(session, inst)
    out: dict[str, dict[str, Any]] = {}
    exams = list(
        session.scalars(select(Exam).where(Exam.institution_id == inst, Exam.academic_year == year))
    )
    if exams:
        by_course: dict[str, list[int]] = defaultdict(list)
        q = (
            select(CourseRegistration.course_code, User.id)
            .join(User, User.usn == CourseRegistration.usn)
            .where(
                CourseRegistration.institution_id == inst,
                CourseRegistration.academic_year == year,
                CourseRegistration.status == "APPROVED",
                User.is_active.is_(True),
            )
        )
        for code, uid in session.execute(q):
            by_course[code].append(uid)
        for e in exams:
            times = reminder_times(e.date, e.start_time, cfg)
            for kind, when in times.items():
                if when <= now:
                    continue
                for uid in by_course.get(e.course_code, []):
                    k = reminder_key(year, f"exam:{e.id}", kind, when, uid)
                    out[k] = {
                        "user_id": uid,
                        "type": EXAM_REMINDER,
                        "scheduled_for": when,
                        "payload": {
                            "academic_year": year,
                            "exam_id": e.id,
                            "kind": kind,
                            "at": when.isoformat(),
                        },
                    }
    plan = _published_plan(session, inst, year)
    if plan is not None:
        starts = _session_starts(session, inst, year)
        for d in session.scalars(select(DutyAssignment).where(DutyAssignment.plan_id == plan.id)):
            st = starts.get((d.exam_date, d.shift))
            if st is None:
                continue
            for kind, when in reminder_times(d.exam_date, st, cfg).items():
                if when <= now:
                    continue
                k = reminder_key(year, f"duty:{d.id}", kind, when, d.faculty_id)
                out[k] = {
                    "user_id": d.faculty_id,
                    "type": DUTY_REMINDER,
                    "scheduled_for": when,
                    "payload": {
                        "academic_year": year,
                        "duty_id": d.id,
                        "kind": kind,
                        "at": when.isoformat(),
                    },
                }
    return out


def reconcile_reminders(session: Session, inst: int, year: str) -> dict[str, int]:
    """Make stored reminders for `year` match the current timetable and roster. Idempotent. Commits."""
    now = _now()
    desired = _desired(session, inst, year, now)
    prefix = f"rem:{year}:"
    existing = {
        k: (nid, st)
        for nid, k, st in session.execute(
            select(Notification.id, Notification.idempotency_key, Notification.status).where(
                Notification.institution_id == inst, Notification.idempotency_key.like(prefix + "%")
            )
        )
    }
    stale = [nid for k, (nid, st) in existing.items() if st in OPEN and k not in desired]
    revive = [nid for k, (nid, st) in existing.items() if st == "CANCELLED" and k in desired]
    rows = [
        {"institution_id": inst, "status": "PENDING", "idempotency_key": k, **v}
        for k, v in desired.items()
        if k not in existing
    ]
    for i in range(0, len(stale), 1000):
        session.execute(
            update(Notification)
            .where(Notification.id.in_(stale[i : i + 1000]))
            .values(status="CANCELLED", last_error="superseded: exam or duty changed")
        )
    for i in range(0, len(revive), 1000):
        session.execute(
            update(Notification)
            .where(Notification.id.in_(revive[i : i + 1000]))
            .values(
                status="PENDING",
                attempts=0,
                last_error=None,
                next_attempt_at=None,
                delivered_via=None,
            )
        )
    for i in range(0, len(rows), 5000):
        session.execute(insert(Notification), rows[i : i + 5000])
    session.commit()
    return {
        "created": len(rows),
        "cancelled": len(stale),
        "reactivated": len(revive),
        "desired": len(desired),
    }


def reassign_duty_reminders(
    session: Session, duty: DutyAssignment, from_user: int, to_user: int, year: str
) -> int:
    """After a duty exchange: the original holder's open reminders for the duty stop; the new holder gets the same
    reminders (reactivating any cancelled earlier, e.g. after a swap back). Caller commits. Returns reminders moved."""
    moved = 0
    for n in session.scalars(
        select(Notification).where(
            Notification.user_id == from_user,
            Notification.type == DUTY_REMINDER,
            Notification.status.in_(OPEN),
        )
    ):
        if (n.payload or {}).get("duty_id") != duty.id:
            continue
        n.status, n.last_error = "CANCELLED", "duty handed over"
        when = _aware(n.scheduled_for)
        kind = (n.payload or {}).get("kind", "pre")
        if when is None:
            continue
        key = reminder_key(year, f"duty:{duty.id}", kind, when, to_user)
        again = session.scalar(select(Notification).where(Notification.idempotency_key == key))
        payload = {**(n.payload or {}), "reassigned_from": from_user}
        if again is None:
            session.add(
                Notification(
                    institution_id=n.institution_id,
                    user_id=to_user,
                    type=DUTY_REMINDER,
                    payload=payload,
                    scheduled_for=when,
                    status="PENDING",
                    idempotency_key=key,
                )
            )
        elif again.status not in OPEN and again.status != "SENT":
            again.status, again.attempts, again.last_error, again.delivered_via = (
                "PENDING",
                0,
                None,
                None,
            )
        moved += 1
    session.flush()
    return moved


# ---------------------------------------------------------------- rendering


def _fmt_day(d: date) -> str:
    return d.strftime("%a %d %b %Y")


def notification_text(ntype: str, p: dict[str, Any]) -> tuple[str, str]:
    """Title and body of an event notification from its payload (reminders are rendered by `render()`)."""
    if "message" in p:
        m = p["message"]
        return str(m.get("title", "")), str(m.get("body", ""))
    if ntype == "TIMETABLE_PUBLISHED":
        return (
            "Timetable published",
            f"The exam timetable for {p.get('academic_year', '')} is available.",
        )
    if ntype == "EXAM_RESCHEDULED":
        to = p.get("to") or {}
        when = f"{to.get('date', '')} {session_label(to.get('shift'))}".strip()
        return (
            f"{p.get('course_code', 'An exam')} rescheduled",
            f"Moved to {when}. Reason: {p.get('reason', '-')}",
        )
    if ntype == "registration.reminder":
        return (
            "Registration upload pending",
            f"Please upload {p.get('department', '')} registrations for {p.get('academic_year', '')}.",
        )
    if ntype.startswith("exchange.") or ntype.startswith("ORDER_"):
        return p.get("title", "Update"), p.get("text", "")
    if ntype == EXAM_REMINDER:
        return "Exam reminder", "Your exam details are in the student portal."
    if ntype == DUTY_REMINDER:
        return "Duty reminder", "Your duty details are in the faculty portal."
    return ntype.replace("_", " ").replace(".", " ").capitalize(), ""


def _render_exam(
    session: Session, n: Notification, user: User, cfg: dict[str, str]
) -> tuple[str, str] | None:
    p = n.payload or {}
    e = session.get(Exam, p.get("exam_id"))
    if e is None or user.usn is None:
        return None
    if reminder_times(e.date, e.start_time, cfg).get(p.get("kind", "")) != _aware(n.scheduled_for):
        return None  # the exam moved after this reminder was created
    name = (
        session.scalar(select(Course.name).where(Course.course_code == e.course_code))
        or e.course_code
    )
    seat = session.execute(
        select(Block.block_no, Room.room_no, Building.name, SeatAssignment.row, SeatAssignment.col)
        .join(Block, Block.id == SeatAssignment.block_id)
        .join(Room, Room.id == Block.room_id)
        .join(Building, Building.id == Room.building_id)
        .where(
            SeatAssignment.usn == user.usn,
            SeatAssignment.course_code == e.course_code,
            Block.exam_date == e.date,
            Block.shift == e.shift,
        )
    ).first()
    lead = (
        f"Exam in {cfg['notify.reminder_hours_before']} hours"
        if p.get("kind") == "pre"
        else "Exam tomorrow"
    )
    title = f"{lead}: {e.course_code}"
    when = f"{_fmt_day(e.date)}, {fmt_range(e.start_time, e.end_time)} ({session_label(e.shift)})"
    where = (
        f"Block {seat[0]}, room {seat[1]}, {seat[2]} building, row {seat[3]} seat {seat[4]}."
        if seat
        else "Your seat is not allocated yet; check the student portal before the exam."
    )
    return title, f"{name} ({e.course_code}). {when}. {where}"


def _render_duty(
    session: Session, n: Notification, user: User, cfg: dict[str, str]
) -> tuple[str, str] | None:
    p = n.payload or {}
    d = session.get(DutyAssignment, p.get("duty_id"))
    if d is None or d.faculty_id != user.id:
        return None  # handed over, or the roster was cleared
    plan = session.get(DutyPlan, d.plan_id) if d.plan_id else None
    if plan is None or plan.status != DutyPlanStatus.PUBLISHED:
        return None
    starts = _session_starts(session, n.institution_id, plan.academic_year)
    st = starts.get((d.exam_date, d.shift))
    if st is None or reminder_times(d.exam_date, st, cfg).get(p.get("kind", "")) != _aware(
        n.scheduled_for
    ):
        return None
    if d.block_id is not None:
        b = session.execute(
            select(Block.block_no, Room.room_no, Building.name)
            .join(Room, Room.id == Block.room_id)
            .join(Building, Building.id == Room.building_id)
            .where(Block.id == d.block_id)
        ).first()
        where = f"Block {b[0]}, room {b[1]}, {b[2]} building." if b else "See the faculty portal."
    else:
        where = f"{d.scope or 'All blocks of the session'}."
    label = DUTY_LABEL[d.duty_type.value]
    lead = (
        f"in {cfg['notify.reminder_hours_before']} hours" if p.get("kind") == "pre" else "tomorrow"
    )
    return (
        f"Duty {lead}: {label}",
        f"{label}, {_fmt_day(d.exam_date)} {session_label(d.shift)} (starts {fmt_time(st)}). {where}",
    )


def render(
    session: Session, n: Notification, user: User, cfg: dict[str, str]
) -> tuple[str, str] | None:
    """Title and body for sending now, or None if the message no longer applies (cancel it)."""
    if n.type == EXAM_REMINDER:
        return _render_exam(session, n, user, cfg)
    if n.type == DUTY_REMINDER:
        return _render_duty(session, n, user, cfg)
    return notification_text(n.type, n.payload or {})


def _link(n: Notification, user: User) -> str:
    base = settings.app_base_url.rstrip("/")
    path = {"STUDENT": "/student", "FACULTY": "/faculty", "STAFF": "/staff", "ADMIN": "/admin"}.get(
        user.role.value, "/"
    )
    if n.type.startswith("exchange.") and user.is_principal:
        path = "/admin/exchanges"
    if n.type.startswith("ORDER_"):
        path = "/faculty#orders"
    return base + path


# ---------------------------------------------------------------- dispatcher


def _release_stuck(session: Session, now: datetime) -> int:
    res = session.execute(
        update(Notification)
        .where(Notification.status == "SENDING", Notification.claimed_at < now - STUCK_AFTER)
        .values(status="RETRY", next_attempt_at=now)
        .execution_options(synchronize_session=False)
    )
    return int(res.rowcount or 0)  # type: ignore[attr-defined]


def _due_ids(session: Session, now: datetime, limit: int) -> list[int]:
    q = (
        select(Notification.id)
        .where(
            Notification.status.in_(OPEN),
            or_(Notification.scheduled_for.is_(None), Notification.scheduled_for <= now),
            or_(Notification.next_attempt_at.is_(None), Notification.next_attempt_at <= now),
        )
        .order_by(
            Notification.scheduled_for.is_(None).desc(), Notification.scheduled_for, Notification.id
        )
        .limit(limit)
    )
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        q = q.with_for_update(skip_locked=True)
    return list(session.scalars(q))


def _claim(session: Session, nid: int, now: datetime) -> bool:
    res = session.execute(
        update(Notification)
        .where(Notification.id == nid, Notification.status.in_(OPEN))
        .values(status="SENDING", claimed_at=now)
        .execution_options(synchronize_session=False)
    )
    return bool(res.rowcount)  # type: ignore[attr-defined]


def deliver_one(session: Session, n: Notification, now: datetime, cfg: dict[str, str]) -> str:
    """Send one claimed message on every configured channel; returns the new status. Caller commits."""
    user = session.get(User, n.user_id)
    content = render(session, n, user, cfg) if user is not None and user.is_active else None
    if content is None:
        n.status, n.last_error = "CANCELLED", "no longer applies (moved, handed over or cleared)"
        return n.status
    assert user is not None  # content is None when the user is missing
    title, body = content
    msg = P.Outbound(
        notification_id=n.id,
        user_id=n.user_id,
        email=user.email,
        name=user.name,
        title=title,
        body=body,
        url=_link(n, user),
        key=n.idempotency_key or str(n.id),
    )
    done = set(filter(None, (n.delivered_via or "").split(",")))
    errors: list[str] = []
    permanent = False
    for prov in P.configured():
        if prov.name in done:
            continue
        try:
            prov.send(session, msg)
            done.add(prov.name)
        except P.PermanentError as exc:
            permanent = True
            errors.append(f"{prov.name}: {exc}")
        except P.TransientError as exc:
            errors.append(f"{prov.name}: {exc}")
        except Exception as exc:  # a provider bug must not stop the batch; treat as transient
            log.exception("provider %s failed", prov.name)
            errors.append(f"{prov.name}: {exc.__class__.__name__}")
    n.delivered_via = ",".join(sorted(done)) or None
    n.payload = {**(n.payload or {}), "message": {"title": title, "body": body}}
    n.attempts = (n.attempts or 0) + 1
    if not errors:
        n.status, n.sent_at, n.last_error, n.next_attempt_at = "SENT", now, None, None
        return n.status
    n.last_error = "; ".join(errors)[:300]
    if permanent or n.attempts >= int(cfg["notify.max_attempts"]):
        n.status = "DEAD"
    else:
        n.status = "RETRY"
        n.next_attempt_at = now + timedelta(
            seconds=int(cfg["notify.retry_base_seconds"]) * 2 ** (n.attempts - 1)
        )
    return n.status


def dispatch_due(
    session: Session, inst: int | None = None, now: datetime | None = None, limit: int | None = None
) -> dict[str, int]:
    """Send everything that is due (one batch). Safe to run concurrently and repeatedly."""
    now = now or _now()
    cfg = load_rules(session, inst or 1)
    batch = limit or int(cfg["notify.batch_size"])
    released = _release_stuck(session, now)
    ids = _due_ids(session, now, batch)
    session.commit()
    stats: dict[str, int] = defaultdict(int)
    stats["released"] = released
    for nid in ids:
        if not _claim(session, nid, now):
            stats["skipped"] += 1
            continue
        session.commit()  # the claim is visible to other workers before we send
        n = session.get(Notification, nid)
        assert n is not None
        try:
            stats[deliver_one(session, n, now, cfg)] += 1
        except Exception:
            log.exception("dispatch failed for notification %s", nid)
            session.rollback()
            session.execute(
                update(Notification)
                .where(Notification.id == nid)
                .values(status="RETRY", next_attempt_at=now + timedelta(minutes=1))
            )
            stats["RETRY"] += 1
        session.commit()
        _time.sleep(0)  # cooperative yield; the per-run batch size is the rate limit
    return dict(stats)


def retry(session: Session, nid: int, inst: int) -> Notification:
    """Admin: put a DEAD (or waiting RETRY) message back in the queue now."""
    n = session.get(Notification, nid)
    if n is None or n.institution_id != inst:
        raise LookupError("Notification not found")
    if n.status not in ("DEAD", "RETRY"):
        raise ValueError("Only failed messages can be retried")
    n.status, n.attempts, n.next_attempt_at, n.last_error = "PENDING", 0, None, None
    session.commit()
    return n


# ---------------------------------------------------------------- read models


def _row(n: Notification, names: dict[int, tuple[str, str]] | None = None) -> dict[str, Any]:
    title, body = notification_text(n.type, n.payload or {})
    out = {
        "id": n.id,
        "type": n.type,
        "title": title,
        "text": body,
        "status": n.status,
        "created_at": n.created_at.isoformat() if n.created_at else None,
        "scheduled_for": _aware(n.scheduled_for).isoformat() if n.scheduled_for else None,  # type: ignore[union-attr]
        "sent_at": _aware(n.sent_at).isoformat() if n.sent_at else None,  # type: ignore[union-attr]
        "read": n.read_at is not None,
    }
    if names is not None:
        nm = names.get(n.user_id, ("?", ""))
        out |= {
            "user_id": n.user_id,
            "user": nm[0],
            "email": nm[1],
            "attempts": n.attempts,
            "last_error": n.last_error,
            "delivered_via": n.delivered_via,
            "next_attempt_at": _aware(n.next_attempt_at).isoformat() if n.next_attempt_at else None,  # type: ignore[union-attr]
        }
    return out


def my_notifications(
    session: Session, user: User, limit: int, academic_year: str | None = None
) -> dict[str, Any]:
    """What the user can see: messages already due (future reminders and cancelled ones are hidden).

    When academic_year is provided, only notifications whose payload contains that academic_year
    are returned — PLUS cycle-history notifications (cycle.closed, cycle.archived) which are
    always shown regardless of year so the user knows why a cycle disappeared.
    """
    now = _now()

    # Notification types that are always shown regardless of academic_year filter
    # (cycle history notifications explain why data disappeared)
    ALWAYS_SHOW_TYPES = ("cycle.closed", "cycle.archived")

    visible = (
        (Notification.user_id == user.id)
        & (Notification.status != "CANCELLED")
        & or_(Notification.scheduled_for.is_(None), Notification.scheduled_for <= now)
    )

    if academic_year:
        # Show notifications for this academic year OR cycle-history types (always visible)
        year_filter = or_(
            Notification.type.in_(ALWAYS_SHOW_TYPES),
            Notification.payload["academic_year"].as_string() == academic_year,
        )
        visible = visible & year_filter

    rows = session.scalars(
        select(Notification).where(visible).order_by(Notification.id.desc()).limit(limit)
    )
    unread = (
        session.scalar(
            select(func.count())
            .select_from(Notification)
            .where(visible, Notification.read_at.is_(None))
        )
        or 0
    )
    return {"items": [_row(n) for n in rows], "unread": unread}


def mark_read(session: Session, user: User) -> int:
    now = _now()
    res = session.execute(
        update(Notification)
        .where(
            Notification.user_id == user.id,
            Notification.read_at.is_(None),
            or_(Notification.scheduled_for.is_(None), Notification.scheduled_for <= now),
        )
        .values(read_at=now)
        .execution_options(synchronize_session=False)
    )
    session.commit()
    return int(res.rowcount or 0)  # type: ignore[attr-defined]


def inbox(
    session: Session,
    inst: int,
    status: str | None,
    ntype: str | None,
    q: str | None,
    page: int,
    size: int,
) -> dict[str, Any]:
    """Dev inbox / delivery log for admins: every message with its delivery state."""
    base = select(Notification).where(Notification.institution_id == inst)
    if status:
        base = base.where(Notification.status == status)
    if ntype:
        base = base.where(Notification.type == ntype)
    if q:
        ids = select(User.id).where(
            or_(User.name.ilike(f"%{q}%"), User.email.ilike(f"%{q}%"), User.usn.ilike(f"%{q}%"))
        )
        base = base.where(Notification.user_id.in_(ids))
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = list(
        session.scalars(base.order_by(Notification.id.desc()).offset((page - 1) * size).limit(size))
    )
    names = (
        {
            uid: (nm, em)
            for uid, nm, em in session.execute(
                select(User.id, User.name, User.email).where(User.id.in_({n.user_id for n in rows}))
            )
        }
        if rows
        else {}
    )
    counts = dict(
        session.execute(
            select(Notification.status, func.count())
            .where(Notification.institution_id == inst)
            .group_by(Notification.status)
        ).all()
    )
    due = (
        session.scalar(
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.institution_id == inst,
                Notification.status.in_(OPEN),
                or_(Notification.scheduled_for.is_(None), Notification.scheduled_for <= _now()),
            )
        )
        or 0
    )
    nxt = session.scalar(
        select(func.min(Notification.scheduled_for)).where(
            Notification.institution_id == inst,
            Notification.status.in_(OPEN),
            Notification.scheduled_for > _now(),
        )
    )
    return {
        "counts": {
            s: int(counts.get(s, 0))
            for s in ("PENDING", "SENDING", "RETRY", "SENT", "DEAD", "CANCELLED")
        },
        "due_now": due,
        "next_scheduled": _aware(nxt).isoformat() if nxt else None,  # type: ignore[union-attr]
        "providers": [p.name for p in P.configured()],
        "total": total,
        "page": page,
        "size": size,
        "items": [_row(n, names) for n in rows],
    }


# ---------------------------------------------------------------- web push subscriptions


def push_config() -> dict[str, Any]:
    names = [n.strip() for n in settings.notification_provider.split(",")]
    enabled = "webpush" in names and bool(settings.vapid_public_key)
    return {"enabled": enabled, "public_key": settings.vapid_public_key if enabled else None}


def subscribe(
    session: Session, user: User, endpoint: str, p256dh: str, auth: str, ua: str | None
) -> None:
    """Save (or move to this user) a browser subscription. Idempotent by endpoint."""
    s = session.scalar(select(PushSubscription).where(PushSubscription.endpoint == endpoint))
    if s is None:
        session.add(
            PushSubscription(
                institution_id=user.institution_id,
                user_id=user.id,
                endpoint=endpoint,
                p256dh=p256dh,
                auth=auth,
                user_agent=(ua or "")[:200],
            )
        )
    else:
        s.user_id, s.p256dh, s.auth = user.id, p256dh, auth
    session.commit()


def unsubscribe(session: Session, user: User, endpoint: str) -> int:
    s = session.scalar(
        select(PushSubscription).where(
            PushSubscription.endpoint == endpoint, PushSubscription.user_id == user.id
        )
    )
    if s is None:
        return 0
    session.delete(s)
    session.commit()
    return 1
