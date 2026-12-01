"""Duty exchange (Phase 6): a faculty member hands one published duty to a peer.

State machine (docs/WORKFLOWS.md, "Duty exchange"):

    PENDING_PEER --peer approves--> PEER_APPROVED --Principal approves--> APPROVED   (roster updated)
         |                               |
         +--peer rejects / withdrawn-----+--Principal rejects / withdrawn--> REJECTED

HODs and the Exam Section are not in the chain; only the Principal (ADMIN with is_principal) gives final approval.

Rules enforced at request time AND again at every approval (data may change in between):
  * the duty is the requester's, in the PUBLISHED roster, and not in the past;
  * the peer is another active FACULTY member, eligible for the duty type (DCS: Dean/HOD only; squad: senior or
    PhD; supervisor/reliever: anyone), not on approved leave that day, and free in that session
    (fewer than `duty.max_duties_per_shift` duties there);
  * at most one open request per duty: `duty_exchange.open_key` is UNIQUE, so two concurrent requests cannot both
    be stored.

Final approval runs in ONE transaction: compare-and-set the exchange (status must still be PEER_APPROVED), move the
duty row (faculty must still be the requester), patch the published plan's roster JSON and workload summary so every
screen shows the new assignee, move pending reminders to the peer, notify both parties, audit. If any step fails the
whole transaction rolls back.
"""

from collections import Counter
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.rules_store import load_rules
from app.core.timefmt import session_label
from app.models import (
    Block,
    Building,
    DutyAssignment,
    DutyExchange,
    DutyPlan,
    DutyPlanStatus,
    ExchangeStatus,
    FacultyLeave,
    Notification,
    Role,
    Room,
    User,
)
from app.modules.audit import service as audit
from app.modules.duty import engine as E
from app.modules.duty.service import duty_config

SHIFT_CODE = {"MORNING": "FN", "AFTERNOON": "AN"}
DUTY_LABEL = {
    "DCS": "DCS",
    "SQUAD": "Squad",
    "RELIEVER": "Reliever",
    "SUPERVISOR": "Room supervisor",
}
OPEN = (ExchangeStatus.PENDING_PEER, ExchangeStatus.PEER_APPROVED)


class ExchangeError(Exception):
    """Invalid request or transition (HTTP 409/422)."""


class Forbidden(Exception):
    """The caller may not act on this exchange (HTTP 403)."""


def _now() -> datetime:
    return datetime.now(UTC)


def _today() -> date:
    return _now().date()


# ---------------------------------------------------------------- validation


def _published_duty(session: Session, duty_id: int, inst: int) -> tuple[DutyAssignment, DutyPlan]:
    d = session.get(DutyAssignment, duty_id)
    if d is None or d.institution_id != inst:
        raise LookupError("Duty not found")
    plan = session.get(DutyPlan, d.plan_id) if d.plan_id else None
    if plan is None or plan.status != DutyPlanStatus.PUBLISHED:
        raise ExchangeError("Only duties of the published roster can be exchanged")
    return d, plan


def _label(session: Session, d: DutyAssignment) -> str:
    if d.block_id is None:
        return f"{DUTY_LABEL[d.duty_type.value]} · {d.scope or 'all blocks'}"
    row = session.execute(
        select(Block.block_no, Room.room_no, Building.name)
        .join(Room, Room.id == Block.room_id)
        .join(Building, Building.id == Room.building_id)
        .where(Block.id == d.block_id)
    ).first()
    if row is None:
        return DUTY_LABEL[d.duty_type.value]
    bno, rno, bname = row
    return f"{DUTY_LABEL[d.duty_type.value]} · block {bno} · {bname} {rno}"


