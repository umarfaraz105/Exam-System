"""Phase 12B pure rules: term split, aliases, overlap hard rule, two-stage backlog placement."""

from datetime import date

from app.modules.timetable.terms import (
    Alias,
    Reg,
    canonical_code,
    check_aliases,
    overlaps,
    place_backlog,
    split_for_term,
    term_of,
)

D1, D2, D3 = date(2025, 11, 24), date(2025, 11, 25), date(2025, 11, 26)
M, A = "morning", "afternoon"


def slots_for(dates):
    return [(d, s) for d in dates for s in (M, A)]


def test_term_follows_semester_parity():
    assert term_of(1) == "ODD" and term_of(3) == "ODD" and term_of(5) == "ODD"
    assert term_of(2) == "EVEN" and term_of(4) == "EVEN" and term_of(6) == "EVEN"


def test_split_keeps_only_requested_term_and_separates_backlogs():
    regs = [
        Reg("1A", "CS301", 5, "REGULAR"),
        Reg("1B", "CS301", 5, "BACKLOG"),
        Reg("1C", "CS201", 3, "REPEAT"),
        Reg("1D", "CS402", 4, "REGULAR"),  # even term, must not appear in ODD split
    ]
    regular, backlog = split_for_term(regs, "ODD")
    assert regular == {"CS301": {"1A"}}
    assert backlog == {"CS301": {"1B"}, "CS201": {"1C"}}


def test_alias_resolves_only_from_effective_year():
    aliases = [Alias("CS201", "CS2201", 2026)]
    assert canonical_code("CS201", 2025, aliases) == "CS201"
    assert canonical_code("CS201", 2026, aliases) == "CS2201"
    assert canonical_code("OTHER", 2026, aliases) == "OTHER"


def test_alias_chain_followed_and_loop_stopped():
    chain = [Alias("A1", "A2", 2020), Alias("A2", "A3", 2022)]
    assert canonical_code("A1", 2023, chain) == "A3"
    loop = [Alias("X", "Y", 2020), Alias("Y", "X", 2020)]
    assert canonical_code("X", 2021, loop) in {"X", "Y"}  # terminates


def test_check_aliases_reports_self_conflict_and_loop():
    assert check_aliases([Alias("A", "A", 2020)]) == ["A: alias points to itself"]
    conflict = [Alias("B", "C", 2020), Alias("B", "D", 2020)]
    assert any("several codes" in e for e in check_aliases(conflict))
    loop = [Alias("P", "Q", 2020), Alias("Q", "P", 2020)]
    assert any("loops" in e for e in check_aliases(loop))
    assert check_aliases([Alias("OLD", "NEW", 2026)]) == []


def test_overlap_detects_student_with_regular_and_backlog_same_day():
    reg_enrol = {"CS301": {"1A", "1B"}}
    bl_enrol = {"CS201": {"1B"}}
    hits = overlaps({"CS301": D1}, reg_enrol, {"CS201": D1}, bl_enrol)
    assert len(hits) == 1 and hits[0].usn == "1B" and hits[0].on == D1
    assert overlaps({"CS301": D1}, reg_enrol, {"CS201": D2}, bl_enrol) == []


def test_backlog_placed_into_free_slot_without_moving_regular():
    regular_assign = {"CS301": (D1, M), "CS302": (D2, M)}
    reg_enrol = {"CS301": {"1A", "1B"}, "CS302": {"1C"}}
    bl_enrol = {"CS201": {"1B"}}
    res = place_backlog(regular_assign, reg_enrol, bl_enrol, slots_for([D1, D2, D3]), capacity=100)
    assert res.unfit == []
    assert res.assign == {
        "CS201": (D2, M)
    }  # D1 clashes for 1B; D2 morning is first clash-free slot
    dates_only = {c: s[0] for c, s in res.assign.items()}
    assert (
        overlaps({c: s[0] for c, s in regular_assign.items()}, reg_enrol, dates_only, bl_enrol)
        == []
    )


def test_backlog_unfit_reports_reason_and_no_nearest_when_every_slot_clashes():
    regular_assign = {"CS301": (D1, M), "CS302": (D2, M)}
    reg_enrol = {"CS301": {"1A"}, "CS302": {"1B"}}
    bl_enrol = {"CS201": {"1A", "1B"}}  # clashes on D1 and D2
    res = place_backlog(regular_assign, reg_enrol, bl_enrol, slots_for([D1, D2]), capacity=100)
    assert res.assign == {}
    assert len(res.unfit) == 1
    u = res.unfit[0]
    assert u.course_code == "CS201"
    assert "another paper" in u.reason
    assert u.nearest_free is None


def test_backlog_capacity_full_reported_with_nearest_clash_free_slot():
    regular_assign = {"CS301": (D1, M), "CS302": (D1, A)}
    reg_enrol = {"CS301": {"1A", "1B", "1C"}, "CS302": {"1D", "1E", "1F"}}  # both slots full
    bl_enrol = {"CS201": {"1X", "1Y"}}
    res = place_backlog(regular_assign, reg_enrol, bl_enrol, slots_for([D1]), capacity=3)
    assert res.assign == {}
    assert res.unfit[0].reason == "every student-free slot is at capacity"
    assert res.unfit[0].nearest_free == (D1, M)
    res2 = place_backlog(regular_assign, reg_enrol, bl_enrol, slots_for([D1, D2]), capacity=3)
    assert res2.assign == {"CS201": (D2, M)}


