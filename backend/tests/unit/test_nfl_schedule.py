"""The whole season's grid, parsed from a kept copy of the schedule file, and its route."""

from __future__ import annotations

import csv
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.config import Settings
from ontheclock.domain.nfl import NFL_TEAMS
from ontheclock.main import create_app
from ontheclock.waivers.matchup import Fixture, Season, parse_season

FIXTURES = Path(__file__).parents[1] / "fixtures"


def _rows() -> list[dict[str, str]]:
    with (FIXTURES / "schedule-2026-venues.csv").open(newline="") as f:
        return list(csv.DictReader(f))


def _grid(rows: list[dict[str, str]] | None = None) -> Season:
    grid = parse_season(_rows() if rows is None else rows, 2026)
    assert grid
    return grid


def test_every_club_plays_17_games_and_has_one_bye() -> None:
    grid = _grid()
    assert set(grid) == set(NFL_TEAMS)
    for weeks in grid.values():
        assert len(weeks) == 18
        assert sum(game is None for game in weeks) == 1


def test_each_game_is_both_clubs_once_home_and_once_away() -> None:
    grid = _grid()
    for team, weeks in grid.items():
        for week, game in enumerate(weeks):
            if game is None:
                continue
            other = grid[game.opponent][week]
            assert other == Fixture(team, not game.home, game.neutral)


def test_a_neutral_game_is_marked_for_both() -> None:
    grid = _grid()
    assert grid["SF"][0] == Fixture("LAR", False, True)
    assert grid["LAR"][0] == Fixture("SF", True, True)


def test_no_schedule_yet_is_empty_not_wrong() -> None:
    assert parse_season(_rows(), 2027) == {}


@pytest.mark.parametrize("keep", [271, 200, 16])
def test_a_cut_off_file_gives_no_half_grid(keep: int) -> None:
    assert parse_season(_rows()[:keep], 2026) is None


def test_a_club_twice_in_a_week_or_unknown_gives_nothing() -> None:
    rows = _rows()
    assert parse_season([*rows, dict(rows[0])], 2026) is None
    rows[0] = {**rows[0], "home_team": "XXX"}
    assert parse_season(rows, 2026) is None


def test_playoff_rows_are_left_out() -> None:
    rows = _rows()
    extra = {**rows[0], "game_type": "WC", "week": "19"}
    assert parse_season([*rows, extra], 2026) == _grid()


class Lines:
    def __init__(self, grid: Season | None) -> None:
        self.grid = grid
        self.asked: list[int] = []

    async def season(self, season: int) -> Season | None:
        self.asked.append(season)
        return self.grid


def _get(state: Mapping[str, Any] | None, lines: Lines, key: bool = True) -> Any:
    app = create_app(Settings(api_token=SecretStr("secret")))

    async def raw() -> Any:
        if state is None:
            raise TimeoutError
        return state

    with TestClient(app) as client:
        app.state.sleeper_client = SimpleNamespace(get_raw_nfl_state=raw)
        app.state.game_lines = lines
        headers = {"Authorization": "Bearer secret"} if key else {}
        return client.get("/api/v1/nfl/schedule", headers=headers)


IN_WEEK_16 = {"season": "2026", "league_season": "2026", "week": 16, "season_type": "regular"}


def test_the_answer_has_every_club_and_the_week() -> None:
    lines = Lines(_grid())
    body = _get(IN_WEEK_16, lines).json()
    assert lines.asked == [2026]
    assert (body["season"], body["week"]) == (2026, 16)
    assert [c["team"] for c in body["clubs"]] == sorted(NFL_TEAMS)
    sf = next(c for c in body["clubs"] if c["team"] == "SF")
    assert sf["weeks"][0] == {"opponent": "LAR", "home": False, "neutral": True}
    assert sum(w is None for w in sf["weeks"]) == 1


def test_in_spring_the_coming_season_is_asked_for_with_no_week() -> None:
    state = {"season": "2026", "league_season": "2027", "week": 0, "season_type": "off"}
    lines = Lines({})
    body = _get(state, lines).json()
    assert lines.asked == [2027]
    assert body == {"season": 2027, "week": None, "clubs": []}


@pytest.mark.parametrize("state", [None, {"season": "x"}])
def test_an_unreadable_season_says_so(state: Mapping[str, Any] | None) -> None:
    assert _get(state, Lines({})).status_code == 503


def test_an_unreadable_schedule_says_so() -> None:
    answer = _get(IN_WEEK_16, Lines(None))
    assert answer.status_code == 503
    assert answer.json()["detail"] == "Couldn't read the schedule. Try again."


def test_it_needs_the_key() -> None:
    assert _get(IN_WEEK_16, Lines({}), key=False).status_code == 401
