"""The advice followed through whole made-up drafts.

Eight to twelve teams, thirteen to eighteen rounds, a usual lineup with four to nine
bench spots. The other teams take the best player left by a market order that leaves
kickers and defenses to their last two rounds, as real drafts do. One team follows the
live advice at every pick, with the odds a prediction would give it: a player far down
the market order is nearly sure to last a turn.

What is checked, from every seat, is the shape of the roster it ends with, the way a
person would judge it: one kicker and one defense, neither taken early, no quarterback
beyond the backup before the last rounds, and a bench of players who might turn into
starters. Nothing in the advice says so by position: it has to come out of the values.

The last rounds are their own case. Everything left then adds a fraction of a point,
and the advice goes by score alone (settling such near ties by roster balance lost
points when replayed on real drafts), so a third quarterback 0.2 ahead of a sixth back
is what comes out. The test pins that he comes only there.
"""

from __future__ import annotations

import dataclasses
import math

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.recommend.live import LIVE_ADVICE, LIVE_TEAM
from ontheclock.recommend.picks import Candidate, advise
from ontheclock.recommend.team import Asset, TeamModel
from ontheclock.valuation.replacement import Demand, replacement_levels

STARTING = [
    RosterSlot.QB,
    RosterSlot.RB,
    RosterSlot.RB,
    RosterSlot.WR,
    RosterSlot.WR,
    RosterSlot.TE,
    RosterSlot.FLEX,
    RosterSlot.K,
    RosterSlot.DEF,
]
SPARE_NOBODY_BENCHES = (Position.K, Position.DEF)
# Position: how many, the best one's points, and how fast they fall off. Enough of
# each for twelve teams and eighteen rounds.
SHAPE = {
    Position.QB: (36, 360.0, 0.965),
    Position.RB: (96, 300.0, 0.955),
    Position.WR: (96, 290.0, 0.962),
    Position.TE: (36, 220.0, 0.93),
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
# The live settings, with a narrower look ahead so that a draft takes about a second:
# the options and the players weighed for later turns are the best few of the sixty
# candidates, not thirty and forty of them.
ADVICE = dataclasses.replace(LIVE_ADVICE, consider=12, look_at=20)
# The advice weighs the best few left at each position: a worse one at the same
# position, further down the market's order, is never the better pick.
WEIGHED_PER_POSITION = 10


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


def team_at(pick: int, teams: int) -> int:
    round_no, place = divmod(pick - 1, teams)
    return place if round_no % 2 == 0 else teams - 1 - place


def open_slots(team: list[Asset], lineup: RosterRequirements) -> dict[RosterSlot, int]:
    left = dict(lineup.slots)
    for asset in sorted(team, key=lambda a: -a.points):
        own = RosterSlot(_known(asset).value)
        if left.get(own, 0) > 0:
            left[own] -= 1
        elif _known(asset) in RosterSlot.FLEX.eligible and left[RosterSlot.FLEX] > 0:
            left[RosterSlot.FLEX] -= 1
        elif left[RosterSlot.BENCH] > 0:
            left[RosterSlot.BENCH] -= 1
    return left


def market_pick(
    left: list[Asset], team: list[Asset], lineup: RosterRequirements, rounds: int
) -> Asset:
    """The best player left by the market's order; a kicker and a defense with the
    team's last two picks, and never a second one."""
    still_open = open_slots(team, lineup)
    needs = [p for p in SPARE_NOBODY_BENCHES if still_open[RosterSlot(p.value)] > 0]
    if rounds - len(team) <= len(needs):
        return next(a for a in left if a.position in needs)
    return next(a for a in left if a.position not in SPARE_NOBODY_BENCHES)


def stays(order: int, picks_until_next: int, others_last_rounds: bool) -> float:
    """Chance a player ``order`` places down the board lasts ``picks_until_next``
    picks: sure when he is far down, a coin flip at the edge."""
    if others_last_rounds:
        return 0.5
    return 0.5 * (1.0 + math.erf((order - picks_until_next) / (3.0 + 0.15 * order)))


def draft(teams: int, rounds: int, seat: int) -> tuple[list[Asset], dict[str, int]]:
    """The roster the advice ends with from ``seat``, and the round of each pick."""
    bench = rounds - len(STARTING)
    lineup = RosterRequirements.from_slot_list([*STARTING, *[RosterSlot.BENCH] * bench])
    left = board()
    rosters: list[list[Asset]] = [[] for _ in range(teams)]
    taken_in_round: dict[str, int] = {}
    for pick in range(1, teams * rounds + 1):
        team = team_at(pick, teams)
        if team != seat:
            choice = market_pick(left, rosters[team], lineup, rounds)
        else:
            mine_later = [
                p for p in range(pick + 1, teams * rounds + 1) if team_at(p, teams) == seat
            ]
            demand = Demand.from_open_slots([open_slots(t, lineup) for t in rosters], lineup)
            levels = replacement_levels(
                ((a.position, a.points) for a in left),
                demand,
                bench_filled=teams * bench - demand.bench,
            )
            round_no = (pick - 1) // teams + 1
            skill = [a for a in left if a.position not in SPARE_NOBODY_BENCHES]
            weighed: dict[Position, int] = {}
            candidates = []
            for asset in sorted(left, key=lambda a: -a.points):
                position = _known(asset)
                weighed[position] = weighed.get(position, 0) + 1
                if weighed[position] > WEIGHED_PER_POSITION:
                    continue
                if not mine_later:
                    candidates.append(Candidate(asset))
                    continue
                gap = mine_later[0] - pick - 1
                if position in SPARE_NOBODY_BENCHES:
                    # Untouched until the others' last two rounds, then going fast.
                    chance = stays(10**6, gap, others_last_rounds=round_no >= rounds - 2)
                else:
                    chance = stays(skill.index(asset), gap, others_last_rounds=False)
                candidates.append(Candidate(asset, 1.0, chance))
            advice = advise(
                TeamModel(lineup, levels, LIVE_TEAM),
                rosters[team],
                candidates,
                spots=rounds,
                later_pick=bool(mine_later),
                settings=ADVICE,
            )
            best = advice.options[0]
            choice = next(a for a in left if a.player_id == best.player_id)
            taken_in_round[choice.player_id] = round_no
        left.remove(choice)
        rosters[team].append(choice)
    assert open_slots(rosters[seat], lineup) == dict.fromkeys(lineup.slots, 0)  # a whole lineup
    return rosters[seat], taken_in_round


# Every seat of the two commonest shapes; the first, a middle and the last seat of the
# others. (The sanity checker covers many more leagues; this is the guard that runs
# with the unit tests.)
EVERY_SEAT = [(8, 13), (12, 15)]
THREE_SEATS = [(10, 14), (10, 16), (12, 18)]
DRAFTS = [(teams, rounds, seat) for teams, rounds in EVERY_SEAT for seat in range(teams)] + [
    (teams, rounds, seat) for teams, rounds in THREE_SEATS for seat in (0, teams // 2, teams - 1)
]


@pytest.mark.parametrize(("teams", "rounds", "seat"), DRAFTS)
def test_following_the_advice_ends_with_a_roster_a_person_would_draft(
    teams: int, rounds: int, seat: int
) -> None:
    mine, taken_in_round = draft(teams, rounds, seat)
    by_position: dict[Position, list[Asset]] = {}
    for asset in mine:
        by_position.setdefault(_known(asset), []).append(asset)
    # One kicker and one defense, and neither in the first eight rounds.
    for position in SPARE_NOBODY_BENCHES:
        assert len(by_position[position]) == 1, [a.name for a in mine]
        assert taken_in_round[by_position[position][0].player_id] >= 9, taken_in_round
    # One backup at a position with one slot, and the rest of the bench where a bench
    # player can come to start: backs and receivers. A quarterback beyond the backup
    # comes only in the last three rounds, where every option adds a fraction of a point.
    quarterbacks = sorted(taken_in_round[a.player_id] for a in by_position[Position.QB])
    assert len(quarterbacks) <= 4, [a.name for a in mine]
    assert all(round_no >= rounds - 2 for round_no in quarterbacks[2:]), quarterbacks
    assert len(by_position[Position.TE]) <= 2, [a.name for a in mine]
    assert len(by_position[Position.RB]) + len(by_position[Position.WR]) >= rounds - 8