def test_backlog_placement_is_deterministic_and_never_double_books_a_student():
    bl_enrol = {"B1": {"S1", "S2"}, "B2": {"S1"}, "B3": {"S3"}}
    first = place_backlog({}, {}, bl_enrol, slots_for([D1, D2]), capacity=100)
    second = place_backlog({}, {}, bl_enrol, slots_for([D1, D2]), capacity=100)
    assert first.assign == second.assign
    # S1 is in B1 and B2; they must land on different dates
    assert first.assign["B1"][0] != first.assign["B2"][0]


# ---- Phase 12B: marks-based duration (decision 19) ----
from app.modules.timetable.params import course_params, exam_params  # noqa: E402

CFG = {
    "exam.credits_short_max": "3",
    "exam.duration.standard_2cr": "2",
    "exam.duration.standard_3cr": "3",
    "exam.marks.2cr": "50",
    "exam.marks.3cr": "100",
    "exam.duration.design": "3",
    "exam.marks.design": "100",
    "timetable.duration_by_marks": '{"100": 3, "60": 2}',
}


def test_no_marks_gives_exactly_the_credits_rule_as_before():
    # ESA seed output must not change: a course without marks keeps the old result
    for credits in (2, 3, 4):
        for design in (False, True):
            dur, marks, src = course_params(credits, design, None, CFG)
            assert (dur, marks) == exam_params(credits, design, CFG)
            assert src in ("credits", "design")


def test_marks_drive_duration_and_max_marks():
    assert course_params(3, False, 60, CFG) == (2.0, 60, "marks")
    assert course_params(3, False, 100, CFG) == (3.0, 100, "marks")


def test_marks_not_in_map_keep_credits_duration_and_marks_source():
    dur, marks, src = course_params(3, False, 80, CFG)
    assert src == "marks-fallback" and marks == 80
    assert dur == exam_params(3, False, CFG)[0]


def test_design_courses_keep_design_rule_even_with_marks():
    assert course_params(3, True, 60, CFG) == (3.0, 100, "design")


# ---- Phase 12B: alias CSV import ----
from app.modules.timetable.terms import ALIAS_CSV_TEMPLATE, parse_alias_csv  # noqa: E402


def test_alias_csv_template_round_trips():
    aliases, errs = parse_alias_csv(ALIAS_CSV_TEMPLATE.encode())
    assert errs == []
    assert aliases == [Alias("CS201", "CS2201", 2026)]


def test_alias_csv_rejects_missing_columns_and_bad_rows():
    _, errs = parse_alias_csv(b"old,new\nA,B\n")
    assert errs and "needs columns" in errs[0]
    _, errs = parse_alias_csv(b"old_code,new_code,effective_from_year\n,B,2026\nC,D,twenty\n")
    assert any("row 2" in e for e in errs) and any("row 3" in e for e in errs)


def test_alias_csv_rejects_whole_file_on_conflict():
    data = b"old_code,new_code,effective_from_year\nB,C,2020\nB,D,2020\n"
    aliases, errs = parse_alias_csv(data)
    assert len(aliases) == 2 and any("several codes" in e for e in errs)


# ---- Phase 12B: cross-year overlap and prior-year labels ----


def test_cross_year_overlap_caught_when_backlog_row_is_from_an_earlier_year():
    # The regular paper is in the draft year; the backlog paper is a row from the prior year.
    # Overlaps only compares the two sets, so the year of a row does not hide the clash.
    regular_assign = {"CS301": D1}
    reg_enrol = {"CS301": {"1A"}}
    prior_year_backlog = {"CS201": {"1A"}}  # row from 2024-25, placed in the 2025-26 draft
    hits = overlaps(regular_assign, reg_enrol, {"CS201": D1}, prior_year_backlog)
    assert len(hits) == 1 and hits[0].usn == "1A"


# ---- Phase 12B: "formerly CODE" display ----
from app.modules.timetable.terms import formerly_codes  # noqa: E402


def test_formerly_lists_old_codes_effective_in_the_year():
    aliases = [Alias("CS201", "CS2201", 2026)]
    assert formerly_codes("CS2201", 2026, aliases) == ["CS201"]
    assert formerly_codes("CS2201", 2025, aliases) == []  # alias not yet effective
    assert formerly_codes("CS301", 2026, aliases) == []


def test_formerly_follows_chains_and_never_lists_the_code_itself():
    chain = [Alias("A1", "A2", 2020), Alias("A2", "A3", 2022)]
    assert formerly_codes("A3", 2023, chain) == ["A1", "A2"]
    loop = [Alias("X", "Y", 2020), Alias("Y", "X", 2020)]
    assert "X" not in formerly_codes("X", 2021, loop)
