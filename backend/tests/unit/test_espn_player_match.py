"""One player on both sites, where Sleeper's list has no ESPN number for him (three players
in four), on the real league's reads."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.api import espn_numbers
from ontheclock.api.ages import yours
from ontheclock.api.handcuffs import _sleeper_id
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from ontheclock.waivers.espn import EspnWaiverSnapshot

SNAPSHOT = Path(__file__).parents[1] / "fixtures/espn/league/snapshots/waivers.json"
LEAGUE = "/api/v1/espn/leagues/11111111"
BODY = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
CHASE, TEXANS = 4362628, -16034


def _named(number: int) -> str:
    return str(next(p["fullName"] for p in BODY["players"] if p["id"] == number))


def _newcomer() -> int:
    """A running back of the league that nflverse's rosters don't have yet, or stand-in."""
    known = {p["id"] for p in BODY["players"] if espn_numbers.sleeper_id_of(str(p["id"]))}
    backs = (p["id"] for p in BODY["players"] if p["defaultPositionId"] == 2)
    return int(next(number for number in backs if number not in known))


NEW = _newcomer()
PLAYERS = [
    SleeperPlayer("7564", "Ja'Marr Chase", Position.WR, "CIN", birth_date=date(2000, 3, 1)),
    SleeperPlayer("HOU", "Houston Texans", Position.DEF, "HOU"),
    SleeperPlayer("new", _named(NEW), Position.RB, None),
    SleeperPlayer("nobody", "Not In It", Position.RB, "KC"),
]
INDEX = SleeperIndex(PLAYERS)


@pytest.fixture
def api() -> Iterator[TestClient]:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))

    async def index() -> SleeperIndex:
        return INDEX

    with TestClient(app) as client:
        listed = {p.player_id: p for p in PLAYERS}
        app.state.sleeper_players = SimpleNamespace(positions=lambda: listed, index=index)
        app.state.advice.players = SimpleNamespace(index=index)
        assert client.post(f"{LEAGUE}/waivers", json=BODY).status_code == 200
        yield client


@pytest.mark.parametrize(("sleeper", "espn"), [("7564", CHASE), ("HOU", TEXANS), ("new", NEW)])
def test_a_player_without_a_number_opens_in_the_league(
    api: TestClient, sleeper: str, espn: int
) -> None:
    got = api.get(f"{LEAGUE}/players/{sleeper}", params={"from": "sleeper"})
    assert got.status_code == 200, got.text
    assert (got.json()["playerId"], got.json()["ahead"]["player"]["name"]) == (
        str(espn),
        _named(espn),
    )
    assert got.json()["status"] in {"yours", "taken", "free"}


def test_who_isnt_in_the_league_isnt_someone_else(api: TestClient) -> None:
    got = api.get(f"{LEAGUE}/players/nobody", params={"from": "sleeper"})
    assert got.status_code == 404


def test_numbers_go_both_ways() -> None:
    chase = PLAYERS[0]
    assert espn_numbers.espn_number(chase) == CHASE
    assert espn_numbers.player_of(INDEX, str(CHASE)) is chase
    assert espn_numbers.espn_number(PLAYERS[3]) is None
    assert espn_numbers.player_of(INDEX, "-16034") is None
    assert _sleeper_id(f"espn:{CHASE}", INDEX) == "7564"
    assert [y.player_id for y in yours(INDEX, "espn", [str(CHASE), "", "1"], 2026)] == ["7564"]


def test_sleepers_own_number_wins() -> None:
    noted = SleeperPlayer("7564", "Ja'Marr Chase", Position.WR, "CIN", espn_id=5)
    index = SleeperIndex([noted])
    assert espn_numbers.espn_number(noted) == 5
    assert espn_numbers.player_of(index, str(CHASE)) is None


def test_a_read_without_players_or_no_list_still_goes_by_number() -> None:
    snapshot = EspnWaiverSnapshot.model_validate(BODY)
    assert espn_numbers.number_of(None, None, "7564") == CHASE
    assert espn_numbers.number_of(snapshot, None, "new") is None
