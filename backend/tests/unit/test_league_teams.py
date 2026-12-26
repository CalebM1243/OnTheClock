"""Which team is yours? The teams of a league from its link alone (issue #1707)."""

from __future__ import annotations

from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

PATH = "/api/v1/sleeper/leagues/1180/teams"


def _member(user_id: str, display: str, team: str | None = None, **more: Any) -> dict[str, Any]:
    meta = {"team_name": team} if team else {}
    return {"user_id": user_id, "display_name": display, "metadata": meta, **more}


def _league(fake: FakeSleeperAPI) -> None:
    fake.responses["/league/1180"] = {"league_id": "1180", "name": " Sunday Crew "}
    fake.responses["/league/1180/users"] = [
        _member("11", "Ann", "Gridiron Gang", username="ann_u", avatar="abc123"),
        _member("22", "benny"),
        _member("33", "Cleo"),
        _member("44", "two words"),
        _member("55", "Eve", "Eve's Own"),
    ]
    fake.responses["/league/1180/rosters"] = [
        {"roster_id": 2, "owner_id": "22"},
        {"roster_id": 1, "owner_id": "11"},
        {"roster_id": 3, "owner_id": "33"},
        {"roster_id": 4, "owner_id": "44"},
        {"roster_id": 5, "owner_id": None, "co_owners": ["55"]},
        {"roster_id": 6, "owner_id": None},
        {"roster_id": "7"},
    ]
    # "benny" is this manager's own name; "Cleo" is somebody else's.
    fake.responses["/user/benny"] = {"user_id": "22", "username": "benny"}
    fake.responses["/user/Cleo"] = {"user_id": "999", "username": "cleo"}


def _get(path: str = PATH, **settings: Any) -> httpx2.Response:
    app = create_app(Settings(environment="test", **settings))
    with TestClient(app) as api:
        return api.get(path)


def test_the_teams_with_their_names_and_managers(fake_sleeper: FakeSleeperAPI) -> None:
    _league(fake_sleeper)
    body = _get().json()
    assert body["name"] == "Sunday Crew"
    assert [(t["roster"], t["name"], t["manager"], t["taken"]) for t in body["teams"]] == [
        (1, "Gridiron Gang", "Ann", True),
        (2, None, "benny", True),
        (3, None, "Cleo", True),
        (4, None, "two words", True),
        (5, "Eve's Own", "Eve", True),
        (6, None, None, False),
    ]
    # Listing looks nobody up, and names no user.
    assert all(t["user"] is None for t in body["teams"])
    assert not [p for p in fake_sleeper.calls if p.startswith("/user/")]


@pytest.mark.parametrize(
    ("roster", "user"),
    [
        (1, "ann_u"),  # Sleeper sent the username
        (2, "benny"),  # none sent, and the display name is theirs
        (3, "33"),  # the display name is somebody else's
        (4, "44"),  # a display name that can't be a username
        (5, "55"),  # a co-manager, whose name Sleeper doesn't know
        (6, None),  # nobody runs it
    ],
)
def test_the_chosen_team_says_who_to_open_it_as(
    fake_sleeper: FakeSleeperAPI, roster: int, user: str | None
) -> None:
    _league(fake_sleeper)
    teams = _get(f"{PATH}?roster={roster}").json()["teams"]
    assert {t["roster"]: t["user"] for t in teams if t["user"]} == ({roster: user} if user else {})


def test_an_unknown_league(fake_sleeper: FakeSleeperAPI) -> None:
    assert _get().status_code == 404


def test_sleeper_not_answering(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.broken["/league/1180"] = 500
    assert _get().status_code == 503


@pytest.mark.parametrize("path", [f"{PATH}?roster=0", f"{PATH}?roster=65", PATH[:-6] + "x/teams"])
def test_odd_requests_are_refused(fake_sleeper: FakeSleeperAPI, path: str) -> None:
    assert _get(path).status_code == 422
    assert not fake_sleeper.calls
