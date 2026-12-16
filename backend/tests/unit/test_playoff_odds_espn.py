"""Weekly playoff odds for ESPN leagues: games from the extension's history, the kept
odds and their route."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.playoff_odds import espn_report, get_odds_store_of, keep_espn_odds
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.playoffodds.convert import NotASeasonError
from ontheclock.playoffodds.espn import EspnGame, espn_games
from ontheclock.playoffodds.store import KEEP_SECONDS, MAX_LEAGUES_PER_CALLER, OddsStore

NOW = datetime(2026, 11, 1, tzinfo=UTC)


def _season_games(teams: int = 6, weeks: int = 4, scored: int = 4) -> list[EspnGame]:
    """A round-robin, team ids 1..teams; team t scores 100 + 5t every week."""
    ring = list(range(1, teams + 1))
    out = []
    for w in range(1, weeks + 1):
        for a in range(teams // 2):
            h, v = ring[a], ring[teams - 1 - a]
            if w <= scored:
                out.append(EspnGame(w, h, v, 100.0 + 5 * h, 100.0 + 5 * v))
        ring = [ring[0], ring[-1], *ring[1:-1]]
    return out


def test_games_become_a_season() -> None:
    games, done, ids = espn_games(
        _season_games(), teams=range(1, 7), finished=4, regular_weeks=5, playoff_teams=4
    )
    assert (done, ids) == (4, [1, 2, 3, 4, 5, 6])
    assert games.fmt.playoff_teams == 4
    assert games.points[5, 0] == 130.0
    assert (games.opponent[:4] >= 0).all()
    assert (games.opponent[4] == -2).all()  # week 5 not sent: drawn at random


def test_a_running_week_is_not_read() -> None:
    games = _season_games(scored=4)
    _, done, _ = espn_games(games, teams=[], finished=3, regular_weeks=5, playoff_teams=4)
    assert done == 3


def test_a_bye_is_no_win_and_scores_the_teams_average() -> None:
    games = [EspnGame(1, 1, 2, 90.0, 80.0), EspnGame(2, 1, 3, 70.0, 60.0)]
    season, done, _ = espn_games(
        games, teams=[1, 2, 3], finished=2, regular_weeks=3, playoff_teams=2
    )
    assert done == 2
    assert season.opponent[0].tolist() == [1, 0, -1]
    assert season.points[2, 0] == 60.0  # team 3's own average fills its bye
    assert season.points[1, 1] == 80.0


def test_too_little_to_make_a_season() -> None:
    with pytest.raises(NotASeasonError, match="three teams"):
        espn_games(
            [EspnGame(1, 1, 2, 1.0, 2.0)], teams=[], finished=1, regular_weeks=3, playoff_teams=2
        )
    with pytest.raises(NotASeasonError, match="no week"):
        espn_games(_season_games(), teams=range(1, 7), finished=0, regular_weeks=5, playoff_teams=2)


def _snapshot(**extra: Any) -> SimpleNamespace:
    weeks = [
        SimpleNamespace(week=w, teams=[SimpleNamespace(id=t) for t in range(1, 7)])
        for w in (1, 2, 3)
    ]
    games = [SimpleNamespace(week=g.week, home=g.home, away=g.away, home_score=g.home_score,
                             away_score=g.away_score) for g in _season_games(scored=4)]  # fmt: skip
    values: dict[str, Any] = {
        "weeks": weeks,
        "games": games,
        "regular_weeks": 5,
        "playoff_teams": 2,
    }
    values.update(extra)
    return SimpleNamespace(**values)


def test_a_history_with_games_makes_odds_by_finished_week() -> None:
    report = espn_report(_snapshot(), NOW)
    assert report is not None
    assert report.weeks == (1, 2, 3)  # week 4's points are in the games but not finished
    assert report.playoff_teams == 2
    assert sum(t.playoffs[-1] for t in report.teams) == pytest.approx(2, abs=0.01)


def test_the_odds_carry_the_names_of_the_teams_in_them() -> None:
    teams = [
        SimpleNamespace(id=1, name=" Aces "),
        SimpleNamespace(id=2, name="  "),
        SimpleNamespace(id=3, name="x" * 99),
        SimpleNamespace(id=42, name="Not in the league"),
    ]
    report = espn_report(_snapshot(teams=teams), NOW)
    assert report is not None
    assert report.team_names == {1: "Aces", 3: "x" * 60}  # blank and unknown teams left out
    unnamed = espn_report(_snapshot(), NOW)  # a history without a team list
    assert unnamed is not None
    assert unnamed.team_names == {}


def test_a_history_without_games_or_a_season_makes_none() -> None:
    assert espn_report(_snapshot(games=[]), NOW) is None
    assert espn_report(SimpleNamespace(weeks=[]), NOW) is None
    assert espn_report(_snapshot(weeks=[]), NOW) is None
    assert espn_report(_snapshot(regular_weeks=None, playoff_teams=None), NOW) is not None


def test_the_store_keeps_ten_leagues_a_person_for_a_week() -> None:
    clock = [0.0]
    store = OddsStore(monotonic=lambda: clock[0])
    report = espn_report(_snapshot(), NOW)
    assert report is not None
    for i in range(MAX_LEAGUES_PER_CALLER + 2):
        store.put("me", str(i), 2026, report)
    assert store.count("me") == MAX_LEAGUES_PER_CALLER
    assert store.get("me", "0") is None
    clock[0] = KEEP_SECONDS
    assert store.get("me", "11") is None
    assert store.count("me") == 0
    store.put("me", "1", 2026, report)
    assert store.forget("me") == 1
    assert store.forget("me") == 0


def test_the_espn_route_returns_the_kept_odds() -> None:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as api:
        route = "/api/v1/espn/leagues/123456/playoff-odds"
        assert api.get(route).status_code == 404
        keep_espn_odds(app, "testclient", "123456", 2026, None)
        assert api.get(route).status_code == 404
        # The test server has no keys: a caller is its address.
        keep_espn_odds(app, "testclient", "123456", 2026, espn_report(_snapshot(), NOW))
        assert get_odds_store_of(app).count("testclient") == 1
        body = api.get(route, params={"team": 3}).json()
        assert body["weeks"] == [1, 2, 3]
        assert body["mine"] == 3
        assert body["teamNames"] == {}
        assert api.get(route, params={"team": 99}).json()["mine"] is None
        assert api.get(route, params={"team": -1}).status_code == 422
