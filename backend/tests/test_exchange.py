"""Duty exchange (Phase 6): state machine, eligibility + availability, Principal-only approval, automatic roster
update in one transaction, reminder reassignment, concurrency, and roster clearing."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    DutyAssignment,
    DutyExchange,
    DutyPlan,
    DutyType,
    ExchangeStatus,
    FacultyLeave,
    Notification,
    User,
)
from app.modules.exchange import service
from tests.conftest import login
from tests.test_seating import make_plan, publish_timetable

API = "/api/v1"
ADMIN, PRINCIPAL = "examsection@demo.edu", "principal@demo.edu"
YEAR = "2025-26"


@pytest.fixture
def roster(client, db: Session, monkeypatch):  # type: ignore[no-untyped-def]
    """Published timetable, confirmed seating and a published duty roster; 'today' fixed before the exams."""
    monkeypatch.setattr(service, "_today", lambda: date(2026, 1, 1))
    from app.modules.notifications import service as notify

    monkeypatch.setattr(
        notify, "_now", lambda: datetime(2026, 1, 1, tzinfo=UTC)
    )  # reminders are in the future
    h = login(client, ADMIN)
    publish_timetable(client, h)
    sp = make_plan(client, h)
    assert client.post(f"{API}/seating/plans/{sp['id']}/confirm", headers=h).status_code == 200
    r = client.post(f"{API}/duty/plans", headers=h, json={"academic_year": YEAR})
    pid = r.json()["id"]
    assert client.post(f"{API}/duty/plans/{pid}/publish", headers=h).status_code == 200
    yield pid
    db.rollback()
    db.execute(delete(DutyExchange))
    db.execute(delete(AuditLog).where(AuditLog.action.like("exchange.%")))
    db.execute(
        delete(Notification).where(
            Notification.type.like("exchange.%") | (Notification.type == "DUTY_REMINDER")
        )
    )
    db.execute(delete(DutyAssignment))
    db.execute(delete(DutyPlan))
    db.execute(delete(FacultyLeave))
    db.commit()


def _hdr(client, db: Session, uid: int) -> dict[str, str]:  # type: ignore[no-untyped-def]
    return login(client, db.get(User, uid).email)


def _supervisor_duty(db: Session, pid: int) -> DutyAssignment:
    return db.scalar(
        select(DutyAssignment)
        .where(DutyAssignment.plan_id == pid, DutyAssignment.duty_type == DutyType.SUPERVISOR)
        .order_by(DutyAssignment.id)
        .limit(1)
    )


def _free_peer(client, db: Session, duty: DutyAssignment) -> int:  # type: ignore[no-untyped-def]
    r = client.get(
        f"{API}/exchange/eligible-peers?duty_id={duty.id}",
        headers=_hdr(client, db, duty.faculty_id),
    )
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert items, "someone must be free in a session"
    return items[0]["id"]


def _busy_peer(db: Session, duty: DutyAssignment) -> int:
    return db.scalar(
        select(DutyAssignment.faculty_id).where(
            DutyAssignment.plan_id == duty.plan_id,
            DutyAssignment.exam_date == duty.exam_date,
            DutyAssignment.shift == duty.shift,
            DutyAssignment.faculty_id != duty.faculty_id,
        )
    )


def test_full_flow_updates_roster_reminders_and_notifies_both(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    duty = _supervisor_duty(db, roster)
    owner, peer = duty.faculty_id, _free_peer(client, db, duty)
    # publishing the roster scheduled this duty's two reminders (evening before, hours before) for the owner
    before = [
        n
        for n in db.scalars(select(Notification).where(Notification.type == "DUTY_REMINDER"))
        if (n.payload or {}).get("duty_id") == duty.id
    ]
    assert {(n.user_id, n.status) for n in before} == {(owner, "PENDING")} and len(before) == 2

    r = client.post(
        f"{API}/exchange",
        headers=_hdr(client, db, owner),
        json={"duty_id": duty.id, "peer_id": peer, "reason": "Conference"},
    )
    assert r.status_code == 201 and r.json()["status"] == "PENDING_PEER"
    xid = r.json()["id"]
    incoming = client.get(f"{API}/exchange/mine", headers=_hdr(client, db, peer)).json()["incoming"]
    assert incoming[0]["id"] == xid and incoming[0]["duty_label"].startswith("Room supervisor")

    r = client.post(
        f"{API}/exchange/{xid}/peer-decision",
        headers=_hdr(client, db, peer),
        json={"approve": True},
    )
    assert r.status_code == 200 and r.json()["status"] == "PEER_APPROVED"
    ph = login(client, PRINCIPAL)
    dash = client.get(f"{API}/admin/exchanges", headers=ph).json()
    assert dash["can_decide"] and [x["id"] for x in dash["pending"]] == [xid]

    r = client.post(f"{API}/admin/exchanges/{xid}/decision", headers=ph, json={"approve": True})
    assert r.status_code == 200 and r.json()["status"] == "APPROVED"
    db.expire_all()
    assert db.get(DutyAssignment, duty.id).faculty_id == peer  # roster row moved, no manual step
    mine_new = client.get(f"{API}/me/duties", headers=_hdr(client, db, peer)).json()["duties"]
    assert duty.id in [d["id"] for d in mine_new]
    assert duty.id not in [
        d["id"]
        for d in client.get(f"{API}/me/duties", headers=_hdr(client, db, owner)).json()["duties"]
    ]
    # the published plan's roster grid and session roster show the new assignee
    m = client.get(
        f"{API}/duty/plans/{roster}/matrix?size=500", headers=login(client, ADMIN)
    ).json()
    key = f"{duty.exam_date.isoformat()}|{'FN' if duty.shift.value == 'MORNING' else 'AN'}"
    row = {r["faculty_id"]: r for r in m["items"]}
    assert any(c["block_no"] is not None for c in row[peer]["cells"].get(key, []))
    # reminders: the original's is cancelled, the peer has a pending copy
    db.expire_all()
    rem = [
        n
        for n in db.scalars(select(Notification).where(Notification.type == "DUTY_REMINDER"))
        if (n.payload or {}).get("duty_id") == duty.id
    ]
    assert sorted((n.user_id, n.status) for n in rem) == sorted(
        [(owner, "CANCELLED"), (owner, "CANCELLED"), (peer, "PENDING"), (peer, "PENDING")]
    )
    # both parties notified of the outcome; audited with before/after
    types = {
        (n.user_id, n.type)
        for n in db.scalars(select(Notification).where(Notification.type == "exchange.approved"))
    }
    assert types == {(owner, "exchange.approved"), (peer, "exchange.approved")}
    log = db.scalar(select(AuditLog).where(AuditLog.action == "exchange.approve"))
    assert log.before["faculty_id"] == owner and log.after["faculty_id"] == peer


def test_dcs_only_to_dean_or_hod(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    dcs = db.scalar(
        select(DutyAssignment)
        .where(DutyAssignment.plan_id == roster, DutyAssignment.duty_type == DutyType.DCS)
        .limit(1)
    )
    plain = db.scalar(
        select(User.id)
        .where(
            User.role == "FACULTY",
            User.is_hod.is_(False),
            User.is_dean.is_(False),
            User.id != dcs.faculty_id,
        )
        .where(
            ~User.id.in_(
                select(DutyAssignment.faculty_id).where(
                    DutyAssignment.exam_date == dcs.exam_date, DutyAssignment.shift == dcs.shift
                )
            )
        )
        .limit(1)
    )
    r = client.post(
        f"{API}/exchange",
        headers=_hdr(client, db, dcs.faculty_id),
        json={"duty_id": dcs.id, "peer_id": plain},
    )
    assert r.status_code == 409 and "Deans and HODs" in r.json()["detail"]
    peers = client.get(
        f"{API}/exchange/eligible-peers?duty_id={dcs.id}", headers=_hdr(client, db, dcs.faculty_id)
    ).json()["items"]
    ids = [p["id"] for p in peers]
    assert plain not in ids
    assert all(u.is_hod or u.is_dean for u in db.scalars(select(User).where(User.id.in_(ids))))


def test_busy_or_on_leave_peer_is_refused(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    duty = _supervisor_duty(db, roster)
    h = _hdr(client, db, duty.faculty_id)
    busy = _busy_peer(db, duty)
    r = client.post(f"{API}/exchange", headers=h, json={"duty_id": duty.id, "peer_id": busy})
    assert r.status_code == 409 and "already has a duty in that session" in r.json()["detail"]
    free = _free_peer(client, db, duty)
    db.add(
        FacultyLeave(
            institution_id=1,
            faculty_id=free,
            start_date=duty.exam_date,
            end_date=duty.exam_date,
            status="APPROVED",
        )
    )
    db.commit()
    r = client.post(f"{API}/exchange", headers=h, json={"duty_id": duty.id, "peer_id": free})
    assert r.status_code == 409 and "on approved leave" in r.json()["detail"]
    assert (
        client.post(
            f"{API}/exchange", headers=h, json={"duty_id": duty.id, "peer_id": duty.faculty_id}
        ).status_code
        == 409
    )


def test_one_open_request_per_duty_and_db_guard(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    duty = _supervisor_duty(db, roster)
    h = _hdr(client, db, duty.faculty_id)
    peers = client.get(f"{API}/exchange/eligible-peers?duty_id={duty.id}", headers=h).json()[
        "items"
    ]
    assert (
        client.post(
            f"{API}/exchange", headers=h, json={"duty_id": duty.id, "peer_id": peers[0]["id"]}
        ).status_code
        == 201
    )
    r = client.post(
        f"{API}/exchange", headers=h, json={"duty_id": duty.id, "peer_id": peers[1]["id"]}
    )
    assert r.status_code == 409 and "already an open exchange" in r.json()["detail"]
    # the guard is a database constraint, so it also holds for two writers racing past the API checks
    db.add_all(
        [
            DutyExchange(
                institution_id=1,
                requester_id=duty.faculty_id,
                peer_id=peers[2]["id"],
                duty_id=duty.id,
                open_key=f"duty:{duty.id}",
            ),
        ]
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_someone_elses_duty_and_roles(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    duty = _supervisor_duty(db, roster)
    other = _busy_peer(db, duty)
    r = client.post(
        f"{API}/exchange",
        headers=_hdr(client, db, other),
        json={"duty_id": duty.id, "peer_id": other},
    )
    assert r.status_code == 403
    assert client.get(f"{API}/admin/exchanges", headers=_hdr(client, db, other)).status_code == 403
    assert (
        client.post(
            f"{API}/exchange",
            headers=login(client, "1ke23cs001@demo.edu"),
            json={"duty_id": duty.id, "peer_id": other},
        ).status_code
        == 403
    )


def test_exam_section_admin_cannot_give_final_approval(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    duty = _supervisor_duty(db, roster)
    peer = _free_peer(client, db, duty)
    xid = client.post(
        f"{API}/exchange",
        headers=_hdr(client, db, duty.faculty_id),
        json={"duty_id": duty.id, "peer_id": peer},
    ).json()["id"]
    client.post(
        f"{API}/exchange/{xid}/peer-decision",
        headers=_hdr(client, db, peer),
        json={"approve": True},
    )
    ah = login(client, ADMIN)
    assert client.get(f"{API}/admin/exchanges", headers=ah).json()["can_decide"] is False
    r = client.post(f"{API}/admin/exchanges/{xid}/decision", headers=ah, json={"approve": True})
    assert r.status_code == 403 and "Principal" in r.json()["detail"]
    db.expire_all()
    assert db.get(DutyAssignment, duty.id).faculty_id == duty.faculty_id


def test_peer_reject_withdraw_and_invalid_transitions(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    duty = _supervisor_duty(db, roster)
    owner, peer = duty.faculty_id, _free_peer(client, db, duty)
    oh, peh, ph = _hdr(client, db, owner), _hdr(client, db, peer), login(client, PRINCIPAL)
    x1 = client.post(
        f"{API}/exchange", headers=oh, json={"duty_id": duty.id, "peer_id": peer}
    ).json()["id"]
    assert (
        client.post(
            f"{API}/admin/exchanges/{x1}/decision", headers=ph, json={"approve": True}
        ).status_code
        == 409
    )  # peer first
    assert (
        client.post(
            f"{API}/exchange/{x1}/peer-decision", headers=oh, json={"approve": True}
        ).status_code
        == 403
    )  # not the peer
    r = client.post(
        f"{API}/exchange/{x1}/peer-decision",
        headers=peh,
        json={"approve": False, "note": "Teaching that day"},
    )
    assert r.json()["status"] == "REJECTED" and r.json()["decision_note"] == "Teaching that day"
    assert (
        client.post(
            f"{API}/exchange/{x1}/peer-decision", headers=peh, json={"approve": True}
        ).status_code
        == 409
    )
    # the duty is free for a new request once the old one is decided
    x2 = client.post(
        f"{API}/exchange", headers=oh, json={"duty_id": duty.id, "peer_id": peer}
    ).json()["id"]
    assert client.post(f"{API}/exchange/{x2}/withdraw", headers=peh).status_code == 403
    assert client.post(f"{API}/exchange/{x2}/withdraw", headers=oh).json()["status"] == "REJECTED"
    # principal rejection leaves the roster unchanged and notifies both
    x3 = client.post(
        f"{API}/exchange", headers=oh, json={"duty_id": duty.id, "peer_id": peer}
    ).json()["id"]
    client.post(f"{API}/exchange/{x3}/peer-decision", headers=peh, json={"approve": True})
    assert (
        client.post(
            f"{API}/admin/exchanges/{x3}/decision", headers=ph, json={"approve": False}
        ).json()["status"]
        == "REJECTED"
    )
    assert (
        client.post(
            f"{API}/admin/exchanges/{x3}/decision", headers=ph, json={"approve": True}
        ).status_code
        == 409
    )
    db.expire_all()
    assert db.get(DutyAssignment, duty.id).faculty_id == owner
    assert {
        n.user_id
        for n in db.scalars(select(Notification).where(Notification.type == "exchange.rejected"))
    } == {owner, peer}


def test_approval_revalidates_availability(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    """The peer took another duty in the same session between their acceptance and the Principal's decision."""
    duty = _supervisor_duty(db, roster)
    owner, peer = duty.faculty_id, _free_peer(client, db, duty)
    xid = client.post(
        f"{API}/exchange",
        headers=_hdr(client, db, owner),
        json={"duty_id": duty.id, "peer_id": peer},
    ).json()["id"]
    client.post(
        f"{API}/exchange/{xid}/peer-decision",
        headers=_hdr(client, db, peer),
        json={"approve": True},
    )
    other = db.scalar(
        select(DutyAssignment)
        .where(
            DutyAssignment.plan_id == roster,
            DutyAssignment.exam_date == duty.exam_date,
            DutyAssignment.shift == duty.shift,
            DutyAssignment.id != duty.id,
            DutyAssignment.duty_type == DutyType.SUPERVISOR,
        )
        .limit(1)
    )
    other.faculty_id = peer
    db.commit()
    r = client.post(
        f"{API}/admin/exchanges/{xid}/decision",
        headers=login(client, PRINCIPAL),
        json={"approve": True},
    )
    assert r.status_code == 409 and "already has a duty in that session" in r.json()["detail"]
    db.expire_all()
    assert db.get(DutyAssignment, duty.id).faculty_id == owner
    assert db.get(DutyExchange, xid).status == ExchangeStatus.PEER_APPROVED  # nothing half-applied


