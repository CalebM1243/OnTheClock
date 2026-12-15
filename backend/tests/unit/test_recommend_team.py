"""The team model: what a roster is worth to one team, worked by hand.

The small league used throughout starts one RB, one WR and one RB/WR/TE flex.
Replacement levels: RB 100, WR 90, TE 60. Waiver levels: RB 70, WR 60, TE 40.
"""

from __future__ import annotations

import math
from itertools import pairwise
from typing import Any

import numpy as np
import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.recommend.team import (
    ABSENCE,
    LEAD_KEPT,
    MAX_ROSTER,
    Asset,
    Role,
    TeamModel,
    TeamSettings,
    chance_needed,
)
from ontheclock.valuation.replacement import ReplacementLevels, expected_over

QB, RB, WR, TE, K = Position.QB, Position.RB, Position.WR, Position.TE, Position.K
SMALL = RosterRequirements.from_slot_list(
    [RosterSlot.RB, RosterSlot.WR, RosterSlot.FLEX, RosterSlot.BENCH, RosterSlot.BENCH]
)
LEVELS = ReplacementLevels(
    points={RB: 100.0, WR: 90.0, TE: 60.0},
    starters={},
    waiver={RB: 70.0, WR: 60.0, TE: 40.0},
)
# A backup running back covers the RB slot and a third of the flex: 0.15 x (1 + 1/3)
# of them are out in an average week.
RB_BACKUP = 1 - math.exp(-0.2)
WR_BACKUP = RB_BACKUP  # the same shape of lineup for receivers


def asset(
    player_id: str,
    position: Position | None,
    points: float,
    spread: float = 0.0,
    upside: float = 0.0,
) -> Asset:
    return Asset(player_id, player_id.upper(), position, points, spread, upside)


@pytest.fixture
def model() -> TeamModel:
    return TeamModel(SMALL, LEVELS)


# ------------------------------------------------------------------ the chances


def test_the_chance_a_backup_is_needed_is_a_poisson_tail() -> None:
    assert chance_needed(0.0, 0) == 0.0
    assert chance_needed(-1.0, 0) == 0.0
    assert chance_needed(0.2, 0) == pytest.approx(1 - math.exp(-0.2))
    # The second backup plays only when two of the starters are out at once.
    assert chance_needed(0.2, 1) == pytest.approx(1 - math.exp(-0.2) * 1.2)
    assert chance_needed(0.2, 2) == pytest.approx(1 - math.exp(-0.2) * (1 + 0.2 + 0.02))
    chances = [chance_needed(0.45, ahead) for ahead in range(8)]
    assert all(later < earlier for earlier, later in pairwise(chances))
    assert chances[-1] >= 0.0
    assert chance_needed(50.0, 0) == pytest.approx(1.0)


# ------------------------------------------------------------- starters and slots


def test_an_empty_team_is_worth_its_open_slots_at_replacement_level(model: TeamModel) -> None:
    lineup = model.lineup([], spots=5)
    # RB slot 100, WR slot 90, and the flex at the best of its positions' levels.
    assert lineup.strength == 100.0 + 90.0 + 100.0
    assert lineup.open_slots == (RosterSlot.RB, RosterSlot.WR, RosterSlot.FLEX)
    assert lineup.unfilled_slots == ()
    assert lineup.places == {}
    assert model.strength([], spots=5) == lineup.strength


def test_a_starter_adds_his_points_over_replacement(model: TeamModel) -> None:
    back = asset("rb1", RB, 150.0)
    lineup = model.lineup([back], spots=5)
    assert lineup.strength == 150.0 + 90.0 + 100.0
    assert lineup.strength - model.strength([], spots=5) == 50.0
    place = lineup.places["rb1"]
    assert (place.role, place.slot, place.worth, place.depth) == (
        Role.STARTER, RosterSlot.RB, 150.0, None
    )  # fmt: skip
    assert lineup.open_slots == (RosterSlot.WR, RosterSlot.FLEX)


