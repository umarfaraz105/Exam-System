"""Phase 10A: SRN login (case-insensitive), identical wrong-portal / wrong-password answers, lockout."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models import AuditLog, Role, User
from app.seed.run import SEED_PASSWORD

API = "/api/v1"
SRNS = ["02FE24BCS001", "02FE24BCS417"]  # regular and lateral-entry serial


def _post(client, ident: str, pw: str = SEED_PASSWORD, portal: str | None = None):  # type: ignore[no-untyped-def]
    body = {"email": ident, "password": pw}
    if portal:
        body["portal"] = portal
    return client.post(f"{API}/auth/login", json=body)


@pytest.fixture
def srn_students(db: Session):  # type: ignore[no-untyped-def]
    made = []
    for i, srn in enumerate(SRNS):
        u = User(
            institution_id=1,
            email=f"srn{i}@demo.edu",
            name=f"SRN Student {i}",
            role=Role.STUDENT,
            usn=srn,
            password_hash=hash_password(SEED_PASSWORD),
        )
        db.add(u)
        made.append(u)
    db.commit()
    ids = [u.id for u in made]
    yield ids
    for uid in ids:
        for row in db.scalars(select(AuditLog).where(AuditLog.actor_id == uid)):
            db.delete(row)
        db.delete(db.get(User, uid))
    db.commit()


@pytest.mark.parametrize("srn", SRNS)
def test_srn_login_any_case(client, srn_students, srn: str) -> None:  # type: ignore[no-untyped-def]
    a = _post(client, srn, portal="student")
    b = _post(client, srn.lower(), portal="student")
    assert a.status_code == b.status_code == 200
    me = lambda r: client.get(  # noqa: E731
        f"{API}/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}
    ).json()["usn"]
    assert me(a) == me(b) == srn


def test_old_seed_login_still_works(client) -> None:  # type: ignore[no-untyped-def]
    assert _post(client, "1KE23CS001", portal="student").status_code == 200
    assert _post(client, "1ke23cs001", portal="student").status_code == 200


def test_wrong_portal_looks_like_wrong_password(client) -> None:  # type: ignore[no-untyped-def]
    wrong_pw = _post(client, "1KE23CS001", pw="nope", portal="student")
    wrong_portal = _post(client, "1KE23CS001", portal="staff")  # correct password, wrong portal
    assert wrong_pw.status_code == wrong_portal.status_code == 401
    assert wrong_pw.json() == wrong_portal.json() == {"detail": "Invalid credentials"}


def test_wrong_portal_does_not_count_as_failed_login(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    for _ in range(6):
        assert _post(client, "1KE23CS001", portal="admin").status_code == 401
    assert _post(client, "1KE23CS001", portal="student").status_code == 200  # never locked


def test_five_wrong_passwords_lock_then_unlock(client, db: Session, srn_students) -> None:  # type: ignore[no-untyped-def]
    assert (
        settings.rate_limit_enabled is False
    )  # the per-IP throttle is off, so it cannot interfere
    srn = SRNS[0]
    codes = [_post(client, srn, pw="bad", portal="student").status_code for _ in range(5)]
    assert codes == [401, 401, 401, 401, 401]  # the fifth wrong password is still a 401 ...
    assert (
        _post(client, srn, portal="student").status_code == 423
    )  # ... the next, even correct, is locked
    assert (
        db.scalar(
            select(AuditLog).where(
                AuditLog.action == "auth.locked", AuditLog.entity == f"user:{srn_students[0]}"
            )
        )
        is not None
    )
    user = db.get(User, srn_students[0])
    assert user is not None
    db.refresh(user)
    user.locked_until = datetime.now(UTC) - timedelta(minutes=1)  # lock expires
    db.commit()
    assert _post(client, srn, portal="student").status_code == 200
    db.refresh(user)
    assert user.failed_logins == 0 and user.locked_until is None
