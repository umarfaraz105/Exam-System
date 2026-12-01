# ADR-0007 Registration rows are approval-flow-ready
Context: cross-department electives are admin-only now; a later "HOD requests, admin approves" flow must not need a schema change.
Decision: `course_registration` carries `status` (APPROVED now), `source`, `requested_by`, `approved_by`. All consumers (timetable, status views) read only `status = APPROVED`. The later flow inserts PENDING rows and flips them to APPROVED. No such flow is built now.
Alternatives: separate request table (extra joins and a second source of truth).
Consequences: one table; a test proves PENDING rows never feed the timetable.
