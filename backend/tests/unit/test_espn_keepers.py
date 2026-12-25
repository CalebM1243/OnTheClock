"""An ESPN keeper league before its draft says who is kept (#1635)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.espn_keepers import held_of, kept_of
from tests.unit.test_waiver_espn import LEAGUE, _api, _snapshot

ROUTE = f"/api/v1/espn/leagues/{LEAGUE}/waivers"


def _index(body: dict[str, Any]) -> SleeperIndex:
    """Sleeper's list with every player of the read, as id ``s<ESPN id>``."""
    return SleeperIndex(
        [
            SleeperPlayer(f"s{p['id']}", p["fullName"], None, None, espn_id=p["id"])
            for p in body["players"]
            if p["id"] > 0
        ]
    )


def _body(keepers: int | None, each: int | None, drafted: bool = False) -> dict[str, Any]:
    """The test league with ``keepers`` kept a team, each team cut to ``each`` players."""
    body = _snapshot()
    body["drafted"] = drafted
    if keepers is not None:
        body["keeperCount"] = keepers
    if each is not None:
        for team in body["teams"]:
            team["players"] = team["players"][:each]
            team["reserve"], team["starters"] = [], None
    body.pop("lineup", None)
    return body


class _Players:
    def __init__(self, index: SleeperIndex | None) -> None:
        self.index = index

    async def player_index(self) -> SleeperIndex | None:
        return self.index

    async def week_now(self, season: int) -> int | None:
        return None


def _listed(body: dict[str, Any], *, players: bool = True) -> dict[str, Any]:
    with _api() as api:
        answer = api.post(ROUTE, content=json.dumps(body))
        assert answer.status_code == 200, answer.text
        api.app.state.espn_news = _Players(_index(body) if players else None)  # type: ignore[attr-defined]
        return dict(api.get("/api/v1/espn/leagues").json()[0])


def _ids(body: dict[str, Any], team: int | None = None) -> set[str]:
    return {
        f"s{i}"
        for t in body["teams"]
        if team is None or t["id"] == team
        for i in t["players"]
        if i > 0
    }


@pytest.mark.parametrize("keepers", [2, 12])
def test_the_players_on_the_teams_are_the_kept_ones(keepers: int) -> None:
    body = _body(keepers, min(keepers, 3))
    listed = _listed(body)
    assert "keepersUnset" not in listed
    assert _ids(body) <= set(listed["kept"])
    assert _ids(body, body["teamId"]) <= {p["playerId"] for p in listed["myPlayers"]}


def test_a_team_holding_more_than_it_may_keep_means_the_keepers_are_not_set() -> None:
    body = _body(2, 3)
    listed = _listed(body)
    assert (listed.get("kept"), listed["keepersUnset"]) == (None, True)
    assert len(listed["myPlayers"]) == len(
        next(t for t in body["teams"] if t["id"] == body["teamId"])["players"]
    )


@pytest.mark.parametrize(
    "body",
    [
        _body(0, 2),  # no keepers
        _body(None, 2),  # an older extension
        _body(2, 2, drafted=True),
        _body(2, 0),  # nobody on any team
        _body(99, 2),  # more than any league keeps
    ],
)
def test_nothing_is_said_when_the_numbers_do_not_fit(body: dict[str, Any]) -> None:
    listed = _listed(body)
    assert not {"kept", "keepersUnset", "myPlayers"} & set(listed)


def test_nothing_is_said_without_the_player_list() -> None:
    listed = _listed(_body(2, 2), players=False)
    assert not {"kept", "keepersUnset", "myPlayers"} & set(listed)


def test_a_player_the_read_does_not_describe_says_nothing() -> None:
    body = _body(2, 2)
    body["teams"][0]["players"] = [999_999_999]
    assert held_of(EspnWaiverSnapshot.model_validate(body), 2) is None


def test_a_defense_is_kept_under_its_club_and_a_stranger_is_left_out() -> None:
    body = _body(2, 1)
    body["players"].append({"id": -16025, "fullName": "49ers D/ST", "defaultPositionId": 16})
    body["teams"][0]["players"] = [-16025]
    held = held_of(EspnWaiverSnapshot.model_validate(body), 2)
    assert held is not None
    assert kept_of(held, SleeperIndex([])).kept == ["SF"]


def test_the_trade_page_is_told_the_league_keeps_players() -> None:
    for keepers, said in ((2, True), (0, False)):
        with _api() as api:
            assert (
                api.post(ROUTE, content=json.dumps(_body(keepers, None, True))).status_code == 200
            )
            answer = api.get(f"/api/v1/espn/leagues/{LEAGUE}/trade-league")
            assert answer.status_code == 200, answer.text
            assert answer.json()["keepsPlayers"] is said
