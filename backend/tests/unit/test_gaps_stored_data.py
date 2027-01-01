"""Edges of what the server keeps and clears away: data left by deleted accounts, files
moved aside as damaged, and making room on a nearly full disk."""

from __future__ import annotations

import asyncio
import os
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from ontheclock import disk_stores
from ontheclock.account_data import AccountDataHolders, forget_if_deleted
from ontheclock.accounts import AccountStore
from ontheclock.api.earlier_assets import is_asset_name
from ontheclock.damaged import (
    DataHealth,
    account_numbers,
    opened_or_replaced,
    recent_damage,
    remove_damaged,
)
from ontheclock.disk_stores import (
    EARLIER_KEPT_SECONDS,
    LOW_FREE_BYTES,
    DiskKeeper,
    disk_use,
    keeping,
    make_room,
)
from ontheclock.gone_accounts import forget_gone

# ------------------------------------------------------------- deleted accounts


class Gone:
    """An accounts file that says ``numbers`` are gone, out of ``living`` accounts."""

    def __init__(self, numbers: int, living: int) -> None:
        self.numbers = list(range(1, numbers + 1))
        self.living = living
        self.dropped: list[int] = []

    def gone(self, _: set[int]) -> list[int]:
        return self.numbers

    def __len__(self) -> int:
        return self.living

    def drop_gone(self, number: int) -> None:
        self.dropped.append(number)


@pytest.mark.parametrize(
    ("gone", "living", "removed"),
    [(0, 0, 0), (1, 0, 1), (20, 0, 20), (21, 0, 0), (21, 209, 0), (30, 300, 30), (31, 300, 0)],
)
def test_how_many_may_be_missing_at_once(
    tmp_path: Path, gone: int, living: int, removed: int
) -> None:
    """Twenty, or a tenth of the accounts where that is more."""
    accounts = Gone(gone, living)
    forgotten: list[int] = []
    holders = AccountDataHolders()

    def forget(number: int) -> int:
        forgotten.append(number)
        return 1

    holders.register("x", "x", count=lambda _: 0, forget=forget)
    path = tmp_path / "accounts.sqlite3"
    assert forget_gone(cast(AccountStore, accounts), holders, path) == removed
    assert forgotten == accounts.dropped == accounts.numbers[:removed]


def test_a_part_that_fails_is_named_and_the_rest_counted() -> None:
    holders = AccountDataHolders()

    def broken(_: int) -> int:
        raise OSError("disk")

    holders.register("a", "a", count=lambda _: 2, forget=lambda _: 2)
    holders.register("b", "b", count=lambda _: 1, forget=broken)
    holders.register("c", "c", count=lambda _: 0, forget=lambda _: 0)
    found = holders.forget(1)
    assert found.counts == {"a": 2}
    assert found.failed == ("b",)


@pytest.mark.parametrize("alive", [True, False])
def test_a_write_for_an_account_deleted_meanwhile_is_forgotten(tmp_path: Path, alive: bool) -> None:
    forgotten: list[int] = []
    holders = AccountDataHolders()

    def forget(number: int) -> int:
        forgotten.append(number)
        return 1

    holders.register("x", "x", count=lambda _: 0, forget=forget)
    with AccountStore(tmp_path / "accounts.sqlite3") as accounts:
        account = accounts.create("jake")[0]
        if not alive:
            accounts.delete("jake")
        app = SimpleNamespace(state=SimpleNamespace(accounts=accounts, account_data=holders))
        assert asyncio.run(forget_if_deleted(app, account)) is not alive
    assert forgotten == ([] if alive else [account.id])


# ------------------------------------------------------------- damaged files


def test_damage_counts_as_recent_for_a_week(tmp_path: Path) -> None:
    now = datetime(2027, 3, 8, 12, 0, tzinfo=UTC)
    (tmp_path / "notes.sqlite3.damaged-20270301T120000Z").write_bytes(b"x")
    assert recent_damage(tmp_path, now)
    assert not recent_damage(tmp_path, now + timedelta(seconds=1))


def test_removing_damaged_files_says_how_many(tmp_path: Path) -> None:
    assert remove_damaged(tmp_path) == 0
    for name in ("a.damaged-1", "b.damaged-2"):
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "a").write_bytes(b"x")
    assert remove_damaged(tmp_path) == 2
    assert [p.name for p in tmp_path.iterdir()] == ["a"]


def test_only_account_numbers_are_read_as_account_numbers(tmp_path: Path) -> None:
    """A row or a folder that isn't a number must not stop the server from starting."""
    with closing(sqlite3.connect(tmp_path / "followed.sqlite3")) as db, db:
        db.execute("CREATE TABLE followed (account)")
        db.executemany(
            "INSERT INTO followed VALUES (?)",
            [("account:3",), ("12",), (7,), ("operator",), (None,), ("account:x",)],
        )
    for name in ("5", "not-a-number", ".DS_Store"):
        (tmp_path / "espn-numbers" / name).mkdir(parents=True)
    assert account_numbers(tmp_path) == {3, 5, 7, 12}


