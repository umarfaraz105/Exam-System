"""Seating engine (Engine 2): pure functions, no database.

ALGORITHM ("two-lane checkerboard stream")
-------------------------------------------
Every room grid is coloured like a chessboard: lane 0 = cells with (row+col) even, lane 1 = odd.
Orthogonal neighbours (left/right/front/behind) therefore always belong to DIFFERENT lanes.
Each lane streams ONE course at a time, cell by cell, block after block. A course stays in its lane until all of
its students are seated, then the lane picks the next course (never the course the other lane is running).

  * HARD  alternate seating: two orthogonal neighbours sit in different lanes, and the two lanes never run the same
          course at the same moment => no two students of the same course are side-by-side or in front/behind.
  * HARD  block completion: a course is never interrupted; it fills consecutive cells/blocks until done, then the lane
          moves on. So each course occupies a contiguous range of blocks, and blocks are used in order without gaps.
  * SOFT  same-branch neighbours are minimised (never forbidden): (1) when a lane needs a new course it scores the
          candidates  size_share - weight * branch_overlap(candidate, other lane's course); (2) a swap pass exchanges
          two students of the SAME course inside a block when that removes a same-branch adjacency. Swapping inside
          one course cannot touch the hard rules. `weight` and the on/off switch are admin settings.
  * Empty seats are never filled by breaking the hard rule silently. If only ONE course is left, the other lane has no
    partner and its cells stay empty (reported as `no_partner`). Only when the admin enables "same-course adjacency as
    last resort" AND the session does not fit otherwise, the engine re-runs with both lanes allowed to stream the same
    course; every resulting same-course adjacency is listed (`same_course`) so it can be flagged and audited.

Per block the engine accounts for every seat: seated + no_partner + tail (unused end of the last block) + unusable
(rooms with a usable-capacity override) = rows x cols.

Complexity: O(N + B*R*C) time for N students over B blocks of R x C seats (each seat visited once; the swap pass is
O(conflicts x course cells) per block, at most R*C*R*C/2 and tiny in practice); O(N) memory. Course picking is
O(C) per switch, at most C switches per session.
"""

from dataclasses import dataclass, field
from typing import Any

MAX_SYNTHETIC_BLOCKS = 20000  # safety valve when estimating how many extra rooms would be needed


@dataclass(frozen=True)
class RoomSpec:
    room_id: int
    label: str  # e.g. "EC / E101" (building / room)
    rows: int
    cols: int
    usable: int | None = None  # usable seats (broken benches / reserved); None = rows x cols

    @property
    def cells(self) -> int:
        full = max(0, self.rows) * max(0, self.cols)
        return full if self.usable is None else max(0, min(self.usable, full))


@dataclass
class CourseGroup:
    code: str
    department: str
    students: list[str]
    branch_of: dict[str, str] = field(
        default_factory=dict
    )  # usn -> branch (optional, for the soft rule)


@dataclass(frozen=True)
class EngineOptions:
    minimize_branch: bool = True  # SOFT rule on/off
    branch_weight: float = 1.0  # SOFT rule penalty weight (0 = ignore)
    last_resort: bool = (
        False  # allow same-course adjacency only when the session otherwise does not fit
    )
    swap_passes: int = 2


@dataclass
class BlockPlan:
    block_no: int
    room: RoomSpec
    seats: list[tuple[str, str, int, int]] = field(
        default_factory=list
    )  # (usn, course, row, col) 1-based
    synthetic: bool = False  # True when no real room is left (estimation only)
    empty: dict[str, int] = field(default_factory=dict)  # no_partner / tail / unusable


@dataclass
class SessionResult:
    ok: bool
    blocks: list[BlockPlan]
    needed_blocks: int
    available_blocks: int
    explanation: str = ""
    stats: dict[str, float] = field(default_factory=dict)
    same_branch: list[dict[str, Any]] = field(default_factory=list)
    same_course: list[dict[str, Any]] = field(
        default_factory=list
    )  # only non-empty in last-resort mode
    empty_by_block: list[dict[str, Any]] = field(default_factory=list)
    relaxed: bool = False  # True when the last-resort mode produced this result


def lane_cells(
    rows: int, cols: int, usable: int | None = None
) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """(lane0, lane1) usable cells, 1-based (row, col), row-major. (r+c) even -> lane 0.

    With a usable-capacity override only the first `usable` cells in row-major order are usable
    (the back of the room is blocked first).
    """
    limit = rows * cols if usable is None else max(0, min(usable, rows * cols))
    l0: list[tuple[int, int]] = []
    l1: list[tuple[int, int]] = []
    n = 0
    for r in range(1, rows + 1):
        for c in range(1, cols + 1):
            if n >= limit:
                return l0, l1
            (l0 if (r + c) % 2 == 0 else l1).append((r, c))
            n += 1
    return l0, l1


