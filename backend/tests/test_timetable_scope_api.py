"""Phase 11A-2: API tests for scope parameter in timetable endpoints."""

from sqlalchemy.orm import Session

from app.models import TimetableDraft
from app.modules.timetable import service as timetable_service
from tests.conftest import login

API = "/api/v1"
ADMIN = "examsection@demo.edu"
YEAR = "2025-26"


def test_create_auto_draft_with_scope(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    """POST /timetable/drafts/auto with scope='3' creates draft with scope='3'."""
    h = login(client, ADMIN)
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
    assert r.status_code == 202
    data = r.json()
    assert data["scope"] == "3"

    # Verify in database
    draft = db.get(TimetableDraft, data["id"])
    assert draft is not None
    assert draft.scope == "3"


def test_create_auto_draft_default_scope(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    """POST /timetable/drafts/auto without scope defaults to ''."""
    h = login(client, ADMIN)
    r = client.post(
        f"{API}/timetable/drafts/auto",
        headers=h,
        json={
            "academic_year": YEAR,
            "start_date": "2026-01-05",
            "end_date": "2026-01-20",
            # No scope parameter
        },
    )
    assert r.status_code == 202
    data = r.json()
    assert data["scope"] == ""

    # Verify in database
    draft = db.get(TimetableDraft, data["id"])
    assert draft is not None
    assert draft.scope == ""


def test_publish_scoped_draft(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    """Publishing a draft with scope='5' creates exams with scope='5'."""
    h = login(client, ADMIN)

    # Create draft with scope="5"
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
    assert r.status_code == 202
    draft_id = r.json()["id"]

    # Run the draft job
    draft = db.get(TimetableDraft, draft_id)
    assert draft is not None
    timetable_service.run_draft_job(db, draft_id)
    db.refresh(draft)
    assert draft.status.value == "READY"

    # Publish
    r = client.post(f"{API}/timetable/drafts/{draft_id}/publish", headers=h)
    assert r.status_code == 200

    # Verify exams created with scope="5"
    from app.models import Exam

    exams = db.query(Exam).filter(Exam.academic_year == YEAR, Exam.scope == "5").all()
    assert len(exams) > 0, "Should have exams with scope='5'"

    # Verify all created exams have scope="5"
    for exam in exams:
        assert exam.scope == "5"


def test_scope_in_response(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    """GET /timetable/drafts/{id} includes scope in response."""
    h = login(client, ADMIN)

    # Create draft
    r = client.post(
        f"{API}/timetable/drafts/auto",
        headers=h,
        json={
            "academic_year": YEAR,
            "start_date": "2026-01-05",
            "end_date": "2026-01-20",
            "scope": "7",
        },
    )
    draft_id = r.json()["id"]

    # Get draft
    r = client.get(f"{API}/timetable/drafts/{draft_id}", headers=h)
    assert r.status_code == 200
    data = r.json()
    assert "scope" in data
    assert data["scope"] == "7"
