"""Auction advice: the room's likely prices, what a player is worth to a team, the most
to bid and who to put up.

Most tests use two teams with a $100 budget and a lineup of QB, RB, WR and one bench
spot, and four players at each position (the same board as ``test_recommend_live``).
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest

from ontheclock.backtest.replay import player_key
from ontheclock.domain.enums import DraftType, LeagueKind, Platform, Position, RosterSlot
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import DraftContext, Keeper, RosterRequirements
from ontheclock.engine import DraftEngine
from ontheclock.engine.state import MIN_AUCTION_BID, TeamState
from ontheclock.recommend import auction as auction_module
from ontheclock.recommend.auction import (
    AUCTION_OPTIONS,
    NOMINATIONS,
    PRICE_DECAY,
    ROOM_HEAT_LIMITS,
    ROOM_HEAT_POWER,
    SPEND_DOWN,
    SUPERFLEX_PRICE_DECAY,
    AuctionUnavailableError,
    Sale,
    advise_auction,
    advise_auction_team,
    money_shares,
    price_decay,
    price_range,
    room_heat,
    spare,
    spend_down_rate,
)
from ontheclock.recommend.live import AdviceUnavailableError, advise_draft
from ontheclock.recommend.team import Asset, TeamModel
from ontheclock.sanity.leagues import League
from ontheclock.sanity.simulate import Board
from ontheclock.sanity.synthetic import synthetic_rows
from ontheclock.valuation.replacement import ReplacementLevels
from ontheclock.valuation.value import Baseline
from tests.factories import make_context, make_pick, make_player

QB, RB, WR, K = Position.QB, Position.RB, Position.WR, Position.K
LINEUP = [RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.BENCH]
POINTS = {
    "q1": 300.0, "q2": 280.0, "q3": 250.0, "q4": 240.0,
    "r1": 200.0, "r2": 180.0, "r3": 150.0, "r4": 100.0,
    "w1": 190.0, "w2": 170.0, "w3": 140.0, "w4": 90.0,
}  # fmt: skip
POSITION = {"q": QB, "r": RB, "w": WR, "k": K}
BASELINES = [
    Baseline(
        player_id=f"sleeper:{pid}",
        name=pid.upper(),
        position=POSITION[pid[0]],
        points=pts,
        nfl_team="KC" if pid == "q1" else None,
    )
    for pid, pts in POINTS.items()
]
ADP = {
    f"sleeper:{pid}": float(rank)
    for rank, pid in enumerate(sorted(POINTS, key=lambda p: -POINTS[p]), start=1)
}
"""The room drafts by points: the best player first."""
FIXTURES = Path(__file__).parent.parent / "fixtures" / "auction"


def auction(**overrides: Any) -> DraftContext:
    overrides.setdefault("lineup", LINEUP)
    return make_context(
        teams=2,
        rounds=len(overrides["lineup"]),
        draft_type=DraftType.AUCTION,
        budget=100,
        **overrides,
    )


def sold(context: DraftContext, *sales: tuple[str, str, int | None]) -> DraftEngine:
    """An engine on ``context`` with these sales made, in order: (player, team, price)."""
    engine = DraftEngine(context)
    for pick_no, (player_id, manager_id, amount) in enumerate(sales, start=1):
        player = make_player(player_id, POSITION.get(player_id[0]))
        pick = make_pick(context, pick_no, player, manager_id=manager_id, amount=amount)
        engine.apply(PickMade(pick=pick))
    return engine


def asset(player_id: str, points: float, position: Position = RB) -> Asset:
    return Asset(player_id=player_id, name=player_id, position=position, points=points)


@pytest.fixture
def by_the_point(monkeypatch: pytest.MonkeyPatch) -> None:
    """Worth by the team's price of a point, as where the roster plan does not reach (the
    plan has its own tests, ``test_recommend_auction_plan``)."""
    monkeypatch.setattr(auction_module, "plan_bids", lambda *args, **kwargs: None)


@pytest.fixture
def no_spend_down(by_the_point: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """Players valued at the team's own price of a point alone: on this small board a
    team's spare money outruns what its four spots can use from the first sale, so
    tests of that price turn the spend-down off."""
    monkeypatch.setattr(auction_module, "SPEND_DOWN", 0.0)


# ------------------------------------------------------------------- the room's prices


def test_the_spare_money_is_shared_out_by_draft_position() -> None:
    players = [asset("a", 200.0), asset("b", 150.0), asset("c", 100.0)]
    shares = money_shares(players, {"a": 1.0, "b": 2.0, "gone": 0.5}, pool=2)
    scale = PRICE_DECAY * 2
    first, second = math.exp(-1 / scale), math.exp(-2 / scale)
    # Over the players still unsold only; one on no ADP list has no share.
    assert shares == pytest.approx({"a": first / (first + second), "b": second / (first + second)})
    assert money_shares(players, {}, pool=2) == {}


@pytest.mark.parametrize("auction_no", [0, 1])
def test_the_prices_match_what_real_auction_rooms_paid(auction_no: int) -> None:
    """Two published expert auctions: each player's winning bid against his draft
    position on Sleeper's list for the format (see the fixture's ``about``)."""
    data = json.loads((FIXTURES / "cbs_salary_cap.json").read_text())["auctions"][auction_no]
    rows = data["players"]
    players = [asset(str(n), 0.0) for n in range(len(rows))]
    adp = {str(n): adp for n, (adp, _, _) in enumerate(rows)}
    shares = money_shares(players, adp, pool=data["teams"] * data["spots"])
    spent = data["spent"] - data["sold"]  # above $1 a player
    price = {key: 1 + spent * share for key, share in shares.items()}
    # Within the drafted part of the list, players not bought count as $1.
    errors = [
        price[str(n)] - max(bid, 1)
        for n, (adp_value, _, bid) in enumerate(rows)
        if adp_value <= 250
    ]
    assert math.sqrt(sum(e * e for e in errors) / len(errors)) < 2.25  # of a $100 budget
    defenses = [price[str(n)] for n, (_, position, _) in enumerate(rows) if position == "DEF"]
    assert all(one < 2.0 for one in defenses)


ONE_QB = [RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.FLEX]
SUPERFLEX = [RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.SUPER_FLEX]
TWO_QB = [RosterSlot.QB, RosterSlot.QB, RosterSlot.RB, RosterSlot.WR]


def curve_error(fmt: str, decay: float) -> float:
    """How far the price model at ``decay`` is from what real Sleeper rooms of format
    ``fmt`` paid (``sleeper_rooms.json``: price over $1, per dollar of spare money per
    spot, by list place over roster spots): root mean square over the players."""
    bins = json.loads((FIXTURES / "sleeper_rooms.json").read_text())["formats"][fmt]["bins"]
    pool = 180  # any size: the curve is per roster spot
    players = [asset(str(n), 0.0) for n in range(1, 2 * pool + 1)]
    shares = money_shares(players, {p.player_id: float(p.player_id) for p in players}, pool, decay)
    error = sum(n * (y - pool * shares[str(max(1, round(x * pool)))]) ** 2 for x, y, n in bins)
    return math.sqrt(error / sum(n for _, _, n in bins))


@pytest.mark.parametrize(
    ("fmt", "lineup", "other"),
    [("1qb", ONE_QB, SUPERFLEX_PRICE_DECAY), ("sf", SUPERFLEX, PRICE_DECAY)],
)
def test_the_prices_match_what_real_sleeper_rooms_paid(
    fmt: str, lineup: list[RosterSlot], other: float
) -> None:
    """1,562 one-QB and 1,162 superflex real Sleeper redraft auctions, 2024 to 2026."""
    own = price_decay(RosterRequirements(slots=dict.fromkeys(lineup, 1)))
    assert curve_error(fmt, own) < 0.09
    # The other format's decay is well off: superflex rooms really do spread their
    # money flatter.
    assert curve_error(fmt, other) > 1.5 * curve_error(fmt, own)


def test_the_decay_is_flatter_where_two_quarterbacks_can_start() -> None:
    def roster(lineup: list[RosterSlot]) -> RosterRequirements:
        slots: dict[RosterSlot, int] = {}
        for slot in lineup:
            slots[slot] = slots.get(slot, 0) + 1
        return RosterRequirements(slots=slots)

    assert price_decay(roster(ONE_QB)) == PRICE_DECAY
    assert price_decay(roster(SUPERFLEX)) == price_decay(roster(TWO_QB)) == SUPERFLEX_PRICE_DECAY
    assert SUPERFLEX_PRICE_DECAY > PRICE_DECAY
    assert price_decay(None) == PRICE_DECAY


def test_a_superflex_room_pays_less_for_the_first_players() -> None:
    one_qb, *_ = advise_auction(DraftEngine(auction(lineup=ONE_QB)), "m1", BASELINES, adp=ADP)
    superflex, *_ = advise_auction(DraftEngine(auction(lineup=SUPERFLEX)), "m1", BASELINES, adp=ADP)
    first = min(ADP, key=ADP.__getitem__)
    price = {o.player_id: o.price for o in one_qb.options}
    flatter = {o.player_id: o.price for o in superflex.options}
    assert flatter[first] < price[first]


def test_late_picks_go_for_a_dollar_or_two_and_the_first_for_about_a_quarter_budget() -> None:
    """A 12-team league of 15-player rosters with $200 each, before anyone is sold."""
    players = [asset(str(n), 0.0) for n in range(1, 301)]
    shares = money_shares(players, {str(n): float(n) for n in range(1, 301)}, pool=12 * 15)
    price = {key: 1 + 12 * (200 - 15) * share for key, share in shares.items()}
    assert 45 <= price["1"] <= 65
    assert price["150"] <= 2.5  # where kickers and defenses go
    assert price["200"] < 1.5
    assert list(price.values()) == sorted(price.values(), reverse=True)


def test_prices_fall_when_the_room_overspends_and_rise_when_it_holds_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The money left, at the same heat (the room's heat is tested on its own below).
    monkeypatch.setattr(auction_module, "room_heat", lambda *args, **kwargs: 1.0)
    context = auction()
    dear = sold(context, ("r1", "m1", 90), ("q1", "m2", 60))
    cheap = sold(context, ("r1", "m1", 20), ("q1", "m2", 10))
    expensive, *_ = advise_auction(dear, "m1", BASELINES, adp=ADP)
    bargain, *_ = advise_auction(cheap, "m1", BASELINES, adp=ADP)
    assert expensive.room_money < bargain.room_money
    price = {o.player_id: o.price for o in expensive.options}
    for option in bargain.options:
        assert option.price >= price[option.player_id]
    assert any(option.price > price[option.player_id] for option in bargain.options)


# ------------------------------------------------------------------- the room's heat

HEAT_ADP = {"a": 1.0, "b": 2.0, "c": 3.0, "d": 4.0}


def heat(*sales: Sale, budget: int = 100) -> float:
    """Two teams of four spots, ``budget`` each, buying off ``HEAT_ADP``."""
    return room_heat(sales, HEAT_ADP, teams=2, budget=budget, roster_size=4)


def first_price(budget: int = 100) -> float:
    """What the prices say for "a", sold first: $1 plus his share of the spare money."""
    weights = [math.exp(-place / (PRICE_DECAY * 2 * 4)) for place in HEAT_ADP.values()]
    return 1 + 2 * (budget - 4) * weights[0] / sum(weights)


def test_a_room_that_pays_the_prices_has_no_heat() -> None:
    assert heat() == 1.0  # nothing sold yet
    # "a" sold for what his price says, give or take the rounding.
    assert heat(Sale("m1", "a", round(first_price()))) == pytest.approx(1.0, abs=0.01)


def test_a_room_that_pays_over_the_prices_runs_hot_and_one_that_pays_under_cold() -> None:
    price = first_price()
    over = heat(Sale("m1", "a", round(price) + 20))
    under = heat(Sale("m1", "a", round(price) - 20))
    assert over > 1 > under
    # One team's budget is added to both sums, so one sale moves it only so far: $20
    # over on a $100 budget is at most 20% hotter before the power.
    assert over < 1.2**ROOM_HEAT_POWER
    # It grows with every sale that keeps paying over.
    second = heat(Sale("m1", "a", round(price) + 20), Sale("m2", "b", 60))
    assert second > over


def test_keepers_unlisted_players_and_missing_prices_do_not_set_the_heat() -> None:
    price = first_price()
    assert heat(Sale("m1", "a", 90, keeper=True)) == 1.0
    assert heat(Sale("m1", "zz", 90)) == 1.0  # on no list
    assert heat(Sale("m1", "a", None)) == 1.0
    # A kept player's price still leaves his team less money, so the next sale's
    # price is lower and the same amount paid for it is hotter.
    kept = heat(Sale("m1", "c", 60, keeper=True), Sale("m2", "a", round(price)))
    assert kept > heat(Sale("m2", "a", round(price)))
    # So does a player on no list.
    assert heat(Sale("m1", "zz", 60), Sale("m2", "a", round(price))) > heat(
        Sale("m2", "a", round(price))
    )


def test_no_sale_is_priced_over_what_any_team_can_bid() -> None:
    # Both teams have kept a player for $90: each has $10 for three spots, so neither
    # can bid more than $8, though "a"'s share of their $14 spare (over "a" and "d",
    # the two left on the list) is more.
    spent = (Sale("m1", "b", 90, keeper=True), Sale("m2", "c", 90, keeper=True))
    weights = [math.exp(-HEAT_ADP[key] / (PRICE_DECAY * 2 * 4)) for key in ("a", "d")]
    assert 1 + 14 * weights[0] / sum(weights) > 8
    # Paying the $8 the room could pay is paying the price: no heat.
    assert heat(*spent, Sale("m1", "a", 8)) == pytest.approx(1.0, abs=1e-9)


def test_the_heat_stays_within_its_limits() -> None:
    low, high = ROOM_HEAT_LIMITS
    assert heat(Sale("m1", "a", 99), Sale("m2", "b", 99)) <= high
    assert heat(Sale("m1", "a", 0), Sale("m2", "b", 0), budget=5) >= low
    assert room_heat([Sale("m1", "a", 50)], HEAT_ADP, teams=2, budget=0, roster_size=4) == 1.0


def test_a_room_that_paid_over_the_prices_is_priced_over_them_for_the_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context = auction()
    hot = sold(context, ("r1", "m1", 90), ("q1", "m2", 60))
    cold = sold(context, ("r1", "m1", 20), ("q1", "m2", 10))
    hot_sheet, *_ = advise_auction(hot, "m1", BASELINES, adp=ADP)
    cold_sheet, *_ = advise_auction(cold, "m1", BASELINES, adp=ADP)
    assert hot_sheet.room_heat > 1 > cold_sheet.room_heat
    monkeypatch.setattr(auction_module, "room_heat", lambda *args, **kwargs: 1.0)
    usual, *_ = advise_auction(hot, "m1", BASELINES, adp=ADP)
    assert usual.room_heat == 1.0
    price = {o.player_id: o.price for o in usual.options}
    assert all(o.price >= price[o.player_id] for o in hot_sheet.options)
    assert any(o.price > price[o.player_id] for o in hot_sheet.options)
    # Never past what another team can bid.
    assert all(o.price <= hot_sheet.others_max_bid for o in hot_sheet.options)


def heated_drains(sheet: Any) -> list[str]:
    """The players the drain rule would put up if it read the heated prices: priced $3
    or more, over their worth, and adding as much as the best player priced at $1."""
    spot = max((o.gain for o in sheet.options if o.price <= 1), default=0.0)
    return sorted(
        o.player_id
        for o in sheet.options
        if o.price >= 3 and o.worth >= 1 and o.price > o.worth and o.gain >= spot
    )


@pytest.mark.usefixtures("by_the_point")
@pytest.mark.parametrize(
    "sales",
    [
        (("q1", "m1", 20),),
        (("r1", "m1", 30),),
        (("q1", "m1", 20), ("r1", "m2", 30)),
        # Cooled, two passers go for less than they are worth to m1; heated, a back
        # goes for more. Neither changes who to put up.
        (("r1", "m2", 50),),
        (("q1", "m1", 50), ("w1", "m2", 20)),
    ],
)
def test_players_to_put_up_are_chosen_at_the_usual_prices(
    monkeypatch: pytest.MonkeyPatch, sales: tuple[tuple[str, str, int], ...]
) -> None:
    """In simulated auctions that ran hot, reading the heated prices put up kickers and
    tight ends nobody bid on, and the team kept them at $1: so the heat moves the
    likely prices and not the players to put up."""
    engine = sold(auction(), *sales)

    def sheet_at(heat: float) -> Any:
        monkeypatch.setattr(auction_module, "room_heat", lambda *args, **kwargs: heat)
        sheet, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
        return sheet

    usual = sorted(o.player_id for o in sheet_at(1.0).nominate)
    assert usual
    differs = False
    for heat in (0.5, 0.6, 0.8, 1.25, 1.5, 1.8, 2.0):
        sheet = sheet_at(heat)
        assert sorted(o.player_id for o in sheet.nominate) == usual
        differs = differs or heated_drains(sheet) != usual
    # The heated prices would have put up someone else at some heat: the test has teeth.
    assert differs


def test_the_heat_scales_every_price_over_a_dollar() -> None:
    players = [asset(f"p{n}", 200.0 - n) for n in range(1, 13)]
    teams = [
        TeamState(
            manager_id=m, entries=(), position_counts={}, open_slots={}, open_starters=2,
            roster_spots_left=4, budget_spent=0, budget_left=100, max_bid=97,
        )
        for m in ("m1", "m2")
    ]  # fmt: skip
    model = TeamModel(auction().roster, ReplacementLevels(points={}, starters={}))

    def prices(heat: float) -> dict[str, int]:
        sheet = advise_auction_team(
            model, model.levels, [], players, teams, teams[0],
            adp={f"p{n}": float(n) for n in range(1, 13)}, pool=8, heat=heat,
        )  # fmt: skip
        assert sheet.room_heat == heat
        return {o.player_id: o.price for o in sheet.options}

    usual, hot = prices(1.0), prices(1.5)
    scaled = {key: 1 + 1.5 * (price - 1) for key, price in usual.items()}
    assert any(1 < want < 97 for want in scaled.values())
    for key, want in scaled.items():
        # Capped at what the other team can bid.
        assert hot[key] == (pytest.approx(want, abs=1) if want < 97 else 97)


# ------------------------------------------------------------------ worth to a team


@pytest.mark.usefixtures("no_spend_down")
def test_an_empty_team_in_an_even_room_is_worth_what_its_starters_cost_in_points() -> None:
    advice, levels, unknown, stray = advise_auction(
        DraftEngine(auction()), "m1", BASELINES, adp=ADP
    )
    assert (unknown, stray) == ((), 0)
    assert (advice.budget_left, advice.spots_left, advice.max_bid) == (100, 4, 97)
    assert advice.room_money == 2 * (100 - 4)
    # The NFL team comes from the projections, for the panel.
    teams = {o.player_id: o.nfl_team for o in advice.options}
    assert (teams["sleeper:q1"], teams["sleeper:q2"]) == ("KC", None)
    # Everyone has as much money per spot as the room: the team's price of a point is
    # the room's.
    assert advice.my_dollars_per_point == advice.dollars_per_point > 0
    worth = {o.player_id: o for o in advice.options}
    # The replacement back (r3, 150) is worth his $1 and nothing more to a starting
    # slot; r1 adds 50 points over him.
    assert levels.of(RB) == 150.0
    assert worth["sleeper:r1"].gain >= 50.0
    assert worth["sleeper:r1"].worth >= round(1 + advice.dollars_per_point * 50)
    assert worth["sleeper:q1"].worth > worth["sleeper:q2"].worth > worth["sleeper:q3"].worth
    ranked = [o.worth for o in advice.options]
    assert ranked == sorted(ranked, reverse=True)


@pytest.mark.usefixtures("no_spend_down")
def test_a_team_with_more_money_per_spot_pays_more_per_point() -> None:
    engine = sold(auction(), ("r1", "m1", 80), ("q1", "m2", 5))
    rich, *_ = advise_auction(engine, "m2", BASELINES, adp=ADP)
    poor, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    # Each team's price of a point is a room's with its money per spot; the price it
    # has to beat is set by the other's.
    assert rich.my_dollars_per_point == poor.dollars_per_point
    assert poor.my_dollars_per_point == rich.dollars_per_point
    assert rich.my_dollars_per_point > poor.my_dollars_per_point
    # The same receiver fills each team's open WR slot, so he is worth more to the
    # team with the money.
    worth = {o.player_id: o.worth for o in rich.options}
    for option in poor.options:
        if option.player_id == "sleeper:w1":
            assert option.worth < worth["sleeper:w1"]


@pytest.mark.usefixtures("no_spend_down")
def test_a_bench_player_is_worth_little_once_the_lineup_is_full() -> None:
    engine = sold(auction(), ("q1", "m1", 30), ("r1", "m1", 30), ("w1", "m1", 30))
    advice, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    assert advice.spots_left == 1
    worth = {o.player_id: o for o in advice.options}
    before, *_ = advise_auction(DraftEngine(auction()), "m1", BASELINES, adp=ADP)
    starter = {o.player_id: o.worth for o in before.options}
    # r2 would start on an empty team; behind r1 he is a backup.
    assert worth["sleeper:r2"].worth < starter["sleeper:r2"]
    assert worth["sleeper:r2"].worth <= advice.max_bid


def test_with_no_spot_to_spare_only_a_player_for_an_open_slot_is_worth_anything() -> None:
    # One spot left and the QB slot open: anyone but a passer leaves it empty.
    engine = sold(auction(), ("r1", "m1", 30), ("w1", "m1", 30), ("r2", "m1", 20))
    advice, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    assert advice.spots_left == 1
    by_position: dict[Position, list[int]] = {}
    for option in advice.options:
        assert option.position is not None
        by_position.setdefault(option.position, []).append(option.bid_up_to)
    # Every passer is worth the $1 the slot costs at least, even one a later sale could
    # better; nobody else is worth a bid.
    assert by_position[QB]
    assert min(by_position[QB]) >= 1
    assert set(by_position[RB] + by_position[WR]) == {0}
    assert all(option.position is QB for option in advice.nominate)


# ------------------------------------------------------------------ money left over


def test_the_spend_down_price_lets_the_money_buy_the_best_players_for_the_spots_twice() -> None:
    assert SPEND_DOWN == 2.0
    # The two best of the players the team can use add 10 and 5 points: $30 to spare
    # buys them twice over at $4 a point. Players who add nothing don't count.
    assert spend_down_rate(30, 2, [5.0, -3.0, 10.0, 1.0, 0.0]) == pytest.approx(4.0)
    assert spend_down_rate(30, 5, [10.0, 5.0, -5.0]) == pytest.approx(4.0)
    assert spend_down_rate(0, 2, [10.0, 5.0]) == 0.0
    assert spend_down_rate(30, 2, [0.0, -1.0]) == 0.0
    assert spend_down_rate(30, 0, [10.0]) == 0.0


@pytest.mark.usefixtures("by_the_point")
def test_money_to_spare_at_the_last_spot_goes_on_the_best_player_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # m1 has its lineup, one bench spot and $10 left: kept, the money buys nothing.
    engine = sold(auction(), ("q1", "m1", 30), ("r1", "m1", 30), ("w1", "m1", 30))
    advice, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    assert (advice.budget_left, advice.spots_left, advice.max_bid) == (10, 1, 10)
    best = max(advice.options, key=lambda o: o.gain)
    assert best.gain > 0
    assert advice.my_dollars_per_point == pytest.approx(SPEND_DOWN * 9 / best.gain, abs=1e-3)
    assert best.bid_up_to == advice.max_bid
    # Without the spend-down the same player is worth only a few dollars to the bench.
    monkeypatch.setattr(auction_module, "SPEND_DOWN", 0.0)
    before, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    worth = {o.player_id: o.bid_up_to for o in before.options}
    assert worth[best.player_id] < advice.max_bid
    assert before.my_dollars_per_point < advice.my_dollars_per_point


@pytest.mark.usefixtures("by_the_point")
def test_bids_on_the_best_players_for_the_open_spots_add_up_to_the_money_left() -> None:
    # Two spots open and $40 to spare: the bids on the two best players the team can
    # use come to its money (less rounding), whatever it already holds.
    engine = sold(auction(), ("q1", "m1", 29), ("r1", "m1", 29), ("w2", "m2", 50))
    advice, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    assert (advice.budget_left, advice.spots_left) == (42, 2)
    two = sorted(advice.options, key=lambda o: -o.gain)[:2]
    assert sum(o.bid_up_to for o in two) >= advice.budget_left - advice.spots_left


@pytest.mark.usefixtures("by_the_point")
def test_with_only_starting_slots_open_only_players_who_fill_one_set_the_price(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # One spot left and the QB slot open: only the passers' gains count.
    engine = sold(auction(), ("r1", "m1", 30), ("w1", "m1", 30), ("r2", "m1", 20))
    counted: list[list[float]] = []
    real = auction_module.spend_down_rate

    def spy(money: int, spots: int, gains: Iterable[float]) -> float:
        counted.append(list(gains))
        return real(money, spots, counted[-1])

    monkeypatch.setattr(auction_module, "spend_down_rate", spy)
    advice, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    passers = sorted(o.gain for o in advice.options if o.position is QB)
    others = [o for o in advice.options if o.position is not QB]
    assert others  # backs and receivers were valued, and left out
    assert sorted(round(gain, 2) for gain in counted[-1]) == passers


@pytest.mark.usefixtures("by_the_point")
def test_early_in_a_twelve_team_auction_the_spend_down_changes_no_bid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    league = League(teams=12, auction=True)
    board = Board.from_rows(synthetic_rows())
    engine = DraftEngine(league.context("spend-down"), player_pool=board.players.values())
    adp = {player_key(e.player_id): e.adp for e in board.adp_table(league).entries}
    baselines = board.baselines(league)
    advice, *_ = advise_auction(engine, "m1", baselines, adp=adp)
    assert advice.spots_left == league.rounds
    monkeypatch.setattr(auction_module, "SPEND_DOWN", 0.0)
    assert advise_auction(engine, "m1", baselines, adp=adp)[0] == advice


def test_only_players_the_team_could_keep_are_put_up() -> None:
    # Whoever puts a player up bids $1 for him: only players worth that much to the team.
    engine = sold(auction(), ("r1", "m1", 30), ("w1", "m1", 30), ("r2", "m1", 20))
    advice, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    assert advice.nominate
    worthless = {o.player_id for o in advice.options if o.worth == 0}
    assert worthless
    assert all(o.player_id not in worthless and o.worth >= 1 for o in advice.nominate)


@pytest.mark.usefixtures("by_the_point")
def test_nobody_is_put_up_who_adds_less_than_the_best_player_left_at_a_dollar() -> None:
    # One spot left. The room would pay plenty for the spare passers, but if nobody
    # bids, whoever put a player up keeps him at $1, in the spot a back the room leaves
    # at $1 could fill. That back adds more than q3 or q4 would, so only q2 is put up
    # of the three.
    back = Baseline(player_id="sleeper:r9", name="R9", position=RB, points=160.0)
    engine = sold(auction(), ("q1", "m1", 30), ("r1", "m1", 30), ("w1", "m1", 30))
    advice, *_ = advise_auction(engine, "m1", [*BASELINES, back], adp={**ADP, "sleeper:r9": 99.0})
    cheap = next(o for o in advice.options if o.player_id == "sleeper:r9")
    assert cheap.price == 1
    assert cheap.gain > 0
    put_up = {o.player_id for o in advice.nominate}
    assert "sleeper:q2" in put_up
    assert put_up.isdisjoint({"sleeper:q3", "sleeper:q4"})
    assert all(o.gain >= cheap.gain for o in advice.nominate)


def test_a_kicker_drafted_late_goes_for_a_dollar_however_many_points_he_brings() -> None:
    lineup = [RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.K, RosterSlot.BENCH]
    kickers = [
        Baseline(player_id=f"sleeper:k{n}", name=f"K{n}", position=K, points=points)
        for n, points in enumerate((150.0, 140.0, 130.0), start=1)
    ]
    late = {f"sleeper:k{n}": 150.0 + n for n in (1, 2, 3)}
    advice, *_ = advise_auction(
        DraftEngine(auction(lineup=lineup)), "m1", [*BASELINES, *kickers], adp={**ADP, **late}
    )
    price = {o.player_id: o.price for o in advice.options}
    assert price["sleeper:k1"] == price["sleeper:k3"] == 1


def test_a_teammate_with_no_projection_counts_at_replacement_and_is_named() -> None:
    nowhere = Baseline(player_id="sleeper:x1", name="X1", position=None, points=500.0)
    engine = sold(auction(), ("r9", "m1", 10))
    advice, levels, unknown, _ = advise_auction(engine, "m1", [*BASELINES, nowhere], adp=ADP)
    assert unknown == ("Player r9",)
    # He holds the RB slot at the replacement level: r1 adds less than to an empty
    # team, and more than over the replacement alone (r9 moves to the bench).
    worth = {o.player_id: o for o in advice.options}
    empty, *_ = advise_auction(DraftEngine(auction()), "m1", BASELINES, adp=ADP)
    alone = {o.player_id: o.gain for o in empty.options}
    assert POINTS["r1"] - levels.of(RB) < worth["sleeper:r1"].gain < alone["sleeper:r1"]
    # A player with no position plays nowhere: he is not offered.
    assert "sleeper:x1" not in worth


# --------------------------------------------------------------- bids and nominations


def test_the_most_to_bid_is_never_more_than_the_team_can_bid() -> None:
    engine = sold(auction(), ("q1", "m1", 95))
    advice, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    # $5 left and 3 spots to fill: $3 at most for the next player.
    assert (advice.budget_left, advice.spots_left, advice.max_bid) == (5, 3, 3)
    assert all(o.bid_up_to == min(o.worth, 3) for o in advice.options)
    # Its few dollars a spot are worth little against the other team's money.
    assert advice.my_dollars_per_point < advice.dollars_per_point
    # A team with all the money left: its worth runs past what it can bid.
    rich = sold(auction(), ("q1", "m1", 1), ("r1", "m1", 1), ("q2", "m2", 40))
    advice, *_ = advise_auction(rich, "m1", BASELINES, adp=ADP)
    assert advice.max_bid == 97
    assert all(o.bid_up_to == min(o.worth, 97) for o in advice.options)


def test_no_player_goes_for_more_than_another_team_can_bid() -> None:
    # m2 has $3 left for three spots: it can bid $1 at most, so whatever m1 wants it
    # gets for $1 (and the panel says the others can bid no more).
    engine = sold(auction(), ("q1", "m1", 20), ("q2", "m2", 97))
    advice, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    assert advice.others_max_bid == 1
    assert {o.price for o in advice.options} == {1}
    assert advice.nominate == ()  # nothing drains a team with no money
    assert advice.dollars_per_point == 0.0  # the others have no money above $1
    # This team's money still buys points: it values players as a room of teams as
    # rich as itself would.
    assert advice.my_dollars_per_point > 0
    worth = {o.player_id: o.worth for o in advice.options}
    assert worth["sleeper:r1"] > 1


def test_a_full_roster_has_nothing_to_buy() -> None:
    engine = sold(auction(), ("q1", "m1", 40), ("r1", "m1", 30), ("w1", "m1", 20), ("q2", "m1", 10))
    advice, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    assert (advice.spots_left, advice.max_bid, advice.options, advice.nominate) == (0, 0, (), ())
    assert advice.my_dollars_per_point == 0.0


def full_team_sheet(leftover: int) -> Any:
    """The advice to m2, one spot from empty, while m1 is full with ``leftover`` dollars."""
    last = 100 - 40 - 30 - 20 - leftover
    engine = sold(
        auction(), ("q1", "m1", 40), ("r1", "m1", 30), ("w1", "m1", 20), ("q2", "m1", last)
    )
    advice, *_ = advise_auction(engine, "m2", BASELINES, adp=ADP)
    return advice


def test_a_full_team_s_leftover_money_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    # The last sale's price differs between the two, so hold the heat still (next test).
    monkeypatch.setattr(auction_module, "room_heat", lambda *args, **kwargs: 1.0)
    rich, broke = full_team_sheet(9), full_team_sheet(0)
    assert rich.room_money == broke.room_money == 100 - len(LINEUP)
    assert rich == broke


def test_a_full_team_s_leftover_money_does_not_set_the_heat() -> None:
    """What the later sales "should" have cost counts only money that can be spent."""
    filled = [Sale("m1", "a", 5), Sale("m1", "b", 5), Sale("m1", "c", 5), Sale("m1", "d", 5)]

    def heat_after(budget_of_m1_left: int) -> float:
        spent = 100 - budget_of_m1_left - 15
        sales = [*filled[:3], Sale("m1", "d", spent), Sale("m2", "e", 40)]
        adp = {key: float(rank) for rank, key in enumerate(("e", "f", "g"), start=1)}
        return room_heat(sales, adp, teams=2, budget=100, roster_size=4)

    # m1's four players are on no list, so only the price of the fifth sale can differ.
    assert heat_after(60) == heat_after(0)


TWO_PASSERS = [RosterSlot.QB, RosterSlot.SUPER_FLEX, RosterSlot.RB, RosterSlot.BENCH]
"""A second quarterback starts, so he is worth money unless a limit rules him out."""


def limited(limit: int | None, *sales: tuple[str, str, int | None]) -> Any:
    roster = RosterRequirements.from_slot_list(TWO_PASSERS).model_copy(
        update={"position_limits": {} if limit is None else {QB: limit}}
    )
    context = auction(lineup=TWO_PASSERS, roster=roster)
    advice, *_ = advise_auction(sold(context, *sales), "m1", BASELINES, adp=ADP)
    return advice


def rows(advice: Any) -> list[Any]:
    return [*advice.options, *advice.unlisted]


def test_a_position_at_its_limit_is_worth_nothing_and_not_put_up() -> None:
    # One passer and three spots: a second would still be bench cover, but for the limit.
    one = ("q1", "m1", 20)
    assert any(o.position is QB and o.worth > 0 for o in rows(limited(None, one)))
    advice = limited(1, one)
    quarterbacks = [o for o in rows(advice) if o.position is QB]
    assert quarterbacks
    assert all((o.worth, o.bid_up_to) == (0, 0) for o in quarterbacks)
    assert not any(o.position is QB for o in advice.nominate)
    # Still priced: the others can buy them.
    assert any(o.price > 1 for o in quarterbacks)


def test_a_position_under_its_limit_or_a_limit_already_passed_changes_nothing() -> None:
    one = ("q1", "m1", 20)
    assert limited(2, one) == limited(None, one)
    # The other team holds two against a limit of one: the room is not holding to it.
    past = (one, ("q2", "m2", 10), ("q3", "m2", 10))
    assert limited(1, *past) == limited(None, *past)


@pytest.mark.usefixtures("by_the_point")
def test_players_the_room_wants_more_than_the_team_are_the_ones_to_put_up() -> None:
    # m1 has its passer; the other passers are only bench cover to it, and m2 still
    # needs one: put them up and m2 pays for one.
    engine = sold(auction(), ("q1", "m1", 20))
    advice, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    assert advice.nominate
    assert len(advice.nominate) <= NOMINATIONS
    for option in advice.nominate:
        assert option.price >= 3
        assert option.price > option.worth
    gaps = [o.worth - o.price for o in advice.nominate]
    assert gaps == sorted(gaps)
    assert advice.nominate[0].position is QB


def test_sales_the_board_has_no_price_for_are_counted() -> None:
    context = auction(keepers=(Keeper(manager_id="m2", player_platform_id="w4"),))
    engine = sold(context, ("r1", "m1", 40), ("q1", "m2", None))
    advice, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    assert advice.prices_missing == 1  # q1's price; the kept player is not a sale


def test_options_are_cut_to_the_most_worth_to_the_team() -> None:
    many = [
        Baseline(player_id=f"sleeper:w{n}", name=f"W{n}", position=WR, points=200.0 - n)
        for n in range(10, 120)
    ]
    advice, *_ = advise_auction(DraftEngine(auction()), "m1", [*BASELINES, *many], adp=ADP)
    assert len(advice.options) == AUCTION_OPTIONS


def test_a_player_past_the_list_has_the_row_the_whole_list_would_give_him() -> None:
    many = [
        Baseline(player_id=f"sleeper:w{n}", name=f"W{n}", position=WR, points=200.0 - n)
        for n in range(10, 120)
    ]
    kicker = Baseline(player_id="sleeper:k9", name="K9", position=K, points=120.0)
    baselines = [*BASELINES, *many, kicker]
    whole, *_ = advise_auction(DraftEngine(auction()), "m1", baselines, adp=ADP, options=1000)
    cut, *_ = advise_auction(DraftEngine(auction()), "m1", baselines, adp=ADP)
    assert len(whole.options) > AUCTION_OPTIONS
    # The listed rows and their order are what they were.
    assert cut.options == whole.options[:AUCTION_OPTIONS]
    # Every player past the list has the row the whole list gave him.
    past = whole.options[AUCTION_OPTIONS:]
    assert past
    assert cut.unlisted == past
    for row in whole.options:
        assert cut.row_of(row.player_id) == row
    assert cut.row_of("sleeper:nobody") is None
    assert cut.on_block is None
    # Never sent with the advice: the page keeps its length.
    assert "unlisted" not in cut.model_dump()


def test_no_lot_of_a_recorded_auction_is_missing_from_the_sheet() -> None:
    """The first 60 sales of a real 10-team auction, each seen as the lot goes up (every
    fifth, to keep it quick): the player has a row whatever his rank, equal to the one a
    list as long as the pool gives him, and the listed rows are the list's first ones."""
    folder = Path(__file__).parent.parent / "fixtures" / "sleeper" / "auction_real_10x15"
    sales = json.loads((folder / "sales.json").read_text(encoding="utf-8"))[:60]
    rows = json.loads((folder / "projections_2026.json").read_text(encoding="utf-8"))
    baselines, adp = [], {}
    for row in rows:
        stats = row["stats"]
        points = stats.get("pts_ppr", stats.get("pts_std"))
        if points is None:
            continue
        position = Position(row["player"]["position"])
        key = f"sleeper:{row['player_id']}"
        name = f"{row['player']['first_name']} {row['player']['last_name']}"
        baselines.append(Baseline(player_id=key, name=name, position=position, points=points))
        adp[key] = float(stats.get("adp_ppr", 999.0))
    lineup = [
        *[RosterSlot.QB, RosterSlot.RB, RosterSlot.RB, RosterSlot.WR, RosterSlot.WR],
        *[RosterSlot.TE, RosterSlot.FLEX, RosterSlot.FLEX, RosterSlot.K, RosterSlot.DEF],
        *[RosterSlot.BENCH] * 5,
    ]
    context = make_context(
        teams=10, rounds=15, draft_type=DraftType.AUCTION, budget=200, lineup=lineup
    )
    by_id = {row["player_id"]: row["player"]["position"] for row in rows}
    engine = DraftEngine(context)
    unlisted = 0
    for pick_no, sale in enumerate(sales, start=1):
        key = f"sleeper:{sale['playerId']}"
        if pick_no % 5 == 1:
            cut, *_ = advise_auction(engine, "m1", baselines, adp=adp, options=30)
            whole, *_ = advise_auction(engine, "m1", baselines, adp=adp, options=1000)
            assert cut.options == whole.options[:30]
            want = next((o for o in whole.options if o.player_id == key), None)
            assert want is not None, f"{key} has no row at all"
            assert cut.row_of(key) == want
            unlisted += want not in cut.options
        player = make_player(sale["playerId"], Position(by_id[sale["playerId"]]))
        pick = make_pick(
            context, pick_no, player, manager_id=f"m{sale['slot']}", amount=sale["amount"]
        )
        engine.apply(PickMade(pick=pick))
    assert unlisted > 0  # the recording does put up players past the list


