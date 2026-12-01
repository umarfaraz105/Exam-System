"""Benchmark the soft same-branch rule (pairing + swap pass) with REAL branch data, and verify independently.

Usage: python scripts/bench_seating_branch.py [students=9000] [courses=14] [blocks=200]
Branch model: a student's branch is random among 5; each course draws from all branches (open electives) or mostly one
(core). Verification recounts adjacencies from the seats, never trusting the engine's own counters.
"""

import random
import sys
import time

sys.path.insert(0, ".")
from app.modules.seating import engine as E  # noqa: E402


def build(n: int, n_courses: int, seed: int) -> list[E.CourseGroup]:
    rnd = random.Random(seed)
    branches = ["CSE", "ECE", "CIVIL", "MBA", "MECH"]
    cuts = sorted(rnd.sample(range(1, n), n_courses - 1))
    sizes = [b - a for a, b in zip([0, *cuts], [*cuts, n], strict=True)]
    groups = []
    for i, s in enumerate(sizes):
        home = branches[i % 5]
        students = [f"S{i:02d}-{k:05d}" for k in range(s)]
        bo = {u: (home if rnd.random() < 0.7 else rnd.choice(branches)) for u in students}
        groups.append(E.CourseGroup(f"C{i:02d}", home, students, bo))
    return groups


def pairs(blocks: list[E.BlockPlan], groups: list[E.CourseGroup]) -> tuple[int, int]:
    bo: dict[str, str] = {}
    for g in groups:
        bo.update(g.branch_of)
    return sum(E.neighbours_same_branch(b, bo) for b in blocks), sum(
        E.neighbours_same_course(b) for b in blocks
    )


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 9000
    n_courses = int(sys.argv[2]) if len(sys.argv) > 2 else 14
    n_blocks = int(sys.argv[3]) if len(sys.argv) > 3 else 200
    groups = build(n, n_courses, 5)
    rooms = [E.RoomSpec(i + 1, f"B/R{i + 1}", 6, 8) for i in range(n_blocks)]
    print(f"students={n} courses={n_courses} rooms={n_blocks} (6x8)")
    for label, opts in [
        ("soft rule OFF       ", E.EngineOptions(minimize_branch=False)),
        ("pairing only (w=1)  ", E.EngineOptions(swap_passes=0)),
        ("pairing + swaps w=1 ", E.EngineOptions()),
        ("pairing + swaps w=5 ", E.EngineOptions(branch_weight=5.0)),
    ]:
        t0 = time.perf_counter()
        res = E.seat_session(groups, rooms, n_blocks, opts)
        dt = time.perf_counter() - t0
        sb, sc = pairs([b for b in res.blocks if not b.synthetic], groups)
        seated = sum(len(b.seats) for b in res.blocks)
        print(
            f"{label}: {dt:6.3f}s ok={res.ok} blocks={len(res.blocks):3d} seated={seated}/{n} "
            f"VERIFIED same-branch pairs={sb:5d} same-course pairs={sc}"
        )


if __name__ == "__main__":
    main()
