import io

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Table
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AuditLog, CourseRegistration
from app.modules.registration import parsing, tasks
from tests.conftest import login

API = "/api/v1"
HOD_CSE, HOD_ECE, TEACHER, STU, ADMIN = (
    "faculty1@demo.edu",
    "faculty2@demo.edu",
    "faculty10@demo.edu",
    "1ke23cs001@demo.edu",
    "examsection@demo.edu",
)
HDR = "usn,course_code,semester,academic_year\n"


@pytest.fixture(autouse=True)
def tmp_storage(tmp_path, monkeypatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "storage_path", str(tmp_path))


def up(client, who: str, csv: str, year: str = "2026-27", name: str = "r.csv", **form):  # type: ignore[no-untyped-def]
    return client.post(
        f"{API}/registration/uploads",
        headers=login(client, who),
        files={"file": (name, csv.encode(), "text/csv")},
        data={"academic_year": year, **form},
    )


def count(db: Session, year: str) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(CourseRegistration)
            .where(CourseRegistration.academic_year == year)
        )
        or 0
    )


def test_template_download(client) -> None:  # type: ignore[no-untyped-def]
    r = client.get(f"{API}/registration/template.csv", headers=login(client, HOD_CSE))
    assert r.status_code == 200 and r.text.startswith("usn,course_code,semester,academic_year")


def test_bad_rows_reported_precisely(client) -> None:  # type: ignore[no-untyped-def]
    csv = HDR + "\n".join(
        [
            "1KE23CS001,CSE301,5,2026-27",  # row 1 ok
            "1KE23CS001,CSE301,5,2026-27",  # row 2 duplicate
            "NOPE999,CSE301,5,2026-27",  # row 3 unknown usn
            "1KE23EC001,CSE301,5,2026-27",  # row 4 other dept
            "1KE23CS002,CSE Core 1,5,2026-27",  # row 5 course name, not code
            "1KE23CS003,CSE302,9,2026",  # row 6 bad semester + year
            "1KE23CS004,CSE304,5,2026-27",  # row 7 ok
        ]
    )
    r = up(client, HOD_CSE, csv)
    assert r.status_code == 201 and r.json()["status"] == "PREVIEW"
    assert (r.json()["total_rows"], r.json()["valid_rows"], r.json()["error_rows"]) == (7, 2, 5)
    rows = client.get(
        f"{API}/registration/uploads/{r.json()['id']}?errors_only=true",
        headers=login(client, HOD_CSE),
    ).json()["rows"]
    by = {x["row"]: x["errors"] for x in rows}
    assert by[2] == ["duplicate of row 1"]
    assert "not found" in by[3][0]
    assert "belongs to department ECE" in by[4][0]
    assert "use course code CSE301" in by[5][0]
    assert len(by[6]) == 2 and set(by) == {2, 3, 4, 5, 6}


def test_missing_columns_is_file_error(client) -> None:  # type: ignore[no-untyped-def]
    r = up(client, HOD_CSE, "usn,code\n1KE23CS001,CSE301\n")
    assert r.json()["status"] == "FAILED" and "Missing required column" in r.json()["file_error"]


