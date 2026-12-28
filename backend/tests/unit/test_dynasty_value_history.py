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
from pydantic import SecretStr

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.api import dynasty as dynasty_api
from ontheclock.board import snapshots
from ontheclock.board.snapshots import AdpSnapshotLoop
from ontheclock.config import Settings
from ontheclock.dynasty import value_history
from ontheclock.dynasty.trade_value import Chart, TradeFormat, build_chart, load_chart_file
from ontheclock.dynasty.value_history import (
    KEEP_DAYS,
    KEEP_PLAYERS,
    VALUES_FILE,
    Change,
    ValueHistory,
    changes,
    comparable,
    keep_today,
)
from ontheclock.main import create_app
from ontheclock.sessions.advice import ProjectionStore, ProjectionsUnavailableError
from tests.conftest import FakeSleeperAPI
from tests.unit.test_dynasty_trades import _rows, listed  # noqa: F401

DAY = date(2027, 1, 4)
FMT = TradeFormat.ONE_QB


def _sleeper_rows(count: int = 80) -> list[Any]:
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


# ------------------------------------------------------------------------ changes


def _history(*ages: int, season: str = "2027", fitted_on: str = "a") -> ValueHistory:
    """Copies of the same chart taken ``ages`` days before :data:`DAY`."""
    history = ValueHistory(None)
    for age in ages:
        history.record(DAY - timedelta(days=age), _chart(), season, fitted_on)
    return history


@pytest.mark.parametrize(
    ("ages", "days"),
    [
        ((3,), None),
        ((6,), None),
        ((7,), 7),
        ((20, 7), 20),  # the oldest while none is 30 days old
        ((45, 31, 30, 29, 7), 30),  # the newest of those a month old
        ((45, 33, 10), 33),  # a missed day: the next older one
    ],
)
def test_the_change_is_against_a_month_ago_or_the_oldest_week_old_copy(
    ages: tuple[int, ...], days: int | None
) -> None:
    found = changes(comparable(_history(*ages), FMT, "2027", "a"), _chart(), DAY)
    assert (None if found is None else found[0]) == days


@pytest.mark.parametrize(("season", "fitted_on"), [("2026", "a"), ("2027", "b")])
def test_nothing_is_compared_across_a_new_season_or_a_refit(season: str, fitted_on: str) -> None:
    history = _history(20, season=season, fitted_on=fitted_on)
    assert comparable(history, FMT, "2027", "a") == []
    assert changes([], _chart(), DAY) is None


def test_places_and_value_gained_and_a_new_player() -> None:
    chart = _chart()
    first, second, third = chart.players[:3]
    then = {first.player_id: (first.value - 2.0, 4), second.player_id: (second.value + 1.5, 1)}
    kept = [(DAY - timedelta(days=8), value_history.DayValues("2027", "a", then))]
    found = changes(kept, chart, DAY)
    assert found is not None
    moved = found[1]
    assert moved[first.player_id] == Change(3, 2.0)
    assert moved[second.player_id] == Change(-1, -1.5)
    assert moved[third.player_id] == Change(None, None)


def test_the_routes_say_how_players_moved_and_give_a_players_line(
    listed: FakeSleeperAPI,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(dynasty_api, "_today", lambda: DAY)
    fitted_on = load_chart_file().fitted_on
    settings = Settings(
        environment="test",
        api_requests_per_minute=100_000,
        advice_projections="sleeper",
        accounts_db=tmp_path / "accounts.db",
        api_token=SecretStr("t" * 24),
    )
    sent = {"Authorization": "Bearer " + "t" * 24}
    app = create_app(settings)
    with TestClient(app) as api:
        url = "/api/v1/dynasty/trade-values?format=1qb"
        before = api.get(url, headers=sent).json()
        assert before["countingSince"] == DAY.isoformat()
        assert "changeDays" not in before
        first = before["players"][0]
        assert "change" not in first
        line = f"/api/v1/dynasty/values/{first['playerId']}/history?format=1qb"
        chart = _chart_of_listed()
        app.state.value_history.record(DAY - timedelta(days=8), chart, before["season"], fitted_on)
        after = api.get(url, headers=sent).json()
        assert after["changeDays"] == 8
        assert after["countingSince"] == (DAY - timedelta(days=8)).isoformat()
        assert after["players"][0]["change"] == {"places": 0, "value": 0.0}
        assert api.get(line, headers=sent).json()["points"] == [
            {
                "day": (DAY - timedelta(days=8)).isoformat(),
                "value": first["value"],
                "place": first["place"],
            }
        ]
        nobody = api.get("/api/v1/dynasty/values/nobody/history", headers=sent)
        assert nobody.json()["points"] == []
        long = f"/api/v1/dynasty/values/{'x' * 41}/history"
        assert api.get(long, headers=sent).status_code == 422
        assert api.get(line).status_code == 401


def _chart_of_listed() -> Chart:
    rows = [SleeperStatRow.model_validate(row) for row in _rows()]
    return build_chart(rows, FMT, load_chart_file().formats[FMT])
