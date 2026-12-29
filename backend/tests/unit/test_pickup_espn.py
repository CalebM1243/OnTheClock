"""An ESPN league's advised pickups, scored from the reads that are held (issue #2511)."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ontheclock.api import pickup_espn
from ontheclock.lineups.record import Man
from ontheclock.waivers.matchup import Game, WeekLines
from ontheclock.waivers.record import Pickup, Seen
from tests.unit.test_api_transactions import _api, _history

ET = ZoneInfo("America/New_York")
NOW = datetime(2026, 9, 29, 9, 0, tzinfo=ET)
URL = "/api/v1/espn/leagues/555"


class Lines:
    """Week 1 is played; week 2's games are ``later`` days from the first."""

    def __init__(self, later: int = 7) -> None:
        self.later = later

    def now(self) -> datetime:
        return NOW

    async def week(self, season: int, week: int) -> WeekLines:
        kickoff = datetime(2026, 9, 13, 13, 0, tzinfo=ET) + timedelta(
            days=0 if week == 1 else self.later
        )
        return WeekLines({"BUF": Game(None, None, True, kickoff)}, kickoff)


def _man(pid: str) -> Man:
    return Man(pid, f"P{pid}", "RB", "BUF")


def _rows(api: Any, monkeypatch: pytest.MonkeyPatch, *, known: bool = True) -> list[dict[str, Any]]:
    """The record after the history is sent: P20 for P3, and an unrostered P99."""

    async def stats(*_: object) -> list[Any]:
        return [SimpleNamespace(player_id="s99", stats={"rush_yd": 100.0})]

    async def index(_: object) -> Any:
        found = SimpleNamespace(player_id="s99") if known else None
        return SimpleNamespace(by_espn_id=lambda _: found)

    monkeypatch.setattr(pickup_espn, "_scoring", lambda *_: {"rush_yd": 0.1})
    monkeypatch.setattr(pickup_espn, "_stats", stats)
    assert api.get(f"{URL}/pickup-record").json()["pickups"] == []
    pickups = (Pickup(_man("20"), _man("3"), 2.0, None), Pickup(_man("99"), None, 1.0, None))
    api.app.state.pickup_record.keep(
        "local", "espn", "555", 2026, 1, Seen("1", ("1", "2", "3"), pickups, None), NOW, NOW.date()
    )
    assert api.get(f"{URL}/pickup-record").json()["scored"] is False  # no history yet
    assert api.post(f"{URL}/transactions", json=_history()).status_code == 200
    monkeypatch.setattr(pickup_espn, "_player_index", index)
    body = api.get(f"{URL}/pickup-record").json()
    assert body["scored"] is True
    return body["pickups"]  # type: ignore[no-any-return]


def _short(rows: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    return [(r["add"]["playerId"], r["points"], r["weeks"], r["by"]) for r in rows]


def test_rostered_from_espn_and_unrostered_from_the_stats(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _api() as api:
        api.app.state.game_lines = Lines()  # type: ignore[attr-defined]
        rows = _rows(api, monkeypatch)
    assert _short(rows) == [("20", 34.0, 2, "you"), ("99", 20.0, 2, "nobody")]


def test_a_week_read_before_its_games_ended_is_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    with _api() as api:
        api.app.state.game_lines = Lines(later=20_000)  # type: ignore[attr-defined]
        rows = _rows(api, monkeypatch)
    assert _short(rows) == [("20", 17.0, 1, "other"), ("99", 10.0, 1, "nobody")]


def test_a_player_who_cant_be_scored_is_not_counted_as_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _api() as api:
        api.app.state.game_lines = Lines()  # type: ignore[attr-defined]
        rows = _rows(api, monkeypatch, known=False)
    assert _short(rows)[1] == ("99", None, 0, "nobody")
