"""The team model answers what it did before it was made faster (issue 455), bit for bit,
on thousands of random rosters. ``tests/team_reference.py`` holds the old code."""

from __future__ import annotations

import random
from collections import Counter

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.recommend.team import ABSENCE, LEAD_KEPT, Asset, TeamModel, TeamSettings
from ontheclock.valuation.replacement import ReplacementLevels
from tests.team_reference import ReferenceTeamModel

S = RosterSlot
LINEUPS = {
    "standard": [S.QB, S.RB, S.RB, S.WR, S.WR, S.TE, S.FLEX, S.K, S.DEF] + [S.BENCH] * 6,
    "superflex": [S.QB, S.RB, S.WR, S.TE, S.FLEX, S.FLEX, S.SUPER_FLEX] + [S.BENCH] * 5,
    "idp": [S.QB, S.RB, S.WR, S.DL, S.LB, S.DB, S.IDP_FLEX, S.IDP_FLEX] + [S.BENCH] * 3,
    "crossed flexes": [S.RB, S.WR, S.TE, S.WRRB_FLEX, S.REC_FLEX, S.FLEX] + [S.BENCH] * 2,
    "no bench": [S.QB, S.RB, S.WR, S.FLEX, S.K, S.DEF],
}
SEEDS = 500
"""Rosters per lineup: 2,500 over the five."""


def levels(rng: random.Random) -> ReplacementLevels:
    """Levels on a coarse grid, so that players and open slots often tie."""
    points: dict[Position, float] = {}
    waiver: dict[Position, float] = {}
    wire: dict[Position, float] = {}
    spread: dict[Position, float] = {}
    for position in Position:
        if rng.random() < 0.9:  # (now and then a position nobody has)
            points[position] = rng.choice([60.0, 90.0, 100.0, 100.0, 180.0])
            waiver[position] = points[position] - rng.choice([0.0, 30.0, 50.0])
            wire[position] = rng.choice([0.0, 0.25, 1.0])
            spread[position] = rng.choice([0.0, 0.2, 0.4])
    if rng.random() < 0.2:
        wire, spread = {}, {}
    return ReplacementLevels(
        points=points, starters={}, waiver=waiver, wire_access=wire, spread=spread
    )


def settings(rng: random.Random) -> TeamSettings:
    return TeamSettings(
        risk_aversion=rng.choice([0.0, 0.5]),
        upside_appetite=rng.choice([0.0, 0.3]),
        absence=rng.choice([{}, ABSENCE]),
        lead_kept=rng.choice([{}, LEAD_KEPT]),
        count_wire=rng.random() < 0.8,
    )


def player(rng: random.Random, n: int, positions: list[Position]) -> Asset:
    position = None if rng.random() < 0.03 else rng.choice(positions)
    points = rng.choice([rng.uniform(-10.0, 320.0), rng.choice([60.0, 90.0, 100.0, 130.0, 180.0])])
    return Asset(
        f"p{n:02d}",
        f"P{n}",
        position,
        points,
        rng.choice([0.0, 0.0, 10.0, rng.uniform(0.0, 40.0)]),
        rng.choice([0.0, 0.0, 20.0, rng.uniform(0.0, 60.0)]),
    )


@pytest.mark.parametrize("name", LINEUPS)
def test_the_same_answers_as_before(name: str) -> None:
    slots = LINEUPS[name]
    lineup = RosterRequirements.from_slot_list(slots)
    positions = sorted({p for slot in slots if slot.is_starter for p in slot.eligible})
    positions.append(Position.QB if Position.QB not in positions else Position.K)
    seen: Counter[str] = Counter()
    for seed in range(SEEDS):
        rng = random.Random(f"{name} {seed}")  # noqa: S311 - a repeatable test
        chosen_levels, chosen_settings = levels(rng), settings(rng)
        fast = TeamModel(lineup, chosen_levels, chosen_settings)
        old = ReferenceTeamModel(lineup, chosen_levels, chosen_settings)
        players = [player(rng, n, positions) for n in range(rng.randint(1, len(slots) + 6))]
        # Several rosters of the same players on one model, as the look ahead asks
        # for them: what is remembered about a player must not leak between rosters.
        for _ in range(4):
            roster = rng.sample(players, rng.randint(0, len(players)))
            spots = len(roster) + rng.choice([0, 0, 1, 2, len(slots)])
            expected = old.lineup(roster, spots)
            found = fast.lineup(roster, spots)
            assert found == expected, (seed, roster, spots)
            assert list(found.places) == list(expected.places), (seed, roster, spots)
            assert fast.strength(roster, spots) == old.strength(roster, spots), (seed, roster)
            seen["few picks"] += bool(expected.unfilled_slots)
            seen["open slot"] += bool(expected.open_slots)
            seen["no position"] += any(a.position is None for a in roster)
    # The cases the old code treats differently all came up.
    assert min(seen[case] for case in ("few picks", "open slot", "no position")) > 20