def peer_problems(
    session: Session, d: DutyAssignment, peer: User | None, requester_id: int
) -> list[str]:
    """Every reason `peer` cannot take duty `d` (empty list = eligible and available)."""
    if (
        peer is None
        or peer.institution_id != d.institution_id
        or peer.role != Role.FACULTY
        or not peer.is_active
    ):
        return ["the peer must be an active faculty member"]
    if peer.id == requester_id:
        return ["you cannot hand a duty to yourself"]
    out: list[str] = []
    cfg = duty_config(load_rules(session, d.institution_id))
    f = E.Faculty(
        peer.id,
        peer.name,
        peer.department,
        peer.years_of_experience,
        peer.is_phd,
        peer.is_hod,
        peer.is_dean,
    )
    if not E.eligible(d.duty_type.value, f, cfg):
        need = {
            "DCS": "DCS duty is only for Deans and HODs",
            "SQUAD": f"squad duty needs a PhD or at least {cfg.senior_min_years} years of experience",
        }
        out.append(need.get(d.duty_type.value, "not eligible for this duty type"))
    busy = session.scalar(
        select(func.count())
        .select_from(DutyAssignment)
        .where(
            DutyAssignment.plan_id == d.plan_id,
            DutyAssignment.faculty_id == peer.id,
            DutyAssignment.exam_date == d.exam_date,
            DutyAssignment.shift == d.shift,
        )
    )
    if (busy or 0) >= cfg.max_per_shift:
        out.append(f"{peer.name} already has a duty in that session")
    on_leave = session.scalar(
        select(FacultyLeave.id).where(
            FacultyLeave.faculty_id == peer.id,
            FacultyLeave.status == "APPROVED",
            FacultyLeave.start_date <= d.exam_date,
            FacultyLeave.end_date >= d.exam_date,
        )
    )
    if on_leave:
        out.append(f"{peer.name} is on approved leave that day")
    return out


def _check(session: Session, x: DutyExchange) -> tuple[DutyAssignment, DutyPlan]:
    """Re-validate an open exchange against the current data; raises ExchangeError with every reason."""
    if x.duty_id is None:
        raise ExchangeError("The duty no longer exists (the roster was cleared)")
    d, plan = _published_duty(session, x.duty_id, x.institution_id)
    if d.faculty_id != x.requester_id:
        raise ExchangeError("The duty is no longer assigned to the requester")
    if d.exam_date < _today():
        raise ExchangeError("The duty date has passed")
    problems = peer_problems(session, d, session.get(User, x.peer_id), x.requester_id)
    if problems:
        raise ExchangeError("; ".join(problems))
    return d, plan


# ---------------------------------------------------------------- notifications


def _notify(
    session: Session, x: DutyExchange, user_ids: list[int], event: str, title: str, text: str
) -> None:
    for uid in user_ids:
        session.add(
            Notification(
                institution_id=x.institution_id,
                user_id=uid,
                type=f"exchange.{event}",
                payload={"exchange_id": x.id, "title": title, "text": text},
                status="PENDING",
                idempotency_key=f"exchange:{x.id}:{event}:{uid}",
            )
        )


def _when(x: DutyExchange) -> str:
    return f"{x.duty_date.isoformat() if x.duty_date else ''} {session_label(x.duty_shift, short=True)}".strip()


def _principals(session: Session, inst: int) -> list[int]:
    return list(
        session.scalars(
            select(User.id).where(
                User.institution_id == inst, User.is_principal.is_(True), User.is_active.is_(True)
            )
        )
    )


# ---------------------------------------------------------------- transitions


def eligible_peers(session: Session, user: User, duty_id: int) -> list[dict[str, Any]]:
    d, _ = _published_duty(session, duty_id, user.institution_id)
    if d.faculty_id != user.id:
        raise Forbidden("This is not your duty")
    peers = session.scalars(
        select(User)
        .where(
            User.institution_id == user.institution_id,
            User.role == Role.FACULTY,
            User.is_active.is_(True),
            User.id != user.id,
        )
        .order_by(User.department, User.name)
    )
    return [
        {"id": p.id, "name": p.name, "department": p.department, "years": p.years_of_experience}
        for p in peers
        if not peer_problems(session, d, p, user.id)
    ]


def request(
    session: Session, user: User, duty_id: int, peer_id: int, reason: str | None
) -> DutyExchange:
    """Create a PENDING_PEER request (validated); notifies the peer."""
    d, _ = _published_duty(session, duty_id, user.institution_id)
    if d.faculty_id != user.id:
        raise Forbidden("You can only hand over your own duty")
    if d.exam_date < _today():
        raise ExchangeError("The duty date has passed")
    peer = session.get(User, peer_id)
    problems = peer_problems(session, d, peer, user.id)
    if problems:
        raise ExchangeError("; ".join(problems))
    assert peer is not None
    x = DutyExchange(
        institution_id=user.institution_id,
        requester_id=user.id,
        peer_id=peer.id,
        duty_id=d.id,
        status=ExchangeStatus.PENDING_PEER,
        open_key=f"duty:{d.id}",
        reason=(reason or "").strip() or None,
        duty_date=d.exam_date,
        duty_shift=d.shift.value,
        duty_type=d.duty_type.value,
        duty_label=_label(session, d),
    )
    session.add(x)
    try:
        session.flush()
    except IntegrityError as exc:  # the UNIQUE open_key: another open request exists for this duty
        session.rollback()
        raise ExchangeError("There is already an open exchange request for this duty") from exc
    _notify(
        session,
        x,
        [peer.id],
        "requested",
        "Duty exchange request",
        f"{user.name} asks you to take {x.duty_label} on {_when(x)}.",
    )
    audit.record(
        session,
        user,
        "exchange.request",
        f"duty_exchange:{x.id}",
        None,
        {"duty_id": d.id, "peer_id": peer.id, "reason": x.reason},
    )
    session.commit()
    return x


