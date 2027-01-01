"""The most to bid from a plan for the whole roster and budget."""

from __future__ import annotations

import itertools
import threading
import time
from collections.abc import Sequence

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ontheclock.backtest.replay import player_key
from ontheclock.config import Settings
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.engine import DraftEngine
from ontheclock.main import create_app
from ontheclock.recommend import auction as auction_module
from ontheclock.recommend import auction_plan
from ontheclock.recommend.auction import AuctionAdvice, advise_auction
from ontheclock.recommend.auction_plan import Shape, lineup_shape, plan_bids
from ontheclock.recommend.plan_process import PlanProcess, planning_in_a_process
from ontheclock.recommend.team import Asset, TeamModel, chance_needed
from ontheclock.sanity.auction import sale_event
from ontheclock.sanity.leagues import League
from ontheclock.sanity.simulate import Board
from ontheclock.sanity.synthetic import synthetic_rows
from ontheclock.valuation.replacement import ReplacementLevels, expected_over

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
    """The folding and the splits only: both sides read the same worths and costs from the
    plan, so an error in those is for ``test_recommend_auction_golden`` to find."""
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


# ------------------------------------------------------------------- what goes in


def test_a_backup_counts_by_depth_and_by_his_chance_to_break_out() -> None:
    levels = ReplacementLevels(
        points={RB: 150.0},
        starters={},
        waiver={RB: 110.0},
        spread={RB: 0.4},
        wire_access={RB: 0.25},
    )
    model = TeamModel(roster(RB=2, BENCH=4), levels)
    worth = auction_plan._backups(model, levels, RB, [200.0], 4, 4)[0]
    scarce = 0.75
    over = 200.0 - 110.0
    breakout = model.settings.breakout_capture * scarce * expected_over(200.0, 80.0, 1.1 * 150.0)
    for depth, share in enumerate((1.0, 1.0, 0.5, 0.25)):
        needed = chance_needed(model.expected_out(RB), depth)
        assert worth[depth] == pytest.approx(needed * over * scarce + share * breakout, rel=1e-5)
    # Kickers and defenses are never worth a bench place.
    assert not auction_plan._backups(model, levels, K, [200.0], 4, 4).any()
    # Past the room a backup counts for nothing.
    assert not auction_plan._backups(model, levels, RB, [200.0], 4, 2)[0, 2:].any()


