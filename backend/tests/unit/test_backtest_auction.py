"""The auction backtest: which auctions are replayed, how the advice's bids meet the
real sales, and the run and report in auction mode."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from ontheclock import cli, sealed
from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.backtest import cli as backtest_cli
from ontheclock.backtest.auction import (
    REFERENCE_MONEY,
    AuctionBidder,
    auction_left_out,
    headroom,
    replay_auction,
    their_limit,
)
from ontheclock.backtest.replay import context_for, left_out, manager_id
from ontheclock.backtest.run import (
    ACTUAL,
    ADP,
    ADVICE,
    BacktestConfig,
    SeasonData,
    run_backtest,
)
from ontheclock.domain.enums import DraftType, LeagueKind
from ontheclock.domain.models import PlayerRef
from ontheclock.engine import DraftEngine
from ontheclock.jobs.spec import Job, JobRejectedError, plan
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick, write_drafts
from ontheclock.prediction.dataset import AdpBook, DatasetConfig
from ontheclock.sanity.auction import SHOWN
from ontheclock.valuation.value import Baseline
from tests import backtest_helpers as h


@pytest.fixture(autouse=True)
def _no_seal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every made-up auction open (the seal is a hash draw; its own tests set it)."""
    monkeypatch.setattr(sealed, "SEAL_SHARE", 0.0)


BUDGET = 200


def price_of(k: int, teams: int) -> int:
    """The price of the ``k``-th sale on the made-up board: dear first, cheap at the end,
    about 90% of the room's money in all."""
    total = teams * h.ROUNDS
    average = 0.9 * BUDGET / h.ROUNDS
    return max(1, round(2 * average * (total + 1 - k) / (total + 1)))


def auction(
    sales: Sequence[tuple[int, int, int | None]] | None = None,
    *,
    draft_hash: str = "a1",
    week: str | None = "2025-W35",
    budget: int | None = BUDGET,
    league_kind: LeagueKind = LeagueKind.REDRAFT,
    keepers: frozenset[int] = frozenset(),
    teams: int = h.TEAMS,
) -> CorpusDraft:
    """An auction whose ``k``-th sale is ``(player n, team, price)``. The default board
    sells the sensible snake order, the teams buying in turn 1, 2, 3, 4, 1 ..."""
    if sales is None:
        order = h.sensible_order(teams)
        sales = [(n, (k - 1) % teams + 1, price_of(k, teams)) for k, n in enumerate(order, 1)]
    picks = tuple(
        CorpusPick(
            pick_no=k,
            round=(k - 1) // teams + 1,
            team=team,
            player_id=f"p{n}",
            name=f"Player {n}",
            position=h.position(n),
            amount=price,
            is_keeper=k in keepers,
        )
        for k, (n, team, price) in enumerate(sales, start=1)
    )
    base = h.draft(draft_hash=draft_hash, week=week, league_kind=league_kind, teams=teams)
    return base.model_copy(
        update={"draft_type": DraftType.AUCTION, "auction_budget": budget, "picks": picks}
    )


def sales_of(draft: CorpusDraft) -> list[tuple[int, int, int | None]]:
    return [(int(p.player_id[1:]), p.team, p.amount) for p in draft.picks]


def players() -> dict[str, PlayerRef]:
    return {
        f"p{n}": PlayerRef(
            platform_id=f"p{n}",
            player_key=f"sleeper:p{n}",
            name=f"Player {n}",
            position=h.position(n),
            nfl_team="KC",
        )
        for n in range(1, h.PLAYERS + 1)
    }


def season() -> SeasonData:
    return SeasonData(
        season=h.SEASON,
        projections=h.projection_rows(),
        stats=h.stat_rows(),
        book=AdpBook.build(h.adp_drafts(), DatasetConfig(min_adp_drafts=30)),
        team_range=(2, 20),
    )


def weekly(weeks: int) -> list[list[SleeperStatRow]]:
    return [
        STAT_ROWS.validate_python(
            [
                {
                    "player_id": f"p{n}",
                    "week": w,
                    "stats": {"pts_std": h.actual(n) / 17 * (1 + 0.6 * np.sin(n * w))},
                }
                for n in range(1, h.PLAYERS + 1)
            ]
        )
        for w in range(1, weeks + 1)
    ]


