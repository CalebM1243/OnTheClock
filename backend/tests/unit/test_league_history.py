"""A league's history (issue #1410): champions, all-time records, seasons and runs."""

from __future__ import annotations

from typing import Any, cast

from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.rivalry.compute import Game
from ontheclock.rivalry.history import Champion, Record, Run, history
from ontheclock.rivalry.service import RivalryService
from ontheclock.rivalry.sleeper import champion, read_games


def _game(season: int, week: int, a: int, b: int, pa: float, pb: float) -> Game:
    return Game(season, week, a, b, pa, pb)


def test_records_add_up_over_seasons_and_the_best_share_is_first() -> None:
    found = history(
        [
            _game(2025, 1, 1, 2, 100, 90),
            _game(2025, 2, 1, 2, 80, 80),
            _game(2026, 1, 1, 2, 70, 110),
            _game(2026, 2, 1, 2, 95, 90),
        ]
    )
    assert found.records == (
        Record(1, 2, 1, 1, 86.25, seasons=2),
        Record(2, 1, 2, 1, 92.5, seasons=2),
    )
    assert (found.first_season, found.last_season) == (2025, 2026)


def test_a_manager_who_left_and_came_back_counts_only_the_seasons_played() -> None:
    found = history(
        [
            _game(2024, 1, 1, 2, 100, 90),
            _game(2025, 1, 1, 3, 100, 90),  # 2 sat this one out
            _game(2026, 1, 1, 2, 90, 100),
        ]
    )
    assert {r.team: r.seasons for r in found.records} == {1: 3, 2: 2, 3: 1}


def test_equal_shares_are_told_apart_by_points() -> None:
    found = history([_game(2026, 1, 1, 2, 100, 100.0), _game(2026, 2, 1, 2, 90, 90.0)])
    assert [r.team for r in found.records] == [1, 2]
    found = history([_game(2026, 1, 1, 2, 90, 100), _game(2026, 2, 1, 2, 130, 100)])
    assert [r.team for r in found.records] == [1, 2]  # 1-1 each; 1 scored more


def test_best_and_worst_seasons_leave_out_a_season_barely_begun() -> None:
    games = [_game(2025, w, 1, 2, 100, 90) for w in (1, 2, 3)]
    games.append(_game(2025, 4, 1, 2, 90, 100))
    games.append(_game(2026, 1, 2, 1, 150, 90))  # one week of the new season
    found = history(games)
    assert found.best == Record(1, 3, 1, 0, 97.5, season=2025)
    assert found.worst == Record(2, 1, 3, 0, 92.5, season=2025)


def test_runs_stay_inside_one_season_and_a_tie_ends_one() -> None:
    games = [
        _game(2025, 13, 1, 2, 100, 90),
        _game(2025, 14, 1, 2, 100, 90),
        _game(2026, 1, 1, 2, 100, 90),  # a new season: the run starts over
        _game(2026, 2, 1, 2, 90, 90),
        _game(2026, 3, 1, 2, 100, 90),
    ]
    found = history(games)
    assert found.winning_run == Run(1, 2025, 2)
    assert found.losing_run == Run(2, 2025, 2)


def test_nothing_played_says_nothing() -> None:
    found = history([])
    assert (found.records, found.best, found.first_season) == ((), None, None)
    assert found.winning_run is None


ROSTERS = [{"roster_id": 1, "owner_id": "a"}, {"roster_id": 2, "owner_id": "b"}]


def _won(value: Any) -> Champion:
    league = {"metadata": {"latest_league_winner_roster_id": value}}
    return champion(2025, league, ROSTERS, {"a": 5, "b": 6})


def test_the_champion_is_the_manager_not_the_roster_number() -> None:
    assert _won("2") == Champion(2025, 6)
    assert _won(1) == Champion(2025, 5)
    for unknown in (None, 0, "0", "", "nobody", 9):
        assert _won(unknown) == Champion(2025, None)
    assert champion(2025, {}, ROSTERS, {}) == Champion(2025, None)


def test_a_champion_who_has_left_is_not_named() -> None:
    league = {"metadata": {"latest_league_winner_roster_id": "2"}}
    assert champion(2025, league, ROSTERS, {"a": 1}) == Champion(2025, None, former=True)
    orphan = [{"roster_id": 2, "owner_id": None}]
    assert champion(2025, league, orphan, {}) == Champion(2025, None, former=True)


