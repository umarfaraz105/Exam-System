# Database

PostgreSQL 16 via SQLAlchemy 2.0; migrations in `backend/alembic/versions/`. Every core table has
`institution_id` (FK `institution.id`, indexed, tenant key), `created_at`, `updated_at` (UTC).
Course Code (`course.course_code`) is the PK/FK everywhere; course names are never used as keys.

```mermaid
erDiagram
  institution ||--o{ user_account : has
  student ||--o{ course_registration : registers
  course ||--o{ course_registration : "course_code"
  course ||--o{ exam : scheduled
  building ||--o{ room : contains
  room ||--o{ block : "used as"
  block ||--o{ seat_assignment : seats
  student ||--o{ seat_assignment : usn
  user_account ||--o{ duty_assignment : performs
  block ||--o{ duty_assignment : "block_id nullable"
  duty_assignment ||--o{ duty_exchange : "swap of"
  user_account ||--o{ notification : receives
  user_account ||--o{ exam_order : "issued to"
  user_account ||--o{ audit_log : actor
```

## Tables
| Table | Columns (beyond tenant/timestamps) | Notes |
|---|---|---|
| institution | id, name | Tenant root |
| user_account | id, name, email (unique), password_hash, role (ADMIN/FACULTY/STUDENT), department, is_hod, is_dean, is_phd, is_principal, years_of_experience, usn (unique, links student login), is_active | `is_principal` marks the single Principal-level admin (needed for exchange approval) |
| student | usn PK, name, department, branch, semester, email | |
| course | course_code PK, name, department, credits, is_elective, is_design | Duration/marks derive from credits via RuleConfig |
| course_registration | id, usn FK, course_code FK, semester, academic_year, registration_type (REGULAR/BACKLOG/REPEAT), semester_mismatch, status (APPROVED; PENDING reserved for a later request flow), source (HOD_UPLOAD/ADMIN_UPLOAD/ADMIN_MANUAL), requested_by FK, approved_by FK | Unique (usn, course_code, academic_year) => idempotent uploads |
| exam | id, course_code FK, date, shift, start_time, duration_hours, end_time, max_marks, status (PUBLISHED/RESCHEDULED), academic_year | |
| timetable_draft | id, academic_year, source (AUTO/UPLOAD), status (PENDING/RUNNING/READY/FAILED/PUBLISHED/SUPERSEDED), progress, created_by FK, params, storage_key, entries (JSON), validation (JSON), method, error | Work-in-progress timetable awaiting review/publish |
| backlog_batch | id, institution_id, academic_year, term (ODD/EVEN), status (ACTIVE/SUPERSEDED), created_by FK, summary (JSON: counts per status), policy (JSON) | One generation of the backlog schedule per cycle; a new one supersedes the active one; history is kept |
| backlog_schedule | id, batch_id FK, academic_year, term, usn FK, course_code, subject_name, regular_semester, status (CONCURRENTLY_SCHEDULED/GAP_DAY_SCHEDULED/SAME_DAY_SCHEDULED/ESCALATED), rule_used (1-4), matched_code, exam_date, shift, start_time, end_time, room_id FK, room_label, invigilator_id FK, escalation_reason | Unique (batch_id, usn, course_code) |
| holiday | id, date, reason, declared_by FK | Unique (institution_id, date) |
| seating_plan | id, academic_year, status (PENDING/RUNNING/READY/FAILED/CONFIRMED/SUPERSEDED), progress, created_by FK, summary (JSON), storage_key (gz JSON of all seats), stale, stale_reason, pdfs (JSON), error | Preview -> confirm record; seats live in Storage until confirmed |
| room_availability | id, room_id FK, exam_date, shift, available (default true), usable_capacity null, note, updated_by FK | Per-room per-session exception; no row = available with normal capacity. Unique (room_id, exam_date, shift) |
| building | id, name | EC, Civil, MBA |
| room | id, room_no, building_id FK, rows, columns, capacity, usable_capacity null | usable_capacity = broken benches / reserved seats (NULL = all rows x columns seats usable) |
| block | id, exam_date, shift, room_id FK, block_no, plan_id FK null | Created by confirming a seating plan | |
| seat_assignment | id, block_id FK, usn FK, course_code FK, row, col | Bulk insert |
| duty_assignment | id, faculty_id FK, exam_date, shift, block_id FK null, duty_type (SUPERVISOR/RELIEVER/SQUAD/DCS), plan_id FK null, scope null | Written by publishing a duty plan. Supervisor rows carry a block; reliever rows carry `scope` ("Blocks 6-10"); squad and DCS rows are per session |
| duty_plan | id, academic_year, status (PENDING/RUNNING/READY/FAILED/PUBLISHED/CLEARED), progress, created_by FK, seating_plan_id FK null, result (JSON rosters), summary (JSON: fairness, per-session status, validation, settings, signature), stale, stale_reason, error | Preview -> publish record. Based on the confirmed seating plan |
| faculty_leave | id, faculty_id FK, start_date, end_date, status (APPROVED), reason, created_by FK | Only APPROVED leave excludes a person from duties. Indexed (faculty_id, start_date, end_date) |
| duty_exchange | id, requester_id, peer_id, duty_id FK, status (PENDING_PEER/PEER_APPROVED/APPROVED/REJECTED) | |
| notification | id, user_id FK, type, payload (JSON/JSONB), scheduled_for, sent_at, status, idempotency_key (unique) | Key prevents duplicate sends |
| exam_order | id, type (QP_SETTING/SUPERVISION/VALUATION), faculty_id FK, pdf_path, status | |
| audit_log | id, actor_id FK null, action, entity, before, after (JSON/JSONB), timestamp | Append-only by convention |
| rule_config | id, key, value, description | Unique (institution_id, key); defaults in `app/core/rules_store.py` |

