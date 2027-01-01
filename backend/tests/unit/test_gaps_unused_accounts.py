"""Edges of removing unused accounts (issue #1350) that the first tests didn't hold:
the exact times, what the watch writes down after it lost sight, and an account that
comes back while the day's removals are under way."""

from __future__ import annotations

import asyncio
import shutil
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from ontheclock import unused_accounts
from ontheclock.account_data import AccountDataHolders
from ontheclock.unused_accounts import (
    MIN_DAYS,
    NEVER,
    Outcome,
    check,
    due_at_once,
)
from tests.unit.test_unused_accounts import DAYS, START, World, sql


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    made = World(tmp_path / "accounts.sqlite3")
    made.keep_busy()
    made.check()
    yield made
    made.store.close()


def state(world: World) -> tuple[object, object]:
    found = world.store.unused_state()
    assert found is not None
    return found


@pytest.mark.parametrize(
    ("total", "most"), [(0, 1), (1, 1), (10, 1), (19, 1), (20, 2), (95, 9), (200, 20)]
)
def test_a_tenth_may_be_due_together_and_always_one(total: int, most: int) -> None:
    assert due_at_once(total) == most


def test_fewer_days_than_a_league_year_are_refused_by_the_check_itself(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 1)
    world.clock.now += timedelta(days=1)
    assert world.check(days=MIN_DAYS - 1) == Outcome("cannot")
    assert world.has(account)
    assert world.forgotten == []
    assert world.check(days=MIN_DAYS) == Outcome("done", 1)


def test_nothing_without_the_list_of_what_is_kept_for_an_account(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 1)
    world.clock.now += timedelta(days=1)
    outcome = asyncio.run(check(world.store, None, DAYS, notify=world.notify))
    assert outcome == Outcome("cannot")
    assert world.has(account)


def test_the_check_runs_without_phone_alerts(world: World) -> None:
    account = world.signup()
    for _ in range(DAYS):
        world.clock.now += timedelta(days=1)
        for busy in world.busy:
            world.store.note_use(busy)
        outcome = asyncio.run(check(world.store, world.holders, DAYS))
        assert outcome.status == "done"
    assert not world.has(account)


@pytest.mark.parametrize(
    ("after", "status"),
    [
        (timedelta(0), "waiting"),
        (timedelta(hours=19, minutes=59), "waiting"),
        (timedelta(hours=20), "done"),
        (timedelta(hours=72), "done"),
        (timedelta(hours=72, seconds=1), "gap"),
    ],
)
def test_what_counts_as_the_next_day(world: World, after: timedelta, status: str) -> None:
    world.clock.now += after
    assert world.check().status == status


def test_a_clock_back_by_an_hour_is_still_a_wrong_clock(world: World) -> None:
    """No visit is a day ahead here: only the check's own last time shows it."""
    world.days(3)
    world.clock.now -= timedelta(hours=1)
    assert world.check() == Outcome("clock")
    assert state(world) == (world.clock.now, world.clock.now)


@pytest.mark.parametrize(
    ("ahead", "status"),
    [(timedelta(days=1), "done"), (timedelta(days=1, seconds=1), "clock")],
)
def test_how_far_ahead_a_visit_may_be(world: World, ahead: timedelta, status: str) -> None:
    world.clock.now += timedelta(days=1)
    seen = (world.clock.now + ahead).isoformat()
    sql(world, "UPDATE accounts SET last_seen_at = ? WHERE id = ?", seen, world.busy[0])
    assert world.check().status == status


@pytest.mark.parametrize(("days_off", "starts_again"), [(4, False), (30, False), (31, True)])
def test_only_a_month_without_checks_starts_everyones_time_again(
    world: World, days_off: int, starts_again: bool
) -> None:
    since, _ = state(world)
    world.clock.now += timedelta(days=days_off)
    assert world.check() == Outcome("gap")
    assert state(world) == (world.clock.now if starts_again else since, world.clock.now)


def test_the_first_watch_counts_the_time_already_unused(tmp_path: Path) -> None:
    world = World(tmp_path / "accounts.sqlite3")
    world.signup()
    assert world.check() == Outcome("started")
    assert state(world)[0] == NEVER
    world.store.close()


