"""Workflow endpoints behind the admin screens and the role portals (see docs/API.md, "Workflow and portals")."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models import User
from app.modules.auth.deps import get_current_user, require_perm
from app.modules.auth.permissions import Perm
from app.modules.workflow import portal, service

router = APIRouter(tags=["workflow"])
Admin = Depends(require_perm(Perm.REGISTRATION_STATUS))
RulesRead = Depends(require_perm(Perm.RULES_READ))
RulesWrite = Depends(require_perm(Perm.RULES_WRITE))
YEAR = Query(..., pattern=r"^\d{4}-\d{2}$")


@router.get("/meta/academic-years")
def academic_years(
    user: User = Depends(get_current_user), session: Session = Depends(get_session)
) -> dict[str, Any]:
    """Years that have data (newest first); the screens offer these in the exam-cycle selector."""
    return {"items": service.academic_years(session, user.institution_id)}


@router.get("/admin/dashboard")
def dashboard(
    academic_year: str = YEAR,
    cycle_id: int | None = Query(None),
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    return service.dashboard(session, user.institution_id, academic_year, cycle_id=cycle_id)


class RemindIn(BaseModel):
    academic_year: str = Field(pattern=r"^\d{4}-\d{2}$")
    department: str = Field(min_length=1, max_length=100)


@router.post("/admin/registration/remind")
def remind(
    body: RemindIn, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """Queue a reminder notification to the department's HOD (delivered by the notification layer)."""
    try:
        return service.remind_department(session, user, body.academic_year, body.department)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


class StepIn(BaseModel):
    academic_year: str = Field(pattern=r"^\d{4}-\d{2}$")
    done: bool = True


@router.get("/admin/workflow/steps")
def steps(
    academic_year: str = YEAR, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    return service.signed_off(session, user.institution_id, academic_year)


@router.put("/admin/workflow/steps/{step}")
def set_step(
    step: str, body: StepIn, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    """Sign off (or reopen) review, rules or rooms for a year. Audited."""
    try:
        return service.set_step(session, user, body.academic_year, step, body.done)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except service.WorkflowError as exc:
        raise HTTPException(409, str(exc)) from exc


# ---------------- review ----------------


@router.get("/admin/review")
def review(
    academic_year: str = YEAR, user: User = Admin, session: Session = Depends(get_session)
) -> dict[str, Any]:
    return service.review_summary(session, user.institution_id, academic_year)


@router.get("/admin/review/clashes")
def clashes(
    academic_year: str = YEAR,
    codes: str | None = Query(
        None, description="comma-separated course codes; default = largest courses"
    ),
    department: str | None = None,
    limit: int = Query(8, ge=2, le=20),
    user: User = Admin,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    lst = [c.strip().upper() for c in codes.split(",") if c.strip()] if codes else None
    return service.clash_matrix(session, user.institution_id, academic_year, lst, department, limit)


class CourseIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    credits: int | None = Field(None, ge=1, le=10)
    is_design: bool | None = None
    is_elective: bool | None = None


@router.put("/admin/courses/{code}")
def edit_course(
    code: str,
    body: CourseIn,
    user: User = Depends(require_perm(Perm.REGISTRATION_MANAGE)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    changes = body.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(422, "Nothing to change")
    try:
        return service.update_course(session, user, code.upper(), changes)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


# ---------------- rule catalog + presets ----------------


@router.get("/admin/rule-catalog")
def rule_catalog(user: User = RulesRead, session: Session = Depends(get_session)) -> dict[str, Any]:
    return service.rule_catalog(session, user.institution_id)


@router.get("/admin/rule-presets")
def presets(
    user: User = RulesRead, session: Session = Depends(get_session)
) -> list[dict[str, Any]]:
    return service.list_presets(session, user.institution_id)


class PresetIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)


@router.post("/admin/rule-presets", status_code=201)
def save_preset(
    body: PresetIn, user: User = RulesWrite, session: Session = Depends(get_session)
) -> dict[str, Any]:
    try:
        return service.save_preset(session, user, body.name.strip())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/admin/rule-presets/load")
def load_preset(
    body: PresetIn, user: User = RulesWrite, session: Session = Depends(get_session)
) -> dict[str, Any]:
    try:
        return service.load_preset(session, user, body.name.strip())
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


# ---------------- portals ----------------


@router.get("/me/courses")
def my_courses(
    academic_year: str | None = None,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    return {"items": portal.my_courses(session, user, academic_year)}


@router.get("/hod/overview")
def hod_overview(
    academic_year: str = YEAR,
    user: User = Depends(require_perm(Perm.HOD_VIEW)),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    if not user.is_hod or not user.department:
        raise HTTPException(403, "Only a head of department can open the HOD portal")
    return portal.hod_overview(session, user, academic_year)
