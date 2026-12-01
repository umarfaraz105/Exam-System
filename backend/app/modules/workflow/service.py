"""Workflow overview for the admin screens: dashboard, data review, rule catalog, sign-offs and presets.

Nothing here schedules, seats or allocates: it reads the state the engines already keep and turns it into the
seven-step picture the admin sees (registration -> review -> rules -> timetable -> rooms -> seating -> duty).
Only three steps need a manual sign-off (`workflow_step`): review, rules and rooms. The others are derived from
their own tables, so the dashboard can never disagree with the engines.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, case, delete, func, select
from sqlalchemy.orm import Session, aliased

from app.core.rules_store import DEFAULT_RULES, load_rules
from app.models import (
    Course,
    CourseRegistration,
    DraftStatus,
    DutyExchange,
    DutyPlan,
    DutyPlanStatus,
    Exam,
    ExchangeStatus,
    Notification,
    PlanStatus,
    RegistrationUpload,
    Room,
    RuleConfig,
    RulePreset,
    SeatingPlan,
    Shift,
    Student,
    TimetableDraft,
    UploadStatus,
    User,
    WorkflowStep,
    ExamCycle,
)
from app.modules.audit import service as audit
from app.modules.registration.service import department_status
from app.modules.timetable.params import course_params
from app.modules.timetable.rules import REGISTRY

SIGN_OFF_STEPS = ("review", "rules", "rooms")
SHIFT_CODE = {Shift.MORNING: "FN", Shift.AFTERNOON: "AN"}

DONE, IN_PROGRESS, NOT_STARTED, BLOCKED = "DONE", "IN_PROGRESS", "NOT_STARTED", "BLOCKED"


class WorkflowError(Exception):
    """A request that conflicts with the workflow state (mapped to HTTP 409)."""


# ---------------------------------------------------------------- sign-offs


def signed_off(session: Session, inst: int, year: str, scope: str = "") -> dict[str, dict[str, Any]]:
    rows = session.execute(
        select(WorkflowStep, User.name)
        .outerjoin(User, User.id == WorkflowStep.done_by)
        .where(
            WorkflowStep.institution_id == inst,
            WorkflowStep.academic_year == year,
            WorkflowStep.scope == scope,
        )
    ).all()
    return {w.step: {"done_by": name, "done_at": w.done_at.isoformat()} for w, name in rows}


def set_step(session: Session, user: User, year: str, step: str, done: bool) -> dict[str, Any]:
    """Sign off (done=True) or reopen (done=False) a manual step. Audited."""
    if step not in SIGN_OFF_STEPS:
        raise ValueError(f"step must be one of {', '.join(SIGN_OFF_STEPS)}")
    inst = user.institution_id
    if done and step == "review" and not _registered_students(session, inst, year):
        raise WorkflowError("There is no registration data for this year to review yet")
    if (
        done
        and step == "rooms"
        and not session.scalar(
            select(func.count()).select_from(Room).where(Room.institution_id == inst)
        )
    ):
        raise WorkflowError("Add at least one exam hall before confirming the inventory")
    session.execute(
        delete(WorkflowStep).where(
            WorkflowStep.institution_id == inst,
            WorkflowStep.academic_year == year,
            WorkflowStep.step == step,
        )
    )
    if done:
        session.add(
            WorkflowStep(
                institution_id=inst,
                academic_year=year,
                step=step,
                done_by=user.id,
                done_at=datetime.now(UTC),
            )
        )
    audit.record(
        session, user, "workflow.sign_off" if done else "workflow.reopen", f"step:{year}:{step}"
    )
    session.commit()
    return {"academic_year": year, "step": step, "done": done}


# ---------------------------------------------------------------- dashboard


def _registered_students(session: Session, inst: int, year: str) -> int:
    return (
        session.scalar(
            select(func.count(func.distinct(CourseRegistration.usn))).where(
                CourseRegistration.institution_id == inst,
                CourseRegistration.academic_year == year,
                CourseRegistration.status == "APPROVED",
            )
        )
        or 0
    )


def academic_years(session: Session, inst: int) -> list[str]:
    """Every year that has registrations, exams, timetable drafts, or a registered cycle (newest first)."""
    years: set[str] = set()
    for model in (CourseRegistration, Exam, TimetableDraft):
        years |= {
            y
            for y in session.scalars(
                select(model.academic_year).where(model.institution_id == inst).distinct()
            )
            if y
        }
    # Also include years from registered exam cycles
    years |= {
        y
        for y in session.scalars(
            select(ExamCycle.academic_year).where(ExamCycle.institution_id == inst).distinct()
        )
        if y
    }
    return sorted(years, reverse=True)


def dashboard(session: Session, inst: int, year: str, cycle_id: int | None = None) -> dict[str, Any]:
    """The seven workflow steps with status and detail, per-department uploads, warnings and the next action.

    When cycle_id is provided the queries are scoped to that cycle's term (ODD = semesters 1,3,5,7;
    EVEN = semesters 2,4,6,8), so a fresh EVEN cycle never shows the previous ODD term's data.
    """
    # Resolve term filter from cycle_id
    sem_filter: list[int] | None = None
    if cycle_id is not None:
        cycle_row = session.scalar(
            select(ExamCycle).where(
                ExamCycle.id == cycle_id,
                ExamCycle.institution_id == inst,
            )
        )
        if cycle_row is not None:
            from app.models import ExamCycleTerm
            if cycle_row.term == ExamCycleTerm.ODD:
                sem_filter = [1, 3, 5, 7]
            elif cycle_row.term == ExamCycleTerm.EVEN:
                sem_filter = [2, 4, 6, 8]

    depts = department_status(session, inst, year, sem_filter=sem_filter)
    hods: dict[str, list[str]] = {}
    for dept, name in session.execute(
        select(User.department, User.name).where(
            User.institution_id == inst, User.is_hod.is_(True), User.is_active.is_(True)
        )
    ):
        hods.setdefault(dept or "", []).append(name)
    for d in depts:
        d["hod"] = ", ".join(hods.get(d["department"], [])) or None
    uploaded = [d for d in depts if d["students_registered"] > 0]
    signs = signed_off(session, inst, year, scope=("ODD" if sem_filter == [1,3,5,7] else "EVEN" if sem_filter else ""))
    review = review_summary(session, inst, year)
    needs_review = sum(1 for c in review["courses"] if c["status"] == "REVIEW_NEEDED")
    cfg = load_rules(session, inst)
    rules_active = sum(1 for k in REGISTRY if cfg.get(f"rule.{k}.enabled", "true") == "true")

    published = (
        session.scalar(
            select(func.count())
            .select_from(Exam)
            .where(
                Exam.institution_id == inst,
                Exam.academic_year == year,
                *([Exam.scope.in_([str(s) for s in sem_filter])] if sem_filter else []),
            )
        )
        or 0
    )
    draft = session.scalar(
        select(TimetableDraft)
        .where(
            TimetableDraft.institution_id == inst,
            TimetableDraft.academic_year == year,
            *([TimetableDraft.scope.in_([str(s) for s in sem_filter])] if sem_filter else []),
        )
        .order_by(TimetableDraft.id.desc())
        .limit(1)
    )
    rooms, seats = session.execute(
        select(func.count(), func.coalesce(func.sum(Room.rows * Room.columns), 0)).where(
            Room.institution_id == inst
        )
    ).one()
    seating = session.scalar(
        select(SeatingPlan)
        .where(
            SeatingPlan.institution_id == inst,
            SeatingPlan.academic_year == year,
            SeatingPlan.status == PlanStatus.CONFIRMED,
            *([SeatingPlan.scope.in_([str(s) for s in sem_filter])] if sem_filter else []),
        )
        .order_by(SeatingPlan.id.desc())
        .limit(1)
    )
    duty = session.scalar(
        select(DutyPlan)
        .where(
            DutyPlan.institution_id == inst,
            DutyPlan.academic_year == year,
            DutyPlan.status == DutyPlanStatus.PUBLISHED,
            *([DutyPlan.scope.in_([str(s) for s in sem_filter])] if sem_filter else []),
        )
        .order_by(DutyPlan.id.desc())
        .limit(1)
    )

    steps: list[dict[str, Any]] = []

    def step(key: str, title: str, st: str, detail: str, link: str) -> None:
        steps.append({"key": key, "title": title, "status": st, "detail": detail, "link": link})

    reg_st = (
        NOT_STARTED
        if not uploaded
        else DONE
        if depts and len(uploaded) == len(depts)
        else IN_PROGRESS
    )
    step(
        "registration",
        "Course registration",
        reg_st,
        f"{len(uploaded)} of {len(depts)} departments uploaded",
        "/admin/registration",
    )
    rev_st = DONE if "review" in signs else NOT_STARTED if reg_st == NOT_STARTED else IN_PROGRESS
    step(
        "review",
        "Review data",
        rev_st,
        f"{len(review['courses'])} courses, {needs_review} need review",
        "/admin/review",
    )
    step(
        "rules",
        "Exam rules",
        DONE if "rules" in signs else NOT_STARTED,
        f"{rules_active} of {len(REGISTRY)} rules active",
        "/admin/rules",
    )
    if published:
        tt_st, tt_detail = DONE, f"{published} exams published"
    elif reg_st == NOT_STARTED:
        tt_st, tt_detail = BLOCKED, "Waiting for registration data"
    elif draft and draft.status in (DraftStatus.READY, DraftStatus.RUNNING, DraftStatus.PENDING):
        tt_st, tt_detail = IN_PROGRESS, f"Draft #{draft.id} is {draft.status.value.lower()}"
    else:
        tt_st, tt_detail = NOT_STARTED, "No draft yet"
    if tt_st != DONE and reg_st == IN_PROGRESS:
        pending = ", ".join(d["department"] for d in depts if d["students_registered"] == 0)
        tt_detail += f"; still waiting for {pending}"
    step("timetable", "Timetable", tt_st, tt_detail, "/admin/timetable")
    step(
        "rooms",
        "Rooms and halls",
        DONE if "rooms" in signs else IN_PROGRESS if rooms else NOT_STARTED,
        f"{rooms} rooms, {seats} seats",
        "/admin/rooms",
    )
    if seating and not seating.stale:
        se_st, se_detail = DONE, f"Plan #{seating.id} confirmed"
    elif seating and seating.stale:
        se_st, se_detail = IN_PROGRESS, "Confirmed plan is out of date"
    elif not published:
        se_st, se_detail = BLOCKED, "Waiting for a published timetable"
    else:
        se_st, se_detail = NOT_STARTED, "No confirmed seating"
    step("seating", "Seating", se_st, se_detail, "/admin/seating")
    if duty and not duty.stale:
        du_st, du_detail = DONE, f"Roster #{duty.id} published"
    elif duty and duty.stale:
        du_st, du_detail = IN_PROGRESS, "Published roster is out of date"
    elif se_st != DONE:
        du_st, du_detail = BLOCKED, "Waiting for confirmed seating"
    else:
        du_st, du_detail = NOT_STARTED, "No roster published"
    step("duty", "Duty allocation", du_st, du_detail, "/admin/duty")

    actions = {
        "registration": (
            "Collect course registrations",
            "Upload or chase the departments that have not sent registration data.",
            "Open registration",
        ),
        "review": (
            "Review and finalize exam data",
            "Check course durations and student clashes, then finalize the data for scheduling.",
            "Review data",
        ),
        "rules": (
            "Confirm the scheduling rules",
            "Turn rules on or off and set their values before generating the timetable.",
            "Open rules",
        ),
        "timetable": (
            "Generate the timetable draft",
            "Generate or upload the timetable, fix conflicts, then publish it.",
            "Start timetable setup",
        ),
        "rooms": (
            "Confirm the hall inventory",
            "Check rooms, usable seats and availability, then confirm the inventory.",
            "Open rooms",
        ),
        "seating": (
            "Generate the seating plan",
            "Seat every student of the published timetable and confirm the plan.",
            "Open seating",
        ),
        "duty": (
            "Allocate invigilation duties",
            "Generate the duty roster, check fairness and publish it.",
            "Open duty",
        ),
    }
    nxt = next((s for s in steps if s["status"] in (IN_PROGRESS, NOT_STARTED)), None)
    next_action = None
    if nxt:
        title, text, cta = actions[nxt["key"]]
        next_action = {
            "step": nxt["key"],
            "title": title,
            "text": text,
            "cta": cta,
            "link": nxt["link"],
        }

    return {
        "academic_year": year,
        "cycle_id": cycle_id,
        "active": bool(uploaded) or bool(draft) or bool(published),
        "steps": steps,
        "next_action": next_action,
        "departments": depts,
        "warnings": warnings(session, inst, year, review, draft, seating, duty, depts),
    }


def warnings(
    session: Session,
    inst: int,
    year: str,
    review: dict[str, Any],
    draft: TimetableDraft | None,
    seating: SeatingPlan | None,
    duty: DutyPlan | None,
    depts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Open problems, each with severity, a one-line detail and the screen that fixes it."""
    out: list[dict[str, Any]] = []
    mism = [c for c in review["courses"] if c["mismatch"]]
    if mism:
        out.append(
            {
                "severity": "warning",
                "title": f"{len(mism)} course(s) have semester-mismatch registrations",
                "detail": "Confirmed backlog or repeat registrations; check they are intended.",
                "link": "/admin/review",
            }
        )
    unsched = [
        c
        for c in review["courses"]
        if c["status"] == "REVIEW_NEEDED" and c["session"] is None and review["timetable_published"]
    ]
    if unsched:
        out.append(
            {
                "severity": "error",
                "title": f"{len(unsched)} registered course(s) are not in the published timetable",
                "detail": ", ".join(c["code"] for c in unsched[:6]),
                "link": "/admin/timetable",
            }
        )
    if draft and draft.status == DraftStatus.READY and draft.validation:
        v = draft.validation
        if v.get("errors"):
            out.append(
                {
                    "severity": "error",
                    "title": f"Timetable draft #{draft.id} has {v['errors']} blocking conflict(s)",
                    "detail": "Fix them in the schedule grid before publishing.",
                    "link": "/admin/timetable",
                }
            )
        if v.get("warnings"):
            out.append(
                {
                    "severity": "warning",
                    "title": f"Timetable draft #{draft.id} has {v['warnings']} rule warning(s)",
                    "detail": "Soft rules such as the minimum gap between a student's papers.",
                    "link": "/admin/timetable",
                }
            )
    if draft and draft.status == DraftStatus.FAILED:
        out.append(
            {
                "severity": "error",
                "title": f"Timetable draft #{draft.id} failed",
                "detail": draft.error or "The job failed.",
                "link": "/admin/timetable",
            }
        )
    if seating and seating.stale:
        out.append(
            {
                "severity": "warning",
                "title": "Confirmed seating is out of date",
                "detail": seating.stale_reason or "",
                "link": "/admin/seating",
            }
        )
    if duty and duty.stale:
        out.append(
            {
                "severity": "warning",
                "title": "Published duty roster is out of date",
                "detail": duty.stale_reason or "",
                "link": "/admin/duty",
            }
        )
    failed_uploads = session.scalar(
        select(func.count())
        .select_from(RegistrationUpload)
        .where(
            RegistrationUpload.institution_id == inst,
            RegistrationUpload.academic_year == year,
            RegistrationUpload.status == UploadStatus.PREVIEW,
            RegistrationUpload.error_rows > 0,
        )
    )
    if failed_uploads:
        out.append(
            {
                "severity": "warning",
                "title": f"{failed_uploads} registration upload(s) waiting with row errors",
                "detail": "Fix the file and upload again, or save only the valid rows.",
                "link": "/admin/registration",
            }
        )
    awaiting = session.scalar(
        select(func.count())
        .select_from(DutyExchange)
        .where(
            DutyExchange.institution_id == inst, DutyExchange.status == ExchangeStatus.PEER_APPROVED
        )
    )
    if awaiting:
        out.append(
            {
                "severity": "warning",
                "title": f"{awaiting} duty exchange(s) awaiting the Principal's approval",
                "detail": "The peer has accepted; the roster changes once the Principal approves.",
                "link": "/admin/exchanges",
            }
        )
    missing = [d["department"] for d in depts if d["students_registered"] == 0]
    if missing and len(missing) < len(depts):
        out.append(
            {
                "severity": "warning",
                "title": f"{len(missing)} department(s) have not uploaded registrations",
                "detail": ", ".join(missing),
                "link": "/admin/registration",
            }
        )
    return out


