"""Comprehensive tests for exam cycle registry: CRUD, lifecycle, and status enforcement.

Covers:
- Create cycle and verify all fields
- List cycles by academic_year
- Close cycle (OPEN -> CLOSED), verify status and closed_at
- Archive cycle (CLOSED -> ARCHIVED), verify status
- Duplicate creation returns existing cycle
- Cycle status enforcement on timetable publish (CLOSED/ARCHIVED -> 409)
- Cycle status enforcement on seating confirm (CLOSED/ARCHIVED -> 409)
- Cycle status enforcement on duty publish (CLOSED/ARCHIVED -> 409)
- GET /cycles?academic_year=X filters correctly
- GET /cycles/{id} returns single cycle
- PATCH /cycles/{id} updates note field

Design notes
------------
Each test uses a year suffix that is unique to that test (CR01..CR13) to prevent
cycles created by one test from interfering with another.  The shared in-memory SQLite
engine is session-scoped, so rows persist across tests in the same run.
Cycle enforcement tests that need a timetable draft in READY state inject the draft
directly into the database (bypassing the enrollment-driven auto-scheduler) so they
are independent of seed enrollment data.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    DraftSource,
    DraftStatus,
    DutyPlan,
    DutyPlanStatus,
    ExamCycle,
    ExamCycleStatus,
    ExamCycleTerm,
    PlanStatus,
    SeatingPlan,
    TimetableDraft,
    User,
)
from tests.conftest import login

API = "/api/v1"
ADMIN = "examsection@demo.edu"
SEED_YEAR = "2025-26"  # the year that has enrollment data in the shared DB


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _create_cycle(client, h, year: str, term: str = "ODD") -> dict:
    r = client.post(f"{API}/cycles", headers=h, json={"academic_year": year, "term": term})
    assert r.status_code == 201, r.text
    return r.json()


def _admin_user(db: Session) -> User:
    return db.scalar(select(User).where(User.email == ADMIN))  # type: ignore[return-value]


def _ready_draft(
    db: Session, inst_id: int, year: str, scope: str, creator_id: int
) -> TimetableDraft:
    """Insert a TimetableDraft directly in READY state to bypass enrollment dependency."""
    draft = TimetableDraft(
        institution_id=inst_id,
        academic_year=year,
        scope=scope,
        source=DraftSource.AUTO,
        status=DraftStatus.READY,
        created_by=creator_id,
        entries=[],  # empty entries — publish succeeds (no exams inserted)
        params={"start_date": "2099-01-05", "end_date": "2099-01-20"},
    )
    db.add(draft)
    db.commit()
    db.refresh(draft)
    return draft


def _ready_seating(
    db: Session, inst_id: int, year: str, scope: str, creator_id: int
) -> SeatingPlan:
    """Insert a SeatingPlan in READY state so the cycle check fires on confirm."""
    plan = SeatingPlan(
        institution_id=inst_id,
        academic_year=year,
        scope=scope,
        status=PlanStatus.READY,
        created_by=creator_id,
        summary={
            "ok": True,
            "infeasible_sessions": [],
            "signature": "test-sig",
        },
        storage_key=None,
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return plan


def _ready_duty(db: Session, inst_id: int, year: str, scope: str, creator_id: int) -> DutyPlan:
    """Insert a DutyPlan in READY state so the cycle check fires on publish."""
    plan = DutyPlan(
        institution_id=inst_id,
        academic_year=year,
        scope=scope,
        status=DutyPlanStatus.READY,
        created_by=creator_id,
        summary={
            "ok": True,
            "sessions": [],
            "signature": "test-sig",
            "validation": {"errors": 0},
        },
        result={"rosters": []},
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return plan


# ---------------------------------------------------------------------------
# 1. Test create cycle - create a new cycle and verify all fields
# ---------------------------------------------------------------------------


def test_create_cycle_all_fields(client, db: Session) -> None:
    """POST /cycles creates a cycle; all required fields are present in the response."""
    h = login(client, ADMIN)
    year = "2099-CR01"
    r = client.post(f"{API}/cycles", headers=h, json={"academic_year": year, "term": "ODD"})
    assert r.status_code == 201, r.text
    data = r.json()

    assert data["academic_year"] == year
    assert data["term"] == "ODD"
    assert data["status"] == "OPEN"
    assert data["created_at"] is not None
    assert data["closed_at"] is None
    assert "id" in data
    assert isinstance(data["id"], int)

    # Verify the row exists in the database with the correct ORM values
    cycle = db.get(ExamCycle, data["id"])
    assert cycle is not None
    assert cycle.academic_year == year
    assert cycle.term == ExamCycleTerm.ODD
    assert cycle.status == ExamCycleStatus.OPEN
    assert cycle.closed_at is None


# ---------------------------------------------------------------------------
# 2. Test list cycles - create multiple and list by academic_year
# ---------------------------------------------------------------------------


def test_list_cycles_by_academic_year(client, db: Session) -> None:
    """GET /cycles?academic_year=X returns all cycles for that year, not others."""
    h = login(client, ADMIN)
    year_a = "2099-CR02a"
    year_b = "2099-CR02b"

    _create_cycle(client, h, year_a, "ODD")
    _create_cycle(client, h, year_a, "EVEN")
    _create_cycle(client, h, year_b, "ODD")

    r = client.get(f"{API}/cycles", headers=h, params={"academic_year": year_a})
    assert r.status_code == 200, r.text
    data = r.json()
    assert all(c["academic_year"] == year_a for c in data)
    assert {c["term"] for c in data} == {"ODD", "EVEN"}

    # year_b's cycle must not appear
    r2 = client.get(f"{API}/cycles", headers=h, params={"academic_year": year_b})
    ids_a = {c["id"] for c in data}
    ids_b = {c["id"] for c in r2.json()}
    assert ids_a.isdisjoint(ids_b)


# ---------------------------------------------------------------------------
# 3. Test close cycle - close a cycle, verify status and closed_at timestamp
# ---------------------------------------------------------------------------


def test_close_cycle_sets_status_and_timestamp(client, db: Session) -> None:
    """POST /cycles/{id}/close transitions OPEN -> CLOSED and sets closed_at."""
    h = login(client, ADMIN)
    cycle = _create_cycle(client, h, "2099-CR03", "EVEN")
    cycle_id = cycle["id"]

    r = client.post(f"{API}/cycles/{cycle_id}/close", headers=h)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "CLOSED"
    assert data["closed_at"] is not None

    db.expire_all()
    row = db.get(ExamCycle, cycle_id)
    assert row is not None
    assert row.status == ExamCycleStatus.CLOSED
    assert row.closed_at is not None


# ---------------------------------------------------------------------------
# 4. Test archive cycle - archive a cycle, verify status
# ---------------------------------------------------------------------------


def test_archive_cycle_sets_status(client, db: Session) -> None:
    """POST /cycles/{id}/archive transitions CLOSED -> ARCHIVED."""
    h = login(client, ADMIN)
    cycle = _create_cycle(client, h, "2099-CR04", "ODD")
    cycle_id = cycle["id"]

    # Must close before archiving
    r = client.post(f"{API}/cycles/{cycle_id}/close", headers=h)
    assert r.status_code == 200, r.text

    r = client.post(f"{API}/cycles/{cycle_id}/archive", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ARCHIVED"

    db.expire_all()
    row = db.get(ExamCycle, cycle_id)
    assert row is not None
    assert row.status == ExamCycleStatus.ARCHIVED


# ---------------------------------------------------------------------------
# 5. Test duplicate creation returns existing cycle
# ---------------------------------------------------------------------------


def test_duplicate_creation_returns_existing_cycle(client, db: Session) -> None:
    """POST /cycles with the same (year, term) twice returns the existing cycle unchanged."""
    h = login(client, ADMIN)
    year = "2099-CR05"
    first = _create_cycle(client, h, year, "ODD")
    second = _create_cycle(client, h, year, "ODD")

    assert first["id"] == second["id"]
    assert first["status"] == second["status"]
    assert first["academic_year"] == second["academic_year"]
    assert first["term"] == second["term"]

    # Exactly one row in DB for this combination
    rows = (
        db.query(ExamCycle)
        .filter(
            ExamCycle.academic_year == year,
            ExamCycle.term == ExamCycleTerm.ODD,
        )
        .all()
    )
    assert len(rows) == 1


# ---------------------------------------------------------------------------
# 6. Test cycle status enforcement on timetable publish (CLOSED/ARCHIVED -> 409)
# ---------------------------------------------------------------------------


def test_timetable_publish_blocked_when_cycle_closed(client, db: Session) -> None:
    """Publishing a timetable draft for a CLOSED cycle returns 409 Conflict."""
    h = login(client, ADMIN)
    year = "2099-CR06a"
    admin = _admin_user(db)
    assert admin is not None

    cycle = _create_cycle(client, h, year, "ODD")
    cycle_id = cycle["id"]
    client.post(f"{API}/cycles/{cycle_id}/close", headers=h)

    # scope="1" maps to ODD term; draft is READY but publish should be blocked
    draft = _ready_draft(db, admin.institution_id, year, "1", admin.id)

    r = client.post(f"{API}/timetable/drafts/{draft.id}/publish", headers=h)
    assert r.status_code == 409, r.text
    body = r.json()
    # Either "CLOSED" appears in the message or "OPEN" (the enforcement message says
    # the cycle is not OPEN / is CLOSED)
    assert "CLOSED" in str(body) or "OPEN" in str(body)


def test_timetable_publish_blocked_when_cycle_archived(client, db: Session) -> None:
    """Publishing a timetable draft for an ARCHIVED cycle returns 409 Conflict."""
    h = login(client, ADMIN)
    year = "2099-CR06b"
    admin = _admin_user(db)
    assert admin is not None

    cycle = _create_cycle(client, h, year, "EVEN")
    cycle_id = cycle["id"]
    client.post(f"{API}/cycles/{cycle_id}/close", headers=h)
    client.post(f"{API}/cycles/{cycle_id}/archive", headers=h)

    # scope="2" maps to EVEN term
    draft = _ready_draft(db, admin.institution_id, year, "2", admin.id)

    r = client.post(f"{API}/timetable/drafts/{draft.id}/publish", headers=h)
    assert r.status_code == 409, r.text
    body = r.json()
    assert "ARCHIVED" in str(body) or "OPEN" in str(body)


# ---------------------------------------------------------------------------
# 7. Test cycle status enforcement on seating confirm (CLOSED/ARCHIVED -> 409)
# ---------------------------------------------------------------------------


def test_seating_confirm_blocked_when_cycle_closed(client, db: Session) -> None:
    """Confirming a seating plan for a CLOSED cycle returns 409 Conflict."""
    h = login(client, ADMIN)
    year = "2099-CR07a"
    admin = _admin_user(db)
    assert admin is not None

    # Create and close an ODD cycle
    cycle = _create_cycle(client, h, year, "ODD")
    cycle_id = cycle["id"]
    client.post(f"{API}/cycles/{cycle_id}/close", headers=h)

    # scope="1" -> ODD; plan is READY but confirm should be blocked
    plan = _ready_seating(db, admin.institution_id, year, "1", admin.id)

    r = client.post(f"{API}/seating/plans/{plan.id}/confirm", headers=h)
    assert r.status_code == 409, r.text


def test_seating_confirm_blocked_when_cycle_archived(client, db: Session) -> None:
    """Confirming a seating plan for an ARCHIVED cycle returns 409 Conflict."""
    h = login(client, ADMIN)
    year = "2099-CR07b"
    admin = _admin_user(db)
    assert admin is not None

    cycle = _create_cycle(client, h, year, "EVEN")
    cycle_id = cycle["id"]
    client.post(f"{API}/cycles/{cycle_id}/close", headers=h)
    client.post(f"{API}/cycles/{cycle_id}/archive", headers=h)

    # scope="4" -> EVEN
    plan = _ready_seating(db, admin.institution_id, year, "4", admin.id)

    r = client.post(f"{API}/seating/plans/{plan.id}/confirm", headers=h)
    assert r.status_code == 409, r.text


# ---------------------------------------------------------------------------
# 8. Test cycle status enforcement on duty publish (CLOSED/ARCHIVED -> 409)
# ---------------------------------------------------------------------------


def test_duty_publish_blocked_when_cycle_closed(client, db: Session) -> None:
    """Publishing a duty plan for a CLOSED cycle scope returns 409 Conflict."""
    h = login(client, ADMIN)
    year = "2099-CR08a"
    admin = _admin_user(db)
    assert admin is not None

    cycle = _create_cycle(client, h, year, "ODD")
    cycle_id = cycle["id"]
    client.post(f"{API}/cycles/{cycle_id}/close", headers=h)

    plan = _ready_duty(db, admin.institution_id, year, "1", admin.id)

    r = client.post(f"{API}/duty/plans/{plan.id}/publish", headers=h)
    assert r.status_code == 409, r.text


def test_duty_publish_blocked_when_cycle_archived(client, db: Session) -> None:
    """Publishing a duty plan for an ARCHIVED cycle scope returns 409 Conflict."""
    h = login(client, ADMIN)
    year = "2099-CR08b"
    admin = _admin_user(db)
    assert admin is not None

    cycle = _create_cycle(client, h, year, "EVEN")
    cycle_id = cycle["id"]
    client.post(f"{API}/cycles/{cycle_id}/close", headers=h)
    client.post(f"{API}/cycles/{cycle_id}/archive", headers=h)

    plan = _ready_duty(db, admin.institution_id, year, "2", admin.id)

    r = client.post(f"{API}/duty/plans/{plan.id}/publish", headers=h)
    assert r.status_code == 409, r.text


# ---------------------------------------------------------------------------
# 9. Test GET /cycles?academic_year=X filters correctly
# ---------------------------------------------------------------------------


def test_list_cycles_filters_by_academic_year(client, db: Session) -> None:
    """GET /cycles?academic_year=X returns only cycles for that exact year."""
    h = login(client, ADMIN)
    year_x = "2099-CR09x"
    year_y = "2099-CR09y"

    _create_cycle(client, h, year_x, "ODD")
    _create_cycle(client, h, year_y, "EVEN")

    r = client.get(f"{API}/cycles", headers=h, params={"academic_year": year_x})
    assert r.status_code == 200, r.text
    for c in r.json():
        assert c["academic_year"] == year_x

    r = client.get(f"{API}/cycles", headers=h, params={"academic_year": year_y})
    assert r.status_code == 200, r.text
    for c in r.json():
        assert c["academic_year"] == year_y


# ---------------------------------------------------------------------------
# 10. Test GET /cycles/{id} returns single cycle
# ---------------------------------------------------------------------------


def test_get_single_cycle_by_id(client, db: Session) -> None:
    """GET /cycles/{id} returns exactly the requested cycle."""
    h = login(client, ADMIN)
    created = _create_cycle(client, h, "2099-CR10", "ODD")
    cycle_id = created["id"]

    r = client.get(f"{API}/cycles/{cycle_id}", headers=h)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["id"] == cycle_id
    assert data["academic_year"] == "2099-CR10"
    assert data["term"] == "ODD"
    assert data["status"] == "OPEN"


def test_get_cycle_not_found_returns_404(client, db: Session) -> None:
    """GET /cycles/{id} with a nonexistent id returns 404."""
    h = login(client, ADMIN)
    r = client.get(f"{API}/cycles/999999", headers=h)
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# 11. Test PATCH /cycles/{id} updates note field
# ---------------------------------------------------------------------------


def test_patch_cycle_updates_note(client, db: Session) -> None:
    """PATCH /cycles/{id} with a note updates the note field."""
    h = login(client, ADMIN)
    cycle = _create_cycle(client, h, "2099-CR11a", "EVEN")
    cycle_id = cycle["id"]

    note_text = "Rescheduled due to public holiday; exams moved to January."
    r = client.patch(f"{API}/cycles/{cycle_id}", headers=h, json={"note": note_text})
    assert r.status_code == 200, r.text
    assert r.json()["note"] == note_text

    db.expire_all()
    row = db.get(ExamCycle, cycle_id)
    assert row is not None
    assert row.note == note_text


def test_patch_cycle_clears_note(client, db: Session) -> None:
    """PATCH /cycles/{id} with note=None clears an existing note."""
    h = login(client, ADMIN)
    cycle = _create_cycle(client, h, "2099-CR11b", "ODD")
    cycle_id = cycle["id"]

    # Set a note first, then clear it
    client.patch(f"{API}/cycles/{cycle_id}", headers=h, json={"note": "Some note"})
    r = client.patch(f"{API}/cycles/{cycle_id}", headers=h, json={"note": None})
    assert r.status_code == 200, r.text
    assert r.json()["note"] is None