class Scripted(AuctionBidder):
    """Bids a fixed most per player (by number; 0 for the rest) and fills open spots
    with the given players in turn."""

    def __init__(self, bids: Mapping[int, int], fills: Sequence[int] = ()) -> None:
        super().__init__([], {})
        self.bids = dict(bids)
        self.fills = [f"sleeper:p{n}" for n in fills]
        self.asked: list[str] = []

    def most(
        self, engine: DraftEngine, manager: str, player: PlayerRef, gone: frozenset[str]
    ) -> int:
        self.asked.append(player.platform_id)
        most = self.bids.get(int(player.platform_id[1:]), 0)
        return min(most, engine.team(manager).max_bid or 0)

    def last_pick(
        self,
        engine: DraftEngine,
        manager: str,
        gone: frozenset[str],
        left: Mapping[str, PlayerRef],
    ) -> PlayerRef:
        while self.fills:
            key = self.fills.pop(0)
            if key in left:
                return left[key]
        return next(iter(left.values()))


# ----------------------------------------------------------------------- left out


@pytest.mark.parametrize("teams", [h.TEAMS, 6])
def test_the_made_up_auction_is_a_fair_board(teams: int) -> None:
    draft = auction(teams=teams)
    spent = dict.fromkeys(range(1, teams + 1), 0)
    for _, team, price in sales_of(draft):
        spent[team] += price or 0
    assert max(spent.values()) <= BUDGET
    assert sum(spent.values()) >= 0.85 * BUDGET * teams
    assert auction_left_out(draft) is None


def test_the_auction_checks_pass_the_default_board() -> None:
    draft = auction()
    # The snake replay leaves auctions out, and the auction replay snake drafts.
    assert left_out(draft) == "not a snake or linear draft"
    assert auction_left_out(h.draft()) == "not an auction"


Sale = tuple[int, int, int | None]


def edited(k: int, change: Callable[[int, int, int | None], Sale]) -> CorpusDraft:
    """The made-up auction with its sale ``k`` (from 0) changed."""
    sales = sales_of(auction())
    sales[k] = change(*sales[k])
    return auction(sales)


def _swap_teams(draft: CorpusDraft) -> CorpusDraft:
    """The same sales typed in team by team (each team's buys in a run)."""
    ordered = sorted(sales_of(draft), key=lambda sale: sale[1])
    return auction(ordered)


@pytest.mark.parametrize(
    ("make", "reason"),
    [
        (lambda: auction(league_kind=LeagueKind.MOCK), "mock draft"),
        (lambda: auction(league_kind=LeagueKind.KEEPER), "keeper or dynasty league"),
        (lambda: auction(keepers=frozenset({3})), "kept players"),
        (lambda: auction(budget=None), "budget missing or odd"),
        (lambda: auction(budget=50), "budget missing or odd"),
        (lambda: auction(budget=5_000), "budget missing or odd"),
        (lambda: auction(week=None), "start week unknown"),
        (lambda: auction(week="2025-W30"), "outside the weeks asked for"),
        (lambda: auction(sales_of(auction())[:-1]), "incomplete board"),
        (lambda: edited(1, lambda n, t, p: (n, 1, p)), "incomplete board"),
        (lambda: edited(1, lambda n, t, p: (1, t, p)), "a player sold twice"),
        (lambda: edited(5, lambda n, t, p: (n, t, None)), "prices missing"),
        (lambda: edited(0, lambda n, t, p: (n, t, (p or 0) + 30)), "a team over its budget"),
        (
            lambda: auction([(n, t, 1) for n, t, _ in sales_of(auction())]),
            "too little of the money spent",
        ),
        (lambda: _swap_teams(auction()), "sales out of order"),
    ],
)
def test_an_auction_that_cant_be_replayed_faithfully_is_left_out(make: object, reason: str) -> None:
    assert callable(make)
    assert auction_left_out(make(), weeks=("2025-W34", "2025-W36")) == reason


