"""Site search's list of players (``GET /api/v1/nfl/players/names``, issue #2079)."""

from __future__ import annotations

import contextlib
import gzip
import json
from collections.abc import Callable, Iterator
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api import player_names
from ontheclock.api.player_names import BY_PICK, names_of
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app

URL = "/api/v1/nfl/players/names"


def player(
    pid: str, name: str, team: str | None, position: Position | None = Position.RB
) -> SleeperPlayer:
    return SleeperPlayer(player_id=pid, name=name, position=position, team=team)


def listed(*players: SleeperPlayer) -> dict[str, SleeperPlayer]:
    return {p.player_id: p for p in players}


def test_clubbed_and_most_drafted_players_in_pick_order() -> None:
    found = listed(
        player("1", "Zed Last", "DET"),
        player("2", "Amy First", "KC"),
        player("3", "Cut But Drafted", None),
        player("4", "Cut And Forgotten", None),
        player("5", "A Lineman", "KC", None),
    )
    got = names_of(found, {"2": 1.5, "3": 40.0})
    assert [row[0] for row in got] == ["2", "3", "1"]
    assert got[1] == ["3", "Cut But Drafted", "RB", None]


def test_a_defense_goes_by_its_clubs_whole_name() -> None:
    found = listed(player("HOU", "HOU D/ST", "HOU", Position.DEF))
    assert names_of(found, {}) == [["HOU", "Houston Texans", "DEF", "HOU"]]


def test_only_the_first_by_pick_count_without_a_club() -> None:
    cut = [player(str(i), f"Free {i}", None) for i in range(BY_PICK + 5)]
    got = names_of(listed(*cut), {p.player_id: float(i) for i, p in enumerate(cut)})
    assert len(got) == BY_PICK


def test_a_full_league_of_players_stays_small() -> None:
    clubs = ["ARI", "BAL", "CHI", "DET", "GB", "KC", "LAR", "SF"]
    many = [
        player(str(4000 + i * 7), f"Firstname{i % 97} Lastname{i}", clubs[i % 8])
        for i in range(2500)
    ]
    body = json.dumps({"players": names_of(listed(*many), {})}, separators=(",", ":"))
    assert len(gzip.compress(body.encode())) < 40_000


type AppWith = Callable[[dict[str, SleeperPlayer]], TestClient]


@pytest.fixture
def app_with() -> Iterator[AppWith]:
    """Started apps, stopped after the test: one left running asks Sleeper 20 seconds later,
    in the middle of another file's test."""
    with contextlib.ExitStack() as started:

        def start(players: dict[str, SleeperPlayer]) -> TestClient:
            app = create_app(Settings(environment="test"))
            client = started.enter_context(TestClient(app))
            app.state.sleeper_players = SimpleNamespace(positions=lambda: players)
            app.state.advice = None
            return client

        yield start


def test_the_route_answers_once_and_then_not_modified(app_with: AppWith) -> None:
    client = app_with(listed(player("1", "Zed Last", "DET")))
    first = client.get(URL)
    assert first.status_code == 200
    assert first.json() == {"players": [["1", "Zed Last", "RB", "DET"]]}
    again = client.get(URL, headers={"If-None-Match": first.headers["ETag"]})
    assert again.status_code == 304
    assert again.content == b""


def test_no_list_yet_asks_to_try_again(app_with: AppWith) -> None:
    answer = app_with({}).get(URL)
    assert answer.status_code == 503
    assert answer.headers["Retry-After"] == "60"


def test_an_unordered_list_is_made_again_soon() -> None:
    assert player_names.UNORDERED_SECONDS < player_names.KEPT_SECONDS


def test_the_list_is_ordered_when_the_average_picks_can_be_read(app_with: AppWith) -> None:
    client = app_with(listed(player("1", "Zed Last", "DET"), player("2", "Amy Second", "KC")))

    async def season_inputs() -> SimpleNamespace:
        rows = [
            SimpleNamespace(player_id="2", stats={"adp_half_ppr": 9.0}),
            SimpleNamespace(player_id="1", stats={"adp_half_ppr": 3.0}),
        ]
        return SimpleNamespace(payload=SimpleNamespace(rows=rows))

    client.app.state.advice = SimpleNamespace(season_inputs=season_inputs)  # type: ignore[attr-defined]
    answer = client.get(URL)
    assert answer.status_code == 200
    assert [row[0] for row in answer.json()["players"]] == ["1", "2"]