def remind_department(session: Session, user: User, year: str, department: str) -> dict[str, Any]:
    """Queue a reminder notification to the department's HOD(s). Idempotent per department/year/day."""
    hods = list(
        session.scalars(
            select(User).where(
                User.institution_id == user.institution_id,
                User.department == department,
                User.is_hod.is_(True),
                User.is_active.is_(True),
            )
        )
    )
    if not hods:
        raise LookupError(f"No HOD account found for {department}")
    today = datetime.now(UTC).date().isoformat()
    queued = 0
    for h in hods:
        key = f"registration.reminder:{year}:{department}:{h.id}:{today}"
        if session.scalar(select(Notification.id).where(Notification.idempotency_key == key)):
            continue
        session.add(
            Notification(
                institution_id=user.institution_id,
                user_id=h.id,
                type="registration.reminder",
                payload={"academic_year": year, "department": department},
                status="PENDING",
                idempotency_key=key,
            )
        )
        queued += 1
    audit.record(
        session,
        user,
        "registration.remind",
        f"department:{department}",
        None,
        {"academic_year": year, "queued": queued},
    )
    session.commit()
    return {"department": department, "hods": [h.name for h in hods], "queued": queued}


# ---------------------------------------------------------------- review


def review_summary(session: Session, inst: int, year: str) -> dict[str, Any]:
    """Master course list for the year: type, credits, duration/marks (from config), students, session, status."""
    cfg = load_rules(session, inst)
    reg = (
        select(
            CourseRegistration.course_code.label("code"),
            func.count().label("students"),
            func.sum(case((CourseRegistration.semester_mismatch.is_(True), 1), else_=0)).label(
                "mism"
            ),
        )
        .where(
            CourseRegistration.institution_id == inst,
            CourseRegistration.academic_year == year,
            CourseRegistration.status == "APPROVED",
        )
        .group_by(CourseRegistration.course_code)
        .subquery()
    )
    rows = session.execute(
        select(Course, reg.c.students, reg.c.mism)
        .join(reg, reg.c.code == Course.course_code)
        .order_by(Course.department, Course.course_code)
    ).all()
    exams = {
        e.course_code: e
        for e in session.scalars(
            select(Exam).where(Exam.institution_id == inst, Exam.academic_year == year)
        )
    }
    published = bool(exams)
    courses = []
    for c, students, mism in rows:
        dur, marks = course_params(c.credits, c.is_design, c.marks, cfg)[:2]
        e = exams.get(c.course_code)
        issues = []
        if mism:
            issues.append(f"{int(mism)} semester-mismatch registration(s)")
        if published and e is None:
            issues.append("not in the published timetable")
        courses.append(
            {
                "code": c.course_code,
                "name": c.name,
                "department": c.department,
                "type": "DESIGN" if c.is_design else "ELECTIVE" if c.is_elective else "THEORY",
                "credits": c.credits,
                "is_design": c.is_design,
                "is_elective": c.is_elective,
                "duration_minutes": round(dur * 60),
                "max_marks": marks,
                "students": int(students),
                "mismatch": int(mism or 0),
                "session": None
                if e is None
                else {"date": e.date.isoformat(), "session": SHIFT_CODE[e.shift]},
                "status": "REVIEW_NEEDED" if issues else "VERIFIED",
                "issues": issues,
            }
        )
    depts = {c["department"] for c in courses}
    return {
        "academic_year": year,
        "totals": {
            "students": _registered_students(session, inst, year),
            "courses": len(courses),
            "departments": len(depts),
        },
        "timetable_published": published,
        "courses": courses,
    }


