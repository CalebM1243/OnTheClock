"""The most to bid from a plan for the whole roster and budget."""

from __future__ import annotations

import itertools
from collections.abc import Sequence

import numpy as np
import pytest

from ontheclock.backtest.replay import player_key
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.engine import DraftEngine
from ontheclock.recommend import auction as auction_module
from ontheclock.recommend import auction_plan
from ontheclock.recommend.auction import AuctionAdvice, advise_auction
from ontheclock.recommend.auction_plan import Shape, lineup_shape, plan_bids
from ontheclock.recommend.team import Asset, TeamModel
from ontheclock.sanity.leagues import League
from ontheclock.sanity.simulate import Board
from ontheclock.sanity.synthetic import synthetic_rows
from ontheclock.valuation.replacement import ReplacementLevels

QB, RB, WR, TE, K, DEF = (
    Position.QB,
    Position.RB,
    Position.WR,
    Position.TE,
    Position.K,
    Position.DEF,
)
ORDER = (RB, WR, TE, K, DEF, QB)


def roster(**slots: int) -> RosterRequirements:
    return RosterRequirements(slots={RosterSlot[name]: count for name, count in slots.items()})


SIMPLE = roster(QB=1, RB=1, WR=1, BENCH=2)
LEVELS = ReplacementLevels(
    points={RB: 100.0, WR: 100.0, TE: 80.0, QB: 200.0, K: 100.0, DEF: 80.0},
    starters={},
)


def asset(name: str, points: float, position: Position = RB) -> Asset:
    return Asset(player_id=name, name=name, position=position, points=points)


def bids(
    available: Sequence[Asset],
    prices: dict[str, float],
    *,
    mine: Sequence[Asset] = (),
    lineup: RosterRequirements = SIMPLE,
    spots: int = 4,
    money: int = 60,
) -> dict[str, float]:
    result = plan_bids(
        TeamModel(lineup, LEVELS),
        LEVELS,
        mine,
        available,
        prices,
        roster=lineup,
        spots=spots,
        money=money,
        budget_room=2400,
    )
    assert result is not None
    return result


# ------------------------------------------------------------------- the tables


def brute_force(plan: auction_plan._Plan, costs: list[list[int]], money: int) -> float:
    """The best final roster for ``money``, by trying every way to buy and seat."""
    held: list[list[int]] = []
    buys: list[tuple[int, int]] = []
    for index, pos in enumerate(plan.positions):
        held.append([n for n, own in enumerate(pos.held) if own])
        buys += [(index, n) for n, own in enumerate(pos.held) if not own]
    best = -np.inf
    for count in range(plan.spots + 1):
        for bought in itertools.combinations(buys, count):
            if sum(costs[i][n] for i, n in bought) > money:
                continue
            total = 0.0
            flex = [0] * len(ORDER)  # flex or superflex places each position takes
            ways: list[list[tuple[int, float]]] = []
            for index, pos in enumerate(plan.positions):
                chosen = sorted(held[index] + [n for i, n in bought if i == index])
                options = []
                for starters in range(min(len(chosen), pos.starters) + 1):
                    benched = chosen[starters:]
                    if len(benched) > pos.bench:
                        continue
                    value = sum(float(pos.value[n, s]) for s, n in enumerate(chosen[:starters]))
                    value += sum(float(pos.backup[n, d]) for d, n in enumerate(benched))
                    options.append((max(0, starters - pos.base), value))
                ways.append(options)
            for split in itertools.product(*ways):
                flex = [extra for extra, _ in split]
                skill, passers = sum(flex[:3]), flex[5]
                if (
                    flex[3]
                    or flex[4]
                    or passers > plan.shape.superflex
                    or skill + passers > plan.extra
                ):
                    continue
                total = sum(value for _, value in split)
                total -= max(0, skill - plan.shape.flex) * plan.superflex_cost
                best = max(best, total)
    return best


def table_value(plan: auction_plan._Plan, costs: list[list[int]], money: int) -> float:
    """The same from the plan's tables: the best over the last position folded."""
    used = [
        auction_plan._by_use(plan, pos, auction_plan._forward(plan, pos, costs[i])[-1])
        for i, pos in enumerate(plan.positions)
    ]
    others = auction_plan._others(plan, used)
    rb = used[0]
    best = -np.inf
    for extra in range(rb.shape[0]):
        for spots in range(rb.shape[1]):
            line = rb[extra, spots, : money + 1] + others[0][extra][plan.spots - spots, money::-1]
            best = max(best, float(line.max()))
    return best