class Chain:
    """Three seasons of two managers who swap roster numbers; the oldest says the newest
    came before it (a loop)."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def get_raw_nfl_state(self) -> Any:
        return {"season": "2026", "season_type": "post", "week": 18}

    async def get_raw(self, path: str) -> Any:
        self.calls.append(path)
        parts = path.strip("/").split("/")
        league = parts[1]
        if len(parts) == 2:
            season = {"3": "2026", "2": "2025", "1": "2024"}[league]
            return {
                "season": season,
                "status": "in_season" if league == "3" else "complete",
                "previous_league_id": {"3": "2", "2": "1", "1": "3"}[league],
                "settings": {"last_scored_leg": 1},
                "metadata": {"latest_league_winner_roster_id": "1"},
            }
        if parts[-1] == "rosters":
            first, second = ("b", "a") if league == "2" else ("a", "b")
            return [{"roster_id": 1, "owner_id": first}, {"roster_id": 2, "owner_id": second}]
        if parts[-1] == "users":
            return []
        return [
            {"roster_id": 1, "matchup_id": 1, "points": 100.0},
            {"roster_id": 2, "matchup_id": 1, "points": 90.0},
        ]


def test_a_league_that_names_no_winner_takes_it_from_the_final() -> None:
    bracket = [{"p": 3, "w": 1}, {"p": 1, "w": 2}]
    assert champion(2021, {}, ROSTERS, {"b": 6}, bracket) == champion(
        2021, {"metadata": {"latest_league_winner_roster_id": "2"}}, ROSTERS, {"b": 6}
    )
    assert champion(2021, {}, ROSTERS, {}, [{"p": 1, "w": None}]) == Champion(2021, None)
    said = {"metadata": {"latest_league_winner_roster_id": "1"}}
    assert champion(2021, said, ROSTERS, {}, bracket) == champion(2021, said, ROSTERS, {})


async def test_champions_follow_the_manager_and_a_loop_ends_the_chain() -> None:
    client = Chain()
    found = await read_games(cast(SleeperClient, client), "3")
    assert (found.seasons_read, len(found.games)) == (3, 3)
    # 2025's winner sat on roster 1, which was manager b then: this season's team 2.
    assert found.champions == (Champion(2025, 2), Champion(2024, 1))


def test_the_history_route_reads_no_more_than_rivalries_did() -> None:
    client = Chain()
    app = create_app(Settings(environment="test"))
    with TestClient(app) as api:
        app.state.rivalries = RivalryService(cast(SleeperClient, client))
        first = api.get("/api/v1/sleeper/leagues/3/rivalries")
        assert first.status_code == 200, first.text
        calls = len(client.calls)
        got = api.get("/api/v1/sleeper/leagues/3/history")
        assert got.status_code == 200, got.text
        assert len(client.calls) == calls
    body = got.json()
    assert [c["season"] for c in body["champions"]] == [2025, 2024]
    assert [r["team"] for r in body["records"]] == [1, 2]
    assert (body["firstSeason"], body["lastSeason"]) == (2024, 2026)
    assert "owner" not in got.text


def test_a_league_without_matchups_is_told_so_in_each_pages_words() -> None:
    class Points(Chain):
        async def get_raw(self, path: str) -> Any:
            got = await super().get_raw(path)
            if "/matchups/" in path:
                return [{**row, "matchup_id": None} for row in got]
            return got

    app = create_app(Settings(environment="test"))
    with TestClient(app) as api:
        app.state.rivalries = RivalryService(cast(SleeperClient, Points()))
        said = {
            page: api.get(f"/api/v1/sleeper/leagues/3/{page}")
            for page in ("history", "records", "rivalries")
        }
    start = "Teams in this league don't play each other, so there "
    assert {page: (got.status_code, got.json()["detail"]) for page, got in said.items()} == {
        "history": (409, f"{start}is no league history."),
        "records": (409, f"{start}is no record book."),
        "rivalries": (409, f"{start}are no rivalries."),
    }


def test_an_espn_history_comes_from_the_kept_games_without_champions() -> None:
    app = create_app(Settings(environment="test"))
    sent = {
        "teams": [1, 2],
        "myTeam": 2,
        "seasons": [
            {
                "season": season,
                "games": [{"week": 1, "home": 1, "away": 2, "homeScore": 90, "awayScore": 99}],
            }
            for season in (2025, 2026)
        ],
    }
    with TestClient(app) as api:
        path = "/api/v1/espn/leagues/77"
        assert api.get(f"{path}/history").status_code == 404
        assert api.post(f"{path}/rivalries", json=sent).status_code == 200
        body = api.get(f"{path}/history").json()
    assert body["champions"] == []
    assert body["myTeam"] == 2
    assert [r["team"] for r in body["records"]] == [2, 1]
    assert body["winningRun"] is None  # one game a season