def clash_matrix(
    session: Session,
    inst: int,
    year: str,
    codes: list[str] | None,
    department: str | None,
    limit: int,
) -> dict[str, Any]:
    """Shared students between pairs of courses (one grouped self-join). Defaults to the largest `limit` courses."""
    base = [
        CourseRegistration.institution_id == inst,
        CourseRegistration.academic_year == year,
        CourseRegistration.status == "APPROVED",
    ]
    if not codes:
        q = (
            select(CourseRegistration.course_code, func.count())
            .where(*base)
            .group_by(CourseRegistration.course_code)
            .order_by(func.count().desc(), CourseRegistration.course_code)
            .limit(limit)
        )
        if department:
            q = q.join(Course, Course.course_code == CourseRegistration.course_code).where(
                Course.department == department
            )
        codes = [c for c, _ in session.execute(q)]
    codes = sorted(set(codes))[:limit]
    a, b = aliased(CourseRegistration), aliased(CourseRegistration)
    pairs = session.execute(
        select(a.course_code, b.course_code, func.count())
        .join(b, and_(a.usn == b.usn, a.academic_year == b.academic_year))
        .where(
            a.institution_id == inst,
            a.academic_year == year,
            a.status == "APPROVED",
            b.status == "APPROVED",
            a.course_code.in_(codes),
            b.course_code.in_(codes),
            a.course_code != b.course_code,
        )
        .group_by(a.course_code, b.course_code)
    ).all()
    shared = {(x, y): n for x, y, n in pairs}
    names = dict(
        session.execute(
            select(Course.course_code, Course.name).where(Course.course_code.in_(codes))
        ).all()
    )
    return {
        "courses": [{"code": c, "name": names.get(c, c)} for c in codes],
        "matrix": [[shared.get((x, y), 0) if x != y else None for y in codes] for x in codes],
    }


