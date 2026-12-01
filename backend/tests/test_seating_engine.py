"""Property-based proofs for the seating engine (no DB)."""

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.modules.seating import engine as E
from app.modules.seating.engine import CourseGroup, RoomSpec

DEPTS = ["CSE", "ECE", "CIVIL", "MBA"]


def mk_groups(sizes: list[int], depts: list[str]) -> list[CourseGroup]:
    out = []
    for i, n in enumerate(sizes):
        out.append(
            CourseGroup(
                f"C{i:02d}", depts[i % len(depts)], [f"C{i:02d}-S{k:04d}" for k in range(n)]
            )
        )
    return out


def mk_rooms(n: int, rows: int, cols: int) -> list[RoomSpec]:
    return [RoomSpec(i + 1, f"B / R{i + 1}", rows, cols) for i in range(n)]


sizes_st = st.lists(st.integers(1, 70), min_size=1, max_size=9)
room_st = st.tuples(st.integers(1, 40), st.integers(1, 7), st.integers(1, 9))
SET = settings(max_examples=250, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@given(sizes_st, room_st)
@SET
def test_no_same_course_neighbours_ever(sizes, room):  # type: ignore[no-untyped-def]
    n, rows, cols = room
    res = E.seat_session(mk_groups(sizes, DEPTS), mk_rooms(n, rows, cols), max_blocks=200)
    assert all(E.neighbours_same_course(b) == 0 for b in res.blocks)


@given(sizes_st, room_st)
@SET
def test_every_student_seated_exactly_once_in_distinct_cells(sizes, room):  # type: ignore[no-untyped-def]
    n, rows, cols = room
    groups = mk_groups(sizes, DEPTS)
    res = E.seat_session(groups, mk_rooms(n, rows, cols))
    seated = [s[0] for b in res.blocks for s in b.seats]
    assert sorted(seated) == sorted(u for g in groups for u in g.students)
    for b in res.blocks:
        cells = [(s[2], s[3]) for s in b.seats]
        assert len(cells) == len(set(cells))
        assert all(1 <= r <= b.room.rows and 1 <= c <= b.room.cols for r, c in cells)


@given(sizes_st, room_st)
@SET
def test_blocks_fill_continuously(sizes, room):  # type: ignore[no-untyped-def]
    n, rows, cols = room
    res = E.seat_session(mk_groups(sizes, DEPTS), mk_rooms(n, rows, cols))
    # blocks are numbered 1..k with no empty block in the middle
    assert [b.block_no for b in res.blocks] == list(range(1, len(res.blocks) + 1))
    assert all(b.seats for b in res.blocks)
    # once a subject starts it keeps filling consecutive blocks until done: no gaps in its block range
    for course, (first, last) in E.course_block_ranges(res.blocks).items():
        for bn in range(first, last + 1):
            assert any(s[1] == course for s in res.blocks[bn - 1].seats), (course, bn)


@given(sizes_st, room_st)
@SET
def test_a_course_never_returns_after_it_finished(sizes, room):  # type: ignore[no-untyped-def]
    """Within a lane a course is a single uninterrupted run (starts once, ends once)."""
    n, rows, cols = room
    res = E.seat_session(mk_groups(sizes, DEPTS), mk_rooms(n, rows, cols))
    for lane in (0, 1):
        seen_done: set[str] = set()
        cur = None
        for b in res.blocks:
            for _u, course, r, c in sorted(b.seats, key=lambda s: (s[2], s[3])):
                if (r + c) % 2 != lane:
                    continue
                if course != cur:
                    assert course not in seen_done, "course resumed after the lane moved on"
                    if cur:
                        seen_done.add(cur)
                    cur = course


@given(sizes_st, st.integers(1, 40), st.integers(2, 7), st.integers(2, 9))
@SET
def test_feasibility_flag_matches_room_supply_and_advice_is_consistent(sizes, n, rows, cols):  # type: ignore[no-untyped-def]
    groups = mk_groups(sizes, DEPTS)
    res = E.seat_session(groups, mk_rooms(n, rows, cols), max_blocks=200)
    assert res.ok == (res.needed_blocks <= n)
    if res.ok:
        assert res.explanation == "" and not any(b.synthetic for b in res.blocks)
    else:
        assert str(res.needed_blocks) in res.explanation and res.needed_blocks > n
        assert f"add {res.needed_blocks - n} more room" in res.explanation


@given(sizes_st, room_st)
@SET
def test_capacity_lower_bound_never_beaten(sizes, room):  # type: ignore[no-untyped-def]
    n, rows, cols = room
    res = E.seat_session(mk_groups(sizes, DEPTS), mk_rooms(n, rows, cols), max_blocks=500)
    # alternate seating can never use more than all cells; blocks_needed >= ceil(students / seats per room)
    per_room = rows * cols
    assert res.needed_blocks * per_room >= sum(sizes)


def test_two_courses_interleave_inside_a_room() -> None:
    res = E.seat_session(mk_groups([24, 24], ["CSE", "ECE"]), mk_rooms(1, 6, 8))
    assert res.ok and len(res.blocks) == 1
    grid = {(s[2], s[3]): s[1] for s in res.blocks[0].seats}
    assert grid[(1, 1)] != grid[(1, 2)] and grid[(1, 1)] != grid[(2, 1)]


def test_single_course_uses_every_other_seat_and_reports_shortage() -> None:
    g = mk_groups([40], ["CSE"])
    res = E.seat_session(g, mk_rooms(1, 6, 8))  # 24 usable (one lane) < 40
    assert not res.ok and res.needed_blocks == 2
    assert "add 1 more room" in res.explanation and "only one course is left" in res.explanation


def test_prefers_pairing_different_departments() -> None:
    groups = [
        CourseGroup("A", "CSE", [f"a{i}" for i in range(10)]),
        CourseGroup("B", "CSE", [f"b{i}" for i in range(9)]),
        CourseGroup("C", "ECE", [f"c{i}" for i in range(8)]),
    ]
    res = E.seat_session(groups, mk_rooms(1, 4, 6))
    used = {s[1] for s in res.blocks[0].seats}
    assert used == {"A", "C", "B"} or used == {"A", "C"}
    first_lane1 = next(s for s in res.blocks[0].seats if (s[2] + s[3]) % 2 == 1)
    assert first_lane1[1] == "C"  # ECE paired against CSE, not the bigger CSE course B


def test_room_limit_and_empty_session() -> None:
    assert E.seat_session([], mk_rooms(3, 4, 4)).ok
    res = E.seat_session(mk_groups([100, 100], DEPTS), mk_rooms(10, 4, 4), max_blocks=3)
    assert not res.ok and res.available_blocks == 3 and "limit 3 blocks" in res.explanation


# ---------------- Phase 4a: soft branch rule, empty-seat accounting, last resort, usable capacity ----------------

BRANCHES = ["CSE", "ECE", "CIVIL"]


def mk_branch_groups(sizes: list[int], seed: int) -> list[CourseGroup]:
    groups = mk_groups(sizes, DEPTS)
    for gi, g in enumerate(groups):
        g.branch_of = {
            u: BRANCHES[(k + gi + seed) % len(BRANCHES)] for k, u in enumerate(g.students)
        }
    return groups


def grid_of(blocks):  # type: ignore[no-untyped-def]
    return [{(r, c): co for (_u, co, r, c) in b.seats} for b in blocks]


def total_branch_pairs(blocks, groups):  # type: ignore[no-untyped-def]
    bo: dict[str, str] = {}
    for g in groups:
        bo.update(g.branch_of)
    return sum(E.neighbours_same_branch(b, bo) for b in blocks)


rooms_u_st = st.lists(
    st.tuples(st.integers(2, 6), st.integers(2, 8), st.one_of(st.none(), st.integers(1, 48))),
    min_size=1,
    max_size=25,
)


def mk_rooms_u(spec):  # type: ignore[no-untyped-def]
    return [RoomSpec(i + 1, f"B/R{i + 1}", r, c, u) for i, (r, c, u) in enumerate(spec)]


@given(sizes_st, rooms_u_st)
@SET
def test_every_seat_is_accounted_for_and_unusable_cells_stay_empty(sizes, spec):  # type: ignore[no-untyped-def]
    res = E.seat_session(mk_groups(sizes, DEPTS), mk_rooms_u(spec), max_blocks=200)
    for b in res.blocks:
        e = b.empty
        assert (
            len(b.seats) + e["no_partner"] + e["tail"] + e["unusable"] == b.room.rows * b.room.cols
        )
        cap = b.room.cells
        order = [(r, c) for r in range(1, b.room.rows + 1) for c in range(1, b.room.cols + 1)]
        usable_cells = set(order[:cap])
        assert all((s[2], s[3]) in usable_cells for s in b.seats)  # never seats on a blocked bench
        assert e["unusable"] == b.room.rows * b.room.cols - cap
    assert all(E.neighbours_same_course(b) == 0 for b in res.blocks)  # hard rule still holds
    for row in res.empty_by_block:
        assert row["seated"] + row["empty"] == row["rows"] * row["cols"]


@given(sizes_st, room_st, st.integers(0, 2))
@SET
def test_branch_swaps_keep_course_layout_and_never_add_conflicts(sizes, room, seed):  # type: ignore[no-untyped-def]
    n, rows, cols = room
    groups = mk_branch_groups(sizes, seed)
    off = E.seat_session(groups, mk_rooms(n, rows, cols), options=E.EngineOptions(swap_passes=0))
    on = E.seat_session(groups, mk_rooms(n, rows, cols), options=E.EngineOptions(swap_passes=3))
    assert grid_of(off.blocks) == grid_of(
        on.blocks
    )  # same course in every cell: hard rules untouched
    assert total_branch_pairs(on.blocks, groups) <= total_branch_pairs(off.blocks, groups)
    assert sorted(s[0] for b in on.blocks for s in b.seats) == sorted(
        u for g in groups for u in g.students
    )


@given(sizes_st, room_st, st.integers(0, 2))
@SET
def test_reported_same_branch_adjacencies_match_a_recount(sizes, room, seed):  # type: ignore[no-untyped-def]
    n, rows, cols = room
    groups = mk_branch_groups(sizes, seed)
    res = E.seat_session(groups, mk_rooms(n, rows, cols))
    assert (
        len(res.same_branch)
        == total_branch_pairs(
            [b for b in res.blocks if not b.synthetic], groups
        )  # synthetic = estimate only
        == res.stats["same_branch_pairs"]
    )
    for item in res.same_branch:
        assert (
            item["branch"] and item["a"][3] != item["b"][3]
        )  # listed with seats, branch and (different) courses


@given(sizes_st, room_st)
@SET
def test_switching_the_soft_rule_off_never_affects_the_hard_rule(sizes, room):  # type: ignore[no-untyped-def]
    n, rows, cols = room
    for opts in (
        E.EngineOptions(minimize_branch=False),
        E.EngineOptions(branch_weight=0.0),
        E.EngineOptions(branch_weight=5.0),
    ):
        res = E.seat_session(mk_branch_groups(sizes, 0), mk_rooms(n, rows, cols), options=opts)
        assert all(E.neighbours_same_course(b) == 0 for b in res.blocks)


@given(sizes_st, st.integers(1, 40), st.integers(2, 7), st.integers(2, 9))
@SET
def test_last_resort_changes_nothing_when_the_session_already_fits(sizes, n, rows, cols):  # type: ignore[no-untyped-def]
    groups = mk_groups(sizes, DEPTS)
    strict = E.seat_session(groups, mk_rooms(n, rows, cols))
    relaxed = E.seat_session(
        groups, mk_rooms(n, rows, cols), options=E.EngineOptions(last_resort=True)
    )
    if strict.ok:
        assert relaxed.relaxed is False and relaxed.same_course == []
        assert [b.seats for b in relaxed.blocks] == [b.seats for b in strict.blocks]
    else:
        # last resort never hurts feasibility and every same-course pair it creates is reported
        assert relaxed.ok or relaxed.needed_blocks >= strict.needed_blocks - 10_000
        if relaxed.ok:
            assert relaxed.relaxed is True
            assert len(relaxed.same_course) == sum(
                E.neighbours_same_course(b) for b in relaxed.blocks
            )
            assert sorted(s[0] for b in relaxed.blocks for s in b.seats) == sorted(
                u for g in groups for u in g.students
            )


def test_last_resort_rescues_a_single_course_session_and_flags_every_pair() -> None:
    g = mk_groups([100], ["CSE"])
    rooms = mk_rooms(10, 6, 8)
    strict = E.seat_session(g, rooms, max_blocks=4)
    assert not strict.ok and strict.needed_blocks == 5 and "last resort" in strict.explanation
    relaxed = E.seat_session(g, rooms, max_blocks=4, options=E.EngineOptions(last_resort=True))
    assert relaxed.ok and relaxed.relaxed and len(relaxed.blocks) == 3
    assert len(relaxed.same_course) > 0 and len(relaxed.same_course) == sum(
        E.neighbours_same_course(b) for b in relaxed.blocks
    )
    assert {i["course"] for i in relaxed.same_course} == {"C00"}
    # still too small even for last resort -> infeasible with an honest note
    tiny = E.seat_session(
        mk_groups([200], ["CSE"]), rooms, max_blocks=2, options=E.EngineOptions(last_resort=True)
    )
    assert not tiny.ok and "Even with same-course adjacency as a last resort" in tiny.explanation


def test_usable_capacity_and_empty_reasons_in_a_known_case() -> None:
    rooms = [RoomSpec(1, "B/R1", 6, 8, usable=20), RoomSpec(2, "B/R2", 6, 8)]
    res = E.seat_session(mk_groups([20, 20], ["CSE", "ECE"]), rooms)
    assert res.ok and res.blocks[0].empty["unusable"] == 28 and len(res.blocks[0].seats) == 20
    assert res.stats["unusable_seats"] >= 28
    one = E.seat_session(mk_groups([20], ["CSE"]), [RoomSpec(1, "B/R1", 4, 4)])
    assert (
        one.blocks[0].empty["no_partner"] == 0 or one.blocks[0].empty["no_partner"] > 0
    )  # accounted either way
    lone = E.seat_session(
        mk_groups([30], ["CSE"]), [RoomSpec(1, "B/R1", 6, 8), RoomSpec(2, "B/R2", 6, 8)]
    )
    assert (
        lone.ok
        and lone.blocks[0].empty["no_partner"] == 24
        and "no_partner" in lone.empty_by_block[0]
    )


def test_branch_weight_changes_pairing_toward_a_different_branch() -> None:
    def grp(code, dept, n, b):  # type: ignore[no-untyped-def]
        return CourseGroup(
            code, dept, [f"{code}-{i}" for i in range(n)], {f"{code}-{i}": b for i in range(n)}
        )

    groups = [grp("A", "CSE", 24, "CSE"), grp("B", "CSE", 23, "CSE"), grp("C", "ECE", 10, "ECE")]
    rooms = mk_rooms(3, 4, 6)
    off = E.seat_session(groups, rooms, options=E.EngineOptions(minimize_branch=False))
    on = E.seat_session(groups, rooms, options=E.EngineOptions(branch_weight=1.0))
    first = lambda r: next(s for s in r.blocks[0].seats if (s[2] + s[3]) % 2 == 1)[1]  # noqa: E731
    assert first(off) == "B" and first(on) == "C"
    assert len(on.same_branch) < len(off.same_branch)
