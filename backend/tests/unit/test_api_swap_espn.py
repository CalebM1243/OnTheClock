"""``swap`` and ``player`` on a league the extension read on ESPN (issue #1147)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.main import create_app

LEAGUE = "42"
WAIVERS = f"/api/v1/espn/leagues/{LEAGUE}/waivers"
SWAP = f"/api/v1/espn/leagues/{LEAGUE}/swap"
PLAYER = f"/api/v1/espn/leagues/{LEAGUE}/player"
QB, RB, WR = 1, 2, 3
NAMES = {1: "Quinn Alpha", 2: "Quinn Bench", 3: "Rex One", 4: "Rex Two", 5: "Rex Three",
         6: "Walt One", 7: "Walt Two", 8: "Theo Theirs", 9: "Fay Free", 10: "Fab Free",
         11: "Sam Smith", 12: "Sue Smith"}  # fmt: skip
POINTS = {1: 20, 2: 1, 3: 15, 4: 2, 5: 1, 6: 12, 7: 3, 8: 30, 9: 15, 10: 11, 11: 5, 12: 4}
POSITION = {1: QB, 2: QB, 3: RB, 4: RB, 5: RB, 6: WR, 7: WR, 8: RB, 9: RB, 10: WR, 11: WR, 12: WR}


def _player(pid: int, **change: Any) -> dict[str, Any]:
    points = float(POINTS[pid])
    return {
        "id": pid,
        "fullName": NAMES[pid],
        "defaultPositionId": POSITION[pid],
        "projected": points,
        "seasonProjected": points * 14,
        "seasonPerGame": points,
        **change,
    }


def _team(team_id: int, players: list[int], **extra: Any) -> dict[str, Any]:
    return {"id": team_id, "players": players, "reserve": [], **extra}


def _body(**change: Any) -> dict[str, Any]:
    """A head-to-head league: QB, 2 RB, 2 WR and 2 bench spots, a full roster of seven."""
    body: dict[str, Any] = {
        "season": 2026,
        "period": 11,
        "teamId": 1,
        "lineupSlotCounts": {"0": 1, "2": 2, "4": 2, "20": 2},
        "regularWeeks": 14,
        "finalScoringPeriod": 17,
        "scoringType": "H2H_POINTS",
        "leagueType": 3,
        "teams": [
            _team(1, [1, 2, 3, 4, 5, 6, 7], name="Mine"),
            _team(2, [8], name="The Rivals"),
        ],
        "players": [_player(i) for i in range(1, 13)],
    }
    return body | change


@pytest.fixture
def api() -> Iterator[TestClient]:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as client:
        yield client


def _send(api: TestClient, **change: Any) -> dict[str, Any]:
    response = api.post(WAIVERS, json=_body(**change))
    assert response.status_code == 200, response.text
    answer: dict[str, Any] = response.json()
    return answer


def _swap(api: TestClient, **query: str) -> dict[str, Any]:
    response = api.get(SWAP, params=query)
    assert response.status_code == 200, response.text
    answer: dict[str, Any] = response.json()
    return answer


# ----------------------------------------------------------------- the same numbers


def test_the_first_move_the_page_suggests_gets_the_same_gain(api: TestClient) -> None:
    first = _send(api)["moves"][0]
    drop = {"drop": first["drop"]["playerId"]} if first["drop"] else {}
    asked = _swap(api, add=first["add"]["playerId"], **drop)
    assert asked["allowed"] is True
    assert asked["gain"] == first["gain"]
    assert asked["basis"] == "helper"
    chosen = _swap(api, add=first["add"]["playerId"])
    assert chosen["gain"] == first["gain"]
    assert chosen["drop"] == first["drop"]
    assert chosen["dropChosen"] is True


def test_the_same_with_a_spot_open_and_after_the_page_was_read_again(api: TestClient) -> None:
    teams = [_team(1, [1, 2, 3, 4, 5, 6], name="Mine"), _team(2, [8], name="The Rivals")]
    first = _send(api, teams=teams)["moves"][0]
    assert first["drop"] is None
    asked = _swap(api, add=first["add"]["playerId"])
    assert asked["gain"] == first["gain"]
    assert asked["drop"] is None
    assert asked["dropChosen"] is False
    # the kept read answers the same as the sent one
    kept = api.get(WAIVERS).json()["moves"][0]
    assert _swap(api, add=kept["add"]["playerId"])["gain"] == kept["gain"]


def test_a_move_in_a_knockout_league_is_valued_by_that_leagues_own_rule(api: TestClient) -> None:
    """Four teams are left, so the page's bids come from the guillotine rule, which counts
    every week left alike; swap says so and gives the page's own number."""
    teams = [
        _team(1, [1, 2, 3, 4, 5, 6, 7], name="Mine", faabSpent=820, waiverRank=4,
              eliminatedInWeek=0),
        _team(2, [8], name="The Rivals", faabSpent=900, waiverRank=1, eliminatedInWeek=0),
        _team(3, [], faabSpent=500, eliminatedInWeek=9),
        _team(4, [], faabSpent=500, eliminatedInWeek=9),
    ]  # fmt: skip
    knockout = {
        "teams": teams, "faabBudget": 1000, "faabSpent": 820, "leagueType": 6,
        "scoringType": "WEEKLY_ALL_PLAY_POINTS", "firstScoringPeriod": 8, "playoffTeams": 0,
        "regularWeeks": 18, "finalScoringPeriod": 14,
    }  # fmt: skip
    page = _send(api, **knockout)
    assert page["guillotine"] is not None
    first = page["moves"][0]
    assert first["weeksLeft"] == 4
    drop = {"drop": first["drop"]["playerId"]} if first["drop"] else {}
    asked = _swap(api, add=first["add"]["playerId"], **drop)
    assert asked["basis"] == "guillotine"
    assert asked["gain"] == first["gain"]
    assert asked["floor"] is None
    assert asked["weeks"] == 4
    assert asked["owner"] is None
    assert _swap(api, add="Theo Theirs")["owner"] == "The Rivals"
    assert api.get(PLAYER, params={"name": "Fay Free"}).json()["weeks"][0]["points"] == 15.0