def test_a_second_back_takes_the_flex_if_he_beats_what_it_would_get_later(
    model: TeamModel,
) -> None:
    team = [asset("rb1", RB, 150.0)]
    good = model.lineup([*team, asset("rb2", RB, 130.0)], spots=5)
    assert good.places["rb2"].slot is RosterSlot.FLEX
    assert good.strength == 150.0 + 90.0 + 130.0
    # At exactly the level the slot would get later, the player in hand starts.
    level = model.lineup([*team, asset("rb2", RB, 100.0)], spots=5)
    assert level.places["rb2"].role is Role.STARTER
    # Below it the slot stays open for a later pick and he is a backup.
    weak = model.lineup([*team, asset("rb2", RB, 95.0)], spots=5)
    place = weak.places["rb2"]
    assert (place.role, place.slot, place.depth) == (Role.BENCH, None, 1)
    assert place.worth == pytest.approx(RB_BACKUP * (95.0 - 70.0))
    assert weak.open_slots == (RosterSlot.WR, RosterSlot.FLEX)
    assert weak.strength == pytest.approx(150.0 + 90.0 + 100.0 + RB_BACKUP * 25.0)


def test_a_better_player_sends_a_starter_to_the_bench_where_he_still_counts(
    model: TeamModel,
) -> None:
    team = [asset("rb1", RB, 150.0), asset("wr1", WR, 120.0), asset("rb2", RB, 110.0)]
    before = model.lineup(team, spots=5)
    assert before.strength == 380.0
    assert before.places["rb2"].slot is RosterSlot.FLEX
    after = model.lineup([*team, asset("rb3", RB, 140.0)], spots=5)
    assert after.places["rb3"].slot is RosterSlot.FLEX
    assert after.places["rb2"].role is Role.BENCH
    # He adds the difference to the starter he displaces, plus that starter as a backup.
    assert after.strength - before.strength == pytest.approx(30.0 + RB_BACKUP * (110.0 - 70.0))
    assert (after.open_slots, after.unfilled_slots) == ((), ())


def test_the_best_player_takes_the_narrow_slot_and_frees_the_flex(model: TeamModel) -> None:
    # Two backs and a tight end for the RB slot and the flex: whoever is listed first,
    # the backs are not both left fighting over the RB slot.
    players = [asset("te1", TE, 125.0), asset("rb1", RB, 150.0), asset("rb2", RB, 130.0)]
    for order in (players, players[::-1]):
        lineup = model.lineup(order, spots=5)
        assert lineup.places["rb1"].slot is RosterSlot.RB
        assert lineup.places["rb2"].slot is RosterSlot.FLEX
        assert lineup.places["te1"].role is Role.BENCH
        assert lineup.strength == pytest.approx(
            150.0 + 130.0 + 90.0 + (1 - math.exp(-0.05)) * (125.0 - 40.0)
        )


# --------------------------------------------------------------------- the bench


def test_each_backup_at_a_position_counts_for_less(model: TeamModel) -> None:
    team = [asset("rb1", RB, 150.0), asset("wr1", WR, 120.0), asset("rb2", RB, 110.0)]
    backs = [asset("rb3", RB, 90.0), asset("rb4", RB, 85.0), asset("rb5", RB, 60.0)]
    lineup = model.lineup([*team, *backs], spots=6)
    first, second, third = (lineup.places[b.player_id] for b in backs)
    assert (first.depth, second.depth, third.depth) == (1, 2, 3)
    assert first.worth == pytest.approx(RB_BACKUP * 20.0)
    assert second.worth == pytest.approx((1 - math.exp(-0.2) * 1.2) * 15.0)
    assert third.worth == 0.0  # below the waiver level: a pickup would do as well
    # A receiver on the bench is the first backup at his own position.
    with_receiver = model.lineup([*team, *backs, asset("wr2", WR, 80.0)], spots=7)
    place = with_receiver.places["wr2"]
    assert place.depth == 1
    assert place.worth == pytest.approx(WR_BACKUP * 20.0)


