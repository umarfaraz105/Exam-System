"""Timetable solver (OR-Tools CP-SAT). See docs/DECISIONS/0005-timetable-solver.md.

Model: x[c, s] = course c is in slot s = (date, shift).
Hard constraints:
  * each course in exactly one slot
  * conflicting courses (>=1 shared student) never on the same DATE  (=> max 1 paper/day, no AM+PM double)
  * students writing in a slot <= slot capacity
Objective: minimise the last exam day (makespan), then pack early.
Complexity: pairwise conflicts O(C^2 * S_avg) to build, model size O(C * slots + pairs * days).
"""

import os
from dataclasses import dataclass, field
from datetime import date
from itertools import combinations
from typing import Any

from ortools.sat.python import cp_model

from app.models import Shift

SHIFTS = (Shift.MORNING, Shift.AFTERNOON)


@dataclass
class SolveResult:
    status: str  # OPTIMAL | FEASIBLE | INFEASIBLE | UNKNOWN
    assignment: dict[str, tuple[date, Shift]] = field(default_factory=dict)
    explanation: str = ""
    stats: dict[str, float] = field(default_factory=dict)


def conflict_pairs(enrolment: dict[str, set[str]]) -> dict[tuple[str, str], int]:
    """(a, b) -> number of shared students, only pairs with >=1."""
    out: dict[tuple[str, str], int] = {}
    codes = sorted(enrolment)
    for a, b in combinations(codes, 2):
        n = len(enrolment[a] & enrolment[b])
        if n:
            out[(a, b)] = n
    return out


