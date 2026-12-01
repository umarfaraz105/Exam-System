"""PostgreSQL benchmark of the seating write + lookup path with ~60,000 seat rows (10,000 students x 6 papers).

Usage: DATABASE_URL=postgresql+psycopg://... python scripts/bench_seating_db.py [students=10000] [papers=6]
Creates synthetic rows (prefix BENCH) and removes them afterwards.
"""

import random
import statistics
import sys
import time
from datetime import date

sys.path.insert(0, ".")
from sqlalchemy import delete, insert, select  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.models import Block, Course, Room, SeatAssignment, Shift, Student  # noqa: E402
from app.modules.seating import service  # noqa: E402


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10_000
    papers = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    with SessionLocal() as s:
        room_id = s.scalars(select(Room.id)).first()
        course = s.scalars(select(Course.course_code)).first()
        assert room_id and course, "run the seed first"
        usns = [f"BENCH{i:06d}" for i in range(n)]
        s.execute(
            insert(Student),
            [
                {
                    "institution_id": 1,
                    "usn": u,
                    "name": u,
                    "department": "X",
                    "branch": "X",
                    "semester": 5,
                    "email": f"{u}@x",
                }
                for u in usns
            ],
        )
        blocks = []
        for p in range(papers):
            for b in range(1, 201):
                blocks.append(
                    {
                        "institution_id": 1,
                        "exam_date": date(2030, 1, 1 + p),
                        "shift": Shift.MORNING,
                        "room_id": room_id,
                        "block_no": b,
                    }
                )
        ids = [r[0] for r in s.execute(insert(Block).returning(Block.id), blocks)]
        seats = []
        for p in range(papers):
            for i, u in enumerate(usns):
                seats.append(
                    {
                        "institution_id": 1,
                        "block_id": ids[p * 200 + (i % 200)],
                        "usn": u,
                        "course_code": course,
                        "row": 1 + (i // 200) % 6,
                        "col": 1 + (i // 1200) % 8,
                    }
                )
        t0 = time.perf_counter()
        for i in range(0, len(seats), 5000):
            s.execute(insert(SeatAssignment), seats[i : i + 5000])
        s.commit()
        t_insert = time.perf_counter() - t0
        lat = []
        for u in random.sample(usns, 1000):
            t = time.perf_counter()
            rows = service.student_seats(s, 1, u)
            lat.append((time.perf_counter() - t) * 1000)
            assert len(rows) == papers
        lat.sort()
        print(
            f"bulk insert {len(seats):,} seats: {t_insert:.2f}s ({len(seats) / t_insert:,.0f} rows/s)"
        )
        print(
            f"student lookup (uncached, {len(lat)} samples): p50={statistics.median(lat):.2f} ms "
            f"p95={lat[int(len(lat) * 0.95)]:.2f} ms max={lat[-1]:.2f} ms"
        )
        s.execute(delete(SeatAssignment).where(SeatAssignment.usn.like("BENCH%")))
        s.execute(delete(Block).where(Block.id.in_(ids)))
        s.execute(delete(Student).where(Student.usn.like("BENCH%")))
        s.commit()
        print("cleaned up")


if __name__ == "__main__":
    main()