| exam_session | id, code (FN/AN), shift, start_time | Admin-editable session times, unique (institution_id, shift); seeded 09:30 / 14:00 |
| registration_upload | id, department ('*' = all departments), academic_year, uploaded_by FK, filename, file_hash, storage_key, status (PROCESSING/PREVIEW/SAVED/FAILED), total_rows, valid_rows, error_rows, rows (JSON/JSONB parsed rows + errors), file_error, saved_rows, warning_rows, warnings_confirmed_by FK, warnings_confirmed_at | Unique (institution_id, department, academic_year, file_hash) => duplicate uploads are idempotent |

## Indexes
institution_id (all core tables); course_registration(usn), course_registration(course_code);
exam(course_code), exam(academic_year), exam(date, shift); timetable_draft(academic_year); block(exam_date, shift); seat_assignment(block_id), (usn); block(plan_id);
duty_assignment(faculty_id, exam_date), (block_id); duty_exchange(duty_id); notification(user_id);
exam_order(faculty_id); audit_log(actor_id); user_account(email unique, usn unique).

## Migration history
- `0001_initial_schema` (Phase 1): all tables above. Generated with autogenerate; JSON columns use JSONB on PostgreSQL.
- `0002_registration_upload` (Phase 2): `registration_upload` table (+ `uploadstatus` enum; dropped on PostgreSQL downgrade).
- `0003_timetable_engine` (Phase 3): `timetable_draft`, `holiday`; adds `exam.academic_year` (NOT NULL, server default `''`, backward compatible). PostgreSQL downgrade drops the enums.
- `0004_registration_types_sessions_end_time` (Phase 3a): registration columns above, `registration_upload` warning columns, `exam_session` (seeded for existing institutions), `exam.end_time`; removes the superseded `exam.shift.*` rule keys. All additive; verified up/down on PostgreSQL 16 (0001-0004).
- `0005_seating_plan` (Phase 4): `seating_plan`, `block.plan_id` (nullable FK, indexed). Additive; verified up/down on SQLite and PostgreSQL 16. The PostgreSQL downgrade also drops the `planstatus` enum.
- `0007_duty_engine` (Phase 5): `faculty_leave`, `duty_plan` (+ `dutyplanstatus` enum), `duty_assignment.plan_id` / `scope`; removes the never-used `duty.squad_count` setting (only one squad is ever formed). Verified up/down/up on SQLite and PostgreSQL 16, no leftover enums, `alembic check` clean.
- `0006_room_availability` (Phase 4a): `room.usable_capacity` (nullable), `room_availability`; removes the superseded `seating.prefer_mixed_departments` rule override. Additive.
- **Verification:** migrations 0001-0006 go up, down and up again on SQLite and PostgreSQL 16 with no leftover enum types, and `alembic check` reports no drift between models and migrations (also run in CI).
No destructive migrations so far. Any future drop/rename must document a plan here first.