def test_a_store_that_cannot_start_on_a_new_file_either_is_marked_off(tmp_path: Path) -> None:
    tries: list[int] = []

    def make() -> object:
        tries.append(1)
        if len(tries) == 1:
            raise sqlite3.DatabaseError("file is not a database")
        raise OSError("disk full")

    health = DataHealth()
    path = tmp_path / "notes.sqlite3"
    path.write_bytes(b"junk")
    assert opened_or_replaced(make, path, "notes", health) is None
    assert health.off == {"notes"}
    assert len(tries) == 2


def test_a_file_that_cannot_be_opened_is_skipped(tmp_path: Path) -> None:
    (tmp_path / "notes.sqlite3").mkdir()
    (tmp_path / "espn-numbers" / "4").mkdir(parents=True)
    assert account_numbers(tmp_path) == {4}


# ------------------------------------------------------------------ disk room


def full(monkeypatch: pytest.MonkeyPatch, free: list[int]) -> None:
    """The volume says it has ``free[0]`` bytes left, then ``free[1]``, and so on."""

    def usage(_: object) -> Any:
        now = free.pop(0) if len(free) > 1 else free[0]
        return SimpleNamespace(total=1_000_000_000, used=400_000_000, free=now)

    monkeypatch.setattr(shutil, "disk_usage", usage)


def script(folder: Path, name: str, age: float, now: float) -> Path:
    path = folder / name
    path.write_text("x")
    os.utime(path, (now - age, now - age))
    return path


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> float:
    now = 2_000_000_000.0
    monkeypatch.setattr(time, "time", lambda: now)
    return now


def test_only_old_scripts_go_and_only_while_room_is_short(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clock: float
) -> None:
    old = EARLIER_KEPT_SECONDS + 10
    oldest = script(tmp_path, "main-AAAAAAAA.js", old + 100, clock)
    newer = script(tmp_path, "main-BBBBBBBB.js", old, clock)
    young = script(tmp_path, "main-CCCCCCCC.js", EARLIER_KEPT_SECONDS, clock)
    other = script(tmp_path, "accounts.sqlite3", old, clock)
    assert is_asset_name(young.name)
    assert not is_asset_name(other.name)
    folder = tmp_path / "main-DDDDDDDD.js"
    folder.mkdir()
    os.utime(folder, (clock - old - 200, clock - old - 200))  # the oldest of all

    full(monkeypatch, [LOW_FREE_BYTES])
    assert make_room(tmp_path, tmp_path, None) == 0
    assert oldest.exists()

    # Short of room until the first file is gone: the oldest goes, the next one stays.
    full(monkeypatch, [LOW_FREE_BYTES - 1, LOW_FREE_BYTES - 1, LOW_FREE_BYTES])
    assert make_room(tmp_path, tmp_path, None) == 1
    assert not oldest.exists()
    assert newer.exists()

    full(monkeypatch, [0])
    assert make_room(tmp_path, tmp_path, None) == 1
    assert young.exists()
    assert other.exists()
    assert folder.is_dir()


@pytest.mark.parametrize("which", ["earlier", "kept"])
def test_a_server_with_only_one_of_the_two_clears_that_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clock: float, which: str
) -> None:
    old = script(tmp_path, "main-AAAAAAAA.js", EARLIER_KEPT_SECONDS + 10, clock)
    copies = [tmp_path / f"projections-{season}.json.gz" for season in (2026, 2027)]
    for copy in copies:
        copy.write_bytes(b"x")
    full(monkeypatch, [0])
    earlier = tmp_path if which == "earlier" else None
    assert make_room(tmp_path, earlier, tmp_path if which == "kept" else None) == 1
    assert old.exists() is (which == "kept")
    assert copies[0].exists() is (which == "earlier")
    assert copies[1].exists()


def test_the_count_gives_the_volume_in_megabytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    full(monkeypatch, [0])
    out = disk_use(tmp_path, {})
    assert (out["volumeMb"], out["volumeUsedMb"]) == (1000, 400)


def test_a_link_is_not_followed_by_the_count(tmp_path: Path) -> None:
    outside, data = tmp_path / "outside", tmp_path / "data"
    outside.mkdir()
    data.mkdir()
    (outside / "big").write_bytes(b"x" * 1_000_000)
    (data / "link").symlink_to(outside)
    assert sum(disk_stores.measure(data).values()) < 100_000


def test_the_keeper_clears_room_then_counts_again_and_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clock: float
) -> None:
    old = script(tmp_path, "main-AAAAAAAA.js", EARLIER_KEPT_SECONDS + 10, clock)
    full(monkeypatch, [0])
    monkeypatch.setattr(disk_stores, "EVERY_SECONDS", 0.01)
    keeper = DiskKeeper(tmp_path, earlier=tmp_path, kept=None, limits={})
    counts: list[int] = []
    count = keeper.count
    twice = threading.Event()

    def counted() -> None:
        count()
        counts.append(1)
        if len(counts) == 2:
            twice.set()

    monkeypatch.setattr(keeper, "count", counted)

    async def run() -> None:
        async with keeping(keeper):
            assert await asyncio.to_thread(twice.wait, 10)
        assert not [t for t in asyncio.all_tasks() if t.get_name() == "disk-use"]

    asyncio.run(run())
    assert not old.exists()
    assert keeper.shown is not None


def test_with_no_data_folder_there_is_nothing_to_keep() -> None:
    async def run() -> int:
        async with keeping(None):
            return len(asyncio.all_tasks())

    assert asyncio.run(run()) == 1