def test_risk_and_upside_count_differently_for_starters_and_backups() -> None:
    model = TeamModel(SMALL, LEVELS)
    risky = asset("rb1", RB, 150.0, spread=20.0, upside=10.0)
    assert model.lineup([risky], spots=5).places["rb1"].worth == 150.0 - 0.5 * 20.0 + 0.3 * 10.0
    # A backup: his safe points over the waiver level when needed, and all his upside
    # at the bench's own appetite.
    team = [asset("rb1", RB, 150.0), asset("wr1", WR, 120.0), asset("rb2", RB, 110.0)]
    stash = asset("rb3", RB, 90.0, spread=10.0, upside=30.0)
    place = model.lineup([*team, stash], spots=5).places["rb3"]
    assert place.role is Role.BENCH
    assert place.worth == pytest.approx(RB_BACKUP * (90.0 - 5.0 - 70.0) + 0.5 * 30.0)
    bold = TeamModel(
        SMALL,
        LEVELS,
        TeamSettings(
            risk_aversion=0.0, upside_appetite=1.0, bench_upside_appetite=0.0, absence_rate=0.3
        ),
    )
    assert bold.lineup([risky], spots=5).places["rb1"].worth == 160.0
    benched = bold.lineup([*team, stash], spots=5).places["rb3"]
    # With that much upside counted he starts in the flex over the 110-point back.
    assert (benched.role, benched.worth) == (Role.STARTER, 120.0)
    assert bold.lineup([*team, stash], spots=5).places["rb2"].worth == pytest.approx(
        (1 - math.exp(-0.4)) * 40.0
    )


def test_a_player_with_no_position_can_only_sit(model: TeamModel) -> None:
    lineup = model.lineup([asset("x", None, 500.0, upside=8.0)], spots=5)
    place = lineup.places["x"]
    assert (place.role, place.depth, place.worth) == (Role.BENCH, 1, 4.0)
    assert lineup.strength == 290.0 + 4.0


def test_a_position_the_board_has_nobody_left_at_has_no_level() -> None:
    lineup = RosterRequirements.from_slot_list([RosterSlot.QB, RosterSlot.K])
    model = TeamModel(lineup, ReplacementLevels(points={QB: 250.0}, starters={}))
    assert model.strength([], spots=2) == 250.0  # nothing is expected for the kicker slot
    assert model.strength([asset("k1", K, 130.0)], spots=2) == 380.0


# ------------------------------------------------------------------- picks left


def test_an_open_slot_with_no_pick_left_for_it_counts_a_pickup(model: TeamModel) -> None:
    back = asset("rb1", RB, 150.0)
    # Two picks left: both open slots can still be drafted for.
    assert model.strength([back], spots=3) == 150.0 + 90.0 + 100.0
    # One: the other will be filled from the waiver wire.
    one = model.lineup([back], spots=2)
    assert one.strength == 150.0 + 90.0 + 70.0
    assert (one.open_slots, one.unfilled_slots) == ((RosterSlot.WR,), (RosterSlot.FLEX,))
    # None.
    none = model.lineup([back], spots=1)
    assert none.strength == 150.0 + 60.0 + 70.0
    assert (none.open_slots, none.unfilled_slots) == ((), (RosterSlot.WR, RosterSlot.FLEX))
    # More players than spots is the same as none left.
    assert model.strength([back], spots=0) == none.strength


def test_with_no_pick_left_a_backup_better_than_a_pickup_starts(model: TeamModel) -> None:
    team = [asset("rb1", RB, 150.0), asset("rb2", RB, 80.0)]
    waiting = model.lineup(team, spots=4)
    assert waiting.places["rb2"].role is Role.BENCH  # 80 < 100: the flex waits for a pick
    done = model.lineup(team, spots=2)
    assert done.places["rb2"].slot is RosterSlot.FLEX  # 80 > 70: better than a pickup
    assert done.strength == 150.0 + 60.0 + 80.0
    assert model.strength(team, spots=2) == done.strength
    assert done.unfilled_slots == (RosterSlot.WR,)
    # One who is not even that stays on the bench and the slot goes to the wire.
    poor = model.lineup([team[0], asset("rb2", RB, 65.0)], spots=2)
    assert poor.places["rb2"].role is Role.BENCH
    assert poor.strength == 150.0 + 60.0 + 70.0
    assert poor.unfilled_slots == (RosterSlot.WR, RosterSlot.FLEX)


def test_the_last_picks_go_to_the_slots_where_a_pick_beats_a_pickup_by_most() -> None:
    lineup = RosterRequirements.from_slot_list([RosterSlot.RB, RosterSlot.K])
    levels = ReplacementLevels(
        points={RB: 100.0, K: 120.0}, starters={}, waiver={RB: 60.0, K: 118.0}
    )
    model = TeamModel(lineup, levels)
    one_left = model.lineup([], spots=1)
    # The pick is for the running back (40 over a pickup), not the kicker (2 over).
    assert (one_left.open_slots, one_left.unfilled_slots) == ((RosterSlot.RB,), (RosterSlot.K,))
    assert one_left.strength == 100.0 + 118.0


