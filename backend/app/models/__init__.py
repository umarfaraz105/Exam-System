"""All ORM models. Every core table carries institution_id, created_at, updated_at."""

import enum
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CoreMixin, JsonType


class Role(str, enum.Enum):
    ADMIN = "ADMIN"
    FACULTY = "FACULTY"
    STUDENT = "STUDENT"
    STAFF = "STAFF"  # Exam Office operations staff (hall readiness, printing); no planning rights


class Shift(str, enum.Enum):
    MORNING = "MORNING"
    AFTERNOON = "AFTERNOON"


class DutyType(str, enum.Enum):
    SUPERVISOR = "SUPERVISOR"
    RELIEVER = "RELIEVER"
    SQUAD = "SQUAD"
    DCS = "DCS"


class ExchangeStatus(str, enum.Enum):
    PENDING_PEER = "PENDING_PEER"
    PEER_APPROVED = "PEER_APPROVED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class OrderType(str, enum.Enum):
    QP_SETTING = "QP_SETTING"
    SUPERVISION = "SUPERVISION"
    VALUATION = "VALUATION"


class ExamCycleTerm(str, enum.Enum):
    ODD = "ODD"
    EVEN = "EVEN"


class ExamCycleStatus(str, enum.Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    ARCHIVED = "ARCHIVED"


class Institution(Base):
    __tablename__ = "institution"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)


class User(CoreMixin, Base):
    __tablename__ = "user_account"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[Role] = mapped_column(Enum(Role))
    department: Mapped[str | None] = mapped_column(String(100))
    is_hod: Mapped[bool] = mapped_column(Boolean, default=False)
    is_dean: Mapped[bool] = mapped_column(Boolean, default=False)
    is_phd: Mapped[bool] = mapped_column(Boolean, default=False)
    is_principal: Mapped[bool] = mapped_column(Boolean, default=False)
    years_of_experience: Mapped[int] = mapped_column(Integer, default=0)
    usn: Mapped[str | None] = mapped_column(String(20), unique=True)  # links STUDENT login
    srn: Mapped[str | None] = mapped_column(String(20), unique=True)  # student identifier (Phase 4)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # brute-force protection: consecutive failed logins and the lock expiry (state in the DB, API stays stateless)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Student(CoreMixin, Base):
    __tablename__ = "student"
    usn: Mapped[str] = mapped_column(String(20), primary_key=True)
    srn: Mapped[str | None] = mapped_column(
        String(20), unique=True
    )  # SRN; usn stays the stable key (Phase 4)
    name: Mapped[str] = mapped_column(String(200))
    department: Mapped[str] = mapped_column(String(100))
    branch: Mapped[str] = mapped_column(String(100))
    semester: Mapped[int] = mapped_column(Integer)
    email: Mapped[str] = mapped_column(String(200))


class Course(CoreMixin, Base):
    __tablename__ = "course"
    course_code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    department: Mapped[str] = mapped_column(String(100))
    credits: Mapped[int] = mapped_column(Integer)
    is_elective: Mapped[bool] = mapped_column(Boolean, default=False)
    is_design: Mapped[bool] = mapped_column(Boolean, default=False)
    # Phase 12B: printed marks drive exam duration (rules timetable.duration_by_marks).
    # Nullable: no marks means the default duration and a duration warning at publish.
    marks: Mapped[int | None] = mapped_column(Integer, nullable=True)