def test_a_mock_auction_is_replayed_only_if_asked() -> None:
    mock = auction(league_kind=LeagueKind.MOCK)
    assert auction_left_out(mock, include_mocks=True) is None


def test_the_auction_context_keeps_its_budget() -> None:
    assert context_for(auction()).settings.auction_budget == BUDGET
    assert context_for(h.draft()).settings.auction_budget is None


# ----------------------------------------------------------------------- the replay


def test_the_auction_as_it_happened() -> None:
    draft = auction()
    result = replay_auction(draft, 2, None, players=players())
    assert result.rosters == {
        team: [p.player_id for p in draft.picks if p.team == team] for team in range(1, h.TEAMS + 1)
    }
    spent = sum(p.amount or 0 for p in draft.picks if p.team == 2)
    assert result.money_left == BUDGET - spent
    assert sum(result.paid.values()) == spent
    assert not result.outbid
    assert not result.gone


def test_the_advice_buys_its_managers_player_only_if_it_bids_his_price() -> None:
    draft = auction()
    first, second = [p for p in draft.picks if p.team == 1][:2]
    bids = {int(first.player_id[1:]): first.amount or 0, int(second.player_id[1:]): 1}
    result = replay_auction(draft, 1, Scripted(bids), players=players())
    assert result.paid[first.player_id] == first.amount
    assert first.player_id in result.rosters[1]
    # The second went for more than the advice would pay: he leaves the board unsold.
    assert second.player_id in result.gone
    assert all(second.player_id not in roster for roster in result.rosters.values())
    assert not result.outbid


def test_the_advice_outbids_another_team_only_by_bidding_more_than_it_paid() -> None:
    draft = auction()
    theirs = [p for p in draft.picks if p.team == 3]
    level, over = theirs[0], theirs[1]
    bids = {
        int(level.player_id[1:]): level.amount or 0,  # a tie keeps him with his team
        int(over.player_id[1:]): (over.amount or 0) + 5,
    }
    for pay, expected in (("max", (over.amount or 0) + 5), ("next", (over.amount or 0) + 1)):
        result = replay_auction(draft, 1, Scripted(bids), players=players(), pay=pay, margin=0)
        assert result.outbid == [over.player_id]
        assert result.paid[over.player_id] == expected
        # The team that really bought him is still scored with him.
        assert over.player_id in result.rosters[3]
        assert level.player_id not in result.rosters[1]


def test_a_margin_makes_the_advice_beat_what_the_real_buyer_might_have_paid() -> None:
    draft = auction()
    sale = next(p for p in draft.picks if p.team == 3 and (p.amount or 0) >= 20)
    price = sale.amount or 0
    limit = math.floor(price * 1.25)
    n = int(sale.player_id[1:])
    short = replay_auction(draft, 1, Scripted({n: limit}), players=players(), margin=0.25)
    assert sale.player_id not in short.outbid
    won = replay_auction(
        draft, 1, Scripted({n: limit + 2}), players=players(), pay="next", margin=0.25
    )
    assert won.outbid == [sale.player_id]
    assert won.paid[sale.player_id] == limit + 1
    assert won.outbid_prices == {sale.player_id: price}
    never = replay_auction(draft, 1, Scripted({n: 199}), players=players(), margin=math.inf)
    assert not never.outbid


@pytest.mark.parametrize(
    ("price", "margin", "scale", "limit"),
    [
        (50, None, 1.0, math.floor(50 * 1.18)),  # $40 and up: +18%
        (25, None, 1.0, math.floor(25 * 1.23)),
        (15, None, 1.0, math.floor(15 * 1.42)),
        (8, None, 1.0, math.floor(8 * 1.88)),
        (4, None, 1.0, math.floor(4 * 2.11)),
        (2, None, 1.0, 3),  # +82% rounds down to $3
        (1, None, 1.0, 2),  # never less than $1 over
        (100, None, 0.2, math.floor(100 * 1.23)),  # $20 in a 12-team $200 room
        (2, 0.25, 1.0, 3),  # a flat margin keeps the $1 floor
        (40, 0.25, 1.0, 50),
        (3, 0.0, 1.0, 3),  # the hopeful bound: not a dollar more
        (3, math.inf, 1.0, math.inf),
    ],
)
def test_the_real_buyers_limit(
    price: int, margin: float | None, scale: float, limit: float
) -> None:
    assert their_limit(price, margin, scale) == limit


