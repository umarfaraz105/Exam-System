"""Benchmark the duty engine and VERIFY the result with the independent sanity rules.

Usage: python scripts/bench_duty.py [sessions=20] [blocks_per_session=200] [faculty=600] [mode=seniority_first]
Spec scale: 200 blocks per shift. Needs about blocks + blocks/5 + 3 people per session.
"""

import random
import sys
import time
from datetime import date, timedelta

sys.path.insert(0, ".")
from app.modules.duty import engine as E  # noqa: E402
from app.modules.duty import rules as R  # noqa: E402


def main() -> None:
    n_sessions = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    n_blocks = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    n_fac = int(sys.argv[3]) if len(sys.argv) > 3 else 600
    mode = sys.argv[4] if len(sys.argv) > 4 else "seniority_first"
    rnd = random.Random(3)
    fac = [
        E.Faculty(
            i,
            f"F{i}",
            "D",
            rnd.randint(0, 35),
            rnd.random() < 0.2,
            rnd.random() < 0.02,
            rnd.random() < 0.01,
        )
        for i in range(1, n_fac + 1)
    ]
    # a real institution always has some Deans/HODs: guarantee a realistic minimum (about 1 in 12, at least 4)
    for k in range(max(4, n_fac // 12)):
        idx = k * 7 % n_fac
        f = fac[idx]
        fac[idx] = E.Faculty(
            f.id, f.name, f.department, max(f.years, 15), f.is_phd, k % 2 == 0, k % 2 == 1
        )
    sessions = [
        E.SessionInput(
            date(2026, 11, 2) + timedelta(days=i // 2),
            "MORNING" if i % 2 == 0 else "AFTERNOON",
            [E.BlockRef(i * 1000 + b, b, f"B/R{b}") for b in range(1, n_blocks + 1)],
        )
        for i in range(n_sessions)
    ]
    leave = {
        f.id: {s.date for s in rnd.sample(sessions, 3)} for f in rnd.sample(fac, n_fac // 20)
    }  # 5% on leave 3 days
    cfg = E.DutyConfig(mode=mode)
    t0 = time.perf_counter()
    alloc = E.allocate(sessions, fac, leave, cfg)
    dt = time.perf_counter() - t0
    t1 = time.perf_counter()
    rep = R.run_rules(
        R.DutyContext(
            alloc.rosters,
            {(s.date, s.shift): len(s.blocks) for s in sessions},
            {f.id: f for f in fac},
            leave,
            cfg,
            alloc.cap,
        ),
        {},
    )
    dv = time.perf_counter() - t1
    fair = E.fairness(fac, alloc, cfg)
    duties = sum(len(r.assignments) for r in alloc.rosters)
    print(f"sessions={n_sessions} blocks/session={n_blocks} faculty={n_fac} mode={mode}")
    print(f"allocate: {dt:.3f}s ({duties} duties) | independent rule check: {dv:.3f}s")
    print(
        f"VERIFIED by rules engine: ok={rep['ok']} errors={rep['errors']} warnings={rep['warnings']} "
        f"unfilled sessions={sum(1 for r in alloc.rosters if not r.ok)}"
    )
    gaps: dict[str, int] = {}
    for r in alloc.rosters:
        for role, n in r.unfilled.items():
            gaps[role] = gaps.get(role, 0) + n
    if gaps:
        print(f"UNFILLED roles (total slots over all sessions): {gaps}")
    print(
        f"fairness: min={fair['min']} max={fair['max']} mean={fair['mean']} stdev={fair['stdev']} cap={fair['cap']} "
        f"| senior third mean={fair['senior_third_mean']} junior third mean={fair['junior_third_mean']} idle={len(fair['without_duty'])}"
    )


if __name__ == "__main__":
    main()
