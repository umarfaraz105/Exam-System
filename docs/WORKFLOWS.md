# Workflows

## Course registration (Phase 2)
HODs upload CSV (preferred) or text-layer PDF for their own department; ADMIN can upload for any department.

```mermaid
sequenceDiagram
  actor HOD
  participant API
  participant ST as Storage
  participant W as Celery worker
  participant DB
  HOD->>API: GET /registration/template.csv
  HOD->>API: POST /registration/uploads (file, academic_year)
  API->>ST: save file (key = sha256)
  API->>DB: registration_upload (PROCESSING) + audit
  alt same file already uploaded (dept+year+hash)
    API-->>HOD: 200 existing upload (duplicate=true)
  else small file (<= REGISTRATION_ASYNC_BYTES)
    API->>API: parse + validate inline
    API-->>HOD: 201 PREVIEW (valid/error counts)
  else large file
    API->>W: enqueue registration.process_upload
    API-->>HOD: 202 PROCESSING
    W->>DB: parse + validate -> PREVIEW (retry-safe)
  end
  HOD->>API: GET /registration/uploads/{id}?errors_only=true  (row-level errors)
  HOD->>API: POST /registration/uploads/{id}/confirm[?allow_partial=true]
  API->>DB: one bulk insert of NEW (usn, course_code, academic_year) rows + audit
  API-->>HOD: inserted / already_present / skipped_invalid
```

