"""Phase 9 hardening: every API route is protected (security review as a test), rate limiting (per IP, login stricter,
fails open without Redis), metrics with bounded route labels, the error hook, and the reports added for the spec
(exchange history, rule violations, audit trail)."""

import csv
import io
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core import metrics, ratelimit
from app.core.config import settings
from app.core.routes import api_routes
from app.main import app
from app.models import AuditLog, DutyAssignment, DutyPlan, Notification
from tests.conftest import login
from tests.test_seating import make_plan, publish_timetable

API = "/api/v1"
ADMIN = "examsection@demo.edu"
YEAR = "2025-26"

# Routes that are public by design. Everything else under /api/v1 must check who is calling.
PUBLIC = {("/api/v1/auth/login", "POST")}
AUTH_DEPS = {"get_current_user", "require_perm"}


def _deps(dep: Any, out: set[str]) -> None:
    fn = getattr(dep, "call", None)
    if fn is not None:
        out.add(getattr(fn, "__name__", ""))
    for sub in getattr(dep, "dependencies", []):
        _deps(sub, out)


def test_every_api_route_requires_authentication_unless_public() -> None:
    """Security review, automated: walk every route and require an auth dependency (or an explicit public entry)."""
    unprotected = []
    checked = 0
    for route in api_routes(app):
        if not route.path.startswith("/api/v1/"):
            continue
        for method in route.methods:
            checked += 1
            if (route.path, method) in PUBLIC:
                continue
            names: set[str] = set()
            _deps(route.dependant, names)
            if not (names & AUTH_DEPS):
                unprotected.append(f"{method} {route.path}")
    assert checked > 100, "route walk looks too small to be the whole API"  # 120+ endpoints today
    assert unprotected == [], f"routes without an auth check: {unprotected}"


def test_public_login_route_is_exactly_one() -> None:
    assert PUBLIC == {("/api/v1/auth/login", "POST")}


def test_unauthenticated_calls_are_refused(client) -> None:  # type: ignore[no-untyped-def]
    for path in (
        "/api/v1/admin/dashboard?academic_year=2025-26",
        "/api/v1/me/notifications",
        "/api/v1/reports/bundle.zip?academic_year=2025-26",
        "/api/v1/admin/audit-logs",
    ):
        assert client.get(path).status_code == 401, path


# ---------------------------------------------------------------- rate limiting


class FakeRedis:
    """The two commands the limiter uses, in memory."""

    def __init__(self, fail: bool = False) -> None:
        self.store: dict[str, int] = {}
        self.fail = fail

    def incr(self, key: str) -> int:
        if self.fail:
            raise ConnectionError("redis down")
        self.store[key] = self.store.get(key, 0) + 1
        return self.store[key]

    def expire(self, key: str, seconds: int) -> bool:
        return True


def test_limiter_counts_per_window_and_recovers_next_minute() -> None:
    lim = ratelimit.Limiter(FakeRedis())
    results = [lim.hit("ip:1", 3, now=600.0)[0] for _ in range(5)]
    assert results == [True, True, True, False, False]
    assert lim.hit("ip:1", 3, now=660.0)[0] is True  # new window
    assert lim.hit("ip:2", 3, now=600.0)[0] is True  # other clients unaffected


def test_limiter_fails_open_when_redis_is_down() -> None:
    lim = ratelimit.Limiter(FakeRedis(fail=True))
    assert all(lim.hit("ip:1", 1)[0] for _ in range(5))


def test_limiter_disabled_by_default(client) -> None:  # type: ignore[no-untyped-def]
    assert settings.rate_limit_enabled is False
    assert all(
        client.post(f"{API}/auth/login", json={"email": "x@y", "password": "bad"}).status_code
        == 401
        for _ in range(15)
    )


def test_login_is_throttled_per_ip(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_login_per_minute", 3)
    monkeypatch.setattr(ratelimit, "_limiter", ratelimit.Limiter(FakeRedis()))
    codes = [
        client.post(f"{API}/auth/login", json={"email": "nobody@x", "password": "bad"}).status_code
        for _ in range(5)
    ]
    assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]
    r = client.post(f"{API}/auth/login", json={"email": "nobody@x", "password": "bad"})
    assert "Retry-After" in r.headers and "Too many requests" in r.json()["detail"]
    other = client.post(
        f"{API}/auth/login",
        json={"email": "nobody@x", "password": "bad"},
        headers={"x-forwarded-for": "10.0.0.9"},
    )
    assert other.status_code == 401  # a different client is not throttled


