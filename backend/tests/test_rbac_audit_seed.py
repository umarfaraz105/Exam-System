import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, Block, Building, Course, Role, Student, User
from tests.conftest import login

ADMIN, FAC, STU = "examsection@demo.edu", "faculty10@demo.edu", "1ke23cs001@demo.edu"
API = "/api/v1"


def test_seed_counts(db: Session) -> None:
    assert db.scalar(select(func.count()).select_from(Student)) >= 300
    assert db.scalar(select(func.count()).select_from(User).where(User.role == Role.FACULTY)) == 40
    assert db.scalar(select(func.count()).select_from(Block)) >= 20
    assert {b.name for b in db.scalars(select(Building))} == {"EC", "Civil", "MBA"}
    assert db.scalar(select(func.count()).select_from(Course).where(Course.is_elective)) > 0


def test_seed_idempotent(db: Session) -> None:
    from app.seed.run import seed

    assert seed(db) == {"skipped": 1, "staff_added": 0}


@pytest.mark.parametrize(
    ("email", "redirect"), [(ADMIN, "/admin"), (FAC, "/faculty"), (STU, "/student")]
)
def test_login_redirect(client, email: str, redirect: str) -> None:  # type: ignore[no-untyped-def]
    r = client.post(f"{API}/auth/login", json={"email": email, "password": "Passw0rd!"})
    assert r.status_code == 200 and r.json()["redirect"] == redirect


def test_bad_login(client) -> None:  # type: ignore[no-untyped-def]
    assert (
        client.post(f"{API}/auth/login", json={"email": ADMIN, "password": "x"}).status_code == 401
    )


@pytest.mark.parametrize("path", ["/admin/rules", "/admin/audit-logs", "/students", "/auth/me"])
def test_unauthenticated_401(client, path: str) -> None:  # type: ignore[no-untyped-def]
    assert client.get(API + path).status_code == 401


@pytest.mark.parametrize("email", [FAC, STU])
def test_non_admin_blocked_from_admin(client, email: str) -> None:  # type: ignore[no-untyped-def]
    h = login(client, email)
    assert client.get(f"{API}/admin/rules", headers=h).status_code == 403
    assert client.get(f"{API}/admin/audit-logs", headers=h).status_code == 403
    assert (
        client.put(
            f"{API}/admin/rules/duty.blocks_per_reliever", json={"value": "4"}, headers=h
        ).status_code
        == 403
    )


def test_student_blocked_from_student_list_faculty_allowed(client) -> None:  # type: ignore[no-untyped-def]
    assert client.get(f"{API}/students", headers=login(client, STU)).status_code == 403
    r = client.get(f"{API}/students?size=10", headers=login(client, FAC))
    assert r.status_code == 200 and len(r.json()["items"]) == 10 and r.json()["total"] >= 300


def test_faculty_blocked_from_student_seat(client) -> None:  # type: ignore[no-untyped-def]
    assert client.get(f"{API}/me/seat", headers=login(client, FAC)).status_code == 403
    assert client.get(f"{API}/me/seat", headers=login(client, STU)).status_code == 200


def test_admin_rule_change_is_audited(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    h = login(client, ADMIN)
    r = client.put(f"{API}/admin/rules/duty.blocks_per_reliever", json={"value": "4"}, headers=h)
    assert r.status_code == 200
    row = db.scalars(
        select(AuditLog).where(AuditLog.action == "rule.update").order_by(AuditLog.id.desc())
    ).first()
    assert (
        row is not None
        and row.before == {"value": "5"}
        and row.after == {"value": "4"}
        and row.actor_id
    )
    listing = client.get(f"{API}/admin/audit-logs?action=rule.update", headers=h).json()
    assert listing["total"] >= 1
    assert client.put(f"{API}/admin/rules/nope", json={"value": "1"}, headers=h).status_code == 404
    client.put(f"{API}/admin/rules/duty.blocks_per_reliever", json={"value": "5"}, headers=h)


def test_admin_login_audited(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    login(client, ADMIN)
    assert (
        db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.login"))
        >= 1
    )