## Tables added in the wireframe build and Phase 6
| Table | Purpose | Key columns / constraints |
|---|---|---|
| `workflow_step` | manual sign-off of review, rules, rooms per year | (institution_id, academic_year, step) UNIQUE; done_by, done_at |
| `rule_preset` | named snapshot of rule values | (institution_id, name) UNIQUE; values JSON |
| `hall_readiness` | exam-office checklist per room and session | (room_id, exam_date, shift) UNIQUE; ready, seating_printed, attendance_printed; index room_id |
| `user_account` (new columns) | login lockout | failed_logins, locked_until |
| `duty_exchange` (new columns) | request history and one-open-request guard | open_key UNIQUE (`duty:<id>` while open, NULL when decided); reason; duty snapshot (date, shift, type, label); peer_responded_at, decided_at, decided_by, decision_note; duty_id now nullable (set NULL when the roster is cleared) |

Enum `role` gained `STAFF`. Indexes added: `duty_exchange(requester_id)`, `duty_exchange(peer_id)`; `institution_id` indexes on the three new tables.

## Migration history (additions)
- `0008_portals_workflow_ops`: adds STAFF to `role`; lockout columns; `workflow_step`, `rule_preset`, `hall_readiness`. Downgrade moves STAFF users to inactive FACULTY before rebuilding the enum (PostgreSQL cannot drop enum values). Verified up/down/up on SQLite; PostgreSQL run is part of CI.
- `0009_duty_exchange`: extends `duty_exchange` as above; `duty_id` becomes nullable. Downgrade deletes exchanges whose duty was cleared (they have no link to restore). Verified up/down/up on SQLite.

## Phase 7: notification delivery
| Table / column | Purpose |
|---|---|
| `notification.attempts`, `next_attempt_at`, `claimed_at`, `last_error` | retry with backoff, claim for one worker, dead-letter reason |
| `notification.delivered_via` | channels that already succeeded (a retry never re-sends on them) |
| `notification.read_at` | user has seen it |
| index `ix_notification_due (status, scheduled_for)` | the dispatcher's due query |
| `push_subscription` | one row per browser: user_id, endpoint (UNIQUE), p256dh, auth, user_agent |

Status values: PENDING, SENDING, RETRY, SENT, DEAD, CANCELLED. Reminder idempotency keys: `rem:<year>:<exam:id | duty:id>:<eve|pre>:<UTC yyyymmddThhmm>:<user_id>`.

- `0010_notification_delivery`: the columns, index and table above. Additive; verified up/down/up and `alembic check` on SQLite.

## Phase 8: formal orders
| Table / column | Purpose |
|---|---|
| `exam_order` (new columns) | `academic_year`, `order_no` (UNIQUE), `revision`, `details` (JSON: duties or courses), `content_hash`, `batch_id`, `issued_at`, `viewed_at`, `error`; index (academic_year, type, status) |
| `order_batch` | one generation run: year, type, status, total/done/failed, created/superseded/unchanged, error |
| `order_template` | admin replacement of a built-in template: (institution_id, name) UNIQUE, content |
| `order_assignment` | QP setting / valuation input: (institution, year, type, course, faculty) UNIQUE, due date, remarks |

Order status: GENERATING → GENERATED → ISSUED → VIEWED; FAILED; SUPERSEDED.

- `0011_formal_orders`: the tables and columns above (reuses the existing `ordertype` enum). Additive; verified up/down/up and `alembic check` on SQLite.