def test_a_copy_from_before_the_watch_does_not_pass_for_a_first_start(tmp_path: Path) -> None:
    world = World(tmp_path / "accounts.sqlite3")
    world.keep_busy()
    world.signup()
    world.store.close()
    shutil.copy(world.path, tmp_path / "old")
    world.store = world.open()
    world.check()
    world.store.close()
    for suffix in ("-wal", "-shm"):
        world.path.with_name(world.path.name + suffix).unlink(missing_ok=True)
    shutil.copy(tmp_path / "old", world.path)
    world.store = world.open()
    world.clock.now += timedelta(days=DAYS)
    # Nobody has been seen since the copy, so only the note beside the file can tell.
    assert unused_accounts.would_be_removed(world.store, DAYS) == 0
    assert world.check() == Outcome("started")
    assert state(world) == (world.clock.now, world.clock.now)
    world.store.close()


def test_after_an_older_file_is_put_back_the_watch_carries_on_the_next_day(
    tmp_path: Path,
) -> None:
    world = World(tmp_path / "accounts.sqlite3")
    world.keep_busy()
    account = world.signup()
    world.check()
    world.days(DAYS - 20)
    assert world.notices == [account]
    world.store.close()
    shutil.copy(world.path, tmp_path / "old")
    world.store = world.open()
    world.days(3)
    world.store.close()
    for suffix in ("-wal", "-shm"):
        world.path.with_name(world.path.name + suffix).unlink(missing_ok=True)
    shutil.copy(tmp_path / "old", world.path)
    world.store = world.open()
    world.clock.now += timedelta(days=1)
    assert world.check() == Outcome("gap")
    assert state(world) == (world.clock.now, world.clock.now)
    assert world.store.unused_watch()[account] == (0, True)  # told once is enough
    assert world.day() == Outcome("done")
    assert world.notices == [account]
    world.store.close()


def test_the_admin_count_includes_an_account_due_in_exactly_a_month(tmp_path: Path) -> None:
    world = World(tmp_path / "accounts.sqlite3")
    world.signup()
    world.check()
    world.clock.now = START + timedelta(days=DAYS - 30)
    assert unused_accounts.would_be_removed(world.store, DAYS) == 1
    world.clock.now -= timedelta(seconds=1)
    assert unused_accounts.would_be_removed(world.store, DAYS) == 0
    world.store.close()


def test_someone_who_comes_back_during_the_removals_keeps_everything(world: World) -> None:
    world.keep_busy(0)
    world.busy = [world.signup(f"more{n}@example.com") for n in range(20)]
    world.busy += [a.id for a in world.store.accounts() if a.name.startswith("busy")]
    first, second = world.signup(), world.signup()

    def forget(account_id: int) -> int:
        if account_id == first:
            world.store.note_use(second)  # a visit while the first is being removed
        return 0

    world.holders.register("visit", "visit", count=lambda _: 0, forget=forget)
    world.days(DAYS - 1)
    assert world.day() == Outcome("done", 1)
    assert not world.has(first)
    assert world.has(second)
    assert second not in world.forgotten


def test_a_part_that_fails_is_not_counted_as_a_removal(world: World) -> None:
    account = world.signup()

    def forget(_: int) -> int:
        raise OSError("disk")

    holders: AccountDataHolders = world.holders
    holders.register("other", "other", count=lambda _: 0, forget=forget)
    outcomes = world.days(DAYS)
    assert outcomes[-1] == Outcome("done", 0)
    assert world.has(account)


def test_checks_counted_early_remove_nobody_before_their_time(world: World) -> None:
    """A check every twenty hours reaches thirty of them in twenty-five days."""
    account = world.signup()
    end = world.clock.now + timedelta(days=DAYS) - timedelta(hours=20)
    while world.clock.now + timedelta(hours=20) <= end:
        world.clock.now += timedelta(hours=20)
        for busy in world.busy:
            world.store.note_use(busy)
        world.check()
    assert world.has(account)
    assert world.store.unused_watch()[account][0] > unused_accounts.CHECKS_NEEDED


def test_long_unused_still_takes_thirty_checks_in_a_row(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 2)
    world.clock.now += timedelta(days=5)  # the count starts again, the time unused doesn't
    assert world.check() == Outcome("gap")
    world.days(unused_accounts.CHECKS_NEEDED - 1)
    assert world.has(account)
    assert world.day() == Outcome("done", 1)
