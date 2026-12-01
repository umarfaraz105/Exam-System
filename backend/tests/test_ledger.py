"""Phase 12B room ledger: seat-count claims per (room, date, shift)."""

from datetime import date

from app.modules.seating.ledger import Claim, find_clashes, free_seats

D1, D2 = date(2025, 11, 24), date(2025, 11, 25)


def cap_40(room, day, shift):
    return {1: 40, 2: 30, 3: 0}.get(room, 0)


def test_two_papers_share_a_hall_when_seats_fit():
    claims = [Claim(1, D1, "MORNING", 20, plan_id=10), Claim(1, D1, "MORNING", 15, plan_id=11)]
    assert find_clashes(claims, cap_40) == []


def test_over_claim_in_one_slot_is_a_clash_with_both_plans_named():
    claims = [Claim(1, D1, "MORNING", 25, plan_id=10), Claim(1, D1, "MORNING", 20, plan_id=11)]
    clashes = find_clashes(claims, cap_40)
    assert len(clashes) == 1
    c = clashes[0]
    assert (c.room_id, c.day, c.shift) == (1, D1, "MORNING")
    assert c.needed == 45 and c.capacity == 40
    assert c.plan_ids == (10, 11)


def test_same_room_different_slot_is_not_a_clash():
    claims = [Claim(1, D1, "MORNING", 30, plan_id=10), Claim(1, D1, "AFTERNOON", 30, plan_id=11)]
    assert find_clashes(claims, cap_40) == []
    claims2 = [Claim(1, D1, "MORNING", 30, plan_id=10), Claim(1, D2, "MORNING", 30, plan_id=11)]
    assert find_clashes(claims2, cap_40) == []


def test_room_with_zero_capacity_for_session_clashes_on_any_seat():
    claims = [Claim(3, D1, "MORNING", 1, plan_id=10)]
    assert len(find_clashes(claims, cap_40)) == 1


def test_free_seats_subtracts_claims_for_that_session_only():
    claims = [
        Claim(1, D1, "MORNING", 25, plan_id=10),
        Claim(1, D1, "AFTERNOON", 40, plan_id=11),  # other session, must not reduce morning
    ]
    free = free_seats(claims, cap_40, [1, 2, 3], D1, "MORNING")
    assert free == {1: 15, 2: 30}  # room 3 has no capacity, so it is left out


def test_free_seats_never_negative():
    claims = [Claim(2, D1, "MORNING", 50, plan_id=10)]
    assert free_seats(claims, cap_40, [2], D1, "MORNING") == {2: 0}


from app.modules.seating.ledger import reduced_usable  # noqa: E402


def test_reduced_usable_subtracts_other_plans_and_floors_at_zero():
    assert reduced_usable(40, 0) == 40
    assert reduced_usable(40, 25) == 15
    assert reduced_usable(40, 60) == 0