def update_course(
    session: Session, user: User, code: str, changes: dict[str, Any]
) -> dict[str, Any]:
    """Edit a course's name / credits / design / elective flags (these drive duration and marks). Audited."""
    c = session.get(Course, code)
    if c is None or c.institution_id != user.institution_id:
        raise LookupError("Course not found")
    before = {k: getattr(c, k) for k in changes}
    for k, v in changes.items():
        setattr(c, k, v)
    audit.record(session, user, "course.update", f"course:{code}", before, changes)
    session.commit()
    return {"code": code, **changes}


def students_total(session: Session, inst: int) -> int:
    return (
        session.scalar(
            select(func.count()).select_from(Student).where(Student.institution_id == inst)
        )
        or 0
    )


# ---------------------------------------------------------------- rule catalog + presets


def rule_catalog(session: Session, inst: int) -> dict[str, Any]:
    """Timetable rules from the registry (enable switch, severity, parameters) plus every other config key."""
    cfg = load_rules(session, inst)
    used: set[str] = set()
    rules = []
    for key, r in REGISTRY.items():
        en = f"rule.{key}.enabled"
        used.add(en)
        params = []
        for p in r.params:
            used.add(p)
            params.append(
                {
                    "key": p,
                    "value": cfg.get(p, ""),
                    "description": DEFAULT_RULES.get(p, ("", ""))[1],
                }
            )
        rules.append(
            {
                "key": key,
                "description": r.description,
                "severity": r.severity,
                "enabled": cfg.get(en, "true").lower() == "true",
                "enable_key": en,
                "params": params,
            }
        )
    overridden = {
        k for k in session.scalars(select(RuleConfig.key).where(RuleConfig.institution_id == inst))
    }
    settings_ = [
        {
            "key": k,
            "value": cfg[k],
            "default": d[0],
            "description": d[1],
            "changed": cfg[k] != d[0],
            "stored": k in overridden,
        }
        for k, d in sorted(DEFAULT_RULES.items())
        if k not in used
    ]
    return {"rules": rules, "active": sum(1 for r in rules if r["enabled"]), "settings": settings_}


