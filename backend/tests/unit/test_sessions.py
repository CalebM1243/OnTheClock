"""Live draft sessions: one feed per draft, shared, bounded and self-cleaning.

The hub is driven with a source the test feeds by hand and a clock the test moves, so
nothing here waits on real time (apart from a few very short timeouts that are part of
what is being tested).
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import logging
from collections.abc import AsyncIterator, Iterator
from typing import cast

import pytest

from ontheclock.adapters.base import DraftSource
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    WatchTimeoutError,
)
from ontheclock.domain import DraftStatus
from ontheclock.domain.events import (
    AuctionBlockChanged,
    ContextLoaded,
    DraftEvent,
    PickMade,
    SourceDegraded,
    StatusChanged,
)
from ontheclock.domain.models import DraftContext, DraftPick
from ontheclock.sessions import (
    DraftHub,
    DraftSession,
    SessionLimits,
    SessionNotReadyError,
    TooManySessionsError,
)
from tests.factories import make_context, make_pick

_EVENTS = (ContextLoaded, PickMade, StatusChanged, SourceDegraded, AuctionBlockChanged)
_SYNC = object()
_END = object()


async def settle() -> None:
    """Let every task that can run, run."""
    for _ in range(25):
        await asyncio.sleep(0)


class FakeSource:
    """A :class:`DraftSource` that sends what the test tells it to."""

    def __init__(self, draft_id: str) -> None:
        self.draft_id = draft_id
        self.context = make_context(teams=2, rounds=3, draft_id=draft_id)
        self._queue: asyncio.Queue[object] = asyncio.Queue()
        self._synced = asyncio.Event()
        self.streams = 0
        self.closed = False
        self.hints = 0
        """Hints that a pick was just made (``look_now``) this source was given."""

    # -- what the test does

    def send(self, *items: DraftEvent | BaseException) -> None:
        for item in items:
            self._queue.put_nowait(item)

    def sync(self) -> None:
        self._queue.put_nowait(_SYNC)

    def finish(self) -> None:
        self._queue.put_nowait(_END)

    def pick(self, pick_no: int) -> PickMade:
        return PickMade(pick=make_pick(self.context, pick_no, f"p{pick_no}"))

    def catch_up(self, picks: int = 0) -> None:
        """What a real source sends first: the context, the picks so far, then synced."""
        self.send(ContextLoaded(context=self.context), *(self.pick(n) for n in range(1, picks + 1)))
        self.sync()

    # -- the protocol

    def look_now(self) -> bool:
        self.hints += 1
        return True

    @property
    def synced(self) -> bool:
        return self._synced.is_set()

    async def wait_synced(self) -> None:
        await self._synced.wait()

    async def load_context(self) -> DraftContext:
        return self.context

    async def fetch_picks(self, context: DraftContext) -> list[DraftPick]:
        return []

    async def events(self) -> AsyncIterator[DraftEvent]:
        self.streams += 1
        try:
            while True:
                item = await self._queue.get()
                if item is _SYNC:
                    self._synced.set()
                elif item is _END:
                    return
                elif isinstance(item, BaseException):
                    raise item
                else:
                    assert isinstance(item, _EVENTS)
                    yield item
        finally:
            self.closed = True


class World:
    """A hub, the sources it has asked for, and the clock."""

    def __init__(self, **limits: float) -> None:
        self.now = 0.0
        self.sources: dict[str, list[FakeSource]] = {}
        self.auto_catch_up: int | None = None
        self._wake = asyncio.Event()
        self.sweeps_waiting = 0
        settings = {"ready_timeout_seconds": 0.05, **limits}
        self.hub = DraftHub(
            self._source_for,
            SessionLimits(**settings),  # type: ignore[arg-type]
            monotonic=lambda: self.now,
            sleep=self._sleep,
        )

    def _source_for(self, draft_id: str) -> DraftSource:
        source = FakeSource(draft_id)
        if self.auto_catch_up is not None:
            source.catch_up(self.auto_catch_up)
        self.sources.setdefault(draft_id, []).append(source)
        return source

    def source(self, draft_id: str) -> FakeSource:
        return self.sources[draft_id][-1]

    @property
    def made(self) -> int:
        return sum(len(sources) for sources in self.sources.values())

    async def _sleep(self, _seconds: float) -> None:
        # The hub's timer: it sleeps until the test moves the clock.
        self._wake.clear()
        self.sweeps_waiting += 1
        try:
            await self._wake.wait()
        finally:
            self.sweeps_waiting -= 1

    async def advance(self, seconds: float) -> None:
        """Move the clock and let the hub's timer run one round."""
        self.now += seconds
        self._wake.set()
        await settle()