def test_the_headroom_bands_are_measured_for_every_price() -> None:
    assert headroom(0.5) == headroom(1) == headroom(2.99) == 0.82
    assert headroom(3) == 1.11
    assert headroom(40) == headroom(400) == 0.18
    assert REFERENCE_MONEY == 2400


def test_by_default_a_cheap_rival_buy_costs_more_than_a_dollar_over_its_price() -> None:
    draft = auction()
    sale = next(p for p in draft.picks if p.team == 3 and (p.amount or 0) <= 3)
    n, price = int(sale.player_id[1:]), sale.amount or 0
    # The made-up room is 4 teams x $200: a price counts double in a 12-team room.
    limit = their_limit(price, None, REFERENCE_MONEY / (BUDGET * h.TEAMS))
    assert limit >= price + 1
    lose = replay_auction(draft, 1, Scripted({n: int(limit)}), players=players())
    assert sale.player_id not in lose.outbid
    win = replay_auction(draft, 1, Scripted({n: int(limit) + 1}), players=players())
    assert win.outbid == [sale.player_id]
    assert win.paid[sale.player_id] == int(limit) + 1


def test_open_spots_are_filled_for_a_dollar_after_the_last_sale() -> None:
    draft = auction()
    sold = {p.player_id for p in draft.picks}
    unsold = [n for n in range(1, h.PLAYERS + 1) if f"p{n}" not in sold]
    bidder = Scripted({}, fills=unsold)
    result = replay_auction(draft, 2, bidder, players=players())
    # The advice bid on nobody: every spot is filled at the end, from unsold players.
    assert len(result.rosters[2]) == h.ROUNDS
    assert result.filled == result.rosters[2] == [f"p{n}" for n in unsold[: h.ROUNDS]]
    assert set(result.paid.values()) == {1}
    assert result.money_left == BUDGET - h.ROUNDS
    assert len(result.gone) == h.ROUNDS  # every real buy of the seat's manager


def test_a_full_seat_stops_bidding() -> None:
    draft = auction()
    bidder = Scripted(dict.fromkeys(range(1, h.PLAYERS + 1), 30))
    result = replay_auction(draft, 4, bidder, players=players(), pay="next")
    assert len(result.rosters[4]) == h.ROUNDS
    assert not result.filled
    # Asked only while it had spots: its last buy is the last player it was asked about.
    assert len(bidder.asked) < len(draft.picks)
    assert bidder.asked[-1] == result.rosters[4][-1]
    assert sum(result.paid.values()) + result.money_left == BUDGET


def test_the_advice_never_bids_more_than_it_can() -> None:
    draft = auction()
    bidder = Scripted(dict.fromkeys(range(1, h.PLAYERS + 1), 10_000))
    result = replay_auction(draft, 1, bidder, players=players())
    assert len(result.rosters[1]) == h.ROUNDS
    assert sum(result.paid.values()) <= BUDGET
    assert result.money_left >= 0


def test_the_replay_refuses_bad_arguments() -> None:
    draft = auction()
    with pytest.raises(ValueError, match="pay must be"):
        replay_auction(draft, 1, None, players=players(), pay="all")
    with pytest.raises(ValueError, match="margin"):
        replay_auction(draft, 1, None, players=players(), margin=-0.1)
    with pytest.raises(ValueError, match="not a column"):
        replay_auction(draft, 9, None, players=players())
    with pytest.raises(ValueError, match="not an auction"):
        replay_auction(h.draft(), 1, None, players=players())


def test_a_player_sold_but_never_projected_is_still_bought() -> None:
    sales = sales_of(auction())
    sales[0] = (99, sales[0][1], sales[0][2])
    draft = auction(sales)
    result = replay_auction(draft, sales[0][1], Scripted({99: 50}), players=players())
    assert "p99" in result.rosters[sales[0][1]]


# ----------------------------------------------------------------------- the advice