LINEUPS = [
    roster(QB=1, RB=1, WR=1, TE=1, FLEX=1, BENCH=2),
    roster(QB=1, RB=1, WR=1, SUPER_FLEX=1, BENCH=2),
    roster(QB=2, RB=1, WR=1, FLEX=1, BENCH=2),
    roster(QB=1, RB=2, WR=2, TE=1, K=1, DEF=1, BENCH=1),
    roster(QB=1, RB=1, FLEX=2, SUPER_FLEX=1, BENCH=1),
]


@pytest.mark.parametrize("seed", range(40))
def test_the_tables_find_the_same_best_roster_as_trying_every_one(seed: int) -> None:
    rng = np.random.default_rng(seed)
    lineup = LINEUPS[seed % len(LINEUPS)]
    spots = 3
    players = [
        asset(f"p{n}", float(rng.uniform(60, 320)), ORDER[int(rng.integers(len(ORDER)))])
        for n in range(11)
    ]
    mine = players[:2]
    if seed % 4 == 0:  # more of one position held than the plan would buy
        mine = [asset(f"h{n}", float(rng.uniform(60, 320)), TE) for n in range(4)]
    available = players[2:]
    prices = {a.player_id: float(rng.integers(1, 15)) for a in available}
    shape = lineup_shape(lineup)
    assert shape is not None
    plan = auction_plan._Plan(
        shape, TeamModel(lineup, LEVELS), LEVELS, mine, available, prices, spots, 30
    )
    costs = [auction_plan._costs(plan, pos, np.ones(len(pos.ids))) for pos in plan.positions]
    for money in (0, 9, plan.money):
        assert table_value(plan, costs, money) == pytest.approx(
            brute_force(plan, costs, money), abs=0.01
        )


def test_the_bid_is_the_most_money_that_still_does_as_well_as_passing() -> None:
    """One spot, one open slot, two backs: the better one is affordable at any price he
    is likely to go for, so he is worth every dollar and the other nothing."""
    available = [asset("good", 250.0), asset("fair", 200.0)]
    full = [asset("q", 300.0, QB), asset("w", 200.0, WR)]
    got = bids(available, {"good": 15.0, "fair": 6.0}, mine=full, spots=1, money=100)
    assert got["good"] == pytest.approx(101.0)  # $1 plus all the spare money
    # The worse one is not worth a dollar more than passing: the better one is affordable.
    assert got["fair"] == 0.0


def test_a_bid_falls_when_an_equal_player_is_still_unsold() -> None:
    other = [asset("w1", 220.0, WR), asset("w2", 150.0, WR), asset("q1", 300.0, QB)]
    prices = {"a": 20.0, "b": 20.0, "w1": 25.0, "w2": 8.0, "q1": 15.0}
    alone = bids([asset("a", 260.0), asset("c", 140.0), *other], prices | {"c": 6.0})
    both = bids(
        [asset("a", 260.0), asset("b", 260.0), asset("c", 140.0), *other], prices | {"c": 6.0}
    )
    assert both["a"] < alone["a"]


def test_a_bid_rises_with_money_and_money_with_nothing_else_to_buy_goes_on_him() -> None:
    available = [asset("a", 260.0), asset("b", 200.0), asset("w", 220.0, WR)]
    prices = {"a": 20.0, "b": 10.0, "w": 15.0}
    poor = bids(available, prices, money=20)
    rich = bids(available, prices, money=60)
    assert rich["a"] > poor["a"]
    # The only player left for the only spot: unused money has no value, so all of it.
    mine = [asset("q", 300.0, QB), asset("w9", 200.0, WR)]
    only = bids([asset("a", 260.0)], {"a": 3.0}, mine=mine, spots=1, money=40)
    assert only["a"] == pytest.approx(41.0)


def test_a_full_position_gets_a_backups_bid() -> None:
    available = [asset("a", 260.0), asset("w", 220.0, WR), asset("w2", 180.0, WR)]
    prices = {"a": 20.0, "w": 20.0, "w2": 10.0}
    open_slot = bids(available, prices)
    taken = bids(available, prices, mine=[asset("star", 280.0)], spots=3)
    assert 0 < taken["a"] < open_slot["a"]


