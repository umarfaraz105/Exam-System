"""Timetable endpoints: drafts (auto/upload), review/edit, validate, publish, postpone, holidays, my timetable."""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_session
from app.core.timefmt import fmt_time
from app.models import (
    BacklogBatch,
    CourseRegistration,
    Exam,
    Holiday,
    Role,
    Shift,
    TimetableDraft,
    User,
)
from app.modules.auth.deps import require_perm
from app.modules.auth.permissions import Perm
from app.modules.timetable import aliases as alias_service
from app.modules.timetable import backlog_service, coverage, service, tasks, terms

router = APIRouter(tags=["timetable"])
Admin = Depends(require_perm(Perm.TIMETABLE_PUBLISH))


class HolidayOut(BaseModel):
    date: str  # ISO format
    reason: str


class AutoIn(BaseModel):
    academic_year: str
    start_date: date
    end_date: date
    scope: str = ""  # Semester scope: "" (whole year) or "1"-"8"


class EntryIn(BaseModel):
    course_code: str
    date: str | None = None
    shift: str | None = None


class PostponeIn(BaseModel):
    academic_year: str
    course_codes: list[str] = Field(min_length=1)
    reason: str = Field(min_length=3)
    new_date: date | None = None
    new_shift: Shift | None = None
    same_day_override: bool = False


class HolidayIn(BaseModel):
    date: date
    reason: str


def _draft(session: Session, user: User, draft_id: int) -> TimetableDraft:
    d = session.get(TimetableDraft, draft_id)
    if d is None or d.institution_id != user.institution_id:
        raise HTTPException(404, "Draft not found")
    return d


def _out(d: TimetableDraft, with_entries: bool = True) -> dict[str, Any]:
    out = {
        "id": d.id,
        "academic_year": d.academic_year,
        "scope": d.scope,
        "source": d.source.value,
        "status": d.status.value,
        "progress": d.progress,
        "method": d.method,
        "error": d.error,
        "validation": d.validation,
        "params": d.params,
    }
    if with_entries:
        out["entries"] = d.entries
        out["low_confidence_count"] = sum(1 for e in d.entries or [] if e.get("low_confidence"))
    return out