class _Course:
    """A course being streamed (shared by both lanes only in last-resort mode)."""

    def __init__(self, g: CourseGroup) -> None:
        self.g = g
        self.pos = 0


def _branch_dist(g: CourseGroup, cache: dict[str, dict[str, float]]) -> dict[str, float]:
    d = cache.get(g.code)
    if d is None:
        counts: dict[str, int] = {}
        for u in g.students:
            b = g.branch_of.get(u) or g.department
            counts[b] = counts.get(b, 0) + 1
        n = max(1, len(g.students))
        d = {b: c / n for b, c in counts.items()}
        cache[g.code] = d
    return d


def _overlap(a: dict[str, float], b: dict[str, float]) -> float:
    """Probability that a random student of A and a random student of B share a branch."""
    return sum(p * b.get(k, 0.0) for k, p in a.items())


def _adjacent_pairs(
    block: BlockPlan,
) -> list[tuple[tuple[str, str, int, int], tuple[str, str, int, int]]]:
    grid = {(r, c): (u, co, r, c) for (u, co, r, c) in block.seats}
    out = []
    for (r, c), a in grid.items():
        for nb in ((r, c + 1), (r + 1, c)):
            b = grid.get(nb)
            if b is not None:
                out.append((a, b))
    return out


def _minimise_branch(block: BlockPlan, branch_of: dict[str, str], passes: int) -> None:
    """Swap two students of the SAME course inside the block when that removes same-branch adjacencies."""
    usn_at = {(r, c): u for (u, _co, r, c) in block.seats}
    course_at = {(r, c): co for (_u, co, r, c) in block.seats}
    cells = list(usn_at)

    def conflicts(cell: tuple[int, int]) -> int:
        b = branch_of.get(usn_at[cell], "")
        if not b:
            return 0
        r, c = cell
        return sum(
            1
            for nb in ((r, c - 1), (r, c + 1), (r - 1, c), (r + 1, c))
            if nb in usn_at and branch_of.get(usn_at[nb], "") == b
        )

    for _ in range(max(0, passes)):
        improved = False
        for a in cells:
            if conflicts(a) == 0:
                continue
            for b in cells:
                if b == a or course_at[b] != course_at[a]:
                    continue
                if abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1:
                    continue  # adjacent same-course cells (last-resort mode): skip, deltas would double count
                if branch_of.get(usn_at[a], "") == branch_of.get(usn_at[b], ""):
                    continue
                before = conflicts(a) + conflicts(b)
                usn_at[a], usn_at[b] = usn_at[b], usn_at[a]
                if conflicts(a) + conflicts(b) < before:
                    improved = True
                    break
                usn_at[a], usn_at[b] = usn_at[b], usn_at[a]
        if not improved:
            break
    block.seats = [(usn_at[(r, c)], co, r, c) for (_u, co, r, c) in block.seats]