@pytest.fixture
async def world() -> AsyncIterator[World]:
    world = World()
    world.auto_catch_up = 0
    yield world
    await world.hub.close()


# --------------------------------------------------------------------- sharing


async def test_everyone_asking_about_a_draft_shares_one_feed(world: World) -> None:
    world.auto_catch_up = 2
    results = await asyncio.gather(*(world.hub.engine("d1") for _ in range(8)))
    assert world.made == 1
    assert world.source("d1").streams == 1
    engines = {id(engine) for _, engine in results}
    sessions = {id(session) for session, _ in results}
    assert len(engines) == len(sessions) == 1
    _, engine = results[0]
    assert [p.pick_no for p in engine.picks] == [1, 2]
    assert len(world.hub) == world.hub.following == 1

    # Later requests too, and another draft gets its own.
    assert (await world.hub.engine("d1"))[1] is engine
    assert (await world.hub.engine("d2"))[1] is not engine
    assert world.made == 2
    assert world.hub.following == 2


async def test_a_pick_hint_goes_to_a_running_feed_that_takes_hints(world: World) -> None:
    world.auto_catch_up = 0
    session, _ = await world.hub.engine("d1")
    source = world.source("d1")
    assert session.look_now() is True
    assert source.hints == 1
    source.finish()
    await settle()
    assert session.ended
    assert session.look_now() is False  # nothing left to tell
    assert source.hints == 1


async def test_a_feed_that_takes_no_hints_is_left_alone() -> None:
    class Deaf:
        """Has everything a source needs, but no ``look_now``."""

        def __init__(self, source: FakeSource) -> None:
            self.synced = True
            self._source = source

        async def wait_synced(self) -> None:
            return None

        def events(self) -> AsyncIterator[DraftEvent]:
            return self._source.events()

    inner = FakeSource("d1")
    session = DraftSession("d1", cast(DraftSource, Deaf(inner)), monotonic=lambda: 0.0)
    assert session.look_now() is False
    assert inner.hints == 0


async def test_the_engine_follows_the_feed(world: World) -> None:
    session, engine = await world.hub.engine("d1")
    source = world.source("d1")
    version = engine.version
    source.send(source.pick(1), source.pick(2))
    await settle()
    assert [p.pick_no for p in engine.picks] == [1, 2]
    assert engine.version > version
    source.send(SourceDegraded(consecutive_failures=2, message="down"))
    await settle()
    assert engine.stale
    assert not session.ended
    assert session.error is None
    assert session.engine is engine


async def test_an_auctions_block_is_kept_by_the_session_not_the_board(world: World) -> None:
    session, engine = await world.hub.engine("d1")
    source = world.source("d1")
    version = engine.version
    assert session.block is None
    board_moved = asyncio.ensure_future(session.wait_changed())
    block_moved = asyncio.ensure_future(session.wait_block_changed())
    nobody = AuctionBlockChanged(block=None, at=None)
    source.send(nobody)
    await settle()
    assert session.block == nobody
    assert block_moved.done()
    # The board, its version and its watchers are left alone.
    assert engine.version == version
    assert not board_moved.done()
    board_moved.cancel()


async def test_a_request_waits_for_the_whole_board_not_just_the_first_event() -> None:
    world = World(ready_timeout_seconds=5)
    try:
        waiting = asyncio.create_task(world.hub.engine("d1"))
        await settle()
        source = world.source("d1")
        source.send(ContextLoaded(context=source.context), source.pick(1), source.pick(2))
        await settle()
        session = world.hub.get("d1")
        assert session is not None
        # The context and two picks are in, but the source has not said that is all.
        assert not session.is_ready
        assert not waiting.done()
        source.send(source.pick(3))
        source.sync()
        _, engine = await asyncio.wait_for(waiting, timeout=1)
        assert [p.pick_no for p in engine.picks] == [1, 2, 3]
        assert session.is_ready
    finally:
        await world.hub.close()


