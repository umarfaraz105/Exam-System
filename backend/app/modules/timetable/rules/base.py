"""Rule framework: Rule base class, context, registry.

A rule inspects a TimetableContext and returns Violations. Rules are isolated: adding one never touches
existing rules (see docs/ADDING_A_RULE.md). Every rule has an on/off switch `rule.<key>.enabled` in RuleConfig.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from typing import Any, ClassVar

from app.core.rules_store import register_defaults
from app.models import Shift


@dataclass(frozen=True)
class Placed:
    index: int
    course_code: str
    date: date
    shift: Shift


@dataclass(frozen=True)
class CourseInfo:
    code: str
    name: str
    credits: int
    is_design: bool
    marks: int | None = None  # Phase 12B: printed marks; None -> credits rule


@dataclass
class TimetableContext:
    placements: list[Placed]
    enrolment: dict[str, set[str]]  # course_code -> usns registered
    courses: dict[str, CourseInfo]
    holidays: set[date]
    slot_capacity: int  # total seats per shift (0 = unknown / unlimited)
    cfg: dict[str, str]
    expected_courses: set[str] = field(default_factory=set)  # must all be scheduled
    incomplete: list[tuple[int, str]] = field(
        default_factory=list
    )  # (entry index, course) lacking date/shift


@dataclass(frozen=True)
class Violation:
    rule: str
    message: str
    course_code: str | None = None
    usn: str | None = None
    date: str | None = None
    entry_index: int | None = None
    severity: str = "error"

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v is not None}


class Rule(ABC):
    key: ClassVar[str]
    description: ClassVar[str]
    config_defaults: ClassVar[dict[str, tuple[str, str]]] = {}
    # "hard" violations block publishing (errors); "soft" ones are reported as warnings only
    severity: ClassVar[str] = "hard"
    # config keys this rule reads (shown next to the rule on the Rules screen); its own enable switch is implied
    params: ClassVar[tuple[str, ...]] = ()

    @abstractmethod
    def validate(self, ctx: TimetableContext) -> list[Violation]:
        """Return all violations (empty list when satisfied)."""


REGISTRY: dict[str, Rule] = {}


def register_rule(cls: type[Rule]) -> type[Rule]:
    """Class decorator: instantiate, register, and declare config keys (incl. the enable switch)."""
    rule = cls()
    REGISTRY[cls.key] = rule
    register_defaults(
        {f"rule.{cls.key}.enabled": ("true", f"Enable rule '{cls.key}': {cls.description}")}
    )
    register_defaults(cls.config_defaults)
    return cls


def active_rules(cfg: dict[str, str]) -> list[Rule]:
    return [
        r for k, r in REGISTRY.items() if cfg.get(f"rule.{k}.enabled", "true").lower() == "true"
    ]


def run_rules(ctx: TimetableContext) -> dict[str, Any]:
    """Run all enabled rules. Report: {ok, violations:[...], by_rule:{key: n}, rules_run:[...]}."""
    rules = active_rules(ctx.cfg)
    violations: list[Violation] = []
    for r in rules:
        violations.extend(r.validate(ctx))
    by_rule: dict[str, int] = {}
    for v in violations:
        by_rule[v.rule] = by_rule.get(v.rule, 0) + 1
    errors = sum(1 for v in violations if v.severity == "error")
    return {
        "ok": errors == 0,
        "errors": errors,
        "warnings": len(violations) - errors,
        "violations": [v.as_dict() for v in violations],
        "by_rule": by_rule,
        "rules_run": [r.key for r in rules],
    }
