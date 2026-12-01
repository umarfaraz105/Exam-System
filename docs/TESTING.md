# Testing

## Run
```
cd backend && pytest                 # full suite (about 4 minutes on SQLite; run on PostgreSQL in CI)
TEST_DATABASE_URL=postgresql+psycopg://... pytest   # PostgreSQL run
cd frontend && npm test              # Vitest + Testing Library (20 files, 74 tests)
npm run lint && npm run build
```
The backend prints its database dialect at the start of each run so a SQLite run is never mistaken for PostgreSQL.

## Backend coverage by area
| Area | Test file(s) | What is checked |
|---|---|---|
| Auth, RBAC, audit, seed | `test_rbac_audit_seed.py` | role matrix, 401/403, audit entries, seed counts |
| Login portals and lockout | `test_portals_workflow.py` | portal selection, wrong-portal message, lockout after 5 failures, reset on success |
| Workflow, review, rules, rooms, reports, ops, portals | `test_portals_workflow.py` | dashboard steps, sign-off rules, course edit impact, presets, room CRUD and 409 guards, CSV/PDF/zip exports, hall checklist, student/HOD views |
| Registration | `test_registration.py` | validation, idempotency, audit |
| Timetable | `test_timetable*.py` | rules, solver, OCR path, publish, postponement |
| Seating | `test_seating*.py`, property tests (Hypothesis) | no same-course neighbours, block continuity, last resort, report |
| Duty engine | `test_duty.py` | counts, eligibility, seniority, fairness, leave, staleness |
| Notifications | `test_notifications.py` (18) | reminder times in local time; two reminders per exam and duty; **time travel**: nothing before 18:00 the day before, evening and 2-hour reminders fire from the worker task with no request, content has course/time/block/room/building and duty type/location; no re-send on a second run; retry re-sends only failed channels; one worker claims a message; dead letter after max attempts and admin retry; permanent error; batch limit; stuck messages released; postponement cancels old and creates new reminders; **swapped duty reminders reach only the new holder** and stay that way after a reconcile; handed-over duty cancelled at send time; roster clear cancels duty reminders; user view hides future reminders, mark read; admin log and dispatch RBAC; email allowlist and stable Message-ID; web push payload, 410 cleanup, disabled config; unknown provider |
| Formal orders | `test_orders.py` (17) | one supervision order per faculty with duties, every duty's date, weekday, session and times in the PDF; regenerating with no change creates nothing; only changed people get revisions; QP setting and valuation from assignments (design paper 4 h, scripts split); **replacing a template changes the PDF with no code change**, reset restores it; base template affects every type; preview saves nothing; sandbox escapes, syntax errors, unknown placeholders and empty uploads rejected; no file or URL is read; issue notifies once; admin download is not "viewed", faculty download is; other faculty cannot download; withdrawn order announced; one generation at a time; RBAC |
| Duty exchange | `test_exchange.py` (11) | full flow with roster update and reminder move; DCS-only eligibility; busy and leave refusal; one open request (API and DB constraint); RBAC; Principal-only approval; peer reject, withdraw and invalid transitions; re-validation at approval; double approval; roster clear closes requests; past duties refused |

## Frontend coverage
Each screen has a component test with mocked API responses (see the test file next to each feature). Login (portal choice, redirect, locked state), dashboard (next action, remind), rules (toggle, parameter save, sign-off), schedule grid (keyboard move), staff and student portals, exchange (eligible peers, request, accept, Principal approve/reject).

## Live checks (not automated in CI)
- Full cycle on a running API (SQLite): every step DONE, all reports download. Repeatable with the scripts described in ASSUMPTIONS.md (not committed).
- Exchange approval over HTTP as faculty → peer → Principal, roster and notifications verified.

## Not covered yet
Browser / visual regression, real push delivery to a browser and real SMTP delivery (covered with fakes), a load test on the production topology (see DEPLOYMENT.md for the single-core baseline).

## Coverage report (Phase 9)
Measured with `pytest --cov=app` on the full suite (287 tests, SQLite, about 11 minutes):

| Area | Lines covered | Coverage |
|---|---|---|
| Engine 1: timetable (solver, rules, OCR, service) | 895 / 954 | 94% |
| Engine 2: seating | 858 / 912 | 94% |
| Engine 3: duty | 573 / 589 | 97% |
| Duty exchange | 272 / 291 | 93% |
| Notifications | 443 / 498 | 89% |
| Formal orders | 447 / 496 | 90% |
| Reports | 308 / 333 | 92% |
| Registration | 295 / 315 | 94% |
| Auth and RBAC | 172 / 178 | 97% |
| PDF and HTML subset | 560 / 600 | 93% |
| Rate limit, metrics, route table | 115 / 120 | 96% |
| **Whole application** | 6,430 statements, 420 missed | **93%** |

The spec asks for at least 80% on the engines: all three are above 90%. Lowest individual files and why they are low:
`app/interfaces/__init__.py` (0%: protocol definitions only, no runnable code), `app/core/db.py` (53%: connection
set-up paths for PostgreSQL that SQLite tests do not take), `app/modules/registration/tasks.py` (60%: the background
path for large uploads, exercised in production by the worker), `notifications/providers.py` (84%: real SMTP and
Web Push failure branches tested with fakes only).

Reproduce: `cd backend && pytest --cov=app --cov-report=term`.

## Docs consistency check
`python scripts/check_docs.py` (from the repository root; also runs in CI) fails when a required document or module
README is missing, an `.env.example` key is not a setting (or a setting is missing from it), a rule key is not in
RULES.md, a migration is not in DATABASE.md, or an API route is not in API.md. Run it after adding a route, setting,
rule or migration.
