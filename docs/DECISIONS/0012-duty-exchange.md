# ADR 0012: Duty exchange as a guarded state machine with an atomic roster update

## Context
Phase 6 lets a faculty member hand a published duty to a colleague. Approval must update the master roster with no manual step, must never leave a half-applied change, and must not give one duty to two people or let two requests race for the same duty.

## Decision
- Explicit states PENDING_PEER → PEER_APPROVED → APPROVED, with REJECTED reachable from the open states. Each transition is a compare-and-set on the status column (`UPDATE … WHERE status = expected`), so a double click or two requests cannot both succeed.
- "At most one open request per duty" is a database guarantee: `duty_exchange.open_key` = `duty:<id>` while open and NULL once decided, with a UNIQUE constraint. The API checks first for a friendly message; the constraint holds even if two writers pass the check together.
- Eligibility is re-validated at request, at peer acceptance and at Principal approval, using the same functions as the duty engine (`eligible`, leave, per-session count). Data can change between steps; the final check decides.
- Approval runs in one transaction: duty row moved (conditional on the requester still holding it), status set, published plan JSON patched (roster grid, session rosters, workload summary), pending reminders moved, notifications and audit written. Any failure rolls the whole transaction back.
- Only a Principal (`is_principal`) approves. The Exam Section admin sees the dashboard read-only.
- Clearing or replacing a published roster closes its open requests and keeps history (duty_id set to NULL, snapshot columns kept).

## Alternatives considered
- **Recompute the roster from scratch on approval.** Rejected: it would move unrelated duties and break the approved, published roster.
- **Store the exchange only as a log and derive the roster from it.** Rejected: the roster is what printed reports and screens read; keeping one source (the duty row) is simpler to audit.
- **Pessimistic locking only (`SELECT … FOR UPDATE`).** Kept as an extra on PostgreSQL, but the compare-and-set updates also protect SQLite and any database without row locks.

## Consequences
- Downgrade of migration 0009 deletes exchanges whose duty was cleared, since they can no longer be linked back.
- Reminder reassignment depends on Phase 7 creating `DUTY_REMINDER` rows with a `duty_id` payload; until then the move affects only the (empty) queue.
- Plan JSON patching is a second source of truth for the grid; a clear-and-regenerate path remains the safe fallback, and the signature check makes stale plans visible.
