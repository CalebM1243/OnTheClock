from __future__ import annotations

from ontheclock.domain import Position, RosterRequirements, RosterSlot
from ontheclock.engine import fill_lineup
from tests.factories import STANDARD_LINEUP

P = Position
S = RosterSlot
LINEUP = RosterRequirements.from_slot_list(STANDARD_LINEUP)


def test_empty_roster_has_every_slot_open() -> None:
    fill = fill_lineup(LINEUP, [])
    assert fill.open_slots == LINEUP.slots
    assert fill.open_starters == 9
    assert fill.open_total == 15
    assert fill.overflow == 0


def test_dedicated_slots_fill_before_flex() -> None:
    fill = fill_lineup(LINEUP, [P.RB, P.RB])
    assert fill.open_dedicated_slots_for(P.RB) == 0
    assert fill.open_slots[S.FLEX] == 1
    assert fill.open_starting_slots_for(P.RB) == 1  # the FLEX


def test_third_rb_takes_flex_and_fourth_goes_to_bench() -> None:
    fill = fill_lineup(LINEUP, [P.RB, P.RB, P.RB, P.RB])
    assert S.FLEX not in fill.open_slots
    assert fill.open_starting_slots_for(P.RB) == 0
    assert fill.open_starting_slots_for(P.WR) == 2
    assert fill.open_slots[S.BENCH] == 5


def test_qb_never_fills_flex() -> None:
    fill = fill_lineup(LINEUP, [P.QB, P.QB])
    assert fill.open_slots[S.FLEX] == 1
    assert fill.open_slots[S.BENCH] == 5


def test_superflex_takes_second_qb() -> None:
    sf = RosterRequirements.from_slot_list([S.QB, S.SUPER_FLEX, S.FLEX, S.BENCH])
    fill = fill_lineup(sf, [P.QB, P.QB, P.RB])
    assert fill.open_slots == {S.BENCH: 1}


def test_flex_order_prefers_narrowest_slot() -> None:
    req = RosterRequirements.from_slot_list([S.SUPER_FLEX, S.FLEX, S.WRRB_FLEX])
    fill = fill_lineup(req, [P.RB])
    assert fill.open_slots == {S.SUPER_FLEX: 1, S.FLEX: 1}


def test_unknown_position_goes_to_bench_and_overflow_is_counted() -> None:
    req = RosterRequirements.from_slot_list([S.QB, S.BENCH])
    fill = fill_lineup(req, [None, None, P.QB, P.QB])
    assert fill.open_slots == {}
    assert fill.overflow == 2


def test_idp_slots() -> None:
    req = RosterRequirements.from_slot_list([S.DL, S.LB, S.IDP_FLEX])
    fill = fill_lineup(req, [P.LB, P.LB])
    assert fill.open_slots == {S.DL: 1}
    assert fill.open_dedicated_slots_for(P.DL) == 1
