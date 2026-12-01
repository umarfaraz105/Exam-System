"""Notifications (Phase 7): reminders fire on schedule from the worker with no user involved (time-travel), content
carries the seat / duty location, swapped duty reminders go only to the new holder, retries never duplicate, dead
letters, postponement rescheduling, roster clearing, the user's view, and the email / web push channels."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.timefmt import fmt_time
from app.models import (
    AuditLog,
    DutyAssignment,
    DutyExchange,
    DutyPlan,
    DutyType,
    Exam,
    FacultyLeave,
    Notification,
    PushSubscription,
    User,
)
from app.modules.exchange import service as exchange
from app.modules.notifications import providers as P
from app.modules.notifications import service
from app.modules.notifications.tasks import dispatch_due_task
from tests.conftest import login
from tests.test_seating import make_plan, publish_timetable

API = "/api/v1"
ADMIN, PRINCIPAL, STUDENT = "examsection@demo.edu", "principal@demo.edu", "1ke23cs001@demo.edu"
YEAR = "2025-26"
T0 = datetime(2026, 1, 1, tzinfo=UTC)  # "today" for scheduling: before every exam of the seed


class Clock:
    def __init__(self, t: datetime) -> None:
        self.t = t

    def __call__(self) -> datetime:
        return self.t


@pytest.fixture
def mock() -> Any:
    m = P.MockProvider()
    P.use([m])
    yield m
    P.use(None)


@pytest.fixture
def world(client, db: Session, monkeypatch, mock):  # type: ignore[no-untyped-def]
    """Published timetable, confirmed seating and a published roster, with the clock frozen at T0."""
    clock = Clock(T0)
    monkeypatch.setattr(service, "_now", clock)
    monkeypatch.setattr(exchange, "_today", lambda: T0.date())
    h = login(client, ADMIN)
    publish_timetable(client, h)
    sp = make_plan(client, h)
    assert client.post(f"{API}/seating/plans/{sp['id']}/confirm", headers=h).status_code == 200
    pid = client.post(f"{API}/duty/plans", headers=h, json={"academic_year": YEAR}).json()["id"]
    assert client.post(f"{API}/duty/plans/{pid}/publish", headers=h).status_code == 200
    db.expire_all()
    yield {"clock": clock, "admin": h, "plan": pid}
    db.rollback()
    db.execute(delete(DutyExchange))
    db.execute(delete(Notification))
    db.execute(delete(PushSubscription))
    db.execute(delete(AuditLog).where(AuditLog.action.like("exchange.%")))
    db.execute(delete(DutyAssignment))
    db.execute(delete(DutyPlan))
    db.execute(delete(FacultyLeave))
    db.commit()


def _first_exam(db: Session) -> Exam:
    return db.scalar(
        select(Exam)
        .where(Exam.academic_year == YEAR)
        .order_by(Exam.date, Exam.start_time, Exam.id)
        .limit(1)
    )


def _times(db: Session, e: Exam) -> dict[str, datetime]:
    return service.reminder_times(
        e.date,
        e.start_time,
        {"notify.reminder_evening_hour": "18", "notify.reminder_hours_before": "2"},
    )


def _run_worker() -> dict[str, int]:
    """What Celery beat does every minute: no request, no browser, no logged-in user. Runs until nothing more is due
    at the current clock (each run sends at most `notify.batch_size` messages, the rate limit)."""
    total: dict[str, int] = {}
    for _ in range(50):
        out: dict[str, int] = dispatch_due_task.apply().get()
        for k, v in out.items():
            total[k] = total.get(k, 0) + v
        if not any(out.get(k) for k in ("SENT", "CANCELLED", "RETRY", "DEAD")):
            return total
    raise AssertionError("queue did not drain")


def _sent_reminders(mock: P.MockProvider, db: Session, kind: str) -> list[P.Outbound]:
    ids = {m.notification_id for m in mock.sent}
    types = (
        dict(
            db.execute(
                select(Notification.id, Notification.type).where(Notification.id.in_(ids))
            ).all()
        )
        if ids
        else {}
    )
    return [m for m in mock.sent if types.get(m.notification_id) == kind]


# ---------------------------------------------------------------- schedule


def test_reminder_times_are_local_evening_before_and_hours_before() -> None:
    t = service.reminder_times(
        date(2026, 11, 2),
        datetime(2026, 1, 1, 9, 30).time(),
        {"notify.reminder_evening_hour": "18", "notify.reminder_hours_before": "2"},
    )
    assert t["eve"] == datetime(2026, 11, 1, 12, 30, tzinfo=UTC)  # 18:00 IST the day before
    assert t["pre"] == datetime(2026, 11, 2, 2, 0, tzinfo=UTC)  # 07:30 IST, two hours before 09:30


def test_publish_schedules_two_reminders_per_exam_and_duty(client, db: Session, world) -> None:  # type: ignore[no-untyped-def]
    e = _first_exam(db)
    students = db.scalars(select(Notification).where(Notification.type == "EXAM_REMINDER")).all()
    mine = [n for n in students if n.payload["exam_id"] == e.id]
    assert {n.payload["kind"] for n in mine} == {"eve", "pre"}
    assert len(mine) == 2 * len({n.user_id for n in mine}) > 0
    duties = db.scalar(
        select(DutyAssignment.id).where(DutyAssignment.plan_id == world["plan"]).limit(1)
    )
    assert (
        len(
            [
                n
                for n in db.scalars(
                    select(Notification).where(Notification.type == "DUTY_REMINDER")
                )
                if n.payload["duty_id"] == duties
            ]
        )
        == 2
    )
    # idempotent: running it again creates nothing
    assert service.reconcile_reminders(db, 1, YEAR)["created"] == 0


# ---------------------------------------------------------------- time travel


def test_reminders_fire_on_schedule_without_the_app(client, db: Session, world, mock) -> None:  # type: ignore[no-untyped-def]
    e = _first_exam(db)
    t = _times(db, e)
    stu = db.scalar(select(User).where(User.email == STUDENT))
    world["clock"].t = t["eve"] - timedelta(minutes=1)
    _run_worker()
    assert _sent_reminders(mock, db, "EXAM_REMINDER") == []  # not yet
    world["clock"].t = t["eve"]
    _run_worker()
    sent_eve = _sent_reminders(mock, db, "EXAM_REMINDER")
    assert sent_eve and all(m.title.startswith("Exam tomorrow: ") for m in sent_eve)
    eve = [m for m in sent_eve if m.title == f"Exam tomorrow: {e.course_code}"]
    assert eve
    m = next((x for x in eve if x.user_id == stu.id), eve[0])
    for part in (e.course_code, fmt_time(e.start_time), "Block", "room", "building"):
        assert part in m.body, (part, m.body)
    duty_eve = _sent_reminders(mock, db, "DUTY_REMINDER")
    assert duty_eve and all(x.title.startswith("Duty tomorrow:") for x in duty_eve)
    assert any(
        "Block" in x.body and "room" in x.body for x in duty_eve
    )  # supervisor: block, room, building
    n_eve = len(mock.sent)
    world["clock"].t = t["pre"] - timedelta(minutes=1)
    _run_worker()
    assert not [x for x in mock.sent[n_eve:] if "Exam in 2 hours" in x.title]
    world["clock"].t = t["pre"]
    _run_worker()
    pre = [x for x in mock.sent[n_eve:] if x.title == f"Exam in 2 hours: {e.course_code}"]
    assert len(pre) == len(eve)  # every student who got the evening reminder gets the second one
    total = len(mock.sent)
    _run_worker()
    assert len(mock.sent) == total  # nothing is sent twice


# ---------------------------------------------------------------- retries, duplicates, dead letters


class Flaky:
    def __init__(self, name: str, failures: int, error: type[Exception] = P.TransientError) -> None:
        self.name, self.failures, self.calls, self.error = name, failures, 0, error

    def send(self, session: Session, msg: P.Outbound) -> None:
        self.calls += 1
        if self.calls <= self.failures:
            raise self.error("simulated outage")


def _immediate(db: Session, user_email: str = STUDENT, key: str = "t:1") -> Notification:
    u = db.scalar(select(User).where(User.email == user_email))
    n = Notification(
        institution_id=1,
        user_id=u.id,
        type="TIMETABLE_PUBLISHED",
        payload={"academic_year": YEAR},
        status="PENDING",
        idempotency_key=key,
    )
    db.add(n)
    db.commit()
    return n


def test_retry_does_not_resend_on_channels_that_already_delivered(
    client, db: Session, world, mock
) -> None:  # type: ignore[no-untyped-def]
    db.execute(delete(Notification))
    db.commit()
    flaky = Flaky("email", failures=1)
    P.use([mock, flaky])
    n = _immediate(db)
    service.dispatch_due(db, 1, now=T0)
    db.refresh(n)
    assert (
        n.status == "RETRY"
        and n.delivered_via == "mock"
        and n.attempts == 1
        and "simulated outage" in n.last_error
    )
    service.dispatch_due(db, 1, now=T0 + timedelta(seconds=30))  # backoff not over: nothing happens
    assert flaky.calls == 1
    service.dispatch_due(db, 1, now=T0 + timedelta(minutes=2))
    db.refresh(n)
    assert n.status == "SENT" and n.delivered_via == "email,mock"
    assert len(mock.sent) == 1 and flaky.calls == 2  # the mock channel was not sent twice
    service.dispatch_due(db, 1, now=T0 + timedelta(hours=1))
    assert len(mock.sent) == 1 and flaky.calls == 2


def test_a_message_is_claimed_by_one_worker_only(client, db: Session, world) -> None:  # type: ignore[no-untyped-def]
    n = _immediate(db, key="t:claim")
    assert service._claim(db, n.id, T0) is True
    assert service._claim(db, n.id, T0) is False  # the second worker loses the compare-and-set
    db.rollback()


def test_dead_letter_after_max_attempts_and_admin_retry(client, db: Session, world) -> None:  # type: ignore[no-untyped-def]
    db.execute(delete(Notification))
    db.commit()
    P.use([Flaky("email", failures=99)])
    n = _immediate(db)
    t = T0
    for _ in range(5):  # notify.max_attempts default 5
        service.dispatch_due(db, 1, now=t)
        t += timedelta(hours=2)
    db.refresh(n)
    assert n.status == "DEAD" and n.attempts == 5
    h = world["admin"]
    log = client.get(f"{API}/admin/notifications?status=DEAD", headers=h).json()
    assert [x["id"] for x in log["items"]] == [n.id] and log["items"][0]["last_error"]
    assert (
        client.post(
            f"{API}/admin/notifications/{n.id}/retry", headers=login(client, STUDENT)
        ).status_code
        == 403
    )
    assert (
        client.post(f"{API}/admin/notifications/{n.id}/retry", headers=h).json()["status"]
        == "PENDING"
    )
    assert client.post(f"{API}/admin/notifications/{n.id}/retry", headers=h).status_code == 409


def test_permanent_error_dead_letters_immediately(client, db: Session, world) -> None:  # type: ignore[no-untyped-def]
    db.execute(delete(Notification))
    db.commit()
    P.use([Flaky("email", failures=99, error=P.PermanentError)])
    n = _immediate(db)
    service.dispatch_due(db, 1, now=T0)
    db.refresh(n)
    assert n.status == "DEAD" and n.attempts == 1


def test_batch_size_limits_one_run(client, db: Session, world, mock) -> None:  # type: ignore[no-untyped-def]
    db.execute(delete(Notification))
    db.commit()
    for i in range(7):
        _immediate(db, key=f"t:batch:{i}")
    assert service.dispatch_due(db, 1, now=T0, limit=5).get("SENT") == 5
    assert service.dispatch_due(db, 1, now=T0, limit=5).get("SENT") == 2


def test_stuck_message_is_released(client, db: Session, world) -> None:  # type: ignore[no-untyped-def]
    n = _immediate(db, key="t:stuck")
    service._claim(db, n.id, T0)
    db.commit()
    stats = service.dispatch_due(db, 1, now=T0 + timedelta(minutes=11))
    db.refresh(n)
    assert stats["released"] >= 1
    assert n.status in ("RETRY", "SENT")


# ---------------------------------------------------------------- changes after scheduling


def test_postponement_cancels_and_recreates_reminders(client, db: Session, world, mock) -> None:  # type: ignore[no-untyped-def]
    e = _first_exam(db)
    old = _times(db, e)
    r = client.post(
        f"{API}/admin/exams/postpone",
        headers=world["admin"],
        json={
            "academic_year": YEAR,
            "course_codes": [e.course_code],
            "reason": "Unexpected closure",
        },
    )
    assert r.status_code == 200, r.text
    db.expire_all()
    rows = [
        n
        for n in db.scalars(select(Notification).where(Notification.type == "EXAM_REMINDER"))
        if n.payload["exam_id"] == e.id
    ]
    by_status: dict[str, set[datetime]] = {}
    for n in rows:
        by_status.setdefault(n.status, set()).add(service._aware(n.scheduled_for))
    assert by_status["CANCELLED"] == set(old.values())
    new = _times(db, db.get(Exam, e.id))
    assert by_status["PENDING"] == set(new.values())
    world["clock"].t = old["eve"]
    _run_worker()
    assert not [m for m in _sent_reminders(mock, db, "EXAM_REMINDER") if e.course_code in m.title]


def test_swapped_duty_reminders_go_only_to_the_new_holder(client, db: Session, world, mock) -> None:  # type: ignore[no-untyped-def]
    duty = db.scalar(
        select(DutyAssignment)
        .where(
            DutyAssignment.plan_id == world["plan"], DutyAssignment.duty_type == DutyType.SUPERVISOR
        )
        .order_by(DutyAssignment.exam_date)
        .limit(1)
    )
    owner = db.get(User, duty.faculty_id)
    oh = login(client, owner.email)
    peer_id = client.get(f"{API}/exchange/eligible-peers?duty_id={duty.id}", headers=oh).json()[
        "items"
    ][0]["id"]
    peer = db.get(User, peer_id)
    xid = client.post(
        f"{API}/exchange", headers=oh, json={"duty_id": duty.id, "peer_id": peer_id}
    ).json()["id"]
    assert (
        client.post(
            f"{API}/exchange/{xid}/peer-decision",
            headers=login(client, peer.email),
            json={"approve": True},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"{API}/admin/exchanges/{xid}/decision",
            headers=login(client, PRINCIPAL),
            json={"approve": True},
        ).status_code
        == 200
    )
    db.expire_all()
    starts = service._session_starts(db, 1, YEAR)
    t = service.reminder_times(
        duty.exam_date,
        starts[(duty.exam_date, duty.shift)],
        {"notify.reminder_evening_hour": "18", "notify.reminder_hours_before": "2"},
    )
    for when in (t["eve"], t["pre"]):
        world["clock"].t = when
        _run_worker()
    got = [
        m
        for m in _sent_reminders(mock, db, "DUTY_REMINDER")
        if db.get(Notification, m.notification_id).payload["duty_id"] == duty.id
    ]
    assert {m.user_id for m in got} == {peer.id} and len(got) == 2
    # a later reconcile (e.g. another publish) does not give the original holder their reminders back
    assert service.reconcile_reminders(db, 1, YEAR)["created"] == 0


def test_reminder_for_a_handed_over_duty_is_cancelled_at_send_time(
    client, db: Session, world, mock
) -> None:  # type: ignore[no-untyped-def]
    """Second line of defence: even if a stale reminder was left open, the dispatcher checks the current holder."""
    duty = db.scalar(select(DutyAssignment).where(DutyAssignment.plan_id == world["plan"]).limit(1))
    n = next(
        x
        for x in db.scalars(select(Notification).where(Notification.type == "DUTY_REMINDER"))
        if x.payload["duty_id"] == duty.id
    )
    other = db.scalar(
        select(User.id).where(User.role == "FACULTY", User.id != duty.faculty_id).limit(1)
    )
    duty.faculty_id = other  # changed behind the notification system's back
    db.commit()
    world["clock"].t = service._aware(n.scheduled_for)
    _run_worker()
    db.refresh(n)
    assert n.status == "CANCELLED" and n.id not in {m.notification_id for m in mock.sent}


def test_clearing_the_roster_cancels_duty_reminders(client, db: Session, world) -> None:  # type: ignore[no-untyped-def]
    assert (
        client.post(f"{API}/duty/plans/{world['plan']}/clear", headers=world["admin"]).status_code
        == 200
    )
    db.expire_all()
    statuses = {
        n.status
        for n in db.scalars(select(Notification).where(Notification.type == "DUTY_REMINDER"))
    }
    assert statuses == {"CANCELLED"}


# ---------------------------------------------------------------- the user's view


def test_my_notifications_hide_future_reminders_and_mark_read(client, db: Session, world) -> None:  # type: ignore[no-untyped-def]
    h = login(client, STUDENT)
    r = client.get(f"{API}/me/notifications", headers=h).json()
    assert [n["type"] for n in r["items"]] == ["TIMETABLE_PUBLISHED"] and r[
        "unread"
    ] == 1  # reminders are in the future
    world["clock"].t = _times(db, _first_exam(db))["pre"] + timedelta(days=30)
    _run_worker()
    r = client.get(f"{API}/me/notifications", headers=h).json()
    assert any(
        n["type"] == "EXAM_REMINDER" and n["status"] == "SENT" and "Block" in n["text"]
        for n in r["items"]
    )
    assert client.post(f"{API}/me/notifications/read", headers=h).json()["marked"] == r["unread"]
    assert client.get(f"{API}/me/notifications", headers=h).json()["unread"] == 0


def test_admin_log_and_dispatch_endpoint(client, db: Session, world, mock) -> None:  # type: ignore[no-untyped-def]
    h = world["admin"]
    log = client.get(f"{API}/admin/notifications", headers=h).json()
    assert log["providers"] == ["mock"] and log["counts"]["PENDING"] > 0 and log["next_scheduled"]
    assert (
        client.get(
            f"{API}/admin/notifications", headers=login(client, "faculty10@demo.edu")
        ).status_code
        == 403
    )
    out = client.post(f"{API}/admin/notifications/dispatch", headers=h).json()
    assert out.get("SENT", 0) == log["due_now"]  # only the immediate ones are due at T0


# ---------------------------------------------------------------- channels


class FakeSMTP:
    sent: list[Any] = []

    def __init__(self, host: str, port: int, timeout: int) -> None:
        self.host = host

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def send_message(self, m: Any) -> None:
        FakeSMTP.sent.append(m)


def test_email_channel_respects_the_allowlist(client, db: Session, world) -> None:  # type: ignore[no-untyped-def]
    FakeSMTP.sent = []
    email = P.EmailProvider(smtp_factory=FakeSMTP)
    msg = P.Outbound(7, 1, "student@demo.edu", "S", "Hello", "Body", "http://x", "k")
    email.send(db, msg)
    assert (
        FakeSMTP.sent[0]["To"] == "student@demo.edu"
        and FakeSMTP.sent[0]["Message-ID"] == "<notification-7@exam-system>"
    )
    email.send(
        db, P.Outbound(8, 1, "real.person@kletech.ac.in", "R", "Hello", "Body", "http://x", "k")
    )
    assert len(FakeSMTP.sent) == 1  # a real-looking address is never mailed with dummy data


def test_webpush_channel_and_subscriptions(client, db: Session, world, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    h = login(client, STUDENT)
    sub = {"endpoint": "https://push.example.org/abc", "keys": {"p256dh": "k1", "auth": "a1"}}
    assert (
        client.post(f"{API}/me/push-subscriptions", headers=h, json=sub).status_code == 409
    )  # not enabled
    monkeypatch.setattr(settings, "notification_provider", "mock,webpush")
    monkeypatch.setattr(settings, "vapid_public_key", "PUBLIC")
    monkeypatch.setattr(settings, "vapid_private_key", "PRIVATE")
    assert client.get(f"{API}/push/config", headers=h).json() == {
        "enabled": True,
        "public_key": "PUBLIC",
    }
    assert client.post(f"{API}/me/push-subscriptions", headers=h, json=sub).status_code == 201
    calls: list[dict[str, Any]] = []

    class Gone(Exception):
        response = type("R", (), {"status_code": 410})()

    def push(**kw: Any) -> None:
        calls.append(kw)
        if len(calls) > 1:
            raise Gone()

    wp = P.WebPushProvider(push=push)
    uid = db.scalar(select(User.id).where(User.email == STUDENT))
    wp.send(db, P.Outbound(1, uid, "", "", "Exam tomorrow", "Body", "http://x", "tag-1"))
    assert (
        calls[0]["subscription_info"]["endpoint"] == sub["endpoint"]
        and '"tag": "tag-1"' in calls[0]["data"]
    )
    wp.send(db, P.Outbound(2, uid, "", "", "T", "B", "u", "tag-2"))  # push service says 410 Gone
    db.commit()
    assert db.scalar(select(PushSubscription.id)) is None  # expired subscription removed
    wp.send(
        db, P.Outbound(3, uid, "", "", "T", "B", "u", "tag-3")
    )  # no subscriptions left: nothing to do
    assert len(calls) == 2


def test_unknown_provider_fails_loudly(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    P.use(None)
    monkeypatch.setattr(settings, "notification_provider", "mock,carrier-pigeon")
    with pytest.raises(ValueError, match="carrier-pigeon"):
        P.configured()