def test_the_last_pick_goes_where_no_player_on_the_team_can_cover() -> None:
    # The biggest gap between a pick and a pickup is at quarterback (50 against 40),
    # but the team has a quarterback nearly as good as a pick would bring. The pick is
    # for the tight end; spending it at quarterback would leave that slot to the wire.
    lineup = RosterRequirements.from_slot_list([RosterSlot.QB, RosterSlot.TE])
    levels = ReplacementLevels(
        points={QB: 100.0, TE: 80.0}, starters={}, waiver={QB: 50.0, TE: 40.0}
    )
    model = TeamModel(lineup, levels, TeamSettings(absence_rate=0.0))
    passer = asset("qb1", QB, 95.0)
    one_left = model.lineup([passer], spots=2)
    assert one_left.strength == 95.0 + 80.0
    assert one_left.places["qb1"].slot is RosterSlot.QB
    assert (one_left.open_slots, one_left.unfilled_slots) == ((RosterSlot.TE,), ())
    # With a pick for each slot he waits on the bench: a pick should beat him.
    plenty = model.lineup([passer], spots=3)
    assert plenty.strength == 100.0 + 80.0
    assert plenty.places["qb1"].role is Role.BENCH


def test_with_no_pick_left_the_flex_does_not_take_the_back_the_rb_slot_needs() -> None:
    # Flex first would give it the running back (80 > 75) and leave the RB slot to the
    # wire: 80 + 30 = 110. The back in the RB slot and the receiver in the flex: 155.
    lineup = RosterRequirements.from_slot_list([RosterSlot.FLEX, RosterSlot.RB])
    levels = ReplacementLevels(
        points={RB: 100.0, WR: 120.0}, starters={}, waiver={RB: 30.0, WR: 40.0}
    )
    model = TeamModel(lineup, levels, TeamSettings(absence_rate=0.0))
    done = model.lineup([asset("rb", RB, 80.0), asset("wr", WR, 75.0)], spots=2)
    assert done.strength == 80.0 + 75.0
    assert done.places["rb"].slot is RosterSlot.RB
    assert done.places["wr"].slot is RosterSlot.FLEX
    assert (done.open_slots, done.unfilled_slots) == ((), ())


def test_with_few_picks_the_best_starter_still_stands_in_the_narrowest_slot(
    model: TeamModel,
) -> None:
    # Two backs who both start and a third (75) who is better than a pickup at the
    # flex (70) but has no slot left; nothing to spend on the receiver slot.
    team = [asset("rb2", RB, 110.0), asset("rb1", RB, 150.0), asset("rb3", RB, 75.0)]
    done = model.lineup(team, spots=3)
    assert done.places["rb1"].slot is RosterSlot.RB
    assert done.places["rb2"].slot is RosterSlot.FLEX
    assert done.places["rb3"].role is Role.BENCH
    assert (done.open_slots, done.unfilled_slots) == ((), (RosterSlot.WR,))
    assert done.strength == pytest.approx(150.0 + 110.0 + 60.0 + chance_needed(0.2, 0) * 5.0)
    # One pick, and a receiver (65) who beats the wire: the pick is worth 30 over him
    # at receiver and 25 over the third back at the flex... but the flex is taken by
    # a better back, so it goes to the receiver slot and he sits.
    catcher = asset("wr1", WR, 65.0)
    one_left = model.lineup([*team, catcher], spots=5)
    assert one_left.open_slots == (RosterSlot.WR,)
    assert one_left.places["wr1"].role is Role.BENCH
    assert one_left.places["rb1"].slot is RosterSlot.RB


def test_a_player_who_only_ties_the_waiver_wire_does_not_start() -> None:
    lineup = RosterRequirements.from_slot_list([RosterSlot.RB, RosterSlot.WR])
    levels = ReplacementLevels(
        points={RB: 100.0, WR: 90.0}, starters={}, waiver={RB: 70.0, WR: 60.0}
    )
    model = TeamModel(lineup, levels)
    done = model.lineup([asset("rb", RB, 70.0)], spots=1)
    assert done.places["rb"].role is Role.BENCH
    assert done.unfilled_slots == (RosterSlot.RB, RosterSlot.WR)
    # And one who ties a pick does, with picks short as with picks to spare.
    short = model.lineup([asset("rb", RB, 100.0)], spots=1)
    spare = model.lineup([asset("rb", RB, 100.0)], spots=3)
    assert short.places["rb"].slot is spare.places["rb"].slot is RosterSlot.RB


