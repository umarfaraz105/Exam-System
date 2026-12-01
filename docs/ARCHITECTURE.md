# Architecture

Modular monolith (FastAPI) + Celery workers + React PWA. One package per module under `backend/app/modules/`.
Stateless API; all state in PostgreSQL/Redis; heavy work in Celery jobs.

## Module map
| Module | Responsibility |
|---|---|
| auth | JWT login (portals, lockout), RBAC permission matrix, `/auth/me` |
| registration | CSV/PDF course registration (HODs and admin), validation preview, confirm |
| timetable | Engine 1: rules registry, CP-SAT solver, OCR upload, publish, postponement and holidays |
| seating | Engine 2: alternate seating, blocks, rooms and availability, seating chart PDFs |
| duty | Engine 3: supervisor / reliever / squad / DCS allocation, leave, publish, roster grid |
| exchange | Duty hand-over state machine (peer, then Principal), atomic roster update |
| notifications | Reminder scheduling and reconciliation, dispatcher with retry and dead letter, mock / email / Web Push |
| orders | Formal orders: sandboxed Jinja2 templates drawn by `core/html_pdf.py`, bulk generation, issue, viewed |
| reports | Engine 4: CSV/PDF reports, attendance sheets, hall tickets, zip bundle, exam-office checklist (`ops.py`) |
| workflow | Admin dashboard (seven steps, warnings), data review, rule catalog and presets, sign-offs, portal read models |
| audit | Audit log service and admin audit-log endpoints |

Shared infrastructure in `app/core`: configuration, database pool, Redis cache, storage, PDF renderer (`pdf.py`) and
HTML subset (`html_pdf.py`), rate limiting (`ratelimit.py`), metrics and error hook (`metrics.py`), route table
(`routes.py`), logging with request ids.

Pluggable interfaces (`app/interfaces`): Rule, NotificationProvider, OcrEngine, PdfRenderer, Storage.

## Pipeline
```mermaid
flowchart LR
  REG[Course Registration] --> TT[Timetable<br/>Engine 1] --> SEAT[Seating<br/>Engine 2] --> BLK[Blocks] --> DUTY[Invigilators + Relievers<br/>Squad, DCS<br/>Engine 3] --> AUD[Audit & Reports<br/>Engine 4]
  DUTY --> NOTIF[Notifications]
  DUTY --> ORD[Formal Orders]
```

## Runtime
```mermaid
flowchart TB
  UI[React PWA] -->|/api/v1| API[FastAPI x N]
  API --> PG[(PostgreSQL)]
  API --> R[(Redis cache + broker)]
  R --> W[Celery workers]
  W --> PG
  W --> ST[Storage: local / S3]
  W --> NP[NotificationProvider: Mock / WebPush / Email]
```

## Tech choices
See `docs/DECISIONS/`.

## Seating algorithm (Engine 2): two-lane checkerboard stream
Code: `backend/app/modules/seating/engine.py` (pure functions, no DB). One run seats one exam session (same date + shift).

1. Colour every room grid like a chessboard: lane 0 = cells with (row + col) even, lane 1 = odd. Left/right/front/behind neighbours are always in different lanes.
2. Each lane streams ONE course at a time through its cells, block after block. A lane keeps its course until every student of it is seated, then picks the next course, never the one the other lane is running.
3. Picking: largest course first; with the soft rule on, candidates are scored `size_share - weight x branch_overlap` against the other lane's course (branch distribution of the students). A swap pass then exchanges same-course students inside a block to remove same-branch adjacencies (cannot touch the hard rules).
4. Rooms are consumed in order (building, room no); blocks are numbered 1..k with no gaps.

Guarantees (each proved by property-based tests, 250 random cases per property): no two same-course students side-by-side or in front/behind; every student seated exactly once; every course occupies a contiguous range of blocks and is never resumed after its lane moved on; a session that does not fit reports exactly how many blocks it needs.
Tail effect: when only one course is left its lane has no partner, so alternate cells stay empty (using them would break the rule). Every seat is accounted for per block (seated + no_partner + tail + unusable = rows x columns) and reported with its reason. Only with the admin toggle ON, and only when the session does not fit strictly, a second pass lets both lanes stream the same course; every same-course adjacent pair is reported and audited.
Infeasible sessions are explained: students, largest courses, blocks needed vs rooms available (and the per-session cap), the number of rooms to add, and the option of moving courses (postponement). The estimate continues the same algorithm on synthetic rooms of the last room's size.

Complexity: O(N + B*R*C) time for N students over B blocks of R x C seats (every seat is visited once), O(N) memory; course picks O(C) and at most C switches per session. Measured: 10,000 students in about 5 ms (docs/BENCHMARKS.md).

Persistence: the plan job writes every seat to Storage (gzip JSON) and keeps only per-session statistics in the `seating_plan` row; **confirm** bulk-inserts blocks and seats in one transaction. Student lookups are one joined query (about 7 ms) behind a Redis cache (`seat:<institution>:<usn>`, 1 h TTL) that is invalidated on confirm, timetable publish and postponement.

## Duty allocation algorithm (Engine 3)
Code: `backend/app/modules/duty/engine.py` (pure, no DB), `rules.py` (independent sanity rules), `service.py` (job, publish, clear, leave).
Per session, in chronological order: fill DCS (Deans/HODs), the single squad (senior or PhD), relievers (1 per 5 blocks), then one supervisor per block, each role from the people still free that session, ordered by a key: `seniority_first` = (over soft cap, -years, duties so far, id); `balanced` = (duties so far, -years, id). Supervisors are mapped to blocks in order of seniority. One sort per role per session.
Complexity: O(S * R * P log P) for S sessions, R = 4 roles, P people, plus O(B) block mapping; 20 sessions x 200 blocks x 600 faculty = 4,860 duties in about 0.04 s (docs/BENCHMARKS.md). The result is checked by a separate rules engine (never by the allocator's own counters) before it can be published.