# ---------------------------------------------------------------------- refusals


def test_what_cannot_be_advised_on_says_why() -> None:
    snake = DraftEngine(make_context(teams=2, rounds=4, lineup=LINEUP))
    with pytest.raises(AuctionUnavailableError, match="not an auction"):
        advise_auction(snake, "m1", BASELINES, adp=ADP)
    with pytest.raises(AuctionUnavailableError, match="no ADP list"):
        advise_auction(DraftEngine(auction()), "m1", BASELINES, adp={})
    with pytest.raises(KeyError, match="no manager 'm9'"):
        advise_auction(DraftEngine(auction()), "m9", BASELINES, adp=ADP)
    nobody = TeamState(
        manager_id="m1", entries=(), position_counts={}, open_slots={}, open_starters=3,
        roster_spots_left=4,
    )  # fmt: skip
    model = TeamModel(auction().roster, ReplacementLevels(points={}, starters={}))
    assert spare(nobody) == 0  # no budget known
    with pytest.raises(AuctionUnavailableError, match="budget"):
        advise_auction_team(model, model.levels, [], [], [nobody], nobody, adp=ADP, pool=8)


# ------------------------------------------------------------- through advise_draft


def test_advise_draft_answers_an_auction_with_its_sheet_and_no_pick() -> None:
    engine = sold(auction(), ("r1", "m2", 50))
    result = advise_draft(engine, "m1", BASELINES, adp=ADP)
    assert result.auction is not None
    assert (result.on_the_clock, result.pick_no, result.following_pick_no) == (False, None, None)
    assert (result.odds_engine_version, result.advice.options) == (None, ())
    assert result.replacement[RB] > 0
    assert result.auction.options[0].player_id != "sleeper:r1"  # sold
    sent = result.model_dump(mode="json")
    assert set(sent["auction"]) >= {"budgetLeft", "maxBid", "options", "nominate", "pricesMissing"}
    assert set(sent["auction"]["options"][0]) == {
        "playerId", "name", "position", "nflTeam", "points", "gain", "worth", "price", "bidUpTo",
            "priceLow", "priceHigh"
    }  # fmt: skip
    # Without an ADP list there is nothing to price the players by.
    with pytest.raises(AdviceUnavailableError, match="no ADP list"):
        advise_draft(engine, "m1", BASELINES)


