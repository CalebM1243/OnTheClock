"""Dated copies of Sleeper's season projections (``adapters/sleeper/snapshots.py``)."""

from __future__ import annotations

import asyncio
import copy
import gzip
import json
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from ontheclock import cli, sleeper_cli
from ontheclock.adapters.sleeper import snapshots
from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.adapters.sleeper.snapshots import (
    MIN_ROWS,
    Entry,
    SnapshotError,
    SnapshotStore,
    content_hash,
    in_window,
    parse_window,
    summarize,
    take_snapshots,
)
from tests.conftest import FakeSleeperAPI

JULY = datetime(2027, 7, 20, 9, 0, tzinfo=UTC)


def payload(rows: int = 150, *, season: str = "2027", bump: float = 0.0) -> list[dict[str, Any]]:
    """Made-up rows of the payload's shape: every third has projected points, every
    fourth a real ADP (the rest Sleeper's 999)."""
    out = []
    for n in range(rows):
        stats: dict[str, Any] = {"adp_ppr": 10.0 + n if n % 4 == 0 else 999.0}
        if n % 3 == 0:
            stats |= {"pts_ppr": 200.0 - n + bump, "pts_std": 150.0 - n, "rec": 50.0}
        out.append(
            {
                "player_id": str(1000 + n),
                "stats": stats,
                "player": {"first_name": "Made", "last_name": f"Up{n}", "position": "WR"},
                "company": "madeup",
                "category": "proj",
                "season": season,
                "week": None,
                "updated_at": 1_814_000_000_000 + n,
            }
        )
    return out


class Reader:
    """Stands in for the Sleeper client: answers from a dict, counts calls."""

    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.calls: list[str] = []

    async def get_raw_season_projections(self, season: str) -> Any:
        self.calls.append(season)
        answer = self.answers[season]
        if isinstance(answer, BaseException):
            raise answer
        return copy.deepcopy(answer)


class Hangs:
    async def get_raw_season_projections(self, season: str) -> Any:
        await asyncio.Event().wait()  # never answers


# ------------------------------------------------------------------------- payload


def test_a_payload_is_counted() -> None:
    summary = summarize(payload(150))
    assert (summary.rows, summary.projected, summary.with_adp) == (150, 50, 38)
    assert summary.payload_season == "2027"
    assert summary.latest_update == datetime.fromtimestamp(1_814_000_000_149 / 1000, tz=UTC)


@pytest.mark.parametrize(
    ("raw", "problem"),
    [
        ({"error": "moved"}, "expected a list"),
        (None, "expected a list"),
        (payload(MIN_ROWS - 1), "rows"),
        ([*payload(MIN_ROWS), {"stats": {}}], "not projection rows"),
    ],
)
def test_what_is_not_a_payload_is_refused(raw: Any, problem: str) -> None:
    with pytest.raises(SnapshotError, match=problem):
        summarize(raw)


def test_the_hash_ignores_key_order() -> None:
    raw = payload(MIN_ROWS)
    reordered = [dict(reversed(list(row.items()))) for row in raw]
    assert content_hash(raw) == content_hash(reordered)
    assert content_hash(raw) != content_hash(payload(MIN_ROWS, bump=1.0))


# --------------------------------------------------------------------------- window


def test_windows() -> None:
    assert parse_window("07-01:09-15") == ("07-01", "09-15")
    assert parse_window("02-29:03-01") == ("02-29", "03-01")
    for bad in ("07-01", "7-1:9-15", "07-01:13-01", "07-32:08-01", "a:b", "07-01:08-01:09-01"):
        with pytest.raises(ValueError, match="window"):
            parse_window(bad)
    window = ("07-01", "09-15")
    assert in_window(date(2027, 7, 1), window)
    assert in_window(date(2027, 9, 15), window)
    assert not in_window(date(2027, 6, 30), window)
    assert not in_window(date(2027, 9, 16), window)
    wraps = ("12-01", "01-31")
    assert in_window(date(2027, 12, 25), wraps)
    assert in_window(date(2028, 1, 5), wraps)
    assert not in_window(date(2028, 2, 1), wraps)