def test_api_limit_applies_to_other_routes(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_api_per_minute", 2)
    monkeypatch.setattr(ratelimit, "_limiter", ratelimit.Limiter(FakeRedis()))
    h = login(client, "1ke23cs001@demo.edu")
    codes = [client.get(f"{API}/auth/me", headers=h).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert client.get("/health").status_code == 200  # health checks are never limited


# ---------------------------------------------------------------- metrics and error hook


def test_metrics_use_route_templates_not_raw_paths(client) -> None:  # type: ignore[no-untyped-def]
    metrics.reset()
    h = login(client, "1ke23cs001@demo.edu")
    for i in range(1, 4):
        client.get(
            f"{API}/seating/plans/{i}", headers=h
        )  # a real parameterised route; ids do not exist
    text = client.get("/metrics").text
    assert 'route="/api/v1/seating/plans/{plan_id}"' in text
    assert "/seating/plans/1" not in text and "/seating/plans/2" not in text  # no raw ids in labels
    assert "http_requests_total{" in text and "process_uptime_seconds" in text


def test_unhandled_error_is_counted_and_reported(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from fastapi import APIRouter

    metrics.reset()
    r = APIRouter()

    @r.get("/__boom9")
    def boom() -> None:
        raise RuntimeError("x")

    app.include_router(r)
    from fastapi.testclient import TestClient

    tc = TestClient(app, raise_server_exceptions=False)
    assert tc.get("/__boom9").status_code == 500
    assert (
        "http_server_errors_total 1" in metrics.render()
    )  # counted by the error hook, not the middleware


def test_sentry_is_optional(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "sentry_dsn", "https://key@example.invalid/1")
    monkeypatch.setattr(metrics, "_sentry_ready", None)
    metrics.report_error(
        ValueError("no sdk needed to log")
    )  # must not raise even without sentry-sdk
    monkeypatch.setattr(settings, "sentry_dsn", "")


# ---------------------------------------------------------------- reports


@pytest.fixture
def published(client, db: Session):  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    publish_timetable(client, h)
    sp = make_plan(client, h)
    assert client.post(f"{API}/seating/plans/{sp['id']}/confirm", headers=h).status_code == 200
    pid = client.post(f"{API}/duty/plans", headers=h, json={"academic_year": YEAR}).json()["id"]
    assert client.post(f"{API}/duty/plans/{pid}/publish", headers=h).status_code == 200
    yield h
    db.rollback()
    db.execute(delete(AuditLog).where(AuditLog.action.like("exchange.%")))
    db.execute(delete(Notification))
    db.execute(delete(DutyAssignment))
    db.execute(delete(DutyPlan))
    db.commit()


def _rows(resp) -> list[dict[str, str]]:  # type: ignore[no-untyped-def]
    return list(csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig"))))


def test_rule_violation_report_is_empty_for_a_valid_timetable(client, published) -> None:  # type: ignore[no-untyped-def]
    r = client.get(f"{API}/reports/rule-violations.csv?academic_year={YEAR}", headers=published)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert _rows(r) == []  # the published timetable satisfies every rule
    assert (
        client.get(
            f"{API}/reports/rule-violations.pdf?academic_year={YEAR}", headers=published
        ).status_code
        == 404
    )


def test_rule_violation_report_lists_a_breach(client, db: Session, published) -> None:  # type: ignore[no-untyped-def]
    from app.models import Exam

    # CSE301 and CSE302 are both taken by every CSE student: putting them on one day breaks one-paper-per-day
    a = db.scalar(select(Exam).where(Exam.academic_year == YEAR, Exam.course_code == "CSE301"))
    b = db.scalar(select(Exam).where(Exam.academic_year == YEAR, Exam.course_code == "CSE302"))
    b.date, b.shift = a.date, a.shift
    db.commit()
    rows = _rows(
        client.get(f"{API}/reports/rule-violations.csv?academic_year={YEAR}", headers=published)
    )
    assert rows and any(r["rule"] == "one_paper_per_day" for r in rows)


def test_exchange_history_report_after_an_exchange(
    client, db: Session, published, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    from datetime import date

    from app.modules.exchange import service as exchange

    monkeypatch.setattr(exchange, "_today", lambda: date(2026, 1, 1))
    d = db.scalar(select(DutyAssignment).where(DutyAssignment.duty_type == "SUPERVISOR").limit(1))
    owner = login(
        client, db.get(__import__("app.models", fromlist=["User"]).User, d.faculty_id).email
    )
    peer = client.get(f"{API}/exchange/eligible-peers?duty_id={d.id}", headers=owner).json()[
        "items"
    ][0]["id"]
    xid = client.post(
        f"{API}/exchange",
        headers=owner,
        json={"duty_id": d.id, "peer_id": peer, "reason": "Conference"},
    ).json()["id"]
    peer_email = db.get(__import__("app.models", fromlist=["User"]).User, peer).email
    client.post(
        f"{API}/exchange/{xid}/peer-decision",
        headers=login(client, peer_email),
        json={"approve": True},
    )
    client.post(
        f"{API}/admin/exchanges/{xid}/decision",
        headers=login(client, "principal@demo.edu"),
        json={"approve": False, "note": "Not this term"},
    )
    rows = _rows(client.get(f"{API}/reports/exchanges.csv?academic_year={YEAR}", headers=published))
    assert len(rows) == 1
    assert (
        rows[0]["status"] == "REJECTED"
        and rows[0]["reason"] == "Conference"
        and rows[0]["decided_by"]
    )
    assert rows[0]["decision_note"] == "Not this term" and rows[0]["requester"] and rows[0]["peer"]


def test_audit_trail_export_with_filters_and_rbac(client, db: Session, published) -> None:  # type: ignore[no-untyped-def]
    rows = _rows(client.get(f"{API}/reports/audit-trail.csv", headers=published))
    assert rows and {"timestamp", "actor", "action", "entity", "before", "after"} <= set(rows[0])
    assert any(r["action"] == "timetable.publish" for r in rows)
    only = _rows(client.get(f"{API}/reports/audit-trail.csv?action=timetable.", headers=published))
    assert only and all(r["action"].startswith("timetable.") for r in only)
    assert (
        client.get(
            f"{API}/reports/audit-trail.csv", headers=login(client, "staff@demo.edu")
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"{API}/reports/audit-trail.csv", headers=login(client, "faculty10@demo.edu")
        ).status_code
        == 403
    )


def test_bundle_includes_the_new_reports(client, published) -> None:  # type: ignore[no-untyped-def]
    import zipfile

    z = zipfile.ZipFile(
        io.BytesIO(
            client.get(f"{API}/reports/bundle.zip?academic_year={YEAR}", headers=published).content
        )
    )
    assert {"exchange-history.csv", "rule-violations.csv"} <= set(z.namelist())


def test_pool_exhaustion_is_503_with_retry_not_500(client) -> None:  # type: ignore[no-untyped-def]
    """No free database connection in time: the answer is 503 'busy' with Retry-After, never a generic error."""
    from fastapi import APIRouter
    from fastapi.testclient import TestClient
    from sqlalchemy.exc import TimeoutError as SATimeout

    r = APIRouter()

    @r.get("/__pool_busy")
    def busy() -> None:
        raise SATimeout("QueuePool limit reached", None, None)

    app.include_router(r)
    tc = TestClient(app, raise_server_exceptions=False)
    resp = tc.get("/__pool_busy")
    assert resp.status_code == 503
    assert resp.headers["retry-after"] == "5"
    assert "busy" in resp.json()["detail"]


def test_database_pool_settings_are_configurable() -> None:
    from app.core import db

    kwargs = db._engine_kwargs()  # SQLite in tests: no pool size, PostgreSQL: the configured values
    if settings.database_url.startswith("sqlite"):
        assert "pool_size" not in kwargs
    else:
        assert (
            kwargs["pool_size"] == settings.db_pool_size
            and kwargs["pool_timeout"] == settings.db_pool_timeout_s
        )