def explain_infeasible(
    enrolment: dict[str, set[str]], n_days: int, n_slots: int, capacity: int
) -> str:
    """Human-readable reason + fix suggestion for an infeasible timetable."""
    reasons: list[str] = []
    per_student: dict[str, int] = {}
    for usns in enrolment.values():
        for u in usns:
            per_student[u] = per_student.get(u, 0) + 1
    worst = sorted(per_student.items(), key=lambda kv: -kv[1])[:5]
    if worst and worst[0][1] > n_days:
        reasons.append(
            f"Student {worst[0][0]} has {worst[0][1]} papers but only {n_days} exam days are available "
            f"(1 paper/day). Extend the date range by at least {worst[0][1] - n_days} day(s)."
        )
    if capacity > 0:
        big = [(c, len(u)) for c, u in enrolment.items() if len(u) > capacity]
        if big:
            c, n = max(big, key=lambda t: t[1])
            reasons.append(
                f"Course {c} has {n} students but one shift seats only {capacity}. Add rooms or split the course."
            )
        total = sum(len(u) for u in enrolment.values())
        if total > capacity * n_slots:
            need = -(-total // (capacity * 2))
            reasons.append(
                f"Total seats needed ({total}) exceed capacity of all slots ({capacity * n_slots}). "
                f"Use at least {need} exam days or add rooms."
            )
    # greedy clique of mutually conflicting courses: each needs its own day
    pairs = conflict_pairs(enrolment)
    adj: dict[str, set[str]] = {c: set() for c in enrolment}
    for a, b in pairs:
        adj[a].add(b)
        adj[b].add(a)
    clique: list[str] = []
    for c in sorted(adj, key=lambda x: -len(adj[x])):
        if all(c in adj[m] for m in clique):
            clique.append(c)
    if len(clique) > n_days:
        reasons.append(
            f"{len(clique)} courses ({', '.join(sorted(clique)[:6])}...) pairwise share students, so they need "
            f"{len(clique)} different days but only {n_days} are available. Extend the range by {len(clique) - n_days} day(s)."
        )
    if not reasons:
        reasons.append(
            "Constraints cannot be satisfied together (capacity and student conflicts interact). "
            "Try adding exam days or rooms."
        )
    return " ".join(reasons)


def solve(
    enrolment: dict[str, set[str]],
    dates: list[date],
    capacity: int,
    time_limit_s: float = 20.0,
    workers: int | None = None,
    min_gap_days: int = 0,
) -> SolveResult:
    """Assign every course in `enrolment` to a (date, shift) among `dates` x shifts."""
    codes = sorted(c for c, u in enrolment.items() if u)
    slots = [(d, sh) for d in dates for sh in SHIFTS]
    if not codes:
        return SolveResult("OPTIMAL")
    if not dates:
        return SolveResult(
            "INFEASIBLE", explanation="No exam days available in the selected range."
        )
    for c in codes:
        if capacity > 0 and len(enrolment[c]) > capacity:
            return SolveResult(
                "INFEASIBLE",
                explanation=explain_infeasible(enrolment, len(dates), len(slots), capacity),
            )

    m = cp_model.CpModel()
    x = {(c, s): m.new_bool_var(f"x_{c}_{s}") for c in codes for s in range(len(slots))}
    for c in codes:
        m.add_exactly_one(x[c, s] for s in range(len(slots)))
    day_of = {s: i // len(SHIFTS) for i, s in enumerate(range(len(slots)))}
    y = {}  # y[c, d] course c on day d
    for c in codes:
        for d in range(len(dates)):
            y[c, d] = sum(x[c, s] for s in range(len(slots)) if day_of[s] == d)  # linear expr
    for a, b in conflict_pairs(enrolment):
        for d in range(len(dates)):
            m.add(y[a, d] + y[b, d] <= 1)
    if capacity > 0:
        for s in range(len(slots)):
            m.add(sum(len(enrolment[c]) * x[c, s] for c in codes) <= capacity)
    # SOFT gap: v[a,b]=1 if conflicting a,b fall within min_gap_days calendar days of each other.
    # Never makes the model infeasible; each violation is weighted by shared students and minimised FIRST.
    gap_terms = []
    pairs = conflict_pairs(enrolment)
    if min_gap_days > 0:
        near = [
            (i, j)
            for i in range(len(dates))
            for j in range(i + 1, len(dates))
            if 1 <= (dates[j] - dates[i]).days <= min_gap_days
        ]
        for (a, b), w in pairs.items():
            v = m.new_bool_var(f"gap_{a}_{b}")
            for i, j in near:
                m.add(v >= y[a, i] + y[b, j] - 1)
                m.add(v >= y[b, i] + y[a, j] - 1)
            gap_terms.append(w * v)
    last = m.new_int_var(0, len(dates) - 1, "last_day")
    day_idx = {}
    for c in codes:
        day_idx[c] = sum(day_of[s] * x[c, s] for s in range(len(slots)))
        m.add(last >= day_idx[c])
    base = last * (len(codes) * len(dates) + 1) + sum(day_idx.values())
    n_workers = workers or max(1, min(8, os.cpu_count() or 1))
    stats: dict[str, float] = {
        "courses": float(len(codes)),
        "slots": float(len(slots)),
        "conflict_pairs": float(len(pairs)),
    }

    def run(limit: float) -> tuple[Any, cp_model.CpSolver]:
        sv = cp_model.CpSolver()
        sv.parameters.max_time_in_seconds = max(0.5, limit)
        sv.parameters.num_workers = n_workers
        return sv.solve(m), sv

    # Stage 1 (only when the soft gap applies): minimise student-weighted back-to-back cases.
    # Stage 2: with that cost fixed, compact the exam days. Stage 2 is capped: its optimality proof
    # is slow and not worth the wait, a FEASIBLE compact timetable is accepted.
    stage1_optimal = True
    if gap_terms:
        gap_cost = sum(gap_terms)
        m.minimize(gap_cost)
        st1, sv1 = run(time_limit_s * 0.5)
        if st1 not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            st, solver = st1, sv1
            stats["wall_time_s"] = sv1.wall_time
            return _finish(st, solver, x, codes, slots, pairs, enrolment, dates, capacity, 0, stats)
        stage1_optimal = st1 == cp_model.OPTIMAL
        best = int(round(sv1.objective_value))
        stats["back_to_back_students_weighted"] = float(best)
        m.add(gap_cost <= best)
        for var in x.values():
            m.add_hint(var, sv1.value(var))
        t2 = min(max(1.0, time_limit_s * 0.5), 8.0)
    else:
        t2 = time_limit_s
    m.minimize(base)
    st, solver = run(t2)
    stats["wall_time_s"] = solver.wall_time
    if st == cp_model.OPTIMAL and not stage1_optimal:
        st = cp_model.FEASIBLE
    return _finish(
        st, solver, x, codes, slots, pairs, enrolment, dates, capacity, min_gap_days, stats
    )


def _finish(
    st: Any,
    solver: cp_model.CpSolver,
    x: dict[tuple[str, int], cp_model.IntVar],
    codes: list[str],
    slots: list[tuple[date, Shift]],
    pairs: dict[tuple[str, str], int],
    enrolment: dict[str, set[str]],
    dates: list[date],
    capacity: int,
    min_gap_days: int,
    stats: dict[str, float],
) -> SolveResult:
    if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        assign = {}
        for c in codes:
            for s in range(len(slots)):
                if solver.value(x[c, s]):
                    assign[c] = slots[s]
        if min_gap_days > 0:
            stats["back_to_back_course_pairs"] = float(
                sum(
                    1
                    for (a, b) in pairs
                    if 1 <= abs((assign[a][0] - assign[b][0]).days) <= min_gap_days
                )
            )
        return SolveResult("OPTIMAL" if st == cp_model.OPTIMAL else "FEASIBLE", assign, stats=stats)
    if st == cp_model.INFEASIBLE:
        return SolveResult(
            "INFEASIBLE",
            explanation=explain_infeasible(enrolment, len(dates), len(slots), capacity),
            stats=stats,
        )
    return SolveResult(
        "UNKNOWN",
        explanation="Solver found no solution within the time limit; extend the date range "
        "or raise timetable.solver_time_limit_s.",
        stats=stats,
    )
