"""Read models for the role portals: a student's registered courses, anyone's notifications, a HOD's department view."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.timefmt import fmt_time, session_label
from app.models import (
    Course,
    CourseAlias,
    CourseRegistration,
    DutyAssignment,
    DutyPlan,
    DutyPlanStatus,
    Exam,
    RegistrationUpload,
    Role,
    Shift,
    User,
)
from app.modules.registration.service import department_status
from app.modules.timetable import terms

SHIFT_CODE = {Shift.MORNING: "FN", Shift.AFTERNOON: "AN"}


def my_courses(session: Session, user: User, year: str | None) -> list[dict[str, Any]]:
    if user.role != Role.STUDENT or not user.usn:
        return []
    
    # Filter by accessible years based on cycle status
    from app.core.cycle import get_accessible_years
    accessible_years = get_accessible_years(
        session, user.institution_id, year, user.role
    )
    
    # If a specific year is requested but not accessible, return empty
    if year and year not in accessible_years:
        return []
    
    # If no accessible years at all, return empty
    if not accessible_years:
        return []
    
    q = (
        select(CourseRegistration, Course.name)
        .join(Course, Course.course_code == CourseRegistration.course_code)
        .where(
            CourseRegistration.usn == user.usn,
            CourseRegistration.status == "APPROVED",
            CourseRegistration.academic_year.in_(accessible_years)
        )
        .order_by(CourseRegistration.academic_year.desc(), CourseRegistration.course_code)
    )
    
    aliases = [
        terms.Alias(a.old_code, a.new_code, a.effective_from_year)
        for a in session.scalars(
            select(CourseAlias).where(CourseAlias.institution_id == user.institution_id)
        )
    ]
    out = []
    for r, name in session.execute(q):
        start = int(r.academic_year[:4])
        current = terms.canonical_code(r.course_code, start, aliases) if aliases else r.course_code
        out.append(
            {
                "code": r.course_code,  # as registered (unchanged for existing clients)
                "current_code": current,  # Phase 12B: the code the timetable uses
                "formerly": terms.formerly_codes(current, start, aliases) if aliases else [],
                "name": name,
                "academic_year": r.academic_year,
                "registration_type": r.registration_type,
                "semester": r.semester,
            }
        )
    return out


def hod_overview(session: Session, user: User, year: str) -> dict[str, Any]:
    """A HOD's department: registration status, latest upload, faculty with published duties, department exams."""
    
    # Check if cycle is accessible to this user
    from app.core.cycle import is_cycle_accessible
    if not is_cycle_accessible(session, user.institution_id, year, user.role):
        # Return empty structure for inaccessible cycles
        return {
            "department": user.department or "",
            "academic_year": year,
            "status": None,
            "registrations": 0,
            "last_upload": None,
            "roster_published": False,
            "roster_stale": False,
            "faculty": [],
            "exams": [],
            "cycle_closed": True,  # Indicate the cycle is not accessible
        }
    
    dept = user.department or ""
    status = next(
        (
            d
            for d in department_status(session, user.institution_id, year)
            if d["department"] == dept
        ),
        None,
    )
    last = session.scalar(
        select(RegistrationUpload)
        .where(
            RegistrationUpload.institution_id == user.institution_id,
            RegistrationUpload.department == dept,
            RegistrationUpload.academic_year == year,
        )
        .order_by(RegistrationUpload.id.desc())
        .limit(1)
    )
    faculty = list(
        session.scalars(
            select(User)
            .where(
                User.institution_id == user.institution_id,
                User.role == Role.FACULTY,
                User.department == dept,
                User.is_active.is_(True),
            )
            .order_by(User.years_of_experience.desc(), User.name)
        )
    )
    plan = session.scalar(
        select(DutyPlan)
        .where(
            DutyPlan.institution_id == user.institution_id,
            DutyPlan.academic_year == year,
            DutyPlan.status == DutyPlanStatus.PUBLISHED,
        )
        .order_by(DutyPlan.id.desc())
        .limit(1)
    )
    duties: dict[int, list[str]] = {}
    if plan is not None:
        for fid, d, sh in session.execute(
            select(DutyAssignment.faculty_id, DutyAssignment.exam_date, DutyAssignment.shift)
            .where(
                DutyAssignment.plan_id == plan.id,
                DutyAssignment.faculty_id.in_([f.id for f in faculty]),
            )
            .order_by(DutyAssignment.exam_date, DutyAssignment.shift)
        ):
            duties.setdefault(fid, []).append(f"{d.isoformat()} {session_label(sh, short=True)}")
    exams = session.execute(
        select(Exam, Course.name)
        .join(Course, Course.course_code == Exam.course_code)
        .where(
            Exam.institution_id == user.institution_id,
            Exam.academic_year == year,
            Course.department == dept,
        )
        .order_by(Exam.date, Exam.shift)
    ).all()
    regs = session.scalar(
        select(func.count())
        .select_from(CourseRegistration)
        .join(Course, Course.course_code == CourseRegistration.course_code)
        .where(CourseRegistration.academic_year == year, Course.department == dept)
    )
    return {
        "department": dept,
        "academic_year": year,
        "status": status,
        "registrations": regs or 0,
        "last_upload": None
        if last is None
        else {
            "id": last.id,
            "filename": last.filename,
            "status": last.status.value,
            "valid_rows": last.valid_rows,
            "error_rows": last.error_rows,
            "warning_rows": last.warning_rows,
            "updated_at": last.updated_at.isoformat() if last.updated_at else None,
        },
        "roster_published": plan is not None,
        "roster_stale": bool(plan and plan.stale),
        "faculty": [
            {
                "id": f.id,
                "name": f.name,
                "email": f.email,
                "phone": f.phone or "",
                "years": f.years_of_experience,
                "is_hod": f.is_hod,
                "is_dean": f.is_dean,
                "is_phd": f.is_phd,
                "duties": duties.get(f.id, []),
            }
            for f in faculty
        ],
        "exams": [
            {
                "course_code": e.course_code,
                "name": name,
                "date": e.date.isoformat(),
                "session": SHIFT_CODE[e.shift],
                "start_time": e.start_time.strftime("%H:%M"),
                "end_time": e.end_time.strftime("%H:%M") if e.end_time else None,
                "start_time_label": fmt_time(e.start_time),
                "end_time_label": fmt_time(e.end_time) if e.end_time else None,
            }
            for e, name in exams
        ],
        "cycle_closed": False,  # Indicate the cycle is accessible
    }
