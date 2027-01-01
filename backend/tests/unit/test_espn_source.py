"""The ESPN feed as a draft source, and the registry of feeds."""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import AsyncGenerator, AsyncIterator
from datetime import UTC, datetime
from typing import Any, cast

import pytest

from ontheclock.adapters.errors import NotFoundError, PlatformUnavailableError, WatchTimeoutError
from ontheclock.adapters.espn.frames import MAX_LINE_CHARS, encode_init
from ontheclock.adapters.espn.schemas import EspnLeague, EspnPlayer
from ontheclock.adapters.espn.source import (
    EspnDraftSource,
    EspnFeeds,
    FeedLimits,
    TooManyFeedsError,
)
from ontheclock.domain.enums import DraftStatus
from ontheclock.domain.events import (
    ContextLoaded,
    DraftEvent,
    PickMade,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from ontheclock.sessions import DraftHub
from tests.espn_helpers import espn_league, espn_players

NOW = datetime(2027, 8, 28, 19, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make_feeds(clock: Clock, **limits: object) -> EspnFeeds:
    counter = iter(range(10_000))
    return EspnFeeds(
        FeedLimits(**limits),  # type: ignore[arg-type]
        monotonic=clock,
        now=lambda: NOW,
        token=lambda n: f"{next(counter):0{2 * n}x}",
    )


def start(
    feeds: EspnFeeds, client: str = "1.2.3.4", league_id: str = "424242", **league: object
) -> EspnDraftSource:
    feed = feeds.create(
        EspnLeague.model_validate(espn_league(**league)),  # type: ignore[arg-type]
        league_id=league_id,
        season="2027",
        players=[EspnPlayer.model_validate(p) for p in espn_players()],
        index=None,
        client=client,
    )
    return feed.source


async def next_events(stream: AsyncIterator[DraftEvent], count: int) -> list[DraftEvent]:
    out = []
    async with asyncio.timeout(5):
        for _ in range(count):
            out.append(await anext(stream))
    return out


def owner_line(source: EspnDraftSource, pick_no: int, player: int) -> str:
    return f"SELECTED {source.context.owner_of_pick(pick_no)} {player} 20"


async def test_a_feed_streams_its_context_then_the_picks_pushed() -> None:
    clock = Clock()
    source = start(make_feeds(clock), in_progress=True)
    assert not source.synced
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    (loaded,) = await next_events(stream, 1)
    assert isinstance(loaded, ContextLoaded)
    result = source.push(["STATE 1", owner_line(source, 1, 4429795), "TOKEN 1:2:3:{X}:4"])
    assert result.lines == 2
    assert result.picks == 1
    assert source.lines_refused == 1
    assert source.synced
    (pick,) = await next_events(stream, 1)  # already drafting: STATE 1 changes nothing
    assert isinstance(pick, PickMade)
    assert pick.pick.pick_no == 1
    assert await source.fetch_picks(source.context) == [pick.pick]
    assert await source.load_context() is source.context
    await stream.aclose()
    assert source.closed


async def test_a_draft_not_started_is_synced_from_the_start() -> None:
    assert start(make_feeds(Clock())).synced


async def test_lines_the_extension_must_not_send_are_dropped_unread() -> None:
    source = start(make_feeds(Clock()))
    result = source.push(
        ["JOINED 3 {SWID}", "LEFT 3 {SWID}", "PONG PING%20123", "AUTOSUGGEST 1", "x" * 300_000]
    )
    assert result.lines == 0
    assert source.lines_refused == 5
    assert source.tracker.stats.frames == 0


async def test_only_one_init_per_batch_is_read() -> None:
    source = start(make_feeds(Clock()))
    owners = [int(source.context.owner_of_pick(n)) for n in range(1, 4)]
    blob = encode_init([(team, 2000 + i) for i, team in enumerate(owners)], league_id=424242)
    result = source.push([f"INIT {blob}"] * 5)
    assert result.lines == 1
    assert result.picks == 3
    assert source.lines_refused == 4


async def test_the_newest_init_of_a_batch_is_the_one_read() -> None:
    """The room rejoins after a dropped socket and sends a second INIT, the only word on
    the picks made meanwhile. A server restart has the extension send every line again,
    both INITs in one batch: reading the first one left the board behind for good."""
    source = start(make_feeds(Clock()))
    picks = [(int(source.context.owner_of_pick(n)), 2000 + n) for n in range(1, 8)]
    joined, rejoined = (encode_init(picks[:n], league_id=424242) for n in (2, 6))
    result = source.push(
        [f"INIT {joined}", f"INIT {rejoined}", f"SELECTED {picks[6][0]} {picks[6][1]} 1"]
    )
    assert result.picks == 7
    assert result.missing == ()
    assert source.lines_refused == 1


def rejoining_room(
    source: EspnDraftSource, teams: int, script: list[tuple[str, int]], *, kept: int = 0
) -> list[str]:
    """A snake room's lines. ``script``: ``("heard", n)`` picks up to ``n`` arrive as
    ``SELECTED``; ``("missed", n)`` they are made while the room's socket is down;
    ``("init", n)`` the room rejoins and says the ``n`` picks made so far;
    ``("replaced", n)`` the commissioner gives pick ``n`` another player."""
    order = [t.platform_id for t in source.context.managers]
    owners = [
        int(order[i if (n // teams) % 2 == 0 else teams - 1 - i])
        for n in range(teams * 16)
        for i in [n % teams]
    ]
    picks = [(team, 3000 + n) for n, team in enumerate(owners)]
    lines: list[str] = []
    made = kept
    for what, n in script:
        if what == "heard":
            lines += [f"SELECTED {team} {player} 1" for team, player in picks[made:n]]
        elif what == "init":
            blob = encode_init(picks[:n], league_id=424242)
            lines.append(f"INIT {blob}")
        elif what == "replaced":
            picks[n - 1] = (picks[n - 1][0], 8000 + len(lines))
            continue
        made = max(made, n)
    return lines


def final_board(batches: list[list[str]], **league: Any) -> list[tuple[int, str, str]]:
    source = start(make_feeds(Clock()), **league)
    for batch in batches:
        source.push(batch)
    return [
        (n, p.manager.platform_id, p.player.platform_id)
        for n, p in sorted(source.tracker.picks.items())
    ]


TEN = list(range(1, 11))


@pytest.mark.parametrize("pick_order", [TEN, []], ids=["order known", "no order yet"])
def test_picks_heard_before_a_skipped_init_are_placed_as_line_by_line(
    pick_order: list[int],
) -> None:
    league: dict[str, Any] = {"teams": TEN, "pick_order": pick_order}
    script = [("heard", 2), ("init", 13), ("heard", 15), ("init", 19), ("heard", 20)]
    lines = rejoining_room(start(make_feeds(Clock()), teams=TEN, pick_order=TEN), 10, script)
    together = final_board([lines], **league)
    assert [n for n, _team, _player in together] == list(range(1, 21))
    assert together == final_board([[line] for line in lines], **league)


def test_a_rejoin_in_a_keeper_league_keeps_heard_picks_as_picks() -> None:
    league: dict[str, Any] = {"teams": TEN, "pick_order": TEN, "keeper_count": 1}
    script = [("heard", 3), ("init", 8), ("heard", 9)]
    lines = rejoining_room(start(make_feeds(Clock()), **league), 10, script)
    source = start(make_feeds(Clock()), **league)
    source.push(lines)
    assert sorted(source.tracker.picks) == list(range(1, 10))
    assert not any(pick.is_keeper for pick in source.tracker.picks.values())


@pytest.mark.parametrize("seed", range(150))
def test_a_resent_backlog_gives_the_board_of_line_by_line(seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311 (test cases, not secrets)
    teams = list(range(1, rng.randint(4, 12) + 1))
    league: dict[str, Any] = {"teams": teams, "pick_order": rng.choice([teams, []])}
    script: list[tuple[str, int]] = []
    made = 0
    for _ in range(rng.randint(1, 4)):
        made += rng.randint(0, 9)
        script.append(("heard", made))
        made += rng.randint(1, 8)
        script.append(("missed", made))
        if rng.random() < 0.5:
            script.append(("replaced", rng.randint(1, made)))
        script.append(("init", made))
    script.append(("heard", made + rng.randint(0, 4)))
    room = start(make_feeds(Clock()), teams=teams, pick_order=teams)
    lines = rejoining_room(room, len(teams), script)
    assert final_board([lines], **league) == final_board([[x] for x in lines], **league)


@pytest.mark.parametrize("made", [5, 8])
def test_a_resent_line_for_a_pick_since_replaced_does_not_bring_it_back(made: int) -> None:
    script = [("heard", 5), ("missed", made), ("replaced", 5), ("init", made)]
    lines = rejoining_room(start(make_feeds(Clock()), teams=TEN, pick_order=TEN), 10, script)
    together = final_board([lines], teams=TEN, pick_order=TEN)
    assert [n for n, _team, _player in together] == list(range(1, made + 1))
    assert together == final_board([[line] for line in lines], teams=TEN, pick_order=TEN)


def test_an_unreadable_newest_init_falls_back_on_the_one_before() -> None:
    source = start(make_feeds(Clock()))
    picks = [(int(source.context.owner_of_pick(n)), 2000 + n) for n in range(1, 7)]
    good = f"INIT {encode_init(picks, league_id=424242)}"
    assert source.push([good, "INIT !!!!"]).picks == 6


def test_an_init_too_long_to_read_or_a_line_that_is_no_text_is_not_counted() -> None:
    source = start(make_feeds(Clock()))
    picks = [(int(source.context.owner_of_pick(n)), 2000 + n) for n in range(1, 4)]
    good = f"INIT {encode_init(picks, league_id=424242)}"
    result = source.push([good, "INIT " + "A" * MAX_LINE_CHARS, None])  # type: ignore[list-item]
    assert result.picks == 3
    assert source.lines_refused == 2


async def test_a_batch_too_long_is_refused() -> None:
    source = start(make_feeds(Clock(), max_lines=3))
    with pytest.raises(ValueError, match="at most 3"):
        source.push(["STATE 1"] * 4)


async def test_a_quiet_room_is_reported_then_given_up_on() -> None:
    clock = Clock()
    source = start(make_feeds(clock, quiet_seconds=90, give_up_seconds=1800))
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    await next_events(stream, 1)
    source.push([])
    clock.now += 91
    source.wake()
    (degraded,) = await next_events(stream, 1)
    assert isinstance(degraded, SourceDegraded)
    source.push([])
    (recovered,) = await next_events(stream, 1)
    assert isinstance(recovered, SourceRecovered)
    clock.now += 1801
    source.wake()
    with pytest.raises(PlatformUnavailableError, match="stopped sending"):
        await next_events(stream, 2)
    assert source.closed
    with pytest.raises(NotFoundError):
        source.push([])


# ------------------------------------------- the draft tab goes away
# The extension beats every 10 s and says goodbye when its tab's port closes, so a closed
# tab or a sleeping computer is a warning within seconds, not after 90.


async def degraded_after(source: EspnDraftSource, clock: Clock, seconds: float) -> bool:
    """Whether the board is marked stale once ``seconds`` have passed, with no push."""
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    await next_events(stream, 1)
    clock.now += seconds
    source.wake()
    try:
        async with asyncio.timeout(0.5):
            event = await anext(stream)
    except TimeoutError:
        return False
    finally:
        await stream.aclose()
    return isinstance(event, SourceDegraded)


async def test_a_goodbye_then_three_quiet_seconds_marks_the_board_stale() -> None:
    clock = Clock()
    source = start(make_feeds(clock))
    source.push([])
    source.goodbye()
    source.goodbye()  # repeats don't move the time
    assert source._trouble()[0] is None  # not yet: a reload may follow
    clock.now += 2.9
    assert source._trouble()[0] is None
    clock.now += 0.2
    trouble, _ = source._trouble()
    assert trouble is not None
    assert "tab was closed" in trouble
    assert not source.closed  # the feed itself goes on


async def test_a_goodbye_is_reported_by_the_event_stream_after_the_wait() -> None:
    clock = Clock()
    source = start(make_feeds(clock))
    source.push([])
    source.goodbye()
    assert not await degraded_after(source, clock, 1)
    source2 = start(make_feeds(clock := Clock()))
    source2.push([])
    source2.goodbye()
    assert await degraded_after(source2, clock, 3.5)


async def test_a_later_goodbye_does_not_move_the_time() -> None:
    clock = Clock()
    source = start(make_feeds(clock))
    source.push([])
    source.goodbye()
    clock.now += 2
    source.goodbye()
    clock.now += 1.1  # 3.1 s since the first
    assert source._trouble()[0] is not None


async def test_a_goodbye_wakes_the_stream_by_itself_on_the_real_clock() -> None:
    source = start(make_feeds(time.monotonic, goodbye_grace_seconds=0.3))  # type: ignore[arg-type]
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    await next_events(stream, 1)
    source.push([])
    waiting = asyncio.ensure_future(anext(stream))
    await asyncio.sleep(0.05)  # the stream is now asleep until its next timer
    source.goodbye()
    try:
        async with asyncio.timeout(2):
            event = await waiting
    finally:
        await stream.aclose()
    assert isinstance(event, SourceDegraded)


# ------------------------------------------- the room's socket dies, the tab stays


def beat_for(source: EspnDraftSource, clock: Clock, seconds: int) -> None:
    for _ in range(seconds // 10):
        clock.now += 10
        source.push([])


def test_heartbeats_alone_for_75_seconds_of_a_draft_mean_behind() -> None:
    clock = Clock()
    source = start(make_feeds(clock), in_progress=True)
    source.push(["STATE 1"])
    beat_for(source, clock, 70)
    assert source._trouble()[0] is None
    clock.now += 5
    trouble, _ = source._trouble()
    assert trouble is not None
    assert "lost its connection" in trouble
    source.push(["CLOCK 6 30000 1"])  # heard again
    assert source._trouble()[0] is None


def test_the_clocks_lines_in_bunches_once_a_minute_are_enough() -> None:
    clock = Clock()
    source = start(make_feeds(clock), in_progress=True)
    source.push(["STATE 1"])
    for _ in range(4):  # a hidden tab
        beat_for(source, clock, 60)
        assert source._trouble()[0] is None
        source.push(["CLOCK 6 30000 1"] * 12)


def test_a_room_that_has_not_started_may_be_silent() -> None:
    clock = Clock()
    source = start(make_feeds(clock))
    source.push([])
    beat_for(source, clock, 200)
    assert source._trouble()[0] is None


async def test_a_batch_after_the_goodbye_means_it_never_goes_stale() -> None:
    clock = Clock()
    source = start(make_feeds(clock))
    source.push([])
    source.goodbye()
    clock.now += 2
    source.push([])  # the reloaded tab's first beat
    clock.now += 60
    source.push([])
    clock.now += 5
    assert source._trouble()[0] is None


async def test_a_stale_board_after_a_goodbye_recovers_with_the_next_batch() -> None:
    clock = Clock()
    source = start(make_feeds(clock))
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    await next_events(stream, 1)
    source.push([])
    source.goodbye()
    clock.now += 4
    source.wake()
    (degraded,) = await next_events(stream, 1)
    assert isinstance(degraded, SourceDegraded)
    source.push([])
    (recovered,) = await next_events(stream, 1)
    assert isinstance(recovered, SourceRecovered)
    await stream.aclose()


async def test_a_goodbye_to_an_ended_feed_is_ignored() -> None:
    source = start(make_feeds(Clock()))
    source.close()
    source.goodbye()
    assert source._goodbye_at is None


async def test_without_a_goodbye_or_batch_the_board_is_stale_at_40_seconds() -> None:
    clock = Clock()
    source = start(make_feeds(clock))
    source.push([])
    clock.now += 39
    assert source._trouble()[0] is None
    clock.now += 1.5
    assert source._trouble()[0] is not None


async def test_a_beat_every_30_seconds_never_goes_stale() -> None:
    clock = Clock()
    source = start(make_feeds(clock))
    for _ in range(20):  # an older extension's 30 s beat stays inside the 40 s
        clock.now += 30
        source.push([])
        assert source._trouble()[0] is None


def test_the_goodbye_grace_must_be_positive() -> None:
    with pytest.raises(ValueError, match="goodbye_grace_seconds"):
        FeedLimits(goodbye_grace_seconds=0)


# ------------------------------------------- a draft room the server can't read
# The tab sends a heartbeat every 10 s whatever the room says, so "no batches" never
# fires when ESPN changes its draft room: the tap hears no socket it knows, or lines it
# can't read. Without these checks the board froze with no warning while the advice
# kept naming players already taken.


async def beats_for(source: EspnDraftSource, clock: Clock, seconds: int) -> None:
    """The tab's heartbeats, every 30 s, for ``seconds``, with the room's clock ticks
    (which go on whatever ESPN did to its pick lines)."""
    for _ in range(seconds // 30):
        clock.now += 30
        source.push(["CLOCK 6 25000 3", "PING"])
        source.wake()
        await asyncio.sleep(0)


async def test_a_running_draft_whose_room_reads_no_picks_is_reported() -> None:
    clock = Clock()
    source = start(make_feeds(clock), in_progress=True)
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    await next_events(stream, 1)
    source.push(["STATE 1", owner_line(source, 1, 4429795)])
    (pick,) = await next_events(stream, 1)
    assert isinstance(pick, PickMade)
    await beats_for(source, clock, 330)  # five and a half minutes of ticks, no picks
    (degraded,) = await next_events(stream, 1)
    assert isinstance(degraded, SourceDegraded)
    assert "draft room" in degraded.message
    source.push([f"SELECTING {source.context.owner_of_pick(2)} 60000"])
    (recovered,) = await next_events(stream, 1)
    assert isinstance(recovered, SourceRecovered)


class Reader:
    """Reads a feed's events as the hub does, all the while, so its checks run while
    the test moves the clock (``next_events`` reads only when asked)."""

    def __init__(self, source: EspnDraftSource) -> None:
        self.got: list[DraftEvent] = []
        self._task = asyncio.create_task(self._read(source))

    async def _read(self, source: EspnDraftSource) -> None:
        async for event in source.events():
            self.got.append(event)

    async def settle(self) -> list[DraftEvent]:
        for _ in range(20):
            await asyncio.sleep(0)
        return self.got

    def close(self) -> None:
        self._task.cancel()

    def kinds(self) -> list[type]:
        return [type(e) for e in self.got]


async def ticks_for(source: EspnDraftSource, clock: Clock, reader: Reader, seconds: int) -> None:
    """Heartbeats and clock ticks every 30 s for ``seconds``, read as they come."""
    for _ in range(seconds // 30):
        clock.now += 30
        source.push(["CLOCK 6 25000 3", "PING"])
        source.wake()
        await reader.settle()


async def test_a_long_pick_timer_gives_the_room_longer_before_it_counts_as_silent() -> None:
    clock = Clock()
    source = start(make_feeds(clock), in_progress=True)
    source.tracker.context = source.context.model_copy(
        update={"settings": source.context.settings.model_copy(update={"pick_timer_seconds": 180})}
    )
    reader = Reader(source)
    try:
        source.push(["STATE 1", owner_line(source, 1, 4429795)])
        await reader.settle()
        await ticks_for(source, clock, reader, 510)  # 8.5 minutes: under three 3-min picks
        assert SourceDegraded not in reader.kinds()
        await ticks_for(source, clock, reader, 60)  # past nine minutes: three picks' time
        assert reader.kinds()[-1] is SourceDegraded
    finally:
        reader.close()


async def test_a_draft_not_started_may_be_silent() -> None:
    clock = Clock()
    source = start(make_feeds(clock))
    assert source.context.status is DraftStatus.PRE_DRAFT
    reader = Reader(source)
    try:
        await ticks_for(source, clock, reader, 1200)  # twenty minutes in the lobby
        assert SourceDegraded not in reader.kinds()
        source.push([f"SELECTING {source.context.owner_of_pick(1)} 60000"])
        await reader.settle()
        assert reader.kinds()[-1] is StatusChanged  # the draft began, and nothing else
    finally:
        reader.close()


async def test_odd_lines_that_are_not_picks_do_not_count_as_unreadable_picks() -> None:
    clock = Clock()
    source = start(make_feeds(clock), in_progress=True)
    reader = Reader(source)
    try:
        source.push(["STATE 1", owner_line(source, 1, 4429795)])
        source.push(["CLOCK {odd}", "AUTODRAFT {odd}", "CLOCK ?", "AUTODRAFT ?"])
        await reader.settle()
        assert SourceDegraded not in reader.kinds()
    finally:
        reader.close()


async def test_picks_filled_in_do_not_clear_a_room_that_is_still_unreadable() -> None:
    clock = Clock()
    source = start(make_feeds(clock), in_progress=True)
    reader = Reader(source)
    try:
        source.push([owner_line(source, 2, 4262921)])  # pick 1 never came: stale
        source.push(["SELECTED x", "SELECTED y"])  # and the room can't be read
        await reader.settle()
        held = len(reader.got)
        # Pick 1 arrives (the gap closes), but the pick lines after it still can't be
        # read: the board stays stale.
        source.push([owner_line(source, 1, 4429795), "SELECTED z", "SELECTED w"])
        await reader.settle()
        assert SourceRecovered not in reader.kinds()[held:]
        source.push([owner_line(source, 3, 3929630)])
        await reader.settle()
        assert reader.kinds()[-1] is SourceRecovered
    finally:
        reader.close()


async def test_picks_in_a_form_the_server_cannot_read_are_reported_at_once() -> None:
    clock = Clock()
    source = start(make_feeds(clock), in_progress=True)
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    await next_events(stream, 1)
    source.push(["SELECTED {team:3,player:4429795}"])  # one odd line is not enough
    source.push([owner_line(source, 1, 4429795)])
    (pick,) = await next_events(stream, 1)
    assert isinstance(pick, PickMade)
    source.push(["SELECTED {team:3,player:4262921}", "SELECTING {team:4}"])
    (degraded,) = await next_events(stream, 1)
    assert isinstance(degraded, SourceDegraded)
    assert "can't read" in degraded.message
    source.push([owner_line(source, 2, 4262921)])
    events = await next_events(stream, 2)
    assert isinstance(events[0], PickMade)
    assert isinstance(events[1], SourceRecovered)


async def test_missing_picks_keep_the_board_stale_after_the_room_is_readable_again() -> None:
    clock = Clock()
    source = start(make_feeds(clock), in_progress=True)
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    await next_events(stream, 1)
    source.push(["SELECTED x", "SELECTED y"])
    (degraded,) = await next_events(stream, 1)
    assert isinstance(degraded, SourceDegraded)
    source.push([owner_line(source, 3, 4429795)])  # picks 1 and 2 never came
    events = await next_events(stream, 2)
    assert [type(e) for e in events] == [PickMade, SourceDegraded]  # still stale: the gap
    source.push([owner_line(source, 1, 4262921), owner_line(source, 2, 3929630)])
    events = await next_events(stream, 4)  # pick 1 leaves pick 2 missing, still stale
    assert [type(e) for e in events] == [PickMade, SourceDegraded, PickMade, SourceRecovered]


async def test_the_watch_has_a_time_limit() -> None:
    clock = Clock()
    source = start(make_feeds(clock, max_watch_seconds=100, quiet_seconds=50,
                              give_up_seconds=1000))  # fmt: skip
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    await next_events(stream, 1)
    clock.now += 101
    source.push([])
    with pytest.raises(WatchTimeoutError):
        await next_events(stream, 1)


async def test_a_full_board_ends_the_stream() -> None:
    source = start(make_feeds(Clock()))
    total = source.context.settings.total_picks
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    await next_events(stream, 1)
    source.push([owner_line(source, n, 1000 + n) for n in range(1, total + 1)])
    events = [event async for event in stream]
    assert sum(isinstance(e, PickMade) for e in events) == total
    assert isinstance(events[-1], StatusChanged)
    assert events[-1].current is DraftStatus.COMPLETE


async def test_events_can_be_read_once() -> None:
    source = start(make_feeds(Clock()))
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    await next_events(stream, 1)
    with pytest.raises(RuntimeError, match="once"):
        await anext(source.events())
    await stream.aclose()


async def test_kept_players_come_right_after_the_context() -> None:
    picks = [{"overallPickNumber": 25, "teamId": 1, "playerId": 4429795, "keeper": True}]
    source = start(make_feeds(Clock()), keeper_count=1, picks=picks)
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    _loaded, kept = await next_events(stream, 2)
    assert isinstance(kept, PickMade)
    assert kept.pick.is_keeper
    await stream.aclose()


async def test_a_consumer_that_stopped_reading_can_not_make_the_queue_grow() -> None:
    source = start(make_feeds(Clock(), max_lines=500))
    from ontheclock.adapters.espn import source as module

    original = module.MAX_QUEUED_EVENTS
    module.MAX_QUEUED_EVENTS = 3
    try:
        source.push([owner_line(source, n, 1000 + n) for n in range(1, 10)])
    finally:
        module.MAX_QUEUED_EVENTS = original
    stream = cast(AsyncGenerator[DraftEvent], source.events())
    with pytest.raises(PlatformUnavailableError, match="fell behind"):
        await next_events(stream, 10)


# --------------------------------------------------------------------------- registry


async def test_feed_ids_and_write_keys() -> None:
    feeds = make_feeds(Clock())
    first = feeds.create(
        EspnLeague.model_validate(espn_league()), league_id="1", season="2027",
        players=[], index=None, client="a",
    )  # fmt: skip
    assert first.feed_id.startswith("espn-")
    assert len(first.feed_id) == 5 + 32
    assert first.allows(first.write_key)
    assert not first.allows("")
    assert not first.allows(None)
    assert not first.allows(first.write_key + "x")
    assert feeds.get(first.feed_id) is first
    assert feeds.source_for(first.feed_id) is first.source
    assert first.source.context.draft_id == first.feed_id


async def test_a_client_past_its_limit_replaces_its_oldest_feed() -> None:
    clock = Clock()
    feeds = make_feeds(clock, per_client=2)
    sources = []
    for league_id in ("1", "2", "3"):
        clock.now += 1
        sources.append(start(feeds, client="a", league_id=league_id))
    assert sources[0].closed
    assert len(feeds) == 2
    start(feeds, client="b")
    assert len(feeds) == 3


async def test_a_new_feed_for_the_same_league_replaces_the_clients_old_one() -> None:
    ended: list[str] = []
    feeds = EspnFeeds(FeedLimits(), on_end=lambda feed: ended.append(feed.feed_id))
    first = start(feeds, client="a")
    start(feeds, client="b")  # another client's feed of the same league stays
    second = start(feeds, client="a")
    assert first.closed
    assert ended == [first.context.draft_id]
    assert len(feeds) == 2
    feeds.end(second.context.draft_id)
    assert ended[-1] == second.context.draft_id


async def test_a_deleted_accounts_feeds_all_end_and_no_one_elses() -> None:
    ended: list[str] = []
    feeds = EspnFeeds(FeedLimits(), on_end=lambda feed: ended.append(feed.feed_id))
    first = start(feeds, client="account:7", league_id="1")
    second = start(feeds, client="account:7", league_id="2")
    other = start(feeds, client="account:8", league_id="1")
    assert [f.feed_id for f in feeds.of_client("account:7")] == [
        first.context.draft_id,
        second.context.draft_id,
    ]
    assert feeds.end_client("account:7") == 2
    assert first.closed
    assert second.closed
    assert not other.closed
    assert sorted(ended) == sorted([first.context.draft_id, second.context.draft_id])
    assert feeds.of_client("account:7") == []
    assert feeds.end_client("account:7") == 0
    assert len(feeds) == 1


async def test_a_deleted_accounts_leagues_and_player_lists_are_forgotten() -> None:
    feeds = EspnFeeds(FeedLimits())
    start(feeds, client="account:7", league_id="1")
    start(feeds, client="account:8", league_id="1")
    assert {key[0] for key in feeds._lists} == {"account:7", "account:8"}
    feeds.end_client("account:7")
    assert [key[0] for key in feeds._last] == ["account:8"]
    assert [key[0] for key in feeds._lists] == ["account:8"]


async def test_a_failing_on_end_does_not_stop_a_feed_ending() -> None:
    def broken(feed: object) -> None:
        raise RuntimeError("boom")

    feeds = EspnFeeds(FeedLimits(), on_end=broken)
    source = start(feeds)
    feeds.end(source.context.draft_id)
    assert source.closed
    assert len(feeds) == 0


async def test_the_server_limit() -> None:
    feeds = make_feeds(Clock(), max_feeds=2)
    start(feeds, client="a")
    start(feeds, client="b")
    with pytest.raises(TooManyFeedsError):
        start(feeds, client="c")


async def test_an_ended_feed_is_forgotten_and_can_not_be_followed_again() -> None:
    feeds = make_feeds(Clock())
    source = start(feeds)
    feed_id = source.context.draft_id
    feeds.end(feed_id)
    assert feeds.get(feed_id) is None
    with pytest.raises(NotFoundError):
        feeds.source_for(feed_id)
    feeds.end(feed_id)  # twice is fine
    feeds.close()


async def test_the_hub_follows_a_feed_and_drops_it_when_its_stream_ends() -> None:
    clock = Clock()
    feeds = make_feeds(clock)
    hub = DraftHub(feeds.source_for)
    source = start(feeds)
    feed_id = source.context.draft_id
    session = await hub.open(feed_id)
    source.push([owner_line(source, 1, 1001)])
    _, engine = await hub.engine(feed_id)
    async with asyncio.timeout(5):
        while len(engine.picks) < 1:
            await session.wait_changed()
    feeds.end(feed_id)
    async with asyncio.timeout(5):
        while not session.ended:
            await session.wait_changed()
    assert session.error is not None
    with pytest.raises(NotFoundError):
        feeds.source_for(feed_id)
    await hub.close()


async def test_a_feed_nobody_follows_ages_out() -> None:
    clock = Clock()
    feeds = make_feeds(clock, max_feeds=3, quiet_seconds=10, give_up_seconds=60)
    sources = [start(feeds, client=c) for c in "abc"]
    with pytest.raises(TooManyFeedsError):
        start(feeds, client="d")
    clock.now += 30
    sources[0].push(["STATE 1"])  # still talking: kept
    clock.now += 30
    assert len(feeds) == 1
    assert sources[1].closed
    assert feeds.get(sources[1].context.draft_id) is None
    start(feeds, client="d")  # its place is free again
    clock.now += 60
    assert feeds.get(sources[0].context.draft_id) is None


async def test_a_feed_talking_forever_still_ends_at_the_watch_limit() -> None:
    clock = Clock()
    feeds = make_feeds(clock, quiet_seconds=10, give_up_seconds=60, max_watch_seconds=100)
    source = start(feeds)
    for _ in range(4):
        clock.now += 30
        source.push([])
    assert len(feeds) == 0
    assert source.closed
    with pytest.raises(NotFoundError):
        source.push([])


async def test_a_feed_sends_batches_at_a_bounded_rate() -> None:
    clock = Clock()
    feeds = make_feeds(clock, batches_per_second=2.0, batch_burst=3)
    source = start(feeds)
    feed = feeds.get(source.context.draft_id)
    assert feed is not None
    assert [feeds.take_batch(feed) for _ in range(3)] == [None, None, None]
    wait = feeds.take_batch(feed)
    assert wait == pytest.approx(0.5)
    clock.now += 0.5
    assert feeds.take_batch(feed) is None
    assert feeds.take_batch(feed) is not None
    clock.now += 100  # refills to the burst, no further
    assert [feeds.take_batch(feed) for _ in range(4)][-1] is not None


async def test_limits_are_checked() -> None:
    with pytest.raises(ValueError, match="quiet_seconds"):
        FeedLimits(quiet_seconds=100, give_up_seconds=50)
    with pytest.raises(ValueError, match="max_lines"):
        FeedLimits(max_lines=0)
    with pytest.raises(ValueError, match="max_watch_seconds"):
        FeedLimits(max_watch_seconds=0)
    with pytest.raises(ValueError, match="batches_per_second"):
        FeedLimits(batches_per_second=0)
    with pytest.raises(ValueError, match="inits_per_batch"):
        FeedLimits(inits_per_batch=0)
