"""Places for advice (issue #1108): a server with too many drafts tells the newest ones
at once, keeps the board of each live, and leaves the drafts that already have a place
as fast as they were."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from functools import partial
from pathlib import Path

import pytest

from ontheclock.domain.enums import DraftStatus, DraftType
from ontheclock.domain.events import StatusChanged
from ontheclock.sessions.places import BUSY_TEXT, FILE_NAME, AdvicePlaces
from tests.factories import make_context
from tests.unit.test_channel import QUICK, FakeSocket
from tests.unit.test_channel_advice import HELLO, Advised, advice_versions
from tests.unit.test_sessions import FakeSource

RETRY = 0.05
SLOW_RETRY = 5.0
"""A wait much longer than any test, to see that nothing asks before it is over."""


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
async def advised() -> AsyncIterator[Advised]:
    room = Advised()
    yield room
    await room.close()


def advice_came(socket: FakeSocket) -> bool:
    return bool(socket.of("advice"))


def busy(socket: FakeSocket) -> list[str]:
    return [message["detail"] for message in socket.of("busy")]


# ------------------------------------------------------------------- the places


def test_places_are_taken_in_turn_and_given_back() -> None:
    places = AdvicePlaces(2)
    assert [places.claim("a"), places.claim("b"), places.claim("c")] == [True, True, False]
    assert places.claim("a") is True  # a draft that has one keeps it
    assert places.refused == 1
    places.release("a")
    assert places.claim("c") is True
    assert places.claim("a") is False
    assert len(places) == 2


def test_no_limit_means_every_draft_is_advised(tmp_path: Path) -> None:
    places = AdvicePlaces(0, tmp_path)
    assert all(places.claim(str(n)) for n in range(500))
    assert not (tmp_path / FILE_NAME).exists()  # nothing is kept for nothing


def test_a_draft_nobody_asks_for_lets_go_by_itself() -> None:
    clock = Clock()
    places = AdvicePlaces(1, idle_seconds=100.0, clock=clock)
    assert places.claim("a")
    clock.now += 99
    assert places.claim("a")  # asked again: the time starts afresh
    clock.now += 99
    assert places.claim("b") is False
    clock.now += 2
    assert places.claim("b") is True
    assert not places.holds("a")


def test_places_survive_a_restart(tmp_path: Path) -> None:
    first = AdvicePlaces(2, tmp_path)
    first.claim("a")
    first.claim("b")
    first.release("b")
    first.claim("c")
    again = AdvicePlaces(2, tmp_path)  # the server started again
    assert [again.holds("a"), again.holds("b"), again.holds("c")] == [True, False, True]
    assert again.claim("d") is False
    assert again.claim("a") is True


def test_a_restart_with_a_lower_limit_keeps_no_more_than_the_limit(tmp_path: Path) -> None:
    big = AdvicePlaces(5, tmp_path)
    for name in "abcde":
        big.claim(name)
    small = AdvicePlaces(2, tmp_path)
    assert len(small) == 2


@pytest.mark.parametrize("content", ["not json", "{}", '{"drafts": [1, 2]}', '{"drafts": "a"}', ""])
def test_a_damaged_file_starts_with_no_places(tmp_path: Path, content: str) -> None:
    (tmp_path / FILE_NAME).write_text(content, encoding="utf-8")
    places = AdvicePlaces(2, tmp_path)
    assert len(places) == 0
    assert places.claim("a")
    assert json.loads((tmp_path / FILE_NAME).read_text(encoding="utf-8")) == {"drafts": ["a"]}


def test_a_folder_that_cannot_be_written_does_not_stop_advice(tmp_path: Path) -> None:
    blocked = tmp_path / "file"
    blocked.write_text("x", encoding="utf-8")
    places = AdvicePlaces(1, blocked)  # a "folder" that is a file
    assert places.claim("a") is True
    assert places.claim("b") is False


@pytest.mark.parametrize("bad", [(-1, 1.0, 1.0), (1, 0.0, 1.0), (1, 1.0, 0.0)])
def test_nonsense_limits_are_refused(bad: tuple[int, float, float]) -> None:
    with pytest.raises(ValueError, match="must"):
        AdvicePlaces(bad[0], idle_seconds=bad[1], retry_seconds=bad[2])


# ------------------------------------------------------------ on the live channel


async def test_with_two_places_the_third_draft_gets_its_board_and_the_busy_word(
    advised: Advised, tmp_path: Path
) -> None:
    advised.advice.places = AdvicePlaces(2, tmp_path, retry_seconds=RETRY)
    first = advised.connect(HELLO, draft_id="d1", client="c1")
    second = advised.connect(HELLO, draft_id="d2", client="c2")
    await first.until(lambda: first.of("advice"))
    await second.until(lambda: second.of("advice"))

    third = advised.connect(HELLO, draft_id="d3", client="c3")
    await third.until(lambda: third.of("busy") and third.of("availability"))
    assert third.of("live")  # the board is there
    assert busy(third) == [BUSY_TEXT]
    assert third.of("advice") == []

    # The drafts that have a place carry on, and the busy one is not told again.
    source = advised.world.source("d1")
    source.send(source.pick(1))
    await first.until(lambda: len(advice_versions(first)) >= 2)
    assert advice_versions(first)[-1] == 1
    assert busy(first) == busy(second) == []
    assert busy(third) == [BUSY_TEXT]
    assert third.of("advice") == []

    # A draft that ends frees its place; the third gets advice without a reload.
    source.send(StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.COMPLETE))
    source.finish()
    await advised.over(first)
    await third.until(lambda: third.of("advice"))
    assert advised.advice.places.holds("d3")
    assert busy(third) == [BUSY_TEXT]
    assert second.closed is None  # the second kept its place all along


async def test_an_open_channel_keeps_its_client_a_holder_of_the_draft() -> None:
    room = Advised()
    try:
        one = room.connect(HELLO, draft_id="d1", client="c1")
        await one.until(lambda: one.of("advice"))
        session = room.channels.hub.get("d1")
        assert session is not None
        session.holders.clear()  # as if the opening had been a long time ago
        source = room.world.source("d1")
        source.send(source.pick(1))
        await one.until(lambda: len(advice_versions(one)) >= 2)
        assert "c1" in session.holders  # the channel's own use says who still wants it
        assert session.watchers == 1
        await one.close()
        await room.over(one)
        for _ in range(100):  # the connection's own cleanup runs a moment later
            if session.watchers == 0:
                break
            await asyncio.sleep(0.01)
        assert session.watchers == 0
    finally:
        await room.close()


async def test_a_second_device_on_a_draft_with_a_place_is_not_turned_away(
    advised: Advised,
) -> None:
    advised.advice.places = AdvicePlaces(1, None, retry_seconds=RETRY)
    one = advised.connect(HELLO, draft_id="d1", client="c1")
    await one.until(lambda: one.of("advice"))
    other = advised.connect(HELLO, draft_id="d1", client="c2")  # the same draft, a phone
    await other.until(lambda: other.of("advice"))
    assert busy(other) == []


async def test_a_draft_that_had_a_place_still_has_it_after_a_restart(tmp_path: Path) -> None:
    before = Advised()
    before.advice.places = AdvicePlaces(2, tmp_path, retry_seconds=RETRY)
    one = before.connect(HELLO, draft_id="d1", client="c1")
    two = before.connect(HELLO, draft_id="d2", client="c2")
    await one.until(lambda: one.of("advice"))
    await two.until(lambda: two.of("advice"))
    await before.close()  # the server goes down

    after = Advised()  # and comes back, with new people asking first
    try:
        after.advice.places = AdvicePlaces(2, tmp_path, retry_seconds=RETRY)
        newcomer = after.connect(HELLO, draft_id="d3", client="c3")
        returning = after.connect(HELLO, draft_id="d2", client="c2")
        await newcomer.until(lambda: newcomer.of("busy"))
        await returning.until(lambda: returning.of("advice"))
        assert busy(returning) == []
        assert newcomer.of("advice") == []
    finally:
        await after.close()


async def test_the_default_leaves_a_small_server_as_it_is(advised: Advised) -> None:
    sockets = [advised.connect(HELLO, draft_id=f"d{n}", client=f"c{n}") for n in range(1, 5)]
    for socket in sockets:
        await socket.until(partial(advice_came, socket))
        assert busy(socket) == []


# ------------------------------------------------------------------ the setting


@pytest.mark.parametrize(
    ("setting", "workers", "expected"),
    [(None, 1, 100), (None, 2, 200), (None, 3, 300), (None, 8, 300), (0, 1, 0), (7, 4, 7)],
)
def test_the_limit_is_the_setting_else_a_hundred_per_advice_worker(
    setting: int | None, workers: int, expected: int
) -> None:
    from ontheclock.config import Settings
    from ontheclock.main import advised_drafts_limit

    settings = Settings(environment="test", max_advised_drafts=setting, advice_workers=workers)
    assert advised_drafts_limit(settings) == expected


async def test_a_draft_without_a_place_does_not_ask_again_before_the_wait_is_over(
    advised: Advised,
) -> None:
    advised.advice.places = AdvicePlaces(1, None, retry_seconds=SLOW_RETRY)
    first = advised.connect(HELLO, draft_id="d1", client="c1")
    await first.until(lambda: first.of("advice"))
    second = advised.connect(HELLO, draft_id="d2", client="c2")
    await second.until(lambda: second.of("busy"))
    asked = advised.advice.places.refused
    assert asked == 1
    await asyncio.sleep(20 * QUICK.tick_seconds)  # many ticks, far short of the wait
    assert advised.advice.places.refused == asked  # no hot loop while the server is full
    assert busy(second) == [BUSY_TEXT]


async def test_an_auction_needs_no_place_and_is_not_told_it_is_busy(advised: Advised) -> None:
    advised.advice.places = AdvicePlaces(1, None, retry_seconds=RETRY)
    snake = advised.connect(HELLO, draft_id="d1", client="c1")
    await snake.until(lambda: snake.of("advice"))
    world = advised.world

    def auction_source(draft_id: str) -> FakeSource:
        source = FakeSource(draft_id)
        source.context = make_context(
            teams=2, rounds=3, draft_id=draft_id, draft_type=DraftType.AUCTION
        )
        source.catch_up(0)  # (the context is sent first, so it must be set before)
        world.sources.setdefault(draft_id, []).append(source)
        return source

    advised.world.hub._source_for = auction_source
    auction = advised.connect(HELLO, draft_id="d2", client="c2")
    await auction.until(lambda: auction.of("live"))
    await asyncio.sleep(10 * QUICK.tick_seconds)
    assert busy(auction) == []
    assert not advised.advice.places.holds("d2")  # it never took a place
    assert advised.advice.places.refused == 0


# ----------------------------------------------------------- shared between people


def test_an_account_past_its_own_limit_gives_up_its_oldest_place() -> None:
    clock = Clock()
    places = AdvicePlaces(20, per_account=2, clock=clock)
    for name in "abc":
        clock.now += 1
        assert places.claim(name, "one")
    assert [places.holds(name) for name in "abc"] == [False, True, True]


def test_someone_with_fewer_gets_a_place_when_all_are_taken() -> None:
    clock = Clock()
    places = AdvicePlaces(4, clock=clock)
    for name in "abcd":
        clock.now += 1
        assert places.claim(name, "one")
    assert places.claim("x", "two")
    assert not places.holds("a")
    assert places.claim("y", "two")
    assert places.claim("z", "two") is False  # two each: nobody has more
    assert places.claim("a", "one") is False
    assert len(places) == 4


def test_one_place_each_is_never_taken_away() -> None:
    places = AdvicePlaces(3)
    assert all(places.claim(name, name) for name in "abc")
    assert places.claim("d", "d") is False
