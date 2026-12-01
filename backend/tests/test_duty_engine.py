"""Property-based proofs for the duty engine (no DB): counts, eligibility, seniority, fairness, sanity rules."""

from datetime import date, timedelta

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.modules.duty import engine as E
from app.modules.duty import rules as R
from app.modules.duty.engine import BlockRef, DutyConfig, Faculty, SessionInput

D0 = date(2026, 11, 2)
CFG = DutyConfig()
SET = settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def blocks(n: int) -> list[BlockRef]:
    return [BlockRef(1000 + i, i, f"B / R{i}") for i in range(1, n + 1)]


def session(n_blocks: int, day: int = 0, shift: str = "MORNING") -> SessionInput:
    return SessionInput(D0 + timedelta(days=day), shift, blocks(n_blocks))


def big_pool(n: int = 120) -> list[Faculty]:
    """Plenty of everyone: Deans, HODs, PhDs, seniors, juniors."""
    return [
        Faculty(
            i,
            f"F{i}",
            "CSE",
            (i * 7) % 31,
            is_phd=i % 5 == 0,
            is_hod=i % 11 == 0,
            is_dean=i % 17 == 0,
        )
        for i in range(1, n + 1)
    ]


faculty_st = st.lists(
    st.tuples(st.integers(0, 35), st.booleans(), st.booleans(), st.booleans()),
    min_size=1,
    max_size=70,
).map(
    lambda xs: [Faculty(i + 1, f"F{i + 1}", "D", y, p, h, d) for i, (y, p, h, d) in enumerate(xs)]
)
sessions_st = st.lists(st.integers(1, 45), min_size=1, max_size=5).map(
    lambda ns: [
        session(n, day=i // 2, shift="MORNING" if i % 2 == 0 else "AFTERNOON")
        for i, n in enumerate(ns)
    ]
)


def by_type(roster: E.SessionRoster, t: str) -> list[E.Assignment]:
    return [a for a in roster.assignments if a.duty_type == t]


# ---------------- exact counts for the block counts named in the brief ----------------


@pytest.mark.parametrize(
    ("n_blocks", "relievers"), [(5, 1), (20, 4), (23, 5), (1, 1), (6, 2), (40, 8)]
)
def test_reliever_count_one_per_five_blocks_rounding_up(n_blocks: int, relievers: int) -> None:
    alloc = E.allocate([session(n_blocks)], big_pool(), {}, CFG)
    r = alloc.rosters[0]
    assert r.ok and r.unfilled == {}
    assert len(by_type(r, "SUPERVISOR")) == n_blocks
    assert len(by_type(r, "RELIEVER")) == relievers
    assert len(by_type(r, "SQUAD")) == 2 and len(by_type(r, "DCS")) == 1
    assert sorted(a.block_no for a in by_type(r, "SUPERVISOR")) == list(
        range(1, n_blocks + 1)
    )  # exactly 1 per block


@pytest.mark.parametrize(("n_blocks", "relievers"), [(5, 1), (20, 4), (23, 4), (4, 0)])
def test_floor_rounding_is_a_setting(n_blocks: int, relievers: int) -> None:
    cfg = DutyConfig(reliever_rounding="floor")
    r = E.allocate([session(n_blocks)], big_pool(), {}, cfg).rosters[0]
    assert len(by_type(r, "RELIEVER")) == relievers


def test_each_reliever_covers_a_consecutive_group_of_five_blocks() -> None:
    r = E.allocate([session(23)], big_pool(), {}, CFG).rosters[0]
    assert [a.scope for a in by_type(r, "RELIEVER")] == [
        "Blocks 1-5",
        "Blocks 6-10",
        "Blocks 11-15",
        "Blocks 16-20",
        "Blocks 21-23",
    ]


def test_blocks_per_reliever_is_configurable() -> None:
    r = E.allocate([session(20)], big_pool(), {}, DutyConfig(blocks_per_reliever=4)).rosters[0]
    assert len(by_type(r, "RELIEVER")) == 5


# ---------------- eligibility and one-duty-per-shift (random pools, leave, sessions) ----------------


@given(faculty_st, sessions_st)
@SET
def test_dcs_only_dean_or_hod_and_squad_only_senior_or_phd(fac, sessions):  # type: ignore[no-untyped-def]
    fmap = {f.id: f for f in fac}
    for r in E.allocate(sessions, fac, {}, CFG).rosters:
        assert all(
            fmap[a.faculty_id].is_dean or fmap[a.faculty_id].is_hod for a in by_type(r, "DCS")
        )
        assert all(
            fmap[a.faculty_id].is_phd or fmap[a.faculty_id].years >= CFG.senior_min_years
            for a in by_type(r, "SQUAD")
        )


@given(faculty_st, sessions_st, st.data())
@SET
def test_one_duty_per_shift_leave_respected_and_counts_add_up(fac, sessions, data):  # type: ignore[no-untyped-def]
    leave = {f.id: {s.date for s in sessions} for f in fac if data.draw(st.booleans())}
    alloc = E.allocate(sessions, fac, leave, CFG)
    for s, r in zip(sorted(sessions, key=lambda x: (x.date, x.shift)), alloc.rosters, strict=True):
        ids = [a.faculty_id for a in r.assignments]
        assert len(ids) == len(set(ids))  # nobody twice in one shift
        assert not any(i in leave for i in ids)  # nobody on leave
        req = E.required_counts(len(s.blocks), CFG)
        for role in E.ROLE_ORDER:
            assert (
                len(by_type(r, role)) + r.unfilled.get(role, 0) == req[role]
            )  # filled + unfilled == required
        assert r.ok == (not r.unfilled)
    total = sum(len(r.assignments) for r in alloc.rosters)
    assert total == sum(sum(c.values()) for c in alloc.counts.values())


@given(faculty_st, sessions_st)
@SET
def test_exactly_one_supervisor_per_block_whenever_filled(fac, sessions):  # type: ignore[no-untyped-def]
    for s, r in zip(
        sorted(sessions, key=lambda x: (x.date, x.shift)),
        E.allocate(sessions, fac, {}, CFG).rosters,
        strict=True,
    ):
        if "SUPERVISOR" not in r.unfilled:
            assert sorted(a.block_no for a in by_type(r, "SUPERVISOR")) == list(
                range(1, len(s.blocks) + 1)
            )
            assert len({a.block_id for a in by_type(r, "SUPERVISOR")}) == len(s.blocks)


@given(faculty_st, sessions_st)
@SET
def test_deterministic(fac, sessions):  # type: ignore[no-untyped-def]
    a = E.allocate(sessions, fac, {}, CFG)
    b = E.allocate(list(reversed(sessions)), fac, {}, CFG)  # input order does not matter
    assert [
        [(x.faculty_id, x.duty_type, x.block_no) for x in r.assignments] for r in a.rosters
    ] == [[(x.faculty_id, x.duty_type, x.block_no) for x in r.assignments] for r in b.rosters]


# ---------------- seniority first ----------------


@given(faculty_st, st.integers(1, 45))
@SET
def test_seniors_are_assigned_first_in_the_first_session(fac, n_blocks):  # type: ignore[no-untyped-def]
    """In session 1 nobody has any load, so selection is pure seniority role by role (most responsible role first)."""
    fmap = {f.id: f for f in fac}
    r = E.allocate([session(n_blocks)], fac, {}, CFG).rosters[0]
    assigned = {a.faculty_id for a in r.assignments}
    # DCS: the most senior Dean/HOD
    dcs = by_type(r, "DCS")
    if dcs:
        best = max(f.years for f in fac if f.is_dean or f.is_hod)
        assert max(fmap[a.faculty_id].years for a in dcs) == best
    # squad: most senior eligible among those not already DCS
    squad = by_type(r, "SQUAD")
    dcs_ids = {a.faculty_id for a in dcs}
    pool = [f for f in fac if f.id not in dcs_ids and E.eligible("SQUAD", f, CFG)]
    if squad and pool:
        left = [f for f in pool if f.id not in {a.faculty_id for a in squad}]
        if left:
            assert min(fmap[a.faculty_id].years for a in squad) >= max(f.years for f in left)
    # relievers + supervisors: everyone left out is no more senior than anyone doing reliever/supervisor duty
    rest = [
        fmap[a.faculty_id].years for a in r.assignments if a.duty_type in ("RELIEVER", "SUPERVISOR")
    ]
    unassigned = [f.years for f in fac if f.id not in assigned]
    if rest and unassigned and not r.unfilled.get("SUPERVISOR") and not r.unfilled.get("RELIEVER"):
        assert min(rest) >= max(unassigned)


def test_seniority_order_across_roles_in_a_known_pool() -> None:
    fac = [
        Faculty(1, "Dean-Old", "CSE", 30, is_dean=True),
        Faculty(2, "HOD", "CSE", 25, is_hod=True),
        Faculty(3, "PhD-young", "CSE", 3, is_phd=True),
        Faculty(4, "Senior", "CSE", 20),
        Faculty(5, "Mid", "CSE", 12),
        Faculty(6, "Junior", "CSE", 2),
        Faculty(7, "Junior2", "CSE", 1),
    ]
    r = E.allocate([session(2)], fac, {}, DutyConfig(squad_size=2, dcs_count=1)).rosters[0]
    names = {f.id: f.name for f in fac}
    assert [names[a.faculty_id] for a in by_type(r, "DCS")] == ["Dean-Old"]  # most senior Dean/HOD
    assert {names[a.faculty_id] for a in by_type(r, "SQUAD")} == {
        "HOD",
        "Senior",
    }  # next senior eligible (not PhD-young: 3y, but PhD ranks by years)
    assert [names[a.faculty_id] for a in by_type(r, "RELIEVER")] == [
        "Mid"
    ]  # then the most senior left
    assert [names[a.faculty_id] for a in by_type(r, "SUPERVISOR")] == ["PhD-young", "Junior"]


def test_dean_or_hod_needed_for_dcs_is_reported_when_none_available() -> None:
    fac = [Faculty(i, f"F{i}", "CSE", 20 + i) for i in range(1, 12)]  # nobody is a Dean/HOD
    r = E.allocate([session(3)], fac, {}, CFG).rosters[0]
    assert r.unfilled == {"DCS": 1} and not r.ok and len(by_type(r, "DCS")) == 0
    assert len(by_type(r, "SUPERVISOR")) == 3  # the rest of the roster is still built


def test_not_enough_people_reports_what_is_missing() -> None:
    fac = big_pool(8)
    r = E.allocate([session(20)], fac, {}, CFG).rosters[0]  # needs 20 + 4 + 2 + 1 = 27 people
    assert not r.ok and sum(r.unfilled.values()) == 27 - 8
    assert r.candidates == 8


# ---------------- fairness ----------------


def test_soft_cap_keeps_seniors_from_absorbing_everything() -> None:
    sessions = [
        session(5, day=i // 2, shift="MORNING" if i % 2 == 0 else "AFTERNOON") for i in range(10)
    ]
    fac = big_pool(40)
    alloc = E.allocate(sessions, fac, {}, CFG)
    assert all(r.ok for r in alloc.rosters)
    total = sum(len(r.assignments) for r in alloc.rosters)
    assert total == 10 * (5 + 1 + 2 + 1) and alloc.cap == 3
    loads = [sum(c.values()) for c in alloc.counts.values()]
    fair = E.fairness(fac, alloc, CFG)
    assert fair["total_duties"] == total and fair["max"] == max(loads) and fair["min"] == min(loads)
    # seniority first: the most senior third carries at least as much as the junior third
    assert fair["senior_third_mean"] >= fair["junior_third_mean"]
    # but the soft cap spreads the work: most people are not idle and nobody is far above the cap
    assert len(fair["without_duty"]) < 20 and fair["max"] <= alloc.cap + 1


def test_balanced_mode_spreads_evenly_in_an_unrestricted_pool() -> None:
    fac = [
        Faculty(i, f"F{i}", "CSE", i % 20, is_phd=True, is_hod=True) for i in range(1, 41)
    ]  # everyone eligible for everything
    sessions = [
        session(5, day=i // 2, shift="MORNING" if i % 2 == 0 else "AFTERNOON") for i in range(10)
    ]
    alloc = E.allocate(sessions, fac, {}, DutyConfig(mode="balanced"))
    assert E.fairness(fac, alloc, DutyConfig(mode="balanced"))["spread"] <= 1


def test_fairness_summary_fields() -> None:
    fac = big_pool(30)
    alloc = E.allocate([session(10)], fac, {}, CFG)
    f = E.fairness(fac, alloc, CFG)
    assert f["people"] == 30 and f["total_duties"] == 10 + 2 + 2 + 1
    assert len(f["rows"]) == 30 and f["rows"][0]["years"] >= f["rows"][-1]["years"]
    assert all(
        r["total"] == r["DCS"] + r["SQUAD"] + r["RELIEVER"] + r["SUPERVISOR"] for r in f["rows"]
    )
    assert set(f["without_duty"]) == {r["name"] for r in f["rows"] if r["total"] == 0}


# ---------------- sanity rules ----------------


def ctx(
    alloc: E.Allocation,
    sessions: list[SessionInput],
    fac: list[Faculty],
    leave=None,
    cfg: DutyConfig = CFG,
):  # type: ignore[no-untyped-def]
    return R.DutyContext(
        alloc.rosters,
        {(s.date, s.shift): len(s.blocks) for s in sessions},
        {f.id: f for f in fac},
        leave or {},
        cfg,
        alloc.cap,
    )


@given(faculty_st, sessions_st)
@SET
def test_engine_output_never_violates_hard_rules_except_for_unfilled_roles(fac, sessions):  # type: ignore[no-untyped-def]
    alloc = E.allocate(sessions, fac, {}, CFG)
    rep = R.run_rules(ctx(alloc, sessions, fac), {})
    if all(r.ok for r in alloc.rosters):
        assert rep["ok"], rep["violations"][:3]
    else:
        # only count rules can fail (something was unfilled); eligibility / double-duty / leave never fail
        assert not any(
            v["rule"] in ("no_double_duty_in_shift", "respect_leave", "squad_senior_or_phd")
            for v in rep["violations"]
        )


def test_rules_catch_each_kind_of_bad_roster() -> None:
    fac = big_pool(40)
    s = session(5)
    good = E.allocate([s], fac, {}, CFG)

    def bad(mutate):  # type: ignore[no-untyped-def]
        alloc = E.allocate([s], fac, {}, CFG)
        mutate(alloc.rosters[0])
        return R.run_rules(ctx(alloc, [s], fac), {})

    assert R.run_rules(ctx(good, [s], fac), {})["ok"]
    rep = bad(lambda r: r.assignments.remove(by_type(r, "SUPERVISOR")[0]))
    assert rep["by_rule"]["one_supervisor_per_block"] == 1 and not rep["ok"]
    rep = bad(
        lambda r: r.assignments.append(
            E.Assignment(by_type(r, "SUPERVISOR")[0].faculty_id, "RELIEVER", None, None, "x")
        )
    )
    assert "no_double_duty_in_shift" in rep["by_rule"] and "reliever_ratio" in rep["by_rule"]
    junior = next(f for f in fac if not (f.is_dean or f.is_hod))
    rep = bad(lambda r: setattr(by_type(r, "DCS")[0], "faculty_id", junior.id))
    assert rep["by_rule"]["dcs_dean_hod_only"] >= 1
    young = next(f for f in fac if not E.eligible("SQUAD", f, CFG))
    rep = bad(lambda r: setattr(by_type(r, "SQUAD")[0], "faculty_id", young.id))
    assert rep["by_rule"]["squad_senior_or_phd"] == 1
    rep = bad(lambda r: r.assignments.append(E.Assignment(young.id, "SQUAD")))
    assert "single_squad" in rep["by_rule"]  # a second squad member beyond the single squad
    leaver = by_type(good.rosters[0], "SUPERVISOR")[0].faculty_id
    rep = R.run_rules(ctx(good, [s], fac, leave={leaver: {s.date}}), {})
    assert rep["by_rule"]["respect_leave"] == 1


def test_rules_have_on_off_switches_and_warnings_do_not_block() -> None:
    fac = big_pool(40)
    s = session(5)
    alloc = E.allocate([s], fac, {}, CFG)
    alloc.rosters[0].assignments.pop()  # break a count
    on = R.run_rules(ctx(alloc, [s], fac), {})
    assert not on["ok"]
    off = R.run_rules(
        ctx(alloc, [s], fac),
        {
            "duty.rule.one_supervisor_per_block.enabled": "false",
            "duty.rule.reliever_ratio.enabled": "false",
            "duty.rule.single_squad.enabled": "false",
            "duty.rule.dcs_dean_hod_only.enabled": "false",
        },
    )
    assert off["ok"] and "one_supervisor_per_block" not in off["rules_run"]
    # fair_distribution is a WARNING: it informs but never blocks
    two = [session(5, 0), session(5, 1)]
    a2 = E.allocate(two, fac, {}, DutyConfig(fairness_max_spread=0))
    rep = R.run_rules(ctx(a2, two, fac, cfg=DutyConfig(fairness_max_spread=0)), {})
    assert rep["ok"] and rep["warnings"] >= 1 and rep["by_rule"]["fair_distribution"] == 1
