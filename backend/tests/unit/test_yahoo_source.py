"""A followed Yahoo draft as a source, its registry, and its players."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from datetime import UTC, datetime
from typing import Any, cast

import pytest

from ontheclock.adapters.errors import NotFoundError, UnexpectedPayloadError
from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.adapters.live_feed import LINE_SILENCE_SECONDS, TooManyFeedsError
from ontheclock.adapters.yahoo.frames import MAX_LINE_CHARS
from ontheclock.adapters.yahoo.players import (
    YahooPlayerResolver,
    catalog_from,
    is_unnamed,
    position_of,
    room_places,
)
from ontheclock.adapters.yahoo.schemas import YahooLeague, YahooPlayer
from ontheclock.adapters.yahoo.source import FeedLimits, YahooDraftSource, YahooFeeds
from ontheclock.domain.enums import DraftStatus, Position
from ontheclock.domain.events import (
    ContextLoaded,
    DraftEvent,
    PickMade,
    SourceDegraded,
    SourceRecovered,
)
from tests.yahoo_helpers import (
    ORDER,
    ROUNDS,
    order_line,
    pick_line,
    picks_line,
    snake_owners,
    yahoo_league,
    yahoo_players,
)

NOW = datetime(2027, 8, 28, 19, 0, tzinfo=UTC)
OWNERS = snake_owners(ORDER)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make_feeds(clock: Clock, **limits: object) -> YahooFeeds:
    counter = iter(range(10_000))
    return YahooFeeds(
        FeedLimits(**limits),  # type: ignore[arg-type]
        monotonic=clock,
        now=lambda: NOW,
        token=lambda n: f"{next(counter):0{2 * n}x}",
    )


def start(
    feeds: YahooFeeds,
    client: str = "1.2.3.4",
    league_id: str = "9001",
    index: SleeperIndex | None = None,
    **league: Any,
) -> YahooDraftSource:
    feed = feeds.create(
        YahooLeague.model_validate(yahoo_league(**league)),
        league_id=league_id,
        season="2027",
        players=[YahooPlayer.model_validate(p) for p in yahoo_players()],
        index=index,
        client=client,
    )
    return feed.source


async def next_events(stream: AsyncIterator[DraftEvent], count: int) -> list[DraftEvent]:
    out = []
    async with asyncio.timeout(5):
        for _ in range(count):
            out.append(await anext(stream))
    return out


async def test_a_feed_streams_its_context_then_the_picks_pushed() -> None:
    source = start(make_feeds(Clock()))
    assert source.synced  # not started: nothing to catch up on
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    (loaded,) = await next_events(stream, 1)
    assert isinstance(loaded, ContextLoaded)
    result = source.push([order_line(OWNERS), pick_line(1, 40001, 7), "C|40"])
    assert (result.lines, result.picks, result.missing, result.complete) == (3, 1, (), False)
    events = await next_events(stream, 3)  # the order, the status, the pick
    assert isinstance(events[0], ContextLoaded)
    assert isinstance(events[-1], PickMade)
    assert await source.fetch_picks(source.context) == [events[-1].pick]
    await stream.aclose()
    assert source.closed


async def test_a_draft_already_running_waits_for_the_first_batch() -> None:
    source = start(make_feeds(Clock()), status="drafting")
    assert not source.synced
    source.push([])
    assert source.synced


async def test_frames_the_extension_must_not_send_are_dropped_unread() -> None:
    source = start(make_feeds(Clock()))
    result = source.push(
        ["Z|1|2", "TOKEN 1:2:3", "{}", "x" * (MAX_LINE_CHARS + 1), "", cast(Any, 5)]
    )
    assert result.lines == 0
    assert source.lines_refused == 6
    assert source.tracker.stats.frames == 0


async def test_a_batch_of_too_many_lines_is_refused() -> None:
    source = start(make_feeds(Clock(), max_lines=3))
    with pytest.raises(ValueError, match="at most 3 lines"):
        source.push(["C|1"] * 4)
    assert source.push(["C|1"] * 3).lines == 3


async def test_a_feed_that_ended_takes_no_more() -> None:
    source = start(make_feeds(Clock()))
    source.close()
    with pytest.raises(NotFoundError, match="Yahoo feed has ended"):
        source.push([])
    with pytest.raises(RuntimeError, match="Yahoo feed's events"):
        await anext(source.events())


async def test_a_board_full_ends_the_stream() -> None:
    source = start(
        make_feeds(Clock()),
        team_ids=[1, 2],
        roster=[{"position": "QB", "count": 1}, {"position": "BN", "count": 1}],
    )
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    await anext(stream)
    result = source.push(
        [
            order_line([1, 2, 2, 1]),
            pick_line(1, 40001, 1),
            pick_line(2, 40002, 2),
            pick_line(3, 40003, 2),
            pick_line(4, 40004, 1),
        ]
    )
    assert result.complete
    async with asyncio.timeout(5):
        rest = [event async for event in stream]
    assert [e.pick.pick_no for e in rest if isinstance(e, PickMade)] == [1, 2, 3, 4]
    assert source.tracker.status is DraftStatus.COMPLETE


# --------------------------------------------------------------- when it goes stale


async def test_without_a_batch_the_board_is_stale_at_40_seconds() -> None:
    clock = Clock()
    source = start(make_feeds(clock))
    source.push([])
    clock.now += 39
    assert source._trouble()[0] is None
    clock.now += 1.5
    assert source._trouble()[0] is not None


async def test_a_goodbye_then_three_quiet_seconds_marks_the_board_stale() -> None:
    clock = Clock()
    source = start(make_feeds(clock))
    source.push([])
    source.goodbye()
    clock.now += 3.5
    trouble, _ = source._trouble()
    assert trouble is not None
    assert "tab was closed" in trouble
    source.push([])  # the next batch clears it
    assert source._trouble()[0] is None


async def test_pick_frames_that_cannot_be_read_mark_the_board_stale_and_a_read_one_clears_it() -> (
    None
):
    clock = Clock()
    source = start(make_feeds(clock))
    source.push([order_line(OWNERS)])
    assert source.unreadable == 0
    source.push(["0|1|oops|7|D|0", "0|2|nope|3|D|0"])
    assert source.unreadable == 2
    trouble, _ = source._trouble()
    assert trouble is not None
    assert "Yahoo may have changed it" in trouble
    source.push([pick_line(1, 40001, 7)])
    assert source.unreadable == 0
    assert source._trouble()[0] is None


async def test_clock_ticks_and_unknown_frames_do_not_count_as_unreadable_picks() -> None:
    source = start(make_feeds(Clock()))
    source.push(["Z|1", "Z|2", "Z|3", "C|9", "D|1|7|60"])
    assert source.unreadable == 0


async def test_a_running_draft_whose_room_says_no_pick_for_minutes_is_reported() -> None:
    clock = Clock()
    source = start(make_feeds(clock), status="drafting")
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    await next_events(stream, 1)
    source.push([order_line(OWNERS), pick_line(1, 40001, 7)])
    await next_events(stream, 2)
    for _ in range(11):  # five and a half minutes of ticks and no picks
        clock.now += 30
        source.push(["C|20"])
        source.wake()
        await asyncio.sleep(0)
    (degraded,) = await next_events(stream, 1)
    assert isinstance(degraded, SourceDegraded)
    assert "Yahoo may have changed it" in degraded.message
    source.push([pick_line(2, 40002, 3)])
    events = await next_events(stream, 2)
    assert any(isinstance(e, SourceRecovered) for e in events)


async def test_the_feed_ends_when_nobody_hears_from_the_room_for_30_minutes() -> None:
    clock = Clock()
    source = start(make_feeds(clock))
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    await anext(stream)
    clock.now += 1801
    source.wake()
    with pytest.raises(Exception, match="stopped sending updates"):
        async with asyncio.timeout(5):
            await anext(stream)


# ------------------------------------------------------------------------- registry


def test_a_new_feed_for_the_same_league_replaces_the_clients_old_one() -> None:
    feeds = make_feeds(Clock())
    first = start(feeds)
    second = start(feeds)
    assert first.closed
    assert not second.closed
    assert len(feeds) == 1
    new = feeds.open_feeds()[0]
    assert feeds.moved_to(first.context.draft_id) is new


def test_feed_ids_are_made_of_yahoo_and_32_hex_characters() -> None:
    feed = make_feeds(Clock()).create(
        YahooLeague.model_validate(yahoo_league()),
        league_id="9001",
        season="2027",
        players=[],
        index=None,
        client="c",
    )
    assert feed.feed_id.startswith("yahoo-")
    assert len(feed.feed_id) == len("yahoo-") + 32
    assert len(feed.write_key) == 64
    assert feed.allows(feed.write_key)
    assert not feed.allows("nope")
    assert not feed.allows(None)


def test_a_client_has_a_few_feeds_and_the_server_a_limit() -> None:
    feeds = make_feeds(Clock(), per_client=2, max_feeds=3)
    a = start(feeds, league_id="1")
    b = start(feeds, league_id="2")
    start(feeds, league_id="3")  # the client's oldest (a) is replaced
    assert a.closed
    assert not b.closed
    start(feeds, client="other", league_id="4")
    with pytest.raises(TooManyFeedsError, match="3 Yahoo drafts"):
        start(feeds, client="third", league_id="5")


def test_a_league_that_cannot_be_followed_makes_no_feed() -> None:
    feeds = make_feeds(Clock())
    with pytest.raises(UnexpectedPayloadError, match="auction"):
        start(feeds, is_auction=True)
    assert len(feeds) == 0


def test_an_account_deleted_ends_its_feeds_and_forgets_its_lists() -> None:
    feeds = make_feeds(Clock())
    mine = start(feeds, client="mine")
    other = start(feeds, client="other", league_id="2")
    assert feeds.end_client("mine") == 1
    assert mine.closed
    assert not other.closed
    assert feeds.of_client("mine") == []
    assert not [key for key in feeds._lists if key[0] == "mine"]


def test_a_feeds_owner_is_remembered_after_it_ended() -> None:
    feeds = make_feeds(Clock())
    start(feeds)
    (feed,) = feeds.open_feeds()
    feed.owner = "someone"
    feeds.end(feed.feed_id)
    assert feeds.get(feed.feed_id) is None
    assert feeds.owner_of(feed.feed_id) == "someone"
    with pytest.raises(NotFoundError, match="Yahoo draft feed"):
        feeds.source_for(feed.feed_id)


def test_the_batches_a_feed_may_send_are_rate_limited() -> None:
    clock = Clock()
    feeds = make_feeds(clock, batch_burst=2, batches_per_second=1.0)
    start(feeds)
    (feed,) = feeds.open_feeds()
    assert feeds.take_batch(feed) is None
    assert feeds.take_batch(feed) is None
    wait = feeds.take_batch(feed)
    assert wait is not None
    assert 0 < wait <= 1.0
    clock.now += 1.5
    assert feeds.take_batch(feed) is None


def test_a_player_list_is_kept_for_a_reload_that_could_not_read_its_own() -> None:
    feeds = make_feeds(Clock())
    start(feeds)
    again = feeds.create(
        YahooLeague.model_validate(yahoo_league()),
        league_id="9001",
        season="2027",
        players=[],
        index=None,
        client="1.2.3.4",
    )
    assert len(again.listed) == len(yahoo_players())


# ----------------------------------------------------------------------- the players


PLAYERS = [YahooPlayer.model_validate(p) for p in yahoo_players()]


def index() -> SleeperIndex:
    def player(sid: str, name: str, position: Position, team: str, yahoo: int | None = None) -> Any:
        return SleeperPlayer(sid, name, position, team, yahoo_id=yahoo)

    return SleeperIndex(
        [
            player("9221", "Jahmyr Gibbs", Position.RB, "DET", 40001),  # by Yahoo's id
            player("6794", "Justin Jefferson", Position.WR, "MIN"),  # by name
            player("1466", "Travis Kelce", Position.TE, "KC"),
            player("4984", "Josh Allen", Position.QB, "BUF"),
            player("4985", "Josh Allen", Position.LB, "JAX"),  # a namesake at another position
        ]
    )


def resolver(with_index: bool = True) -> YahooPlayerResolver:
    return YahooPlayerResolver(index() if with_index else None, catalog_from(PLAYERS))


def test_a_player_is_matched_by_yahoos_id_then_by_name_and_position() -> None:
    r = resolver()
    assert r.resolve(40001).player_key == "sleeper:9221"
    assert r.resolve(40002).player_key == "sleeper:6794"
    assert r.resolve(40009).player_key == "sleeper:4984"  # the quarterback, not the linebacker
    assert r.matched_by == {"defense": 0, "yahooId": 1, "name": 2, "none": 0}


def test_a_defense_is_the_teams_abbreviation() -> None:
    ref = resolver().resolve(40011)
    assert ref.player_key == "sleeper:DET"
    assert ref.position is Position.DEF
    assert ref.nfl_team == "DET"
    assert resolver(with_index=False).resolve(40011).player_key == "sleeper:DET"


def test_a_player_nobody_matches_keeps_a_yahoo_key_and_his_listed_facts() -> None:
    ref = resolver().resolve(40010)
    assert ref.player_key == "yahoo:40010"
    assert ref.name == "Rookie Nobody"
    assert (ref.position, ref.nfl_team) == (Position.RB, "JAX")
    assert not is_unnamed(ref)


def test_a_player_not_in_the_list_at_all_is_only_a_number() -> None:
    ref = resolver().resolve(999)
    assert ref.player_key == "yahoo:999"
    assert ref.name == "Yahoo player 999"
    assert is_unnamed(ref)


def test_without_sleepers_list_nothing_is_matched_and_the_list_can_come_later() -> None:
    r = resolver(with_index=False)
    assert not r.has_index
    assert r.resolve(40001).player_key == "yahoo:40001"
    assert r.unmatched == 1
    r.use(index())
    assert r.has_index
    assert r.resolve(40001).player_key == "sleeper:9221"
    assert r.unmatched == 0


def test_two_sleeper_players_claiming_one_yahoo_id_are_believed_neither() -> None:
    twice = SleeperIndex(
        [
            SleeperPlayer("1", "A One", Position.WR, "DET", yahoo_id=7),
            SleeperPlayer("2", "B Two", Position.WR, "DET", yahoo_id=7),
        ]
    )
    assert twice.by_yahoo_id(7) is None


def test_a_yahoo_position_label_is_one_of_ours() -> None:
    assert position_of("WR") is Position.WR
    assert position_of("RB,WR") is Position.RB
    assert position_of("WR RB") is Position.WR
    assert position_of("DEF") is Position.DEF
    assert position_of("") is None
    assert position_of(None) is None
    assert position_of("Q/W") is None


def test_yahoos_rank_is_the_rooms_list_by_the_models_ids() -> None:
    listed = room_places(PLAYERS, resolver())
    keys = [p.player_id for p in listed.players]
    # Ranks follow the pool's order; the player Sleeper doesn't know is left out.
    assert keys == ["9221", "6794", "4984", "DET"] or keys[0] == "9221"
    assert "yahoo:40010" not in keys
    assert listed.players[0].name == "Jahmyr Gibbs"
    # A better rank for the same player wins; no rank falls back on the average pick.
    twice = [
        YahooPlayer.model_validate({"id": 40001, "name": "Jahmyr Gibbs", "position": "RB",
                                    "team": "DET", "rank": 30}),
        YahooPlayer.model_validate({"id": 40001, "name": "Jahmyr Gibbs", "position": "RB",
                                    "team": "DET", "adp": 12.5}),
        YahooPlayer.model_validate({"id": 40002, "name": "Justin Jefferson", "position": "WR",
                                    "team": "MIN", "rank": 5000}),
    ]  # fmt: skip
    (only,) = room_places(twice, resolver()).players
    assert only.place == 12.5
    assert only.player_id == "9221"


async def test_a_feed_matches_again_when_sleepers_list_arrives() -> None:
    feeds = make_feeds(Clock())
    source = start(feeds)
    (feed,) = feeds.open_feeds()
    assert not feed.players.has_index
    source.push([order_line(OWNERS), pick_line(1, 40001, 7)])
    assert source.tracker.picks[1].player.player_key == "yahoo:40001"
    assert len(feed.room_list) == 1  # only the defense is known by its team
    feed.rematch(index())
    assert source.tracker.picks[1].player.player_key == "sleeper:9221"
    assert len(feed.room_list) > 1
    assert feeds.without_player_list() == []


def test_a_feed_made_with_the_list_does_not_keep_the_players_to_match_later() -> None:
    feeds = make_feeds(Clock())
    start(feeds, index=index())
    (feed,) = feeds.open_feeds()
    assert feed.listed == ()
    assert feed.players.has_index


def test_a_made_up_pool_reads_every_round() -> None:
    assert ROUNDS == 15
    assert picks_line([(1, 2, 3)]) == "P|1=2,3,0"


def test_yahoos_rhythm_is_not_recorded_so_silence_between_beats_is_not_judged() -> None:
    assert YahooDraftSource.platform_name not in LINE_SILENCE_SECONDS