def test_the_advice_hands_the_plan_the_room_and_the_teams_money(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    given: list[tuple[dict[str, float], dict[str, object]]] = []

    def spy(*args: object, **kwargs: object) -> None:
        given.append((args[4], kwargs))  # type: ignore[arg-type]

    monkeypatch.setattr(auction_module, "plan_bids", spy)
    monkeypatch.setattr(auction_module, "room_heat", lambda *a, **k: 1.0)
    board = Board.from_rows(synthetic_rows())
    league = League(12, "1qb", "ppr", bench=6, auction=True)
    engine = DraftEngine(league.context("in"), player_pool=board.players.values())
    adp = {player_key(e.player_id): e.adp for e in board.adp_table(league).entries}
    baselines = board.baselines(league)
    engine.apply(sale_event(league.context("in"), 1, "m1", board.players["rb1"], 60))
    advise_auction(engine, "m1", baselines, adp=adp)
    monkeypatch.setattr(auction_module, "room_heat", lambda *a, **k: 1.5)
    advise_auction(engine, "m1", baselines, adp=adp)
    (usual, told), (hot, _) = given
    me = next(t for t in engine.snapshot().teams if t.manager_id == "m1")
    assert (told["spots"], told["money"]) == (me.roster_spots_left, 140 - me.roster_spots_left)
    assert told["budget_room"] == 12 * 200  # the whole budgets, spent money included
    dear = max(usual, key=usual.__getitem__)
    assert hot[dear] - 1 == pytest.approx(1.5 * (usual[dear] - 1))


# ------------------------------------------------------------------- beside other threads


def timed_sheets(count: int, league: League) -> float:
    started = time.monotonic()
    threads = [threading.Thread(target=league_sheet, args=(league,)) for _ in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return time.monotonic() - started


def test_sheets_at_once_and_beside_a_busy_thread_are_all_planned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In a process of its own, as the server runs it: in threads of one process two sheets
    at once ran past the time limit, and one beside a busy thread took 38 s."""
    league = League(12, "sf", "half", bench=7, auction=True)
    planned: list[bool] = []
    real = auction_plan.plan_bids

    def spy(*args: object, **kwargs: object) -> dict[str, float] | None:
        result = real(*args, **kwargs)  # type: ignore[arg-type]
        planned.append(result is not None)
        return result

    monkeypatch.setattr(auction_module, "plan_bids", spy)
    stop = threading.Event()

    def busy() -> None:
        while not stop.is_set():
            sum(range(200))

    with planning_in_a_process():
        timed_sheets(1, league)  # starts the process
        assert timed_sheets(2, league) < 15
        spinner = threading.Thread(target=busy)
        spinner.start()
        try:
            assert timed_sheets(1, league) < 15
        finally:
            stop.set()
            spinner.join()
    assert planned == [True] * 4
    assert auction_plan.set_runner(auction_plan.average_bids) is auction_plan.average_bids


def test_time_running_out_after_a_pair_of_draws_averages_what_is_done(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    available = [asset("a", 260.0), asset("b", 200.0), asset("w", 220.0, WR)]
    prices = {"a": 20.0, "b": 10.0, "w": 15.0}
    monkeypatch.setattr(auction_plan, "DRAWS", 2)
    one_pair = bids(available, prices)
    monkeypatch.setattr(auction_plan, "DRAWS", 8)
    real = auction_plan._draw
    calls: list[int] = []

    def slow_after_one_pair(*args: object) -> object:
        calls.append(1)
        if len(calls) > 2:
            raise auction_plan._OutOfTimeError
        return real(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(auction_plan, "_draw", slow_after_one_pair)
    assert bids(available, prices) == one_pair


def test_the_time_limit_is_read_inside_a_draw(monkeypatch: pytest.MonkeyPatch) -> None:
    folds: list[float] = []
    real = auction_plan._check

    def spy(deadline: float) -> None:
        folds.append(deadline)
        real(deadline)

    monkeypatch.setattr(auction_plan, "_check", spy)
    monkeypatch.setattr(auction_plan, "DRAWS", 2)
    bids([asset("a", 260.0)], {"a": 3.0})
    assert len(folds) > 2 * 12  # every position, twice, and every fold, in each draw


def test_a_lost_plan_process_falls_back_and_the_next_sheet_gets_a_new_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    league = League(12, "1qb", "ppr", bench=6, auction=True)
    with planning_in_a_process() as process:
        first = league_sheet(league)
        pool = process._pool
        assert pool is not None
        for worker in list(pool._processes.values()):
            worker.kill()
            worker.join()
        lost = league_sheet(league)
        assert lost != first  # the price of a point
        assert league_sheet(league) == first


def test_a_plan_that_never_answers_is_given_up() -> None:
    available = [asset("a", 260.0)]
    process = PlanProcess(wait_s=0.0)
    before = auction_plan.set_runner(process)
    try:
        assert (
            plan_bids(
                TeamModel(SIMPLE, LEVELS),
                LEVELS,
                [],
                available,
                {"a": 3.0},
                roster=SIMPLE,
                spots=4,
                money=10,
                budget_room=200,
            )
            is None
        )
    finally:
        auction_plan.set_runner(before)
        process.close()


def test_more_held_at_a_position_than_the_plan_would_buy_are_all_kept() -> None:
    held = [asset(f"te{n}", 150.0 - n, TE) for n in range(6)]
    got = bids([asset("a", 260.0)], {"a": 3.0}, mine=held, spots=2, money=40)
    assert got["a"] > 1  # the roster is still planned, with every one of them on it


def stuck(job: auction_plan.Job) -> None:
    """A plan that never finishes (for a plan process to run)."""
    time.sleep(60)


def test_sheets_waiting_behind_a_stuck_plan_all_fall_back() -> None:
    process = PlanProcess(wait_s=4.0, work=stuck)
    job = auction_plan.Job(None, [], [], [], 1.0)  # type: ignore[arg-type]
    answers: list[object] = []

    def ask() -> None:
        answers.append(process(job))

    threads = [threading.Thread(target=ask) for _ in range(6)]
    for thread in threads:
        thread.start()
        time.sleep(0.2)
    for thread in threads:
        thread.join()
    process.close()
    assert answers == [None] * 6


def test_the_server_plans_in_a_process_of_its_own_while_it_runs() -> None:
    def runner() -> auction_plan.Runner:
        current = auction_plan.set_runner(auction_plan.average_bids)
        auction_plan.set_runner(current)
        return current

    with TestClient(create_app(Settings(environment="test"))):
        assert isinstance(runner(), PlanProcess)
    assert runner() is auction_plan.average_bids


def test_what_a_starter_counts_for_in_a_superflex() -> None:
    """A second quarterback counts his points over the passers' waiver level; a back in
    the superflex counts over the flex's, less what the superflex is worth to a passer:
    the same level in all. (On most boards a passer takes that place with or without the
    player priced, so no bid shows a mistake here.)"""
    lineup = roster(QB=1, RB=1, SUPER_FLEX=1, BENCH=1)
    shape = lineup_shape(lineup)
    assert shape is not None
    available = [asset("q", 300.0, QB), asset("r", 260.0)]
    levels = ReplacementLevels(points={}, starters={}, waiver={QB: 220.0, RB: 110.0})
    plan = auction_plan._Plan(shape, TeamModel(lineup, levels), levels, [], available, {}, 3, 20)
    backs, passers = plan.positions[0], plan.positions[auction_plan._QB]
    assert list(passers.value[0]) == [80.0, 80.0]
    assert backs.value[0, 1] - plan.superflex_cost == 260.0 - 220.0


def test_a_full_position_bids_only_on_a_player_who_would_start() -> None:
    """Room for two backup quarterbacks in a superflex. Letting it grow with those held,
    simulated 14-team rooms ended with six quarterbacks; letting none past it would be a
    cap on the position, and turn down a better passer than any held."""
    lineup = roster(QB=1, RB=1, SUPER_FLEX=1, BENCH=5)
    held = [asset(f"q{n}", 300.0 - n, QB) for n in range(4)]
    prices = {"new": 2.0, "r": 2.0}

    def bid(points: float, count: int) -> float:
        available = [asset("new", points, QB), asset("r", 200.0)]
        return bids(available, prices, mine=held[:count], lineup=lineup, spots=3)["new"]

    assert bid(250.0, 3) > 0  # a third backup's place is there
    assert bid(250.0, 4) == 0.0  # weaker than all four: nothing
    assert bid(380.0, 4) > 0  # he would start


def deep_bench_sheet(
    spots_left: int, *, open_defense: bool = False, bench: int = 12
) -> AuctionAdvice:
    """A team with most of its bench filled (21 men with the usual ``bench``), ``spots_left``
    spots open and $1 for each."""
    league = League(teams=10, lineup="1qb", bench=bench, auction=True)
    board = Board.from_rows(synthetic_rows())
    context = league.context("deep")
    engine = DraftEngine(context, player_pool=board.players.values())
    adp = {player_key(e.player_id): e.adp for e in board.adp_table(league).entries}
    counts = {DEF: 0 if open_defense else 1, K: 1, QB: 2, TE: 2, WR: 7, RB: 7}
    mine = [
        player
        for position, count in counts.items()
        for player in sorted(
            (p for p in board.players.values() if p.position is position),
            key=lambda p: adp.get(p.player_key, 999.0),
        )[:count]
    ][: league.rounds - spots_left]
    paid = league.budget - spots_left - (len(mine) - 1)
    for n, player in enumerate(mine, 1):
        engine.apply(sale_event(context, n, "m1", player, paid if n == 1 else 1))
    sheet = advise_auction(engine, "m1", board.baselines(league), adp=adp)[0]
    assert (sheet.spots_left, sheet.budget_left) == (spots_left, spots_left)
    return sheet


@pytest.mark.parametrize("open_defense", [False, True])
def test_a_bench_too_deep_for_the_plan_still_bids_a_dollar_on_the_best_left(
    open_defense: bool,
) -> None:
    """Every defense left is worth $1 while the slot is open, but only one of them fills a
    spot: the other spot still has nobody planned for it."""
    sheet = deep_bench_sheet(2, open_defense=open_defense)
    rows = [row for row in (*sheet.options, *sheet.unlisted) if row.position is not DEF]
    bid_on = [row.name for row in rows if row.bid_up_to == 1]
    best = sorted((row for row in rows if row.gain > 0), key=lambda row: -row.gain)
    assert bid_on == [row.name for row in best[: 1 if open_defense else 2]]


@pytest.mark.parametrize(("bench", "added"), [(6, 0), (10, 0), (11, 4)])
def test_a_dollar_is_added_only_on_a_bench_deeper_than_the_plan_fills(
    bench: int, added: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In an ordinary league the plan's own bids stand, even where it has a use for fewer
    players than there are spots left (here for none)."""
    monkeypatch.setattr(auction_module, "plan_bids", lambda *args, **kwargs: {})
    sheet = deep_bench_sheet(4, bench=bench)
    assert sum(row.gain > 0 for row in sheet.options) > 4
    assert sum(row.worth >= 1 for row in (*sheet.options, *sheet.unlisted)) == added
