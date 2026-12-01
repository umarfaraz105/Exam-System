"""Benchmark the timetable solver on synthetic data (default: 10,000 students).

Usage: python scripts/bench_timetable.py [students=10000] [days=20] [time_limit=30]
"""

import random
import sys
import time
from datetime import date, timedelta

sys.path.insert(0, ".")
from app.modules.timetable import solver  # noqa: E402


def main() -> None:
    n_students = int(sys.argv[1]) if len(sys.argv) > 1 else 10_000
    n_days = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    limit = float(sys.argv[3]) if len(sys.argv) > 3 else 30.0
    gap = int(sys.argv[4]) if len(sys.argv) > 4 else 1  # soft min gap (days); 0 = off
    random.seed(7)
    programs = 8
    core_per_prog, prog_electives, open_electives = 5, 4, 5
    enrol: dict[str, set[str]] = {}
    for i in range(n_students):
        p = i % programs
        picks = [f"P{p}C{k}" for k in range(core_per_prog)]
        picks.append(f"P{p}E{random.randrange(prog_electives)}")  # programme elective
        picks.append(
            f"OE{random.randrange(open_electives)}"
        )  # open elective shared by all programmes
        for c in picks:
            enrol.setdefault(c, set()).add(f"U{i}")
    dates = [date(2026, 11, 2) + timedelta(days=i) for i in range(n_days)]
    cap = 200 * 48  # 200 blocks x 48 seats per shift
    t0 = time.perf_counter()
    pairs = solver.conflict_pairs(enrol)
    t1 = time.perf_counter()
    res = solver.solve(enrol, dates, cap, limit, min_gap_days=gap)
    t2 = time.perf_counter()
    used = len({d for d, _ in res.assignment.values()})
    per_student: dict[str, list[date]] = {}
    for c, (d, _sh) in res.assignment.items():
        for u in enrol[c]:
            per_student.setdefault(u, []).append(d)
    doubles = sum(1 for ds in per_student.values() if len(ds) != len(set(ds)))
    b2b = sum(
        1
        for ds in per_student.values()
        for x, y in zip(sorted(ds), sorted(ds)[1:], strict=False)
        if 1 <= (y - x).days <= max(gap, 1)
    )
    print(
        f"students={n_students} courses={len(enrol)} conflict_pairs={len(pairs)} days_available={n_days}"
    )
    print(
        f"conflict graph: {t1 - t0:.2f}s | solve: {t2 - t1:.2f}s | status={res.status} | exam days used={used} "
        f"| VERIFIED same-day doubles={doubles} back-to-back student-pairs={b2b}"
    )


if __name__ == "__main__":
    main()