# ------------------------------------------------------------------ exactness


def _best_seating(
    players: list[tuple[Position, float]],
    slots: list[tuple[RosterSlot, float, float]],
    picks: int,
) -> float:
    """The most that the starting slots can be worth, by trying everything: each slot
    takes a player, a pick while one is left (worth its replacement level), or the
    waiver wire."""

    def best(left: tuple[int, ...], slot_no: int, picks_left: int) -> float:
        if slot_no == len(slots):
            return 0.0
        slot, fallback, waiver = slots[slot_no]
        most = waiver + best(left, slot_no + 1, picks_left)
        if picks_left > 0:
            most = max(most, fallback + best(left, slot_no + 1, picks_left - 1))
        for n in left:
            position, points = players[n]
            if position in slot.eligible:
                rest = tuple(m for m in left if m != n)
                most = max(most, points + best(rest, slot_no + 1, picks_left))
        return most

    return best(tuple(range(len(players))), 0, picks)


def test_the_lineup_is_the_best_one_for_any_mix_of_slots_and_any_number_of_picks() -> None:
    rng = np.random.default_rng(20272)
    kinds = [
        RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.TE, RosterSlot.FLEX,
        RosterSlot.WRRB_FLEX, RosterSlot.REC_FLEX, RosterSlot.SUPER_FLEX,
    ]  # fmt: skip
    positions = [QB, RB, WR, TE]
    no_bench = TeamSettings(absence_rate=0.0)  # so that only starters and slots count
    short_of_picks = 0
    for _ in range(400):
        slots = [kinds[k] for k in rng.integers(0, len(kinds), size=rng.integers(1, 6))]
        # Whole numbers in a narrow range, so that ties are common.
        points = {p: float(rng.integers(10, 50)) for p in positions}
        levels = ReplacementLevels(
            points=points,
            starters={},
            waiver={p: float(rng.integers(0, int(points[p]) + 1)) for p in positions},
        )
        players = [
            (positions[int(rng.integers(0, 4))], float(rng.integers(1, 80)))
            for _ in range(int(rng.integers(0, 7)))
        ]
        model = TeamModel(RosterRequirements.from_slot_list(slots), levels, no_bench)
        team = [asset(f"p{n}", position, points) for n, (position, points) in enumerate(players)]
        with_levels = [
            (
                slot,
                max(levels.of(position) for position in slot.eligible if position in positions),
                max(
                    levels.waiver_of(position)
                    for position in slot.eligible
                    if position in positions
                ),
            )
            for slot in slots
        ]
        for picks in (0, 1, 2, 3, 50):
            expected = _best_seating(players, with_levels, picks)
            seated = model.lineup(team, spots=len(team) + picks)
            assert seated.strength == pytest.approx(expected, abs=1e-6), (slots, players, picks)
            # What is reported adds up to the same number, within the picks there are.
            assert len(seated.open_slots) <= picks
            starters = [place for place in seated.places.values() if place.role is Role.STARTER]
            assert len(starters) + len(seated.open_slots) + len(seated.unfilled_slots) == len(slots)
            short_of_picks += bool(seated.unfilled_slots)
    assert short_of_picks > 300  # the step for too few picks is really exercised


def test_overlapping_flex_slots_seat_the_right_players() -> None:
    # A WR/TE flex next to a RB/WR flex. One slot at a time, best player first, would
    # put the receiver in the WR/TE slot and leave the tight end out.
    lineup = RosterRequirements.from_slot_list([RosterSlot.REC_FLEX, RosterSlot.WRRB_FLEX])
    levels = ReplacementLevels(points={RB: 10.0, WR: 10.0, TE: 10.0}, starters={})
    model = TeamModel(lineup, levels)
    team = [asset("wr", WR, 100.0), asset("te", TE, 90.0), asset("rb", RB, 50.0)]
    seated = model.lineup(team, spots=3)
    assert seated.places["te"].slot is RosterSlot.REC_FLEX
    assert seated.places["wr"].slot is RosterSlot.WRRB_FLEX
    assert seated.places["rb"].role is Role.BENCH


# ------------------------------------------------------------------- bad input


