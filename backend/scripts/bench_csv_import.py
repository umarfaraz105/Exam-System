"""Benchmark the direct CSV timetable parser (no OCR, no database).

Usage (from backend/):
    python scripts/bench_csv_import.py                # 126-row ground truth + 5,000-row synthetic file
    python scripts/bench_csv_import.py path/to/file.csv
"""

from __future__ import annotations

import datetime
import pathlib
import statistics
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.modules.timetable import csv_import  # noqa: E402

GROUND_TRUTH = ROOT / "tests" / "fixtures" / "hubballi_timetable_full.csv"
HEADER = "Date,Day,Department,Branch/Tag,Semester,Exam Name,Exam Code,Start Time,End Time,Session"


def synthetic(rows: int) -> str:
    """Valid 10-column file. Weekday is derived from the date so the Day check passes."""
    lines = [HEADER]
    first = datetime.date(2025, 11, 1)
    for i in range(rows):
        day = first + datetime.timedelta(days=i % 28)
        # Dates repeat every 28 days, so the course code varies per row to keep keys unique.
        code = f"24ECSC{i:04d}"
        lines.append(
            f"{day.strftime('%d/%m/%Y')},{day.strftime('%A')},"
            "Computer Science and Engineering,General,VII,"
            f"Subject {i},{code},14:00,16:00,Afternoon"
        )
    return "\n".join(lines) + "\n"


def bench(label: str, text: str, repeats: int = 5) -> None:
    times: list[float] = []
    result = None
    for _ in range(repeats):
        start = time.perf_counter()
        result = csv_import.parse_full_csv(text)
        times.append(time.perf_counter() - start)
    assert result is not None
    median_ms = statistics.median(times) * 1000
    per_1k = median_ms / max(len(result.rows), 1) * 1000
    print(
        f"{label}: rows={len(result.rows)} errors={len(result.errors)} "
        f"median={median_ms:.1f} ms  ({per_1k:.1f} ms per 1,000 rows)"
    )
    for issue in result.errors[:5]:
        print(f"  row {issue.row}, {issue.column}: {issue.message}")


def main() -> int:
    if len(sys.argv) > 1:
        bench(sys.argv[1], pathlib.Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
        return 0
    bench("ground truth (126 rows)", GROUND_TRUTH.read_text(encoding="utf-8"))
    bench("synthetic (5,000 rows)", synthetic(5000), repeats=3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