class CourseAlias(CoreMixin, Base):
    """Phase 12B: old code -> new code, effective from an academic year (start year).
    Data only; registrations are never rewritten. Resolution happens at read time."""

    __tablename__ = "course_alias"
    __table_args__ = (UniqueConstraint("institution_id", "old_code", "effective_from_year"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    old_code: Mapped[str] = mapped_column(String(20), index=True)
    new_code: Mapped[str] = mapped_column(String(20))
    effective_from_year: Mapped[int] = mapped_column(Integer)


class CourseRegistration(CoreMixin, Base):
    __tablename__ = "course_registration"
    __table_args__ = (
        UniqueConstraint("usn", "course_code", "academic_year"),
        Index("ix_reg_course", "course_code"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usn: Mapped[str] = mapped_column(ForeignKey("student.usn"), index=True)
    course_code: Mapped[str] = mapped_column(ForeignKey("course.course_code"))
    semester: Mapped[int] = mapped_column(Integer)
    academic_year: Mapped[str] = mapped_column(String(9))
    registration_type: Mapped[str] = mapped_column(
        String(10), default="REGULAR", server_default="REGULAR"
    )
    semester_mismatch: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # Approval-flow-ready (no flow built yet): only APPROVED rows count everywhere. A later
    # "HOD requests, admin approves" flow inserts PENDING rows + sets approved_by, with no schema change.
    status: Mapped[str] = mapped_column(String(20), default="APPROVED", server_default="APPROVED")
    source: Mapped[str] = mapped_column(
        String(20), default="HOD_UPLOAD", server_default="HOD_UPLOAD"
    )
    requested_by: Mapped[int | None] = mapped_column(ForeignKey("user_account.id"))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("user_account.id"))


class Exam(CoreMixin, Base):
    __tablename__ = "exam"
    __table_args__ = (
        Index("ix_exam_date_shift", "date", "shift"),
        Index("ix_exam_year_scope", "academic_year", "scope"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    course_code: Mapped[str] = mapped_column(ForeignKey("course.course_code"), index=True)
    date: Mapped[date] = mapped_column(Date)
    shift: Mapped[Shift] = mapped_column(Enum(Shift))
    start_time: Mapped[time] = mapped_column(Time)
    duration_hours: Mapped[float] = mapped_column(Float)
    max_marks: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    end_time: Mapped[time | None] = mapped_column(Time)
    academic_year: Mapped[str] = mapped_column(String(9), default="", server_default="", index=True)
    scope: Mapped[str] = mapped_column(String(2), default="", server_default="")


class ExamSession(CoreMixin, Base):
    """Admin-editable session start times (FN/AN). Seeded FN=09:30, AN=14:00 (defaults, confirm with exam cell)."""

    __tablename__ = "exam_session"
    __table_args__ = (UniqueConstraint("institution_id", "shift"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(2))  # FN | AN
    shift: Mapped[Shift] = mapped_column(Enum(Shift))
    start_time: Mapped[time] = mapped_column(Time)


class Building(CoreMixin, Base):
    __tablename__ = "building"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))


class Room(CoreMixin, Base):
    __tablename__ = "room"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_no: Mapped[str] = mapped_column(String(20))
    building_id: Mapped[int] = mapped_column(ForeignKey("building.id"), index=True)
    rows: Mapped[int] = mapped_column(Integer)
    columns: Mapped[int] = mapped_column(Integer)
    capacity: Mapped[int] = mapped_column(Integer)
    # Optional override for broken benches / reserved seats. NULL = every seat usable (rows x columns).
    usable_capacity: Mapped[int | None] = mapped_column(Integer)


class RoomAvailability(CoreMixin, Base):
    """Per-room, per-session exception. No row = available with the room's normal capacity (the default).

    A row can mark the room unavailable for one session and/or override its usable capacity for that session only.
    Real availability data (when the exam cell has it) is loaded into this table without changing the engine.
    """

    __tablename__ = "room_availability"
    __table_args__ = (
        UniqueConstraint("room_id", "exam_date", "shift"),
        Index("ix_room_avail_date_shift", "exam_date", "shift"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("room.id"), index=True)
    exam_date: Mapped[date] = mapped_column(Date)
    shift: Mapped[Shift] = mapped_column(Enum(Shift))
    available: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    usable_capacity: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(300))
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("user_account.id"))


class Block(CoreMixin, Base):
    __tablename__ = "block"
    __table_args__ = (Index("ix_block_date_shift", "exam_date", "shift"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    exam_date: Mapped[date] = mapped_column(Date)
    shift: Mapped[Shift] = mapped_column(Enum(Shift))
    room_id: Mapped[int] = mapped_column(ForeignKey("room.id"))
    block_no: Mapped[int] = mapped_column(Integer)
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("seating_plan.id"), index=True)


class SeatAssignment(CoreMixin, Base):
    __tablename__ = "seat_assignment"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    block_id: Mapped[int] = mapped_column(ForeignKey("block.id"), index=True)
    usn: Mapped[str] = mapped_column(ForeignKey("student.usn"), index=True)
    course_code: Mapped[str] = mapped_column(ForeignKey("course.course_code"))
    row: Mapped[int] = mapped_column(Integer)
    col: Mapped[int] = mapped_column(Integer)


class DutyAssignment(CoreMixin, Base):
    __tablename__ = "duty_assignment"
    __table_args__ = (Index("ix_duty_faculty_date", "faculty_id", "exam_date"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    faculty_id: Mapped[int] = mapped_column(ForeignKey("user_account.id"))
    exam_date: Mapped[date] = mapped_column(Date)
    shift: Mapped[Shift] = mapped_column(Enum(Shift))
    block_id: Mapped[int | None] = mapped_column(ForeignKey("block.id"), index=True)
    duty_type: Mapped[DutyType] = mapped_column(Enum(DutyType))
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("duty_plan.id"), index=True)
    scope: Mapped[str | None] = mapped_column(String(100))  # e.g. "Blocks 1-5" for a reliever


class DutyExchange(CoreMixin, Base):
    """Duty handover: the requester's duty goes to a peer. PENDING_PEER -> PEER_APPROVED -> APPROVED | REJECTED.

    `open_key` is "duty:<id>" while the request is open and NULL once decided; its UNIQUE constraint makes "at most
    one open request per duty" a database guarantee (two concurrent requests: the second insert fails).
    The duty snapshot columns keep the history readable after a roster is cleared (duty_id is then NULL).
    """

    __tablename__ = "duty_exchange"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    requester_id: Mapped[int] = mapped_column(ForeignKey("user_account.id"), index=True)
    peer_id: Mapped[int] = mapped_column(ForeignKey("user_account.id"), index=True)
    duty_id: Mapped[int | None] = mapped_column(ForeignKey("duty_assignment.id"), index=True)
    status: Mapped[ExchangeStatus] = mapped_column(
        Enum(ExchangeStatus), default=ExchangeStatus.PENDING_PEER
    )
    open_key: Mapped[str | None] = mapped_column(String(40), unique=True)
    reason: Mapped[str | None] = mapped_column(String(300))
    duty_date: Mapped[date | None] = mapped_column(Date)
    duty_shift: Mapped[str | None] = mapped_column(String(10))
    duty_type: Mapped[str | None] = mapped_column(String(12))
    duty_label: Mapped[str | None] = mapped_column(String(120))
    peer_responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("user_account.id"))
    decision_note: Mapped[str | None] = mapped_column(String(300))


class Notification(CoreMixin, Base):
    """One message to one user. Status: PENDING -> SENDING -> SENT, or RETRY (backoff) -> DEAD after max attempts;
    CANCELLED when superseded (exam moved, duty handed over, roster cleared).

    `scheduled_for` NULL = send as soon as possible. `delivered_via` lists channels that already succeeded, so a retry
    never re-sends on them. `idempotency_key` (UNIQUE) prevents duplicate rows for the same event or reminder.
    """

    __tablename__ = "notification"
    __table_args__ = (Index("ix_notification_due", "status", "scheduled_for"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user_account.id"), index=True)
    type: Mapped[str] = mapped_column(String(50))
    payload: Mapped[dict[str, Any]] = mapped_column(JsonType)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="PENDING")
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(300))
    delivered_via: Mapped[str | None] = mapped_column(String(100))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Order(CoreMixin, Base):
    """A formal order for one faculty member (question paper setting, supervision duty, or valuation).

    Status: GENERATING -> GENERATED -> ISSUED -> VIEWED; FAILED if the PDF could not be built; SUPERSEDED when a newer
    revision replaced it (its data or template changed) or it no longer applies. `content_hash` covers the order's
    details and the template, so regenerating with nothing changed creates nothing new.
    """

    __tablename__ = "exam_order"
    __table_args__ = (
        Index("ix_order_year_type_status", "academic_year", "type", "status"),
        Index("ix_exam_order_year_scope", "academic_year", "scope"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    type: Mapped[OrderType] = mapped_column(Enum(OrderType))
    faculty_id: Mapped[int] = mapped_column(ForeignKey("user_account.id"), index=True)
    pdf_path: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="PENDING")
    academic_year: Mapped[str] = mapped_column(String(9), default="", server_default="")
    order_no: Mapped[str | None] = mapped_column(String(80), unique=True)
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    details: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    content_hash: Mapped[str | None] = mapped_column(String(64))
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("order_batch.id"), index=True)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    viewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(String(300))
    scope: Mapped[str] = mapped_column(String(2), default="", server_default="")


class OrderBatch(CoreMixin, Base):
    """One bulk generation run for a year and order type (background job with progress)."""

    __tablename__ = "order_batch"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    academic_year: Mapped[str] = mapped_column(String(9))
    order_type: Mapped[OrderType] = mapped_column(Enum(OrderType))
    status: Mapped[str] = mapped_column(
        String(20), default="PENDING"
    )  # PENDING | RUNNING | DONE | FAILED
    total: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    created: Mapped[int] = mapped_column(Integer, default=0)
    superseded: Mapped[int] = mapped_column(Integer, default=0)
    unchanged: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("user_account.id"))


class OrderTemplate(CoreMixin, Base):
    """An admin's replacement for a built-in order template (Jinja2 HTML). No row = the built-in default is used."""

    __tablename__ = "order_template"
    __table_args__ = (UniqueConstraint("institution_id", "name"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    content: Mapped[str] = mapped_column(Text)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("user_account.id"))


class OrderAssignment(CoreMixin, Base):
    """Who sets (QP_SETTING) or evaluates (VALUATION) a course's paper. The input for those two order types."""

    __tablename__ = "order_assignment"
    __table_args__ = (
        UniqueConstraint(
            "institution_id", "academic_year", "order_type", "course_code", "faculty_id"
        ),
        Index("ix_order_assignment_year_scope", "academic_year", "scope"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    academic_year: Mapped[str] = mapped_column(String(9))
    order_type: Mapped[OrderType] = mapped_column(Enum(OrderType))
    course_code: Mapped[str] = mapped_column(ForeignKey("course.course_code"))
    faculty_id: Mapped[int] = mapped_column(ForeignKey("user_account.id"), index=True)
    due_date: Mapped[date | None] = mapped_column(Date)
    remarks: Mapped[str | None] = mapped_column(String(300))
    scope: Mapped[str] = mapped_column(String(2), default="", server_default="")


class AuditLog(CoreMixin, Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("user_account.id"), index=True)
    action: Mapped[str] = mapped_column(String(100))
    entity: Mapped[str] = mapped_column(String(100))
    before: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    after: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RuleConfig(CoreMixin, Base):
    __tablename__ = "rule_config"
    __table_args__ = (UniqueConstraint("institution_id", "key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(100))
    value: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")


class UploadStatus(str, enum.Enum):
    PROCESSING = "PROCESSING"
    PREVIEW = "PREVIEW"
    SAVED = "SAVED"
    FAILED = "FAILED"


class RegistrationUpload(CoreMixin, Base):
    """One uploaded registration file: parse result (preview) and save status."""

    __tablename__ = "registration_upload"
    __table_args__ = (
        UniqueConstraint("institution_id", "department", "academic_year", "file_hash"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    department: Mapped[str] = mapped_column(String(100), index=True)
    academic_year: Mapped[str] = mapped_column(String(9))
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("user_account.id"))
    filename: Mapped[str] = mapped_column(String(300))
    file_hash: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(300))
    status: Mapped[UploadStatus] = mapped_column(
        Enum(UploadStatus), default=UploadStatus.PROCESSING
    )
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    valid_rows: Mapped[int] = mapped_column(Integer, default=0)
    error_rows: Mapped[int] = mapped_column(Integer, default=0)
    rows: Mapped[list[dict[str, Any]] | None] = mapped_column(JsonType)
    file_error: Mapped[str | None] = mapped_column(Text)
    saved_rows: Mapped[int | None] = mapped_column(Integer)
    warning_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    warnings_confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("user_account.id"))
    warnings_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accuracy_metadata: Mapped[dict[str, Any] | None] = mapped_column(
        JsonType
    )  # {per_entry_accuracy: [floats], overall_accuracy: float}


class DraftStatus(str, enum.Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    READY = "READY"
    FAILED = "FAILED"
    PUBLISHED = "PUBLISHED"
    SUPERSEDED = "SUPERSEDED"


class DraftSource(str, enum.Enum):
    AUTO = "AUTO"
    UPLOAD = "UPLOAD"


class TimetableDraft(CoreMixin, Base):
    """A timetable under construction (auto-generated or uploaded) awaiting review/publish."""

    __tablename__ = "timetable_draft"
    __table_args__ = (Index("ix_timetable_draft_year_scope", "academic_year", "scope"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    academic_year: Mapped[str] = mapped_column(String(9), index=True)
    scope: Mapped[str] = mapped_column(String(10), server_default="", nullable=False)
    source: Mapped[DraftSource] = mapped_column(Enum(DraftSource))
    status: Mapped[DraftStatus] = mapped_column(Enum(DraftStatus), default=DraftStatus.PENDING)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[int] = mapped_column(ForeignKey("user_account.id"))
    params: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    storage_key: Mapped[str | None] = mapped_column(String(300))
    entries: Mapped[list[dict[str, Any]] | None] = mapped_column(JsonType)
    validation: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    method: Mapped[str | None] = mapped_column(String(30))
    error: Mapped[str | None] = mapped_column(Text)


class ExamCycle(CoreMixin, Base):
    """Exam cycle registry: tracks scheduling periods by term (ODD/EVEN).

    Status: OPEN (active, data can be created/modified) -> CLOSED (finalized) -> ARCHIVED (historical).
    One cycle per institution per (academic_year, term).
    """

    __tablename__ = "exam_cycle"
    __table_args__ = (UniqueConstraint("institution_id", "academic_year", "term"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    academic_year: Mapped[str] = mapped_column(String(9))
    term: Mapped[ExamCycleTerm] = mapped_column(Enum(ExamCycleTerm))
    status: Mapped[ExamCycleStatus] = mapped_column(
        Enum(ExamCycleStatus), default=ExamCycleStatus.OPEN
    )
    created_by: Mapped[int | None] = mapped_column(ForeignKey("user_account.id"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)


class Holiday(CoreMixin, Base):
    """Declared emergency holiday; exams on this date are auto-rescheduled."""

    __tablename__ = "holiday"
    __table_args__ = (UniqueConstraint("institution_id", "date"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(String(300))
    declared_by: Mapped[int] = mapped_column(ForeignKey("user_account.id"))


class PlanStatus(str, enum.Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    READY = "READY"
    FAILED = "FAILED"
    CONFIRMED = "CONFIRMED"
    SUPERSEDED = "SUPERSEDED"


class SeatingPlan(CoreMixin, Base):
    """A seating run for one academic year: preview (READY) -> confirm (CONFIRMED). Seat data lives in Storage."""

    __tablename__ = "seating_plan"
    __table_args__ = (Index("ix_seating_plan_year_scope", "academic_year", "scope"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    academic_year: Mapped[str] = mapped_column(String(9), index=True)
    scope: Mapped[str] = mapped_column(String(10), server_default="", nullable=False)
    status: Mapped[PlanStatus] = mapped_column(Enum(PlanStatus), default=PlanStatus.PENDING)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[int] = mapped_column(ForeignKey("user_account.id"))
    summary: Mapped[dict[str, Any] | None] = mapped_column(
        JsonType
    )  # per-session stats + explanations
    storage_key: Mapped[str | None] = mapped_column(String(300))  # gz JSON with every seat
    stale: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    stale_reason: Mapped[str | None] = mapped_column(Text)
    pdfs: Mapped[dict[str, Any] | None] = mapped_column(JsonType)  # "date|SHIFT" -> {status, key}
    error: Mapped[str | None] = mapped_column(Text)


class FacultyLeave(CoreMixin, Base):
    """Leave of a faculty member. Only APPROVED leave excludes the person from duties."""

    __tablename__ = "faculty_leave"
    __table_args__ = (Index("ix_leave_faculty_dates", "faculty_id", "start_date", "end_date"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    faculty_id: Mapped[int] = mapped_column(ForeignKey("user_account.id"))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="APPROVED", server_default="APPROVED")
    reason: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("user_account.id"))


class DutyPlanStatus(str, enum.Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    READY = "READY"
    FAILED = "FAILED"
    PUBLISHED = "PUBLISHED"
    CLEARED = "CLEARED"


class DutyPlan(CoreMixin, Base):
    """Duty allocation for one academic year: preview (READY) -> publish (writes duty_assignment) -> optionally clear."""

    __tablename__ = "duty_plan"
    __table_args__ = (Index("ix_duty_plan_year_scope", "academic_year", "scope"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    academic_year: Mapped[str] = mapped_column(String(9), index=True)
    status: Mapped[DutyPlanStatus] = mapped_column(
        Enum(DutyPlanStatus), default=DutyPlanStatus.PENDING
    )
    progress: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[int] = mapped_column(ForeignKey("user_account.id"))
    seating_plan_id: Mapped[int | None] = mapped_column(ForeignKey("seating_plan.id"))
    result: Mapped[dict[str, Any] | None] = mapped_column(JsonType)  # rosters per session
    summary: Mapped[dict[str, Any] | None] = mapped_column(
        JsonType
    )  # fairness + validation + settings used
    stale: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    stale_reason: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(String(2), default="", server_default="")


class WorkflowStep(CoreMixin, Base):
    """Manual sign-off of a workflow step for one academic year (review finalized, rules confirmed, rooms confirmed).

    Steps that have their own state (registration, timetable, seating, duty) are derived, not stored here.
    """

    __tablename__ = "workflow_step"
    __table_args__ = (
        UniqueConstraint("institution_id", "academic_year", "step"),
        Index("ix_workflow_step_year_scope", "academic_year", "scope"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    academic_year: Mapped[str] = mapped_column(String(9))
    step: Mapped[str] = mapped_column(String(30))  # review | rules | rooms
    done_by: Mapped[int | None] = mapped_column(ForeignKey("user_account.id"))
    done_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    scope: Mapped[str] = mapped_column(String(2), default="", server_default="")


class RulePreset(CoreMixin, Base):
    """A named snapshot of rule values (key -> value) that an admin can load back in one step."""

    __tablename__ = "rule_preset"
    __table_args__ = (UniqueConstraint("institution_id", "name"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    values: Mapped[dict[str, Any]] = mapped_column(JsonType)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("user_account.id"))


class HallReadiness(CoreMixin, Base):
    """Exam Office checklist for one room in one session: hall set up, seating chart printed, attendance printed."""

    __tablename__ = "hall_readiness"
    __table_args__ = (UniqueConstraint("room_id", "exam_date", "shift"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("room.id"), index=True)
    exam_date: Mapped[date] = mapped_column(Date)
    shift: Mapped[Shift] = mapped_column(Enum(Shift))
    ready: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    seating_printed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    attendance_printed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("user_account.id"))


class PushSubscription(CoreMixin, Base):
    """A browser's Web Push subscription for one user (one row per device/browser). Removed when the push service
    reports it gone (HTTP 404/410)."""

    __tablename__ = "push_subscription"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user_account.id"), index=True)
    endpoint: Mapped[str] = mapped_column(String(500), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    user_agent: Mapped[str | None] = mapped_column(String(200))


class BacklogBatch(CoreMixin, Base):
    """One generation of the backlog schedule for one cycle (academic year + term). A new generation for the same
    cycle supersedes the active one; earlier batches and every earlier cycle are kept as history."""

    __tablename__ = "backlog_batch"
    __table_args__ = (Index("ix_backlog_batch_cycle", "institution_id", "academic_year", "term"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    academic_year: Mapped[str] = mapped_column(String(9))
    term: Mapped[str] = mapped_column(String(4))  # ODD | EVEN
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE")  # ACTIVE | SUPERSEDED
    created_by: Mapped[int] = mapped_column(ForeignKey("user_account.id"))
    summary: Mapped[dict[str, Any] | None] = mapped_column(JsonType)  # counts per status
    policy: Mapped[dict[str, Any] | None] = mapped_column(JsonType)  # rule values used


class BacklogSchedule(CoreMixin, Base):
    """One backlog (student, subject) and where the scheduler placed it. ESCALATED rows carry the reason and no slot."""

    __tablename__ = "backlog_schedule"
    __table_args__ = (
        UniqueConstraint("batch_id", "usn", "course_code", name="backlog_schedule_batch_usn_code_key"),
        Index("ix_backlog_schedule_cycle", "institution_id", "academic_year", "term"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("backlog_batch.id"), index=True)
    academic_year: Mapped[str] = mapped_column(String(9))
    term: Mapped[str] = mapped_column(String(4))
    usn: Mapped[str] = mapped_column(ForeignKey("student.usn"), index=True)
    course_code: Mapped[str] = mapped_column(String(20))  # canonical code (aliases applied)
    subject_name: Mapped[str] = mapped_column(String(200))
    regular_semester: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24))  # CONCURRENTLY_SCHEDULED | GAP_DAY_SCHEDULED | SAME_DAY_SCHEDULED | ESCALATED
    rule_used: Mapped[int] = mapped_column(Integer)  # 1 concurrent, 2 gap day, 3 same day, 4 escalated
    matched_code: Mapped[str | None] = mapped_column(String(20))
    exam_date: Mapped[date | None] = mapped_column(Date)
    shift: Mapped[str | None] = mapped_column(String(12))  # MORNING | AFTERNOON
    start_time: Mapped[time | None] = mapped_column(Time)
    end_time: Mapped[time | None] = mapped_column(Time)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("room.id"))
    room_label: Mapped[str | None] = mapped_column(String(60))
    invigilator_id: Mapped[int | None] = mapped_column(ForeignKey("user_account.id"))
    escalation_reason: Mapped[str | None] = mapped_column(Text)


__all__ = [n for n in dir() if not n.startswith("_")]