def _get(session: Session, inst: int, xid: int, *, lock: bool = False) -> DutyExchange:
    q = select(DutyExchange).where(DutyExchange.id == xid, DutyExchange.institution_id == inst)
    if lock:
        q = (
            q.with_for_update()
        )  # PostgreSQL row lock; ignored by SQLite (CAS updates below still protect)
    x = session.scalar(q)
    if x is None:
        raise LookupError("Exchange request not found")
    return x


def _cas_status(
    session: Session, x: DutyExchange, expected: ExchangeStatus, new: ExchangeStatus, **values: Any
) -> None:
    """Compare-and-set the status: 0 rows updated means someone else changed it first."""
    res = session.execute(
        update(DutyExchange)
        .where(DutyExchange.id == x.id, DutyExchange.status == expected)
        .values(status=new, **values)
        .execution_options(synchronize_session=False)
    )
    if res.rowcount != 1:  # type: ignore[attr-defined]
        session.rollback()
        raise ExchangeError(
            "This request was already decided or changed; reload to see its current state"
        )
    session.refresh(x)


def peer_decide(
    session: Session, user: User, xid: int, approve: bool, note: str | None
) -> DutyExchange:
    x = _get(session, user.institution_id, xid, lock=True)
    if x.peer_id != user.id:
        raise Forbidden("Only the requested peer can answer this request")
    if x.status != ExchangeStatus.PENDING_PEER:
        raise ExchangeError("This request is not waiting for your answer")
    if approve:
        _check(session, x)
        _cas_status(
            session,
            x,
            ExchangeStatus.PENDING_PEER,
            ExchangeStatus.PEER_APPROVED,
            peer_responded_at=_now(),
        )
        _notify(
            session,
            x,
            [x.requester_id],
            "peer_approved",
            "Peer accepted your exchange",
            f"{user.name} accepted {x.duty_label} on {_when(x)}. Waiting for the Principal.",
        )
        _notify(
            session,
            x,
            _principals(session, x.institution_id),
            "awaiting_principal",
            "Duty exchange awaiting approval",
            f"{x.duty_label} on {_when(x)}: hand-over to {user.name}.",
        )
    else:
        _cas_status(
            session,
            x,
            ExchangeStatus.PENDING_PEER,
            ExchangeStatus.REJECTED,
            peer_responded_at=_now(),
            decided_at=_now(),
            decided_by=user.id,
            open_key=None,
            decision_note=(note or "Declined by the peer")[:300],
        )
        _notify(
            session,
            x,
            [x.requester_id],
            "peer_rejected",
            "Peer declined your exchange",
            f"{user.name} declined {x.duty_label} on {_when(x)}. Your duty is unchanged.",
        )
    audit.record(
        session,
        user,
        "exchange.peer_approve" if approve else "exchange.peer_reject",
        f"duty_exchange:{x.id}",
        None,
        {"note": note},
    )
    session.commit()
    return x


def withdraw(session: Session, user: User, xid: int) -> DutyExchange:
    x = _get(session, user.institution_id, xid, lock=True)
    if x.requester_id != user.id:
        raise Forbidden("Only the requester can withdraw this request")
    if x.status not in OPEN:
        raise ExchangeError("Only an open request can be withdrawn")
    _cas_status(
        session,
        x,
        x.status,
        ExchangeStatus.REJECTED,
        decided_at=_now(),
        decided_by=user.id,
        open_key=None,
        decision_note="Withdrawn by the requester",
    )
    _notify(
        session,
        x,
        [x.peer_id],
        "withdrawn",
        "Exchange request withdrawn",
        f"The request for {x.duty_label} on {_when(x)} was withdrawn.",
    )
    audit.record(session, user, "exchange.withdraw", f"duty_exchange:{x.id}")
    session.commit()
    return x


