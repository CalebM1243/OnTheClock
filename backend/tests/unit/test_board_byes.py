"""Each player's bye on the Board and the cheat sheet (#2105): the season's own, or none."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

import pytest

from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import NFL_TEAMS
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions import findings as findings_module
from ontheclock.sessions.sheet import sheet_board
from ontheclock.valuation.value import Baseline
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api import live_api, projection_rows, serve_projections
from tests.unit.test_board import _api, _board_rows


@pytest.fixture(autouse=True)
def in_the_season(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 8, 20))
    monkeypatch.setattr(findings_module, "_today", lambda: date(2027, 8, 20))


class _Schedule:
    """Byes for one season only, or none at all (no file yet, or a cut-off one)."""

    def __init__(self, season: int | None, week: int = 7) -> None:
        self.season, self.week = season, week
        self.asked: list[int] = []

    async def byes(self, season: int) -> Mapping[str, int] | None:
        self.asked.append(season)
        return dict.fromkeys(NFL_TEAMS, self.week) if season == self.season else None


def _board(fake_sleeper: FakeSleeperAPI, schedule: _Schedule, **rows: Any) -> dict[str, Any]:
    made = _board_rows()
    made[0]["player"]["team"] = None
    made[5]["player"].update(rows)
    serve_projections(fake_sleeper, made)
    with _api() as api:
        api.app.state.game_lines = schedule  # type: ignore[attr-defined]
        answer = api.get("/api/v1/board", params={"season": "2027"})
        assert answer.status_code == 200, answer.text
        return {p["playerId"]: p for p in answer.json()["players"]}


def test_the_board_gives_each_clubs_bye(fake_sleeper: FakeSleeperAPI) -> None:
    schedule = _Schedule(2027)
    players = _board(fake_sleeper, schedule)
    assert schedule.asked == [2027]
    assert players["sleeper:p001"]["bye"] == 7
    assert players["sleeper:p005"]["position"] == "DEF"
    assert players["sleeper:p005"]["bye"] == 7
    assert players["sleeper:p000"]["bye"] is None  # no club


@pytest.mark.parametrize("season", [None, 2026])
def test_no_schedule_for_the_season_gives_no_bye(
    fake_sleeper: FakeSleeperAPI, season: int | None
) -> None:
    players = _board(fake_sleeper, _Schedule(season))
    assert {p["bye"] for p in players.values()} == {None}


def test_the_cheat_sheet_gives_the_bye_too(fake_sleeper: FakeSleeperAPI) -> None:
    rows = projection_rows()
    for row in rows:
        row["player"]["team"] = "KC"
    serve_projections(fake_sleeper, rows)
    body = {"platform": "sleeper", "teams": 12, "scoring": "ppr", "bench": 6, "slot": 5}
    with live_api(advice_projections="sleeper") as api:
        api.app.state.game_lines = _Schedule(2027, 9)  # type: ignore[attr-defined]
        answer = api.post("/api/v1/sheet", json=body)
        assert answer.status_code == 200, answer.text
        board = answer.json()["board"]
        assert {p["bye"] for p in board} == {9}


def test_a_sheet_without_a_schedule_or_a_club_has_no_bye() -> None:
    free = Baseline(player_id="p1", name="A", position=Position.RB, nfl_team=None, points=1.0)
    assert sheet_board([free], {}, {}, ())[0].bye is None
    assert sheet_board([free], {}, {}, (), byes={"KC": 7})[0].bye is None
