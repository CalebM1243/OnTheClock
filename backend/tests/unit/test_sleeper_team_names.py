"""Team names on Sleeper leagues: only the name given to the team, never the manager's
own name, one shared reading, and the same answer on every route that sends names."""

from __future__ import annotations

from typing import Any, cast

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.adapters.sleeper.team_names import (
    MAX_NAME,
    owner_team_names,
    read_team_names,
    team_names_of,
)
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

# A manager's own name is a Sleeper username: it must never appear in any answer.
SECRET = "SecretUsername77"

USERS = [
    {"user_id": "u1", "display_name": SECRET + "A", "metadata": {"team_name": "  Lambs  "}},
    {"user_id": "u2", "display_name": SECRET + "B", "metadata": {}},
    {"user_id": "u3", "display_name": SECRET + "C"},
    {"user_id": "u4", "display_name": SECRET + "D", "metadata": {"team_name": "   "}},
]


def _roster(number: int, owner: str | None, **more: Any) -> dict[str, Any]:
    return {"roster_id": number, "owner_id": owner, **more}


# ---------------------------------------------------------------- the shared helper


def test_a_named_team_has_its_name_and_the_rest_have_none() -> None:
    rosters = [_roster(1, "u1"), _roster(2, "u2"), _roster(3, "u3"), _roster(4, "u4")]
    assert team_names_of(USERS, rosters) == {1: "Lambs"}


def test_a_display_name_is_never_a_team_name() -> None:
    names = team_names_of(USERS, [_roster(i, f"u{i}") for i in range(1, 5)])
    assert SECRET not in repr(names)
    assert owner_team_names(USERS) == {"u1": "Lambs"}


def test_a_co_owner_names_a_team_the_owner_left_unnamed() -> None:
    rosters = [_roster(1, "u2", co_owners=["u1"]), _roster(2, None, co_owners=["u1"])]
    assert team_names_of(USERS, rosters) == {1: "Lambs", 2: "Lambs"}


def test_the_owner_comes_before_a_co_owner() -> None:
    users = [
        {"user_id": "a", "metadata": {"team_name": "First"}},
        {"user_id": "b", "metadata": {"team_name": "Second"}},
    ]
    assert team_names_of(users, [_roster(1, "a", co_owners=["b"])]) == {1: "First"}


def test_a_long_name_is_cut_and_an_emoji_name_kept() -> None:
    users = [
        {"user_id": "a", "metadata": {"team_name": "x" * 200}},
        {"user_id": "b", "metadata": {"team_name": "🏈 Gridiron 🏈"}},
    ]
    names = team_names_of(users, [_roster(1, "a"), _roster(2, "b")])
    assert names == {1: "x" * MAX_NAME, 2: "🏈 Gridiron 🏈"}


def test_markup_is_kept_as_text_not_cleaned_or_run() -> None:
    users = [{"user_id": "a", "metadata": {"team_name": "<b>Bold</b> & co"}}]
    assert team_names_of(users, [_roster(1, "a")]) == {1: "<b>Bold</b> & co"}


@pytest.mark.parametrize("users", [None, "x", 3, {}, [None, 3, "u"], [{"user_id": 5}], [{}]])
def test_odd_users_give_no_names(users: Any) -> None:
    assert team_names_of(users, [_roster(1, "5")]) == {}


@pytest.mark.parametrize(
    "rosters",
    [None, "x", {}, [None], [{"roster_id": "1", "owner_id": "u1"}], [{"roster_id": True}]],
)
def test_odd_rosters_give_no_names(rosters: Any) -> None:
    assert team_names_of(USERS, rosters) == {}


@pytest.mark.parametrize("name", [None, 5, ["a"], {"a": 1}, True])
def test_a_team_name_that_is_not_text_is_ignored(name: Any) -> None:
    users = [{"user_id": "a", "metadata": {"team_name": name}}]
    assert team_names_of(users, [_roster(1, "a")]) == {}


class _Client:
    def __init__(self, answer: Any = None, error: Exception | None = None) -> None:
        self.answer, self.error, self.paths = answer, error, []  # type: ignore[var-annotated]

    async def get_raw(self, path: str) -> Any:
        self.paths.append(path)
        if self.error is not None:
            raise self.error
        return self.answer


async def test_the_read_is_one_users_call() -> None:
    client = _Client(USERS)
    names = await read_team_names(cast(SleeperClient, client), "55", [_roster(1, "u1")])
    assert names == {1: "Lambs"}
    assert client.paths == ["/league/55/users"]


@pytest.mark.parametrize(
    "error",
    [NotFoundError("x"), PlatformUnavailableError("x"), UnexpectedPayloadError("x")],
)
async def test_a_failed_read_gives_no_names_not_an_error(error: Exception) -> None:
    client = _Client(error=error)
    assert await read_team_names(cast(SleeperClient, client), "55", [_roster(1, "u1")]) == {}


async def test_sleepers_null_answer_gives_no_names() -> None:
    assert await read_team_names(cast(SleeperClient, _Client(None)), "55", [_roster(1, "u1")]) == {}


# ---------------------------------------------------------------- the routes


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def _users(fake: FakeSleeperAPI, league_id: str) -> None:
    fake.responses[f"/league/{league_id}/users"] = USERS


def _no_leak(response: Any) -> None:
    assert response.status_code == 200, response.text
    assert SECRET not in response.text


LEAGUE = "1180000000000000555"


