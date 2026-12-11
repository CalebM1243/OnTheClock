"""The advice followed through a whole made-up draft.

Eight teams, thirteen rounds, a usual lineup. The other teams take the best player
left by a market order that leaves kickers and defenses to their last two rounds, as
real drafts do. One team follows the advice at every pick, with the odds a prediction
would give it: a player far down the market order is nearly sure to last a turn.

What is checked is the shape of the roster it ends with, the way a person would judge
it: one kicker and one defense, taken late, and a bench of players who might turn
into starters.
"""

from __future__ import annotations

import math

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.recommend.picks import Candidate, advise
from ontheclock.recommend.team import ABSENCE, Asset, TeamModel, TeamSettings
from ontheclock.valuation.replacement import Demand, replacement_levels

TEAMS, ROUNDS = 8, 13
LINEUP = RosterRequirements.from_slot_list(
    [
        RosterSlot.QB,
        RosterSlot.RB,
        RosterSlot.RB,
        RosterSlot.WR,
        RosterSlot.WR,
        RosterSlot.TE,
        RosterSlot.FLEX,
        RosterSlot.K,
        RosterSlot.DEF,
        *[RosterSlot.BENCH] * 4,
    ]
)
SPARE_NOBODY_BENCHES = (Position.K, Position.DEF)
# Position: how many, the best one's points, and how fast they fall off.
SHAPE = {
    Position.QB: (20, 360.0, 0.965),
    Position.RB: (56, 300.0, 0.955),
    Position.WR: (56, 290.0, 0.962),
    Position.TE: (20, 220.0, 0.93),
    Position.K: (32, 118.0, 0.992),
    Position.DEF: (32, 106.0, 0.988),
}
# What the market takes a position's players against: its own idea of a replacement.
MARKET_BASE = {
    Position.QB: 290.0,
    Position.RB: 150.0,
    Position.WR: 160.0,
    Position.TE: 140.0,
    Position.K: 1e9,
    Position.DEF: 1e9,
}


def board() -> list[Asset]:
    players = []
    for position, (count, best, falls) in SHAPE.items():
        for n in range(count):
            name = f"{position.value}{n + 1}"
            players.append(Asset(name, name, position, round(best * falls**n, 1)))
    # Market order: points over the market's base; kickers and defenses last.
    players.sort(key=lambda a: -(a.points - MARKET_BASE[_known(a)]))
    return players


def _known(asset: Asset) -> Position:
    assert asset.position is not None
    return asset.position


def team_at(pick: int) -> int:
    round_no, place = divmod(pick - 1, TEAMS)
    return place if round_no % 2 == 0 else TEAMS - 1 - place


def open_slots(team: list[Asset]) -> dict[RosterSlot, int]:
    left = dict(LINEUP.slots)
    for asset in sorted(team, key=lambda a: -a.points):
        own = RosterSlot(_known(asset).value)
        if left.get(own, 0) > 0:
            left[own] -= 1
        elif _known(asset) in RosterSlot.FLEX.eligible and left[RosterSlot.FLEX] > 0:
            left[RosterSlot.FLEX] -= 1
        elif left[RosterSlot.BENCH] > 0:
            left[RosterSlot.BENCH] -= 1
    return left


def market_pick(left: list[Asset], team: list[Asset]) -> Asset:
    """The best player left by the market's order; a kicker and a defense with the
    team's last two picks, and never a second one."""
    needs = [p for p in SPARE_NOBODY_BENCHES if open_slots(team)[RosterSlot(p.value)] > 0]
    if ROUNDS - len(team) <= len(needs):
        return next(a for a in left if a.position in needs)
    return next(a for a in left if a.position not in SPARE_NOBODY_BENCHES)


def stays(order: int, picks_until_next: int, others_last_rounds: bool) -> float:
    """Chance a player ``order`` places down the board lasts ``picks_until_next``
    picks: sure when he is far down, a coin flip at the edge."""
    if others_last_rounds:
        return 0.5
    return 0.5 * (1.0 + math.erf((order - picks_until_next) / (3.0 + 0.15 * order)))


@pytest.mark.parametrize("slot", [1, 6])
def test_following_the_advice_ends_with_one_kicker_and_one_defense_taken_late(slot: int) -> None:
    left = board()
    teams: list[list[Asset]] = [[] for _ in range(TEAMS)]
    taken_in_round: dict[str, int] = {}
    settings = TeamSettings(absence=ABSENCE)
    for pick in range(1, TEAMS * ROUNDS + 1):
        team = team_at(pick)
        if team != slot:
            choice = market_pick(left, teams[team])
        else:
            mine_later = [p for p in range(pick + 1, TEAMS * ROUNDS + 1) if team_at(p) == slot]
            levels = replacement_levels(
                ((a.position, a.points) for a in left),
                Demand.from_open_slots([open_slots(t) for t in teams], LINEUP),
                teams=TEAMS,
            )
            round_no = (pick - 1) // TEAMS + 1
            skill = [a for a in left if a.position not in SPARE_NOBODY_BENCHES]
            candidates = []
            for asset in left:
                if not mine_later:
                    candidates.append(Candidate(asset))
                    continue
                gap = mine_later[0] - pick - 1
                if asset.position in SPARE_NOBODY_BENCHES:
                    # Untouched until the others' last two rounds, then going fast.
                    chance = stays(10**6, gap, others_last_rounds=round_no >= ROUNDS - 2)
                else:
                    chance = stays(skill.index(asset), gap, others_last_rounds=False)
                candidates.append(Candidate(asset, 1.0, chance))
            advice = advise(
                TeamModel(LINEUP, levels, settings),
                teams[team],
                candidates,
                spots=ROUNDS,
                later_pick=bool(mine_later),
            )
            best = advice.options[0]
            choice = next(a for a in left if a.player_id == best.player_id)
            taken_in_round[choice.player_id] = round_no
        left.remove(choice)
        teams[team].append(choice)

    mine = teams[slot]
    by_position: dict[Position, list[Asset]] = {}
    for asset in mine:
        by_position.setdefault(_known(asset), []).append(asset)
    # One of each, and neither before the last four rounds.
    for position in SPARE_NOBODY_BENCHES:
        assert len(by_position[position]) == 1, [a.name for a in mine]
        assert taken_in_round[by_position[position][0].player_id] >= ROUNDS - 3, taken_in_round
    # A whole lineup, and a bench of backs and receivers before spares elsewhere.
    assert open_slots(mine) == {slot_: 0 for slot_ in LINEUP.slots}
    assert len(by_position[Position.RB]) + len(by_position[Position.WR]) >= 7
    assert len(by_position[Position.QB]) <= 2
    assert len(by_position[Position.TE]) <= 2