def _baselines(data: SeasonData) -> Sequence[Baseline]:
    return data.baselines(1.0, 0.0)


def _adp(data: SeasonData) -> dict[str, float]:
    table = data.book.table_for(auction())
    assert table is not None
    return {f"sleeper:{e.player_id}": e.adp for e in table.entries}


def test_the_advice_bids_only_on_players_it_shows_and_within_its_budget() -> None:
    data = season()
    bidder = AuctionBidder(_baselines(data), _adp(data))
    engine = DraftEngine(context_for(auction()))
    sheet = bidder.sheet(engine, manager_id(1), frozenset())
    assert sheet.options
    best = sheet.options[0]
    star = players()[best.player_id.removeprefix("sleeper:")]
    most = bidder.most(engine, manager_id(1), star, frozenset())
    assert 0 < most == min(best.bid_up_to, sheet.max_bid)
    # A player gone from the board is off the sheet, so nothing is bid on him.
    assert bidder.most(engine, manager_id(1), star, frozenset({star.platform_id})) == 0


def test_the_advice_bids_only_on_the_options_the_panel_shows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = season()
    bidder = AuctionBidder(_baselines(data), _adp(data))
    engine = DraftEngine(context_for(auction()))
    real = bidder.sheet(engine, manager_id(1), frozenset())
    template = real.options[0]
    options = tuple(
        template.model_copy(update={"player_id": f"sleeper:p{n}", "bid_up_to": 5})
        for n in range(1, SHOWN + 2)
    )
    sheet = real.model_copy(update={"options": options})
    monkeypatch.setattr(bidder, "sheet", lambda *_: sheet)
    roster = players()
    assert len(sheet.options) > SHOWN
    assert bidder.most(engine, manager_id(1), roster[f"p{SHOWN}"], frozenset()) == 5
    # Option 31 is on the sheet but past what the panel shows: no bid.
    assert bidder.most(engine, manager_id(1), roster[f"p{SHOWN + 1}"], frozenset()) == 0


def test_the_last_spots_go_to_the_advices_best_unsold_option() -> None:
    data = season()
    bidder = AuctionBidder(_baselines(data), _adp(data))
    engine = DraftEngine(context_for(auction()))
    left = {p.player_key: p for p in players().values()}
    first = bidder.last_pick(engine, manager_id(1), frozenset(), left)
    assert first.player_key == bidder.sheet(engine, manager_id(1), frozenset()).options[0].player_id
    assert bidder.fell_back == 0
    # Nobody the advice lists is left: the best projected of those who are.
    stray = PlayerRef(
        platform_id="x1",
        player_key="sleeper:x1",
        name="X",
        position=h.position(1),
        nfl_team=None,
    )
    assert bidder.last_pick(engine, manager_id(1), frozenset(), {"sleeper:x1": stray}) == stray
    assert bidder.fell_back == 1


# ----------------------------------------------------------------------- the run


def _config(**changes: object) -> BacktestConfig:
    base = BacktestConfig(
        weeks=("2025-W34", "2025-W36"),
        strategies=(ADVICE, ACTUAL),
        seats_per_draft=2,
        bootstrap=100,
        lineups="wire",
        schedules=40,
        auction="max",
    )
    return replace(base, **changes)  # type: ignore[arg-type]


