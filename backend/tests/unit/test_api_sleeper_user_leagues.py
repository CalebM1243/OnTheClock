"""``GET /api/v1/sleeper/users/{username}/leagues``: the League page's list of a user's
leagues, so nobody has to find and paste a league link."""

from __future__ import annotations

import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

ME = "100000000000000001"


def _league(n: int, **extra: Any) -> dict[str, Any]:
    return {
        "league_id": f"11800000000000{n:05d}",
        "name": f"Secret league {n}",
        "season": "2026",
        "sport": "nfl",
        "total_rosters": 12,
        "settings": {"num_teams": 12, "type": 0},
        **extra,
    }


@pytest.fixture
def sleeper(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    fake_sleeper.responses.update({
        "/state/nfl": {"season": "2026", "league_season": "2026", "season_type": "regular"},
        "/user/me_user": {"user_id": ME, "username": "me_user"},
        f"/user/{ME}/leagues/nfl/2026": [_league(1), _league(2, total_rosters=10)],
    })  # fmt: skip
    return fake_sleeper


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def _get(name: str) -> Any:
    with _api() as api:
        return api.get(f"/api/v1/sleeper/users/{name}/leagues")


def test_lists_this_seasons_leagues(sleeper: FakeSleeperAPI) -> None:
    response = _get("me_user")
    assert response.status_code == 200, response.text
    assert response.json() == [
        {"leagueId": "1180000000000000001", "name": "Secret league 1", "teams": 12,
         "guillotine": False, "status": None, "draftId": None,
         "draftStart": None, "season": "2026", "previousLeagueId": None},
        {"leagueId": "1180000000000000002", "name": "Secret league 2", "teams": 10,
         "guillotine": False, "status": None, "draftId": None,
         "draftStart": None, "season": "2026", "previousLeagueId": None},
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("sent", "status", "draft_id"),
    [
        ({"status": "pre_draft", "draft_id": "9001"}, "pre_draft", "9001"),
        ({"status": "drafting", "draft_id": "9002"}, "drafting", "9002"),
        ({"status": "in_season", "draft_id": "9003"}, "in_season", "9003"),
        ({"status": "complete", "draft_id": "9004"}, "complete", "9004"),
        ({"status": "pre_draft"}, "pre_draft", None),
        ({"status": "pre_draft", "draft_id": None}, "pre_draft", None),
        ({"status": "soon", "draft_id": "x1"}, None, None),
        ({"status": 3, "draft_id": 7}, None, "7"),
        ({"status": ["pre_draft"]}, None, None),
        ({"draft_id": "9" * 40}, None, None),
    ],
)
def test_each_league_says_its_state_and_draft_or_null_when_odd(
    sleeper: FakeSleeperAPI, sent: dict[str, Any], status: str | None, draft_id: str | None
) -> None:
    sleeper.responses[f"/user/{ME}/leagues/nfl/2026"] = [_league(1, **sent)]
    only = _get("me_user").json()[0]
    assert (only["status"], only["draftId"]) == (status, draft_id)


def test_the_season_is_sleepers_league_season_not_the_calendar_one(
    sleeper: FakeSleeperAPI,
) -> None:
    sleeper.responses["/state/nfl"] = {"season": "2027", "league_season": "2026"}
    assert len(_get("me_user").json()) == 2
    sleeper.responses["/state/nfl"] = {"season": "2027", "league_season": "2027"}
    sleeper.responses[f"/user/{ME}/leagues/nfl/2027"] = [_league(3)]
    assert [x["leagueId"] for x in _get("me_user").json()] == ["1180000000000000003"]


def test_a_guillotine_league_is_marked_and_a_user_in_none_gets_an_empty_list(
    sleeper: FakeSleeperAPI,
) -> None:
    sleeper.responses[f"/user/{ME}/leagues/nfl/2026"] = [
        _league(1, settings={"type": 3}, total_rosters=None)
    ]
    only = _get("me_user").json()
    assert only[0]["guillotine"] is True
    sleeper.responses[f"/user/{ME}/leagues/nfl/2026"] = []
    response = _get("me_user")
    assert (response.status_code, response.json()) == (200, [])


def test_a_long_or_missing_name_is_cut_or_replaced(sleeper: FakeSleeperAPI) -> None:
    sleeper.responses[f"/user/{ME}/leagues/nfl/2026"] = [
        _league(1, name="x" * 400),
        _league(2, name=None),
        _league(3, name="  🏈 <b>bold</b>  "),
    ]
    names = [x["name"] for x in _get("me_user").json()]
    assert names == ["x" * 100, "Sleeper league", "🏈 <b>bold</b>"]


def test_at_most_fifty_leagues(sleeper: FakeSleeperAPI) -> None:
    sleeper.responses[f"/user/{ME}/leagues/nfl/2026"] = [_league(n) for n in range(80)]
    assert len(_get("me_user").json()) == 50


def test_only_nfl_leagues(sleeper: FakeSleeperAPI) -> None:
    sleeper.responses[f"/user/{ME}/leagues/nfl/2026"] = [_league(1), _league(2, sport="nba")]
    assert len(_get("me_user").json()) == 1


def test_unknown_user_is_404(sleeper: FakeSleeperAPI) -> None:
    assert _get("nobody_here").status_code == 404


@pytest.mark.parametrize("name", ["bad%20name", "a" * 41, "has-dash", "x.y"])
def test_a_bad_username_is_refused_before_sleeper_is_asked(
    sleeper: FakeSleeperAPI, name: str
) -> None:
    assert _get(name).status_code == 422
    assert sleeper.calls == []


def test_sleeper_down_is_503(sleeper: FakeSleeperAPI) -> None:
    sleeper.broken[f"/user/{ME}/leagues/nfl/2026"] = 500
    assert _get("me_user").status_code == 503


def test_a_season_that_is_not_a_number_is_502(sleeper: FakeSleeperAPI) -> None:
    sleeper.responses["/state/nfl"] = {"league_season": "soon"}
    assert _get("me_user").status_code == 502


def test_needs_the_same_key_as_the_other_league_routes() -> None:
    settings = Settings(
        environment="test", api_token=SecretStr("a-made-up-token"), api_requests_per_minute=100_000
    )
    with TestClient(create_app(settings)) as api:
        assert api.get("/api/v1/sleeper/users/me_user/leagues").status_code == 401


def test_names_never_reach_the_log(
    sleeper: FakeSleeperAPI, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        _get("me_user")
    assert "Secret league" not in caplog.text


START = 1_819_580_400_000


def _with_drafts(sleeper: FakeSleeperAPI, *drafts: Any) -> Any:
    sleeper.responses[f"/user/{ME}/leagues/nfl/2026"] = [
        _league(1, draft_id="9001", status="pre_draft"),
        _league(2, draft_id="9002", status="pre_draft"),
    ]
    sleeper.responses[f"/user/{ME}/drafts/nfl/2026"] = list(drafts)
    return _get("me_user").json()


def test_each_league_says_when_its_draft_starts(sleeper: FakeSleeperAPI) -> None:
    found = _with_drafts(
        sleeper,
        {"draft_id": "9001", "start_time": START},
        {"draft_id": "9002", "start_time": None},
        {"draft_id": "9999", "start_time": START},
    )
    assert [x["draftStart"] for x in found] == [START, None]


@pytest.mark.parametrize("odd", [{"start_time": 5}, {"start_time": "soon"}, {}])
def test_an_odd_or_missing_date_is_null(sleeper: FakeSleeperAPI, odd: dict[str, Any]) -> None:
    found = _with_drafts(sleeper, {"draft_id": "9001", **odd}, "not a draft")
    assert [x["draftStart"] for x in found] == [None, None]


def test_the_list_still_comes_when_the_drafts_cannot_be_read(sleeper: FakeSleeperAPI) -> None:
    sleeper.broken[f"/user/{ME}/drafts/nfl/2026"] = 500
    found = _with_drafts(sleeper)
    assert [(x["draftId"], x["draftStart"]) for x in found] == [("9001", None), ("9002", None)]


@pytest.mark.parametrize(
    ("sent", "earlier"),
    [("1170000000000000001", "1170000000000000001"), ("0", None), (None, None), ("x", None)],
)
def test_each_league_names_the_one_it_was_renewed_from(
    sleeper: FakeSleeperAPI, sent: str | None, earlier: str | None
) -> None:
    sleeper.responses[f"/user/{ME}/leagues/nfl/2026"] = [_league(1, previous_league_id=sent)]
    only = _get("me_user").json()[0]
    assert (only["previousLeagueId"], only["season"]) == (earlier, "2026")
