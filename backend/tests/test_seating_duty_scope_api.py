"""Phase 11A-2: API tests for scope parameter in seating and duty endpoints."""

from sqlalchemy.orm import Session

from app.models import DutyPlan, SeatingPlan
from app.modules.seating import service as seating_service
from app.modules.timetable import service as timetable_service
from tests.conftest import login

API = "/api/v1"
ADMIN = "examsection@demo.edu"
YEAR = "2025-26"


def test_seating_plan_with_scope(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    """POST /seating/plans with scope='3' creates plan with scope='3'."""
    h = login(client, ADMIN)

    # First, create and publish timetable with scope="3"
    r = client.post(
        f"{API}/timetable/drafts/auto",
        headers=h,
        json={
            "academic_year": YEAR,
            "start_date": "2026-01-05",
            "end_date": "2026-01-20",
            "scope": "3",
        },
    )
    draft_id = r.json()["id"]
    from app.models import TimetableDraft

    draft = db.get(TimetableDraft, draft_id)
    timetable_service.run_draft_job(db, draft_id)
    db.refresh(draft)
    r = client.post(f"{API}/timetable/drafts/{draft_id}/publish", headers=h)
    assert r.status_code == 200

    # Now create seating plan with scope="3"
    r = client.post(
        f"{API}/seating/plans",
        headers=h,
        json={"academic_year": YEAR, "scope": "3"},
    )
    assert r.status_code == 202
    data = r.json()
    assert data["scope"] == "3"

    # Verify in database
    plan = db.get(SeatingPlan, data["id"])
    assert plan is not None
    assert plan.scope == "3"


def test_duty_plan_with_scope(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    """POST /duty/plans with scope='5' creates plan with scope='5'."""
    h = login(client, ADMIN)

    # Setup: timetable + seating with scope="5"
    r = client.post(
        f"{API}/timetable/drafts/auto",
        headers=h,
        json={
            "academic_year": YEAR,
            "start_date": "2026-01-05",
            "end_date": "2026-01-20",
            "scope": "5",
        },
    )
    draft_id = r.json()["id"]
    from app.models import TimetableDraft

    draft = db.get(TimetableDraft, draft_id)
    timetable_service.run_draft_job(db, draft_id)
    db.refresh(draft)
    r = client.post(f"{API}/timetable/drafts/{draft_id}/publish", headers=h)
    assert r.status_code == 200

    # Create seating plan
    r = client.post(
        f"{API}/seating/plans",
        headers=h,
        json={"academic_year": YEAR, "scope": "5"},
    )
    plan_id = r.json()["id"]
    plan = db.get(SeatingPlan, plan_id)
    seating_service.run_plan_job(db, plan_id)
    db.refresh(plan)

    # Confirm seating
    r = client.post(f"{API}/seating/plans/{plan_id}/confirm", headers=h)
    assert r.status_code == 200

    # Create duty plan with scope="5"
    r = client.post(
        f"{API}/duty/plans",
        headers=h,
        json={"academic_year": YEAR, "scope": "5"},
    )
    assert r.status_code == 202
    data = r.json()
    assert data["scope"] == "5"

    # Verify in database
    duty_plan = db.get(DutyPlan, data["id"])
    assert duty_plan is not None
    assert duty_plan.scope == "5"


def test_seating_plan_default_scope(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    """POST /seating/plans without scope defaults to ''."""
    h = login(client, ADMIN)

    # Create and publish timetable with default scope
    r = client.post(
        f"{API}/timetable/drafts/auto",
        headers=h,
        json={
            "academic_year": YEAR,
            "start_date": "2026-01-05",
            "end_date": "2026-01-20",
        },
    )
    draft_id = r.json()["id"]
    from app.models import TimetableDraft

    draft = db.get(TimetableDraft, draft_id)
    timetable_service.run_draft_job(db, draft_id)
    db.refresh(draft)
    r = client.post(f"{API}/timetable/drafts/{draft_id}/publish", headers=h)
    assert r.status_code == 200

    # Create seating plan without scope
    r = client.post(
        f"{API}/seating/plans",
        headers=h,
        json={"academic_year": YEAR},
    )
    assert r.status_code == 202
    data = r.json()
    assert data["scope"] == ""


def test_scoped_plans_isolation(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    """Seating plans with different scopes don't interfere with each other."""
    h = login(client, ADMIN)

    # Create two timetables with different scopes
    for scope in ["2", "7"]:
        r = client.post(
            f"{API}/timetable/drafts/auto",
            headers=h,
            json={
                "academic_year": YEAR,
                "start_date": "2026-01-05",
                "end_date": "2026-01-20",
                "scope": scope,
            },
        )
        draft_id = r.json()["id"]
        from app.models import TimetableDraft

        draft = db.get(TimetableDraft, draft_id)
        timetable_service.run_draft_job(db, draft_id)
        db.refresh(draft)
        r = client.post(f"{API}/timetable/drafts/{draft_id}/publish", headers=h)
        assert r.status_code == 200

    # Create seating plans for both scopes
    scope2_plan_id = None
    scope7_plan_id = None

    for scope in ["2", "7"]:
        r = client.post(
            f"{API}/seating/plans",
            headers=h,
            json={"academic_year": YEAR, "scope": scope},
        )
        assert r.status_code == 202
        plan_id = r.json()["id"]
        if scope == "2":
            scope2_plan_id = plan_id
        else:
            scope7_plan_id = plan_id

    # Verify they have different scopes
    assert scope2_plan_id != scope7_plan_id
    plan2 = db.get(SeatingPlan, scope2_plan_id)
    plan7 = db.get(SeatingPlan, scope7_plan_id)
    assert plan2.scope == "2"
    assert plan7.scope == "7"
