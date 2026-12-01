"""RuleConfig store: DB-backed, config-driven rule values with defaults.

DEFAULT_RULES maps key -> (default, description). Rule plug-ins add their own keys via register_defaults().
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import RuleConfig

DEFAULT_RULES: dict[str, tuple[str, str]] = {
    "exam.max_papers_per_day": ("1", "Max papers per student per day (regular exams)"),
    "exam.credits_short_max": (
        "2",
        "Courses with credits <= this use the short (2-credit) duration/marks",
    ),
    "exam.duration.standard_2cr": ("2", "Duration hours for short (<=2 credit) course"),
    "exam.duration.standard_3cr": ("3", "Duration hours for 3+ credit course"),
    "exam.duration.design": ("4", "Duration hours for design papers"),
    "exam.marks.2cr": ("60", "Max marks for short (<=2 credit) course"),
    "exam.marks.3cr": ("100", "Max marks for 3+ credit course"),
    "exam.marks.design": ("100", "Max marks for design papers"),
    "exam.min_gap_days": (
        "1",
        "SOFT rule: min free days between a student's papers (1 = no back-to-back days, 0 = allow)",
    ),
    "backlog.min_break_minutes": (
        "90",
        "Backlog scheduling: minimum break in minutes between two papers of one student on the same day "
        "(assumed 90; the document's example is 1.5 hours; confirm with the exam cell)",
    ),
    "backlog.gap_mode": (
        "FULL_DAY",
        "Backlog scheduling: what counts as a gap day. FULL_DAY = no paper that day; "
        "FREE_SLOT = a day with one paper whose other slot is usable (confirm with the exam cell)",
    ),
    "exam.allow_same_day_postponement": (
        "false",
        "Allow an explicit admin override to postpone an exam within the same day (e.g. FN -> AN)",
    ),
    "exam.reschedule_horizon_days": (
        "30",
        "How far ahead auto-reschedule searches for a free slot",
    ),
    "timetable.ocr_low_confidence": (
        "0.8",
        "OCR cells below this confidence are highlighted for review",
    ),
    "timetable.allow_list": (
        '{"Computer Science and Engineering": true, "Electronics and Communication Engineering": true, '
        '"Electrical and Electronics Engineering": true, "Mechanical Engineering": true, "Civil Engineering": true, '
        '"Chemical Engineering": true, "Biochemical Engineering": true, "Bachelor of Computer Applications": true, '
        '"Master of Computer Applications": true, "Master of Business Administration": true, '
        '"Bachelor of Commerce": false, "Bachelor of Business Administration": false}',
        "Programs whose OCR rows enter the live timetable (JSON name -> true/false); other rows stay in the import log",
    ),
    "timetable.duration_by_marks": (
        '{"100": 3, "60": 2}',
        "Paper duration hours by max marks (JSON); other marks fall back to the credits rule",
    ),
    "timetable.solver_time_limit_s": ("20", "Time limit for the timetable solver (seconds)"),
    "seating.max_blocks_per_session": ("200", "Max blocks (rooms) usable in one exam session"),
    "seating.minimize_same_branch": (
        "true",
        "SOFT rule on/off: minimise same-branch neighbours (reported, never forbidden)",
    ),
    "seating.branch_penalty_weight": (
        "1.0",
        "SOFT rule penalty weight when pairing courses (0 = ignore, higher = avoid same-branch pairings harder)",
    ),
    "seating.allow_same_course_adjacency_last_resort": (
        "false",
        "Allow same-course neighbours ONLY when a session does not fit otherwise; every case is flagged in the report and audit log",
    ),
    "duty.blocks_per_reliever": ("5", "One reliever per N blocks"),
    "duty.squad_size": ("2", "Members of the single squad (only ONE squad is ever formed)"),
    "duty.dcs_count": ("1", "DCS (Deans/HODs only) per session"),
    "duty.reliever_rounding": (
        "ceil",
        "Relievers for a partial group of blocks: ceil (23 blocks -> 5) or floor (23 blocks -> 4)",
    ),
    "duty.senior_min_years": (
        "10",
        "Years of experience that make a non-PhD faculty member eligible for the squad",
    ),
    "duty.allocation_mode": (
        "seniority_first",
        "seniority_first (seniors first, soft per-person cap) or balanced (fewest duties first)",
    ),
    "duty.fairness_slack": (
        "0",
        "Extra duties above ceil(total/people) allowed before the soft cap applies",
    ),
    "duty.fairness_max_spread": (
        "3",
        "WARN when the most and least loaded person differ by more than this",
    ),
    "duty.max_duties_per_shift": ("1", "Max duties per faculty per shift"),
    "notify.reminder_evening_hour": ("18", "Evening-before reminder hour (24h)"),
    "notify.reminder_hours_before": ("2", "Hours-before-start reminder"),
    "notify.batch_size": (
        "500",
        "Messages sent per dispatcher run (one run per minute = rate limit per minute)",
    ),
    "notify.max_attempts": (
        "5",
        "Delivery attempts before a message is dead-lettered (status DEAD)",
    ),
    "orders.reference_prefix": (
        "EXAM",
        "First part of every order number, e.g. EXAM/2025-26/SUP/0001",
    ),
    "orders.signatory_name": (
        "",
        "Name printed in the signature block (empty = the Principal's account name)",
    ),
    "orders.signatory_title": ("Principal", "Title printed under the signatory's name"),
    "orders.college_address": ("", "Address line printed in the order letterhead"),
    "orders.report_minutes_before": (
        "30",
        "Supervision orders: minutes before a session faculty must report",
    ),
    "notify.retry_base_seconds": ("60", "First retry delay; doubles on every further attempt"),
}


def register_defaults(defaults: dict[str, tuple[str, str]]) -> None:
    """Called by rule plug-ins at import time to declare their config keys."""
    for k, v in defaults.items():
        DEFAULT_RULES.setdefault(k, v)


def load_rules(session: Session, institution_id: int) -> dict[str, str]:
    """All rule values (defaults overlaid with DB overrides) in one query."""
    cfg = {k: v[0] for k, v in DEFAULT_RULES.items()}
    for row in session.scalars(
        select(RuleConfig).where(RuleConfig.institution_id == institution_id)
    ):
        cfg[row.key] = row.value
    return cfg


def get_rule(session: Session, institution_id: int, key: str) -> str:
    return load_rules(session, institution_id)[key]
