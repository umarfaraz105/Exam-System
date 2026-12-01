# Changelog

All notable changes are listed here, newest first.

---

## [Unreleased]

### Changed
- **Cycle isolation** — when a cycle is CLOSED or ARCHIVED, student, faculty, HOD, and staff portals now show nothing (seats, duties, timetable). Data is preserved for admin reports. Cache is flushed on close.
- **ODD/EVEN dashboard** — the admin dashboard scopes its queries to the selected cycle's term (ODD = semesters 1,3,5,7 / EVEN = 2,4,6,8), so a fresh cycle always starts empty.
- **No-refresh cycle actions** — creating, closing, or archiving a cycle now updates the header dropdown and switches to the new cycle without a page reload.
- **SRN label** — registration upload table, attendance sheet PDF, and CSV export all use "SRN" instead of "USN".
- **Empty dashboard on no cycle** — when no cycle exists, the dashboard shows a "Create a cycle" prompt instead of "No active workflow".

---

## [1.0.0] — 2026

### Added
- **Setup screen** (`/admin/setup`) — step-by-step import of the course catalog, student list, and registrations.
- **Backlog scheduling** — BACKLOG and REPEAT registration types are accepted and scheduled separately.
- **Responsive layout** — all screens stack correctly on phones (≤ 640 px); 44 px touch targets; no iOS input zoom.
- **Student portal redesign** — identity card, next exam countdown with seat, exam calendar, hall ticket download.
- **12-hour time display** — all times shown as `9:30 AM` / `PM session` on screens, PDFs, and notifications; API, CSV, and codes stay in 24-hour / FN / AN format.
- **Rate limiting** — per-IP limits on login (10/min) and API (600/min) using Redis; fails open if Redis is down.
- **Metrics endpoint** — `/metrics` in Prometheus format with route-template labels; optional Sentry integration.
- **Security audit** — every one of the 121 API endpoints is verified to check the caller, except login.
- **Reports** — exchange history CSV, rule-violation CSV, audit trail CSV; all included in the zip bundle.
- **Formal orders** — question paper setting, valuation, and supervision orders; replaceable Jinja2 templates; bulk PDF generation; issue and viewed tracking; faculty "My orders" screen.
- **Notifications** — evening-before and 2-hours-before reminders for exams (students) and duties (faculty); mock, email (SMTP), and Web Push channels; background delivery with retry and dead letter; admin delivery log.
- **Duty exchange** — faculty request swaps; peer accepts or declines; Principal approves; roster updated atomically; reminders moved to new holder.
- **Exam cycle registry** — ODD/EVEN cycles with OPEN → CLOSED → ARCHIVED lifecycle; cycle selector in header; portal data scoped by cycle status.
- **Full admin UI** — all screens to the official KLE ISA wireframes: dashboard, registration, review, rules, timetable, rooms, seating, duty, reports, exchanges, orders, cycles, notifications, setup.
- **Role portals** — student, faculty, HOD, exam-office staff portals with full functionality.
- **Login** — Staff/HOD/Faculty/Student role selector; separate `/admin-login`; 5-attempt lockout (15 minutes); SRN login for students; wrong-portal attempt returns the same 401 as a wrong password.
- **Seating engine** — two-lane checkerboard stream; shortage explanations; same-branch soft rule with tunable penalty weight; hall charts and hall tickets as PDF; Redis-cached student lookups.
- **Duty engine** — DCS (Deans/HODs), squad, relievers, supervisors; leave management; seniority or balanced allocation; sanity and fairness rules; faculty-leave API.
- **Timetable engine** — OR-Tools CP-SAT solver; OCR upload (text and scanned PDF); drag-and-drop rescheduling; postponement and emergency holidays with automatic rescheduling; publish.
- **Course registration** — CSV/PDF upload with row-level validation, preview, and confirm; HOD department scoping; per-department upload status.
- **PDF renderer** — ReportLab (pure Python, no system libraries); consistent design across all PDF types; bundled DejaVu Sans font.
- **Foundation** — FastAPI modular monolith; PostgreSQL + Redis + Celery; JWT auth + RBAC; audit log; pluggable interfaces (Rule, NotificationProvider, OcrEngine, Storage).

### Fixed
- Login held a database connection during the password check; released before the check now.
- Database pool exhaustion returned HTTP 500 after 30 s; now 503 with `Retry-After: 10`.
- `/health` could not answer under load (synchronous endpoint); now async.
- Migration 0001 downgrade failed to drop PostgreSQL enum types.
- Migration 0005 (`seating_plan`) had its upgrade body accidentally deleted; rewritten.
- Seating re-seat guard had no explicit clear path; added `POST /seating/plans/{id}/clear`.
- Test suite had silently used SQLite even when `TEST_DATABASE_URL` pointed to PostgreSQL.
