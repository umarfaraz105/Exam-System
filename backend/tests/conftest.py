"""Test fixtures: in-memory SQLite (StaticPool), seeded data, dependency override."""

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.db import get_session
from app.main import app
from app.models import Role, User
from app.models.base import Base
from app.seed.run import SEED_PASSWORD, seed

settings.cache_enabled = False
settings.run_jobs_inline = True


@pytest.fixture(scope="session")
def engine():  # type: ignore[no-untyped-def]
    pg_url = os.environ.get("TEST_DATABASE_URL")  # set it to run the WHOLE suite on PostgreSQL
    if pg_url:
        eng = create_engine(pg_url)
        Base.metadata.drop_all(eng)
    else:
        eng = create_engine(
            "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
        )
    Base.metadata.create_all(eng)
    with Session(eng) as s:
        seed(s)
    return eng


@pytest.fixture
def client(engine, monkeypatch, tmp_path_factory) -> Iterator[TestClient]:  # type: ignore[no-untyped-def]
    maker = sessionmaker(bind=engine, autoflush=False)
    import app.modules.duty.tasks as duty_tasks
    import app.modules.notifications.tasks as nt_tasks
    import app.modules.orders.tasks as or_tasks
    import app.modules.seating.tasks as se_tasks
    import app.modules.timetable.tasks as tt_tasks

    monkeypatch.setattr(tt_tasks, "SessionLocal", maker)  # background jobs use the test DB
    monkeypatch.setattr(se_tasks, "SessionLocal", maker)
    monkeypatch.setattr(settings, "storage_path", str(tmp_path_factory.mktemp("storage")))
    monkeypatch.setattr(duty_tasks, "SessionLocal", maker)
    monkeypatch.setattr(nt_tasks, "SessionLocal", maker)
    monkeypatch.setattr(or_tasks, "SessionLocal", maker)

    def override() -> Iterator[Session]:
        with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def db(engine) -> Iterator[Session]:  # type: ignore[no-untyped-def]
    with Session(engine) as s:
        yield s


def login(client: TestClient, email: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": SEED_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


__all__ = ["login", "Role", "User"]


@pytest.fixture(scope="session", autouse=True)
def _announce_database(engine):  # type: ignore[no-untyped-def]
    """Make it impossible to misread which database the suite ran on."""
    print(f"\n[tests] database dialect: {engine.dialect.name}")
