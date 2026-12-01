# API (v1, prefix `/api/v1`; full OpenAPI at `/docs`)
List endpoints are paginated (`page`, `size`).

| Method | Path | Access | Purpose |
|---|---|---|---|
| POST | /auth/login | public | email+password -> JWT, role, redirect (`/admin` `/faculty` `/student`) |
| GET | /auth/me | any auth | current user |
| GET | /admin/rules | rules:read | all rules with defaults/overrides |
| PUT | /admin/rules/{key} | rules:write | upsert rule value (audited) |
| GET | /admin/audit-logs | audit:read | paginated audit trail, filter `action` |
| GET | /students | students:list | paginated students, filter `department` |
| GET | /me/seat | seat:view_own | placeholder until Phase 4 |
| GET | /registration/template.csv | registration:upload | CSV template |
| POST | /registration/uploads | HOD (own dept) / ADMIN (`department` optional; blank = all departments) | multipart `file`(.csv/.pdf), `academic_year`; 201 preview, 200 duplicate, 202 queued |
| GET | /registration/uploads/{id} | owner dept / ADMIN | preview rows with `errors` and `warnings` (paginated, `errors_only`, `warnings_only`) |
| POST | /registration/uploads/{id}/confirm | owner dept / ADMIN | save valid rows (`allow_partial`, `confirm_warnings`); idempotent |
| GET | /admin/registration/status | registration:status (ADMIN) | per-department upload status |
| POST | /timetable/drafts/auto | timetable:publish (ADMIN) | body `{academic_year,start_date,end_date}`; 202, background solve |
| POST | /timetable/drafts/upload | ADMIN | multipart `file` (.pdf scanned or text, .csv) + `academic_year`; 202, background OCR |
| GET | /timetable/drafts/{id} | ADMIN | status, progress, entries (confidence/low_confidence/edited), validation report, error |
| PUT | /timetable/drafts/{id}/entries | ADMIN | review-grid corrections; revalidates |
| POST | /timetable/drafts/{id}/validate | ADMIN | re-run rules, returns report |
| POST | /timetable/drafts/{id}/publish | ADMIN | 200 or 409 `{message, report}`; idempotent |
| POST | /timetable/backlog/generate | ADMIN (timetable:publish) | `{academic_year,term(ODD/EVEN),replace?}`; schedules every approved backlog of the cycle by the four rules; 409 when the cycle has no published timetable, an active batch exists (use replace=true) or the backlog rules are invalid |
| GET | /timetable/backlog | ADMIN | `?academic_year&term[&batch_id]`: the active batch of a cycle (or one earlier batch) with each backlog row: status, rule, date, slot, hall, invigilator, escalation reason |
| GET | /timetable/backlog/history | ADMIN | `?academic_year`: every backlog batch of the year, both terms, active and superseded, newest first |
| GET | /admin/courses/template | ADMIN (students:import) | CSV template for the course catalog |
| POST | /admin/courses/import | ADMIN (students:import) | multipart `file` (.csv): course catalog; any row error rejects the whole file (422 names row and column); re-importing a code updates it |
| POST | /admin/exams/postpone | exam:postpone (ADMIN) | `{academic_year,course_codes,reason(>=3),[new_date,new_shift],[same_day_override]}`; auto (strictly later) when no target |
| POST / GET | /admin/holidays | exam:postpone (ADMIN) | declare emergency holiday (auto-reschedules) / list |
| GET | /me/timetable | any auth | returns start_time, end_time, duration_minutes; student: own courses; faculty/admin: all; `academic_year`, paging |
| POST | /admin/registrations | registration:manage (ADMIN) | manual / cross-department rows `{academic_year, rows[], allow_partial, confirm_warnings}`; 422 invalid rows, 409 needs confirmation |
| GET | /admin/registration/uploads | registration:status (ADMIN) | uploads with warning counts and who confirmed (`with_warnings`, `academic_year`, paging) |
| GET | /admin/sessions | rules:read (ADMIN) | FN/AN start times (editor data: `HH:MM`, no label field) |
| PUT | /admin/sessions/{FN\|AN} | rules:write (ADMIN) | `{start_time:"HH:MM", apply_to_published}`; audited |
| POST | /seating/plans | seating:manage (ADMIN) | `{academic_year}`; 202, background job; 409 without a published timetable |
| GET | /seating/plans/{id} | ADMIN | status, progress, per-session summary (fit, blocks, utilisation, explanation), stale, pdf states |
| GET | /seating/plans/current | ADMIN | latest confirmed plan for `academic_year` (404 if none) |
| GET | /seating/plans/{id}/sessions/{date}/{FN\|AN} | ADMIN | block grids of a planned session (`page`, `size`) |
| POST | /seating/plans/{id}/confirm | ADMIN | write blocks + seats; 409 if sessions do not fit, timetable changed, or duties exist; idempotent |
| POST / GET | /seating/plans/{id}/pdf/{date}/{FN\|AN} | ADMIN start (202) / ADMIN+FACULTY download | session charts, background job (GET returns 202 while rendering) |
| GET | /seating/blocks?day=&shift= | seating:view (ADMIN, FACULTY) | blocks of a session with student counts |
| GET | /seating/blocks/{id} , /chart.pdf | ADMIN, FACULTY | grid; one-block PDF |
| GET | /seating/lookup?usn= | ADMIN, FACULTY | any student's seats (Redis cached) |
| GET | /me/seat | student | my block, room, building, row/seat per exam (Redis cached) |
| GET | /seating/plans/{id}/report | seating:manage (ADMIN) | totals, settings used, suggested fixes, per-session counts |
| GET | /seating/plans/{plan_id}/report/{name} | ADMIN | `name` is one of `same_branch`, `empty_seats`, `last_resort`: paged rows (`page`, `size`, `day`, `session`); every row names hall (building), room, block, session, seats |
| GET | /seating/plans/{plan_id}/report/{name}.csv | ADMIN | CSV download of one section (same `name` values) |
| GET | /admin/rooms | rooms:manage (ADMIN) | rooms with rows, columns, capacity, usable_capacity |
| PUT | /admin/rooms/{id} | ADMIN | `{usable_capacity: int\|null}` (0..rows x columns); audited; flags confirmed plans stale |
| GET | /admin/rooms/availability?day=&shift= | ADMIN | every room's effective availability/capacity for one session and its source (default/room/session) |
| PUT | /admin/rooms/{id}/availability | ADMIN | `{date, shift, available, usable_capacity?, note?}`; available + no override + no note resets to the default; audited |
| POST | /duty/plans | duty:publish (ADMIN) | `{academic_year}`; 202 background job; 409 without a confirmed, non-stale seating plan |
| GET | /duty/plans/{id} | ADMIN | status, progress, summary: fairness (min/max/mean/stdev/spread/cap, seniors vs juniors, people without duty), per-session required/filled/unfilled + explanation, validation (errors, warnings), settings used |
| GET | /duty/plans/{id}/faculty | ADMIN | workload per faculty (paged, most senior first) |
| GET | /duty/plans/{id}/sessions/{date}/{FN\|AN} | ADMIN | the session roster: DCS, squad, relievers (with block range), supervisor per block |
| POST | /duty/plans/{id}/publish | ADMIN | writes `duty_assignment` rows; 409 with blocking problems, or if seating/leave/faculty changed after generation; idempotent; replaces the year's earlier roster |
| POST | /duty/plans/{id}/clear | ADMIN | removes a PUBLISHED roster (needed before re-seating); 409 otherwise |
| GET | /duty/plans/current?academic_year= | ADMIN | the published roster (with `stale` / `stale_reason`) |
| GET | /me/duties | duty:view_own (FACULTY; ADMIN gets none) | my duties: type, date, session, times, block / room / building or reliever scope |
| GET | /admin/faculty | leave:manage (ADMIN) | faculty with experience and Dean/HOD/PhD flags (paged) |
| POST / GET | /admin/leave | ADMIN | record approved leave (`affected_duties` lists published duties it hits and flags the roster stale) / list (`faculty_id`) |
| DELETE | /admin/leave/{id} | ADMIN | remove a leave |
Root (unversioned): `GET /health`, `GET /ready`.

