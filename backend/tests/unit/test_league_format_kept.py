"""``/sleeper/leagues/{id}/format``: who a keeper league has kept before its draft (#1539)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

LEAGUE = "1181"


def _league(kind: int, status: str = "pre_draft", most: object = 2) -> dict[str, Any]:
    settings = {"type": kind} if most is None else {"type": kind, "max_keepers": most}
    return {"league_id": LEAGUE, "season": "2027", "status": status, "settings": settings}


def _get(sleeper: FakeSleeperAPI, league: dict[str, Any], rosters: object) -> dict[str, Any]:
    sleeper.responses[f"/league/{LEAGUE}"] = league
    sleeper.responses[f"/league/{LEAGUE}/rosters"] = rosters
    with TestClient(create_app(Settings(environment="test"))) as api:
        response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/format")
    assert response.status_code == 200
    found: dict[str, Any] = response.json()
    return found


def _rosters(*held: list[str] | None) -> list[dict[str, Any]]:
    return [{"roster_id": n, "players": players} for n, players in enumerate(held, 1)]


def test_the_rosters_of_a_keeper_league_are_who_is_kept(fake_sleeper: FakeSleeperAPI) -> None:
    body = _get(fake_sleeper, _league(1), _rosters(["10", "11"], ["12"], None))
    assert (body["kept"], body["keepersUnset"]) == (["10", "11", "12"], False)
    assert body["hasPlayers"] is True


def test_last_seasons_players_are_nobody_kept(fake_sleeper: FakeSleeperAPI) -> None:
    body = _get(fake_sleeper, _league(1), _rosters(["10"], ["11", "12", "13"]))
    assert (body["kept"], body["keepersUnset"]) == (None, True)


def test_chosen_keepers_are_kept_while_the_rosters_are_still_full(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    """A manager chooses keepers from last season's roster, which stays full until the draft."""
    rosters = _rosters(["10", "11", "12"], ["13", "14", "15"], ["16"], ["17", "18", "19"])
    rosters[0]["keepers"] = ["11", "10"]
    rosters[1]["keepers"] = ["15"]
    rosters[3]["keepers"] = None  # keeps nobody, or hasn't chosen
    body = _get(fake_sleeper, _league(1), rosters)
    assert (body["kept"], body["keepersUnset"]) == (["10", "11", "15"], False)


@pytest.mark.parametrize("chosen", [None, [], "11", [11]])
def test_no_keeper_chosen_is_not_set_yet(fake_sleeper: FakeSleeperAPI, chosen: object) -> None:
    rosters = [{"roster_id": 1, "players": ["10", "11", "12"], "keepers": chosen}]
    body = _get(fake_sleeper, _league(1), rosters)
    assert (body["kept"], body["keepersUnset"]) == (None, True)


@pytest.mark.parametrize(
    "league",
    [_league(0), _league(2), _league(1, "drafting"), _league(1, "in_season")],
    ids=["redraft", "dynasty", "during the draft", "in season"],
)
def test_nothing_is_said_of_other_leagues(
    fake_sleeper: FakeSleeperAPI, league: dict[str, Any]
) -> None:
    body = _get(fake_sleeper, league, _rosters(["10"]))
    assert (body["kept"], body["keepersUnset"]) == (None, False)


@pytest.mark.parametrize("most", [None, 0, "2"])
def test_without_a_keeper_limit_nobody_is_marked(
    fake_sleeper: FakeSleeperAPI, most: object
) -> None:
    body = _get(fake_sleeper, _league(1, most=most), _rosters(["10"]))
    assert (body["kept"], body["keepersUnset"]) == (None, False)


@pytest.mark.parametrize("rosters", [[], _rosters([], None), ["odd"]])
def test_empty_or_odd_rosters_say_nothing(fake_sleeper: FakeSleeperAPI, rosters: object) -> None:
    body = _get(fake_sleeper, _league(1), rosters)
    assert (body["kept"], body["keepersUnset"]) == (None, False)