async def test_a_slow_first_read_is_an_error_for_the_request_but_keeps_going(
    world: World,
) -> None:
    world.auto_catch_up = None
    with pytest.raises(SessionNotReadyError, match="still being read"):
        await world.hub.engine("d1")
    session = world.hub.get("d1")
    assert session is not None
    with pytest.raises(SessionNotReadyError, match="has not been read"):
        _ = session.engine
    assert not session.ended  # the feed is still trying
    # The next request finds the same session, by now caught up. No second feed.
    world.source("d1").catch_up(1)
    await settle()
    _, engine = await world.hub.engine("d1")
    assert len(engine.picks) == 1
    assert world.made == 1


async def test_events_before_the_context_are_ignored_not_fatal(world: World) -> None:
    world.auto_catch_up = None
    opened = await world.hub.open("d1")
    source = world.source("d1")
    source.send(source.pick(1))  # a source should never do this
    source.catch_up(2)
    engine = await opened.ready(1)
    assert [p.pick_no for p in engine.picks] == [1, 2]
    assert not opened.ended


# --------------------------------------------------------------------- failures


async def test_a_draft_that_does_not_exist_is_not_asked_about_again_at_once() -> None:
    world = World(retry_seconds=10)
    try:
        opened = await world.hub.open("nope")
        world.source("nope").send(NotFoundError("Sleeper has nothing at /draft/nope"))
        with pytest.raises(NotFoundError):
            await opened.ready(1)
        # A burst of requests for it: the same answer, no new feed.
        for _ in range(5):
            world.now += 1
            with pytest.raises(NotFoundError):
                await world.hub.engine("nope")
        assert world.made == 1
        assert world.hub.following == 0
        # After the retry time the next request starts over.
        world.now += 6
        retry = asyncio.create_task(world.hub.engine("nope"))
        await settle()
        assert world.made == 2
        world.source("nope").catch_up(1)
        _, engine = await asyncio.wait_for(retry, timeout=1)
        assert len(engine.picks) == 1
    finally:
        await world.hub.close()


async def test_when_the_feed_gives_up_the_last_board_is_served_then_a_new_feed_starts() -> None:
    world = World(retry_seconds=10)
    world.auto_catch_up = 2
    try:
        session, engine = await world.hub.engine("d1")
        world.source("d1").send(PlatformUnavailableError("gave up on draft d1"))
        await settle()
        assert session.ended
        assert isinstance(session.error, PlatformUnavailableError)
        assert world.hub.following == 0

        world.now += 5
        same, last = await world.hub.engine("d1")
        assert same is session
        assert last is engine
        assert [p.pick_no for p in last.picks] == [1, 2]

        world.now += 5
        world.auto_catch_up = 3
        fresh, new = await world.hub.engine("d1")
        assert fresh is not session
        assert fresh.error is None
        assert [p.pick_no for p in new.picks] == [1, 2, 3]
        assert world.made == 2
    finally:
        await world.hub.close()


@pytest.mark.parametrize("error", [WatchTimeoutError("a day"), RuntimeError("bug"), KeyError("x")])
async def test_whatever_stops_a_feed_stays_inside_its_session(
    world: World, error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    session, engine = await world.hub.engine("d1")
    other, _ = await world.hub.engine("d2")
    with caplog.at_level(logging.WARNING, logger="ontheclock.sessions"):
        world.source("d1").send(error)
        await settle()
    assert session.ended
    assert session.error is not None
    assert "draft session d1" in caplog.text
    if not isinstance(error, WatchTimeoutError):
        # A bug in the feed is reported as "unavailable", with the traceback in the log.
        assert isinstance(session.error, PlatformUnavailableError)
        assert type(error).__name__ in str(session.error)
    # The other draft and the hub carry on.
    assert not other.ended
    assert (await world.hub.engine("d1"))[1] is engine
    assert world.hub.following == 1


# ------------------------------------------------------------------- finishing


async def test_a_finished_draft_keeps_its_final_board_for_a_while() -> None:
    world = World(ended_ttl_seconds=600, idle_seconds=300)
    world.auto_catch_up = 6
    try:
        session, engine = await world.hub.engine("d1")
        source = world.source("d1")
        source.send(StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.COMPLETE))
        source.finish()
        await settle()
        assert session.ended
        assert session.error is None
        assert engine.status is DraftStatus.COMPLETE
        assert world.hub.following == 0
        assert len(world.hub) == 1

        for _ in range(5):  # someone keeps looking at the final board
            world.now += 100
            assert (await world.hub.engine("d1"))[1] is engine
        assert world.made == 1
        world.now += 150  # 650 s after it ended: long enough
        await world.hub.sweep()
        assert len(world.hub) == 0
    finally:
        await world.hub.close()


