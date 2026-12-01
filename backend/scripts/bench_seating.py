"""Benchmark the seating engine on synthetic data and VERIFY the result independently.

Usage: python scripts/bench_seating.py [students_per_session=9000] [courses=12] [blocks=200] [rows=6] [cols=8]
Spec target: >= 10,000 students overall, 200 blocks per shift.
"""

import random
import sys
import time

sys.path.insert(0, ".")
from app.modules.seating import engine as E  # noqa: E402


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 9000
    n_courses = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    n_blocks = int(sys.argv[3]) if len(sys.argv) > 3 else 200
    rows = int(sys.argv[4]) if len(sys.argv) > 4 else 6
    cols = int(sys.argv[5]) if len(sys.argv) > 5 else 8
    random.seed(11)
    cuts = sorted(random.sample(range(1, n), n_courses - 1))
    sizes = [b - a for a, b in zip([0, *cuts], [*cuts, n], strict=True)]
    depts = ["CSE", "ECE", "CIVIL", "MBA", "MECH"]
    groups = [
        E.CourseGroup(f"C{i:02d}", depts[i % 5], [f"S{i:02d}-{k:05d}" for k in range(s)])
        for i, s in enumerate(sizes)
    ]
    rooms = [E.RoomSpec(i + 1, f"B/R{i + 1}", rows, cols) for i in range(n_blocks)]
    t0 = time.perf_counter()
    res = E.seat_session(groups, rooms, max_blocks=n_blocks)
    dt = time.perf_counter() - t0
    # independent verification (never trust the engine's own flags)
    seated = [s[0] for b in res.blocks for s in b.seats]
    same = sum(E.neighbours_same_course(b) for b in res.blocks)
    ranges = E.course_block_ranges(res.blocks)
    gaps = sum(
        1
        for c, (a, z) in ranges.items()
        for bn in range(a, z + 1)
        if not any(s[1] == c for s in res.blocks[bn - 1].seats)
    )
    print(f"students={n} courses={n_courses} rooms={n_blocks} ({rows}x{cols}) ok={res.ok}")
    print(
        f"seat_session: {dt:.3f}s | blocks used={len(res.blocks)} | utilisation={res.stats['students'] / res.stats['seats_in_used_blocks']:.1%}"
    )
    print(
        f"VERIFIED: seated={len(seated)}/{n} unique={len(set(seated)) == len(seated)} same-course neighbour pairs={same} block-range gaps={gaps}"
    )


if __name__ == "__main__":
    main()