def _patch_plan(plan: DutyPlan, duty: DutyAssignment, peer: User, requester_id: int) -> None:
    """Show the new assignee everywhere the published plan's JSON is read (roster grid, session rosters, workload)."""
    result = dict(plan.result or {})
    rosters = []
    for r in result.get("rosters", []):
        if r["date"] == duty.exam_date.isoformat() and r["shift"] == duty.shift.value:
            r = dict(r)
            moved = False
            new = []
            for a in r["assignments"]:
                if (
                    not moved
                    and a["faculty_id"] == requester_id
                    and a["duty_type"] == duty.duty_type.value
                    and a.get("block_id") == duty.block_id
                    and a.get("scope") == duty.scope
                ):
                    a = {**a, "faculty_id": peer.id, "name": peer.name}
                    moved = True
                new.append(a)
            r["assignments"] = new
        rosters.append(r)
    result["rosters"] = rosters
    plan.result = result
    summary = dict(plan.summary or {})
    rows = [dict(f) for f in summary.get("faculty", [])]
    t = duty.duty_type.value
    for f in rows:
        if f["faculty_id"] in (requester_id, peer.id):
            k = -1 if f["faculty_id"] == requester_id else 1
            f["total"] = int(f.get("total", 0)) + k
            f[t] = int(f.get(t, 0)) + k
    if rows:
        totals = [int(f["total"]) for f in rows]
        fair = dict(summary.get("fairness", {}))
        fair.update(
            min=min(totals),
            max=max(totals),
            spread=max(totals) - min(totals),
            without_duty=[f["name"] for f in rows if f["total"] == 0],
        )
        summary["fairness"] = fair
    summary["faculty"] = rows
    summary["exchanges_applied"] = int(summary.get("exchanges_applied", 0)) + 1
    plan.summary = summary


def principal_decide(
    session: Session, user: User, xid: int, approve: bool, note: str | None
) -> DutyExchange:
    """Final decision. Approval updates the roster in the same transaction (no manual edit)."""
    if not user.is_principal:
        raise Forbidden("Only the Principal gives final approval for duty exchanges")
    x = _get(session, user.institution_id, xid, lock=True)
    if x.status != ExchangeStatus.PEER_APPROVED:
        raise ExchangeError("Only requests accepted by the peer can be decided")
    if not approve:
        _cas_status(
            session,
            x,
            ExchangeStatus.PEER_APPROVED,
            ExchangeStatus.REJECTED,
            decided_at=_now(),
            decided_by=user.id,
            open_key=None,
            decision_note=(note or "Rejected by the Principal")[:300],
        )
        _notify(
            session,
            x,
            [x.requester_id, x.peer_id],
            "rejected",
            "Duty exchange rejected",
            f"The Principal rejected the hand-over of {x.duty_label} on {_when(x)}. The roster is unchanged.",
        )
        audit.record(
            session, user, "exchange.reject", f"duty_exchange:{x.id}", None, {"note": note}
        )
        session.commit()
        return x
    duty, plan = _check(session, x)
    peer = session.get(User, x.peer_id)
    assert peer is not None
    moved = session.execute(
        update(DutyAssignment)
        .where(DutyAssignment.id == duty.id, DutyAssignment.faculty_id == x.requester_id)
        .values(faculty_id=peer.id)
        .execution_options(synchronize_session=False)
    )
    if moved.rowcount != 1:  # type: ignore[attr-defined]
        session.rollback()
        raise ExchangeError("The duty changed while approving; reload and try again")
    _cas_status(
        session,
        x,
        ExchangeStatus.PEER_APPROVED,
        ExchangeStatus.APPROVED,
        decided_at=_now(),
        decided_by=user.id,
        open_key=None,
        decision_note=(note or None),
    )
    session.refresh(duty)
    _patch_plan(plan, duty, peer, x.requester_id)
    from app.modules.notifications.service import (
        reassign_duty_reminders,  # local: avoid an import cycle
    )

    reminders = reassign_duty_reminders(session, duty, x.requester_id, peer.id, plan.academic_year)
    _notify(
        session,
        x,
        [x.requester_id],
        "approved",
        "Duty exchange approved",
        f"{x.duty_label} on {_when(x)} is now {peer.name}'s duty. Reminders for it stop for you.",
    )
    _notify(
        session,
        x,
        [peer.id],
        "approved",
        "New duty assigned",
        f"You now have {x.duty_label} on {_when(x)} (exchange approved by the Principal).",
    )
    audit.record(
        session,
        user,
        "exchange.approve",
        f"duty_exchange:{x.id}",
        {"duty_id": duty.id, "faculty_id": x.requester_id},
        {"duty_id": duty.id, "faculty_id": peer.id, "reminders_moved": reminders},
    )
    session.commit()
    return x