@pytest.mark.parametrize(
    "fields",
    [
        {"points": float("nan")},
        {"points": float("inf")},
        {"spread": -1.0},
        {"upside": -0.5},
        {"upside": float("nan")},
    ],
)
def test_an_asset_with_impossible_numbers_is_refused(fields: dict[str, float]) -> None:
    numbers = {"points": 100.0, "spread": 0.0, "upside": 0.0, **fields}
    with pytest.raises(ValueError, match="of p1"):
        Asset("p1", "P1", RB, **numbers)


@pytest.mark.parametrize(
    "settings",
    [
        {"risk_aversion": -0.1},
        {"upside_appetite": float("nan")},
        {"bench_upside_appetite": float("inf")},
        {"absence_rate": 1.5},
        {"absence_rate": -0.1},
    ],
)
def test_team_settings_are_checked(settings: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="must be"):
        TeamSettings(**settings)


def test_a_roster_longer_than_any_roster_is_refused(model: TeamModel) -> None:
    crowd = [asset(f"p{n}", RB, 1.0) for n in range(MAX_ROSTER + 1)]
    with pytest.raises(ValueError, match="more than"):
        model.strength(crowd, spots=5)


# ------------------------------------------------------------------- breakouts

WIRE = ReplacementLevels(
    points={RB: 100.0, WR: 90.0, TE: 60.0},
    starters={},
    waiver={RB: 70.0, WR: 60.0, TE: 40.0},
    wire_access={RB: 0.1, WR: 1.0},
    spread={RB: 0.5, WR: 0.4},
)


def test_a_bench_player_is_worth_the_chance_that_he_outscores_a_starter() -> None:
    """His season may end above a slot he could fill. That counts as far as a team can
    act on it and as far as the wire would not have had a starter anyway. A slot can
    be bettered once: each backup in turn aims at the weakest slot still unaimed at."""
    model = TeamModel(SMALL, WIRE)
    team = [asset("rb1", RB, 150.0), asset("wr1", WR, 120.0), asset("rb2", RB, 110.0)]
    backs = [asset("rb3", RB, 90.0), asset("rb4", RB, 85.0), asset("rb5", RB, 80.0)]
    lineup = model.lineup([*team, *backs], spots=6)
    # The flex holds the 110-point back: that is the bar for the first back on the
    # bench. His cover for an absent starter counts as far as the wire has none (0.9).
    chance = expected_over(90.0, 0.5 * 90.0, 110.0)
    assert lineup.places["rb3"].worth == pytest.approx(RB_BACKUP * 20.0 * 0.9 + 0.3 * 0.9 * chance)
    # The second aims at the other slot a back can fill, the 150-point starter's.
    second = expected_over(85.0, 0.5 * 85.0, 150.0)
    twice_out = 1 - math.exp(-0.2) * 1.2
    assert lineup.places["rb4"].worth == pytest.approx(twice_out * 15.0 * 0.9 + 0.3 * 0.9 * second)
    # The third has no slot left to better: his cover is all he is worth.
    thrice_out = 1 - math.exp(-0.2) * 1.22
    assert lineup.places["rb5"].worth == pytest.approx(thrice_out * 10.0 * 0.9)
    # A slot held open for a later pick counts its replacement level: that is the bar.
    held = model.lineup([team[0], team[1], asset("rb3", RB, 90.0)], spots=5)
    assert held.open_slots == (RosterSlot.FLEX,)
    assert held.places["rb3"].worth == pytest.approx(
        RB_BACKUP * 20.0 * 0.9 + 0.3 * 0.9 * expected_over(90.0, 45.0, 100.0)
    )
    # Where the wire always has a starter, a spare is worth nothing: neither his cover
    # nor his chance of a big season is anything the wire would not have given.
    spare = model.lineup([*team, asset("wr2", WR, 80.0)], spots=5).places["wr2"]
    assert spare.worth == 0.0
    # The team's own share of what it can act on.
    none = TeamModel(SMALL, WIRE, TeamSettings(breakout_capture=0.0))
    plain = none.lineup([*team, asset("rb3", RB, 90.0)], spots=5).places["rb3"]
    assert plain.worth == pytest.approx(RB_BACKUP * 20.0 * 0.9)