@router.post("/timetable/drafts/auto", status_code=202)
def auto_generate(
    body: AutoIn, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    if body.end_date < body.start_date:
        raise HTTPException(422, "end_date before start_date")
    d = service.create_auto_draft(
        session, user, body.academic_year, body.start_date, body.end_date, body.scope
    )
    tasks.enqueue(d.id)
    session.refresh(d)
    return _out(d, False)


@router.post("/timetable/drafts/upload", status_code=202)
async def upload(
    file: UploadFile = File(...),
    academic_year: str = Form(...),
    scope: str = Form(""),
    department: str = Form(""),
    semesters: str = Form(""),
    append_to: int | None = Form(None),
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    name = file.filename or "timetable.pdf"
    if not name.lower().endswith((".pdf", ".csv")):
        raise HTTPException(422, "Only .pdf or .csv files are accepted")
    data = await file.read()
    if not data or len(data) > settings.max_upload_bytes:
        raise HTTPException(422, "Empty or too-large file")
    try:
        sems = [int(x) for x in semesters.split(",") if x.strip()] if semesters else []
    except ValueError as exc:
        raise HTTPException(422, "Semesters must be numbers, for example 5,7") from exc
    if any(not 1 <= x <= 8 for x in sems):
        raise HTTPException(422, "Semesters must be between 1 and 8")
    d = service.create_upload_draft(
        session,
        user,
        academic_year,
        name,
        data,
        scope,
        department=department,
        semesters=sems,
        base_draft_id=append_to,
    )
    tasks.enqueue(d.id)
    session.refresh(d)
    return _out(d, False)


@router.get("/timetable/drafts")
def list_drafts(
    academic_year: str,
    scope: str = "",
    user: User = Admin,
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    """List timetable drafts for year, optionally filtered by scope."""
    drafts = session.scalars(
        select(TimetableDraft)
        .where(
            TimetableDraft.institution_id == user.institution_id,
            TimetableDraft.academic_year == academic_year,
            TimetableDraft.scope == scope,
        )
        .order_by(TimetableDraft.id.desc())
    )
    return [_out(d, False) for d in drafts]


@router.get("/timetable/drafts/latest")
def latest_draft(
    academic_year: str, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """The most recent draft of a year (any status), so the screen reopens where the admin left off."""
    d = session.scalar(
        select(TimetableDraft)
        .where(
            TimetableDraft.institution_id == user.institution_id,
            TimetableDraft.academic_year == academic_year,
        )
        .order_by(TimetableDraft.id.desc())
        .limit(1)
    )
    if d is None:
        raise HTTPException(404, "No timetable draft for that year")
    return _out(d)


@router.get("/timetable/drafts/{draft_id}")
def get_draft(
    draft_id: int, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    return _out(_draft(session, user, draft_id))


@router.put("/timetable/drafts/{draft_id}/entries")
def edit_entries(
    draft_id: int, body: list[EntryIn], user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    d = _draft(session, user, draft_id)
    try:
        return _out(service.update_entries(session, user, d, [e.model_dump() for e in body]))
    except service.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/timetable/departments")
def department_selectors(
    user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """Department and semester choices for the timetable upload screen, taken from student records."""
    return {"departments": coverage.department_options(service.student_pairs(session))}


@router.post("/timetable/drafts/{draft_id}/validate")
def validate(
    draft_id: int, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    d = _draft(session, user, draft_id)
    report = service.validate_entries(
        session, d.institution_id, d.academic_year, d.entries or [], d.scope
    )
    d.validation = report
    session.commit()
    return report


class PublishIn(BaseModel):
    confirm_missing_semesters: bool = False


@router.post("/timetable/drafts/{draft_id}/publish")
def publish(
    draft_id: int,
    body: PublishIn | None = None,
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    d = _draft(session, user, draft_id)
    confirm = bool(body and body.confirm_missing_semesters)
    try:
        return service.publish(session, user, d, confirm_missing_semesters=confirm)
    except service.ConflictError as exc:
        raise HTTPException(409, {"message": str(exc), "report": exc.report}) from exc


@router.post("/admin/exams/postpone")
def postpone(
    body: PostponeIn,
    user: User = Depends(require_perm(Perm.EXAM_POSTPONE)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    try:
        moved = service.postpone(
            session,
            user,
            body.academic_year,
            [c.upper() for c in body.course_codes],
            body.reason,
            body.new_date,
            body.new_shift,
            body.same_day_override,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except service.ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"rescheduled": moved}


@router.post("/admin/holidays")
def declare_holiday(
    body: HolidayIn,
    user: User = Depends(require_perm(Perm.EXAM_POSTPONE)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    try:
        return service.declare_holiday(session, user, body.date, body.reason)
    except service.ConflictError as exc:
        session.rollback()
        raise HTTPException(409, str(exc)) from exc


@router.get("/admin/holidays")
def list_holidays(
    user: User = Depends(require_perm(Perm.EXAM_POSTPONE)), session: Session = Depends(get_session)
) -> list[dict[str, str]]:
    rows = session.scalars(
        select(Holiday).where(Holiday.institution_id == user.institution_id).order_by(Holiday.date)
    )
    return [{"date": h.date.isoformat(), "reason": h.reason} for h in rows]


@router.get("/me/timetable")
def my_timetable(
    academic_year: str | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(100, ge=1, le=500),
    user: User = Depends(require_perm(Perm.TIMETABLE_VIEW)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Student: own registered courses. Faculty/admin: whole published timetable.
    Only returns exams from OPEN cycles; closed/archived cycle data is hidden from portals."""
    from app.core.cycle import get_accessible_years

    # Gate on cycle status: only return exams from cycles that are OPEN for this user's role
    accessible = get_accessible_years(session, user.institution_id, academic_year, user.role)
    if academic_year and academic_year not in accessible:
        # The requested year's cycle is closed/archived — return empty
        return {"page": page, "size": size, "items": []}

    q = select(Exam).where(Exam.institution_id == user.institution_id)
    if academic_year:
        q = q.where(Exam.academic_year == academic_year)
    elif accessible:
        # No specific year requested: restrict to accessible years only
        q = q.where(Exam.academic_year.in_(accessible))
    else:
        # No accessible open cycles at all
        return {"page": page, "size": size, "items": []}

    if user.role == Role.STUDENT:
        q = q.join(
            CourseRegistration,
            (CourseRegistration.course_code == Exam.course_code)
            & (CourseRegistration.academic_year == Exam.academic_year),
        ).where(CourseRegistration.usn == user.usn)
    rows = list(
        session.scalars(
            q.order_by(Exam.date, Exam.shift, Exam.course_code)
            .offset((page - 1) * size)
            .limit(size)
        )
    )
    aliases = [
        terms.Alias(a.old_code, a.new_code, a.effective_from_year)
        for a in alias_service.list_aliases(session, user.institution_id)
    ]
    return {
        "page": page,
        "size": size,
        "items": [
            {
                "course_code": e.course_code,
                "formerly": terms.formerly_codes(e.course_code, int(e.academic_year[:4]), aliases)
                if aliases
                else [],
                "date": e.date.isoformat(),
                "shift": e.shift.value,
                "start_time": e.start_time.strftime("%H:%M"),
                "end_time": e.end_time.strftime("%H:%M") if e.end_time else None,
                "start_time_label": fmt_time(e.start_time),
                "end_time_label": fmt_time(e.end_time) if e.end_time else None,
                "duration_minutes": round(e.duration_hours * 60),
                "duration_hours": e.duration_hours,
                "max_marks": e.max_marks,
                "status": e.status,
                "academic_year": e.academic_year,
            }
            for e in rows
        ],
    }


class SessionIn(BaseModel):
    start_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    apply_to_published: bool = False


@router.get("/admin/sessions")
def list_sessions(
    user: User = Depends(require_perm(Perm.RULES_READ)), session: Session = Depends(get_session)
) -> list[dict[str, str]]:
    sess = service.load_sessions(session, user.institution_id)
    return [
        {
            "code": c,
            "shift": sh.value,
            "start_time": sess[sh].strftime("%H:%M"),
        }
        for c, sh in (("FN", Shift.MORNING), ("AN", Shift.AFTERNOON))
    ]


@router.put("/admin/sessions/{code}")
def update_session(
    code: str,
    body: SessionIn,
    user: User = Depends(require_perm(Perm.RULES_WRITE)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    try:
        return service.update_session_time(
            session, user, code.upper(), body.start_time, body.apply_to_published
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


# ---------- Phase 12B: semester upload template and course aliases ----------


class AliasIn(BaseModel):
    old_code: str = Field(min_length=1, max_length=20)
    new_code: str = Field(min_length=1, max_length=20)
    effective_from_year: int = Field(ge=2000, le=2100)


def _alias_out(a: Any) -> dict[str, Any]:
    return {
        "id": a.id,
        "old_code": a.old_code,
        "new_code": a.new_code,
        "effective_from_year": a.effective_from_year,
    }


@router.get("/timetable/upload-template")
def timetable_upload_template(user: User = Admin) -> Response:
    """CSV template for a per-semester timetable upload (course_code, date, shift)."""
    return Response(
        terms.TIMETABLE_CSV_TEMPLATE,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="timetable-template.csv"'},
    )


@router.get("/admin/aliases")
def list_course_aliases(
    user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    return {
        "items": [_alias_out(a) for a in alias_service.list_aliases(session, user.institution_id)]
    }


@router.post("/admin/aliases", status_code=201)
def add_course_alias(
    body: AliasIn, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    try:
        row = alias_service.add_alias(
            session, user, body.old_code, body.new_code, body.effective_from_year
        )
    except service.ConflictError as exc:
        raise HTTPException(409, {"message": str(exc), "report": exc.report}) from exc
    session.commit()
    return _alias_out(row)


@router.delete("/admin/aliases/{alias_id}", status_code=204)
def delete_course_alias(
    alias_id: int, user: User = Admin, session: Session = Depends(get_session)
) -> Response:
    if not alias_service.delete_alias(session, user, alias_id):
        raise HTTPException(404, "Alias not found")
    session.commit()
    return Response(status_code=204)


@router.post("/admin/aliases/import")
async def import_course_aliases(
    file: UploadFile = File(...),
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    data = await file.read()
    if not data or len(data) > settings.max_upload_bytes:
        raise HTTPException(422, "Empty or too-large file")
    try:
        result = alias_service.import_aliases(session, user, data)
    except service.ConflictError as exc:
        raise HTTPException(409, {"message": str(exc), "report": exc.report}) from exc
    session.commit()
    return result


@router.get("/admin/aliases/template")
def course_alias_template(user: User = Admin) -> Response:
    return Response(
        terms.ALIAS_CSV_TEMPLATE,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="course-aliases-template.csv"'},
    )


class BacklogGenerateIn(BaseModel):
    academic_year: str = Field(..., description="Academic year, e.g. '2025-26'")
    term: str = Field(..., description="ODD or EVEN")
    replace: bool = Field(False, description="Supersede the active schedule of this cycle (kept as history)")


@router.post("/timetable/backlog/generate")
def backlog_generate(
    body: BacklogGenerateIn,
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Schedule every approved backlog of one cycle by the four priority rules. 409 when the cycle is not ready,
    a schedule already exists (pass replace=true), or the backlog rules are invalid."""
    try:
        return backlog_service.generate(session, user, body.academic_year, body.term, replace=body.replace)
    except service.ConflictError as exc:
        raise HTTPException(409, {"message": str(exc), "report": exc.report}) from exc


@router.get("/timetable/backlog")
def backlog_current(
    academic_year: str,
    term: str,
    batch_id: int | None = None,
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """The active backlog schedule of a cycle, or one earlier batch with batch_id. Every row with its status,
    slot, hall, invigilator and escalation reason."""
    inst = user.institution_id
    if batch_id is not None:
        batch = session.get(BacklogBatch, batch_id)
        if batch is None or batch.institution_id != inst:
            raise HTTPException(404, "backlog batch not found")
    else:
        batch = backlog_service.current_batch(session, inst, academic_year, term)
    if batch is None:
        return {"batch_id": None, "rows": [], "message": "No backlog schedule for this cycle yet."}
    return backlog_service.batch_view(session, inst, batch)


@router.get("/timetable/backlog/history")
def backlog_history(
    academic_year: str,
    user: User = Admin,
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    """Every backlog batch of one academic year (both terms, active and superseded), newest first."""
    return backlog_service.history(session, user.institution_id, academic_year)


@router.get("/timetable/holidays")
def get_holidays(
    start_date: date | None = Query(None, description="Start date for filtering holidays"),
    end_date: date | None = Query(None, description="End date for filtering holidays"),
    user: User = Depends(require_perm(Perm.TIMETABLE_VIEW)),
    session: Session = Depends(get_session),
) -> list[dict[str, str]]:
    """
    Official government/state holidays for the institution, optionally within a date range.
    The solver never schedules exams on these days.
    """
    query = select(Holiday).where(Holiday.institution_id == user.institution_id)
    if start_date:
        query = query.where(Holiday.date >= start_date)
    if end_date:
        query = query.where(Holiday.date <= end_date)
    query = query.order_by(Holiday.date)
    rows = session.scalars(query).all()
    return [{"date": h.date.isoformat(), "reason": h.reason} for h in rows]
