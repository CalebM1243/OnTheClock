"""Which draft makes room for a new one, what the call budget counts, and who a draft is
told it is for: what no test noticed when the hub was broken on purpose."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest

from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.domain.events import ContextLoaded
from ontheclock.sessions import DraftHub, DraftSession, SessionLimits, TooManySessionsError
from tests.unit.test_sessions import FakeSource, World, settle


class _Fed(FakeSource):
    """A source a client reads the platform for."""

    polling = False

    def __init__(self, draft_id: str) -> None:
        super().__init__(draft_id)
        self.viewers: list[str] = []

    def watched_by(self, viewer: str) -> None:
        self.viewers.append(viewer)

    def accept_feed(
        self, picks: list[Any], draft: Any | None, traded: list[Any] | None = None
    ) -> bool:
        return True

    def feed_unreadable(self, viewer: str | None = None) -> bool:
        return True


class _Hub:
    """A hub whose drafts named ``fed-...`` are read by a client."""

    def __init__(self, **limits: int) -> None:
        self.now = 1000.0
        self.sources: dict[str, FakeSource] = {}
        self.hub = DraftHub(
            self._source_for,
            SessionLimits(ready_timeout_seconds=0.05, **limits),
            monotonic=lambda: self.now,
        )

    def _source_for(self, draft_id: str) -> FakeSource:
        source = _Fed(draft_id) if draft_id.startswith("fed") else FakeSource(draft_id)
        source.catch_up()
        self.sources[draft_id] = source
        return source


@pytest.fixture
async def world() -> AsyncIterator[World]:
    world = World(max_sessions=2, idle_seconds=1000, ended_ttl_seconds=1000)
    world.auto_catch_up = 0
    yield world
    await world.hub.close()


async def test_a_running_draft_never_makes_room_for_a_new_one(world: World) -> None:
    await world.hub.engine("live")  # and nobody has asked about it since
    for n in range(4):
        world.now += 1
        await world.hub.engine(f"over{n}")
        world.source(f"over{n}").finish()
        await settle()
    assert not world.source("live").closed
    assert world.hub.get("live") is not None
    assert world.hub.following == 1
    assert world.hub.get("over0") is None


async def test_only_drafts_the_server_reads_itself_use_up_its_calls() -> None:
    made = _Hub(max_sessions=10, max_polled=1)
    try:
        await made.hub.open("fed-1", fed=True)
        await made.hub.open("fed-2", fed=True)
        await settle()
        assert (made.hub.following, made.hub.polled) == (2, 0)
        await made.hub.open("read-1")
        assert (made.hub.following, made.hub.polled) == (3, 1)
        with pytest.raises(TooManySessionsError, match="already reading 1 drafts"):
            await made.hub.open("read-2")
        await made.hub.open("fed-3", fed=True)  # a fed one still can
        made.sources["read-1"].finish()
        await settle()
        assert made.hub.polled == 0
        await made.hub.open("read-2")
    finally:
        await made.hub.close()


async def test_a_fed_draft_is_told_everyone_it_is_opened_for() -> None:
    # What one person feeds is shown to them alone, so the source must know who looks.
    made = _Hub(max_sessions=10)
    try:
        await made.hub.engine("fed-1", viewer="account:1")
        await made.hub.engine("fed-1", viewer="account:2")
        await made.hub.engine("fed-1")
        source = made.sources["fed-1"]
        assert isinstance(source, _Fed)
        assert source.viewers == ["account:1", "account:2"]
    finally:
        await made.hub.close()


@pytest.mark.parametrize("polled", [0, 11, -1])
def test_a_call_budget_no_server_can_have_is_refused(polled: int) -> None:
    with pytest.raises(ValueError, match="max_polled"):
        SessionLimits(max_sessions=10, max_polled=polled)
    assert SessionLimits(max_sessions=10, max_polled=1).max_polled == 1
    assert SessionLimits(max_sessions=10, max_polled=10).max_polled == 10


async def test_a_board_half_read_when_the_feed_stops_is_not_served() -> None:
    source = FakeSource("d1")
    session = DraftSession("d1", source, monotonic=lambda: 0.0)
    session.start()
    source.send(ContextLoaded(context=source.context), PlatformUnavailableError("down"))
    await settle()
    assert session.ended
    with pytest.raises(PlatformUnavailableError, match="down"):
        await session.ready(0.05)


async def test_a_session_that_has_ended_takes_no_more_feeds() -> None:
    session = DraftSession("fed-1", _Fed("fed-1"), monotonic=lambda: 0.0)
    assert session.feed([], None)
    await session.stop()
    assert not session.feed([], None)
    assert not DraftSession("d1", FakeSource("d1"), monotonic=lambda: 0.0).feed([], None)
