"""RBAC permission matrix (role -> permissions). Single source of truth; see docs/ROLES_AND_ACCESS.md."""

from enum import Enum

from app.models import Role


class Perm(str, Enum):
    RULES_READ = "rules:read"
    RULES_WRITE = "rules:write"
    AUDIT_READ = "audit:read"
    STUDENTS_LIST = "students:list"
    STUDENTS_IMPORT = "students:import"  # upload the student list with SRNs (ADMIN)
    EXAM_POSTPONE = "exam:postpone"
    TIMETABLE_PUBLISH = "timetable:publish"
    DUTY_PUBLISH = "duty:publish"
    CYCLE_MANAGE = "cycle:manage"  # cycle registry: create, close, archive (ADMIN)
    REGISTRATION_UPLOAD = "registration:upload"
    REGISTRATION_STATUS = "registration:status"
    REGISTRATION_MANAGE = "registration:manage"  # admin-only manual / cross-department registration
    DUTY_VIEW_OWN = "duty:view_own"
    EXCHANGE_REQUEST = "exchange:request"
    TIMETABLE_VIEW = "timetable:view"
    SEAT_VIEW_OWN = "seat:view_own"
    SEATING_MANAGE = "seating:manage"  # generate / confirm seating plans (ADMIN)
    LEAVE_MANAGE = "leave:manage"  # record / remove faculty leave (ADMIN)
    ROOMS_MANAGE = "rooms:manage"  # edit room usable capacity / per-session availability (ADMIN)
    SEATING_VIEW = "seating:view"  # block charts, student lookup (ADMIN + FACULTY + STAFF)
    REPORTS_VIEW = (
        "reports:view"  # download timetable / seating / duty / attendance exports (ADMIN + STAFF)
    )
    OPS_MANAGE = "ops:manage"  # exam-office checklist: hall ready, charts and attendance printed (ADMIN + STAFF)
    EXCHANGE_DECIDE = (
        "exchange:decide"  # exchange dashboard (ADMIN); final approval also needs is_principal
    )
    NOTIFY_MANAGE = (
        "notify:manage"  # delivery log / dev inbox, dispatch now, retry dead letters (ADMIN)
    )
    ORDERS_MANAGE = "orders:manage"  # assignments, generate, issue, templates (ADMIN)
    ORDERS_VIEW_OWN = "orders:view_own"  # my orders + download (FACULTY)
    HOD_VIEW = "hod:view"  # department overview for a HOD (FACULTY; is_hod checked in the endpoint)
    FACULTY_IMPORT = "faculty:import"  # upload faculty list (ADMIN + HOD)


_ADMIN = set(Perm)
_FACULTY = {
    Perm.STUDENTS_LIST,
    Perm.REGISTRATION_UPLOAD,
    Perm.DUTY_VIEW_OWN,
    Perm.EXCHANGE_REQUEST,
    Perm.TIMETABLE_VIEW,
    Perm.SEATING_VIEW,
    Perm.HOD_VIEW,
    Perm.ORDERS_VIEW_OWN,
    Perm.FACULTY_IMPORT,
}
_STAFF = {
    Perm.TIMETABLE_VIEW,
    Perm.SEATING_VIEW,
    Perm.REPORTS_VIEW,
    Perm.OPS_MANAGE,
}
_STUDENT = {Perm.TIMETABLE_VIEW, Perm.SEAT_VIEW_OWN}

MATRIX: dict[Role, set[Perm]] = {
    Role.ADMIN: _ADMIN,
    Role.FACULTY: _FACULTY,
    Role.STUDENT: _STUDENT,
    Role.STAFF: _STAFF,
}


def has_perm(role: Role, perm: Perm) -> bool:
    return perm in MATRIX[role]