def test_a_team_knocked_out_of_a_knockout_league_has_no_swaps(api: TestClient) -> None:
    teams = [
        _team(1, [], name="Mine", faabSpent=820, eliminatedInWeek=9),
        _team(2, [8], name="The Rivals", faabSpent=900, waiverRank=1, eliminatedInWeek=0),
    ]
    _send(api, teams=teams, leagueType=6, scoringType="WEEKLY_ALL_PLAY_POINTS", faabBudget=1000)
    answer = _swap(api, add="Fay Free")
    assert answer["allowed"] is False
    assert "knocked out" in answer["reasons"][0]
    assert answer["gain"] is None


# ------------------------------------------------------------------------ questions


def test_a_swap_and_where_the_numbers_come_from(api: TestClient) -> None:
    _send(api)
    body = _swap(api, add="Fay Free", drop="Rex Two")
    assert body["allowed"] is True
    assert body["gain"] > 0
    assert body["bestDrop"]["playerId"] == "5"  # Rex Three scores least of the bench
    assert body["thisWeekSource"] == "ESPN's projection for this week"
    assert "ESPN's season projection" in body["laterWeeksSource"]
    assert body["weeks"] == 4


def test_a_player_on_another_team_is_named_by_its_team(api: TestClient) -> None:
    _send(api)
    body = _swap(api, add="Theo Theirs", drop="Rex Three")
    assert body["allowed"] is False
    assert body["owner"] == "The Rivals"
    assert body["reasons"] == ["Theo Theirs is on The Rivals, so he can't be added."]


def test_a_team_without_a_name_is_a_number(api: TestClient) -> None:
    teams = [_team(1, [1, 2, 3, 4, 5, 6, 7]), _team(2, [8])]
    _send(api, teams=teams)
    assert _swap(api, add="Theo Theirs")["owner"] == "Team 2"


def test_my_own_player_and_a_drop_who_is_not_mine(api: TestClient) -> None:
    _send(api)
    assert _swap(api, add="Rex One")["reasons"] == ["Rex One is already on your team."]
    assert _swap(api, add="Fay Free", drop="Fab Free")["reasons"] == [
        "Fab Free is not on your team."
    ]


def test_a_player_whose_spot_is_locked_cannot_be_dropped(api: TestClient) -> None:
    players = [_player(i, **({"rosterLocked": True} if i == 5 else {})) for i in range(1, 13)]
    _send(api, players=players)
    body = _swap(api, add="Fay Free", drop="Rex Three")
    assert body["allowed"] is False
    assert "locked" in body["reasons"][0]
    assert body["gain"] is not None