def test_confirm_blocked_with_errors_then_partial(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    r = up(
        client,
        HOD_CSE,
        HDR + "1KE23CS010,CSE301,5,2026-27\nBAD,CSE301,5,2026-27\n",
        year="2026-27",
        name="p.csv",
    )
    uid, h = r.json()["id"], login(client, HOD_CSE)
    assert client.post(f"{API}/registration/uploads/{uid}/confirm", headers=h).status_code == 409
    ok = client.post(f"{API}/registration/uploads/{uid}/confirm?allow_partial=true", headers=h)
    assert ok.json() == {
        "status": "SAVED",
        "inserted": 1,
        "already_present": 0,
        "skipped_invalid": 1,
    }


def test_save_keyed_by_course_code_and_idempotent(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    csv = (
        HDR
        + "1KE23CS020,CSE301,5,2027-28\n1KE23CS020,CSEE1,5,2027-28\n1KE23CS021,CSE301,5,2027-28\n"
    )
    h = login(client, HOD_CSE)
    r1 = up(client, HOD_CSE, csv, year="2027-28")
    r2 = up(client, HOD_CSE, csv, year="2027-28")  # duplicate upload
    assert (
        r2.status_code == 200
        and r2.json()["duplicate"] is True
        and r2.json()["id"] == r1.json()["id"]
    )
    uid = r1.json()["id"]
    assert (
        client.post(f"{API}/registration/uploads/{uid}/confirm", headers=h).json()["inserted"] == 3
    )
    again = client.post(f"{API}/registration/uploads/{uid}/confirm", headers=h).json()
    assert again["inserted"] == 0 and count(db, "2027-28") == 3
    # a re-formatted file with the same rows: new upload, but no duplicate registrations
    r3 = up(client, HOD_CSE, csv + "\n", year="2027-28")
    c3 = client.post(f"{API}/registration/uploads/{r3.json()['id']}/confirm", headers=h).json()
    assert c3["inserted"] == 0 and c3["already_present"] == 3 and count(db, "2027-28") == 3


def test_rbac_and_department_scope(client) -> None:  # type: ignore[no-untyped-def]
    assert up(client, TEACHER, HDR).status_code == 403  # non-HOD faculty
    assert up(client, STU, HDR).status_code == 403  # student
    assert up(client, HOD_CSE, HDR, department="ECE").status_code == 403
    r = up(client, ADMIN, HDR + "1KE23EC001,ECE301,5,2026-27\n", department="ECE")
    assert r.status_code == 201 and r.json()["valid_rows"] == 1
    other = client.get(
        f"{API}/registration/uploads/{r.json()['id']}", headers=login(client, HOD_CSE)
    )
    assert other.status_code == 403  # CSE HOD can't see ECE upload
    assert (
        client.get(
            f"{API}/registration/uploads/{r.json()['id']}", headers=login(client, HOD_ECE)
        ).status_code
        == 200
    )


def test_rejects_wrong_file_type(client) -> None:  # type: ignore[no-untyped-def]
    assert up(client, HOD_CSE, "x", name="a.xlsx").status_code == 422


def test_status_per_department(client) -> None:  # type: ignore[no-untyped-def]
    a = login(client, ADMIN)
    seeded = client.get(f"{API}/admin/registration/status?academic_year=2025-26", headers=a).json()[
        "departments"
    ]
    assert {d["department"]: d["status"] for d in seeded} == {
        "CIVIL": "COMPLETE",
        "CSE": "COMPLETE",
        "ECE": "COMPLETE",
    }
    fresh = client.get(f"{API}/admin/registration/status?academic_year=2030-31", headers=a).json()[
        "departments"
    ]
    assert all(d["status"] == "NOT_STARTED" and d["students_registered"] == 0 for d in fresh)
    assert (
        client.get(
            f"{API}/admin/registration/status?academic_year=2025-26", headers=login(client, HOD_CSE)
        ).status_code
        == 403
    )


def test_large_file_goes_to_background(client, db: Session, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    queued: list[int] = []
    monkeypatch.setattr(tasks, "enqueue", queued.append)
    monkeypatch.setattr(settings, "registration_async_bytes", 10)
    r = up(client, HOD_CSE, HDR + "1KE23CS030,CSE301,5,2028-29\n", year="2028-29")
    assert (
        r.status_code == 202 and r.json()["status"] == "PROCESSING" and queued == [r.json()["id"]]
    )
    from app.modules.registration.service import process_upload

    done = process_upload(db, r.json()["id"])  # what the worker runs; retry-safe
    again = process_upload(db, r.json()["id"])
    assert done.status.value == "PREVIEW" and again.valid_rows == 1


def test_confirm_before_processing_conflict(client, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(tasks, "enqueue", lambda _i: None)
    monkeypatch.setattr(settings, "registration_async_bytes", 10)
    r = up(client, HOD_CSE, HDR + "1KE23CS031,CSE301,5,2029-30\n", year="2029-30")
    c = client.post(
        f"{API}/registration/uploads/{r.json()['id']}/confirm", headers=login(client, HOD_CSE)
    )
    assert c.status_code == 409


def _pdf(rows: list[list[str]]) -> bytes:
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4).build(
        [Table(rows, style=[("GRID", (0, 0), (-1, -1), 1, "black")])]
    )
    return buf.getvalue()


def test_pdf_extraction_table() -> None:
    rows = parsing.parse_pdf(
        _pdf(
            [
                ["usn", "course_code", "semester", "academic_year"],
                ["1KE23CS001", "CSE301", "5", "2026-27"],
                ["1KE23CS002", "CSE302", "5", "2026-27"],
            ]
        )
    )
    assert rows[1] == {
        "usn": "1KE23CS002",
        "course_code": "CSE302",
        "semester": "5",
        "academic_year": "2026-27",
        "registration_type": "",
    }


def test_pdf_upload_end_to_end(client) -> None:  # type: ignore[no-untyped-def]
    pdf = _pdf(
        [
            ["usn", "course_code", "semester", "academic_year"],
            ["1KE23CS040", "CSE301", "5", "2031-32"],
        ]
    )
    r = client.post(
        f"{API}/registration/uploads",
        headers=login(client, HOD_CSE),
        files={"file": ("r.pdf", pdf, "application/pdf")},
        data={"academic_year": "2031-32"},
    )
    assert r.status_code == 201 and r.json()["valid_rows"] == 1


def test_scanned_pdf_rejected_with_message() -> None:
    from PIL import Image

    img = Image.new("RGB", (200, 200), "white")
    buf = io.BytesIO()
    img.save(buf, "PDF")
    with pytest.raises(parsing.FileError, match="no text layer"):
        parsing.parse_pdf(buf.getvalue())


def test_actions_audited(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    r = up(client, HOD_CSE, HDR + "1KE23CS050,CSE301,5,2032-33\n", year="2032-33")
    client.post(
        f"{API}/registration/uploads/{r.json()['id']}/confirm", headers=login(client, HOD_CSE)
    )
    acts = set(db.scalars(select(AuditLog.action).where(AuditLog.action.like("registration.%"))))
    assert acts == {"registration.upload", "registration.confirm"}


# ---------------- cross-department (ADMIN only), semester warnings, approval-ready model ----------------

HDR5 = "usn,course_code,semester,academic_year,registration_type\n"


def test_semester_mismatch_warning_needs_hod_confirmation(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    csv = HDR5 + "\n".join(
        [
            "1KE23CS001,CSE301,3,2033-34,",  # REGULAR + mismatch -> WARNING
            "1KE23CS002,CSE301,3,2033-34,BACKLOG",  # accepted silently
            "1KE23CS003,CSE301,3,2033-34,REPEAT",  # accepted silently
            "1KE23CS004,CSE301,5,2033-34,REGULAR",  # matches current semester
            "1KE23CS005,CSE301,5,2033-34,ARREAR",  # invalid type -> error
        ]
    )
    h = login(client, HOD_CSE)
    r = up(client, HOD_CSE, csv, year="2033-34")
    assert (r.json()["valid_rows"], r.json()["error_rows"], r.json()["warning_rows"]) == (4, 1, 1)
    rows = client.get(
        f"{API}/registration/uploads/{r.json()['id']}?warnings_only=true", headers=h
    ).json()["rows"]
    assert [x["row"] for x in rows] == [1] and "semester mismatch" in rows[0]["warnings"][0]
    uid = r.json()["id"]
    blocked = client.post(f"{API}/registration/uploads/{uid}/confirm?allow_partial=true", headers=h)
    assert blocked.status_code == 409 and "semester mismatch" in blocked.json()["detail"]
    ok = client.post(
        f"{API}/registration/uploads/{uid}/confirm?allow_partial=true&confirm_warnings=true",
        headers=h,
    )
    assert ok.status_code == 200 and ok.json()["inserted"] == 4
    saved = {
        x.usn: x
        for x in db.scalars(
            select(CourseRegistration).where(CourseRegistration.academic_year == "2033-34")
        )
    }
    assert (
        saved["1KE23CS001"].semester_mismatch is True
        and saved["1KE23CS001"].registration_type == "REGULAR"
    )
    assert (
        saved["1KE23CS002"].semester_mismatch is False
        and saved["1KE23CS002"].registration_type == "BACKLOG"
    )
    assert saved["1KE23CS003"].registration_type == "REPEAT"
    # admin can see the warning and who confirmed it
    listing = client.get(
        f"{API}/admin/registration/uploads?with_warnings=true&academic_year=2033-34",
        headers=login(client, ADMIN),
    ).json()
    assert listing["total"] == 1 and listing["items"][0]["warnings_confirmed_by"] is not None
    assert client.get(f"{API}/admin/registration/uploads", headers=h).status_code == 403


def test_admin_cross_department_upload_and_hod_cannot(client) -> None:  # type: ignore[no-untyped-def]
    csv = HDR + "1KE23EC010,CSEE1,5,2034-35\n1KE23CV010,CSEE2,5,2034-35\n"
    assert (
        up(client, HOD_CSE, csv, year="2034-35").json()["error_rows"] == 2
    )  # HOD: other departments rejected
    r = up(client, ADMIN, csv, year="2034-35")  # ADMIN, no department = all
    assert r.status_code == 201 and r.json()["department"] == "*" and r.json()["valid_rows"] == 2
    assert (
        client.post(
            f"{API}/registration/uploads/{r.json()['id']}/confirm", headers=login(client, ADMIN)
        ).json()["inserted"]
        == 2
    )
    assert (
        client.get(
            f"{API}/registration/uploads/{r.json()['id']}", headers=login(client, HOD_CSE)
        ).status_code
        == 403
    )


def test_admin_manual_registration(client, db: Session) -> None:  # type: ignore[no-untyped-def]
    rows = [{"usn": "1KE23EC020", "course_code": "CSEE1", "semester": "5"}]
    body = {"academic_year": "2035-36", "rows": rows}
    assert (
        client.post(
            f"{API}/admin/registrations", headers=login(client, HOD_CSE), json=body
        ).status_code
        == 403
    )
    assert (
        client.post(f"{API}/admin/registrations", headers=login(client, STU), json=body).status_code
        == 403
    )
    a = login(client, ADMIN)
    bad = client.post(
        f"{API}/admin/registrations",
        headers=a,
        json={
            "academic_year": "2035-36",
            "rows": [{"usn": "X", "course_code": "CSEE1", "semester": "5"}],
        },
    )
    assert bad.status_code == 422 and "not found" in bad.json()["errors"][0]["errors"][0]
    mismatch = {"academic_year": "2035-36", "rows": [{**rows[0], "semester": "7"}]}
    assert client.post(f"{API}/admin/registrations", headers=a, json=mismatch).status_code == 409
    ok = client.post(f"{API}/admin/registrations", headers=a, json=body)
    assert ok.status_code == 200 and ok.json()["inserted"] == 1
    again = client.post(f"{API}/admin/registrations", headers=a, json=body).json()
    assert again["inserted"] == 0 and again["already_present"] == 1
    reg = db.scalars(
        select(CourseRegistration).where(CourseRegistration.academic_year == "2035-36")
    ).one()
    assert (reg.source, reg.status) == ("ADMIN_MANUAL", "APPROVED")


def test_only_approved_registrations_count(db: Session) -> None:
    """Approval-flow-ready: PENDING rows (future HOD-request flow) never feed timetable/seating."""
    from app.modules.timetable import service

    db.add(
        CourseRegistration(
            institution_id=1,
            usn="1KE23CS099",
            course_code="CSE301",
            semester=5,
            academic_year="2036-37",
            status="PENDING",
            source="HOD_REQUEST",
        )
    )
    db.add(
        CourseRegistration(
            institution_id=1,
            usn="1KE23CS098",
            course_code="CSE301",
            semester=5,
            academic_year="2036-37",
        )
    )
    db.commit()
    assert service.load_enrolment(db, 1, "2036-37") == {"CSE301": {"1KE23CS098"}}


def test_template_has_registration_type(client) -> None:  # type: ignore[no-untyped-def]
    r = client.get(f"{API}/registration/template.csv", headers=login(client, HOD_CSE))
    assert r.text.splitlines()[0] == "usn,course_code,semester,academic_year,registration_type"