Validation (per row, reported with 1-based data-row number): required fields; USN exists and belongs to the upload
department; `course_code` exists (a course *name* is rejected with a hint to the code); semester 1-8;
`academic_year` = `YYYY-YY` consecutive and equal to the selected year; no duplicate (usn, course_code) in the file.
Confirm refuses files with errors unless `allow_partial=true` (valid rows saved, invalid skipped).
Semester mismatch (REGULAR rows whose semester differs from the student's current one) is a **warning**: the
confirming user (the HOD for HOD uploads) must pass `confirm_warnings=true`; who confirmed and when is stored on the
upload and shown to admins (`GET /admin/registration/uploads?with_warnings=true`). BACKLOG/REPEAT rows are accepted silently.
Cross-department electives: ADMIN uploads with no department (stored as `*`) or adds rows with `POST /admin/registrations`.
HODs are always limited to their own department. Rows carry `status`, `source`, `requested_by`, `approved_by`, so a later
"HOD requests, admin approves" flow only inserts PENDING rows (ignored everywhere until APPROVED); no schema change needed.

Idempotency: identical file -> same upload; confirm twice -> no change; re-formatted file with the same rows -> 0 inserted.
A scanned PDF returns a clear file-level error (OCR arrives with the timetable OCR module in Phase 3).
Admin status view: `GET /admin/registration/status?academic_year=` -> per department NOT_STARTED / PARTIAL / COMPLETE.

## Timetable (Phase 3)
```mermaid
sequenceDiagram
  actor Admin
  participant API
  participant W as Celery worker
  participant DB
  alt (a) auto-generate
    Admin->>API: POST /timetable/drafts/auto {year, start, end}
    API->>DB: draft PENDING + audit
    API->>W: enqueue timetable.run_draft
    W->>DB: load registrations, rooms, holidays, rules
    W->>W: CP-SAT solve (progress 5 -> 20 -> 80)
    W->>DB: entries + validation report, status READY (or FAILED + explanation)
  else (b) upload university timetable
    Admin->>API: POST /timetable/drafts/upload (pdf/csv)
    API->>W: enqueue
    W->>W: text layer? yes -> pdfplumber : no -> pdf2image + Tesseract
    W->>W: parse (course_code, date, shift) + per-cell confidence
    W->>DB: entries (low_confidence flagged), validation, READY
  end
  Admin->>API: GET /timetable/drafts/{id}  (poll status/progress, review grid data)
  Admin->>API: PUT /timetable/drafts/{id}/entries  (corrections -> revalidate)
  Admin->>API: POST /timetable/drafts/{id}/publish
  API->>DB: validate; replace year's exams (duration/marks from credits config); queue notifications; audit
  API-->>Admin: 200 (or 409 with violation report)
```
Review grid data: each entry has `confidence`, `low_confidence` (below `timetable.ocr_low_confidence`, fuzzy code match,
or missing date/shift), `edited`. Draft states: PENDING -> RUNNING -> READY | FAILED -> PUBLISHED -> SUPERSEDED.
Jobs are idempotent: re-running a READY/PUBLISHED draft is a no-op; a FAILED draft recomputes. Publishing twice is a no-op.

## Postponement and emergency holidays (Phase 3)
```mermaid
sequenceDiagram
  actor Admin
  participant API
  participant DB
  Admin->>API: POST /admin/exams/postpone {courses, reason, [new_date,new_shift]}
  API->>DB: load published exams + registrations
  alt manual target
    API->>API: check later date (same day only with toggle + override + reason), holiday, weekday, student clash, capacity
  else auto
    API->>API: earliest slot STRICTLY after original date: no student clash, capacity, not holiday/blocked weekday; prefers slots without back-to-back papers
  end
  alt no valid slot
    API-->>Admin: 409 explanation (nothing changed)
  else ok (single transaction)
    API->>DB: update exams (status RESCHEDULED), audit before/after, queue EXAM_RESCHEDULED notifications, invalidate caches
  end
  Admin->>API: POST /admin/holidays {date, reason}
  API->>DB: insert holiday (idempotent per date) + auto-reschedule every exam on that date
```
Only ADMIN can postpone or declare holidays. Notifications are queued as PENDING rows with idempotency keys
(delivery arrives in Phase 7). Seating/duties for moved exams are regenerated when those engines exist (Phases 4-5);
`Exam.status = RESCHEDULED` marks exams whose downstream artefacts need a refresh.

## Timetable: soft gap and session times (Phase 3a)
Auto-generate solves in two stages: (1) minimise student-weighted back-to-back cases (soft gap), (2) with that cost fixed,
compact the exam days. If the window is too short the solver still returns a timetable; the report lists every back-to-back
student (`min_gap_between_papers` warnings) while hard rules still hold. Session start times come from the editable
`exam_session` table; each published exam stores `start_time` and `end_time` (= start + duration).

## Seating (Phase 4)
```mermaid
sequenceDiagram
  actor Admin
  participant API
  participant W as Celery worker
  participant ST as Storage
  participant DB
  participant R as Redis
  Admin->>API: POST /seating/plans {academic_year}
  API->>DB: needs a published timetable (else 409); plan PENDING + audit
  API->>W: enqueue seating.run_plan
  W->>DB: exams per (date, shift), approved registrations, rooms (building, room no)
  W->>W: engine.seat_session per session (progress 15 -> 95)
  W->>ST: all seats (gzip JSON)
  W->>DB: summary per session (ok, blocks needed/available, explanation), status READY
  Admin->>API: GET /seating/plans/{id}  (poll) and /sessions/{date}/{FN|AN}?page=  (block grids)
  alt every session fits
    Admin->>API: POST /seating/plans/{id}/confirm
    API->>DB: one transaction: refuse if duties exist on those blocks; delete old blocks+seats of those sessions; bulk insert blocks, seats; supersede older plan
    API->>R: invalidate seat:*
  else some session does not fit
    API-->>Admin: 409 with the list; fix rooms / move courses, then regenerate
  end
  Admin->>API: POST /seating/plans/{id}/pdf/{date}/{FN|AN}  (background job, ReportLab)
  Admin->>API: GET same URL -> PDF (202 while rendering)
  Note over API,R: Student GET /me/seat -> Redis hit, else one joined query, then cached
```
Confirm is refused when the timetable changed after the plan was generated (signature of published exams), so a stale plan can never be written.
**Staleness:** publishing a new timetable, postponing an exam or declaring an emergency holiday deletes the seats of the affected exams (all seats for a new timetable), flags the confirmed plan `stale` with a reason, and invalidates the seat cache. The admin screen shows a warning; regenerating and confirming repairs it. Charts: one block synchronously (`/seating/blocks/{id}/chart.pdf`), whole sessions as a background job stored in Storage.

## Seating report, last resort and room availability (Phase 4a)
```mermaid
flowchart TD
  A[Admin sets rooms: usable seats, per-session availability] --> P
  S[Seating settings: minimise same-branch + weight, last-resort toggle] --> P
  P[Generate plan] --> E{Session fits strictly?}
  E -- yes --> OK[Seat with two lanes; swap pass minimises same-branch]
  E -- no, last resort OFF --> NF[Session marked does not fit: exact shortage + fixes]
  E -- no, last resort ON --> L{Fits with both lanes on the same course?}
  L -- yes --> LR[Plan OK; every same-course adjacent pair flagged, counted, audited]
  L -- no --> NF
  OK --> R[Report: same-branch adjacencies, empty seats + reasons, suggestions]
  LR --> R
  NF --> R
  R --> C[Confirm]
  A -. change after generation .-> ST[Plan signature differs: confirm refused / confirmed plan flagged stale]
```
The report is saved with the plan (Storage), so the exam cell can review it before and after confirming; sections are paged in the UI and downloadable as CSV.

## Duty allocation (Phase 5)
```mermaid
sequenceDiagram
  actor Admin
  participant API
  participant W as Celery worker
  participant DB
  Admin->>API: POST /admin/leave (optional) / PUT /admin/rules duty.*
  Admin->>API: POST /duty/plans {academic_year}
  API->>DB: needs a confirmed, non-stale seating plan (else 409); plan PENDING + audit
  API->>W: enqueue duty.run_plan
  W->>DB: blocks of the confirmed seating plan per session; active faculty; APPROVED leave per session date
  W->>W: engine.allocate: per session DCS -> squad -> relievers -> supervisors (seniority first, soft cap)
  W->>W: independent sanity rules + fairness summary
  W->>DB: result + summary + signature, status READY
  Admin->>API: GET /duty/plans/{id} (poll), /sessions/{date}/{FN|AN}, /faculty (workload)
  alt no blocking problems
    Admin->>API: POST /duty/plans/{id}/publish
    API->>DB: signature check (seating, leave, faculty unchanged); one transaction: replace earlier roster, bulk insert duty_assignment; audit
  else some role cannot be filled
    API-->>Admin: 409 blocking problems; sessions table explains what is missing and what to change
  end
  Note over Admin,DB: Faculty see their duties at GET /me/duties
```
**Staleness.** A new timetable, a postponement / holiday, a room change that makes seating stale, or new leave for someone who has published duties flags the published roster `stale` (with the reason) and the admin screen warns. A READY allocation generated before such a change cannot be published (signature check). **Re-seating** is refused while a roster is published; `POST /duty/plans/{id}/clear` removes it explicitly (this closes the open item in ASSUMPTIONS 37).

## Admin dashboard and the seven steps (wireframe build)
The dashboard derives each step from the engines' own tables; only review, rules and rooms need a manual sign-off (`workflow_step`).

```mermaid
flowchart LR
  R[1 Registration] --> V[2 Review + sign-off] --> Ru[3 Rules + sign-off] --> T[4 Timetable publish] --> Rm[5 Rooms + sign-off] --> S[6 Seating confirm] --> D[7 Duty publish]
```
Status rules: registration is DONE when every department uploaded, IN PROGRESS when some did; timetable is BLOCKED until registrations exist; seating and duty show BLOCKED until their predecessor is done. The "next action" is the first step that is not DONE.

Review sign-off requires registrations to exist; rooms sign-off requires at least one hall. Reopening a step is allowed and audited.

## Duty exchange (Phase 6)
```mermaid
sequenceDiagram
  autonumber
  participant R as Requester (faculty)
  participant S as Service
  participant P as Peer (faculty)
  participant A as Principal
  R->>S: POST /exchange {duty, peer}
  S->>S: validate: own duty, published, not past, peer eligible, free in session, not on leave
  S-->>P: notification "Duty exchange request"
  P->>S: POST peer-decision approve
  S->>S: re-validate; CAS PENDING_PEER -> PEER_APPROVED
  S-->>A: notification "awaiting approval" (dashboard queue)
  A->>S: POST decision approve
  S->>S: ONE transaction: re-validate; CAS PEER_APPROVED -> APPROVED; move duty row; patch published plan JSON; move reminders; audit
  S-->>R: "exchange approved"
  S-->>P: "New duty assigned"
```
Outcomes: a peer rejection, a Principal rejection or a withdrawal sets REJECTED and changes nothing else. A duty can have at most one open request (database constraint on `duty_exchange.open_key`). Clearing or replacing a published roster closes open requests (REJECTED, "roster was cleared") and keeps their history readable.

What the Principal sees: pending approvals with one-click approve/reject (optional note), counts per status and the full history. The Exam Section admin sees the same dashboard without the buttons.

## Notifications and reminders (Phase 7)
```mermaid
sequenceDiagram
  autonumber
  participant A as Admin
  participant API
  participant J as Reconcile job
  participant DB
  participant B as Beat (every minute)
  participant W as Worker (dispatcher)
  participant C as Channels (mock / email / push)
  A->>API: publish timetable / roster, postpone, holiday
  API->>DB: commit change (+ immediate event notifications)
  API->>J: enqueue reconcile(year)
  J->>DB: create missing reminders, cancel moved ones, reactivate
  B->>W: dispatch_due
  W->>DB: select due (SKIP LOCKED), claim PENDING->SENDING
  W->>DB: render from current seat / duty holder (cancel if no longer applies)
  W->>C: send on each channel not yet delivered
  W->>DB: SENT | RETRY (backoff) | DEAD
```
Duty exchange approval moves the duty's open reminders to the new holder inside the approval transaction; the
dispatcher also checks the current holder before sending.

## Formal orders (Phase 8)
```mermaid
sequenceDiagram
  autonumber
  participant A as Admin
  participant API
  participant J as Generation job
  participant S as Storage
  participant N as Notifications
  participant F as Faculty
  A->>API: (QP setting / valuation) add course assignments
  A->>API: optional: replace a template (validated) and preview one order
  A->>API: generate {year, type}
  API->>J: order_batch (background)
  J->>J: per faculty: details + template -> hash; unchanged = keep, changed = supersede + new revision
  J->>S: render and store each new PDF (progress on the batch)
  A->>API: issue
  API->>N: ORDER_ISSUED per order (once)
  N-->>F: notification (mock / email / push)
  F->>API: download my order -> VIEWED
```
Supervision orders come from the published duty roster (one per faculty member, itemised by day, session and time);
regenerate after an exchange or a roster change and only the affected people get a revised order. A faculty member
who no longer has duties has the order withdrawn and is told so.
