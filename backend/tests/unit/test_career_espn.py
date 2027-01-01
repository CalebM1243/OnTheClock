"""Your career in your ESPN leagues (issue #2537)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ontheclock.account_data import caller_key
from ontheclock.career.espn import my_seasons
from ontheclock.playoffodds.champions import Titled
from ontheclock.rivalry.compute import Game
from tests.unit.test_league_copies import _snapshot, accounts, server

__all__ = ["accounts"]  # the fixture, used by name
CAREER = "/api/v1/espn/career"


def _games(season: int, *scores: tuple[float, float]) -> dict[str, Any]:
    """Team 1 against team 2, a week for each pair of scores."""
    return {
        "season": season,
        "games": [
            {"week": week, "home": 1, "away": 2, "homeScore": mine, "awayScore": theirs}
            for week, (mine, theirs) in enumerate(scores, start=1)
        ],
    }


def _send(
    api: Any, who: dict[str, str], league: str, *seasons: dict[str, Any], **changes: Any
) -> None:
    body = {"teams": [1, 2], "myTeam": 1, "seasons": list(seasons), **changes}
    said = api.post(f"/api/v1/espn/leagues/{league}/rivalries", json=body, headers=who)
    assert said.status_code == 200, said.text


def _career(api: Any, who: dict[str, str]) -> list[dict[str, Any]]:
    said = api.get(CAREER, headers=who)
    assert said.status_code == 200, said.text
    leagues: list[dict[str, Any]] = said.json()["leagues"]
    return leagues


WON, LOST, TIED = (100.0, 90.0), (80.0, 90.0), (90.0, 90.0)


def test_a_season_counts_only_your_games_and_needs_three_of_them() -> None:
    games = [Game(2025, w, 1, 2, *score) for w, score in enumerate((WON, LOST, TIED), start=1)]
    games.append(Game(2025, 1, 3, 4, 200.0, 1.0))  # not yours
    games += [Game(2024, w, 2, 1, 90.0, 100.0) for w in (1, 2)]  # only two of yours
    (season,) = my_seasons(games, 1)
    assert (season.season, season.wins, season.losses, season.ties) == (2025, 1, 1, 1)
    assert (season.games, season.points_per_game) == (3, 90.0)


def test_four_seasons_of_one_league_newest_first(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        assert _career(api, jake) == []  # nothing saved
        seasons = [_games(year, WON, WON, LOST) for year in (2023, 2024, 2025, 2026)]
        _send(api, jake, "77", *seasons)
        (league,) = _career(api, jake)
    assert league["leagueId"] == "77"
    assert league["leftOut"] is False
    assert [s["season"] for s in league["seasons"]] == ["2026", "2025", "2024", "2023"]
    assert league["seasons"][0] == {
        "season": "2026",
        "wins": 2,
        "losses": 1,
        "ties": 0,
        "pointsPerGame": 93.33,
        "games": 3,
        "champion": None,
    }


def test_two_leagues_left_out_games_and_a_league_with_no_team_of_yours(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake, "77", _games(2025, WON, WON, WON), leftOut=4)
        _send(api, jake, "88", _games(2025, LOST, LOST, TIED))
        _send(api, jake, "99", _games(2025, WON, WON, WON), myTeam=None)
        _send(api, jake, "55", _games(2025, WON))  # too few games to say anything
        leagues = _career(api, jake)
    assert [(lg["leagueId"], lg["leftOut"]) for lg in leagues] == [("77", True), ("88", False)]


def test_nobody_else_s_saved_copy_is_read_and_a_restart_keeps_yours(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake, sam = accounts["jake"], accounts["sam"]
    with server(tmp_path) as api:
        _send(api, jake, "77", _games(2025, WON, WON, WON))
        assert _career(api, sam) == []
        _send(api, sam, "77", _games(2025, LOST, LOST, LOST), myTeam=1)
        assert _career(api, jake)[0]["seasons"][0]["wins"] == 3
        assert _career(api, sam)[0]["seasons"][0]["wins"] == 0
    with server(tmp_path) as api:  # memory is empty: the saved copy comes back
        assert _career(api, jake)[0]["seasons"][0]["wins"] == 3


def test_the_league_s_name_comes_from_another_read_of_it(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    history = _named_history("Sunday Club")
    with server(tmp_path) as api:
        _send(api, jake, "77", _games(2025, WON, WON, WON))
        assert _career(api, jake)[0]["name"] is None
        said = api.post("/api/v1/espn/leagues/77/transactions", json=history, headers=jake)
        assert said.status_code == 200, said.text
        assert _career(api, jake)[0]["name"] == "Sunday Club"


def _named_history(name: str) -> dict[str, Any]:
    return {**_snapshot("history"), "leagueName": name}


def test_a_title_is_yours_only_where_it_is_known(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        seasons = [_games(year, WON, WON, WON) for year in (2023, 2024, 2025, 2026)]
        _send(api, jake, "77", *seasons)
        store = api.app.state.champions  # type: ignore[attr-defined]
        caller = caller_key(1)  # jake is the first account
        store.put(caller, "77", Titled(2026, 1, "Mine"))  # not told: the newest season's number
        store.put(caller, "77", Titled(2025, 1, "Then"))  # not told, and an older season
        store.put(caller, "77", Titled(2024, 2, "Them", mine=False))
        store.put(caller, "77", Titled(2023, 2, "Me then", mine=True))
        (league,) = _career(api, jake)
    assert [s["champion"] for s in league["seasons"]] == [True, None, False, True]


def test_the_list_holds_no_league_after_it_has_answered(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake, "77", _games(2025, WON, WON, WON))
        _send(api, jake, "88", _games(2025, LOST, LOST, TIED))
        said = api.post(
            "/api/v1/espn/leagues/77/transactions",
            json=_named_history("Sunday Club"),
            headers=jake,
        )
        assert said.status_code == 200, said.text
        before = _career(api, jake)
    with server(tmp_path) as api:  # server limits: one league in memory at a time
        state = api.app.state  # type: ignore[attr-defined]
        assert _career(api, jake) == before
        assert _career(api, jake) == before  # from what the list remembers
        for store in (state.espn_rivalries, state.power_store, state.espn_transactions):
            assert not any(store._by_caller.values())