def test_the_same_board_always_gives_the_same_bids() -> None:
    available = [asset("a", 260.0), asset("b", 200.0), asset("w", 220.0, WR)]
    prices = {"a": 20.0, "b": 10.0, "w": 15.0}
    assert bids(available, prices) == bids(list(reversed(available)), prices)


def test_no_money_and_players_past_the_candidates() -> None:
    many = [asset(f"r{n:02}", 300.0 - n) for n in range(auction_plan.CANDIDATES + 5)]
    got = bids(many, {a.player_id: 2.0 for a in many}, money=0)
    assert len(got) == auction_plan.CANDIDATES
    # With nothing to spare no bid is over the $1 a spot costs (less than it in part when
    # some draws price a better player within reach).
    assert all(0.0 <= bid <= 1.0 for bid in got.values())


# ------------------------------------------------------------------- where it stops


def test_the_lineups_the_plan_covers() -> None:
    assert lineup_shape(roster(QB=1, RB=2, WR=2, TE=1, FLEX=1, SUPER_FLEX=1, BENCH=5)) == Shape(
        base=(2, 2, 1, 0, 0, 1), flex=1, superflex=1
    )
    assert lineup_shape(roster(QB=1, RB=1, REC_FLEX=1)) is None
    assert lineup_shape(roster(QB=1, RB=1, IDP_FLEX=1)) is None


@pytest.mark.parametrize(
    "change",
    [
        {"spots": 0},
        {"spots": auction_plan.MAX_SPOTS + 1},
        {"money": -1},
        {"budget_room": 0},
        {"roster": roster(QB=1, WRRB_FLEX=1)},
    ],
)
def test_nothing_is_planned_outside_its_reach(change: dict[str, object]) -> None:
    arguments: dict[str, object] = {"roster": SIMPLE, "spots": 4, "money": 10, "budget_room": 200}
    assert (
        plan_bids(TeamModel(SIMPLE, LEVELS), LEVELS, [], [], {}, **(arguments | change))  # type: ignore[arg-type]
        is None
    )


# ------------------------------------------------------------------- the advice


def league_sheet(league: League) -> AuctionAdvice:
    board = Board.from_rows(synthetic_rows())
    engine = DraftEngine(league.context("plan"), player_pool=board.players.values())
    adp = {player_key(e.player_id): e.adp for e in board.adp_table(league).entries}
    advice, *_ = advise_auction(engine, "m1", board.baselines(league), adp=adp)
    return advice


@pytest.mark.parametrize("teams", [12, 14])
def test_a_big_superflex_rooms_first_sheet_is_planned(
    teams: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The most a sheet costs: every candidate, every spot open. The guard's clock is
    off here so that a slow runner can't turn this into the fallback; the test's own
    timeout stands against a hang."""
    monkeypatch.setattr(auction_plan, "TIME_LIMIT", float("inf"))
    seen: list[dict[str, float] | None] = []
    real = auction_plan.plan_bids

    def spy(*args: object, **kwargs: object) -> dict[str, float] | None:
        seen.append(real(*args, **kwargs))  # type: ignore[arg-type]
        return seen[-1]

    monkeypatch.setattr(auction_module, "plan_bids", spy)
    advice = league_sheet(League(teams, "sf", "half", bench=7, auction=True))
    assert seen
    assert seen[0] is not None
    assert advice.options[0].worth > 20
    # The plan for one team never asks more than its money for one player, and putting
    # up is still held to the guards.
    assert all(o.bid_up_to <= advice.max_bid for o in advice.options)
    assert advice.nominate
    assert all(o.worth >= 1 and o.price > o.worth for o in advice.nominate)


def test_a_plan_out_of_time_falls_back_to_the_price_of_a_point(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    league = League(12, "1qb", "ppr", bench=6, auction=True)
    planned = league_sheet(league)
    monkeypatch.setattr(auction_plan, "TIME_LIMIT", -1.0)
    out_of_time = league_sheet(league)
    monkeypatch.setattr(auction_module, "plan_bids", lambda *args, **kwargs: None)
    assert out_of_time == league_sheet(league)
    assert out_of_time != planned
