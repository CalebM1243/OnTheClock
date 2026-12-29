"""Places on the hub when strangers are in: a few accounts can't take every place a
person who reads their draft through the server needs (issue #1108, public version).

* a draft that has not started takes no reading place;
* when the places are full, the account holding most of them lets one go for an account
  holding fewer, and nobody is ever pushed out of their only draft;
* extension-fed drafts have a limit of their own, apart from the reading one;
* a full hub raises the ``placesFull`` alert.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, cast

import pytest

from ontheclock.domain.enums import DraftStatus
from ontheclock.domain.events import StatusChanged
from ontheclock.monitor import PLACES_FULL, Monitor
from ontheclock.sessions.hub import TooManySessionsError
from tests.factories import make_context
from tests.unit.test_sessions import FakeSource, World, settle


class ReadFake(FakeSource):
    """A source the server reads, which can be told to read less often."""

    slowed = 1.0
    polling = True
    """(it can be fed too: setting this to False is the extension taking it over)"""

    def watched_by(self, viewer: str) -> None:
        return None

    def accept_feed(self, picks: list[Any], draft: Any | None) -> bool:
        return True

    def feed_unreadable(self, viewer: str | None = None) -> bool:
        return False

    def slow_by(self, factor: float) -> None:
        self.slowed = factor


class Places(World):
    """A hub whose drafts are read by the server; ``unstarted`` ones say pre_draft."""

    def __init__(self, **limits: float) -> None:
        super().__init__(**limits)
        self.unstarted: set[str] = set()
        self.refusals = 0
        self.hub._on_refused = self.refused

    def refused(self) -> None:
        self.refusals += 1

    def _source_for(self, draft_id: str) -> ReadFake:
        source = ReadFake(draft_id)
        status = DraftStatus.PRE_DRAFT if draft_id in self.unstarted else DraftStatus.DRAFTING
        source.context = make_context(teams=2, rounds=3, draft_id=draft_id, status=status)
        source.catch_up(0)
        self.sources.setdefault(draft_id, []).append(source)
        return source


async def read(world: Places, draft_id: str, owner: str) -> None:
    session = await world.hub.open(draft_id, owner=owner)
    await session.ready(1.0)


@pytest.fixture
async def world() -> AsyncIterator[Places]:
    world = Places(max_sessions=20, max_polled=4)
    yield world
    await world.hub.close()


async def test_drafts_that_have_not_started_take_no_reading_place(world: Places) -> None:
    world.unstarted = {f"u{n}" for n in range(9)}
    for n in range(9):  # three accounts, three drafts each, none started
        await read(world, f"u{n}", f"acct{n // 3}")
    assert world.hub.polled == 0
    await read(world, "live", "someone")  # a person's running draft still gets in
    assert world.hub.polled == 1
    assert world.refusals == 0


async def test_a_draft_that_starts_counts_as_a_reading_place_from_then_on(world: Places) -> None:
    world.unstarted = {"soon"}
    await read(world, "soon", "a")
    assert world.hub.polled == 0
    session = world.hub.get("soon")
    assert session is not None
    world.source("soon").send(
        StatusChanged(previous=DraftStatus.PRE_DRAFT, current=DraftStatus.DRAFTING)
    )
    await settle()
    assert world.hub.polled == 1


async def test_a_full_hub_makes_the_account_with_most_give_one_up(world: Places) -> None:
    for n in range(3):
        await read(world, f"a{n}", "big")
    await read(world, "b0", "other")  # four reading places, all taken
    assert world.hub.polled == 4
    await read(world, "newcomer", "nobody")  # holds none: gets in
    assert world.hub.polled == 4
    assert world.hub.get("a0") is None  # the big account's least recently used went
    assert world.hub.get("b0") is not None  # an account with one draft is never pushed out
    assert world.hub.get("newcomer") is not None
    assert world.refusals == 0


async def test_nobody_with_one_draft_each_is_pushed_out(world: Places) -> None:
    for n in range(4):
        await read(world, f"d{n}", f"acct{n}")
    with pytest.raises(TooManySessionsError, match="already reading 4"):
        await read(world, "late", "fifth")
    assert world.hub.polled == 4
    assert world.refusals == 1
    assert all(world.hub.get(f"d{n}") is not None for n in range(4))


async def test_an_account_does_not_push_out_one_that_holds_as_much(world: Places) -> None:
    for n in range(2):
        await read(world, f"a{n}", "x")
        await read(world, f"b{n}", "y")
    with pytest.raises(TooManySessionsError):
        await read(world, "a2", "x")  # x holds 2, y holds 2: nobody gives way
    assert world.hub.polled == 4


async def test_a_draft_goes_only_when_every_account_holding_it_has_others(world: Places) -> None:
    for n in range(3):
        session = await world.hub.open(f"s{n}", owner="big")
        await session.ready(1.0)
    await world.hub.open("s0", owner="friend")  # friend holds only s0
    await read(world, "own", "big")
    assert world.hub.polled == 4
    await read(world, "newcomer", "nobody")
    # s0 is the friend's only draft: it stays, however many big holds
    assert world.hub.get("s0") is not None
    assert world.hub.get("s1") is None  # the least recently used of the rest went
    assert world.hub.get("newcomer") is not None


async def test_an_asker_with_one_draft_less_is_not_given_way_to(world: Places) -> None:
    await read(world, "x0", "x")
    await read(world, "x1", "x")
    await read(world, "y0", "y")
    await read(world, "z0", "z")
    with pytest.raises(TooManySessionsError):
        await read(world, "y1", "y")  # x holds 2 and y holds 1: swapping would never end
    assert world.hub.get("x0") is not None
    assert world.hub.get("x1") is not None


async def test_the_least_recently_used_goes_not_the_latest(world: Places) -> None:
    for n in range(3):
        await read(world, f"a{n}", "big")
        world.now += 1
    await read(world, "b0", "other")
    world.hub._sessions["a0"].touch("big")  # a0 was used last, a1 longest ago
    await read(world, "newcomer", "nobody")
    assert world.hub.get("a1") is None
    assert all(world.hub.get(name) is not None for name in ("a0", "a2"))


async def test_an_account_that_stopped_asking_is_not_counted_as_holding(world: Places) -> None:
    for n in range(3):
        await read(world, f"a{n}", "big")
    await read(world, "b0", "other")
    for session in world.hub._sessions.values():
        world.now += 100
        session.touch()  # kept alive without anyone saying they still want it
    world.now += 250  # longer than the idle time (300 s) since big asked
    for session in world.hub._sessions.values():
        session.touch()
    with pytest.raises(TooManySessionsError):
        await read(world, "newcomer", "nobody")
    assert all(world.hub.get(f"a{n}") is not None for n in range(3))


async def test_a_draft_not_being_drafted_goes_before_one_that_is(world: Places) -> None:
    for n in range(3):
        await read(world, f"a{n}", "big")
        world.now += 1
    await read(world, "b0", "other")
    world.sources["a2"][-1].send(
        StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.PAUSED)
    )
    await settle()
    await read(world, "newcomer", "nobody")
    assert world.hub.get("a2") is None  # the paused one, though a0 is the oldest
    assert world.hub.get("a0") is not None


async def test_a_draft_nobody_has_open_goes_before_one_that_is_watched(world: Places) -> None:
    for n in range(3):
        await read(world, f"a{n}", "big")
        world.now += 1
    await read(world, "b0", "other")
    world.hub._sessions["a0"].watchers = 1  # the oldest is on someone's screen
    world.hub._sessions["a1"].watchers = 1
    await read(world, "newcomer", "nobody")
    assert world.hub.get("a2") is None  # the only one nobody has open
    assert world.hub.get("a0") is not None


async def test_a_draft_that_is_anyones_only_one_is_never_let_go(world: Places) -> None:
    for n in range(3):
        session = await world.hub.open(f"s{n}", owner="big")
        await session.ready(1.0)
        await world.hub.open(f"s{n}", owner=f"friend{n}")  # each friend holds only this one
    await read(world, "o", "other")
    assert world.hub.polled == 4
    with pytest.raises(TooManySessionsError):
        await read(world, "newcomer", "nobody")
    assert all(world.hub.get(f"s{n}") is not None for n in range(3))


async def test_accounts_in_pairs_on_the_same_drafts_still_give_way(world: Places) -> None:
    for n in range(2):
        for who in ("x", "y"):
            session = await world.hub.open(f"p{n}", owner=who)
            await session.ready(1.0)
    for n in range(2):
        for who in ("x", "y"):
            session = await world.hub.open(f"q{n}", owner=who)
            await session.ready(1.0)
    assert world.hub.polled == 4
    await read(world, "newcomer", "nobody")  # x and y hold 4 each, all shared
    assert world.hub.polled == 4
    assert world.hub.get("p0") is None
    assert world.hub.get("newcomer") is not None
    assert world.refusals == 0


async def test_holders_that_keep_a_channel_open_count_after_the_idle_time() -> None:
    world = Places(max_sessions=20, max_polled=4, idle_seconds=100.0)
    try:
        for n in range(3):
            await read(world, f"a{n}", "big")
        await read(world, "b0", "other")
        for _ in range(4):  # far longer than the idle time, kept in use all along
            world.now += 60
            for n in range(3):
                world.hub._sessions[f"a{n}"].touch("big")
            world.hub._sessions["b0"].touch("other")
        await read(world, "newcomer", "nobody")
        assert world.hub.get("a0") is None
        assert world.hub.get("newcomer") is not None
        assert world.refusals == 0
    finally:
        await world.hub.close()


async def test_drafts_that_start_together_are_read_less_often_and_none_is_refused() -> None:
    world = Places(max_sessions=60, max_polled=4)
    try:
        world.unstarted = {f"u{n}" for n in range(30)}
        for n in range(30):
            await read(world, f"u{n}", f"acct{n}")
        assert world.hub.polled == 0
        world.unstarted.clear()
        for sources in world.sources.values():
            sources[-1].send(
                StatusChanged(previous=DraftStatus.PRE_DRAFT, current=DraftStatus.DRAFTING)
            )
        await settle()
        assert world.hub.polled == 30
        await world.advance(40)  # the hub looks: nobody holds two, so nobody goes
        assert world.hub.polled == 30
        assert world.refusals == 0
        slowed = [
            s for lst in world.sources.values() for s in lst if cast(ReadFake, s).slowed > 1.0
        ]
        assert len(slowed) == 30
        assert {cast(ReadFake, s).slowed for s in slowed} == {30 / 4}
    finally:
        await world.hub.close()


class FedFake(FakeSource):
    """A source an extension feeds: it costs the server no reads."""

    polling = False

    def watched_by(self, viewer: str) -> None:
        return None

    def accept_feed(self, picks: list[Any], draft: Any | None, traded: Any = None) -> bool:
        return True

    def feed_unreadable(self, viewer: str | None = None) -> bool:
        return False


async def test_fed_drafts_have_their_own_limit_apart_from_the_reading_one() -> None:
    world = Places(max_sessions=20, max_polled=2, max_fed=3)
    feeds: set[str] = set()
    original = world._source_for

    def source_for(draft_id: str) -> FakeSource:
        if draft_id not in feeds:
            return original(draft_id)
        source = FedFake(draft_id)
        source.catch_up(0)
        world.sources.setdefault(draft_id, []).append(source)
        return source

    world.hub._source_for = source_for
    try:
        for n in range(2):
            await read(world, f"r{n}", f"p{n}")
        with pytest.raises(TooManySessionsError, match="reading"):
            await read(world, "r2", "p9")
        feeds.update({"f0", "f1", "f2", "f3"})
        for n in range(3):  # reading places are full, fed ones are not
            session = await world.hub.open(f"f{n}", fed=True, owner=f"q{n}")
            await session.ready(1.0)
        assert world.hub.fed == 3
        with pytest.raises(TooManySessionsError, match="fed by an extension"):
            await world.hub.open("f3", fed=True, owner="q9")
    finally:
        await world.hub.close()


async def test_a_full_hub_raises_the_alert_and_clears_it_later() -> None:
    now = [0.0]
    monitor = Monitor(clock=lambda: now[0])
    assert monitor.health().alerts == ()
    monitor.places_full()
    assert monitor.health().alerts == (PLACES_FULL,)
    now[0] += 901
    assert monitor.health().alerts == ()


async def test_a_session_given_up_tells_its_watchers_why(world: Places) -> None:
    for n in range(3):
        await read(world, f"a{n}", "big")
    await read(world, "b0", "other")
    victim = world.hub.get("a0")
    assert victim is not None
    await read(world, "newcomer", "nobody")
    await settle()
    assert victim.ended
    assert victim.error is not None
    assert "make room" in str(victim.error)


async def test_a_slowed_draft_that_an_extension_takes_over_is_read_normally_again() -> None:
    world = Places(max_sessions=60, max_polled=1)
    try:
        world.unstarted = {f"d{n}" for n in range(3)}
        for n in range(3):
            await read(world, f"d{n}", f"acct{n}")
        for sources in world.sources.values():
            sources[-1].send(
                StatusChanged(previous=DraftStatus.PRE_DRAFT, current=DraftStatus.DRAFTING)
            )
        await settle()
        await world.advance(40)  # three read, one allowed: slowed by 3
        source = cast(ReadFake, world.sources["d0"][-1])
        assert source.slowed == 3.0
        source.polling = False  # the extension feeds it from now on
        await world.advance(40)
        assert source.slowed == 1.0
    finally:
        await world.hub.close()


async def test_many_drafts_about_to_start_share_the_places_not_in_use(world: Places) -> None:
    class Soon(ReadFake):
        near_start = True
        start_slowed = 1.0

        def slow_start_by(self, factor: float) -> None:
            self.start_slowed = factor

    made: list[Soon] = []

    def source_for(draft_id: str) -> Soon:
        source = Soon(draft_id)
        source.context = make_context(
            teams=2, rounds=3, draft_id=draft_id, status=DraftStatus.PRE_DRAFT
        )
        source.catch_up(0)
        made.append(source)
        return source

    world.hub._source_for = source_for
    for n in range(20):
        await read(world, f"s{n}", f"acct{n}")
    await world.hub.sweep()
    assert made[0].start_slowed == 20 / 12  # four places, none in use