# ---------------------------------------------------------------------------- store


def test_a_payload_is_kept_once_and_unchanged_days_are_recorded(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    first = store.record("2027", payload(), JULY)
    assert first.status == "saved"
    assert first.file == "projections/2027/20270720T090000Z.json.gz"
    with gzip.open(tmp_path / first.file, "rt", encoding="utf-8") as handle:
        assert json.load(handle) == payload()

    same = store.record("2027", payload(), JULY + timedelta(days=1))
    assert (same.status, same.file, same.sha256) == ("unchanged", first.file, first.sha256)
    assert len(list((tmp_path / "projections" / "2027").iterdir())) == 1

    moved = store.record("2027", payload(bump=2.0), JULY + timedelta(days=2))
    assert moved.status == "saved"
    assert moved.file != first.file
    assert [e.status for e in store.entries("2027")] == ["saved", "unchanged", "saved"]
    assert store.entries("2026") == []
    assert not list(tmp_path.rglob("*.part"))


def test_the_manifest_reads_back_what_was_written(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    entry = store.record("2027", payload(), JULY)
    assert store.entries() == [entry]
    assert Entry.from_json(entry.to_json()) == entry
    assert store.load(entry) == payload()


@pytest.mark.parametrize(
    "line",
    [
        "not json",
        "{}",
        '{"takenAt": "2027-07-20T09:00:00", "season": "2027", "status": "saved",'
        ' "sha256": "x", "file": "f", "rows": 1, "projected": 1, "withAdp": 1}',
        '{"takenAt": "2027-07-20T09:00:00+00:00", "season": "27", "status": "saved",'
        ' "sha256": "x", "file": "f", "rows": 1, "projected": 1, "withAdp": 1}',
        '{"takenAt": "2027-07-20T09:00:00+00:00", "season": "2027", "status": "lost",'
        ' "sha256": "x", "file": "f", "rows": 1, "projected": 1, "withAdp": 1}',
    ],
)
def test_a_bad_manifest_line_is_an_error_not_a_guess(tmp_path: Path, line: str) -> None:
    (tmp_path / "manifest.jsonl").write_text(line + "\n")
    with pytest.raises(SnapshotError, match="manifest"):
        SnapshotStore(tmp_path).entries()


def test_a_line_cut_off_by_a_crash_is_ignored_and_cut(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    first = store.record("2027", payload(), JULY)
    manifest = tmp_path / "manifest.jsonl"
    fragment = '{"takenAt": "2027-07-21T09:00:00+00:00", "seas'
    with manifest.open("a", encoding="utf-8") as handle:
        handle.write(fragment)  # the run died here, before the newline

    reader = SnapshotStore(tmp_path)
    assert reader.entries() == [first]
    assert reader.cut_off_line == fragment

    second = reader.record("2027", payload(bump=1.0), JULY + timedelta(days=2))
    assert manifest.read_text(encoding="utf-8") == first.to_json() + "\n" + second.to_json() + "\n"
    fresh = SnapshotStore(tmp_path)
    assert fresh.entries() == [first, second]
    assert fresh.cut_off_line is None


def test_a_whole_line_that_only_lost_its_newline_is_kept(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    first = store.record("2027", payload(), JULY)
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text(first.to_json(), encoding="utf-8")
    second = store.record("2027", payload(bump=1.0), JULY + timedelta(days=1))
    assert SnapshotStore(tmp_path).entries() == [first, second]
    assert store.cut_off_line is None


def test_a_bad_line_before_the_end_is_still_an_error(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    first = store.record("2027", payload(), JULY)
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text("not json\n" + first.to_json(), encoding="utf-8")
    with pytest.raises(SnapshotError, match="bad manifest line"):
        store.entries()
    # A bad last line that ends in a newline was written whole: damage, not a crash.
    manifest.write_text(first.to_json() + "\nnot json\n", encoding="utf-8")
    with pytest.raises(SnapshotError, match="bad manifest line"):
        store.entries()


def test_a_last_line_too_long_to_be_one_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(snapshots, "MAX_LINE_BYTES", 10)
    store = SnapshotStore(tmp_path)
    (tmp_path / "manifest.jsonl").write_text("x" * 50, encoding="utf-8")
    with pytest.raises(SnapshotError, match="too long"):
        store.record("2027", payload(), JULY)


def test_a_data_file_is_on_disk_before_it_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    synced: list[str] = []
    real_fsync = os.fsync

    def fsync(fd: int) -> None:
        synced.append(os.readlink(f"/proc/self/fd/{fd}") if Path("/proc/self/fd").exists() else "?")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", fsync)
    SnapshotStore(tmp_path).record("2027", payload(), JULY)
    assert len(synced) == 2  # the data file, then the manifest
    if synced[0] != "?":
        assert synced[0].endswith(".json.gz.part")
        assert synced[1].endswith("manifest.jsonl")


def test_as_of_gives_what_sleeper_served_at_that_moment(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    early = store.record("2027", payload(), JULY)
    store.record("2027", payload(), JULY + timedelta(days=1))  # unchanged
    late = store.record("2027", payload(bump=1.0), JULY + timedelta(days=30))
    assert store.as_of("2027", JULY - timedelta(seconds=1)) is None
    assert store.as_of("2027", JULY) == early
    on_day_two = store.as_of("2027", JULY + timedelta(days=2))
    assert on_day_two is not None
    assert on_day_two.file == early.file
    assert store.as_of("2027", JULY + timedelta(days=40)) == late
    assert store.load(on_day_two) == payload()


def test_a_changed_or_misplaced_file_is_refused(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    entry = store.record("2027", payload(), JULY)
    with gzip.open(tmp_path / entry.file, "wt", encoding="utf-8") as handle:
        json.dump(payload(bump=5.0), handle)
    with pytest.raises(SnapshotError, match="hash"):
        store.load(entry)
    outside = Entry(**{**entry.__dict__, "file": "../elsewhere.json.gz"})
    with pytest.raises(SnapshotError, match="outside"):
        store.load(outside)


def test_a_season_holds_a_bounded_number_of_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(snapshots, "MAX_SAVED_PER_SEASON", 2)
    store = SnapshotStore(tmp_path)
    store.record("2027", payload(bump=1.0), JULY)
    store.record("2027", payload(bump=2.0), JULY + timedelta(days=1))
    with pytest.raises(SnapshotError, match="already has 2"):
        store.record("2027", payload(bump=3.0), JULY + timedelta(days=2))
    # The same payload again is still recorded: it writes no file.
    assert store.record("2027", payload(bump=2.0), JULY + timedelta(days=3)).status == "unchanged"


def test_times_must_say_their_zone(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="zone"):
        SnapshotStore(tmp_path).record("2027", payload(), datetime(2027, 7, 20))  # noqa: DTZ001


def test_one_run_at_a_time(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    with store.locked(), pytest.raises(SnapshotError, match="in progress"):  # noqa: SIM117
        with store.locked():
            pass
    assert not (tmp_path / ".snapshot.lock").exists()
    # A lock left by a run that died is taken over once it is old.
    (tmp_path / ".snapshot.lock").write_text("123")
    old = (datetime.now(UTC) - timedelta(hours=2)).timestamp()
    os.utime(tmp_path / ".snapshot.lock", (old, old))
    with store.locked():
        pass
    assert not (tmp_path / ".snapshot.lock").exists()


def test_a_lock_moved_aside_while_fresh_is_put_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Two runs saw the same stale lock; the other one moved it and made a new lock
    # before this one moved what it thought was the stale one.
    lock = tmp_path / ".snapshot.lock"
    lock.write_text("theirs", encoding="utf-8")
    answers = iter([True, False])  # stale when first looked at, fresh once moved
    monkeypatch.setattr(snapshots, "_stale", lambda _path: next(answers))
    with pytest.raises(SnapshotError, match="in progress"), SnapshotStore(tmp_path).locked():
        pass
    assert lock.read_text(encoding="utf-8") == "theirs"
    assert [p.name for p in tmp_path.iterdir()] == [".snapshot.lock"]


def test_a_run_whose_lock_was_taken_over_leaves_the_new_lock(tmp_path: Path) -> None:
    lock = tmp_path / ".snapshot.lock"
    with SnapshotStore(tmp_path).locked():
        lock.write_text("another run", encoding="utf-8")
    assert lock.read_text(encoding="utf-8") == "another run"


# -------------------------------------------------------------------------- the job


async def test_outside_the_window_nothing_is_fetched(tmp_path: Path) -> None:
    reader = Reader({"2027": payload()})
    june = datetime(2027, 6, 30, 23, 0, tzinfo=UTC)
    results = await take_snapshots(reader, SnapshotStore(tmp_path), ["2027"], june)
    assert [r.status for r in results] == ["outside window"]
    assert reader.calls == []
    assert SnapshotStore(tmp_path).entries() == []
    # Unless the window is turned off.
    results = await take_snapshots(reader, SnapshotStore(tmp_path), ["2027"], june, window=None)
    assert [r.status for r in results] == ["saved"]


async def test_a_season_is_fetched_at_most_once_per_gap(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    reader = Reader({"2027": payload()})
    assert [r.status for r in await take_snapshots(reader, store, ["2027"], JULY)] == ["saved"]
    later = JULY + timedelta(hours=19)
    results = await take_snapshots(reader, store, ["2027", "2027"], later)
    assert [r.status for r in results] == ["too soon"]
    assert reader.calls == ["2027"]
    next_day = JULY + timedelta(hours=24)
    assert [r.status for r in await take_snapshots(reader, store, ["2027"], next_day)] == [
        "unchanged"
    ]
    assert reader.calls == ["2027", "2027"]


async def test_a_bad_answer_keeps_nothing_and_does_not_stop_the_next_season(
    tmp_path: Path,
) -> None:
    store = SnapshotStore(tmp_path)
    reader = Reader({"2027": {"error": "moved"}, "2028": payload(season="2028")})
    results = await take_snapshots(reader, store, ["2027", "2028"], JULY)
    assert [(r.season, r.status) for r in results] == [("2027", "failed"), ("2028", "saved")]
    assert "expected a list" in results[0].detail
    assert [e.season for e in store.entries()] == ["2028"]
    # A failure is not a check: the next run tries again.
    reader.answers["2027"] = payload()
    retry = await take_snapshots(reader, store, ["2027"], JULY + timedelta(minutes=5))
    assert [r.status for r in retry] == ["saved"]


async def test_an_error_from_sleeper_is_reported(tmp_path: Path) -> None:
    reader = Reader({"2027": RuntimeError("Sleeper returned HTTP 503")})
    (result,) = await take_snapshots(reader, SnapshotStore(tmp_path), ["2027"], JULY)
    assert (result.status, result.detail) == ("failed", "RuntimeError: Sleeper returned HTTP 503")


async def test_a_fetch_that_never_answers_is_given_up(tmp_path: Path) -> None:
    (result,) = await take_snapshots(
        Hangs(), SnapshotStore(tmp_path), ["2027"], JULY, timeout_seconds=0.05
    )
    assert (result.status, result.detail) == ("failed", "no answer within 0.05 s")
    assert not (tmp_path / ".snapshot.lock").exists()


async def test_arguments_are_checked(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    reader = Reader({})
    with pytest.raises(ValueError, match="no seasons"):
        await take_snapshots(reader, store, [], JULY)
    with pytest.raises(ValueError, match="not a season"):
        await take_snapshots(reader, store, ["27"], JULY)
    with pytest.raises(ValueError, match="zone"):
        await take_snapshots(reader, store, ["2027"], datetime(2027, 7, 20))  # noqa: DTZ001
    assert reader.calls == []


# ------------------------------------------------------------------------------ cli


def serve(fake: FakeSleeperAPI, body: Any) -> list[httpx.URL]:
    seen: list[httpx.URL] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        return httpx.Response(200, json=body)

    fake.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        side_effect=answer
    )
    return seen


def test_the_command_keeps_a_copy_and_lists_it(
    fake_sleeper: FakeSleeperAPI,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sleeper_cli, "_snapshot_now", lambda: JULY)
    seen = serve(fake_sleeper, payload())
    out = tmp_path / "snapshots"
    assert cli.main(["sleeper", "snapshot", "--out", str(out)]) == 0
    assert capsys.readouterr().out == (
        "2027: saved (150 rows, 50 projected, 38 with ADP, "
        "new file projections/2027/20270720T090000Z.json.gz)\n"
    )
    assert [url.path for url in seen] == ["/projections/nfl/2027"]

    # Again the same day: nothing fetched.
    assert cli.main(["sleeper", "snapshot", "--out", str(out)]) == 0
    assert capsys.readouterr().out.startswith("2027: too soon (last checked 2027-07-20 09:00")
    assert len(seen) == 1

    assert cli.main(["sleeper", "snapshot", "--out", str(out), "--list"]) == 0
    listed = capsys.readouterr().out
    assert listed.startswith("2027-07-20 09:00 UTC  2027  saved      150 rows, 50 projected")
    assert listed.rstrip().endswith("projections/2027/20270720T090000Z.json.gz")


def test_the_command_respects_the_window_and_reports_failures(
    fake_sleeper: FakeSleeperAPI,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    december = datetime(2026, 12, 12, 5, 0, tzinfo=UTC)
    monkeypatch.setattr(sleeper_cli, "_snapshot_now", lambda: december)
    seen = serve(fake_sleeper, {"error": "moved"})
    out = tmp_path / "snapshots"
    assert cli.main(["sleeper", "snapshot", "--out", str(out), "--season", "2027"]) == 0
    assert capsys.readouterr().out == "2027: outside window (07-01 to 09-15)\n"
    assert seen == []

    args = ["sleeper", "snapshot", "--out", str(out), "--season", "2027", "--any-date"]
    assert cli.main(args) == 1
    assert capsys.readouterr().out.startswith("2027: failed (expected a list")

    assert cli.main(["sleeper", "snapshot", "--out", str(out), "--list"]) == 0
    assert capsys.readouterr().out == f"no snapshots in {out}\n"


def test_the_command_notes_a_cut_off_manifest_line(
    fake_sleeper: FakeSleeperAPI,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sleeper_cli, "_snapshot_now", lambda: JULY)
    serve(fake_sleeper, payload())
    out = tmp_path / "snapshots"
    out.mkdir()
    (out / "manifest.jsonl").write_text('{"takenAt": "2027-07-19T09:00:00+00:00", "sea')
    assert cli.main(["sleeper", "snapshot", "--out", str(out)]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[0].startswith("2027: saved (150 rows")
    assert printed[1].startswith('note: ignored a cut-off last manifest line: \'{"takenAt"')
    assert len(SnapshotStore(out).entries()) == 1


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--window", "7-1:9-15"], "snapshot: window must look like"),
        (["--min-hours", "-1"], "--min-hours must be between"),
        (["--season", "27", "--any-date"], "snapshot: not a season"),
    ],
)
def test_the_command_checks_its_arguments(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, extra: list[str], message: str
) -> None:
    seen = serve(fake_sleeper, payload())
    with pytest.raises(SystemExit, match=message):
        cli.main(["sleeper", "snapshot", "--out", str(tmp_path), *extra])
    assert seen == []