def list_presets(session: Session, inst: int) -> list[dict[str, Any]]:
    out = [{"name": "Standard rules", "builtin": True, "keys": len(DEFAULT_RULES)}]
    for p in session.scalars(
        select(RulePreset).where(RulePreset.institution_id == inst).order_by(RulePreset.name)
    ):
        out.append({"name": p.name, "builtin": False, "keys": len(p.values)})
    return out


def save_preset(session: Session, user: User, name: str) -> dict[str, Any]:
    if name.strip().lower() == "standard rules":
        raise ValueError("'Standard rules' is the built-in preset; choose another name")
    values = load_rules(session, user.institution_id)
    p = session.scalar(
        select(RulePreset).where(
            RulePreset.institution_id == user.institution_id, RulePreset.name == name
        )
    )
    if p is None:
        p = RulePreset(
            institution_id=user.institution_id, name=name, values=values, created_by=user.id
        )
        session.add(p)
    else:
        p.values = values
    audit.record(session, user, "rule.preset_save", f"preset:{name}", None, {"keys": len(values)})
    session.commit()
    return {"name": name, "keys": len(values)}


def load_preset(session: Session, user: User, name: str) -> dict[str, Any]:
    """Apply a preset: every key it holds is written (audited as one action with the changed keys)."""
    inst = user.institution_id
    if name.strip().lower() == "standard rules":
        values = {k: v[0] for k, v in DEFAULT_RULES.items()}
    else:
        p = session.scalar(
            select(RulePreset).where(RulePreset.institution_id == inst, RulePreset.name == name)
        )
        if p is None:
            raise LookupError("Preset not found")
        values = {k: str(v) for k, v in p.values.items() if k in DEFAULT_RULES}
    current = load_rules(session, inst)
    rows = {
        r.key: r
        for r in session.scalars(select(RuleConfig).where(RuleConfig.institution_id == inst))
    }
    changed: dict[str, dict[str, str]] = {}
    for k, v in values.items():
        if current.get(k) == v:
            continue
        changed[k] = {"old": current.get(k, ""), "new": v}
        if k in rows:
            rows[k].value = v
        else:
            session.add(
                RuleConfig(institution_id=inst, key=k, value=v, description=DEFAULT_RULES[k][1])
            )
    audit.record(session, user, "rule.preset_load", f"preset:{name}", None, {"changed": changed})
    session.commit()
    return {"name": name, "changed": len(changed)}