def test_a_starters_lead_counts_as_far_as_such_leads_have_held() -> None:
    """Where projected leads over the replacement level have held only in part, a
    starter counts for that part of his; a player at or under the level is unchanged."""
    settings = TeamSettings(lead_kept={RB: 0.5})
    model = TeamModel(SMALL, LEVELS, settings)
    plain = TeamModel(SMALL, LEVELS)
    team = [asset("rb1", RB, 150.0), asset("wr1", WR, 120.0)]
    assert plain.lineup(team, spots=2).places["rb1"].worth == 150.0
    assert model.lineup(team, spots=2).places["rb1"].worth == 100.0 + 0.5 * 50.0
    assert model.lineup(team, spots=2).places["wr1"].worth == 120.0  # no rule for him
    low = [asset("rb1", RB, 95.0), asset("wr1", WR, 120.0)]
    assert model.lineup(low, spots=2).places["rb1"].worth == 95.0
    assert LEAD_KEPT == {K: 0.55}
    # How far the wire would not replace a player there: all the way where the
    # levels say nothing, a tenth less for backs here, not at all for receivers.
    assert model.scarce(RB) == 1.0
    wired = TeamModel(SMALL, WIRE)
    assert wired.scarce(RB) == pytest.approx(0.9)
    assert wired.scarce(WR) == 0.0
    assert TeamModel(SMALL, WIRE, TeamSettings(count_wire=False)).scarce(WR) == 1.0


def test_absences_can_be_given_per_position() -> None:
    """A position that is never out needs no cover: its backup counts for nothing."""
    settings = TeamSettings(absence={RB: 0.0})
    model = TeamModel(SMALL, LEVELS, settings)
    team = [asset("rb1", RB, 150.0), asset("wr1", WR, 120.0), asset("rb2", RB, 110.0)]
    lineup = model.lineup([*team, asset("rb3", RB, 90.0), asset("wr2", WR, 80.0)], spots=5)
    assert lineup.places["rb3"].worth == 0.0
    assert lineup.places["wr2"].worth == pytest.approx(WR_BACKUP * 20.0)  # the general rate
    assert set(ABSENCE) == {QB, RB, WR, TE, K, Position.DEF}
    assert ABSENCE[Position.DEF] < min(rate for p, rate in ABSENCE.items() if p != Position.DEF)


@pytest.mark.parametrize(
    "settings",
    [{"absence": {RB: 1.5}}, {"absence": {RB: math.nan}}, {"breakout_capture": -0.1},
     {"lead_kept": {RB: 1.5}}, {"lead_kept": {RB: -0.1}}, {"lead_kept": {RB: math.nan}},
     {"breakout_capture": 1.1}, {"breakout_capture": math.nan}],
)  # fmt: skip
def test_the_new_team_settings_are_checked(settings: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="must be"):
        TeamSettings(**settings)


def test_a_bench_holds_only_so_many_and_the_rest_are_let_go(model: TeamModel) -> None:
    """Two bench spots. A team with its receiver slot still open and three backs
    behind its starters will have to let one go to seat a receiver, whether he comes
    from a pick or from the wire: the back worth least counts for nothing."""
    starters = [asset("rb1", RB, 150.0), asset("rb2", RB, 110.0)]
    backs = [asset("rb3", RB, 90.0), asset("rb4", RB, 85.0), asset("rb5", RB, 80.0)]
    two = model.lineup([*starters, *backs[:2]], spots=5)
    assert two.open_slots == (RosterSlot.WR,)
    assert two.places["rb4"].worth == pytest.approx((1 - math.exp(-0.2) * 1.2) * 15.0)
    three = model.lineup([*starters, *backs], spots=5)
    assert (three.open_slots, three.unfilled_slots) == ((), (RosterSlot.WR,))
    assert three.places["rb5"].worth == 0.0
    assert three.places["rb5"].role is Role.BENCH
    # So the third back added nothing, and cost the pick the receiver slot was held for.
    assert three.strength == pytest.approx(two.strength - (90.0 - 60.0))
    # A team that is to end with more players than the league's roster keeps them all.
    roomy = model.lineup([*starters, asset("wr1", WR, 120.0), *backs], spots=6)
    assert roomy.places["rb5"].worth > 0


