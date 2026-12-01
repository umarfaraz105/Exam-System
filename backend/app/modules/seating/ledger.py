"""Phase 12B room ledger (ADR 0019, seat-count claims). Pure: no app imports.

A claim is the seats one confirmed block uses in one room, date and shift. Two papers may share
a hall, because the sitting rule is one bench per student. A room is over-claimed when the seats
claimed in one (room, date, shift) exceed that room's usable capacity for the session.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date

Capacity = Callable[[int, date, str], int]


@dataclass(frozen=True)
class Claim:
    room_id: int
    day: date
    shift: str
    seats: int
    plan_id: int | None = None


@dataclass(frozen=True)
class Clash:
    room_id: int
    day: date
    shift: str
    needed: int
    capacity: int
    plan_ids: tuple[int, ...]


def _group(claims: Iterable[Claim]) -> dict[tuple[int, date, str], list[Claim]]:
    out: dict[tuple[int, date, str], list[Claim]] = defaultdict(list)
    for c in claims:
        out[(c.room_id, c.day, c.shift)].append(c)
    return out


def find_clashes(claims: Iterable[Claim], capacity: Capacity) -> list[Clash]:
    """Every (room, date, shift) whose claimed seats exceed capacity. Sorted for stable reports."""
    clashes: list[Clash] = []
    for (room, day, shift), cs in _group(claims).items():
        needed = sum(c.seats for c in cs)
        cap = capacity(room, day, shift)
        if needed > cap:
            plans = tuple(sorted({c.plan_id for c in cs if c.plan_id is not None}))
            clashes.append(Clash(room, day, shift, needed, cap, plans))
    return sorted(clashes, key=lambda k: (k.day, k.shift, k.room_id))


def free_seats(
    claims: Iterable[Claim],
    capacity: Capacity,
    room_ids: Iterable[int],
    day: date,
    shift: str,
) -> dict[int, int]:
    """Usable seats still free in each room for one session. Rooms with no capacity are left out."""
    used: dict[int, int] = defaultdict(int)
    for c in claims:
        if c.day == day and c.shift == shift:
            used[c.room_id] += c.seats
    out: dict[int, int] = {}
    for room in room_ids:
        cap = capacity(room, day, shift)
        if cap > 0:
            out[room] = max(cap - used[room], 0)
    return out


def reduced_usable(usable: int, claimed: int) -> int:
    """Seats a room still offers the planner after other plans' claims. Never negative."""
    return max(int(usable) - int(claimed), 0)