def _run(
    groups: list[CourseGroup], usable: list[RoomSpec], opts: EngineOptions, relaxed: bool
) -> tuple[list[BlockPlan], int, int]:
    """One pass. Returns (blocks, seated, total)."""
    remaining = sorted((g for g in groups if g.students), key=lambda g: (-len(g.students), g.code))
    total = sum(len(g.students) for g in remaining)
    cache: dict[str, dict[str, float]] = {}
    lanes: list[_Course | None] = [None, None]
    blocks: list[BlockPlan] = []
    seated = 0
    use_branch = opts.minimize_branch and opts.branch_weight > 0

    def pick(other: CourseGroup | None) -> CourseGroup | None:
        pool = [g for g in remaining if g is not other]
        if not pool:
            return None
        if other is None or not use_branch:
            chosen = pool[0]  # largest first
        else:
            top = len(pool[0].students)
            od = _branch_dist(other, cache)
            chosen = max(
                pool,
                key=lambda g: (
                    len(g.students) / top
                    - opts.branch_weight * _overlap(_branch_dist(g, cache), od),
                    -pool.index(g),
                ),
            )
        remaining.remove(chosen)
        return chosen

    counters = {"no_partner": 0, "tail": 0}

    def fill_lane(idx: int, cells: list[tuple[int, int]], block: BlockPlan) -> None:
        nonlocal seated
        for r, c in cells:
            cur = lanes[idx]
            if cur is None:
                other = lanes[1 - idx]
                nxt = pick(other.g if other else None)
                if nxt is not None:
                    cur = lanes[idx] = _Course(nxt)
                elif relaxed and other is not None:
                    cur = lanes[idx] = (
                        other  # LAST RESORT: both lanes stream the same course (flagged in report)
                    )
                else:
                    counters["tail" if seated >= total else "no_partner"] += 1
                    continue
            block.seats.append((cur.g.students[cur.pos], cur.g.code, r, c))
            cur.pos += 1
            seated += 1
            if cur.pos >= len(cur.g.students):
                for i in (0, 1):
                    if lanes[i] is cur:
                        lanes[i] = None

    block_no = 0
    last: RoomSpec | None = None
    while seated < total:
        block_no += 1
        if block_no > MAX_SYNTHETIC_BLOCKS:
            break
        synthetic = block_no > len(usable)
        if not synthetic:
            last = room = usable[block_no - 1]
        else:
            room = last or RoomSpec(0, "synthetic", 6, 8)
        block = BlockPlan(block_no, room, synthetic=synthetic)
        l0, l1 = lane_cells(room.rows, room.cols, room.usable)
        counters["no_partner"] = counters["tail"] = 0
        fill_lane(0, l0, block)
        fill_lane(1, l1, block)
        block.empty = {
            "no_partner": counters["no_partner"],
            "tail": counters["tail"],
            "unusable": room.rows * room.cols - len(l0) - len(l1),
        }
        blocks.append(block)

    branch_of: dict[str, str] = {}
    for g in groups:
        branch_of.update(g.branch_of)
    if use_branch and branch_of and opts.swap_passes > 0:
        for b in blocks:
            if not b.synthetic:
                _minimise_branch(b, branch_of, opts.swap_passes)
    return blocks, seated, total


def seat_session(
    groups: list[CourseGroup],
    rooms: list[RoomSpec],
    max_blocks: int = 200,
    options: EngineOptions | None = None,
) -> SessionResult:
    """Seat every student of every course in one exam session (same date + shift).

    rooms are used in the given order (consecutive rooms). Returns ok=False with an explanation when the real rooms
    (capped at max_blocks) are not enough; blocks then still lists the full estimated plan (synthetic blocks
    flagged) so the shortage can be quantified.
    """
    opts = options or EngineOptions()
    usable = [r for r in rooms if r.cells > 0][:max_blocks]
    total = sum(len(g.students) for g in groups if g.students)
    if total == 0:
        return SessionResult(True, [], 0, len(usable), stats={"students": 0.0})

    blocks, seated, _ = _run(groups, usable, opts, relaxed=False)
    ok = not any(b.synthetic for b in blocks) and seated == total
    relaxed = False
    note = ""
    if not ok and opts.last_resort:
        rblocks, rseated, _ = _run(groups, usable, opts, relaxed=True)
        if not any(b.synthetic for b in rblocks) and rseated == total:
            blocks, ok, relaxed = rblocks, True, True
        else:
            note = (
                f"Even with same-course adjacency as a last resort, {len(rblocks)} block(s) would be needed "
                f"for {len(usable)} available."
            )
    return _result(groups, rooms, usable, blocks, total, ok, relaxed, max_blocks, note)