@pytest.mark.timeout(120)
def test_an_auction_run_compares_the_advice_with_the_managers() -> None:
    data = season()
    data.weekly = weekly(6)
    drafts = [*h.adp_drafts(), h.draft(draft_hash="snake"), auction(draft_hash="a1", teams=6)]
    report = run_backtest(drafts, data, _config())
    assert report.auction == "max"
    assert report.auction_margin is None  # the measured headroom by price band
    assert report.drafts_used == 1
    assert report.left_out["not an auction"] == len(drafts) - 1
    assert report.strategies == (ADVICE, ACTUAL)  # no pick model needed
    assert len(report.seats) == 2
    for row in report.seats:
        assert set(row.points) == {ADVICE, ACTUAL}
        assert row.outbid[ACTUAL] == 0
        assert row.money_left[ADVICE] >= 0
        assert len(row.outbid_sales.get(ADVICE, [])) == row.outbid[ADVICE]
        for _, price, paid in row.outbid_sales.get(ADVICE, []):
            assert paid > price
        assert set(row.win_rate) == {ADVICE, ACTUAL}
    assert report.overall is not None
    (compared,) = report.overall.comparisons
    assert (compared.first, compared.second) == (ADVICE, ACTUAL)
    assert compared.title_gain is not None
    text = backtest_cli.format_report(report)
    assert "Auctions: the advice bids for the seat" in text
    assert "pays its own most" in text
    assert "headroom measured for its price band" in text
    # Same input, same result; a stricter margin never lets the advice win more.
    assert run_backtest(drafts, data, _config()).seats == report.seats
    never = run_backtest(drafts, data, _config(auction_margin=math.inf))
    assert all(row.outbid[ADVICE] == 0 for row in never.seats)
    assert "never outbids" in backtest_cli.format_report(never)
    # The real managers' seats score the same whatever the advice does.
    assert [r.points[ACTUAL] for r in never.seats] == [r.points[ACTUAL] for r in report.seats]


def test_a_snake_run_leaves_auctions_out() -> None:
    data = season()
    drafts = [*h.adp_drafts(), auction(draft_hash="a1")]
    config = BacktestConfig(weeks=("2025-W34", "2025-W36"), strategies=(ADP, ACTUAL))
    report = run_backtest(drafts, data, config)
    assert report.drafts_used == 0
    assert report.auction is None
    assert report.left_out["not a snake or linear draft"] == 1


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"auction": "all"}, "auction must be one of"),
        ({"strategies": (ADVICE, ADP)}, "compares only"),
        ({"auction_margin": -1.0}, "auction_margin"),
    ],
)
def test_an_auction_config_is_checked(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _config(**changes)


# ----------------------------------------------------------------------- command line


def _files(tmp_path: Path) -> list[str]:
    corpus = tmp_path / "corpus"
    write_drafts(corpus, [*h.adp_drafts(), auction(draft_hash="a1")])
    projections = tmp_path / "projections.json"
    projections.write_text(json.dumps(h.payload()))
    stats = tmp_path / "stats.json"
    stats.write_text(json.dumps(h.payload(stats=True)))
    return [
        "backtest", "run",
        "--corpus", str(corpus),
        "--season", "2025",
        "--projections", str(projections),
        "--stats", str(stats),
        "--weeks", "2025-W34:2025-W36",
        "--seats", "1",
    ]  # fmt: skip


def test_the_command_line_replays_auctions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "report.json"
    argv = [*_files(tmp_path), "--auction", "next", "--auction-margin", "0.25", "--out", str(out)]
    assert cli.main(argv) == 0
    text = capsys.readouterr().out
    assert "1 drafts replayed" in text
    assert "plus 25%" in text
    assert "$1 over that" in text
    report = json.loads(out.read_text())
    assert report["auction"] == "next"
    assert report["strategies"] == [ADVICE, ACTUAL]


def test_the_command_line_refuses_a_bad_auction_margin(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        cli.main([*_files(tmp_path), "--auction", "max", "--auction-margin", "-1"])
    with pytest.raises(SystemExit, match="compares only"):
        cli.main([*_files(tmp_path), "--auction", "max", "--strategies", "adp,actual"])


def test_an_auction_backtest_can_be_queued(tmp_path: Path) -> None:
    (tmp_path / "sleeper").mkdir()
    for name in ("p.json", "s.json"):
        (tmp_path / name).write_text("[]")
    args: dict[str, bool | int | float | str | list[str]] = {
        "corpus": "sleeper",
        "season": "2025",
        "projections": "p.json",
        "stats": "s.json",
        "auction": "max",
        "auction-margin": 0.25,
    }
    planned = plan(Job(id="a1", command="backtest run", args=args), tmp_path)
    assert "--auction=max" in planned.argv
    assert "--auction-margin=0.25" in planned.argv
    with pytest.raises(JobRejectedError):
        plan(Job(id="a2", command="backtest run", args={**args, "auction": "all"}), tmp_path)
