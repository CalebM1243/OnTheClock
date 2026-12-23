"""An ESPN auction ("salary cap") room's lines: sales with prices, the player on the
block, and prices in the room's INIT after a reload.

The lines follow a real 8-team PPR salary cap mock recorded in December 2026 (see
``tests/fixtures/espn/README.md``); ``test_espn_recorded_auction.py`` replays that
recording whole.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from ontheclock.adapters.espn.board import PickTracker
from ontheclock.adapters.espn.frames import (
    MAX_PRICE,
    Bid,
    Clock,
    Nomination,
    Sold,
    Unknown,
    encode_init,
    parse_line,
    read_board,
    read_init,
)
from ontheclock.adapters.espn.mapping import build_context
from ontheclock.adapters.espn.players import PlayerResolver
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.adapters.espn.source import EspnDraftSource
from ontheclock.domain.enums import DraftStatus
from ontheclock.domain.events import (
    AuctionBlockChanged,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    StatusChanged,
)
from ontheclock.domain.models import DraftContext, PlayerRef
from ontheclock.engine import DraftEngine
from tests.espn_helpers import espn_league

NOW = datetime(2026, 12, 15, 16, 10, tzinfo=UTC)
LEAGUE = 424242
TEAMS = [1, 2, 3, 4, 5, 6, 7, 8]
# A small roster (QB, RB, WR, 1 bench) so a whole auction fits in a test.
SMALL = {"0": 1, "2": 1, "4": 1, "20": 1}


def context(*, draft_type: str = "AUCTION", lineup: dict[str, int] | None = None) -> DraftContext:
    league = EspnLeague.model_validate(
        espn_league(draft_type=draft_type, teams=TEAMS, pick_order=TEAMS, lineup=lineup)
    )
    ctx, _ = build_context(league, draft_id="espn-auction", league_id=str(LEAGUE), season="2026")
    return ctx


def tracker(**kwargs: object) -> PickTracker:
    return PickTracker(context(**kwargs), PlayerResolver(None, {}))  # type: ignore[arg-type]


def feed(board: PickTracker, *lines: str, at: datetime = NOW) -> list[DraftEvent]:
    events: list[DraftEvent] = []
    for line in lines:
        events += board.apply(parse_line(line, league_id=LEAGUE), at)
    return events


def sales(events: list[DraftEvent]) -> list[tuple[int, str, str, int | None]]:
    return [
        (
            e.pick.pick_no,
            e.pick.manager.platform_id,
            e.pick.player.platform_id,
            e.pick.auction_amount,
        )
        for e in events
        if isinstance(e, PickMade)
    ]


def blocks(events: list[DraftEvent]) -> list[AuctionBlockChanged]:
    return [e for e in events if isinstance(e, AuctionBlockChanged)]


# ------------------------------------------------------------------------ lines


def test_auction_lines_read_as_the_room_sent_them() -> None:
    assert parse_line("NOMINATION 4 25000") == Nomination(4, 25000)
    assert parse_line("BID 8 4429795 7 25000 18998") == Bid(8, 4429795, 7, 18998)
    assert parse_line("SOLD 1 4429795 2 46 0") == Sold(1, 4429795, 46)
    # What the extension forwards: the trailing word cut.
    assert parse_line("SOLD 1 4429795 2 46") == Sold(1, 4429795, 46)
    assert parse_line("SOLD 5 -16008 16 1") == Sold(5, -16008, 1)
    assert parse_line("CLOCK 2 24250 4 4429795 1") == Clock(2, 24250, 4, 4429795, 1)
    # A snake room's clock has no player or bid.
    assert parse_line("CLOCK 6 29160 10") == Clock(6, 29160, 10, None, None)


@pytest.mark.parametrize(
    "line",
    [
        "SOLD",
        "SOLD 1 4429795 2",  # no price
        "SOLD 0 4429795 2 46",  # no such team
        "SOLD 1 -1 2 46",  # no player
        "SOLD 1 4429795 2 -5",  # a negative price
        "SOLD 1 4429795 2 0",  # below ESPN's lowest bid
        "SOLD 1 4429795 2 100001",  # past any budget
        "BID 1 4429795 0 25000 100",
        "BID 1 4429795 100001 25000 100",
        "SOLD 1 4429795 2 4.5",
        "BID 1 4429795",
        "BID 99 4429795 3 25000 100",
        "BID 1 0 3 25000 100",
        "NOMINATION x 25000",
    ],
)
def test_unreadable_auction_lines_are_counted_not_guessed(line: str) -> None:
    frame = parse_line(line)
    assert isinstance(frame, Unknown)
    assert frame.command == line.split()[0]


def test_prices_are_read_from_a_dollar_to_the_bound() -> None:
    assert parse_line(f"SOLD 1 4429795 2 {MAX_PRICE}") == Sold(1, 4429795, MAX_PRICE)
    assert parse_line("SOLD 1 4429795 2 1") == Sold(1, 4429795, 1)
    assert parse_line(f"BID 1 4429795 {MAX_PRICE} 25000 9") == Bid(1, 4429795, MAX_PRICE, 9)
    assert parse_line("BID 1 4429795 1 25000 9") == Bid(1, 4429795, 1, 9)
    assert parse_line(f"CLOCK 2 9 1 4429795 {MAX_PRICE + 1}") == Clock(2, 9, 1, 4429795, None)


def test_a_bid_without_a_clock_or_with_a_wild_one_has_no_time_left() -> None:
    assert parse_line("BID 3 4429795 7") == Bid(3, 4429795, 7, None)
    assert parse_line("BID 3 4429795 7 25000 999999999999") == Bid(3, 4429795, 7, None)


# ------------------------------------------------------------------------ sales


def test_sales_are_picks_with_their_prices_in_the_order_won() -> None:
    board = tracker()
    events = feed(
        board,
        "STATE 1",
        "NOMINATION 4 25000",
        "BID 4 4429795 1 25000 25000",
        "BID 8 4429795 7 25000 18998",
        "SOLD 1 4429795 2 46",
        "NOMINATION 2 25000",
        "BID 2 4242335 1 25000 25000",
        "SOLD 1 4242335 3 45",
    )
    assert sales(events) == [(1, "1", "4429795", 46), (2, "1", "4242335", 45)]
    assert board.status is DraftStatus.DRAFTING
    assert board.stats.sales == 2
    assert board.stats.bids == 3
    assert board.stats.unknown == {}


def test_a_sale_heard_twice_is_one_sale() -> None:
    board = tracker()
    feed(board, "SOLD 1 4429795 2 46")
    assert sales(feed(board, "SOLD 1 4429795 2 46")) == []
    assert board.stats.duplicates == 1
    assert board.stats.sales == 1


def test_budgets_follow_every_sale() -> None:
    board = tracker()
    engine = DraftEngine(board.context)
    lines = [
        "SOLD 1 4429795 2 46",
        "SOLD 1 4242335 3 45",
        "SOLD 7 4430807 2 48",
        "SOLD 8 3117251 2 43",
        "SOLD 5 -16008 16 1",
    ]
    for line in lines:
        engine.apply_all(feed(board, line))
    left = {t.manager_id: t.budget_left for t in engine.snapshot().teams}
    assert left == {"1": 109, "2": 200, "3": 200, "4": 200, "5": 199, "6": 200, "7": 152, "8": 157}
    team_1 = engine.team("1")
    assert team_1.budget_spent == 91
    assert team_1.max_bid == 109 - (team_1.roster_spots_left - 1)


def test_the_auction_ends_when_every_spot_is_sold() -> None:
    board = tracker(lineup=SMALL)
    total = len(TEAMS) * 4
    lines = [f"SOLD {TEAMS[n % 8]} {5000 + n} 20 {1 + n % 3}" for n in range(total)]
    events = feed(board, "STATE 1", *lines[:-1])
    assert not board.complete
    events = feed(board, lines[-1])
    assert board.complete
    assert StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.COMPLETE) in events


def test_sold_in_a_snake_room_is_a_pick_without_a_price() -> None:
    board = tracker(draft_type="SNAKE")
    events = feed(board, "SOLD 1 4429795 2 46")
    assert sales(events) == [(1, "1", "4429795", None)]


# ------------------------------------------------------------------------ the block


def test_the_block_follows_nominations_bids_and_sales() -> None:
    board = tracker()
    events = feed(board, "STATE 1", "NOMINATION 4 25000")
    # Nobody was up already; the room only says whose turn it is to put someone up.
    assert [(b.block, b.nominating_slot) for b in blocks(events)] == [(None, 4)]
    events = feed(board, "BID 4 4429795 1 25000 25000")
    (news,) = blocks(events)
    assert news.block is not None
    assert news.block.player_key == "espn:4429795"
    assert news.block.platform_id == "espn:4429795"
    assert news.block.bid == 1
    assert news.block.bidder_slot == 4
    assert news.block.nominator_slot == 4
    assert news.block.ends_at == NOW + timedelta(seconds=25)
    assert news.at == NOW

    later = NOW + timedelta(seconds=6)
    (news,) = blocks(feed(board, "BID 8 4429795 7 25000 18998", at=later))
    assert news.block is not None
    assert (news.block.bid, news.block.bidder_slot, news.block.nominator_slot) == (7, 8, 4)
    assert news.block.ends_at == later + timedelta(milliseconds=18998)

    events = feed(board, "SOLD 8 4429795 2 7")
    assert [b.block for b in blocks(events)] == [None]
    assert board.block is None


def test_the_team_choosing_is_named_until_a_bid_or_a_sale_moves_it_on() -> None:
    board = tracker()
    (news,) = blocks(feed(board, "STATE 1", "NOMINATION 4 25000"))
    # Nobody is up, and the room says whose turn it is to put someone up.
    assert (news.block, news.nominating_slot) == (None, 4)
    assert feed(board, "NOMINATION 4 25000") == []  # the same word again is nothing new
    (news,) = blocks(feed(board, "BID 4 4429795 1 25000 25000"))
    assert news.block is not None
    assert news.nominating_slot is None  # somebody is up: the block says who put him up
    (news,) = blocks(feed(board, "SOLD 8 4429795 2 7"))
    assert (news.block, news.nominating_slot) == (None, None)  # not known until the next line
    (news,) = blocks(feed(board, "NOMINATION 5 25000"))
    assert news.nominating_slot == 5
    assert board.choosing == 5


def test_a_board_that_has_heard_no_nomination_line_names_nobody() -> None:
    board = tracker()
    feed(board, "STATE 1")
    assert board.choosing is None  # after a restart: unknown, never a guess


def test_a_matched_player_on_the_block_is_named_by_his_sleeper_id() -> None:
    class Matched(PlayerResolver):
        def resolve(self, espn_id: int) -> PlayerRef:
            return super().resolve(espn_id).model_copy(update={"player_key": "sleeper:4866"})

    board = PickTracker(context(), Matched(None, {}))
    (news,) = blocks(feed(board, "STATE 1", "BID 2 4429795 3 25000 20000"))
    assert news.block is not None
    assert news.block.platform_id == "4866"
    assert news.block.player_key == "sleeper:4866"


def test_bid_clock_ticks_are_not_news_but_a_reload_learns_the_block_from_them() -> None:
    board = tracker()
    feed(board, "STATE 1")
    # A reloaded tab hears the bid clock before any BID.
    (news,) = blocks(feed(board, "CLOCK 2 24250 4 4429795 1"))
    assert news.block is not None
    assert (news.block.bid, news.block.bidder_slot) == (1, 4)
    assert news.block.nominator_slot is None
    # Each tick a second later names the same end of bidding: no news.
    assert blocks(feed(board, "CLOCK 2 23250 4 4429795 1", at=NOW + timedelta(seconds=1))) == []
    # A higher bid is.
    (news,) = blocks(feed(board, "CLOCK 2 22250 7 4429795 9", at=NOW + timedelta(seconds=2)))
    assert news.block is not None
    assert (news.block.bid, news.block.bidder_slot) == (9, 7)


@pytest.mark.parametrize("phase", [0, 3, 6])
def test_only_the_bid_clock_names_the_block(phase: int) -> None:
    board = tracker()
    feed(board, "STATE 1")
    assert blocks(feed(board, f"CLOCK {phase} 24250 4 4429795 1")) == []


def test_a_reload_during_a_nomination_learns_the_choosing_team_from_the_nomination_clock() -> None:
    board = tracker()
    assert blocks(feed(board, "CLOCK 1 24250 4")) == []  # the draft has not started
    feed(board, "STATE 1")
    (news,) = blocks(feed(board, "CLOCK 1 24250 4"))
    assert (news.block, news.nominating_slot) == (None, 4)
    assert blocks(feed(board, "CLOCK 1 23250 4")) == []  # a tick is nothing new
    (news,) = blocks(feed(board, "CLOCK 1 25000 5"))  # the turn moved on
    assert news.nominating_slot == 5
    feed(board, "BID 5 4429795 1 25000 25000")
    assert blocks(feed(board, "CLOCK 1 24000 6")) == []  # somebody is up: the block says who
    assert board.choosing is None


def test_the_nomination_clock_names_nobody_in_a_snake_room() -> None:
    snake = tracker(draft_type="SNAKE")
    assert blocks(feed(snake, "STATE 1", "CLOCK 1 24250 4")) == []


def test_a_sold_player_never_goes_back_on_the_block() -> None:
    board = tracker()
    feed(board, "STATE 1", "BID 4 4429795 45 25000 900")
    assert [b.block for b in blocks(feed(board, "SOLD 4 4429795 2 45"))] == [None]
    # A late tick or bid for him (reordered or resent lines) is not news.
    late = feed(board, "CLOCK 2 400 4 4429795 45", "BID 7 4429795 46 25000 300")
    assert blocks(late) == []
    assert board.block is None
    # The next player up is.
    (news,) = blocks(feed(board, "BID 2 4242335 1 25000 25000"))
    assert news.block is not None
    assert news.block.player_key == "espn:4242335"


def test_the_end_of_bidding_moving_by_two_seconds_or_more_is_news() -> None:
    board = tracker()
    feed(board, "STATE 1", "CLOCK 2 20000 4 4429795 5")
    # 1.9 s later the clock says 1.9 s less: the same end, within the slack.
    assert blocks(feed(board, "CLOCK 2 20000 4 4429795 5", at=NOW + timedelta(seconds=1.9))) == []
    # The same bid with its end 2 s later (a bid under 10 s puts the clock back).
    (news,) = blocks(feed(board, "CLOCK 2 20000 4 4429795 5", at=NOW + timedelta(seconds=2)))
    assert news.block is not None
    assert news.block.ends_at == NOW + timedelta(seconds=22)
    # And 2 s earlier than the last word, too.
    (news,) = blocks(feed(board, "CLOCK 2 16000 4 4429795 5", at=NOW + timedelta(seconds=2)))
    assert news.block is not None
    assert news.block.ends_at == NOW + timedelta(seconds=18)


def test_an_id_too_long_for_the_block_gives_no_block_not_a_cut_one() -> None:
    board = tracker()
    feed(board, "STATE 1", "BID 2 4242335 3 25000 20000")
    assert board.block is not None
    (news,) = blocks(feed(board, "BID 2 12345678 4 25000 19000"))  # espn:12345678
    assert news.block is None
    assert board.block is None


def test_clocks_before_the_draft_and_in_snake_rooms_leave_the_block_alone() -> None:
    board = tracker()
    assert blocks(feed(board, "CLOCK 0 70080", "CLOCK 2 24250 4 4429795 1")) == []
    snake = tracker(draft_type="SNAKE")
    assert blocks(feed(snake, "STATE 1", "NOMINATION 1 25000", "BID 1 4429795 1 25000 25000")) == []


# ------------------------------------------------------------------------ INIT


SOLD_BEFORE_RELOAD = [(1, 4429795), (1, 4242335), (7, 4430807), (8, 3117251)]
PRICES = [46, 45, 48, 43]


def auction_init(prices: list[int] | None = PRICES) -> str:
    blob = encode_init(
        SOLD_BEFORE_RELOAD,
        league_id=LEAGUE,
        board_size=len(TEAMS) * 16,
        board_teams=[TEAMS[n % 8] for n in range(len(TEAMS) * 16)],
        my_team=3,
        prices=prices,
    )
    return f"INIT {blob} {'#' * 2048}"


def test_init_records_carry_the_price() -> None:
    blob = auction_init().split()[1]
    picks, untyped = read_init(blob, league_id=LEAGUE)
    assert not untyped
    assert [(p.team_id, p.player_id, p.price) for p in picks] == [
        (team, player, price)
        for (team, player), price in zip(SOLD_BEFORE_RELOAD, PRICES, strict=True)
    ]
    board = read_board(blob, league_id=LEAGUE)
    assert [b.price for b in board[:4]] == PRICES
    assert board[4].player_id is None
    assert board[4].price is None


@pytest.mark.parametrize(
    ("price", "read"), [(0, 0), (MAX_PRICE, MAX_PRICE), (MAX_PRICE + 1, None), (-3, None)]
)
def test_an_init_price_out_of_range_is_not_read(price: int, read: int | None) -> None:
    blob = encode_init([(1, 4429795)], league_id=LEAGUE, prices=[price])
    (pick,) = read_init(blob, league_id=LEAGUE)[0]
    assert pick.price == read
    board = tracker()
    feed(board, f"INIT {blob}")
    # $0 or unreadable: no price rather than a wrong one.
    assert board.picks[1].auction_amount == (read or None)


def test_a_reload_mid_auction_restores_sales_and_prices() -> None:
    board = tracker()
    engine = DraftEngine(board.context)
    engine.apply_all(feed(board, "STATE 1", auction_init()))
    assert [p.auction_amount for p in board.picks.values()] == PRICES
    engine.apply_all(feed(board, "SOLD 2 4362628 4 46"))
    assert board.picks[5].auction_amount == 46
    left = {t.manager_id: t.budget_left for t in engine.snapshot().teams}
    assert (left["1"], left["2"], left["7"], left["8"]) == (109, 154, 152, 157)


def test_init_prices_put_right_a_price_heard_wrong() -> None:
    board = tracker()
    feed(board, "STATE 1", "SOLD 1 4429795 2 45")  # one dollar short
    events = feed(board, auction_init())
    assert PicksInvalidated(from_pick_no=1) in events
    assert [p.auction_amount for p in board.picks.values()] == PRICES


def test_the_same_init_twice_changes_nothing() -> None:
    board = tracker()
    feed(board, auction_init())
    assert sales(feed(board, auction_init())) == []


def test_a_snake_rooms_init_prices_are_ignored() -> None:
    board = tracker(draft_type="SNAKE")
    feed(board, auction_init())
    assert all(p.auction_amount is None for p in board.picks.values())


def test_init_without_prices_still_gives_the_sales() -> None:
    board = tracker()
    feed(board, auction_init(prices=None))
    assert [p.auction_amount for p in board.picks.values()] == [None] * 4


# ------------------------------------------------------------------------ the feed


@pytest.mark.parametrize("line", ["SOLD x y", "BID 1", "NOMINATION nobody"])
async def test_unreadable_auction_lines_raise_the_layout_alarm(line: str) -> None:
    clock = [0.0]
    source = EspnDraftSource(context(), PlayerResolver(None, {}), monotonic=lambda: clock[0])
    source.push(["STATE 1"])
    limit = source.limits.unreadable_picks
    source.push([line] * (limit - 1))
    assert source.unreadable == limit - 1
    assert source._trouble()[0] is None
    source.push([line])
    trouble = source._trouble()[0]
    assert trouble is not None
    assert "can't read" in trouble
    # A sale read clears it.
    source.push(["SOLD 1 4429795 2 46"])
    assert source.unreadable == 0
    assert source._trouble()[0] is None


async def test_the_feed_reads_auction_lines_and_counts_them_as_the_room_heard() -> None:
    clock = [0.0]
    source = EspnDraftSource(context(), PlayerResolver(None, {}), monotonic=lambda: clock[0])
    clock[0] = 100.0
    result = source.push(
        ["STATE 1", "NOMINATION 4 25000", "BID 4 4429795 1 25000 25000", "SOLD 1 4429795 2 46"]
    )
    assert result.lines == 4
    assert result.picks == 1
    assert source.lines_refused == 0
    assert source.last_heard == 100.0
    assert source.tracker.picks[1].auction_amount == 46
    # Lines the extension never forwards stay unread.
    source.push(["PASSED 3 4685382 false", "BID_ACK 3 4429160 34"])
    assert source.lines_refused == 2