## Workflow and portals (wireframe build)
| Method | Path | Access | Purpose |
|---|---|---|---|
| POST | /auth/login | public | body `{email, password, portal?}` where email may be a USN for students; `portal` in admin/staff/hod/faculty/student; 423 when locked |
| GET | /meta/academic-years | any auth | years that have data (cycle selector) |
| GET | /admin/dashboard?academic_year | ADMIN | seven workflow steps (status + detail + link), next action, department uploads with HOD names, open warnings |
| POST | /admin/registration/remind | ADMIN | queue a reminder to the department's HOD (once per department per day) |
| GET / PUT | /admin/workflow/steps[/{review\|rules\|rooms}] | ADMIN | sign off or reopen a manual step for a year (audited) |
| GET | /admin/review?academic_year | ADMIN | master course list with duration/marks from the credit rules, students, session, status |
| GET | /admin/review/clashes | ADMIN | shared-student matrix for the largest courses (or `codes=`) |
| PUT | /admin/courses/{code} | ADMIN | edit name, credits, design/elective flags (audited) |
| GET | /admin/rule-catalog | rules:read | the 9 timetable rules (on/off, severity, parameters) and other config values |
| GET / POST | /admin/rule-presets | rules:read / rules:write | list presets (built-in "Standard rules" first) / save current values as a named preset |
| POST | /admin/rule-presets/load | rules:write | apply a preset (audited with changed keys) |
| GET | /timetable/drafts/latest?academic_year | ADMIN | most recent draft of a year |
| POST / GET | /admin/rooms | rooms:manage | add a hall (building, room_no, rows, columns, usable) |
| PUT | /admin/rooms/{id}/layout | rooms:manage | change building, number or grid (409 while seating uses the room) |
| DELETE | /admin/rooms/{id} | rooms:manage | delete a hall (409 while seating uses it) |
| GET | /admin/rooms/availability-map?academic_year | rooms:manage | per-room availability across the year's published sessions |
| GET | /duty/plans/{id}/matrix | duty:publish | faculty × session roster grid (paged, searchable) |
| GET | /reports/timetable.{csv,pdf} | reports:view | final timetable |
| GET | /reports/seating.{csv,pdf} | reports:view | seating (PDF limited to 400 blocks; larger plans use the per-session job) |
| GET | /reports/duty-roster.{csv,pdf} | reports:view | duty roster by session |
| GET | /reports/faculty-workload.csv | reports:view | duties per faculty by type |
| GET | /reports/bundle.zip | reports:view | everything above in one zip (README lists anything skipped) |
| GET | /reports/attendance.pdf?block_id or day&shift | seating:view | attendance sheets, one block or a whole session |
| GET | /reports/hall-tickets.pdf?block_id | seating:view | hall tickets for every student in a block |
| GET | /me/hall-ticket.pdf | seat:view_own | the student's own hall ticket |
| GET | /ops/sessions | ops:manage | sessions of the confirmed seating with hall counts |
| GET | /ops/overview | ops:manage | `day`, `shift`: halls with seats, students and checklist flags; stats |
| PUT | /ops/halls | ops:manage | set `ready`, `seating_printed`, `attendance_printed` for one or more halls of a session (audited) |
| GET | /me/courses | any auth | the student's registered courses |
| GET | /me/notifications | any auth | the user's notifications (delivery log; see NOTIFICATIONS) |
| GET | /hod/overview?academic_year | HOD | department status, latest upload, faculty with duties, exams, contacts |

