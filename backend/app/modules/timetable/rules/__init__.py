"""Rule framework + built-in rules (importing this package registers them)."""

from app.modules.timetable.rules import builtin  # noqa: F401
from app.modules.timetable.rules.base import (
    REGISTRY,
    CourseInfo,
    Placed,
    Rule,
    TimetableContext,
    Violation,
    active_rules,
    register_rule,
    run_rules,
)

__all__ = [
    "REGISTRY",
    "CourseInfo",
    "Placed",
    "Rule",
    "TimetableContext",
    "Violation",
    "active_rules",
    "register_rule",
    "run_rules",
]
