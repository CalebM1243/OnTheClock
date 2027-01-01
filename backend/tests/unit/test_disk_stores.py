"""What is on the server's volume (issue #2170, docs/CAPACITY.md): counted by store,
cleared only of what can be made again."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import pytest

from ontheclock import disk_stores
from ontheclock.damaged import account_numbers
from ontheclock.disk_stores import STORES, claims, disk_use, make_room, measure
from tests.espn_helpers import espn_past_season
from tests.unit.test_league_imports import imports_api, new_account, share


def write(root: Path, path: str, size: int = 5000, age_days: float = 0.0) -> Path:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(b"x" * size)
    then = time.time() - age_days * 86_400
    os.utime(file, (then, then))
    return file


def on_disk(*paths: Path) -> int:
    return sum(p.lstat().st_blocks * 512 for p in paths)


def test_the_count_adds_up_to_the_real_files(tmp_path: Path) -> None:
    write(tmp_path, "accounts.sqlite3")
    write(tmp_path, "accounts.sqlite3-wal", 9000)
    write(tmp_path, "captures/players/nfl/a.json.gz", 20_000)
    write(tmp_path, "something-new.bin")
    used = measure(tmp_path)
    assert set(used) == {"accounts", "captures", "other"}
    assert sum(used.values()) == on_disk(*tmp_path.rglob("*"))


def test_a_missing_folder_holds_nothing(tmp_path: Path) -> None:
    assert measure(tmp_path / "gone") == {}


def test_a_file_that_goes_away_during_the_count_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(tmp_path, "accounts.sqlite3")
    going = write(tmp_path, "kept/players.json.gz")
    real = os.scandir

    def vanishing(folder):  # type: ignore[no-untyped-def]
        entries = list(real(folder))
        if any(e.name == going.name for e in entries):
            going.unlink()
        return entries

    # Undone here: pytest removes tmp_path with os.scandir too, as the test ends (#2349).
    with monkeypatch.context() as patch:
        patch.setattr(os, "scandir", vanishing)
        assert set(measure(tmp_path)) == {"accounts", "keptSleeper"}  # the folder stays


@pytest.mark.rule
def test_every_name_is_said_once() -> None:
    assert len({s.name for s in STORES}) == len(STORES)
    assert all(s.limit_mb > 0 for s in STORES)


@pytest.mark.rule
def test_every_database_of_a_persons_is_claimed(tmp_path: Path) -> None:
    """The list of files that hold account numbers grows with each new store."""
    from ontheclock import damaged

    for name, _ in damaged._QUERIES:
        assert claims(name) is not None, name
        assert claims(f"{name}-wal") is not None, name
    assert account_numbers(tmp_path) == set()


@pytest.mark.rule
def test_a_new_unclaimed_file_is_named_by_the_app(tmp_path: Path, fake_sleeper: object) -> None:
    """The app with its stores on: everything it writes has an entry. A file no entry
    claims fails this, by name."""
    data = tmp_path
    with imports_api(
        data,
        captures_dir=data / "captures",
        kept_dir=data / "kept",
        rewind_dir=data / "rewind",
        earlier_assets_dir=data / "earlier_assets",
        own_week_dir=data / "own_week",
    ) as api:
        key = new_account(api)
        share(api, key, seasons=[espn_past_season("2025")])
        for path in ("/healthz", "/api/v1/notes", "/api/v1/account"):
            api.get(path, headers=key)
        written = [p.relative_to(data).as_posix() for p in data.rglob("*") if p.is_file()]
    assert written
    assert [p for p in written if claims(p) is None] == []


def test_the_health_shows_each_store_and_never_counts_in_the_request(
    tmp_path: Path, fake_sleeper: object
) -> None:
    with imports_api(tmp_path) as api:
        keeper = api.app.state.disk_keeper  # type: ignore[attr-defined]
        keeper.count()
        body = api.get("/healthz").json()
        stores = body["diskUse"]["stores"]
        assert stores["accounts"]["usedMb"] >= 0
        assert stores["accounts"]["limitMb"] == 20
        write(tmp_path, "new-thing.bin", 2_000_000)
        assert api.get("/healthz").json()["diskUse"] == body["diskUse"]
        keeper.count()
        assert api.get("/healthz").json()["diskUse"]["stores"]["other"]["usedMb"] >= 2


def test_the_sum_and_the_volume_are_both_said(tmp_path: Path) -> None:
    write(tmp_path, "captures/a", 3_000_000)
    said = disk_use(tmp_path, {"captures": 7})
    assert said["totalMb"] == pytest.approx(3.0, abs=0.1)
    captures = said["stores"]["captures"]  # type: ignore[index]
    assert captures["limitMb"] == 7
    assert captures["usedMb"] == pytest.approx(3.0, abs=0.1)
    assert said["volumeMb"]
    assert said["volumeUsedMb"]


class Volume:
    """A disk that is short until enough files are gone."""

    def __init__(self, root: Path, goal: int) -> None:
        self.root, self.goal = root, goal

    def usage(self, _: Path):  # type: ignore[no-untyped-def]
        files = sum(1 for p in self.root.rglob("*") if p.is_file())
        short = files > self.goal
        free = disk_stores.LOW_FREE_BYTES + (-1 if short else 1)
        return shutil._ntuple_diskusage(500_000_000, 0, free)


def stocked(root: Path) -> list[Path]:
    return [
        write(root, "earlier_assets/a-1.js", age_days=5),
        write(root, "earlier_assets/b-1.js", age_days=3),
        write(root, "earlier_assets/c-1.js", age_days=1),
        write(root, "kept/projections-2025.json.gz"),
        write(root, "kept/projections-2026.json.gz"),
        write(root, "kept/players.json.gz"),
        write(root, "captures/x.json.gz", age_days=30),
        write(root, "espn-numbers/1/w.json.gz", age_days=30),
        write(root, "accounts.sqlite3", age_days=30),
    ]


@pytest.mark.parametrize(("goes", "gone"), [(1, ["a-1.js"]), (2, ["a-1.js", "b-1.js"])])
def test_short_of_room_the_oldest_scripts_go_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, goes: int, gone: list[str]
) -> None:
    files = stocked(tmp_path)
    monkeypatch.setattr(shutil, "disk_usage", Volume(tmp_path, len(files) - goes).usage)
    assert make_room(tmp_path, tmp_path / "earlier_assets", tmp_path / "kept") == goes
    assert [p.name for p in files if not p.exists()] == gone


def test_only_what_can_be_made_again_ever_goes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = stocked(tmp_path)
    monkeypatch.setattr(shutil, "disk_usage", Volume(tmp_path, 0).usage)
    make_room(tmp_path, tmp_path / "earlier_assets", tmp_path / "kept")
    assert [p.name for p in files if not p.exists()] == [
        "a-1.js",
        "b-1.js",
        "projections-2025.json.gz",
    ]


def test_with_room_nothing_goes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    files = stocked(tmp_path)
    monkeypatch.setattr(shutil, "disk_usage", Volume(tmp_path, 99).usage)
    assert make_room(tmp_path, tmp_path / "earlier_assets", tmp_path / "kept") == 0
    assert all(p.exists() for p in files)