## Duty exchange (Phase 6)
| Method | Path | Access | Purpose |
|---|---|---|---|
| GET | /exchange/eligible-peers?duty_id | faculty (own duty) | colleagues eligible for the duty type, free in that session, not on leave |
| POST | /exchange | faculty | `{duty_id, peer_id, reason?}`; 201 PENDING_PEER; 409 with every reason if invalid |
| GET | /exchange/mine | faculty | outgoing and incoming requests; ids of duties with an open request |
| POST | /exchange/{id}/peer-decision | the peer | `{approve, note?}`; approve → PEER_APPROVED (re-validated) |
| POST | /exchange/{id}/withdraw | requester | withdraw an open request |
| GET | /admin/exchanges?status&page&size | exchange:decide | Principal dashboard: counts, pending queue (PEER_APPROVED), history; `can_decide` tells the screen whether to show buttons |
| POST | /admin/exchanges/{id}/decision | exchange:decide + Principal | `{approve, note?}`; approve updates the roster in one transaction; 409 if not PEER_APPROVED or re-validation fails |

Error codes: 403 wrong actor (not the requester / peer / Principal), 404 unknown id, 409 invalid state or failed re-validation (message lists the reasons), 423 account locked, 413 PDF too large (use the per-session job), 422 invalid input.

## Notifications (Phase 7)
| Method | Path | Access | Purpose |
|---|---|---|---|
| GET | /me/notifications?limit | any auth | messages already due for me (future reminders and cancelled ones hidden) and `unread` count |
| POST | /me/notifications/read | any auth | mark everything due as read |
| GET | /push/config | any auth | `{enabled, public_key}`; enabled only when `webpush` is configured with VAPID keys |
| POST | /me/push-subscriptions | any auth | `{endpoint (https), keys: {p256dh, auth}}`; 409 when push is disabled; idempotent by endpoint |
| POST | /me/push-subscriptions/remove | any auth | `{endpoint}` |
| GET | /admin/notifications?status&type&q&page&size | notify:manage | delivery log / dev inbox: counts by status, due now, next scheduled, channels, items with attempts, last error, delivered channels |
| POST | /admin/notifications/dispatch | notify:manage | send what is due now (the beat does this every minute) |
| POST | /admin/notifications/reconcile | notify:manage | `{academic_year}`: rebuild that year's reminders now |
| POST | /admin/notifications/{id}/retry | notify:manage | requeue a DEAD or RETRY message; 409 otherwise |

