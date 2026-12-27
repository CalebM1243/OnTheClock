"""The daily copy of the dynasty trade values (who rose and fell, later). Made-up players."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from ontheclock.board import snapshots
from ontheclock.board.snapshots import AdpSnapshotLoop
from ontheclock.config import Settings
from ontheclock.dynasty import value_history
from ontheclock.dynasty.trade_value import Chart, TradeFormat, build_chart, load_chart_file
from ontheclock.dynasty.value_history import (
    KEEP_DAYS,
    KEEP_PLAYERS,
    VALUES_FILE,
    ValueHistory,
    keep_today,
)
from ontheclock.main import create_app
from ontheclock.sessions.advice import ProjectionStore, ProjectionsUnavailableError
from tests.unit.test_dynasty_trades import _rows

DAY = date(2027, 1, 4)
FMT = TradeFormat.ONE_QB


def _sleeper_rows(count: int = 80) -> list[Any]:
    from ontheclock.adapters.sleeper.projections import SleeperStatRow

    return [SleeperStatRow.model_validate(row) for row in _rows(count)]


def _chart(fmt: TradeFormat = FMT, count: int = 80) -> Chart:
    return build_chart(_sleeper_rows(count), fmt, load_chart_file().formats[fmt])


def test_a_day_is_kept_and_read_back(tmp_path: Path) -> None:
    path = tmp_path / VALUES_FILE
    ValueHistory(path).record(DAY, _chart(), "2027", "made up")
    [(day, held)] = ValueHistory(path).days(FMT)
    assert (day, held.season, held.fitted_on) == (DAY, "2027", "made up")
    first = _chart().players[0]
    assert held.players[first.player_id] == (first.value, first.place)
    assert ValueHistory(path).days(TradeFormat.SUPERFLEX) == []


def test_recording_twice_a_day_replaces_and_a_missed_day_is_only_missing() -> None:
    history = ValueHistory(None)
    history.record(DAY, _chart(), "2027", "a")
    history.record(DAY, _chart(), "2027", "b")
    history.record(DAY + timedelta(days=2), _chart(), "2027", "b")
    assert [day for day, _ in history.days(FMT)] == [DAY, DAY + timedelta(days=2)]
    assert history.days(FMT)[0][1].fitted_on == "b"
    assert history.has_day(DAY, FMT)
    assert not history.has_day(DAY + timedelta(days=1), FMT)
    assert not history.has_day(DAY, TradeFormat.SUPERFLEX)


def test_only_so_many_days_are_kept() -> None:
    history = ValueHistory(None)
    chart = _chart()
    for n in range(KEEP_DAYS + 5):
        history.record(DAY + timedelta(days=n), chart, "2027", "a")
    days = [day for day, _ in history.days(FMT)]
    assert days[0] == DAY + timedelta(days=4)
    assert len(days) == KEEP_DAYS + 1


def test_only_the_top_players_are_kept() -> None:
    history = ValueHistory(None)
    history.record(DAY, _chart(count=KEEP_PLAYERS + 50), "2027", "a")
    held = history.days(FMT)[0][1]
    assert len(held.players) == KEEP_PLAYERS
    assert max(place for _, place in held.players.values()) <= KEEP_PLAYERS


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"someday": {}}',
        '{"2027-01-04": {"2qb": {}}}',
        '{"2027-01-04": {"1qb": {"season": "2027"}}}',
        '{"2027-01-04": {"1qb": {"season": "2027", "fitted_on": "a", "players": {"p": 1}}}}',
    ],
)
def test_a_damaged_file_starts_afresh_and_can_be_written(
    tmp_path: Path, text: str, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / VALUES_FILE
    path.write_text(text, "utf-8")
    with caplog.at_level(logging.WARNING):
        history = ValueHistory(path)
    assert history.days(FMT) == []
    assert "could not be read" in caplog.text
    history.record(DAY, _chart(), "2027", "a")
    assert json.loads(path.read_text("utf-8"))[DAY.isoformat()]


def test_a_too_large_file_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / VALUES_FILE
    ValueHistory(path).record(DAY, _chart(), "2027", "a")
    monkeypatch.setattr(value_history, "MAX_FILE_BYTES", 10)
    assert ValueHistory(path).days(FMT) == []


def test_a_file_that_cannot_be_saved_never_raises(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("", "utf-8")
    history = ValueHistory(blocker / VALUES_FILE)
    history.record(DAY, _chart(), "2027", "a")
    assert history.has_day(DAY, FMT)


class _Payload:
    def __init__(self, season: str, rows: list[Any], saved_copy: bool) -> None:
        self.season, self.rows, self.saved_copy = season, rows, saved_copy


class _Store:
    def __init__(self, *, saved_copy: bool = False, readable: bool = True) -> None:
        self.saved_copy, self.readable = saved_copy, readable

    async def payload(self, season: str) -> _Payload:
        if not self.readable:
            raise ProjectionsUnavailableError("made up")
        return _Payload(season, _sleeper_rows(), self.saved_copy)


def _keep(history: ValueHistory, store: _Store, day: date = DAY) -> bool:
    cast_store = cast("ProjectionStore", store)
    return asyncio.run(keep_today(history, cast_store, day, drafted=lambda: "2027"))


def test_both_formats_are_kept_once_a_day() -> None:
    history = ValueHistory(None)
    assert _keep(history, _Store())
    assert not _keep(history, _Store())
    for fmt in TradeFormat:
        [(day, held)] = history.days(fmt)
        assert (day, held.season, held.fitted_on) == (DAY, "2027", load_chart_file().fitted_on)


@pytest.mark.parametrize("store", [_Store(saved_copy=True), _Store(readable=False)])
def test_a_saved_copy_or_no_list_keeps_nothing_and_a_later_look_does(store: _Store) -> None:
    history = ValueHistory(None)
    assert not _keep(history, store)
    assert history.days(FMT) == []
    assert _keep(history, _Store())


class _Advice:
    def upcoming_season(self) -> str:
        return "2027"

    async def season_inputs(self, season: str) -> Any:
        raise RuntimeError("made up: the draft lists can't be read")


async def test_the_hourly_look_keeps_the_values_even_when_the_adp_copy_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    looked: list[date] = []

    async def dynasty(today: date) -> None:
        looked.append(today)
        raise RuntimeError("made up")

    from ontheclock.board.adp_history import AdpHistory

    loop = AdpSnapshotLoop(
        _Advice(),  # type: ignore[arg-type]
        lambda: AdpHistory(None),
        today=lambda: DAY,
        interval_seconds=0.001,
        first_delay_seconds=0,
        dynasty=dynasty,
    )
    with caplog.at_level(logging.WARNING):
        async with snapshots.running(loop):
            for _ in range(500):  # bounded: fails the test instead of hanging
                if len(looked) > 1:
                    break
                await asyncio.sleep(0.005)
    assert looked[:2] == [DAY, DAY]  # neither failure ended the loop
    assert "could not keep today's dynasty values" in caplog.text


def test_the_server_keeps_the_file_beside_the_accounts_file(tmp_path: Path) -> None:
    settings = Settings(environment="test", accounts_db=tmp_path / "accounts.db")
    app = create_app(settings)
    with TestClient(app):
        history = app.state.value_history
        history.record(DAY, _chart(), "2027", "a")
    assert (tmp_path / VALUES_FILE).is_file()
    assert app.state.value_history is None