def test_double_approval_is_applied_once(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    duty = _supervisor_duty(db, roster)
    owner, peer = duty.faculty_id, _free_peer(client, db, duty)
    xid = client.post(
        f"{API}/exchange",
        headers=_hdr(client, db, owner),
        json={"duty_id": duty.id, "peer_id": peer},
    ).json()["id"]
    client.post(
        f"{API}/exchange/{xid}/peer-decision",
        headers=_hdr(client, db, peer),
        json={"approve": True},
    )
    ph = login(client, PRINCIPAL)
    codes = [
        client.post(
            f"{API}/admin/exchanges/{xid}/decision", headers=ph, json={"approve": True}
        ).status_code
        for _ in range(2)
    ]
    assert codes == [200, 409]
    assert (
        db.scalar(
            select(AuditLog.id).where(
                AuditLog.action == "exchange.approve", AuditLog.entity == f"duty_exchange:{xid}"
            )
        )
        is not None
    )
    assert (
        len(
            db.scalars(
                select(AuditLog).where(
                    AuditLog.entity == f"duty_exchange:{xid}", AuditLog.action == "exchange.approve"
                )
            ).all()
        )
        == 1
    )


def test_clearing_the_roster_closes_open_requests(client, db: Session, roster) -> None:  # type: ignore[no-untyped-def]
    duty = _supervisor_duty(db, roster)
    day = duty.exam_date
    peer = _free_peer(client, db, duty)
    xid = client.post(
        f"{API}/exchange",
        headers=_hdr(client, db, duty.faculty_id),
        json={"duty_id": duty.id, "peer_id": peer},
    ).json()["id"]
    assert (
        client.post(f"{API}/duty/plans/{roster}/clear", headers=login(client, ADMIN)).status_code
        == 200
    )
    db.expire_all()
    x = db.get(DutyExchange, xid)
    assert x.status == ExchangeStatus.REJECTED and x.duty_id is None and x.open_key is None
    assert x.duty_label and x.duty_date == day  # history stays readable


def test_past_duty_cannot_be_exchanged(client, db: Session, roster, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    duty = _supervisor_duty(db, roster)
    peer = _free_peer(client, db, duty)
    monkeypatch.setattr(service, "_today", lambda: date(2099, 1, 1))
    r = client.post(
        f"{API}/exchange",
        headers=_hdr(client, db, duty.faculty_id),
        json={"duty_id": duty.id, "peer_id": peer},
    )
    assert r.status_code == 409 and "passed" in r.json()["detail"]
