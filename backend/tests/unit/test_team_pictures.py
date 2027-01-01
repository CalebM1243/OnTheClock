"""Fantasy teams' own pictures (issue #1454): only addresses no person could have made up."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.team_pictures import espn_picture, sleeper_pictures
from tests.conftest import FakeSleeperAPI
from tests.unit.test_waiver_espn import LEAGUE, _api, _snapshot

STOCK = "https://g.espncdn.com/lm-static/logo-packs/core/Pets_1-ESPN/pets-07.svg"
ROUTE = f"/api/v1/espn/leagues/{LEAGUE}/waivers"


@pytest.mark.parametrize("good", [STOCK, "https://a.espncdn.com/i/teamlogos/nfl/500/kc.png"])
def test_espns_own_pictures_pass(good: str) -> None:
    assert espn_picture(good) == good


@pytest.mark.parametrize(
    "bad",
    [
        None,
        7,
        "",
        "https://example.com/me.png",
        "http://g.espncdn.com/lm-static/logo-packs/a.svg",
        "https://g.espncdn.com.evil.test/lm-static/logo-packs/a.svg",
        "https://g.espncdn.com@evil.test/lm-static/logo-packs/a.svg",
        "https://g.espncdn.com/lm-static/logo-packs/../../x.svg",
        "https://g.espncdn.com/lm-static/logo-packs/a.svg?to=https://evil.test",
        "https://g.espncdn.com/lm-static/logo-packs/a%2e%2e.svg",
        "https://g.espncdn.com/lm-static/logo-packs/a.svg\n",
        "https://g.espncdn.com/elsewhere/a.svg",
        "https://a.espncdn.com/combiner/i.png",
        "data:image/png;base64,AAAA",
        "javascript:alert(1)",
        "https://g.espncdn.com/lm-static/logo-packs/" + "a" * 200 + ".svg",
    ],
)
def test_any_other_address_is_dropped(bad: object) -> None:
    assert espn_picture(bad) is None


def _user(user: str, avatar: object = None, team: object = None) -> dict[str, Any]:
    return {"user_id": user, "avatar": avatar, "metadata": {"avatar": team}}


def test_sleepers_team_picture_wins_over_the_managers() -> None:
    rosters = [{"roster_id": n, "owner_id": str(n)} for n in range(1, 9)]
    users = [
        _user("1", "abc123"),
        _user("2", "abc123", "https://sleepercdn.com/uploads/team-2.jpg"),
        _user("3", "nfl_sf", "https://example.com/uploads/x.jpg"),
        _user("4", "../x"),
        _user("5", "https://example.com/me.png"),
        _user("6", "data:image/png,xx", "javascript:alert(1)"),
        _user("7", None, "https://sleepercdn.com/uploads/../x.jpg"),
        _user("8", 4),
    ]
    assert sleeper_pictures(rosters, users) == {
        "1": "abc123",
        "2": "uploads/team-2.jpg",
        "3": "nfl_sf",
    }


@pytest.mark.parametrize("odd", [None, "x", {}, [None, 3, {}]])
def test_odd_sleeper_data_gives_no_pictures(odd: object) -> None:
    assert sleeper_pictures(odd, odd) == {}


def _league(fake: FakeSleeperAPI) -> None:
    fake.responses["/league/1180/rosters"] = [{"roster_id": 1, "owner_id": "9"}]
    fake.responses["/league/1180/users"] = [_user("9", "abc123")]


@pytest.mark.parametrize(("on", "shown"), [(True, {"1": "abc123"}), (False, {})])
def test_the_sleeper_route(fake_sleeper: FakeSleeperAPI, on: bool, shown: dict[str, str]) -> None:
    _league(fake_sleeper)
    app = create_app(Settings(environment="test", player_pictures=on))
    with TestClient(app) as api:
        answer = api.get("/api/v1/sleeper/leagues/1180/pictures")
    assert answer.json() == {"pictures": shown}
    if not on:
        assert not fake_sleeper.calls


def test_a_failed_read_gives_no_pictures(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.router.get(url__regex=r".*/league/1180/.*").mock(return_value=httpx.Response(500))
    with TestClient(create_app(Settings(environment="test"))) as api:
        answer = api.get("/api/v1/sleeper/leagues/1180/pictures")
    assert (answer.status_code, answer.json()) == (200, {"pictures": {}})


def _with_logos(*logos: object) -> str:
    snapshot = _snapshot()
    for team, logo in zip(snapshot["teams"], logos, strict=False):
        team["logo"] = logo
    return json.dumps(snapshot)


def test_espn_pictures_are_listed_with_the_league() -> None:
    body = _with_logos(STOCK, "https://example.com/me.png")
    first = json.loads(body)["teams"][0]["id"]
    with _api() as api:
        assert api.post(ROUTE, content=body).status_code == 200
        (listed,) = api.get("/api/v1/espn/leagues").json()
    assert listed["pictures"] == {str(first): STOCK}


def test_espn_pictures_go_with_the_switch() -> None:
    with _api() as api:
        assert api.post(ROUTE, content=_with_logos(STOCK)).status_code == 200
        api.app.state.settings.player_pictures = False  # type: ignore[attr-defined]
        (listed,) = api.get("/api/v1/espn/leagues").json()
    assert listed["pictures"] == {}