def test_a_price_has_a_range_the_room_pays_within_80_percent_of_the_time() -> None:
    # One-QB, $200 each: $15 falls in the $10 to $20 band (0.60 to 1.59 of the price).
    assert price_range(15, 200, False, 150) == {"price_low": 9, "price_high": 24}
    # Superflex: the same price spreads wider on the cheap side's top.
    assert price_range(15, 200, True, 150) == {"price_low": 10, "price_high": 24}
    # The band is of a $200 budget: $7 of $100 is $14.
    assert price_range(7, 100, False, 70) == {"price_low": 4, "price_high": 11}
    # A cheap player has no range; a $1 floor and the most any team can bid cap it.
    assert price_range(2, 200, False, 150) == {}
    assert price_range(4, 200, False, 5) == {"price_low": 1, "price_high": 5}
    assert price_range(15, 0, False, 150) == {}


def test_a_range_starts_on_its_band_edge_and_never_goes_under_the_minimum_bid() -> None:
    # $10 of $200 is the first price of its band (0.60 to 1.59), not the last of the one below.
    assert price_range(10, 200, False, 150) == {"price_low": 6, "price_high": 16}
    assert price_range(9, 200, False, 150) == {"price_low": 4, "price_high": 17}
    # $3 of $200 is the first price with a range; $2.99 of it has none.
    assert price_range(3, 200, False, 150) == {"price_low": MIN_AUCTION_BID, "price_high": 6}
    assert price_range(6, 400, False, 150) == {"price_low": 2, "price_high": 12}
    assert price_range(5, 400, False, 150) == {}
    # A tiny price in a small budget rounds the low end to nothing: it stays at the minimum bid.
    assert price_range(1, 50, False, 150) == {"price_low": MIN_AUCTION_BID, "price_high": 2}
    assert price_range(1, 50, True, 150)["price_low"] == MIN_AUCTION_BID