def test_a_team_is_worth_the_same_in_whatever_order_its_players_are_given() -> None:
    """Players who tie (as starters, on the bench, or for the last bench spot) are
    told apart by player id, not by where they stand in the list: the look ahead
    values a set of players once and reuses it for every order."""
    rng = np.random.default_rng(7)
    slots = RosterRequirements.from_slot_list(
        [RosterSlot.QB, RosterSlot.RB, RosterSlot.RB, RosterSlot.WR, RosterSlot.TE,
         RosterSlot.FLEX, RosterSlot.SUPER_FLEX, *[RosterSlot.BENCH] * 4]
    )  # fmt: skip
    positions = [QB, RB, WR, TE]
    levels = ReplacementLevels(
        points={QB: 30.0, RB: 20.0, WR: 20.0, TE: 10.0},
        starters={},
        waiver={QB: 20.0, RB: 12.0, WR: 12.0, TE: 6.0},
    )
    models = [
        TeamModel(slots, levels),
        TeamModel(
            slots,
            levels,
            TeamSettings(risk_aversion=0.3, upside_appetite=0.2, bench_upside_appetite=0.5),
        ),
    ]
    for trial in range(600):
        model = models[trial % 2]
        # Whole numbers in a narrow range, so that ties are common; the same points
        # with another spread or upside tie in one place and not in another.
        team = [
            asset(
                f"p{n}",
                positions[int(rng.integers(0, 4))],
                float(rng.integers(18, 24)),
                spread=float(rng.choice([0.0, 2.0])),
                upside=float(rng.choice([0.0, 3.0])),
            )
            for n in range(int(rng.integers(2, 15)))
        ]
        spots = len(team) + int(rng.integers(0, 3))
        given = model.strength(team, spots)
        for _ in range(3):
            shuffled = [team[n] for n in rng.permutation(len(team))]
            assert model.strength(shuffled, spots) == pytest.approx(given, abs=1e-9)


def test_of_two_bench_players_worth_the_same_the_one_let_go_does_not_depend_on_the_order() -> None:
    """One bench spot, and a back and a receiver who would count the same on it."""
    slots = RosterRequirements.from_slot_list([RosterSlot.RB, RosterSlot.WR, RosterSlot.BENCH])
    levels = ReplacementLevels(
        points={RB: 100.0, WR: 100.0}, starters={}, waiver={RB: 70.0, WR: 70.0}
    )
    model = TeamModel(slots, levels)
    starters = [asset("rb1", RB, 150.0), asset("wr1", WR, 150.0)]
    back, receiver = asset("pa", RB, 120.0), asset("pb", WR, 120.0)
    one_way = model.lineup([*starters, back, receiver], 3)
    other_way = model.lineup([*starters, receiver, back], 3)
    for lineup in (one_way, other_way):
        assert lineup.places["pa"].worth == 0.0  # let go: the first by player id
        assert lineup.places["pb"].worth > 0.0
    assert one_way.strength == other_way.strength


def test_team_settings_take_both_ends_of_a_share() -> None:
    for end in (0.0, 1.0):
        settings = TeamSettings(
            absence_rate=end, absence={RB: end}, lead_kept={K: end}, breakout_capture=end
        )
        assert settings.absence[RB] == end
    with pytest.raises(ValueError, match="absence_rate must be between 0 and 1"):
        TeamSettings(absence_rate=1.01)
    with pytest.raises(ValueError, match="breakout_capture must be between 0 and 1"):
        TeamSettings(breakout_capture=1.01)
    with pytest.raises(ValueError, match="absence must be between 0 and 1"):
        TeamSettings(absence={RB: 1.01})
    with pytest.raises(ValueError, match="lead_kept must be between 0 and 1"):
        TeamSettings(lead_kept={K: -0.01})


def test_a_lineup_with_no_bench_keeps_no_backup() -> None:
    lineup = RosterRequirements(slots={RosterSlot.RB: 1, RosterSlot.WR: 1, RosterSlot.TE: 0})
    model = TeamModel(lineup, LEVELS)
    backs = [asset("rb1", RB, 150.0), asset("rb2", RB, 120.0)]
    full = model.lineup(backs, 2)
    assert full.places["rb1"].role is Role.STARTER
    # Worth something as a backup anywhere else: here he will be let go for a receiver.
    assert (full.places["rb2"].role, full.places["rb2"].worth) == (Role.BENCH, 0.0)
    assert full.unfilled_slots == (RosterSlot.WR,)
    assert full.strength == 150.0 + 60.0
    # A team that will end with three players has a spot for him.
    roomy = model.lineup(backs, 3)
    assert roomy.places["rb2"].worth > 0
    assert roomy.open_slots == (RosterSlot.WR,)
