"""A finished ESPN league's rosters and player list (issue #2497): the teams as they ended,
each player's points of the season, and everything that gives advice still closed."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.espn_finished import NO_PLAYERS
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_player_view import ESPN, _api, _espn_body, _Players, league  # noqa: F401
from tests.unit.test_finished_league_after_the_waivers_read import _history
from tests.unit.test_league_copies import (  # noqa: F401
    LEAGUE,
    ROUTES,
    _snapshot,
    accounts,
    server,
)

OVER = "This league's season ended after week 15."
AFTER = {"period": 16, "finalScoringPeriod": 15, "regularWeeks": 13}
"""A read whose scoring period is past the league's last."""


@pytest.fixture
def api(league: FakeSleeperAPI) -> Iterator[TestClient]:  # noqa: F811
    with _api() as client:
        client.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        yield client


def _upload(api: TestClient, **change: Any) -> None:
    said = api.post(f"{ESPN}/waivers", json=_espn_body(**change))
    assert said.status_code == 200, said.text


def _get(api: TestClient, path: str, status: int = 200) -> Any:
    said = api.get(f"{ESPN}/{path}")
    assert said.status_code == status, (path, said.text)
    return said.json()


def test_a_finished_league_shows_its_teams_with_the_seasons_points(api: TestClient) -> None:
    _upload(api, **AFTER)
    body = _get(api, "trade-league?rosters=true")
    assert body["over"].startswith(OVER)
    assert (body["week"], body["weeksCounted"]) == (15, 0)
    mine, rivals = body["teams"]
    assert (mine["label"], mine["mine"], rivals["label"]) == ("Mine", True, "The Rivals")
    (theo,) = rivals["players"]
    assert (theo["playerId"], theo["name"], theo["team"]) == ("8", "Theo Theirs", "KC")
    # His games by Sleeper's number, in this league's scoring (two points a catch).
    assert theo["seasonPoints"] > 0
    assert theo["rosPoints"] == 0
    # No sure match: the name without a number.
    assert [p.get("seasonPoints") for p in mine["players"]] == [None, None]


def test_its_player_list_counts_the_whole_season(api: TestClient) -> None:
    _upload(api, **AFTER)
    body = _get(api, "players?over=1")
    assert body["over"].startswith(OVER)
    assert body["firstWeek"] == 1
    rows = {p["playerId"]: p for p in body["players"]}
    assert (rows["8"]["status"], rows["8"]["owner"]) == ("taken", "The Rivals")
    assert rows["1"]["status"] == "yours"
    assert (
        rows["8"]["points"]
        == _get(api, "trade-league?rosters=true")["teams"][1]["players"][0]["seasonPoints"]
    )


@pytest.mark.parametrize("path", ["trade-league", "waivers", "lineup"])
def test_advice_stays_closed(api: TestClient, path: str) -> None:
    _upload(api, **AFTER)
    assert OVER in _get(api, path, 409)["detail"]


def test_a_league_still_playing_answers_as_before(api: TestClient) -> None:
    _upload(api)
    body = _get(api, "trade-league?rosters=true")
    assert "over" not in body or body["over"] is None
    assert body == _get(api, "trade-league")
    assert _get(api, "players").get("over") is None


def test_without_sleepers_players_the_names_stay(api: TestClient) -> None:
    api.app.state.advice = None  # type: ignore[attr-defined]
    _upload(api, **AFTER)
    rivals = _get(api, "trade-league?rosters=true")["teams"][1]
    assert rivals["players"][0]["name"] == "Theo Theirs"
    assert rivals["players"][0].get("seasonPoints") is None
    assert {p["name"] for p in _get(api, "players")["players"]} >= {"Theo Theirs"}


# ------------------------------------------------------- a month on: only the history


@pytest.mark.parametrize("restart", [False, True])
def test_after_the_read_has_gone_the_history_gives_the_last_weeks_rosters(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
    restart: bool,
) -> None:
    jake = accounts["jake"]
    history = _history(over=True)
    with server(tmp_path) as client:
        said = client.post(ROUTES + "transactions", json=history, headers=jake)
        assert said.status_code == 200, said.text
        if not restart:
            _check_history(client, jake, history)
    if restart:
        with server(tmp_path) as client:
            _check_history(client, jake, history)


def _check_history(client: TestClient, who: dict[str, str], history: dict[str, Any]) -> None:
    said = client.get(ROUTES + "trade-league?rosters=true", headers=who)
    assert said.status_code == 200, said.text
    body = said.json()
    assert "season ended after week 14" in body["over"]
    last = max(history["weeks"], key=lambda w: w["week"])
    assert {t["teamId"]: sorted(p["playerId"] for p in t["players"]) for t in body["teams"]} == {
        str(t["id"]): sorted(str(p) for p in t["players"]) for t in last["teams"]
    }
    names = {str(p["id"]): p["fullName"] for p in history["players"]}
    assert all(p["name"] == names[p["playerId"]] for t in body["teams"] for p in t["players"])
    players = client.get(ROUTES + "players", headers=who)
    assert players.status_code == 200, players.text
    assert players.json()["total"] > 0
    assert client.get(ROUTES + "trade-league", headers=who).status_code == 409


def test_a_finished_history_with_no_rosters_says_what_to_do(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as client:
        said = client.post(ROUTES + "transactions", json=_history(over=True), headers=jake)
        assert said.status_code == 200, said.text
        app: Any = client.app
        app.state.espn_transactions._by_caller.clear()
        said = client.get(ROUTES + "trade-league?rosters=true", headers=jake)
    assert (said.status_code, said.json()["detail"]) == (409, NO_PLAYERS)


def test_another_account_sees_nothing_of_it(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake, sam = accounts["jake"], accounts["sam"]
    with server(tmp_path) as client:
        client.post(ROUTES + "transactions", json=_history(over=True), headers=sam)
        assert client.get(ROUTES + "trade-league?rosters=true", headers=jake).status_code == 404
        assert client.get(ROUTES + "players", headers=jake).status_code == 404