def _points(roster_id: int, value: float) -> dict[str, Any]:
    player = f"p{roster_id}"
    return {
        "roster_id": roster_id, "matchup_id": 1, "points": value, "starters": [player],
        "players": [player], "players_points": {player: value},
    }  # fmt: skip


def _row(pid: str) -> dict[str, Any]:
    return {"player_id": pid, "stats": {"pts_std": 1}, "player": {
        "first_name": "P", "last_name": pid, "position": "RB", "team": "KC"}}  # fmt: skip


def _season_league(fake: FakeSleeperAPI) -> None:
    r = fake.responses
    r[f"/league/{LEAGUE}"] = {
        "league_id": LEAGUE, "season": "2026", "total_rosters": 4, "previous_league_id": "0",
        "roster_positions": ["RB", "BN"], "scoring_settings": {},
        "settings": {"type": 0, "playoff_week_start": 4, "playoff_teams": 2, "last_scored_leg": 3},
    }  # fmt: skip
    r[f"/league/{LEAGUE}/rosters"] = [
        _roster(1, "u1", players=["p1"], settings={}),
        _roster(2, "u2", players=["p2"], settings={}),
        _roster(3, "u3", players=["p3"], settings={}),
        _roster(4, "u4", players=["p4"], settings={}),
    ]
    r["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 3}
    for week in (1, 2, 3):
        r[f"/league/{LEAGUE}/matchups/{week}"] = [
            {**_points(1, 100.0 + week), "matchup_id": 1},
            {**_points(2, 90.0), "matchup_id": 1},
            {**_points(3, 80.0 + week), "matchup_id": 2},
            {**_points(4, 95.0), "matchup_id": 2},
        ]
        r[f"/league/{LEAGUE}/transactions/{week}"] = []
    fake.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        side_effect=lambda request: httpx.Response(200, json=[_row(f"p{i}") for i in range(1, 5)])
    )


def test_rivalries_send_the_team_names(fake_sleeper: FakeSleeperAPI) -> None:
    _season_league(fake_sleeper)
    _users(fake_sleeper, LEAGUE)
    with _api() as api:
        response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/rivalries")
        _no_leak(response)
        assert response.json()["teamNames"] == {"1": "Lambs"}


def test_rivalries_without_users_still_open(fake_sleeper: FakeSleeperAPI) -> None:
    _season_league(fake_sleeper)  # /users answers null
    with _api() as api:
        response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/rivalries")
        _no_leak(response)
        assert response.json()["teamNames"] == {}


def test_rivalries_read_users_once_however_many_seasons(fake_sleeper: FakeSleeperAPI) -> None:
    _season_league(fake_sleeper)
    _users(fake_sleeper, LEAGUE)
    before = "1180000000000000444"
    fake_sleeper.responses[f"/league/{LEAGUE}"]["previous_league_id"] = before
    fake_sleeper.responses[f"/league/{before}"] = {
        **fake_sleeper.responses[f"/league/{LEAGUE}"], "season": "2025", "previous_league_id": "0",
    }  # fmt: skip
    fake_sleeper.responses[f"/league/{before}/rosters"] = fake_sleeper.responses[
        f"/league/{LEAGUE}/rosters"
    ]
    with _api() as api:
        assert api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/rivalries").status_code == 200
    assert [c for c in fake_sleeper.calls if c.endswith("/users")] == [f"/league/{LEAGUE}/users"]


def test_playoff_odds_send_the_team_names(fake_sleeper: FakeSleeperAPI) -> None:
    _season_league(fake_sleeper)
    _users(fake_sleeper, LEAGUE)
    with _api() as api:
        response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/playoff-odds")
        _no_leak(response)
        assert response.json()["teamNames"] == {"1": "Lambs"}
        assert sum(1 for c in fake_sleeper.calls if c.endswith("/users")) == 1
        api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/playoff-odds")  # kept: no new read
        assert sum(1 for c in fake_sleeper.calls if c.endswith("/users")) == 1


def test_playoff_odds_without_users_still_open(fake_sleeper: FakeSleeperAPI) -> None:
    _season_league(fake_sleeper)
    with _api() as api:
        response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/playoff-odds")
        _no_leak(response)
        assert response.json()["teamNames"] == {}


def test_the_report_card_sends_the_team_names_to_every_tab(fake_sleeper: FakeSleeperAPI) -> None:
    _season_league(fake_sleeper)
    _users(fake_sleeper, LEAGUE)
    with _api() as api:
        response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/transactions")
        _no_leak(response)
        assert response.json()["teamNames"] == {"1": "Lambs"}
        assert sum(1 for c in fake_sleeper.calls if c.endswith("/users")) == 1


def test_the_report_card_without_users_still_opens(fake_sleeper: FakeSleeperAPI) -> None:
    _season_league(fake_sleeper)
    with _api() as api:
        response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/transactions")
        _no_leak(response)
        assert response.json()["teamNames"] == {}


def test_a_failing_users_read_does_not_fail_the_page(fake_sleeper: FakeSleeperAPI) -> None:
    _season_league(fake_sleeper)
    fake_sleeper.broken[f"/league/{LEAGUE}/users"] = 500
    with _api() as api:
        for tab in ("transactions", "rivalries", "playoff-odds"):
            response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/{tab}")
            _no_leak(response)
            assert response.json()["teamNames"] == {}


def test_the_power_rankings_still_use_the_same_names(fake_sleeper: FakeSleeperAPI) -> None:
    _season_league(fake_sleeper)
    _users(fake_sleeper, LEAGUE)
    with _api() as api:
        response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/power")
        _no_leak(response)
        assert "Lambs" in response.text
