"""ESPN leagues leave memory when unused and come back from their saved copy
(:class:`ontheclock.league_copies.Restorer`, issue #1122)."""

from __future__ import annotations

import asyncio
import contextlib
import sqlite3
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException

from ontheclock import main as main_module
from ontheclock.accounts import AccountStore
from ontheclock.league_copies import (
    BACKGROUND_GRACE_SECONDS,
    COPIES_FILE,
    KEEP_SECONDS,
    MAX_ASKS_WAITING,
    MAX_LEAGUES,
    MEMORY_PER_PAYLOAD_BYTE,
    RECENT_SECONDS,
    Apply,
    Copy,
    Kind,
    LeagueCopies,
    Restorer,
    _Look,
)
from ontheclock.sealing import DataKey
from tests.unit.test_league_copies import (
    DATA_KEY,
    LEAGUE,
    ROUTES,
    _answers,
    _refused,
    _send,
    accounts,  # noqa: F401  (a fixture)
    server,
)

NOW = datetime.now(UTC)


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now

    def pass_(self, seconds: float) -> None:
        self.now += seconds


class Memory:
    """Stands in for the per-page stores: what the restorer believes is in memory."""

    def __init__(self) -> None:
        self.held: set[tuple[str, str]] = set()
        self.released: list[tuple[str, str]] = []
        self.kinds: list[frozenset[Kind]] = []

    def release(self, caller: str, league_id: str, kinds: frozenset[Kind]) -> None:
        self.held.discard((caller, league_id))
        self.released.append((caller, league_id))
        self.kinds.append(kinds)

    async def work(self, _: object, caller: str, copy: Copy, __: float) -> Apply:
        return lambda: self.held.add((caller, copy.league_id))


@pytest.fixture
def store(tmp_path: Path) -> Iterator[LeagueCopies]:
    copies = LeagueCopies(tmp_path / COPIES_FILE, key=DataKey(DATA_KEY))
    yield copies
    copies.close()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def memory() -> Memory:
    return Memory()


def make(
    store: LeagueCopies, memory: Memory, clock: Clock, limit: int = 0, memory_bytes: int = 0
) -> Restorer:
    return Restorer(
        store,
        memory.work,
        release=memory.release,
        limit=limit,
        memory_bytes=memory_bytes,
        clock=clock,
    )


async def send(
    restorer: Restorer,
    memory: Memory,
    account: int,
    league: str,
    kind: Kind,
    size: int = 1,
    at: datetime = NOW,
) -> None:
    memory.held.add((f"account:{account}", league))
    restorer.fresh(account, league, kind)
    await restorer.saved(account, league, kind, b"x" * size, at)


async def ask(
    restorer: Restorer,
    account: int,
    league: str | None,
    *,
    kinds: tuple[Kind, ...] = (Kind.WAIVERS,),
    background: bool = False,
) -> None:
    await restorer.restore(FastAPI(), account, league, kinds, background=background)


def test_the_limit_holds_with_more_accounts_than_fit_and_the_longest_unused_goes_first(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    restorer = make(store, memory, clock, limit=3)

    async def run() -> None:
        for account in range(1, 6):
            await send(restorer, memory, account, "a", Kind.WAIVERS)
            clock.pass_(RECENT_SECONDS + 1)
            assert restorer.in_memory() <= 3
        # Account 3 is looked at again: it is now the most recently used.
        await ask(restorer, 3, "a")
        clock.pass_(RECENT_SECONDS + 1)
        await send(restorer, memory, 6, "a", Kind.WAIVERS)

    asyncio.run(run())
    assert restorer.in_memory() == 3
    assert memory.held == {("account:3", "a"), ("account:5", "a"), ("account:6", "a")}
    assert [caller for caller, _ in memory.released] == [
        "account:1",
        "account:2",
        "account:4",
    ]
    assert restorer.let_go_count == 3


def test_a_league_used_in_the_last_ten_minutes_stays(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    restorer = make(store, memory, clock, limit=1)

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.WAIVERS)
        clock.pass_(RECENT_SECONDS - 1)
        await send(restorer, memory, 2, "a", Kind.WAIVERS)
        assert restorer.in_memory() == 2  # the limit is held back, not broken
        clock.pass_(2)
        await ask(restorer, 2, "a")
        assert restorer.in_memory() == 1

    asyncio.run(run())
    assert memory.held == {("account:2", "a")}


def test_a_league_that_left_comes_back_and_may_leave_again(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    restorer = make(store, memory, clock, limit=1)

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.WAIVERS)
        clock.pass_(RECENT_SECONDS + 1)
        await send(restorer, memory, 2, "a", Kind.WAIVERS)
        assert ("account:1", "a") not in memory.held
        # The first ask after it left: the trap is a restorer that thinks it is current.
        await ask(restorer, 1, "a")
        assert ("account:1", "a") in memory.held
        assert restorer.restored_count == 1
        clock.pass_(RECENT_SECONDS + 1)
        await ask(restorer, 2, "a")  # 2 is used, so 1 leaves again
        assert ("account:1", "a") not in memory.held
        await ask(restorer, 1, "a")
        assert ("account:1", "a") in memory.held
        assert restorer.restored_count == 2

    asyncio.run(run())


def test_a_league_whose_history_is_on_disk_under_the_other_kind_comes_back(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    """History is one upload kept as ``history`` or ``history_over``: the file may hold the
    other kind than the one that was sent."""
    restorer = make(store, memory, clock, limit=1)

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.HISTORY_OVER)
        clock.pass_(RECENT_SECONDS + 1)
        await send(restorer, memory, 2, "a", Kind.WAIVERS)
        assert ("account:1", "a") not in memory.held
        await ask(restorer, 1, "a", kinds=(Kind.HISTORY,))
        assert ("account:1", "a") in memory.held

    asyncio.run(run())


def test_nothing_is_let_go_without_a_copy_on_disk(
    tmp_path: Path, memory: Memory, clock: Clock
) -> None:
    keyless = LeagueCopies(tmp_path / "keyless.sqlite3", key=None)
    restorer = make(keyless, memory, clock, limit=1)

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.WAIVERS)
        clock.pass_(RECENT_SECONDS + 1)
        await send(restorer, memory, 2, "a", Kind.WAIVERS)

    asyncio.run(run())
    assert memory.released == []
    assert restorer.in_memory() == 2
    keyless.close()


