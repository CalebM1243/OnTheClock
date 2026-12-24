"""``/sleeper/leagues/{id}/format?user=`` answers the user's seat in the league's draft."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.turns import Places
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

LEAGUE = "1180"
DRAFT = "55"
ME = "100000000000000001"
OTHER = "100000000000000002"


def _draft(order: dict[str, int] | None) -> dict[str, Any]:
    return {
        "draft_id": DRAFT,
        "league_id": LEAGUE,
        "type": "snake",
        "status": "pre_draft",
        "season": "2026",
        "settings": {"teams": 12, "rounds": 15},
        "draft_order": order,
    }


@pytest.fixture
def sleeper(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    fake_sleeper.responses[f"/league/{LEAGUE}"] = {
        "league_id": LEAGUE,
        "season": "2026",
        "status": "pre_draft",
        "draft_id": DRAFT,
        "settings": {"type": 0},
    }
    fake_sleeper.responses[f"/league/{LEAGUE}/rosters"] = [{"roster_id": 1, "players": []}]
    fake_sleeper.responses["/user/me_user"] = {"user_id": ME, "username": "me_user"}
    fake_sleeper.responses[f"/draft/{DRAFT}"] = _draft({OTHER: 1, ME: 7})
    return fake_sleeper


def _get(query: str = "?user=me_user", places: Places | None = None) -> tuple[int, dict[str, Any]]:
    app = create_app(Settings(environment="test"))
    with TestClient(app) as api:
        if places is not None:
            app.state.league_places = places
        response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/format{query}")
    return response.status_code, response.json()


def test_the_users_seat_is_read_from_the_draft_order(sleeper: FakeSleeperAPI) -> None:
    status, body = _get()
    assert (status, body["draftSlot"], body["draftId"]) == (200, 7, DRAFT)


def test_without_a_user_nothing_more_is_read(sleeper: FakeSleeperAPI) -> None:
    status, body = _get("")
    assert (status, body["draftSlot"]) == (200, None)
    assert not [c for c in sleeper.calls if c.startswith(("/user/", "/draft/"))]


@pytest.mark.parametrize("order", [None, {}, {OTHER: 1}, {ME: 0}])
def test_no_seat_when_the_order_is_not_set_or_the_user_is_not_in_it(
    sleeper: FakeSleeperAPI, order: dict[str, int] | None
) -> None:
    sleeper.responses[f"/draft/{DRAFT}"] = _draft(order)
    status, body = _get()
    assert (status, body["draftSlot"]) == (200, None)


@pytest.mark.parametrize("path", ["/user/me_user", f"/draft/{DRAFT}"])
@pytest.mark.parametrize("code", [404, 500])
def test_when_a_read_fails_the_format_still_answers(
    sleeper: FakeSleeperAPI, path: str, code: int
) -> None:
    sleeper.broken[path] = code
    status, body = _get()
    assert (status, body["draftSlot"], body["draftId"]) == (200, None, DRAFT)


def test_an_odd_draft_answer_gives_no_seat(sleeper: FakeSleeperAPI) -> None:
    sleeper.responses[f"/draft/{DRAFT}"] = ["odd"]
    status, body = _get()
    assert (status, body["draftSlot"]) == (200, None)


def test_a_league_with_no_draft_gives_no_seat(sleeper: FakeSleeperAPI) -> None:
    sleeper.responses[f"/league/{LEAGUE}"] = {
        "league_id": LEAGUE,
        "season": "2026",
        "status": "pre_draft",
        "settings": {"type": 0},
    }
    status, body = _get()
    assert (status, body["draftSlot"], body["draftId"]) == (200, None, None)
    assert not [c for c in sleeper.calls if c.startswith(("/user/", "/draft/"))]


def test_with_no_place_free_the_seat_is_not_read(sleeper: FakeSleeperAPI) -> None:
    status, body = _get(places=Places(most=0))
    assert (status, body["draftSlot"]) == (200, None)
    assert not [c for c in sleeper.calls if c.startswith(("/user/", "/draft/"))]


@pytest.mark.parametrize("user", ["bad name", "a" * 41, "x/y"])
def test_a_bad_username_is_refused(sleeper: FakeSleeperAPI, user: str) -> None:
    status, _ = _get(f"?user={user}")
    assert status == 422