async def test_a_finished_draft_nobody_looks_at_goes_after_the_idle_time() -> None:
    world = World(ended_ttl_seconds=600, idle_seconds=300)
    world.auto_catch_up = 6
    try:
        await world.hub.engine("d1")
        world.source("d1").send(
            StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.COMPLETE)
        )
        world.source("d1").finish()
        await settle()
        world.now += 299
        await world.hub.sweep()
        assert len(world.hub) == 1
        world.now += 1
        await world.hub.sweep()
        assert len(world.hub) == 0
    finally:
        await world.hub.close()


# ---------------------------------------------------------------------- limits


async def test_a_draft_nobody_asks_about_is_dropped_and_its_feed_stopped() -> None:
    world = World(idle_seconds=300)
    world.auto_catch_up = 0
    try:
        await world.hub.engine("quiet")
        await world.hub.engine("busy")
        for _ in range(4):
            world.now += 100
            await world.hub.engine("busy")  # asking is what keeps a session
        assert world.hub.get("quiet") is None
        assert world.source("quiet").closed
        assert not world.source("busy").closed
        assert world.hub.following == 1
        # Asking again later simply starts a new feed.
        await world.hub.engine("quiet")
        assert len(world.sources["quiet"]) == 2
    finally:
        await world.hub.close()


async def test_sessions_are_dropped_even_when_requests_stop_altogether() -> None:
    """Without this a draft would be polled for up to a day after its last viewer left."""
    world = World(idle_seconds=300, sweep_seconds=30)
    world.auto_catch_up = 0
    try:
        await world.hub.engine("d1")
        await world.hub.engine("d2")
        await settle()
        assert world.sweeps_waiting == 1  # one timer for the hub, not one per session
        for _ in range(9):
            await world.advance(30)
        assert world.hub.following == 2  # 270 s: not yet
        await world.advance(30)
        assert len(world.hub) == 0
        assert world.source("d1").closed
        assert world.source("d2").closed
        # Nothing left to watch: the timer has ended too, and a new session restarts it.
        assert world.sweeps_waiting == 0
        await world.hub.engine("d3")
        await settle()
        assert world.sweeps_waiting == 1
    finally:
        await world.hub.close()
    assert world.sweeps_waiting == 0


async def test_only_so_many_drafts_are_followed_at_once() -> None:
    world = World(max_sessions=3, idle_seconds=300)
    world.auto_catch_up = 0
    try:
        for n in range(3):
            world.now += 50
            await world.hub.engine(f"d{n}")
        with pytest.raises(TooManySessionsError, match="already following 3 drafts"):
            await world.hub.engine("one-more")
        assert "one-more" not in world.sources  # refused before any platform call
        assert (await world.hub.engine("d2"))[0] is not None  # the ones it has still work

        # A finished draft no longer costs calls, so it frees a place...
        world.source("d1").finish()
        await settle()
        await world.hub.engine("d3")
        assert world.hub.following == 3
        assert len(world.hub) == 4
        # ...and so does one that has gone quiet (d0 was last asked about at t=50).
        world.now = 351
        await world.hub.engine("d2")
        await world.hub.engine("d3")
        await world.hub.engine("d4")
        assert world.hub.get("d0") is None
        assert world.source("d0").closed
    finally:
        await world.hub.close()