def close_for_plan(session: Session, plan_id: int, reason: str) -> int:
    """Called before a published roster's duties are deleted (clear / republish): open requests are closed and every
    request keeps its snapshot but loses the duty link. Caller commits."""
    ids = list(session.scalars(select(DutyAssignment.id).where(DutyAssignment.plan_id == plan_id)))
    if not ids:
        return 0
    closed = 0
    for x in session.scalars(select(DutyExchange).where(DutyExchange.duty_id.in_(ids))):
        if x.status in OPEN:
            x.status = ExchangeStatus.REJECTED
            x.open_key = None
            x.decided_at = _now()
            x.decision_note = reason[:300]
            closed += 1
        x.duty_id = None
    session.flush()
    return closed


# ---------------------------------------------------------------- views


def _out(x: DutyExchange, names: dict[int, str]) -> dict[str, Any]:
    return {
        "id": x.id,
        "status": x.status.value,
        "requester": {"id": x.requester_id, "name": names.get(x.requester_id)},
        "peer": {"id": x.peer_id, "name": names.get(x.peer_id)},
        "duty_id": x.duty_id,
        "date": x.duty_date.isoformat() if x.duty_date else None,
        "session": SHIFT_CODE.get(x.duty_shift or "", None),
        "duty_type": x.duty_type,
        "duty_label": x.duty_label,
        "reason": x.reason,
        "created_at": x.created_at.isoformat() if x.created_at else None,
        "peer_responded_at": x.peer_responded_at.isoformat() if x.peer_responded_at else None,
        "decided_at": x.decided_at.isoformat() if x.decided_at else None,
        "decided_by": names.get(x.decided_by) if x.decided_by else None,
        "decision_note": x.decision_note,
    }


def _names(session: Session, xs: list[DutyExchange]) -> dict[int, str]:
    ids = {i for x in xs for i in (x.requester_id, x.peer_id, x.decided_by) if i}
    return (
        dict(session.execute(select(User.id, User.name).where(User.id.in_(ids))).all())
        if ids
        else {}
    )


def to_dict(session: Session, x: DutyExchange) -> dict[str, Any]:
    return _out(x, _names(session, [x]))


def mine(session: Session, user: User) -> dict[str, Any]:
    xs = list(
        session.scalars(
            select(DutyExchange)
            .where((DutyExchange.requester_id == user.id) | (DutyExchange.peer_id == user.id))
            .order_by(DutyExchange.id.desc())
            .limit(100)
        )
    )
    names = _names(session, xs)
    return {
        "outgoing": [_out(x, names) for x in xs if x.requester_id == user.id],
        "incoming": [_out(x, names) for x in xs if x.peer_id == user.id],
        "open_duty_ids": [x.duty_id for x in xs if x.status in OPEN and x.requester_id == user.id],
    }


def dashboard(
    session: Session, inst: int, status: str | None, page: int, size: int
) -> dict[str, Any]:
    """Principal dashboard: counts per status, the pending queue (PEER_APPROVED) and paged history."""
    counts = Counter(
        {
            s.value: n
            for s, n in session.execute(
                select(DutyExchange.status, func.count())
                .where(DutyExchange.institution_id == inst)
                .group_by(DutyExchange.status)
            )
        }
    )
    pending = list(
        session.scalars(
            select(DutyExchange)
            .where(
                DutyExchange.institution_id == inst,
                DutyExchange.status == ExchangeStatus.PEER_APPROVED,
            )
            .order_by(DutyExchange.duty_date, DutyExchange.id)
        )
    )
    q = select(DutyExchange).where(DutyExchange.institution_id == inst)
    if status:
        q = q.where(DutyExchange.status == ExchangeStatus(status))
    hist = list(
        session.scalars(q.order_by(DutyExchange.id.desc()).offset((page - 1) * size).limit(size))
    )
    names = _names(session, pending + hist)
    return {
        "counts": {s.value: counts.get(s.value, 0) for s in ExchangeStatus},
        "pending": [_out(x, names) for x in pending],
        "history": [_out(x, names) for x in hist],
        "page": page,
        "size": size,
    }
