"""Duty roster sanity rules. Hard rules (errors) block publishing; soft rules (warnings) only inform.

Each rule is independent and has an on/off switch `duty.rule.<key>.enabled` (default true) in RuleConfig.
Used both on freshly allocated rosters and on any roster check later (exchange, reports).
"""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from app.core.rules_store import register_defaults
from app.modules.duty.engine import DutyConfig, Faculty, SessionRoster, eligible, required_counts


@dataclass
class DutyContext:
    rosters: list[SessionRoster]
    block_counts: dict[tuple[date, str], int]  # blocks per session
    faculty: dict[int, Faculty]
    leave: dict[int, set[date]]
    cfg: DutyConfig
    cap: int = 0


Check = Callable[[DutyContext], list[dict[str, Any]]]
REGISTRY: dict[str, tuple[str, str, Check]] = {}  # key -> (severity, description, check)


def rule(key: str, severity: str, description: str) -> Callable[[Check], Check]:
    def deco(fn: Check) -> Check:
        REGISTRY[key] = (severity, description, fn)
        register_defaults(
            {f"duty.rule.{key}.enabled": ("true", f"Enable duty rule '{key}': {description}")}
        )
        return fn

    return deco


def _v(key: str, msg: str, r: SessionRoster | None = None, **extra: Any) -> dict[str, Any]:
    sev = REGISTRY[key][0]
    out: dict[str, Any] = {"rule": key, "severity": sev, "message": msg}
    if r is not None:
        out.update({"date": r.date.isoformat(), "shift": r.shift})
    out.update(extra)
    return out


@rule("one_supervisor_per_block", "error", "Exactly one room supervisor per block")
def _supervisors(c: DutyContext) -> list[dict[str, Any]]:
    out = []
    for r in c.rosters:
        per_block: dict[int, int] = defaultdict(int)
        for a in r.assignments:
            if a.duty_type == "SUPERVISOR" and a.block_no is not None:
                per_block[a.block_no] += 1
        n = c.block_counts[(r.date, r.shift)]
        for bno in range(1, n + 1):
            if per_block.get(bno, 0) != 1:
                out.append(
                    _v(
                        "one_supervisor_per_block",
                        f"Block {bno} has {per_block.get(bno, 0)} supervisor(s), needs exactly 1",
                        r,
                        block_no=bno,
                    )
                )
    return out


@rule("reliever_ratio", "error", "One reliever per N blocks (N = duty.blocks_per_reliever)")
def _relievers(c: DutyContext) -> list[dict[str, Any]]:
    out = []
    for r in c.rosters:
        n = c.block_counts[(r.date, r.shift)]
        want = required_counts(n, c.cfg)["RELIEVER"]
        have = sum(1 for a in r.assignments if a.duty_type == "RELIEVER")
        if have != want:
            out.append(
                _v(
                    "reliever_ratio",
                    f"{n} blocks need {want} reliever(s) (1 per {c.cfg.blocks_per_reliever}), roster has {have}",
                    r,
                )
            )
    return out


@rule("single_squad", "error", "Exactly one squad (squad_size members), no roaming/video squads")
def _squad(c: DutyContext) -> list[dict[str, Any]]:
    out = []
    for r in c.rosters:
        have = sum(1 for a in r.assignments if a.duty_type == "SQUAD")
        if have != c.cfg.squad_size:
            out.append(
                _v(
                    "single_squad",
                    f"The single squad needs {c.cfg.squad_size} member(s), roster has {have}",
                    r,
                )
            )
    return out


@rule("dcs_dean_hod_only", "error", "DCS goes only to Deans and HODs")
def _dcs(c: DutyContext) -> list[dict[str, Any]]:
    out = []
    for r in c.rosters:
        dcs = [a for a in r.assignments if a.duty_type == "DCS"]
        if len(dcs) != c.cfg.dcs_count:
            out.append(
                _v(
                    "dcs_dean_hod_only",
                    f"DCS needs {c.cfg.dcs_count} person(s), roster has {len(dcs)}",
                    r,
                )
            )
        for a in dcs:
            f = c.faculty[a.faculty_id]
            if not (f.is_dean or f.is_hod):
                out.append(
                    _v("dcs_dean_hod_only", f"{f.name} is not a Dean or HOD", r, faculty_id=f.id)
                )
    return out


@rule("squad_senior_or_phd", "error", "Squad members are senior faculty or PhD")
def _squad_elig(c: DutyContext) -> list[dict[str, Any]]:
    return [
        _v(
            "squad_senior_or_phd",
            f"{c.faculty[a.faculty_id].name} is neither a PhD nor has {c.cfg.senior_min_years}+ years",
            r,
            faculty_id=a.faculty_id,
        )
        for r in c.rosters
        for a in r.assignments
        if a.duty_type == "SQUAD" and not eligible("SQUAD", c.faculty[a.faculty_id], c.cfg)
    ]


@rule(
    "no_double_duty_in_shift",
    "error",
    "A person has at most duty.max_duties_per_shift duties in one date+shift",
)
def _double(c: DutyContext) -> list[dict[str, Any]]:
    out = []
    for r in c.rosters:
        seen: dict[int, int] = defaultdict(int)
        for a in r.assignments:
            seen[a.faculty_id] += 1
        for fid, n in seen.items():
            if n > c.cfg.max_per_shift:
                out.append(
                    _v(
                        "no_double_duty_in_shift",
                        f"{c.faculty[fid].name} has {n} duties in one shift (max {c.cfg.max_per_shift})",
                        r,
                        faculty_id=fid,
                    )
                )
    return out


@rule("respect_leave", "error", "Nobody on approved leave is assigned")
def _leave(c: DutyContext) -> list[dict[str, Any]]:
    return [
        _v(
            "respect_leave",
            f"{c.faculty[a.faculty_id].name} is on approved leave on {r.date}",
            r,
            faculty_id=a.faculty_id,
        )
        for r in c.rosters
        for a in r.assignments
        if r.date in c.leave.get(a.faculty_id, ())
    ]


@rule(
    "fair_distribution",
    "warning",
    "Spread between the most and least loaded person stays within duty.fairness_max_spread",
)
def _fair(c: DutyContext) -> list[dict[str, Any]]:
    load: dict[int, int] = {fid: 0 for fid in c.faculty}
    for r in c.rosters:
        for a in r.assignments:
            load[a.faculty_id] += 1
    if not load:
        return []
    spread = max(load.values()) - min(load.values())
    if spread > c.cfg.fairness_max_spread:
        hi = max(load, key=lambda k: load[k])
        return [
            _v(
                "fair_distribution",
                f"Duty spread is {spread} (limit {c.cfg.fairness_max_spread}): {c.faculty[hi].name} has {load[hi]}, the least loaded has {min(load.values())}",
            )
        ]
    return []


def run_rules(c: DutyContext, cfg_values: dict[str, str]) -> dict[str, Any]:
    """Run enabled rules. Report: {ok, errors, warnings, violations, by_rule, rules_run}."""
    run, violations = [], []
    for key, (_sev, _desc, fn) in REGISTRY.items():
        if cfg_values.get(f"duty.rule.{key}.enabled", "true").lower() != "true":
            continue
        run.append(key)
        violations.extend(fn(c))
    errors = sum(1 for v in violations if v["severity"] == "error")
    by_rule: dict[str, int] = defaultdict(int)
    for v in violations:
        by_rule[v["rule"]] += 1
    return {
        "ok": errors == 0,
        "errors": errors,
        "warnings": len(violations) - errors,
        "violations": violations,
        "by_rule": dict(by_rule),
        "rules_run": run,
    }