async def test_finished_sessions_cannot_pile_up_either() -> None:
    world = World(max_sessions=2, idle_seconds=1000, ended_ttl_seconds=1000)
    world.auto_catch_up = 0
    try:
        for n in range(10):
            world.now += 1
            await world.hub.engine(f"d{n}")
            world.source(f"d{n}").finish()
            await settle()
            assert len(world.hub) <= 4
        assert world.hub.following == 0
        # The ones kept are the most recently used.
        assert [world.hub.get(f"d{n}") is not None for n in range(6, 10)] == [True] * 4
    finally:
        await world.hub.close()


async def test_requests_for_a_new_draft_while_the_hub_makes_room_start_one_feed() -> None:
    """Several requests for a draft the hub doesn't have yet, arriving while it also
    has old sessions to drop: one feed, and every feed that was started is stopped."""
    world = World(max_sessions=1, idle_seconds=1000, ended_ttl_seconds=1000)
    world.auto_catch_up = 0
    try:
        for name in ("old-1", "old-2"):  # two finished drafts, kept for their boards
            await world.hub.engine(name)
            world.source(name).finish()
            await settle()
        assert len(world.hub) == 2
        results = await asyncio.gather(*(world.hub.engine("new") for _ in range(5)))
        assert len(world.sources["new"]) == 1
        assert len({id(session) for session, _ in results}) == 1
        assert world.hub.following == 1
    finally:
        await world.hub.close()
    assert all(source.closed for sources in world.sources.values() for source in sources)


# -------------------------------------------------------------------- shutdown


async def test_closing_stops_every_feed_and_nothing_can_be_opened_after() -> None:
    world = World()
    world.auto_catch_up = 0
    sessions = [(await world.hub.engine(f"d{n}"))[0] for n in range(3)]
    await settle()
    await world.hub.close()
    assert len(world.hub) == 0
    assert all(session.ended for session in sessions)
    assert all(world.source(f"d{n}").closed for n in range(3))
    assert world.sweeps_waiting == 0
    with pytest.raises(PlatformUnavailableError, match="shutting down"):
        await world.hub.open("d9")
    assert "d9" not in world.sources
    await world.hub.close()  # twice is fine
    tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
    assert not [t for t in tasks if t.get_name().startswith("draft-")]


async def test_closing_while_a_request_is_opening_a_draft_leaves_nothing_running() -> None:
    world = World(idle_seconds=10)
    world.auto_catch_up = 0
    await world.hub.engine("old")
    world.now = 60.0  # "old" has gone idle: the next open stops it first, holding the lock
    opening = asyncio.create_task(world.hub.open("new"))
    await asyncio.sleep(0)  # open is now inside its sweep, waiting for the old feed to stop
    await world.hub.close()
    with pytest.raises(PlatformUnavailableError, match="shutting down"):
        await opening
    assert "new" not in world.sources  # no feed was started for it
    assert len(world.hub) == 0
    await settle()
    tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
    assert not [t for t in tasks if t.get_name().startswith("draft-")]
    assert world.sweeps_waiting == 0


async def test_watchers_are_woken_by_every_change_and_by_the_end(world: World) -> None:
    session, engine = await world.hub.engine("d1")
    source = world.source("d1")
    woken: list[int] = []

    async def watch() -> None:
        while not session.ended:
            await session.wait_changed()
            woken.append(engine.version)

    watchers = [asyncio.create_task(watch()) for _ in range(3)]
    await settle()
    assert woken == []  # nothing has changed: nobody is woken
    source.send(source.pick(1))
    await settle()
    assert woken == [1, 1, 1]  # everyone, once
    source.send(source.pick(2), source.pick(3))
    await settle()
    assert woken[3:] in ([2, 2, 2, 3, 3, 3], [3, 3, 3])  # never a missed last state
    assert engine.version == 3
    session.notify()  # anyone may say "look again" (new predictions do)
    await settle()
    before = len(woken)
    source.finish()
    await settle()
    assert len(woken) == before + 3  # the end wakes them too, and their loops are over
    await asyncio.wait_for(asyncio.gather(*watchers), 1.0)


async def test_a_change_between_asking_to_wait_and_starting_to_wait_is_not_missed(
    world: World,
) -> None:
    # A watcher looks at the state and hands the wait to a task. The task first runs a
    # moment later; a change in that moment must still wake it.
    session, _engine = await world.hub.engine("d1")
    watcher = asyncio.create_task(session.wait_changed())
    session.notify()  # before the task has run at all
    await asyncio.wait_for(watcher, 1.0)
    later = asyncio.create_task(session.wait_changed())
    await settle()
    assert not later.done()  # and a wait asked for after the change waits for the next
    session.notify()
    await asyncio.wait_for(later, 1.0)


