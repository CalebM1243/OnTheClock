"""Every page that reads a Sleeper league or user waits for its account's others.

All accounts share one budget of calls to Sleeper, so a page that makes several takes a
place (``league_place``, :class:`ontheclock.api.turns.Places`). Each route has to ask for
it, and a new one is easily added without: this test finds every such route and fails on
one that doesn't, naming it. A route that shouldn't goes in :data:`WITHOUT`, with why.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from ontheclock.api.turns import Places
from ontheclock.api.waivers import league_place
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI
from tests.unit.test_route_auth import every_feature, every_route

WITHOUT: dict[str, str] = {
    "/api/v1/sleeper/leagues/{league_id}/format": "takes its place itself, for its second read",
    "/api/v1/sleeper/leagues/{league_id}/draft": "opens a draft, which never waits for pages",
    "/api/v1/sleeper/leagues/{league_id}/trade-ideas": "takes its place itself, for the read only",
}


def test_every_sleeper_league_page_takes_a_place(tmp_path: Path) -> None:
    pages = {
        path: any(d.call is league_place for d in route.dependant.dependencies)
        for path, route in every_route(create_app(every_feature(tmp_path)))
        if isinstance(route, APIRoute)
        and "/sleeper/" in path
        and ("{league_id}" in path or "{username}" in path)
    }
    assert len(pages) >= 14, f"found only {len(pages)}: have the paths changed?"
    missing = sorted(path for path, takes in pages.items() if not takes and path not in WITHOUT)
    assert missing == [], "add dependencies=[Depends(league_place)] to: " + ", ".join(missing)
    stale = sorted(path for path in WITHOUT if pages.get(path, True))
    assert stale == [], "no longer without a place, or gone: " + ", ".join(stale)


@pytest.mark.parametrize(
    "path",
    ["/api/v1/sleeper/users/me_user/leagues", "/api/v1/keepers/sleeper/1180?user=me_user"],
)
def test_an_account_with_too_many_waiting_is_told_to_try_again(
    fake_sleeper: FakeSleeperAPI, path: str
) -> None:
    app = create_app(Settings(environment="test"))
    with TestClient(app) as api:
        app.state.league_places = Places(most=0)
        response = api.get(path)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "30"
    # Refused before any call for the league or the user.
    assert not [p for p in fake_sleeper.calls if p.startswith(("/user/", "/league/"))]


def _format(fake_sleeper: FakeSleeperAPI, places: Places) -> tuple[int, dict[str, object]]:
    fake_sleeper.responses["/league/1180"] = {
        "league_id": "1180",
        "season": "2026",
        "status": "pre_draft",
        "draft_id": "55",
        "settings": {"type": 2},
    }
    fake_sleeper.responses["/league/1180/rosters"] = [{"roster_id": 1, "players": ["4046"]}]
    app = create_app(Settings(environment="test"))
    with TestClient(app) as api:
        app.state.league_places = places
        response = api.get("/api/v1/sleeper/leagues/1180/format")
    body: dict[str, object] = response.json()
    return response.status_code, body


def test_the_format_read_waits_its_turn_like_the_other_league_reads(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    # A place is free: the second read is made and answered.
    assert _format(fake_sleeper, Places())[1]["hasPlayers"] is True
    assert "/league/1180/rosters" in fake_sleeper.calls
    # No place is free: the format still answers, the second read is not made.
    fake_sleeper.calls.clear()
    status, body = _format(fake_sleeper, Places(most=0))
    assert (status, body["hasPlayers"], body["draftId"]) == (200, None, "55")
    assert "/league/1180/rosters" not in fake_sleeper.calls
