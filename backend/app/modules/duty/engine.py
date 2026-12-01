"""Duty engine (Engine 3): pure functions, no database.

PER SESSION (date + shift) the engine fills roles in priority order, each from the people still free in that session:
  1. DCS         only Deans and HODs                          (`dcs_count`, default 1)
  2. SQUAD       ONE squad only; senior faculty or PhD        (`squad_size` members, default 2)
  3. RELIEVER    1 per `blocks_per_reliever` blocks           (rounding up by default: 20 blocks -> 4, 23 blocks -> 5)
  4. SUPERVISOR  exactly 1 per block
A person has at most ONE duty per session ("no two duties in one shift") and nobody on approved leave is used.

SENIORITY vs FAIRNESS. Candidates are ordered by a key:
  mode "seniority_first" (default): (over_cap, -years_of_experience, duties_so_far, id)
        seniors are taken first; `cap` is a SOFT per-person ceiling (ceil(total duties / people) + slack), so seniors do not
        absorb every duty while juniors sit idle. Over-cap people are used only when nobody under the cap can take the role
        (e.g. only five Deans/HODs exist but DCS is needed every session).
  mode "balanced": (duties_so_far, -years, id)  fewest duties first, seniority breaks ties.
Because roles are filled most-responsible first, the most senior people end up as DCS / squad, then relievers, then supervisors.

Complexity: per session O(R * P log P) for P people and R=4 roles (one sort per role), assignment of blocks is O(B).
"""

import math
import statistics
from dataclasses import dataclass, field
from datetime import date
from typing import Any

ROLE_ORDER = ("DCS", "SQUAD", "RELIEVER", "SUPERVISOR")


@dataclass(frozen=True)
class Faculty:
    id: int
    name: str
    department: str | None
    years: int
    is_phd: bool = False
    is_hod: bool = False
    is_dean: bool = False


@dataclass(frozen=True)
class BlockRef:
    block_id: int
    block_no: int
    label: str = ""  # e.g. "EC / E101"


@dataclass
class SessionInput:
    date: date
    shift: str  # MORNING | AFTERNOON
    blocks: list[BlockRef]


@dataclass(frozen=True)
class DutyConfig:
    blocks_per_reliever: int = 5
    reliever_rounding: str = "ceil"  # ceil | floor
    squad_size: int = 2
    dcs_count: int = 1
    senior_min_years: int = 10
    mode: str = "seniority_first"  # seniority_first | balanced
    fairness_slack: int = 0
    fairness_max_spread: int = 3
    max_per_shift: int = 1


@dataclass
class Assignment:
    faculty_id: int
    duty_type: str
    block_id: int | None = None
    block_no: int | None = None
    scope: str | None = None  # e.g. "Blocks 1-5" for relievers


@dataclass
class SessionRoster:
    date: date
    shift: str
    assignments: list[Assignment] = field(default_factory=list)
    required: dict[str, int] = field(default_factory=dict)
    unfilled: dict[str, int] = field(default_factory=dict)
    candidates: int = 0  # people available (not on leave) in this session

    @property
    def ok(self) -> bool:
        return not self.unfilled


@dataclass
class Allocation:
    rosters: list[SessionRoster]
    counts: dict[int, dict[str, int]]  # faculty_id -> duty_type -> n
    cap: int


def is_senior(f: Faculty, cfg: DutyConfig) -> bool:
    return f.is_phd or f.years >= cfg.senior_min_years


def eligible(duty_type: str, f: Faculty, cfg: DutyConfig) -> bool:
    """Eligibility per duty type (also used by Phase 6 duty exchange validation)."""
    if duty_type == "DCS":
        return f.is_dean or f.is_hod
    if duty_type == "SQUAD":
        return is_senior(f, cfg)
    return duty_type in ("RELIEVER", "SUPERVISOR")


def required_counts(n_blocks: int, cfg: DutyConfig) -> dict[str, int]:
    per = max(1, cfg.blocks_per_reliever)
    rel = math.ceil(n_blocks / per) if cfg.reliever_rounding == "ceil" else n_blocks // per
    return {"DCS": cfg.dcs_count, "SQUAD": cfg.squad_size, "RELIEVER": rel, "SUPERVISOR": n_blocks}


def relief_groups(
    blocks: list[BlockRef], cfg: DutyConfig, n_relievers: int
) -> list[list[BlockRef]]:
    """Consecutive groups of `blocks_per_reliever` blocks, one reliever each (the last group may be shorter)."""
    per = max(1, cfg.blocks_per_reliever)
    groups = [blocks[i : i + per] for i in range(0, len(blocks), per)]
    return groups[:n_relievers]


