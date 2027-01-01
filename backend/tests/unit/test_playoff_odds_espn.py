"""Weekly playoff odds for ESPN leagues: games from the extension's history, the kept
odds and their route."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ontheclock.api.playoff_odds import espn_report, get_odds_store_of, keep_espn_odds
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.playoffodds.convert import NotASeasonError
from ontheclock.playoffodds.espn import EspnGame, EspnPairing, espn_games
from ontheclock.playoffodds.store import KEEP_SECONDS, MAX_LEAGUES_PER_CALLER, OddsStore
from ontheclock.playoffodds.weekly import odds_after
from ontheclock.transactions.espn import EspnHistorySnapshot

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
        "teams": [],
    }
    values.update(extra)
    return SimpleNamespace(**values)


def test_a_history_with_games_makes_odds_by_finished_week() -> None:
    report = espn_report(_snapshot(), NOW)
    assert report is not None
    assert report.weeks == (1, 2, 3)  # week 4's points are in the games but not finished
    assert report.playoff_teams == 2
    assert sum(t.playoffs[-1] for t in report.teams) == pytest.approx(2, abs=0.01)


def test_a_history_without_games_or_a_season_makes_none() -> None:
    assert espn_report(_snapshot(games=[]), NOW) is None
    assert espn_report(SimpleNamespace(weeks=[]), NOW) is None
    assert espn_report(_snapshot(weeks=[]), NOW) is None
    assert espn_report(_snapshot(regular_weeks=None, playoff_teams=None), NOW) is not None


def test_an_espn_history_lists_the_games_left_from_its_pairings() -> None:
    pairings = [SimpleNamespace(week=p.week, home=p.home, away=p.away) for p in _ahead(5)]
    report = espn_report(_snapshot(pairings=pairings), NOW)
    assert report is not None
    # Week 4 isn't finished and has no pairings, so it is unknown; week 5 is listed.
    assert [(g.week, g.team, g.opponent) for g in report.ahead] == [
        (5, t, 7 - t) for t in range(1, 7)
    ]
    older = espn_report(_snapshot(), NOW)
    assert older is not None
    assert older.ahead == ()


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
        assert api.get(route, params={"team": 99}).json()["mine"] is None
        assert api.get(route, params={"team": -1}).status_code == 422
        two = SimpleNamespace(matchup_weeks={1: [1, 2]}, regular_weeks=7, playoff_teams=4)
        keep_espn_odds(app, "testclient", "123456", 2026, espn_report(two, NOW))
        refused = api.get(route)
        assert refused.status_code == 409
        assert refused.json()["detail"].startswith("Playoff odds are not worked out")


SNAPSHOT = Path(__file__).parents[1] / "fixtures/espn/league/snapshots/history.json"


def test_the_real_schedule_cut_at_week_12_gives_the_full_schedules_odds() -> None:
    raw = json.loads(SNAPSHOT.read_text())
    full = EspnHistorySnapshot.model_validate(raw)
    ahead = [{k: g[k] for k in ("week", "home", "away")} for g in raw["games"] if g["week"] > 12]
    cut = EspnHistorySnapshot.model_validate(
        {
            **raw,
            "weeks": [w for w in raw["weeks"] if w["week"] <= 12],
            "games": [g for g in raw["games"] if g["week"] <= 12],
            "pairings": ahead,
        }
    )
    assert len(cut.pairings) == 12  # weeks 13 and 14, six games each
    # The whole season knows every real pairing; its odds after weeks 1 to 12 are the answer.
    whole = espn_report(full, NOW)
    with_pairings = espn_report(cut, NOW)
    older = espn_report(cut.model_copy(update={"pairings": []}), NOW)
    assert whole is not None
    assert with_pairings is not None
    assert older is not None
    for want, got in zip(whole.teams, with_pairings.teams, strict=True):
        assert (got.playoffs, got.title) == (want.playoffs[:12], want.title[:12])
    # An older extension sends no pairings: those two weeks are drawn at random.
    assert older.teams != with_pairings.teams


def _ahead(week: int = 5) -> list[EspnPairing]:
    return [EspnPairing(week, 1, 6), EspnPairing(week, 2, 5), EspnPairing(week, 3, 4)]


def _with(pairings: list[EspnPairing], regular_weeks: int = 6) -> np.ndarray:
    season, _, _ = espn_games(
        _season_games(),
        teams=range(1, 7),
        finished=4,
        regular_weeks=regular_weeks,
        playoff_teams=4,
        pairings=pairings,
    )
    return season.opponent


def test_published_pairings_fill_the_weeks_ahead() -> None:
    opponent = _with(_ahead(5) + _ahead(6))
    assert opponent[4].tolist() == opponent[5].tolist() == [5, 4, 3, 2, 1, 0]


@pytest.mark.parametrize(
    "bad",
    [
        _ahead()[:2],  # partial
        [*_ahead(), _ahead()[0]],  # a game listed twice
        [*_ahead()[:2], EspnPairing(5, 1, 4)],  # a team twice
        [*_ahead()[:2], EspnPairing(5, 3, 3)],  # against itself
        [*_ahead()[:2], EspnPairing(5, 3, 99)],  # not a team of the league
    ],
)
def test_a_bad_week_of_pairings_is_random_for_that_week_only(bad: list[EspnPairing]) -> None:
    opponent = _with(bad + _ahead(6))
    assert (opponent[4] == -2).all()
    assert (opponent[5] >= 0).all()


def test_pairings_never_change_a_finished_week_or_add_points() -> None:
    games = _season_games()
    plain, done, _ = espn_games(
        games, teams=range(1, 7), finished=4, regular_weeks=6, playoff_teams=4
    )
    season, _, _ = espn_games(
        games,
        teams=range(1, 7),
        finished=4,
        regular_weeks=6,
        playoff_teams=4,
        # Weeks 1 and 4 (the last finished one) were played differently: the games win.
        pairings=[*_ahead(1), *_ahead(4), *_ahead(5), *_ahead(9)],
    )
    assert done == 4
    np.testing.assert_array_equal(season.points, plain.points)
    np.testing.assert_array_equal(season.opponent[:4], plain.opponent[:4])
    # Whatever the columns of later weeks hold, the odds never read them.
    season.points[:, 4:] = 9999.0
    assert odds_after(season, 4) == odds_after(
        espn_games(
            games,
            teams=range(1, 7),
            finished=4,
            regular_weeks=6,
            playoff_teams=4,
            pairings=_ahead(5),
        )[0],
        4,
    )


def test_an_odd_league_has_one_team_sitting_out() -> None:
    games = [EspnGame(1, 1, 2, 90.0, 80.0), EspnGame(1, 3, 4, 70.0, 60.0)]
    season, _, _ = espn_games(
        games,
        teams=range(1, 6),
        finished=1,
        regular_weeks=2,
        playoff_teams=2,
        pairings=[EspnPairing(2, 1, 5), EspnPairing(2, 2, 3)],
    )
    assert season.opponent[1].tolist() == [4, 2, 1, -1, 0]


def test_an_espn_league_in_the_playoffs_gets_a_bracket_rebuilt_from_the_seeds() -> None:
    regular = _season_games(teams=4, weeks=3, scored=3)
    semis = [EspnGame(4, 4, 1, 80.0, 130.0), EspnGame(4, 3, 2, 120.0, 100.0)]
    games = [
        SimpleNamespace(
            week=g.week, home=g.home, away=g.away, home_score=g.home_score, away_score=g.away_score
        )
        for g in [*regular, *semis]
    ]
    weeks = [
        SimpleNamespace(week=w, teams=[SimpleNamespace(id=t) for t in range(1, 5)])
        for w in (1, 2, 3, 4)
    ]
    snapshot = SimpleNamespace(weeks=weeks, games=games, regular_weeks=3, playoff_teams=4, teams=[])
    report = espn_report(snapshot, NOW)
    assert report is not None
    assert report.in_season is False
    bracket = report.bracket
    assert bracket is not None
    assert bracket.round == "final"
    assert "ESPN brackets are untested" in bracket.caveats
    assert "rebuilt from the seeds" in bracket.caveats
    by_team = {t.team: t for t in bracket.teams}
    assert by_team[4].state == "out"
    assert by_team[4].out_round == "semifinals"
    assert by_team[1].state == "in"
    assert by_team[3].state == "in"
    assert by_team[1].title + by_team[3].title == pytest.approx(1.0)


def test_an_espn_league_still_in_its_regular_season_has_no_bracket() -> None:
    report = espn_report(_snapshot(), NOW)
    assert report is not None
    assert report.bracket is None
