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
from typing import Any

import pytest

from ontheclock.domain.enums import DraftStatus
from ontheclock.domain.events import StatusChanged
from ontheclock.monitor import PLACES_FULL, Monitor
from ontheclock.sessions.hub import TooManySessionsError
from tests.factories import make_context
from tests.unit.test_sessions import FakeSource, World, settle


class Places(World):
    """A hub whose drafts are read by the server; ``unstarted`` ones say pre_draft."""

    def __init__(self, **limits: float) -> None:
        super().__init__(**limits)
        self.unstarted: set[str] = set()
        self.refusals = 0
        self.hub._on_refused = self.refused

    def refused(self) -> None:
        self.refusals += 1

    def _source_for(self, draft_id: str) -> FakeSource:
        source = FakeSource(draft_id)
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


async def test_a_draft_two_accounts_hold_is_not_taken_from_either(world: Places) -> None:
    for n in range(3):
        session = await world.hub.open(f"s{n}", owner="big")
        await session.ready(1.0)
        await world.hub.open(f"s{n}", owner="friend")  # shared: not big's alone
    await read(world, "own", "big")
    assert world.hub.polled == 4
    # big holds 4, the only one it holds alone is "own": that one goes
    await read(world, "newcomer", "nobody")
    assert world.hub.get("own") is None
    assert all(world.hub.get(f"s{n}") is not None for n in range(3))


class FedFake(FakeSource):
    """A source an extension feeds: it costs the server no reads."""

    polling = False

    def watched_by(self, viewer: str) -> None:
        return None

    def accept_feed(self, picks: list[Any], draft: Any | None) -> bool:
        return True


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