def allocate(
    sessions: list[SessionInput],
    faculty: list[Faculty],
    leave: dict[int, set[date]],
    cfg: DutyConfig,
) -> Allocation:
    """Allocate every session in chronological order. Deterministic."""
    ordered = sorted(sessions, key=lambda s: (s.date, s.shift))
    total = sum(sum(required_counts(len(s.blocks), cfg).values()) for s in ordered)
    cap = max(1, math.ceil(total / max(1, len(faculty)))) + max(0, cfg.fairness_slack)
    counts: dict[int, dict[str, int]] = {f.id: {} for f in faculty}
    load = {f.id: 0 for f in faculty}

    def key(f: Faculty) -> tuple[Any, ...]:
        if cfg.mode == "balanced":
            return (load[f.id], -f.years, f.id)
        return (load[f.id] >= cap, -f.years, load[f.id], f.id)

    rosters: list[SessionRoster] = []
    for s in ordered:
        blocks = sorted(s.blocks, key=lambda b: b.block_no)
        req = required_counts(len(blocks), cfg)
        pool = [f for f in faculty if s.date not in leave.get(f.id, ())]
        roster = SessionRoster(s.date, s.shift, required=req, candidates=len(pool))
        used: set[int] = set()
        picked: dict[str, list[Faculty]] = {}
        for role in ROLE_ORDER:
            cands = sorted(
                (f for f in pool if f.id not in used and eligible(role, f, cfg)), key=key
            )
            chosen = cands[: req[role]]
            used.update(f.id for f in chosen)
            picked[role] = chosen
            if len(chosen) < req[role]:
                roster.unfilled[role] = req[role] - len(chosen)
        for f in picked["DCS"]:
            roster.assignments.append(Assignment(f.id, "DCS"))
        for f in picked["SQUAD"]:
            roster.assignments.append(Assignment(f.id, "SQUAD"))
        for f, grp in zip(
            picked["RELIEVER"], relief_groups(blocks, cfg, len(picked["RELIEVER"])), strict=False
        ):
            scope = (
                f"Blocks {grp[0].block_no}-{grp[-1].block_no}"
                if len(grp) > 1
                else f"Block {grp[0].block_no}"
            )
            roster.assignments.append(Assignment(f.id, "RELIEVER", None, None, scope))
        for f, b in zip(picked["SUPERVISOR"], blocks, strict=False):
            roster.assignments.append(Assignment(f.id, "SUPERVISOR", b.block_id, b.block_no))
        for a in roster.assignments:
            counts[a.faculty_id][a.duty_type] = counts[a.faculty_id].get(a.duty_type, 0) + 1
            load[a.faculty_id] += 1
        rosters.append(roster)
    return Allocation(rosters, counts, cap)


def fairness(faculty: list[Faculty], alloc: Allocation, cfg: DutyConfig) -> dict[str, Any]:
    """Distribution summary for the preview: per person, min/max/mean/stdev/spread, seniors vs juniors."""
    rows: list[dict[str, Any]] = []
    for f in sorted(faculty, key=lambda x: (-x.years, x.id)):
        c = alloc.counts.get(f.id, {})
        rows.append(
            {
                "faculty_id": f.id,
                "name": f.name,
                "department": f.department,
                "years": f.years,
                "is_phd": f.is_phd,
                "is_hod": f.is_hod,
                "is_dean": f.is_dean,
                "total": sum(c.values()),
                **{r: c.get(r, 0) for r in ROLE_ORDER},
            }
        )
    totals: list[int] = [int(r["total"]) for r in rows] or [0]
    third = max(1, len(rows) // 3)
    top, bottom = rows[:third], rows[-third:]

    def mean(xs: list[dict[str, Any]]) -> float:
        return round(sum(int(x["total"]) for x in xs) / max(1, len(xs)), 2)

    return {
        "people": len(rows),
        "total_duties": sum(totals),
        "min": min(totals),
        "max": max(totals),
        "mean": round(statistics.fmean(totals), 2),
        "stdev": round(statistics.pstdev(totals), 2),
        "spread": max(totals) - min(totals),
        "cap": alloc.cap,
        "mode": cfg.mode,
        "senior_third_mean": mean(top),
        "junior_third_mean": mean(bottom),
        "without_duty": [r["name"] for r in rows if r["total"] == 0],
        "rows": rows,
    }
