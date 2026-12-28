"""The weekly copy of next season's draft list (issue #2260). Made-up players."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.board import early_picks, snapshots
from ontheclock.board.adp_history import AdpHistory
from ontheclock.board.early_picks import (
    EARLY_FILE,
    KEEP_PLAYERS,
    MAX_WEEKS,
    EarlyPicks,
)
from ontheclock.board.snapshots import AdpSnapshotLoop
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sessions import advice as advice_module
from tests.conftest import FakeSleeperAPI

MONDAY = date(2027, 1, 4)


def row(pid: int, **stats: float) -> SleeperStatRow:
    return SleeperStatRow.model_validate({"player_id": str(pid), "stats": stats})


ROWS = [row(1, adp_ppr=1.5, adp_2qb=4.0), row(2, adp_ppr=3.0, adp_std=2.0), row(3, adp_ppr=999)]


def test_one_copy_a_week_is_kept_and_read_back(tmp_path: Path) -> None:
    path = tmp_path / EARLY_FILE
    store = EarlyPicks(path)
    assert store.record("2027", ROWS, MONDAY)
    assert not store.record("2027", ROWS, MONDAY + timedelta(days=6))  # the same week
    assert store.has_week("2027", MONDAY + timedelta(days=6))
    assert not store.has_week("2027", MONDAY + timedelta(days=7))
    assert not store.has_week("2028", MONDAY)
    copy = EarlyPicks(path).week_ago("2027", "adp_ppr", MONDAY + timedelta(days=7))
    assert copy is not None
    assert (copy.day, copy.places) == (MONDAY, {"sleeper:1": 1.5, "sleeper:2": 3.0})


def test_the_first_week_has_nothing_to_compare_with() -> None:
    store = EarlyPicks(None)
    assert store.week_ago("2027", "adp_ppr", MONDAY) is None
    store.record("2027", ROWS, MONDAY)
    assert store.week_ago("2027", "adp_ppr", MONDAY + timedelta(days=6)) is None
    assert store.week_ago("2027", "adp_half_ppr", MONDAY + timedelta(days=7)) is None


def test_the_newest_copy_at_least_a_week_old_is_compared() -> None:
    store = EarlyPicks(None)
    for weeks in range(3):
        store.record("2027", [row(1, adp_ppr=weeks + 1)], MONDAY + timedelta(weeks=weeks))
    copy = store.week_ago("2027", "adp_ppr", MONDAY + timedelta(weeks=2, days=3))
    assert copy is not None
    assert (copy.day, copy.places) == (MONDAY + timedelta(weeks=1), {"sleeper:1": 2.0})


def test_a_missed_week_is_only_missing() -> None:
    store = EarlyPicks(None)
    store.record("2027", ROWS, MONDAY)
    copy = store.week_ago("2027", "adp_ppr", MONDAY + timedelta(weeks=5))
    assert copy is not None
    assert copy.day == MONDAY


@pytest.mark.parametrize("rows", [[], [row(1, adp_ppr=999)], [row(1, pts_ppr=3)]])
def test_a_list_that_places_nobody_keeps_nothing(rows: list[SleeperStatRow]) -> None:
    store = EarlyPicks(None)
    assert not store.record("2027", rows, MONDAY)
    assert not store.has_week("2027", MONDAY)


def test_only_so_much_is_kept_and_it_stays_small(tmp_path: Path) -> None:
    path = tmp_path / EARLY_FILE
    store = EarlyPicks(path)
    rows = [
        row(n, adp_ppr=n, adp_half_ppr=n, adp_std=n, adp_2qb=n)
        for n in range(1, KEEP_PLAYERS + 100)
    ]
    for weeks in range(MAX_WEEKS + 3):
        store.record("2027", rows, MONDAY + timedelta(weeks=weeks))
    held = json.loads(path.read_text("utf-8"))["2027"]
    assert len(held) == MAX_WEEKS
    assert min(held) == early_picks.week_of(MONDAY + timedelta(weeks=3))
    assert len(held[min(held)]["lists"]["adp_ppr"]) == KEEP_PLAYERS
    assert len(json.dumps(held[min(held)], separators=(",", ":"))) < 25_000


def test_only_two_seasons_are_kept() -> None:
    store = EarlyPicks(None)
    for season in ("2027", "2028", "2029"):
        store.record(season, ROWS, MONDAY)
    assert not store.has_week("2027", MONDAY)
    assert store.has_week("2029", MONDAY)


@pytest.mark.parametrize(
    "text",
    ["not json", "[]", '{"2027": []}', '{"2027": {"w": {"day": "soon", "lists": {}}}}'],
)
def test_a_damaged_file_starts_afresh_and_can_be_written(
    tmp_path: Path, text: str, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / EARLY_FILE
    path.write_text(text, "utf-8")
    with caplog.at_level(logging.WARNING):
        store = EarlyPicks(path)
    assert "could not be read" in caplog.text
    assert store.record("2027", ROWS, MONDAY)
    assert EarlyPicks(path).has_week("2027", MONDAY)


def test_a_too_large_file_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / EARLY_FILE
    EarlyPicks(path).record("2027", ROWS, MONDAY)
    monkeypatch.setattr(early_picks, "MAX_FILE_BYTES", 10)
    assert not EarlyPicks(path).has_week("2027", MONDAY)


def test_a_file_that_cannot_be_saved_never_raises(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("", "utf-8")
    store = EarlyPicks(blocker / EARLY_FILE)
    assert store.record("2027", ROWS, MONDAY)


class _Payload:
    def __init__(self, season: str, saved_copy: bool) -> None:
        self.season, self.rows, self.saved_copy = season, ROWS, saved_copy


class _Advice:
    def __init__(self, *, saved_copy: bool = False) -> None:
        self.saved_copy, self.reads = saved_copy, 0

    def upcoming_season(self) -> str:
        return "2027"

    async def own_rows(self, season: str) -> Any:
        self.reads += 1
        return _Payload(season, self.saved_copy)


def keep(store: EarlyPicks, advice: _Advice, day: date = MONDAY) -> bool:
    return asyncio.run(snapshots.keep_week(store, advice, day))  # type: ignore[arg-type]


def test_the_list_is_read_only_when_this_week_is_missing() -> None:
    store, advice = EarlyPicks(None), _Advice()
    assert keep(store, advice)
    assert not keep(store, advice)
    assert advice.reads == 1
    assert keep(store, advice, MONDAY + timedelta(days=7))


def test_a_copy_saved_before_a_restart_is_not_kept() -> None:
    store = EarlyPicks(None)
    assert not keep(store, _Advice(saved_copy=True))
    assert keep(store, _Advice())


async def test_the_hourly_look_keeps_the_week_even_when_the_daily_copy_fails() -> None:
    class Broken(_Advice):
        async def season_inputs(self, season: str) -> Any:
            raise RuntimeError("made up: the daily copy fails")

    store = EarlyPicks(None)
    loop = AdpSnapshotLoop(
        Broken(),  # type: ignore[arg-type]
        lambda: AdpHistory(None),
        today=lambda: MONDAY,
        interval_seconds=0.001,
        first_delay_seconds=0,
        early=lambda: store,
    )
    async with snapshots.running(loop):
        for _ in range(500):  # bounded: fails the test instead of hanging
            if store.has_week("2027", MONDAY):
                break
            await asyncio.sleep(0.005)
    assert store.has_week("2027", MONDAY)


async def test_a_loop_with_no_store_reads_nothing_for_it() -> None:
    advice = _Advice()
    loop = AdpSnapshotLoop(advice, lambda: None, today=lambda: MONDAY)  # type: ignore[arg-type]
    assert not await loop.tick_week()
    assert advice.reads == 0


def test_a_season_with_no_projected_points_keeps_its_own_list(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As Sleeper is in January: 2027 lists places and projects nothing. The advice would
    put 2026's rows in its place; the weekly copy must not."""
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 1, 5))
    lists = {
        "2027": [{"player_id": "new", "stats": {"adp_ppr": 1.0}, "season": "2027"}],
        "2026": [{"player_id": "old", "stats": {"adp_ppr": 1.0}, "season": "2026"}],
    }
    fake_sleeper.router.get(url__startswith="https://api.sleeper.com/projections/nfl/").mock(
        side_effect=lambda request: httpx.Response(
            200, json=lists[request.url.path.rsplit("/", 1)[-1]]
        )
    )
    settings = Settings(environment="test", advice_projections="sleeper")
    with TestClient(create_app(settings)) as client:
        advice = client.app.state.advice  # type: ignore[attr-defined]
        store = EarlyPicks(None)
        assert client.portal is not None
        assert client.portal.call(snapshots.keep_week, store, advice, MONDAY)
    copy = store.week_ago("2027", "adp_ppr", MONDAY + timedelta(days=7))
    assert copy is not None
    assert list(copy.places) == ["sleeper:new"]