def test_a_player_in_an_ir_slot_is_no_drop(api: TestClient) -> None:
    teams = [_team(1, [1, 2, 3, 4, 5, 6, 7], reserve=[4], name="Mine"), _team(2, [8])]
    players = [_player(i, **({"injuryStatus": "OUT"} if i == 4 else {})) for i in range(1, 13)]
    _send(api, teams=teams, players=players, lineupSlotCounts={"0": 1, "2": 2, "4": 2, "20": 1})
    body = _swap(api, add="Fay Free", drop="Rex Two")
    assert body["allowed"] is False
    assert "IR slot" in body["reasons"][0]
    assert api.get(PLAYER, params={"name": "Rex Two"}).json()["inReserve"] is True


def test_unknown_and_ambiguous_names(api: TestClient) -> None:
    _send(api)
    missing = api.get(SWAP, params={"add": "Nobody Atall"})
    assert missing.status_code == 404
    two = api.get(SWAP, params={"add": "Smith", "drop": "Rex Two"})
    assert two.status_code == 422
    choices = two.json()["detail"]["choices"]
    assert [c["playerId"] for c in choices] == ["11", "12"]
    assert _swap(api, add="11", drop="Rex Two")["add"]["name"] == "Sam Smith"


# -------------------------------------------------------------------------- player


def test_a_players_points_are_the_ones_on_the_waiver_page(api: TestClient) -> None:
    page = _send(api)
    for mine in page["roster"]:
        answer = api.get(PLAYER, params={"name": mine["playerId"]}).json()
        assert answer["player"] == mine
        assert answer["status"] == "yours"
        assert answer["weeks"][0]["points"] == (mine["counted"] or mine["projected"])
    free = api.get(PLAYER, params={"name": "Fay Free"}).json()
    assert (free["status"], free["owner"]) == ("free", None)
    assert [w["week"] for w in free["weeks"]] == [11, 12, 13, 14]
    taken = api.get(PLAYER, params={"name": "Theo Theirs"}).json()
    assert (taken["status"], taken["owner"]) == ("taken", "The Rivals")
    assert taken["thisWeekSource"] == "ESPN's projection for this week"


def test_the_same_points_as_the_lineup_page(api: TestClient) -> None:
    _send(api)
    lineup = api.get(f"/api/v1/espn/leagues/{LEAGUE}/lineup")
    assert lineup.status_code == 200, lineup.text
    seats = [s["player"] for s in lineup.json()["best"] if s["player"] is not None]
    assert seats
    for seat in seats:
        answer = api.get(PLAYER, params={"name": seat["playerId"]}).json()
        assert answer["player"]["projected"] == seat["projected"]
        assert answer["player"]["counted"] == seat["counted"]


# --------------------------------------------------------------------------- access


def test_a_league_not_read_yet_is_a_404_like_the_waiver_page(api: TestClient) -> None:
    waivers = api.get(WAIVERS)
    assert waivers.status_code == 404
    for response in (api.get(SWAP, params={"add": "x"}), api.get(PLAYER, params={"name": "x"})):
        assert (response.status_code, response.json()) == (404, waivers.json())


@pytest.fixture
def two_accounts(tmp_path: Path) -> Iterator[tuple[TestClient, dict[str, str]]]:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        keys = {name: store.create(name)[1] for name in ("jake", "sam")}
    app = create_app(
        Settings(environment="production", accounts_db=path, admin_token="a" * 40)  # type: ignore[arg-type]
    )
    with TestClient(app) as client:
        yield client, keys


def test_one_account_cannot_ask_about_anothers_league(
    two_accounts: tuple[TestClient, dict[str, str]],
) -> None:
    api, keys = two_accounts
    jake = {"Authorization": f"Bearer {keys['jake']}"}
    sam = {"Authorization": f"Bearer {keys['sam']}"}
    assert api.post(WAIVERS, json=_body(), headers=jake).status_code == 200
    mine = api.get(SWAP, params={"add": "Fay Free"}, headers=jake)
    assert mine.status_code == 200
    refused = api.get(WAIVERS, headers=sam)
    for response in (
        api.get(SWAP, params={"add": "Fay Free"}, headers=sam),
        api.get(PLAYER, params={"name": "Fay Free"}, headers=sam),
    ):
        assert (response.status_code, response.json()) == (404, refused.json())
    assert api.get(SWAP, params={"add": "Fay Free"}).status_code == 401