def test_a_save_that_failed_keeps_the_league_in_memory(
    store: LeagueCopies,
    memory: Memory,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    restorer = make(store, memory, clock, limit=1)
    real = store.save

    def full_disk(account: int, *rest: object) -> bool:
        return False if account == 1 else real(account, *rest)  # type: ignore[arg-type]

    monkeypatch.setattr(store, "save", full_disk)

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.WAIVERS)
        clock.pass_(RECENT_SECONDS + 1)
        await send(restorer, memory, 2, "a", Kind.WAIVERS)

    asyncio.run(run())
    assert ("account:1", "a") in memory.held
    assert memory.released == []


def test_a_copy_the_file_dropped_for_its_total_keeps_the_league_in_memory(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    restorer = make(store, memory, clock, limit=1)

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.WAIVERS)
        store.drop(1, "a", Kind.WAIVERS)  # league_copies gave the row up
        clock.pass_(RECENT_SECONDS + 1)
        await send(restorer, memory, 2, "a", Kind.WAIVERS)

    asyncio.run(run())
    assert ("account:1", "a") in memory.held
    assert memory.released == []


def test_a_league_sent_again_whose_save_has_not_finished_is_not_let_go_of(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    restorer = make(store, memory, clock, limit=1)

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.WAIVERS)
        clock.pass_(RECENT_SECONDS + 1)
        # Sent again; the older copy is on the file but the new one is not yet.
        restorer.fresh(1, "a", Kind.WAIVERS)
        clock.pass_(RECENT_SECONDS + 1)
        await send(restorer, memory, 2, "a", Kind.WAIVERS)

    asyncio.run(run())
    assert ("account:1", "a") in memory.held


