"""The sanity checker's simulated auctions: the league, the room's bids and prices, the
sales, whole auctions with the advice in a seat, and how an auction team is judged."""

from __future__ import annotations

import time

import pytest

from ontheclock.domain.enums import DraftType, Position, RosterSlot
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import DraftContext, PlayerRef
from ontheclock.engine import DraftEngine
from ontheclock.recommend import auction_plan
from ontheclock.sanity import auction as auction_module
from ontheclock.sanity.auction import _Sale, fits, hammer, room_prices, run_auction, sale_event
from ontheclock.sanity.checks import judge
from ontheclock.sanity.leagues import AUCTION_BUDGET, Grid, League, full_grid, quick_grid
from ontheclock.sanity.run import SanityConfig, run_sanity
from ontheclock.sanity.simulate import Board, SeatResult, World, autopick_model
from ontheclock.sanity.synthetic import synthetic_rows

SMALL = League(teams=4, lineup="1qb", scoring="ppr", bench=2, auction=True)
ORDER = ["m1", "m2", "m3", "m4"]


@pytest.fixture(autouse=True)
def two_price_draws(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests run whole auctions, a sheet before every sale: two price draws for each
    bid instead of eight, and half the money steps, keep them inside the test timeout. The draws have their own
    tests, and the sanity job in CI runs auctions with all of them."""
    monkeypatch.setattr(auction_plan, "DRAWS", 2)
    monkeypatch.setattr(auction_plan, "GRID", 60)


@pytest.fixture(scope="module")
def board() -> Board:
    return Board.from_rows(synthetic_rows())


def world(board: Board, league: League = SMALL) -> World:
    return World(
        league=league,
        baselines=board.baselines(league),
        players=board.players,
        adp=board.adp_table(league),
        model=autopick_model(),
        odds=False,
    )


def someone(position: Position, n: int = 1) -> PlayerRef:
    pid = f"{position.value.lower()}{n}"
    return PlayerRef(
        platform_id=pid, player_key=f"sleeper:{pid}", name=pid, position=position, nfl_team=None
    )


def sale(bids: dict[str, int], nominator: str = "m1") -> _Sale:
    return _Sale(player=someone(Position.RB), nominator=nominator, bids=bids)


def buy(engine: DraftEngine, context: DraftContext, manager: str, *positions: Position) -> None:
    for position in positions:
        sold = len(engine.picks) + 1
        player = someone(position, sold)
        engine.apply(sale_event(context, sold, manager, player, 1))


# ------------------------------------------------------------------- the league


def test_an_auction_league_names_itself_and_gives_every_team_a_budget() -> None:
    league = League(12, auction=True)
    assert league.name == "12t-1qb-ppr-bn6-auction"
    settings = league.context("d").settings
    assert settings.draft_type is DraftType.AUCTION
    assert settings.auction_budget == AUCTION_BUDGET
    assert not league.context("d").has_pick_order
    assert League(12).context("d").settings.auction_budget is None


@pytest.mark.parametrize("bad", [{"keepers": 1}, {"as_mock": True}])
def test_an_auction_league_has_no_keepers_and_is_no_mock(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="auction"):
        League(auction=True, **bad)  # type: ignore[arg-type]


def test_the_grids_hold_auctions() -> None:
    assert [league.name for league in quick_grid().leagues if league.auction] == [
        "12t-1qb-ppr-bn6-auction"
    ]
    auctions = [league for league in full_grid().leagues if league.auction]
    assert {league.teams for league in auctions} == {10, 12, 14}
    assert {league.lineup for league in auctions} == {"1qb", "sf"}


# ---------------------------------------------------------------------- the sales


def test_the_highest_bid_wins_at_a_dollar_over_the_second() -> None:
    assert hammer(sale({"m1": 1, "m2": 30, "m3": 12}), ORDER) == ("m2", 13)


def test_the_winner_never_pays_more_than_his_own_most() -> None:
    assert hammer(sale({"m1": 1, "m2": 10, "m3": 10}), ORDER) == ("m2", 10)


def test_ties_go_to_the_nominator_then_in_seat_order_after_him() -> None:
    assert hammer(sale({"m2": 5, "m3": 5}, nominator="m3"), ORDER) == ("m3", 5)
    assert hammer(sale({"m1": 5, "m4": 5}, nominator="m3"), ORDER) == ("m4", 5)
    assert hammer(sale({"m1": 5, "m2": 5}, nominator="m3"), ORDER) == ("m1", 5)


def test_a_lone_bid_buys_for_a_dollar() -> None:
    assert hammer(sale({"m1": 7}), ORDER) == ("m1", 1)


def test_a_sale_needs_a_bid() -> None:
    with pytest.raises(LookupError, match="nobody bid"):
        hammer(sale({}), ORDER)


def test_the_room_buys_kickers_and_defenses_only_for_its_last_spots() -> None:
    context = SMALL.context("d")
    engine = DraftEngine(context)
    assert fits(context, engine.team("m1"), Position.RB)
    assert not fits(context, engine.team("m1"), Position.K)
    assert not fits(context, engine.team("m1"), None)
    # Everything but the kicker and defense, and a bench: two spots left, both theirs.
    buy(engine, context, "m1", Position.QB, *[Position.RB] * 3, *[Position.WR] * 3)
    buy(engine, context, "m1", Position.TE, Position.WR)
    team = engine.team("m1")
    assert team.roster_spots_left == 2
    assert fits(context, team, Position.K)
    assert fits(context, team, Position.DEF)
    assert not fits(context, team, Position.RB)


def test_the_room_stops_at_two_quarterbacks_in_a_one_quarterback_league() -> None:
    context = SMALL.context("d")
    engine = DraftEngine(context)
    buy(engine, context, "m1", Position.QB)
    assert fits(context, engine.team("m1"), Position.QB)
    buy(engine, context, "m1", Position.QB)
    assert not fits(context, engine.team("m1"), Position.QB)


def test_the_room_pays_more_for_earlier_players_and_a_dollar_off_the_list(board: Board) -> None:
    league = SMALL
    context = league.context("d")
    teams = DraftEngine(context).snapshot().teams
    adp = {f"sleeper:{e.player_id}": e.adp for e in board.adp_table(league).entries}
    listed = sorted(
        (p for p in board.players.values() if p.player_key in adp),
        key=lambda p: adp[p.player_key],
    )
    off = someone(Position.RB, 999)
    prices = room_prices([*listed, off], teams, adp, pool=league.teams * league.rounds)
    order = [prices[p.platform_id] for p in listed]
    assert order == sorted(order, reverse=True)
    assert prices[off.platform_id] == 1.0
    # Every dollar above $1 a spot is shared out, over the players on the list.
    spare = sum(AUCTION_BUDGET - team.roster_spots_left for team in teams)
    assert sum(p - 1 for p in prices.values()) == pytest.approx(spare)


# --------------------------------------------------------------- whole auctions


@pytest.mark.timeout(120)
def test_a_simulated_auction_fills_the_advised_roster_within_its_budget(board: Board) -> None:
    result = run_auction(world(board), seed=3, advice_seats=[2])
    team = result.seats[2]
    assert team.error is None
    assert len(team.picks) == SMALL.rounds
    assert team.money_left is not None
    assert sum(team.paid.values()) + team.money_left == AUCTION_BUDGET
    assert all(price >= 1 for price in team.paid.values())
    assert not judge(SMALL, team).absurd
    assert not result.odds_used


@pytest.mark.timeout(120)
def test_every_seat_can_follow_the_advice_and_one_seed_gives_one_auction(board: Board) -> None:
    first = run_auction(world(board), seed=5, advice_seats=[1, 2, 3, 4])
    again = run_auction(world(board), seed=5, advice_seats=[1, 2, 3, 4])
    for seat, team in first.seats.items():
        assert team.error is None
        assert len(team.picks) == SMALL.rounds
        assert team.paid == again.seats[seat].paid
    bought = [p.platform_id for team in first.seats.values() for _, p in team.picks]
    assert len(bought) == len(set(bought))


def test_an_auction_past_its_deadline_stops_and_says_so(board: Board) -> None:
    result = run_auction(world(board), seed=1, advice_seats=[1], deadline=time.monotonic() - 1)
    assert result.seats[1].error == "timed out"
    assert result.seats[1].picks == []


@pytest.mark.timeout(120)
def test_an_advice_failure_is_reported_and_the_auction_goes_on(
    board: Board, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> object:
        raise RuntimeError("boom")

    monkeypatch.setattr(auction_module, "advise_draft", broken)
    team = run_auction(world(board), seed=2, advice_seats=[1]).seats[1]
    assert team.error == "sale 1: RuntimeError: boom"
    assert len(team.picks) == SMALL.rounds  # it still nominates, and keeps what it opens


def test_run_auction_refuses_a_draft_and_seats_off_the_board(board: Board) -> None:
    with pytest.raises(ValueError, match="not an auction"):
        run_auction(world(board, League(teams=4, bench=2)), seed=1, advice_seats=[1])
    with pytest.raises(ValueError, match="board columns"):
        run_auction(world(board), seed=1, advice_seats=[5])
    with pytest.raises(ValueError, match="board columns"):
        run_auction(world(board), seed=1, advice_seats=[])


@pytest.mark.timeout(120)
def test_a_run_holds_an_auction_for_an_auction_league(board: Board) -> None:
    report = run_sanity(
        board, Grid("tiny", (SMALL,)), SanityConfig(drafts=2), model=autopick_model()
    )
    (league,) = report.leagues
    assert league.league == SMALL.name
    assert league.teams_judged == 2
    assert league.drafts_with_odds == 0
    assert league.mean_count["K"] == 1.0


# ---------------------------------------------------------------------- judging


def auction_team(money_left: int, *bought: tuple[int, Position, int]) -> SeatResult:
    team = SeatResult(seat=1, money_left=money_left)
    for n, (round_no, position, price) in enumerate(bought):
        player = someone(position, n)
        team.picks.append((round_no, player))
        team.paid[player.platform_id] = price
    return team


FULL = [
    Position.QB, Position.RB, Position.RB, Position.WR, Position.WR, Position.TE,
    Position.RB, Position.WR, Position.RB,
]  # fmt: skip


def test_an_auction_team_is_judged_on_what_kickers_cost_not_when_they_were_bought() -> None:
    cheap = auction_team(0, (1, Position.K, 1), (1, Position.DEF, 2), *[(2, p, 20) for p in FULL])
    verdict = judge(SMALL, cheap)
    assert (verdict.absurd, verdict.odd) == ([], [])
    dear = auction_team(0, (9, Position.K, 11), (9, Position.DEF, 10), *[(2, p, 20) for p in FULL])
    assert judge(SMALL, dear).odd == ["dear K"]


def test_money_left_unspent_is_odd_in_an_auction_and_not_judged_in_a_draft() -> None:
    plenty = auction_team(21, (9, Position.K, 1), (9, Position.DEF, 1), *[(2, p, 20) for p in FULL])
    assert judge(SMALL, plenty).odd == ["money left"]
    some = auction_team(20, (9, Position.K, 1), (9, Position.DEF, 1), *[(2, p, 20) for p in FULL])
    assert judge(SMALL, some).odd == []
    draft = auction_team(0, (9, Position.K, 1), (9, Position.DEF, 1), *[(2, p, 20) for p in FULL])
    draft.money_left = None
    assert judge(SMALL, draft).odd == []


STARTERS = [
    Position.K, Position.DEF, Position.QB, Position.RB, Position.RB, Position.WR,
    Position.WR, Position.TE, Position.RB,
]  # fmt: skip


def extras(
    position: Position, money_left: int | None, *prices: int, league: League = SMALL
) -> SeatResult:
    """A full team for ``league``: its starters at $10, then players at ``position``
    at ``prices``, and running backs for any bench spot left."""
    starters = [*STARTERS, *[Position.QB] * league.roster.slots.get(RosterSlot.SUPER_FLEX, 0)]
    bench = league.roster.size - len(starters) - len(prices)
    team = auction_team(
        0,
        *[(1, p, 10) for p in starters],
        *[(9, position, price) for price in prices],
        *[(9, Position.RB, 1)] * bench,
    )
    team.money_left = money_left
    return team


def quarterbacks(money_left: int | None, *prices: int, league: League = SMALL) -> SeatResult:
    return extras(Position.QB, money_left, *prices, league=league)


def tight_ends(money_left: int | None, *prices: int, league: League = SMALL) -> SeatResult:
    return extras(Position.TE, money_left, *prices, league=league)


def test_a_cheap_third_quarterback_in_a_one_qb_auction_is_not_odd() -> None:
    for price in (1, 2):
        verdict = judge(SMALL, quarterbacks(0, price, 5))
        assert (verdict.absurd, verdict.odd) == ([], [])
    assert judge(SMALL, quarterbacks(0, 3, 5)).odd == ["QB +2"]
    assert judge(SMALL, quarterbacks(0, 3, 3)).odd == ["QB +2"]


def test_a_cheap_third_quarterback_is_still_odd_in_a_draft() -> None:
    assert judge(SMALL, quarterbacks(None, 1, 1)).odd == ["QB +2"]


def test_a_cheap_fourth_quarterback_in_a_one_qb_auction_is_still_absurd() -> None:
    league = League(teams=4, lineup="1qb", scoring="ppr", bench=3, auction=True)
    assert judge(league, quarterbacks(0, 1, 1, 1, league=league)).absurd == ["4 QB (1 can start)"]


def test_cheap_quarterbacks_are_still_odd_in_a_superflex_auction() -> None:
    league = League(teams=4, lineup="sf", scoring="half", bench=4, auction=True)
    verdict = judge(league, quarterbacks(0, 1, 1, 1, league=league))
    assert (verdict.absurd, verdict.odd) == ([], ["QB +2"])


SUPERFLEX = League(teams=4, lineup="sf", scoring="half", bench=4, auction=True)


@pytest.mark.parametrize("league", [SMALL, SUPERFLEX], ids=["1qb", "superflex"])
def test_a_cheap_third_tight_end_in_an_auction_is_not_odd(league: League) -> None:
    for price in (1, 2):
        verdict = judge(league, tight_ends(0, price, 5, league=league))
        assert (verdict.absurd, verdict.odd) == ([], [])
    assert judge(league, tight_ends(0, 3, 5, league=league)).odd == ["TE +2"]
    assert judge(league, tight_ends(0, 3, 3, league=league)).odd == ["TE +2"]


def test_a_cheap_third_tight_end_is_still_odd_in_a_draft() -> None:
    assert judge(SMALL, tight_ends(None, 1, 1)).odd == ["TE +2"]


def test_a_cheap_fourth_tight_end_in_an_auction_is_still_absurd() -> None:
    league = League(teams=4, lineup="sf", scoring="half", bench=5, auction=True)
    assert judge(league, tight_ends(0, 1, 1, 1, league=league)).absurd == ["4 TE (1 start)"]


def test_buying_starters_only_at_the_end_keeps_a_kicker_and_defense(board: Board) -> None:
    """The bug the simulated auctions found: with its last spots the advice bought bench
    players, and the team ended with no kicker. Now only a player for an open starting
    slot is worth a bid then."""
    for seed in range(6):
        team = run_auction(world(board), seed=seed, advice_seats=[seed % 4 + 1]).seats[seed % 4 + 1]
        positions = [p.position for _, p in team.picks]
        assert Position.K in positions, positions
        assert Position.DEF in positions, positions


def test_a_bought_player_is_recorded_as_a_sale_to_his_team() -> None:
    context = SMALL.context("d")
    event = sale_event(context, 6, "m3", someone(Position.WR), 17)
    assert isinstance(event, PickMade)
    pick = event.pick
    assert (pick.pick_no, pick.round, pick.round_pick, pick.draft_slot) == (6, 2, 2, 3)
    assert (pick.manager.platform_id, pick.auction_amount) == ("m3", 17)