async def test_stopping_a_session_wakes_its_watchers(world: World) -> None:
    session, _engine = await world.hub.engine("d1")
    watcher = asyncio.create_task(session.wait_changed())
    await settle()
    assert not watcher.done()
    await session.stop()
    await asyncio.wait_for(watcher, 1.0)
    assert session.ended


async def test_a_feed_runs_inside_the_scope_the_hub_was_given() -> None:
    # The server passes the Sleeper client's log redaction here; what matters to the hub
    # is that the scope is open in the feed's own task for as long as the feed runs.
    inside: contextvars.ContextVar[bool] = contextvars.ContextVar("inside", default=False)
    seen: list[bool] = []
    entered = exited = 0

    @contextlib.contextmanager
    def scope() -> Iterator[None]:
        nonlocal entered, exited
        entered += 1
        token = inside.set(True)
        try:
            yield
        finally:
            inside.reset(token)
            exited += 1

    class Watching(FakeSource):
        async def events(self) -> AsyncIterator[DraftEvent]:
            seen.append(inside.get())
            async for event in super().events():
                yield event

    sources: list[Watching] = []

    def source_for(draft_id: str) -> DraftSource:
        sources.append(Watching(draft_id))
        sources[-1].catch_up(1)
        return sources[-1]

    hub = DraftHub(source_for, SessionLimits(ready_timeout_seconds=0.05), feed_scope=scope)
    _, engine = await hub.engine("d1")
    assert len(engine.picks) == 1
    assert seen == [True]
    assert not inside.get()  # the request's own task is untouched
    assert (entered, exited) == (1, 0)
    await hub.close()
    assert (entered, exited) == (1, 1)


async def test_stopping_a_session_twice_or_before_it_starts_is_fine() -> None:
    source = FakeSource("d1")
    session = DraftSession("d1", source, monotonic=lambda: 7.0)
    await session.stop()
    assert session.ended
    assert session.ended_at == 7.0
    assert source.streams == 0
    again = DraftSession("d1", source, monotonic=lambda: 7.0)
    again.start()
    again.start()  # a second start does not start a second feed
    await settle()
    assert source.streams == 1
    await again.stop()
    await again.stop()
    assert source.closed
    assert again.error is None


async def test_a_stop_that_is_given_up_on_is_given_up_and_the_feed_still_ends() -> None:
    # A feed can take a moment to close (a request on its way out). Whoever stops the
    # session may run out of time meanwhile; that must come out as their timeout, not
    # be swallowed while the stop waits on.
    let_go = asyncio.Event()

    class SlowToClose(FakeSource):
        async def events(self) -> AsyncIterator[DraftEvent]:
            try:
                async for event in super().events():
                    yield event
            finally:
                for _ in range(3):  # (bounded: a failing test must not leave it behind)
                    with contextlib.suppress(asyncio.CancelledError):
                        await let_go.wait()
                        break

    source = SlowToClose("d1")
    source.catch_up()
    session = DraftSession("d1", source, monotonic=lambda: 7.0)
    session.start()
    await settle()

    async def stop_in_time() -> None:
        async with asyncio.timeout(0.01):
            await session.stop()

    stopping = asyncio.create_task(stop_in_time())
    try:
        await asyncio.wait([stopping], timeout=1.0)
        assert stopping.done(), "the timeout was swallowed"
        assert isinstance(stopping.exception(), TimeoutError)
        assert not session.ended  # the feed is still closing
    finally:
        let_go.set()
    await settle()
    assert session.ended
    assert source.closed
    await session.stop()  # and stopping it again is still fine


@pytest.mark.parametrize(
    "limits",
    [
        {"max_sessions": 0},
        {"idle_seconds": 0},
        {"ended_ttl_seconds": -1},
        {"retry_seconds": 0},
        {"ready_timeout_seconds": 0},
        {"sweep_seconds": 0},
    ],
)
def test_limits_cannot_be_switched_off(limits: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="must be"):
        SessionLimits(**limits)  # type: ignore[arg-type]