def test_big_leagues_weigh_more_than_small_ones(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    budget = 10 * MEMORY_PER_PAYLOAD_BYTE * 1000
    restorer = make(store, memory, clock, limit=1000, memory_bytes=budget)

    async def run() -> None:
        for account in range(1, 21):  # twenty small leagues of 400 bytes: 8,000 in all
            await send(restorer, memory, account, "a", Kind.WAIVERS, size=400)
            clock.pass_(RECENT_SECONDS + 1)
        assert restorer.in_memory() == 20
        # One league as big as all of them leaves room for few others.
        await send(restorer, memory, 30, "a", Kind.WAIVERS, size=8000)

    asyncio.run(run())
    assert restorer.estimated_bytes() <= budget
    assert ("account:30", "a") in memory.held
    assert restorer.in_memory() < 20  # a count of 1000 alone would have kept all


def test_one_account_cannot_hold_everything_by_using_all_its_leagues(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    """Only an account's latest two leagues are held back for being used lately."""
    restorer = make(store, memory, clock, limit=3)

    async def run() -> None:
        for league in "abcdefghij":
            await send(restorer, memory, 1, league, Kind.WAIVERS)
            clock.pass_(1)
        await send(restorer, memory, 2, "x", Kind.WAIVERS)

    asyncio.run(run())
    held_by_one = {league for caller, league in memory.held if caller == "account:1"}
    assert held_by_one == {"i", "j"}
    assert ("account:2", "x") in memory.held
    assert restorer.in_memory() == 3


def test_the_daily_look_over_everyone_does_not_push_out_the_leagues_in_use(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    restorer = make(store, memory, clock, limit=3)

    async def run() -> None:
        for account in range(1, 4):
            await send(restorer, memory, account, "open", Kind.WAIVERS)
        # Others' leagues, saved and gone from memory (as after a restart).
        for account in range(10, 20):
            store.save(account, "other", Kind.WAIVERS, b"x", NOW)
        clock.pass_(RECENT_SECONDS - 5)
        await ask(restorer, 2, "open")  # the person on 2 is looking
        for account in range(10, 20):
            await ask(restorer, account, None, background=True)
            clock.pass_(BACKGROUND_GRACE_SECONDS + 1)
            assert ("account:2", "open") in memory.held
            assert restorer.in_memory() <= 4

    asyncio.run(run())
    assert ("account:2", "open") in memory.held


def test_a_background_read_finds_the_league_it_just_brought_back(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    restorer = make(store, memory, clock, limit=1)

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.WAIVERS)
        clock.pass_(RECENT_SECONDS + 1)
        await send(restorer, memory, 2, "a", Kind.WAIVERS)
        clock.pass_(RECENT_SECONDS + 1)
        await ask(restorer, 1, "a", background=True)
        # Brought back for a phone alert: held long enough for the alert to read it.
        assert ("account:1", "a") in memory.held
        await ask(restorer, 2, "a", background=True)
        assert ("account:2", "a") in memory.held

    asyncio.run(run())


@pytest.mark.parametrize("background", [False, True])
def test_what_an_ask_for_all_the_leagues_brought_back_is_there_to_read(
    store: LeagueCopies, memory: Memory, clock: Clock, background: bool
) -> None:
    """Limit 6, six other leagues in use, an account with five leagues on the file."""
    restorer = make(store, memory, clock, limit=6)

    async def run() -> None:
        for number in range(5):
            store.save(1, f"mine{number}", Kind.WAIVERS, b"x", NOW)
        for account in range(10, 16):
            await send(restorer, memory, account, "a", Kind.WAIVERS)
        clock.pass_(RECENT_SECONDS - 5)
        async with restorer.reading(FastAPI(), 1, None, (Kind.WAIVERS,), background=background):
            await restorer.trim()  # other asks running meanwhile
            mine = {league for caller, league in memory.held if caller == "account:1"}
            assert mine == {f"mine{n}" for n in range(5)}

    asyncio.run(run())


def test_an_ask_reads_what_it_brought_back_when_the_size_is_full_of_leagues_in_use(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    """50 accounts with a league used a minute ago fill the size; a phone alert, the league
    list and a page still find the league they asked for."""
    budget = 50 * 100 * MEMORY_PER_PAYLOAD_BYTE
    restorer = make(store, memory, clock, memory_bytes=budget)
    app = FastAPI()

    async def run() -> None:
        store.save(1, "a", Kind.WAIVERS, b"x" * 100, NOW)
        store.save(1, "b", Kind.WAIVERS, b"x" * 100, NOW)
        for account in range(10, 60):
            await send(restorer, memory, account, "a", Kind.WAIVERS, size=100)
        clock.pass_(60)
        assert restorer.estimated_bytes() == budget
        for league, background in (("a", True), ("a", False), (None, True), (None, False)):
            async with restorer.reading(app, 1, league, (Kind.WAIVERS,), background=background):
                await restorer.trim()
                mine = {name for caller, name in memory.held if caller == "account:1"}
                assert mine >= ({"a"} if league else {"a", "b"}), (league, background)

    asyncio.run(run())


def test_the_two_held_back_per_account_give_way_past_the_size(
    tmp_path: Path, memory: Memory, clock: Clock
) -> None:
    """60 accounts with two large leagues each and a small file: the estimate stays under
    the limit, apart from a league being saved."""
    import os

    copies = LeagueCopies(
        tmp_path / "small.sqlite3", key=DataKey(DATA_KEY), max_total_bytes=130_000
    )
    size = 1000
    budget = 20 * size * MEMORY_PER_PAYLOAD_BYTE
    restorer = make(copies, memory, clock, memory_bytes=budget)
    peaks: list[int] = []

    async def run() -> None:
        for account in range(1, 61):
            for league in ("a", "b"):
                memory.held.add((f"account:{account}", league))
                restorer.fresh(account, league, Kind.WAIVERS)
                await restorer.saved(account, league, Kind.WAIVERS, os.urandom(size), NOW)
                peaks.append(restorer.estimated_bytes())
                clock.pass_(30)

    asyncio.run(run())
    copies.close()
    assert restorer.estimated_bytes() <= budget
    assert max(peaks) <= budget + size * MEMORY_PER_PAYLOAD_BYTE  # the one being saved
    assert restorer.let_go_count >= 100


def test_a_league_the_file_dropped_stays_while_under_the_size_and_goes_past_it(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    restorer = make(store, memory, clock, memory_bytes=10**9)

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.WAIVERS, size=100)
        clock.pass_(1)
        await send(restorer, memory, 1, "b", Kind.WAIVERS, size=100)
        store.drop(1, "a", Kind.WAIVERS)  # the file gave its copies up for its own total
        store.drop(1, "b", Kind.WAIVERS)
        clock.pass_(RECENT_SECONDS + 1)
        await restorer.trim()
        assert {("account:1", "a"), ("account:1", "b")} <= memory.held  # under the size
        restorer._memory_bytes = 1000  # a size only one of them fits
        await restorer.trim()

    asyncio.run(run())
    assert ("account:1", "a") not in memory.held  # past it: longest unused, no copy
    assert ("account:1", "b") in memory.held  # the account's latest stays


def test_leagues_with_no_copy_are_looked_up_once_not_on_every_ask(
    store: LeagueCopies,
    memory: Memory,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    restorer = make(store, memory, clock, limit=2)
    calls: list[int] = []
    real = store.rows

    def counted(account: int, **kwargs: object) -> object:
        calls.append(account)
        return real(account, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(store, "rows", counted)

    async def run() -> None:
        for account in range(1, 9):
            await send(restorer, memory, account, "a", Kind.WAIVERS)
            store.drop(account, "a", Kind.WAIVERS)  # none has a copy on the file
            clock.pass_(RECENT_SECONDS + 1)
        await restorer.trim()  # the first look finds out who has no copy
        calls.clear()
        for _ in range(20):
            await restorer.trim()

    asyncio.run(run())
    assert calls == []
    assert restorer.in_memory() == 8  # they all stay: nothing to bring them back from


def test_deleting_the_account_after_it_left_leaves_nothing_to_come_back(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    restorer = make(store, memory, clock, limit=1)

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.WAIVERS)
        clock.pass_(RECENT_SECONDS + 1)
        await send(restorer, memory, 2, "a", Kind.WAIVERS)
        assert ("account:1", "a") not in memory.held
        restorer.forget(1)
        await ask(restorer, 1, "a")

    asyncio.run(run())
    assert ("account:1", "a") not in memory.held
    assert store.count(1) == 0


def test_leagues_past_their_keep_time_stop_counting(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    """The memory stores and the file drop a read after a week: the count must not keep
    it, or a season of leagues nobody sent again would push out the ones in use."""
    wall = [NOW.timestamp()]
    restorer = Restorer(
        store, memory.work, release=memory.release, limit=2, clock=clock, wall=lambda: wall[0]
    )

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.WAIVERS)
        await send(restorer, memory, 2, "a", Kind.WAIVERS)
        clock.pass_(RECENT_SECONDS + 1)
        wall[0] += 8 * 24 * 3600
        later = datetime.fromtimestamp(wall[0], UTC)
        await send(restorer, memory, 3, "a", Kind.WAIVERS, at=later)
        assert restorer.in_memory() == 1
        await send(restorer, memory, 4, "a", Kind.WAIVERS, at=later)
        assert restorer.in_memory() == 2

    asyncio.run(run())
    # They are taken out of the stores too, as aged reads, not let go of for room.
    assert sorted(memory.released) == [("account:1", "a"), ("account:2", "a")]
    assert restorer.let_go_count == 0


@pytest.mark.parametrize("kind", list(Kind))
def test_a_read_of_any_kind_stops_counting_when_it_ages_out(
    store: LeagueCopies, memory: Memory, clock: Clock, kind: Kind
) -> None:
    """History is one upload kept as two kinds: both must age, not just the one sent."""
    wall = [NOW.timestamp()]
    restorer = Restorer(
        store, memory.work, release=memory.release, limit=3, clock=clock, wall=lambda: wall[0]
    )

    async def run() -> None:
        for account in (1, 2, 3):
            await send(restorer, memory, account, "a", kind)
        clock.pass_(RECENT_SECONDS + 1)
        wall[0] += 400 * 24 * 3600  # past every kind's keep time
        later = datetime.fromtimestamp(wall[0], UTC)
        await send(restorer, memory, 11, "a", Kind.WAIVERS, at=later)
        await send(restorer, memory, 12, "a", Kind.WAIVERS, at=later)
        assert restorer.in_memory() == 2
        assert restorer.estimated_bytes() == 2 * MEMORY_PER_PAYLOAD_BYTE

    asyncio.run(run())
    assert restorer.let_go_count == 0
    assert ("account:11", "a") in memory.held
    assert ("account:12", "a") in memory.held


def test_a_league_sent_as_history_and_then_as_history_over_has_one_weight(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    restorer = make(store, memory, clock, memory_bytes=10**9)

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.HISTORY, size=100)
        await send(restorer, memory, 1, "a", Kind.HISTORY_OVER, size=40)

    asyncio.run(run())
    assert restorer.estimated_bytes() == 40 * MEMORY_PER_PAYLOAD_BYTE


@pytest.mark.parametrize("kind", [Kind.HISTORY, Kind.HISTORY_OVER])
def test_eight_days_on_a_history_read_is_current_or_gone_by_the_kind_that_was_sent(
    store: LeagueCopies, memory: Memory, clock: Clock, kind: Kind
) -> None:
    wall = [NOW.timestamp()]
    restorer = Restorer(
        store, memory.work, release=memory.release, limit=5, clock=clock, wall=lambda: wall[0]
    )

    async def run() -> None:
        await send(restorer, memory, 1, "a", kind)
        wall[0] += 8 * 24 * 3600
        await restorer.trim()

    asyncio.run(run())
    if kind is Kind.HISTORY_OVER:  # a finished league keeps its history for 180 days
        assert memory.released == []
        assert restorer.in_memory() == 1
    else:
        assert memory.kinds == [frozenset({Kind.HISTORY})]
        assert restorer.in_memory() == 0


def test_a_finished_leagues_history_can_still_be_brought_back_after_eight_days(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    wall = [NOW.timestamp()]
    restorer = Restorer(
        store, memory.work, release=memory.release, limit=1, clock=clock, wall=lambda: wall[0]
    )

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.HISTORY_OVER)
        clock.pass_(RECENT_SECONDS + 1)
        wall[0] += 8 * 24 * 3600
        later = datetime.fromtimestamp(wall[0], UTC)
        await send(restorer, memory, 2, "a", Kind.WAIVERS, at=later)
        await ask(restorer, 1, "a", kinds=(Kind.HISTORY,))

    asyncio.run(run())
    assert ("account:1", "a") in memory.held  # its good copy came back, not lost
    assert restorer.restored_count == 1


def test_a_league_pushed_out_by_the_ten_limit_leaves_every_store_it_was_in(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    restorer = make(store, memory, clock, limit=150)

    async def run() -> None:
        await send(restorer, memory, 1, "scouted", Kind.SCOUTING)
        for number in range(10):
            await send(restorer, memory, 1, f"l{number}", Kind.WAIVERS)

    asyncio.run(run())
    assert ("account:1", "scouted") in memory.released
    assert memory.kinds[0] == frozenset({Kind.SCOUTING})


def test_only_the_aged_kind_of_a_league_leaves_the_stores(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    wall = [NOW.timestamp()]
    restorer = Restorer(
        store, memory.work, release=memory.release, limit=5, clock=clock, wall=lambda: wall[0]
    )

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.WAIVERS)
        await send(restorer, memory, 1, "a", Kind.PRACTICE)
        wall[0] += 8 * 24 * 3600  # waivers keep 7 days, the practice league 14
        await restorer.trim()

    asyncio.run(run())
    assert memory.kinds == [frozenset({Kind.WAIVERS})]
    assert restorer.in_memory() == 1


def test_one_account_sending_many_leagues_counts_only_the_ten_the_stores_keep(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    restorer = make(store, memory, clock, limit=150)

    async def run() -> None:
        for number in range(200):
            await send(restorer, memory, 1, f"league{number}", Kind.WAIVERS)
            clock.pass_(1)
        for account in range(2, 6):
            await send(restorer, memory, account, "a", Kind.WAIVERS)
            clock.pass_(RECENT_SECONDS + 1)

    asyncio.run(run())
    assert restorer.in_memory() == 10 + 4
    # The oldest of its leagues left the stores as the eleventh came (they keep ten each).
    assert [name for _, name in memory.released] == [f"league{n}" for n in range(190)]
    assert restorer.let_go_count == 0


def test_without_a_limit_nothing_leaves(store: LeagueCopies, memory: Memory, clock: Clock) -> None:
    restorer = Restorer(store, memory.work, clock=clock)

    async def run() -> None:
        for account in range(1, 5):
            await send(restorer, memory, account, "a", Kind.WAIVERS)
            clock.pass_(RECENT_SECONDS + 1)

    asyncio.run(run())
    assert restorer.in_memory() == 4


def test_a_new_upload_during_a_restore_of_a_returning_league_wins(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    applied: list[str] = []

    async def work(_: object, __: str, copy: Copy, ___: float) -> Apply:
        restorer.fresh(1, "a", Kind.WAIVERS)  # sent while it was being worked out
        return lambda: applied.append(copy.league_id)

    restorer = Restorer(store, work, release=memory.release, limit=1, clock=clock)

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.WAIVERS)
        clock.pass_(RECENT_SECONDS + 1)
        await send(restorer, memory, 2, "a", Kind.WAIVERS)
        await ask(restorer, 1, "a")

    asyncio.run(run())
    assert applied == []


# ------------------------------------------------------------ the whole server


def _fake_clock(api: object, clock: Clock) -> Restorer:
    restorer: Restorer = api.app.state.league_restorer  # type: ignore[attr-defined]
    restorer._clock = clock
    return restorer


def _only_account(restorer: Restorer) -> int:
    (account,) = {account for account, _, _ in restorer._current}
    return account


def _stores_hold(app: Any, account: int) -> bool:
    from ontheclock.api import powerrank, rivalries, scouting, transactions, waivers

    caller = f"account:{account}"
    return any(
        store.get(caller, LEAGUE) is not None
        for store in (
            waivers.get_espn_store_of(app),
            transactions.get_card_store_of(app),
            powerrank.get_store_of(app),
            rivalries.get_rivalry_store_of(app),
            scouting.get_report_store_of(app),
        )
    )


@pytest.mark.rule
def test_every_league_page_answers_the_same_after_the_league_left_memory(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake, sam = accounts["jake"], accounts["sam"]
    clock = Clock()
    with server(tmp_path, espn_leagues_in_memory=1) as api:
        restorer = _fake_clock(api, clock)
        _send(api, jake)
        owner = _only_account(restorer)
        before = _answers(api, jake)
        assert _refused(before) == {200}, before
        clock.pass_(RECENT_SECONDS + 1)
        _send(api, sam)
        assert restorer.let_go_count == 1
        assert not _stores_hold(api.app, owner)
        assert restorer.in_memory() == 1
        after = _answers(api, jake)
        assert restorer.restored_count >= 1
    for path, answer in before.items():
        assert after[path] == answer, path


def test_a_phone_alert_for_a_league_that_left_memory_is_still_sent(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake, sam = accounts["jake"], accounts["sam"]
    clock = Clock()
    with server(tmp_path, espn_leagues_in_memory=1) as api:
        restorer = _fake_clock(api, clock)
        _send(api, jake)
        owner = _only_account(restorer)
        clock.pass_(RECENT_SECONDS + 1)
        _send(api, sam)
        assert not _stores_hold(api.app, owner)
        reader = main_module._espn_alert_reader(api.app)  # type: ignore[arg-type]

        async def read() -> Any:
            return await reader._kept(owner, LEAGUE)

        kept = api.portal.call(read)  # type: ignore[union-attr]
        assert kept is not None
        assert kept.upload


# Six uploads and a read back: 4 s here, over 30 s on a loaded CI runner (12-29).
@pytest.mark.timeout(90)
def test_a_phone_alert_finds_its_league_when_the_size_is_full_of_leagues_in_use(
    tmp_path: Path,
) -> None:
    names = ["u0", "u1", "u2"]
    with AccountStore(tmp_path / "accounts.sqlite3", key=DataKey(DATA_KEY)) as accounts_store:
        who = {
            name: {"Authorization": f"Bearer {accounts_store.create(name)[1]}"} for name in names
        }
    clock = Clock()
    with server(tmp_path) as api:
        restorer = _fake_clock(api, clock)
        _send(api, who["u0"])
        owner = _only_account(restorer)
        one = restorer.estimated_bytes()
        # Room for two such leagues and no third. Each league sent costs seconds of grading,
        # so the size is made small here: the setting's smallest holds about four.
        restorer._memory_bytes = 2 * one + one // 2
        clock.pass_(RECENT_SECONDS + 1)
        for name in names[1:]:
            _send(api, who[name])  # two more, both used just now: the size is full
            clock.pass_(5)
        assert restorer.let_go_count == 1
        assert not _stores_hold(api.app, owner)
        assert restorer.estimated_bytes() + one > restorer.memory_bytes  # no room to come back to
        reader = main_module._espn_alert_reader(api.app)  # type: ignore[arg-type]

        async def read() -> Any:
            return await reader._kept(owner, LEAGUE)

        kept = api.portal.call(read)  # type: ignore[union-attr]
        assert kept is not None
        assert kept.upload


def test_deleting_the_account_after_its_league_left_leaves_nothing(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake, sam = accounts["jake"], accounts["sam"]
    clock = Clock()
    with server(tmp_path, espn_leagues_in_memory=1) as api:
        restorer = _fake_clock(api, clock)
        _send(api, jake)
        clock.pass_(RECENT_SECONDS + 1)
        _send(api, sam)
        assert restorer.let_go_count == 1
        said = api.request("DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=jake)
        assert said.status_code == 200, said.text
        assert api.get(ROUTES + "waivers", headers=jake).status_code in (401, 403, 404)
    rows = sqlite3.connect(tmp_path / COPIES_FILE)
    assert rows.execute("SELECT COUNT(DISTINCT account) FROM copies").fetchone() == (1,)
    rows.close()


def test_the_health_details_show_the_leagues_in_memory(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake, sam = accounts["jake"], accounts["sam"]
    clock = Clock()
    with server(tmp_path, environment="test", espn_leagues_in_memory=1) as api:
        restorer = _fake_clock(api, clock)
        _send(api, jake)
        clock.pass_(RECENT_SECONDS + 1)
        _send(api, sam)
        health = api.get("/healthz").json()
        assert health["espnLeaguesLimit"] == 1
        assert health["espnLeaguesInMemory"] == 1
        assert health["espnLeaguesReleased"] == restorer.let_go_count == 1
        assert health["espnReadsRestored"] == 0
        _answers(api, jake)
        assert api.get("/healthz").json()["espnReadsRestored"] >= 1


def test_the_default_limit_is_a_hundred_and_fifty() -> None:
    from ontheclock.config import Settings

    assert Settings().espn_leagues_in_memory == 150


def test_an_ask_stops_holding_leagues_when_it_has_run_not_when_the_client_has_read(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    """A client that never reads its answer must not pin leagues: the hold ends when the
    route returns (the answer is only queued then)."""
    from types import SimpleNamespace

    from fastapi import Request

    from ontheclock.league_copies import restored

    restorer = make(store, memory, clock)
    app = FastAPI()
    app.state.league_restorer = restorer
    ran = asyncio.Event()
    held_while_running: list[bool] = []

    @app.middleware("http")
    async def caller(request: Request, call_next: Any) -> Any:
        request.state.caller = SimpleNamespace(account=SimpleNamespace(id=1))
        return await call_next(request)

    @app.get("/x/{league_id}", dependencies=[restored(Kind.WAIVERS)])
    async def route(league_id: str) -> dict[str, str]:
        held_while_running.append(bool(restorer._asks))
        ran.set()
        return {"league": league_id}

    async def run() -> None:
        stuck = asyncio.Event()

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def never_reads(_: dict[str, Any]) -> None:
            await stuck.wait()

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/x/a",
            "raw_path": b"/x/a",
            "query_string": b"",
            "headers": [],
            "server": ("test", 80),
            "client": ("test", 1),
        }
        task = asyncio.create_task(app(scope, receive, never_reads))  # type: ignore[arg-type]
        await asyncio.wait_for(ran.wait(), 10)
        for _ in range(50):
            await asyncio.sleep(0.01)
            if not restorer._asks:
                break
        assert held_while_running == [True]
        assert not restorer._asks
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    asyncio.run(run())


def test_an_ask_that_never_ends_stops_holding_a_league_after_a_minute(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    restorer = make(store, memory, clock, memory_bytes=250 * MEMORY_PER_PAYLOAD_BYTE)

    async def run() -> None:
        await send(restorer, memory, 1, "a", Kind.WAIVERS, size=100)
        reading = restorer.reading(FastAPI(), 1, "a", (Kind.WAIVERS,))
        await reading.__aenter__()  # never exited: a stuck read
        clock.pass_(1)
        for account in (2, 3):
            await send(restorer, memory, account, "a", Kind.WAIVERS, size=100)
        assert ("account:1", "a") in memory.held  # busy: the others give way
        clock.pass_(61)
        await send(restorer, memory, 4, "a", Kind.WAIVERS, size=100)
        assert ("account:1", "a") not in memory.held

    asyncio.run(run())


def _on_file(store: LeagueCopies, people: Iterable[int], leagues: int = 1, size: int = 100) -> None:
    for account in people:
        for number in range(leagues):
            store.save(account, f"l{number}", Kind.WAIVERS, b"x" * size, NOW)


def test_leagues_being_read_never_pass_the_size_and_the_rest_wait_their_turn(
    store: LeagueCopies, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After a restart 20 accounts ask for each of their 10 leagues at once: memory (what is
    in it and what is being unpacked) never passes the size, and every answer is the league
    or a 503, never a missing league."""
    from fastapi import HTTPException

    from ontheclock import league_copies

    monkeypatch.setattr(league_copies, "RESERVE_WAIT_SECONDS", 3.0)
    people, leagues, size = 20, 10, 100
    _on_file(store, range(1, people + 1), leagues=leagues, size=size)
    limit = 12 * size * MEMORY_PER_PAYLOAD_BYTE
    memory = Memory()
    restorer = make(store, memory, clock, memory_bytes=limit)
    app = FastAPI()
    most = 0
    answers: list[str] = []
    real = memory.work

    async def work(app_: object, caller: str, copy: Copy, age: float) -> Apply:
        nonlocal most
        await asyncio.sleep(0)
        most = max(most, restorer.estimated_bytes() + restorer._inflight)
        return await real(app_, caller, copy, age)

    restorer._work = work

    async def one(account: int, league: str) -> None:
        try:
            async with restorer.reading(app, account, league, (Kind.WAIVERS,)):
                await asyncio.sleep(0.001)
                answers.append("ok" if (f"account:{account}", league) in memory.held else "404")
        except HTTPException as busy:
            answers.append(str(busy.status_code))

    async def run() -> None:
        await asyncio.gather(
            *[one(a, f"l{n}") for a in range(1, people + 1) for n in range(leagues)]
        )

    asyncio.run(run())
    assert len(answers) == people * leagues
    assert set(answers) <= {"ok", "503"}
    assert answers.count("ok") > 20
    assert most <= limit, (most, limit, answers.count("ok"))
    assert restorer._inflight == 0
    assert not restorer._restoring


def test_an_ask_that_finds_no_room_in_time_answers_503_and_leaves_the_file_as_it_was(
    store: LeagueCopies, memory: Memory, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi import HTTPException

    from ontheclock import league_copies

    monkeypatch.setattr(league_copies, "RESERVE_WAIT_SECONDS", 0.05)
    _on_file(store, range(1, 4))
    restorer = make(store, memory, clock, memory_bytes=100 * MEMORY_PER_PAYLOAD_BYTE)
    app = FastAPI()

    async def run() -> None:
        async with restorer.reading(app, 1, "l0", (Kind.WAIVERS,)):
            with pytest.raises(HTTPException) as busy:
                await ask(restorer, 2, "l0")
            assert busy.value.status_code == 503
            assert busy.value.headers == {"Retry-After": "5"}
            # A server's own read fails the same way: its reader counts it as not read.
            with pytest.raises(HTTPException):
                await ask(restorer, 3, "l0", background=True)
            assert ("account:2", "l0") not in memory.held
        await ask(restorer, 2, "l0")  # room again: it comes back from the file
        assert ("account:2", "l0") in memory.held
        assert restorer._inflight == 0

    asyncio.run(run())


def test_a_list_looks_at_each_league_in_turn_and_lets_it_go(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    _on_file(store, range(1, 2), leagues=6)
    restorer = make(store, memory, clock, memory_bytes=100 * MEMORY_PER_PAYLOAD_BYTE)
    seen: list[tuple[str, int]] = []

    async def run() -> None:
        def visit(league: str) -> None:
            seen.append((league, len(memory.held)))

        await restorer.restore(
            FastAPI(), 1, None, (Kind.WAIVERS,), exact=True, each=_Look(visit, [])
        )
        assert restorer._inflight == 0
        assert not memory.held
        assert restorer.in_memory() == 0
        # They are still on the file: a page for one of them brings it back.
        await ask(restorer, 1, "l2")
        assert ("account:1", "l2") in memory.held

    asyncio.run(run())
    assert sorted(league for league, _ in seen) == [f"l{n}" for n in range(6)]
    assert {count for _, count in seen} == {1}


async def _list(restorer: Restorer, account: int, unpacked: list[str]) -> list[object]:
    """What a list sees; ``unpacked`` collects the leagues it had to open."""

    def visit(league: str) -> str:
        unpacked.append(league)
        return f"facts of {league}"

    look = _Look(visit, [])
    await restorer.restore(FastAPI(), account, None, (Kind.WAIVERS,), exact=True, each=look)
    return sorted(look.found, key=str)


def test_a_list_opens_a_saved_league_once(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    _on_file(store, range(1, 2), leagues=3)
    restorer = make(store, memory, clock)
    unpacked: list[str] = []
    facts = [f"facts of l{n}" for n in range(3)]

    async def run() -> None:
        assert await _list(restorer, 1, unpacked) == facts
        assert sorted(unpacked) == ["l0", "l1", "l2"]
        unpacked.clear()
        assert await _list(restorer, 1, unpacked) == facts
        assert unpacked == []
        # A page brings one back and it is let go again: still remembered.
        await ask(restorer, 1, "l1")
        assert ("account:1", "l1") in memory.held
        # Saved again since (another process, or after it was let go): opened again.
        store.save(1, "l2", Kind.WAIVERS, b"y" * 100, datetime.now(UTC))
        assert await _list(restorer, 1, unpacked) == [facts[0], facts[2]]
        assert unpacked == ["l2"]
        unpacked.clear()
        # Gone from the file: no longer listed.
        store.drop(1, "l0", Kind.WAIVERS)
        assert await _list(restorer, 1, unpacked) == [facts[2]]
        assert unpacked == []
        restorer.forget(1)
        assert await _list(restorer, 1, unpacked) == []

    asyncio.run(run())


def test_what_a_list_remembers_goes_with_the_read(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    _on_file(store, range(1, 2), leagues=MAX_LEAGUES)
    restorer = make(store, memory, clock)

    async def run() -> None:
        await _list(restorer, 1, [])
        assert len(restorer._listed[1]) == MAX_LEAGUES
        # Each new league pushes the oldest out of the file.
        for number in range(3):
            store.save(1, f"new{number}", Kind.WAIVERS, b"x" * 100, datetime.now(UTC))
            await _list(restorer, 1, [])
            # What was pushed out is forgotten (the new one was never only on the file).
            assert len(restorer._listed[1]) == MAX_LEAGUES - number - 1

    asyncio.run(run())


def test_a_remembered_league_past_its_time_is_not_listed(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    _on_file(store, range(1, 2))
    later = [0.0]
    restorer = Restorer(
        store,
        memory.work,
        release=memory.release,
        clock=clock,
        wall=lambda: NOW.timestamp() + later[0],
    )

    async def run() -> None:
        assert await _list(restorer, 1, []) == ["facts of l0"]
        later[0] = KEEP_SECONDS[Kind.WAIVERS]
        unpacked: list[str] = []
        assert await _list(restorer, 1, unpacked) == []

    asyncio.run(run())


def test_only_so_many_of_an_accounts_asks_wait_for_their_turn(
    store: LeagueCopies, clock: Clock
) -> None:
    _on_file(store, range(1, 3))
    gate = asyncio.Event()

    async def slow(_: object, caller: str, copy: Copy, __: float) -> Apply:
        await gate.wait()
        return lambda: None

    restorer = Restorer(store, slow, clock=clock)

    async def run() -> None:
        first = asyncio.create_task(ask(restorer, 1, None))
        await asyncio.sleep(0)  # the first takes the account's turn
        assert restorer._locks[1].locked()
        waiting = [asyncio.create_task(ask(restorer, 1, None)) for _ in range(MAX_ASKS_WAITING)]
        await asyncio.sleep(0)
        with pytest.raises(HTTPException) as refused:
            await ask(restorer, 1, None)
        assert refused.value.status_code == 429
        # The server's own reads are not counted or refused, nor are other accounts.
        own = asyncio.create_task(ask(restorer, 1, None, background=True))
        other = asyncio.create_task(ask(restorer, 2, None))
        await asyncio.sleep(0)
        assert not own.done()
        assert not other.done()
        waiting.pop().cancel()  # a page that went away gives up its place
        await asyncio.sleep(0)
        again = asyncio.create_task(ask(restorer, 1, None))
        await asyncio.sleep(0)
        assert not again.done()
        gate.set()
        await asyncio.wait_for(asyncio.gather(first, own, other, again, *waiting), 5)
        assert restorer._queued == {}

    asyncio.run(run())


def _cut_off_ask(restorer: Restorer, account: int, league: str | None, wait: float) -> Any:
    async def go() -> None:
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(wait):
                await restorer.restore(FastAPI(), account, league, (Kind.WAIVERS,))

    return go()


def test_a_read_cut_off_while_it_waits_for_room_leaves_the_league_on_the_file(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    _on_file(store, range(1, 3))
    restorer = make(store, memory, clock, memory_bytes=100 * MEMORY_PER_PAYLOAD_BYTE)

    async def run() -> None:
        async with restorer.reading(FastAPI(), 1, "l0", (Kind.WAIVERS,)):
            await _cut_off_ask(restorer, 2, "l0", 0.05)  # an alert's time limit
            assert ("account:2", "l0") not in memory.held
        await ask(restorer, 2, "l0")  # the owner's own page still finds it
        assert ("account:2", "l0") in memory.held
        assert restorer._inflight == 0
        assert not restorer._restoring

    asyncio.run(run())


def test_a_read_cut_off_while_it_works_leaves_the_league_on_the_file(
    store: LeagueCopies, clock: Clock
) -> None:
    _on_file(store, range(1, 2), leagues=2)
    memory = Memory()
    restorer = make(store, memory, clock)
    slow = True

    async def work(app_: object, caller: str, copy: Copy, age: float) -> Apply:
        if slow:
            await asyncio.sleep(5)
        return await Memory.work(memory, app_, caller, copy, age)

    restorer._work = work

    async def run() -> None:
        nonlocal slow
        await _cut_off_ask(restorer, 1, None, 0.05)
        assert not memory.held
        slow = False
        await ask(restorer, 1, "l1")
        assert ("account:1", "l1") in memory.held
        await ask(restorer, 1, "l0")
        assert ("account:1", "l0") in memory.held
        assert restorer._inflight == 0

    asyncio.run(run())


def test_asks_that_need_several_reads_do_not_wait_for_each_other(
    store: LeagueCopies, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """10 people with 3 leagues each and room for 20: all answered (one after the other),
    none of them left waiting with part of what they need in hand."""
    from ontheclock import league_copies

    monkeypatch.setattr(league_copies, "RESERVE_WAIT_SECONDS", 5.0)
    _on_file(store, range(1, 11), leagues=3)
    memory = Memory()
    restorer = make(store, memory, clock, memory_bytes=20 * 100 * MEMORY_PER_PAYLOAD_BYTE)
    answers: list[int] = []

    async def one(account: int) -> None:
        try:
            async with restorer.reading(FastAPI(), account, None, (Kind.WAIVERS,)):
                await asyncio.sleep(0.01)
                assert len([1 for who, _ in memory.held if who == f"account:{account}"]) == 3
                answers.append(200)
        except HTTPException as busy:
            answers.append(busy.status_code)

    async def run() -> None:
        await asyncio.gather(*[one(account) for account in range(1, 11)])

    asyncio.run(run())
    assert answers == [200] * 10


def test_one_ask_bigger_than_the_whole_size_goes_in_alone(
    store: LeagueCopies, memory: Memory, clock: Clock
) -> None:
    _on_file(store, range(1, 2), leagues=5)
    restorer = make(store, memory, clock, memory_bytes=3 * 100 * MEMORY_PER_PAYLOAD_BYTE)

    async def run() -> None:
        async with restorer.reading(FastAPI(), 1, None, (Kind.WAIVERS,)):
            assert len(memory.held) == 5
        assert restorer._inflight == 0

    asyncio.run(run())


def test_the_alert_reader_counts_a_read_with_no_room_as_failed_not_missing(
    store: LeagueCopies, memory: Memory, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi import HTTPException as Http

    from ontheclock import league_copies

    monkeypatch.setattr(league_copies, "RESERVE_WAIT_SECONDS", 0.05)
    _on_file(store, range(1, 3))
    restorer = make(store, memory, clock, memory_bytes=100 * MEMORY_PER_PAYLOAD_BYTE)

    async def run() -> None:
        async with restorer.reading(FastAPI(), 1, "l0", (Kind.WAIVERS,)):
            with pytest.raises(Http):
                async with restorer.reading(FastAPI(), 2, "l0", (Kind.WAIVERS,), background=True):
                    pytest.fail("found no room, so nothing to read")

    asyncio.run(run())


def test_every_kind_of_read_is_taken_out_of_its_stores_when_it_is_let_go(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A read kept before the draft, or after the season, sits in the same stores as the
    kind it stands for: letting it go must empty them, not only count it as gone."""
    from ontheclock.api import (
        playoff_odds,
        powerrank,
        restore,
        rivalries,
        scouting,
        transactions,
        waivers,
    )

    seen: list[str] = []

    class Stores:
        def __init__(self, name: str) -> None:
            self.name = name

        def drop_league(self, *_: object, **__: object) -> None:
            seen.append(self.name)

        def drop_events(self, *_: object) -> None:
            seen.append(self.name)

        def drop_rules(self, *_: object) -> None:
            seen.append(self.name)

    for module, name in (
        (waivers, "get_espn_store_of"),
        (restore, "get_lineup_store_of"),
        (restore, "get_trade_store_of"),
        (transactions, "get_card_store_of"),
        (transactions, "get_change_store_of"),
        (powerrank, "get_store_of"),
        (playoff_odds, "get_odds_store_of"),
        (rivalries, "get_rivalry_store_of"),
        (scouting, "get_report_store_of"),
    ):
        monkeypatch.setattr(module, name, lambda _app, name=name: Stores(name))
    for kind in Kind:
        if kind in (Kind.PRACTICE, Kind.LAST_SEASON):  # the second is never in memory
            continue
        seen.clear()
        restore.release_league(FastAPI(), "account:1", "1", frozenset({kind}))
        assert seen, kind


def test_an_ask_waiting_its_turn_keeps_no_league_from_making_room(
    store: LeagueCopies, memory: Memory, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Person 1's league is in memory and they ask for it again behind an ask for another
    one that needs the room: the first ask gets it, the second waits and then gets its own."""
    from ontheclock import league_copies

    monkeypatch.setattr(league_copies, "RESERVE_WAIT_SECONDS", 0.3)
    _on_file(store, range(1, 2), leagues=2)
    restorer = make(store, memory, clock, memory_bytes=100 * MEMORY_PER_PAYLOAD_BYTE)
    app = FastAPI()

    async def one(league: str) -> None:
        async with restorer.reading(app, 1, league, (Kind.WAIVERS,)):
            assert ("account:1", league) in memory.held

    async def run() -> None:
        await one("l0")
        clock.pass_(RECENT_SECONDS + 1)
        await asyncio.gather(one("l1"), one("l0"))
        assert not restorer._asks

    asyncio.run(run())
