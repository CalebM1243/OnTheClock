"""``GET .../lineup/matchup``: both lineups of this week's matchup, slot by slot."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.api.lineup import NO_MATCHUP, NO_SUCH_TEAM
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _api, _espn, _knockout, _matchups, league
from tests.unit.test_trades_api import LEAGUE, ROUTE
from tests.unit.test_waiver_espn import LEAGUE as ESPN_LEAGUE

__all__ = ["league"]  # the Sleeper fixture, used by name

ESPN = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"


def _read(fake: FakeSleeperAPI, matchups: object, user: str = "me_user") -> Any:
    fake.responses[f"/league/{LEAGUE}/matchups/9"] = matchups
    with _api() as api:
        return api.get(f"{ROUTE}/lineup/matchup", params={"user": user})


def _ids(seats: list[dict[str, Any]], side: str) -> list[str | None]:
    return [s[side] and s[side]["playerId"] for s in seats]


def test_a_sleeper_matchup_shows_both_set_lineups(league: FakeSleeperAPI) -> None:
    response = _read(league, _matchups(["q1", "r1", "0", "0"], ["q2", "r2", "0", "0"]))
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["week"], body["mine"]["name"], body["theirs"]["name"]) == (9, "Mine", "Team 2")
    assert (body["mine"]["shown"], body["theirs"]["shown"]) == ("set", "set")
    assert [s["slot"] for s in body["seats"]] == ["QB", "RB", "WR", "FLEX"]
    assert _ids(body["seats"], "mine") == ["q1", "r1", None, None]  # what is set, not the best
    assert _ids(body["seats"], "theirs") == ["q2", "r2", None, None]
    assert "w1" in [p["playerId"] for p in body["mine"]["bench"]]
    assert body["mine"]["scored"] is None  # nobody has kicked off
    points = [s["mine"]["projected"] for s in body["seats"] if s["mine"]]
    assert body["mine"]["projected"] == pytest.approx(sum(points), abs=0.2)


@pytest.mark.parametrize("matchups", [_matchups(["q1"], ["q2"], other=2), []])
def test_no_opponent_is_said_so(league: FakeSleeperAPI, matchups: object) -> None:
    response = _read(league, matchups)
    assert (response.status_code, response.json()["detail"]) == (409, NO_MATCHUP)


def test_a_stranger_to_the_league_is_refused(league: FakeSleeperAPI) -> None:
    league.responses["/user/me_user"] = {"user_id": "999", "username": "me_user"}
    assert _read(league, []).status_code == 404


def test_odd_input_never_reaches_sleeper(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.get("/api/v1/sleeper/leagues/abc/lineup/matchup?user=a").status_code == 422
        assert api.get(f"{ROUTE}/lineup/matchup").status_code == 422
    assert league.router.calls.call_count == 0


def test_an_espn_matchup_agrees_with_its_lineup_tab() -> None:
    with _api() as api:
        assert api.get(f"{ESPN}/lineup/matchup").status_code == 404
        assert api.post(f"{ESPN}/waivers", content=json.dumps(_espn())).status_code == 200
        body = api.get(f"{ESPN}/lineup/matchup").json()
        tab = api.get(f"{ESPN}/lineup").json()
    assert (body["mine"]["name"], body["theirs"]["name"]) == (tab["team"], tab["opponent"])
    assert body["mine"]["projected"] == pytest.approx(tab["pointsSet"], abs=0.1)
    assert len([p for p in _ids(body["seats"], "mine") if p]) == 1  # one starter set
    assert _ids(body["seats"], "mine").count(None) == len(body["seats"]) - 1


def test_a_guillotine_league_has_no_matchup() -> None:
    raw = _knockout({"eliminatedInWeek": 0})
    with _api() as api:
        assert api.post(f"{ESPN}/waivers", content=json.dumps(raw)).status_code == 200
        response = api.get(f"{ESPN}/lineup/matchup")
    assert (response.status_code, response.json()["detail"]) == (409, NO_MATCHUP)


def test_only_the_account_that_read_an_espn_league_sees_it(tmp_path: Any) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as made:
        one, two = ({"Authorization": f"Bearer {made.create(name)[1]}"} for name in ("jake", "sam"))
    settings = Settings(environment="test", accounts_db=path)
    with TestClient(create_app(settings)) as api:
        posted = api.post(f"{ESPN}/waivers", content=json.dumps(_espn()), headers=one)
        assert posted.status_code == 200
        assert api.get(f"{ESPN}/lineup/matchup", headers=one).status_code == 200
        assert api.get(f"{ESPN}/lineup/matchup", headers=two).status_code == 404
        for route in (f"{ESPN}/lineup/matchup", f"{ROUTE}/lineup/matchup?user=me_user"):
            assert api.get(route).status_code == 401


def test_any_sleeper_team_of_the_league_gives_that_team_s_game(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}/matchups/9"] = _matchups(
        ["q1", "r1", "0", "0"], ["q2", "r2", "0", "0"]
    )
    with _api() as api:

        def game(**params: str) -> Any:
            return api.get(f"{ROUTE}/lineup/matchup", params={"user": "me_user", **params})

        own = game()
        assert game(team="1").content == own.content  # byte for byte
        swapped = game(team="2").json()
        unknown = game(team="31")
        assert game(team="x").status_code == 422
    body = own.json()
    assert (swapped["mine"], swapped["theirs"]) == (body["theirs"], body["mine"])
    assert _ids(swapped["seats"], "mine") == _ids(body["seats"], "theirs")
    assert (unknown.status_code, unknown.json()) == (404, {"detail": NO_SUCH_TEAM})


def test_any_espn_team_gives_that_team_s_game() -> None:
    raw = _espn()
    one, two = raw["teams"][:2]
    # Two more teams, each with half of one of the first two teams' players.
    for base, number in ((one, 71), (two, 72)):
        kept, moved = base["players"][::2], base["players"][1::2]
        base["players"], base["starters"] = kept, kept[:1]
        raw["teams"].append(
            base
            | {"id": number, "name": f"Team {number}", "players": moved}
            | {"starters": moved[:1], "reserve": []}
        )
    first, second, third, fourth = one["id"], two["id"], 71, 72
    raw["games"] = [[first, second], [third, fourth]]
    raw["actuals"] = True
    with _api() as api:
        assert api.post(f"{ESPN}/waivers", content=json.dumps(raw)).status_code == 200
        names = {}
        for number in (first, second, third, fourth):
            body = api.get(f"{ESPN}/lineup/matchup", params={"team": str(number)}).json()
            names[number] = (body["mine"]["teamId"], body["theirs"]["teamId"])
        third_game = api.get(f"{ESPN}/lineup/matchup", params={"team": str(third)}).json()
        fourth_game = api.get(f"{ESPN}/lineup/matchup", params={"team": str(fourth)}).json()
        unknown = api.get(f"{ESPN}/lineup/matchup", params={"team": "999"})
    assert names == {
        first: (str(first), str(second)),
        second: (str(second), str(first)),
        third: (str(third), str(fourth)),
        fourth: (str(fourth), str(third)),
    }
    assert third_game["mine"] == fourth_game["theirs"]
    assert third_game["theirs"] == fourth_game["mine"]
    assert unknown.status_code == 404
