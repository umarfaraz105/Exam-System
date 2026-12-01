# ADR 0015: Scope Model and Cycle Registry

**Status:** Accepted  
**Date:** 2026-11-18  
**Phase:** 11A Foundation

## Context

Phases 0-10D schedule exams for an entire academic year without distinguishing between odd-semester and even-semester cycles. A "cycle" was implicit: one academic year = one cycle. This works for a university running all semesters' exams together, but KLE Tech runs **separate ESA cycles per term** (odd term: semesters 1, 3, 5, 7; even term: semesters 2, 4, 6, 8), each with its own date window, registration, timetable, seating, and duty roster.

The current model cannot:
1. Publish a timetable for semester 3 (odd term) without affecting semester 4 (even term) data from a separate cycle
2. Maintain separate seating plans or duty rosters per term
3. Represent which semesters' exams a published plan covers
4. Prevent room double-booking across different cycles running in overlapping date windows
5. Track the lifecycle of each cycle (open, closed, archived) independently

## Decision

### 1. Scope as the scheduling unit

Introduce **scope** as the second component of the scheduling key: `(institution, academic_year, scope)`.

- **Scope values**: Semester number as a string: `"1"`, `"2"`, `"3"`, `"4"`, `"5"`, `"6"`, `"7"`, `"8"` for single-semester schedules; empty string `""` for legacy whole-year behavior.
- **Legacy compatibility**: Existing data with `scope = ""` represents "all semesters" and is treated as a whole-year cycle. New operations default to `scope = ""` when no scope is specified, maintaining backward compatibility with existing code paths that don't yet pass a scope parameter.
- **No assessment field**: ESA scope is the semester number only. ISA is out of scope; no `isa_no` or assessment-type column is added.

### 2. Cycle abstraction

Add `Cycle(year: str, scope: str = "")` dataclass in `app/core/cycle.py` to encapsulate the scheduling key. Old callers use `Cycle(year, "")` and continue to see whole-year behavior. New cycle-aware code passes explicit scopes.

```python
@dataclass(frozen=True)
class Cycle:
    year: str
    scope: str = ""
    
    def label(self) -> str:
        """Human-readable label: 'ESA · Odd term · 2026-27' or '2025-26' for legacy"""
        # Implementation in Phase 11A
```

### 3. Schema changes (migration 0012)

Add `scope` column (NOT NULL, default `""`) to:
- `exam`
- `timetable_draft`
- `seating_plan`
- `duty_plan`
- `exam_order`
- `workflow_step`: unique constraint becomes `(institution_id, academic_year, scope, step)`
- `order_assignment`: unique constraint becomes `(institution_id, academic_year, scope, order_type, course_code, faculty_id)`

Migration back-fills all existing rows with `scope = ""` before adding NOT NULL constraint.

Add indexes on `(academic_year, scope)` where queries filter by both.

### 4. Exam cycle registry

New table `exam_cycle`:

```sql
exam_cycle (
  id SERIAL PRIMARY KEY,
  institution_id INT NOT NULL REFERENCES institution(id),
  academic_year VARCHAR NOT NULL,
  term VARCHAR NOT NULL CHECK (term IN ('ODD', 'EVEN')),
  status VARCHAR NOT NULL CHECK (status IN ('OPEN', 'CLOSED', 'ARCHIVED')),
  created_by INT REFERENCES user_account(id),
  created_at TIMESTAMP NOT NULL,
  closed_at TIMESTAMP,
  note TEXT,
  UNIQUE (institution_id, academic_year, term)
)
```