def _result(
    groups: list[CourseGroup],
    all_rooms: list[RoomSpec],
    usable: list[RoomSpec],
    blocks: list[BlockPlan],
    total: int,
    ok: bool,
    relaxed: bool,
    max_blocks: int,
    note: str,
) -> SessionResult:
    branch_of: dict[str, str] = {}
    for g in groups:
        branch_of.update(g.branch_of)
    same_branch: list[dict[str, Any]] = []
    same_course: list[dict[str, Any]] = []
    empties: list[dict[str, Any]] = []
    for b in blocks:
        if b.synthetic:
            continue
        for a, c in _adjacent_pairs(b):
            if a[1] == c[1]:
                same_course.append(
                    {
                        "block_no": b.block_no,
                        "course": a[1],
                        "a": [a[2], a[3], a[0]],
                        "b": [c[2], c[3], c[0]],
                    }
                )
            ba, bc = branch_of.get(a[0], ""), branch_of.get(c[0], "")
            if ba and ba == bc:
                same_branch.append(
                    {
                        "block_no": b.block_no,
                        "branch": ba,
                        "a": [a[2], a[3], a[0], a[1]],
                        "b": [c[2], c[3], c[0], c[1]],
                    }
                )
        e = b.empty
        empties.append(
            {
                "block_no": b.block_no,
                "rows": b.room.rows,
                "cols": b.room.cols,
                "usable": b.room.rows * b.room.cols - e["unusable"],
                "seated": len(b.seats),
                "empty": e["no_partner"] + e["tail"] + e["unusable"],
                **e,
            }
        )
    seats_cells = sum(b.room.rows * b.room.cols for b in blocks)
    stats = {
        "students": float(total),
        "courses": float(len(groups)),
        "blocks_used": float(len(blocks)),
        "seats_in_used_blocks": float(seats_cells),
        "wasted_seats": float(sum(b.empty.get("no_partner", 0) for b in blocks)),
        "tail_seats": float(sum(b.empty.get("tail", 0) for b in blocks)),
        "unusable_seats": float(sum(b.empty.get("unusable", 0) for b in blocks)),
        "same_branch_pairs": float(len(same_branch)),
        "same_course_pairs": float(len(same_course)),
    }
    explanation = ""
    if not ok:
        explanation = explain_shortage(
            groups, usable, len(blocks), int(stats["wasted_seats"]), max_blocks, all_rooms
        )
        if note:
            explanation += " " + note
    return SessionResult(
        ok,
        blocks,
        len(blocks),
        len(usable),
        explanation,
        stats,
        same_branch,
        same_course,
        empties,
        relaxed,
    )


def explain_shortage(
    groups: list[CourseGroup],
    usable: list[RoomSpec],
    needed: int,
    wasted: int,
    max_blocks: int,
    all_rooms: list[RoomSpec],
) -> str:
    """Exact reason + concrete fix for a session that does not fit."""
    total = sum(len(g.students) for g in groups)
    sizes = ", ".join(
        f"{g.code} ({len(g.students)})" for g in sorted(groups, key=lambda g: -len(g.students))[:6]
    )
    parts = [
        f"{total} students (largest courses: {sizes}) need {needed} block(s) with alternate seating, "
        f"but only {len(usable)} room(s) are available"
        + (f" (limit {max_blocks} blocks per session)" if len(all_rooms) > max_blocks else "")
        + "."
    ]
    dims = f"{usable[-1].rows}x{usable[-1].cols}" if usable else "6x8"
    parts.append(
        f"Fix: add {needed - len(usable)} more room(s) of about {dims} seats for this session"
    )
    biggest = max(groups, key=lambda g: len(g.students)) if groups else None
    if wasted > 0:
        parts.append(
            f"{wasted} seat(s) stay empty because in the last blocks only one course is left, and its students "
            f"cannot sit next to each other; moving a smaller course into this session (or splitting {biggest.code if biggest else 'the largest course'}) "
            "lets both lanes fill"
        )
    parts.append(
        "or move one or more of these courses to another session (postponement)"
        + (
            ", or enable 'allow same-course adjacency as last resort' in the seating settings (every case is flagged in the report and the audit log)."
            if wasted > 0
            else "."
        )
    )
    return " ".join(p if p.endswith((".", ")")) else p + "," for p in parts).replace(",,", ",")


def neighbours_same_course(block: BlockPlan) -> int:
    """Count orthogonally adjacent seat pairs holding the same course (must be 0 unless last-resort mode)."""
    grid = {(r, c): course for (_u, course, r, c) in block.seats}
    n = 0
    for (r, c), course in grid.items():
        if grid.get((r, c + 1)) == course:
            n += 1
        if grid.get((r + 1, c)) == course:
            n += 1
    return n


def neighbours_same_branch(block: BlockPlan, branch_of: dict[str, str]) -> int:
    """Count orthogonally adjacent seat pairs whose students share a branch (soft metric)."""
    grid = {(r, c): branch_of.get(u, "") for (u, _co, r, c) in block.seats}
    n = 0
    for (r, c), b in grid.items():
        if b and grid.get((r, c + 1)) == b:
            n += 1
        if b and grid.get((r + 1, c)) == b:
            n += 1
    return n


def course_block_ranges(blocks: list[BlockPlan]) -> dict[str, tuple[int, int]]:
    """course -> (first block_no, last block_no) it occupies."""
    out: dict[str, list[int]] = {}
    for b in blocks:
        for course in {s[1] for s in b.seats}:
            out.setdefault(course, []).append(b.block_no)
    return {c: (min(v), max(v)) for c, v in out.items()}
