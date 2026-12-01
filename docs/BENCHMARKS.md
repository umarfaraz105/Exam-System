# Benchmarks
Script: `python backend/scripts/bench_timetable.py [students] [days] [time_limit] [min_gap_days]`.
Synthetic cohort: 8 programmes, each student has 5 core + 1 programme elective + 1 open elective (7 papers), 200 blocks x 48 seats per shift.
The script **independently verifies** every result (same-day doubles and back-to-back pairs are recounted from the assignment, not taken from the solver).
Environment: 1 vCPU sandbox (CP-SAT used 1 worker), 30 s time limit. Soft-gap solves run in two stages (gap first, then compaction).

| Students | Courses | Days offered | Soft gap | Solve | Status | Exam days used | Same-day doubles | Back-to-back student pairs |
|---|---|---|---|---|---|---|---|---|
| 10,000 | 77 | 20 | 1 day (default) | 8.8 s | OPTIMAL | 7 | 0 | **0** |
| 10,000 | 77 | 9 (too short for the gap) | 1 day | 23.3 s | FEASIBLE | 9 | 0 | 40,308 (all listed in the report) |
| 10,000 | 77 | 20 | off | 1.7 s | OPTIMAL | 7 | 0 | 60,000 (packed on consecutive days) |

Reading: with enough days the soft gap is fully satisfied. With a window too short it still returns a valid timetable (hard rules hold) and reports every back-to-back case instead of failing. Turning the gap off gives the most compact timetable but many back-to-back papers.
Complexity: conflict graph O(C^2 x avg set size); model O(C x slots + pairs x days) plus O(pairs x days x gap) soft constraints.
Seating (Phase 4) and duty (Phase 5) benchmarks will be added here.

## Seating (Phase 4)
Script: `python backend/scripts/bench_seating.py [students] [courses] [blocks] [rows] [cols]`. Every run is **independently verified** (seats recounted, adjacency and block ranges rechecked outside the engine).

| Students (one session) | Courses | Rooms (6x8) | `seat_session` | Blocks used | Fill | Verified |
|---|---|---|---|---|---|---|
| 9,000 | 12 | 200 | 4 ms | 198 | 94.7% | all seated, 0 same-course neighbours, 0 block gaps |
| 10,000 | 14 | 300 available | 5 ms | 209 | 99.7% | same |
| 4,800 | 2 | 200 | 3 ms | 155 | 64.5% | same (two big courses leave the tail lane half empty) |

Database path (PostgreSQL 16, 1 vCPU sandbox, 10,000 students x 6 papers): 1,260 block rows 0.07 s; **60,000 seat rows bulk-inserted in 3.2 s** (chunks of 5,000); deleting them 0.04 s; one student lookup (joined query, no cache) about 7 ms. The Redis path is tested with a fake client, not measured against a real Redis; the exam-morning load test (Locust) belongs to Phase 9.

## Soft same-branch rule (Phase 4a)
Script: `python backend/scripts/bench_seating_branch.py 9000 14 200` (random branches, 70% of a course from its home branch; adjacencies recounted from the seats, not from engine counters). 1 vCPU sandbox.

| Setting | Time | Blocks used | Same-branch adjacent pairs | Same-course pairs |
|---|---|---|---|---|
| soft rule off | 0.016 s | 188 | 1,948 | 0 |
| pairing only (weight 1) | 0.017 s | 189 | 1,724 | 0 |
| pairing + swaps, weight 1 (default) | 0.125 s | 189 | 430 | 0 |
| pairing + swaps, weight 5 | 0.099 s | 191 | 236 | 0 |

The weight is a real trade-off: weight 5 removes about half of the remaining adjacencies but costs 3 more blocks than the rule being off. The hard rule held in every run (0 same-course neighbours).

## Duty allocation (Phase 5)
Script: `python backend/scripts/bench_duty.py [sessions] [blocks] [faculty] [mode]`. Synthetic faculty (20% PhD, at least 1 in 12 Dean/HOD, 5% on leave for 3 days); the result is **verified by the independent rules engine**, not by the allocator. 1 vCPU sandbox.

| Case | Allocate | Duties | Rules engine | Distribution |
|---|---|---|---|---|
| 20 sessions x 200 blocks, 600 faculty, `seniority_first` | 0.04 s | 4,860 | ok, 1 warning | min 0, max 11 (soft cap 9), seniors avg 10.1 vs juniors 5.3, one person idle |
| same, `balanced` | 0.03 s | 4,860 | ok, 0 warnings | min 6, max 9, stdev 0.35 |
| 20 sessions x 23 blocks, 60 faculty | < 0.01 s | 620 | ok | |
| 20 sessions x 200 blocks, only 100 faculty | 0.01 s | | **infeasible**, reported | 2,886 supervisor slots unfilled, listed per session |

Two things this shows, stated plainly: (1) `seniority_first` concentrates work on the most senior third (about 2x the junior third) and exceeds its own fairness limit (spread 11 vs warn limit 3), so the soft cap is a preference, not a bound (max 11 vs cap 9), while `balanced` stays within spread 3; (2) an under-staffed pool is never hidden: every missing slot is listed and publishing is blocked. An earlier benchmark run reported `ok=False` for the 60-person case; that was my synthetic pool containing no Dean/HOD (DCS impossible), which the engine correctly reported, and the generator now guarantees a realistic minimum.

## OCR table engine (Phase 12A)

Hubballi ESA timetable PDF, pages 2–17, 126 expected rows, no course list. Measured with
`tests/test_table_ocr.py::test_hubballi_golden_accuracy_cell_by_cell` and the planner run on the same rows.

- Code recall 115/126 (91.3%); code precision 118/133 (88.7%)
- Date and times correct on matched rows: 108/115 each
- Fully correct rows 97/126 (77.0%), below the ADR 0017 target of 95%
- Extraction time about 5.5 min for 16 pages on 2 CPUs (pages run in parallel)
- Planner: 133 coded rows -> 77 entries kept, 40 rows in the import log (off-list programs)

