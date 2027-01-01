"""Who has each player (issue #2262): the same marks for one league as Sleeper's and as an
ESPN read of it, and "free" only when sure."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.league_owners import UNKNOWN, Owners, espn_owners, sleeper_owners
from ontheclock.main import create_app
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.espn_store import Kept
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import LEAGUE, ROUTE, install
from tests.unit import test_api_swap_espn as espn

NOW = datetime(2026, 11, 18, 12, tzinfo=UTC)
DETROIT = -16008
QB, RB, DEF = 1, 2, 16


def _man(player_id: str, name: str, espn_id: int | None, position: Position = Position.RB,
         team: str | None = "KC") -> SleeperPlayer:  # fmt: skip
    return SleeperPlayer(player_id, name, position, team, espn_id=espn_id)


INDEX = SleeperIndex(
    [
        _man("m", "My Back", 1),
        _man("t", "Their Back", 2),
        _man("f", "Free Back", 3),
        _man("w", "Waiver Back", 4),
        _man("x", "Deep Back", 99),
        _man("DET", "DET D/ST", None, Position.DEF, "DET"),
        _man("KC", "KC D/ST", None, Position.DEF),
        _man("lb", "Big Hitter", 5, Position.LB),
        _man("no-number", "Named Only", None),
    ]
)


def _who(espn_id: int, name: str, position: int = RB, **more: Any) -> dict[str, Any]:
    return {"id": espn_id, "fullName": name, "defaultPositionId": position, **more}


PLAYERS = [
    _who(1, "My Back"),
    _who(2, "Their Back"),
    _who(3, "Free Back", status="FREEAGENT"),
    _who(4, "Waiver Back", status="WAIVERS"),
    _who(DETROIT, "Lions D/ST", DEF),
    _who(5, "Big Hitter", 11),
]


def _snapshot(players: list[dict[str, Any]], mine: list[int], theirs: list[int],
              **more: Any) -> EspnWaiverSnapshot:  # fmt: skip
    body = espn._body(
        players=players,
        teams=[espn._team(1, mine), espn._team(2, theirs)],
        **more,
    )
    return EspnWaiverSnapshot.model_validate(body)


def _kept(snapshot: EspnWaiverSnapshot, age: timedelta = timedelta(hours=1)) -> Kept:
    return Kept("42", 2026, None, NOW - age, 0.0, snapshot=snapshot)  # type: ignore[arg-type]


def _owners(players: list[dict[str, Any]] = PLAYERS, mine: list[int] | None = None,
            theirs: list[int] | None = None, index: SleeperIndex = INDEX,
            **more: Any) -> Owners:  # fmt: skip
    snapshot = _snapshot(players, mine or [1], theirs or [2, DETROIT, 5], **more)
    return espn_owners(_kept(snapshot), index, NOW)


def _status(owners: Owners, player_id: str) -> str | None:
    mark = owners.of(player_id)
    return None if mark is None else mark.status


def test_every_kind_of_mark() -> None:
    owners = _owners()
    assert {i: _status(owners, i) for i in ("m", "t", "f", "w", "DET", "KC", "lb")} == {
        "m": "yours",
        "t": "taken",
        "f": "free",
        "w": "waivers",
        "DET": "taken",
        "KC": "free",
        "lb": "taken",
    }
    assert owners.of("t").team == "Team 2"  # type: ignore[union-attr]
    assert owners.read_at == NOW - timedelta(hours=1)


def test_a_player_not_in_the_read_is_free_only_when_he_would_have_matched() -> None:
    owners = _owners()
    assert _status(owners, "x") == "free"
    assert owners.of("no-number") is None
    assert owners.of("nobody-has-this-id") is None


def test_a_rostered_player_with_no_match_keeps_his_namesake_from_being_free() -> None:
    players = [*PLAYERS, _who(700, "Deep Back")]  # Sleeper gives that name the number 99
    owners = _owners(players, theirs=[2, 700])
    assert owners.of("x") is None
    assert _status(owners, "f") == "free"


def test_a_name_with_one_hit_matches_and_two_of_a_name_do_not() -> None:
    one = _owners([*PLAYERS, _who(800, "Named Only")], theirs=[800])
    assert _status(one, "no-number") == "taken"
    twice = [*PLAYERS, _who(800, "Named Only"), _who(801, "Named Only")]
    assert _owners(twice, theirs=[800]).of("no-number") is None
    two_there = SleeperIndex(
        [*INDEX.players.values(), _man("other", "Named Only", None, team="DET")]
    )
    owners = _owners([*PLAYERS, _who(800, "Named Only")], theirs=[800], index=two_there)
    assert owners.of("no-number") is None
    assert owners.of("other") is None


def test_an_old_read_no_read_and_no_player_list_say_nothing() -> None:
    snapshot = _snapshot(PLAYERS, [1], [2])
    old = espn_owners(_kept(snapshot, timedelta(hours=25)), INDEX, NOW)
    for owners in (old, espn_owners(None, INDEX, NOW), espn_owners(_kept(snapshot), None, NOW)):
        assert not owners.known
        assert owners.of("m") is None
        assert owners.of("x") is None
    assert UNKNOWN.of("m") is None


def test_a_knocked_out_teams_players_are_free() -> None:
    body = espn._body(
        players=PLAYERS,
        leagueType=6,
        teams=[espn._team(1, [1]), espn._team(2, [2], eliminatedInWeek=10)],
    )
    owners = espn_owners(_kept(EspnWaiverSnapshot.model_validate(body)), INDEX, NOW)
    assert _status(owners, "t") == "free"


def test_sleeper_reserve_and_co_managers() -> None:
    rosters = [
        {"roster_id": 1, "owner_id": "9", "co_owners": ["7"], "players": ["m"], "reserve": ["r"]},
        {"roster_id": 2, "owner_id": "8", "players": ["t"], "taxi": ["x"]},
    ]
    owners = sleeper_owners(rosters, None, "7")
    assert [_status(owners, i) for i in ("m", "r", "t", "x", "f")] == [
        "yours", "yours", "taken", "taken", "free",
    ]  # fmt: skip
    assert not sleeper_owners(None, None, "7").known
    assert _status(sleeper_owners(rosters, None, None), "m") == "taken"


def test_the_same_league_marks_the_same_on_both_sites() -> None:
    sleeper = sleeper_owners(
        [
            {"roster_id": 1, "owner_id": "me", "players": ["m"]},
            {"roster_id": 2, "owner_id": "2", "players": ["t", "DET", "lb"]},
        ],
        None,
        "me",
    )
    on_espn = _owners()
    for player_id in ("m", "t", "DET", "lb", "f", "x", "KC"):
        assert sleeper.of(player_id) == on_espn.of(player_id), player_id


# ------------------------------------------------------------------------- the routes


class _Players:
    async def player_index(self) -> SleeperIndex:
        return INDEX


@pytest.fixture
def api(fake_sleeper: FakeSleeperAPI) -> Iterator[TestClient]:
    install(fake_sleeper)
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as client:
        yield client


def test_the_sleeper_route(api: TestClient) -> None:
    response = api.get(f"{ROUTE}/owners", params={"user": "me_user", "ids": "q1,theirs,fa"})
    assert response.status_code == 200, response.text
    assert response.json() == {
        "players": {
            "q1": {"status": "yours", "team": None},
            "theirs": {"status": "taken", "team": "The Rivals"},
            "fa": {"status": "free", "team": None},
        },
        "known": True,
        "readAt": None,
    }


def test_the_sleeper_rosters_are_kept_a_minute(
    api: TestClient, fake_sleeper: FakeSleeperAPI
) -> None:
    ask = {"user": "me_user", "ids": "fa"}
    assert api.get(f"{ROUTE}/owners", params=ask).status_code == 200
    fake_sleeper.responses[f"/league/{LEAGUE}/rosters"] = []
    assert api.get(f"{ROUTE}/owners", params=ask).json()["players"]["fa"]["status"] == "free"


def test_the_espn_route(api: TestClient) -> None:
    path = f"/api/v1/espn/leagues/{espn.LEAGUE}/owners"
    unread = api.get(path, params={"ids": "m"})
    assert unread.json() == {"players": {}, "known": False, "readAt": None}
    assert api.post(espn.WAIVERS, json=espn._body(players=[
        _who(i, f"Man {i}", projected=1.0) for i in range(1, 9)
    ])).status_code == 200  # fmt: skip
    api.app.state.espn_news = _Players()  # type: ignore[attr-defined]
    body = api.get(path, params={"ids": "m,x,nosuch"}).json()
    assert "known" in body, body
    assert body["known"]
    assert body["readAt"]
    assert body["players"] == {
        "m": {"status": "yours", "team": None},
        "x": {"status": "free", "team": None},
    }


@pytest.mark.parametrize("ids", ["", "a b", ",".join(["1"] * 301)])
def test_what_is_not_a_list_of_ids_is_refused(api: TestClient, ids: str) -> None:
    response = api.get("/api/v1/espn/leagues/42/owners", params={"ids": ids})
    assert response.status_code == 422