- **Term encoding**: `ODD` = semesters 1,3,5,7; `EVEN` = semesters 2,4,6,8. Stored separately from the scope string for query clarity.
- **Status lifecycle**: OPEN (active, data entry allowed) → CLOSED (read-only, no new publishes) → ARCHIVED (historical, hidden from default lists).
- **Access control**: Create/close/archive/delete restricted to Exam Section admin. Principal has a separate view-only monitor screen.
- **Deletion rule**: Delete only if no published data exists (no published timetable, confirmed seating plan, or published duty roster for that cycle's scope). Enforced in the service layer.

Migration 0012 back-fills cycles from existing published exams: if any exam exists for year X, create OPEN cycles for ODD and EVEN terms.

### 5. Rule namespace migration

Rename all `exam.*` rule keys to `esa.*`:
- `exam.max_papers_per_day` → `esa.max_papers_per_day`
- `exam.min_gap_days` → `esa.min_gap_days`
- `exam.credits_short_max` → `esa.credits_short_max`
- (and 10 more, full list in migration 0012)

**Fallback behavior**: The rules store reads `esa.*` first; if not found, falls back to `exam.*` for one version, logs a deprecation warning, and returns the old value. This allows a zero-downtime deploy: old code reads `exam.*`, new code writes `esa.*`, and during the transition both work.

### 6. Room ledger

Add `RoomLedger` service (`app/modules/seating/ledger.py`) to track room claims by confirmed seating plans:

```python
class RoomLedger:
    def claim(session: Session, plan_id: int, rooms: list[RoomClaim]) -> None:
        """Record room usage by a confirmed plan (date, shift, room_id, block_count)"""
    
    def release(session: Session, plan_id: int) -> None:
        """Remove claims when a plan is superseded or deleted"""
    
    def available_rooms(session: Session, date: date, shift: Shift, 
                       institution_id: int) -> list[Room]:
        """Rooms not claimed by any confirmed plan in this (date, shift)"""
    
    def conflicts(session: Session, date: date, shift: Shift, 
                  rooms: list[int]) -> list[Conflict]:
        """Return plans that already claim these rooms in this slot"""
```

Implementation: query `block` table joined with `seating_plan` where `status = CONFIRMED` and `stale = false`. No new table; the ledger is a read model over existing blocks.

Used by:
- Seating plan generation: only offer available rooms per session
- Seating confirmation: refuse if any room is already claimed in the same (date, shift) by a different plan
- Admin Rooms screen: show per-session availability including ledger conflicts

### 7. Scope-aware operations

**Timetable publish**: Replaces only `exam` rows with matching `(institution_id, academic_year, scope)`. Exams from other scopes are untouched.

**Seating confirm**: Creates blocks only for the plan's scope. Rooms claimed in one scope's (date, shift) are unavailable to other scopes in the same slot (enforced by ledger).

**Duty publish**: Replaces `duty_assignment` rows with matching `(institution_id, academic_year, scope)` from `duty_plan.summary['signature']`. Other scopes' duties are untouched.

**Orders batch/withdraw**: Affects only orders with matching scope.

**Regression test**: Publishing semester 3 leaves semester 5 data unchanged (explicit test in `test_scope_isolation.py`).

## Consequences

### Positive

1. **Separate cycles**: Odd and even terms are truly independent. Publishing one does not affect the other.
2. **Room safety**: The ledger prevents accidental double-booking of a hall when two plans use the same date window.
3. **Clear lifecycle**: Each cycle has explicit open/closed/archived states with audit trail.
4. **Incremental migration**: `scope = ""` preserves existing whole-year behavior, allowing gradual adoption.
5. **Query simplicity**: Adding `scope` to existing queries is a one-line change; most services already filter by academic_year.

### Negative

1. **Schema breadth**: Eight tables gain a new column. Migration 0012 is the largest yet.
2. **Unique constraint shifts**: Composite keys widen. Application code relying on old uniqueness must be reviewed.
3. **Back-fill risk**: If existing data has unexpected duplicates when grouped by the new key, migration 0012 will fail. Requires pre-migration data audit.
4. **Ledger performance**: Room availability queries scan the `block` table. Needs an index on `(exam_date, shift)` (added in migration 0012).

### Risks Mitigated

- **Test coverage**: Snapshot tests run before any engine edit. A byte-level diff catches unintended changes.
- **Migration reversibility**: `downgrade()` removes scope columns and restores old constraints. Verified up/down/up on SQLite; PostgreSQL check if environment available.
- **Cycle deletion safety**: Service-layer check prevents deleting a cycle with published data. Covered by `test_cycle_permissions.py`.

## Alternatives Considered

### 1. Term column instead of scope

Add `term ENUM('ODD', 'EVEN')` instead of a string scope.

**Rejected**: Less flexible. If the university later wants to schedule semesters independently (e.g., semester 3 and 5 in different windows), term doesn't support it. Scope as a string allows single-semester values ("3") or grouped values ("3,5") without schema change.

### 2. Separate tables per scope

Keep one `exam` table per term (`exam_odd`, `exam_even`).

**Rejected**: Doubles the table count, complicates queries that need cross-scope views (e.g., a student's full year of exams), and makes adding new scopes a DDL operation.

### 3. JSON scope array

Store `scope` as JSON array `["3", "5"]`.

**Rejected**: Harder to query (need JSON operators), harder to index, and the data model doesn't need multi-scope publish yet. If that requirement emerges, the string can become comma-separated and parsed at the service layer without schema change.

## Notes

- **Label wording**: Confirmed as "ESA · Odd term · 2026-27" in the intake (Q-LABEL).
- **Principal access**: View-only monitor screen for cycles; retains duty swap approval (Q-PRINCIPAL).
- **Back-fill**: Empty string for legacy data (Q-BACKFILL).
- **Next assumptions**: #72 (scope values and semantics) confirmed in intake.

## References

- Roadmap Phase 11A specification
- DATABASE.md (updated with exam_cycle table)
- RULES.md (esa.* namespace)
