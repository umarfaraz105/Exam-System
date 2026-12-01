"""Phase 12B: semester-wise ESA timetable rules (pure, no app imports).

Terms: semester parity decides the term. Odd semesters form the ODD term, even
semesters the EVEN term. A cycle is (year, term) and each semester is published
separately, so publishing one semester never touches another.

Stage 1 places REGULAR registrations. Stage 2 places BACKLOG and REPEAT
registrations into free slots without moving any regular paper. A backlog
paper that cannot fit is reported with a reason and the nearest free date.

Hard rule ``esa.regular_backlog_overlap``: no student may have a regular paper
and a backlog paper on the same date within one term.

Course aliases: an old code is read as its new code for academic years from
``effective_from_year`` onward. Aliases are data; no code is created automatically.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

ODD = "ODD"
EVEN = "EVEN"
REGULAR = "REGULAR"
BACKLOG_TYPES = frozenset({"BACKLOG", "REPEAT"})


def term_of(semester: int) -> str:
    if semester < 1:
        raise ValueError(f"semester must be >= 1, got {semester}")
    return ODD if semester % 2 == 1 else EVEN


@dataclass(frozen=True)
class Reg:
    usn: str
    course_code: str
    semester: int
    reg_type: str = REGULAR


@dataclass(frozen=True)
class Alias:
    old_code: str
    new_code: str
    effective_from_year: int  # academic year start, e.g. 2025 for "2025-26"


def canonical_code(code: str, year: int, aliases: Iterable[Alias]) -> str:
    """Return the code this course is known by in ``year``. Follows chains, stops on a loop."""
    table = [a for a in aliases if year >= a.effective_from_year]
    cur = code
    seen = {cur}
    while True:
        hit = next((a for a in table if a.old_code == cur), None)
        if hit is None or hit.new_code in seen:
            return cur
        cur = hit.new_code
        seen.add(cur)


def check_aliases(aliases: Iterable[Alias]) -> list[str]:
    """Problems that would make alias resolution ambiguous. Empty list means valid."""
    errs: list[str] = []
    items = list(aliases)
    for a in items:
        if a.old_code == a.new_code:
            errs.append(f"{a.old_code}: alias points to itself")
    by_old: dict[tuple[str, int], set[str]] = defaultdict(set)
    for a in items:
        by_old[(a.old_code, a.effective_from_year)].add(a.new_code)
    for (old, year), news in by_old.items():
        if len(news) > 1:
            errs.append(f"{old} from {year}: maps to several codes {sorted(news)}")
    # loops across the whole table
    for a in items:
        if a.old_code == a.new_code:
            continue  # already reported as a self-alias
        year = a.effective_from_year
        cur, steps = a.old_code, 0
        while steps <= len(items):
            nxt = next(
                (b for b in items if b.old_code == cur and year >= b.effective_from_year), None
            )
            if nxt is None:
                break
            cur = nxt.new_code
            steps += 1
        else:
            errs.append(f"{a.old_code}: alias chain loops")
            break
    return sorted(set(errs))


def split_for_term(
    regs: Iterable[Reg], term: str
) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """(regular, backlog) enrolment for one term: course_code -> set of usn."""
    regular: dict[str, set[str]] = defaultdict(set)
    backlog: dict[str, set[str]] = defaultdict(set)
    for r in regs:
        if term_of(r.semester) != term:
            continue
        bucket = backlog if r.reg_type in BACKLOG_TYPES else regular
        bucket[r.course_code].add(r.usn)
    return dict(regular), dict(backlog)


@dataclass(frozen=True)
class Overlap:
    usn: str
    on: date
    regular_code: str
    backlog_code: str


def overlaps(
    regular_assign: dict[str, date],
    regular_enrol: dict[str, set[str]],
    backlog_assign: dict[str, date],
    backlog_enrol: dict[str, set[str]],
) -> list[Overlap]:
    """Every student with a regular and a backlog paper on the same date. Empty means the rule holds."""
    busy: dict[tuple[str, date], str] = {}
    for code, d in regular_assign.items():
        for usn in regular_enrol.get(code, ()):
            busy.setdefault((usn, d), code)
    out: list[Overlap] = []
    for code, d in backlog_assign.items():
        for usn in sorted(backlog_enrol.get(code, ())):
            hit = busy.get((usn, d))
            if hit is not None:
                out.append(Overlap(usn, d, hit, code))
    return sorted(out, key=lambda o: (o.on, o.usn, o.backlog_code))


Slot = tuple[date, str]  # (exam date, shift value)


@dataclass(frozen=True)
class Unfit:
    course_code: str
    reason: str
    nearest_free: Slot | None


@dataclass
class BacklogResult:
    assign: dict[str, Slot] = field(default_factory=dict)
    unfit: list[Unfit] = field(default_factory=list)


def place_backlog(
    regular_assign: dict[str, Slot],
    regular_enrol: dict[str, set[str]],
    backlog_enrol: dict[str, set[str]],
    slots: list[Slot],
    capacity: int,
) -> BacklogResult:
    """Stage 2. Regular papers are fixed. Each backlog course takes the first slot (in the given
    order) where none of its students has another paper that day and the slot stays within capacity.
    Students are never double-booked across backlog papers either. Courses are placed largest first,
    then by code, so the output is deterministic.

    capacity is per slot, the same quantity the solver uses. nearest_free is the first slot with no
    student clash (ignoring capacity), or None when every slot clashes."""
    load: Counter[Slot] = Counter()
    busy: dict[str, set[date]] = defaultdict(set)
    for code, slot in regular_assign.items():
        studs = regular_enrol.get(code, set())
        load[slot] += len(studs)
        for usn in studs:
            busy[usn].add(slot[0])

    result = BacklogResult()
    order = sorted(backlog_enrol, key=lambda c: (-len(backlog_enrol[c]), c))
    for code in order:
        studs = backlog_enrol[code]
        if not studs:
            continue
        clash_free = [s for s in slots if not any(s[0] in busy[u] for u in studs)]
        fits = [s for s in clash_free if load[s] + len(studs) <= capacity]
        if fits:
            slot = fits[0]
            result.assign[code] = slot
            load[slot] += len(studs)
            for u in studs:
                busy[u].add(slot[0])
            continue
        if not slots:
            reason = "no allowed dates in the window"
        elif not clash_free:
            reason = "a student has another paper on every allowed date"
        else:
            reason = "every student-free slot is at capacity"
        result.unfit.append(Unfit(code, reason, clash_free[0] if clash_free else None))
    return result


# ---------- CSV formats (Phase 12B) ----------

ALIAS_CSV_COLUMNS = ("old_code", "new_code", "effective_from_year")
ALIAS_CSV_TEMPLATE = ",".join(ALIAS_CSV_COLUMNS) + "\nCS201,CS2201,2026\n"
TIMETABLE_CSV_COLUMNS = ("course_code", "date", "shift")
TIMETABLE_CSV_TEMPLATE = (
    ",".join(TIMETABLE_CSV_COLUMNS) + "\nCS301,2026-12-02,MORNING\nCS201,2026-12-03,AFTERNOON\n"
)


def parse_alias_csv(data: bytes) -> tuple[list[Alias], list[str]]:
    """Parse an alias CSV. Returns (aliases, errors). Any error means the whole file is rejected."""
    import csv
    import io

    text = data.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    fields = {(f or "").strip().lower() for f in (reader.fieldnames or [])}
    if not set(ALIAS_CSV_COLUMNS) <= fields:
        return [], [f"CSV needs columns: {','.join(ALIAS_CSV_COLUMNS)}"]
    out: list[Alias] = []
    errs: list[str] = []
    for line_no, raw in enumerate(reader, start=2):
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        old, new = r.get("old_code", "").upper(), r.get("new_code", "").upper()
        if not old or not new:
            errs.append(f"row {line_no}: old_code and new_code are required")
            continue
        try:
            year = int(r.get("effective_from_year", ""))
        except ValueError:
            errs.append(f"row {line_no}: effective_from_year must be a year such as 2026")
            continue
        if not 2000 <= year <= 2100:
            errs.append(f"row {line_no}: effective_from_year {year} is out of range")
            continue
        out.append(Alias(old, new, year))
    if not errs:
        errs.extend(check_aliases(out))
    return out, errs


def formerly_codes(code: str, year: int, aliases: Iterable[Alias]) -> list[str]:
    """Old codes that resolve to ``code`` in ``year`` (reverse of canonical_code, follows chains).
    Used for the "formerly CS201" display. Sorted; never includes ``code`` itself."""
    table = [a for a in aliases if year >= a.effective_from_year]
    found: set[str] = set()
    frontier = {code}
    while frontier:
        nxt: set[str] = set()
        for a in table:
            if a.new_code in frontier and a.old_code != code and a.old_code not in found:
                found.add(a.old_code)
                nxt.add(a.old_code)
        frontier = nxt
    return sorted(found)