## Formal orders (Phase 8)
| Method | Path | Access | Purpose |
|---|---|---|---|
| GET / POST | /admin/order-assignments | orders:manage | list (`academic_year`, `order_type`) / add `{academic_year, order_type: QP_SETTING or VALUATION, course_code, faculty_id, due_date?, remarks?}` |
| DELETE | /admin/order-assignments/{id} | orders:manage | remove an assignment |
| POST | /admin/orders/generate | orders:manage | `{academic_year, order_type}`; 202 batch (background); 409 while one is running, or without a roster / assignments |
| GET | /admin/orders/batches/{id} | orders:manage | progress: total, done, failed, created, superseded, unchanged |
| POST | /admin/orders/issue | orders:manage | issue every GENERATED order of the type; one ORDER_ISSUED notification each (idempotent) |
| GET | /admin/orders | orders:manage | `academic_year`, `order_type`, `status?`, `q?`: orders with status counts and the latest batch |
| GET | /admin/orders/{id}/pdf | orders:manage | download (does not mark viewed) |
| GET | /admin/orders/preview.pdf | orders:manage | one order with current data and templates, nothing saved (sample data if none) |
| GET | /admin/order-templates | orders:manage | the four templates with source (default/custom) |
| GET / PUT / DELETE | /admin/order-templates/{name} | orders:manage | content / upload replacement (multipart `file`, validated, 422 with the reason) / reset to default |
| GET | /me/orders | orders:view_own (faculty) | my issued orders |
| GET | /me/orders/{id}/pdf | orders:view_own | download my order; the first download marks it VIEWED |

## Other routes
| Method | Path | Access | Purpose |
|---|---|---|---|
| GET | /duty/plans/{plan_id}/sessions/{day}/{shift} | duty:publish | one session's roster: DCS, squad, relievers, supervisor per block |
| GET | /seating/plans/{plan_id}/sessions/{day}/{shift} | seating:manage | preview one session of an unconfirmed plan, a block per page |
| POST / GET | /seating/plans/{plan_id}/pdf/{day}/{shift} | seating:manage | start / download the per-session seating chart PDF (background job) |
| GET | /seating/blocks/{block_id}/chart.pdf | seating:view | one block's seating chart |
| PUT | /admin/sessions/{code} | admin | set a session's start time (FN / AN) |
| PUT | /admin/workflow/steps/{step} | admin | sign off or reopen `review`, `rules` or `rooms` for a year |
| GET | /reports/exchanges.csv | reports:view | duty exchange history of the year |
| GET | /reports/rule-violations.csv | reports:view | the published timetable checked against every rule (only CSV; `.pdf` answers 404) |
| GET | /reports/audit-trail.csv | audit:read | audit trail; filters `since`, `until` (ISO), `action` (prefix) |
| GET | /metrics, /health, /ready | public (restrict /metrics at the load balancer) | Prometheus metrics, liveness (async), readiness (database) |

## Operations endpoints (not under /api/v1)
| Method | Path | Access | Purpose |
|---|---|---|---|
| GET | /health | public | liveness: the process answers (async, works even when every worker thread is busy) |
| GET | /ready | public | readiness: database reachable; 503 when it is not |
| GET | /metrics | public (restrict at the load balancer) | Prometheus text: `http_requests_total{method,route,status}`, `http_request_seconds_sum`, `http_server_errors_total`, `process_uptime_seconds`; route labels are templates, never raw ids |


## Time labels for display (Phase 10D)
`start_time` and `end_time` are machine values and stay 24-hour `HH:MM`; `session` stays `FN` / `AN` and `shift` stays `MORNING` / `AFTERNOON`. For screens and documents the following **new, additive** fields carry the 12-hour text, produced by `app/core/timefmt.py`:

| Endpoint | New fields |
|---|---|
| `GET /me/timetable` (items) | `start_time_label`, `end_time_label` (`"9:30 AM"`; `end_time_label` is `null` when there is no end time) |
| `GET /me/duties` (items) | `start_time_label`, `end_time_label` (`null` when the session has no time) |
| `GET /me/seat` (seats) | `start_time_label`, `end_time_label` |
| `GET /hod/overview` (`exams`) | `start_time_label`, `end_time_label` |
| Order templates (`duties[]`) | `session_label` (`"AM session"`), `start_time_label`, `end_time_label` |

CSV exports (`/reports/*.csv`) and CSV import templates keep 24-hour times and FN/AN codes: they are read by machines. The browser's own time input (`<input type="time">`) is not controlled by the app. Frontend code never formats times itself: it uses `src/lib/time.ts`.