def test_a_superflex_room_gets_the_superflex_ranges_and_a_dynasty_room_none() -> None:
    sales = (("q1", "m1", 20),)
    for lineup, superflex in ((LINEUP, False), (SUPERFLEX, True)):
        advice, *_ = advise_auction(sold(auction(lineup=lineup), *sales), "m1", BASELINES, adp=ADP)
        ranged = [o for o in advice.options if o.price_low is not None]
        assert ranged
        for option in ranged:
            expected = price_range(option.price, 100, superflex, advice.others_max_bid)
            assert (option.price_low, option.price_high) == (
                expected["price_low"],
                expected["price_high"],
            )
    # The two tables really differ somewhere in this room, so the flag is what picks one.
    advice, *_ = advise_auction(sold(auction(lineup=SUPERFLEX), *sales), "m1", BASELINES, adp=ADP)
    assert any(
        price_range(o.price, 100, True, advice.others_max_bid)
        != price_range(o.price, 100, False, advice.others_max_bid)
        for o in advice.options
        if o.price_low is not None
    )
    dynasty = sold(auction(league_kind=LeagueKind.DYNASTY), *sales)
    assert dynasty.context.dynasty_kind is not None
    advice, *_ = advise_auction(dynasty, "m1", BASELINES, adp=ADP)
    assert all(o.price_low is None and o.price_high is None for o in advice.options)


def test_options_carry_their_range_in_sleeper_rooms_only() -> None:
    engine = sold(auction(), ("q1", "m1", 20))
    advice, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP)
    ranged = [o for o in advice.options if o.price_low is not None]
    assert ranged
    for option in ranged:
        assert option.price_low is not None
        assert option.price_high is not None
        assert 1 <= option.price_low <= option.price <= option.price_high <= advice.others_max_bid
    assert all(o.price_low is None for o in advice.options if o.price * 2 < 3)
    espn = sold(auction(platform=Platform.ESPN), ("q1", "m1", 20))
    advice, *_ = advise_auction(espn, "m1", BASELINES, adp=ADP)
    assert all(o.price_low is None and o.price_high is None for o in advice.options)
