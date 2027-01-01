"""Right after a start with no saved copy of Sleeper's player list, the player view reads
the list itself before answering, and never says "no such player" because it isn't there."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import ROUTE
from tests.unit.test_api_player_view import USER, _api, league

__all__ = ["league"]

PLAIN = "/api/v1/players/dl1"
ESPN = "/api/v1/espn/leagues/1/players/dl1"
LISTED = {
    "dl1": {
        "full_name": "Dee Lineman",
        "position": "DL",
        "team": "KC",
        "espn_id": 77,
    }
}


def _list(app: Any, *, fails: bool = False, waits: float = 20.0) -> SleeperPlayerList:
    async def fetch() -> Any:
        await asyncio.sleep(0.05)
        if fails:
            raise ValueError("Sleeper is down")
        return LISTED

    held = SleeperPlayerList(fetch, PlayerListLimits(min_players=0, wait_seconds=waits))
    app.state.sleeper_players = held
    return held


def test_the_first_view_after_a_start_reads_the_list_and_answers(
    league: FakeSleeperAPI,
) -> None:
    for path, params in ((PLAIN, {}), (f"{ROUTE}/players/dl1", USER)):
        with _api() as api:
            held = _list(api.app)
            answer = api.get(path, params=params)
        assert answer.status_code == 200, answer.text
        assert held.reads == 1


def test_a_followed_sleeper_id_waits_for_the_list(league: FakeSleeperAPI) -> None:
    with _api() as api:
        _list(api.app)
        answer = api.get(ESPN, params={"from": "sleeper"})
    # The id was turned into ESPN's: what is missing now is the league.
    assert answer.json()["detail"] != "This league's numbers don't have him."
    assert answer.status_code != 503


def test_without_a_list_the_answer_is_try_again_never_not_found(league: FakeSleeperAPI) -> None:
    asked: list[tuple[str, dict[str, str]]] = [
        (PLAIN, {}),
        (f"{ROUTE}/players/dl1", USER),
        (ESPN, {"from": "sleeper"}),
    ]
    for path, params in asked:
        with _api() as api:
            _list(api.app, fails=True)
            first = api.get(path, params=params)
            again = api.get(path, params=params)  # while the failed read rests
        for answer in (first, again):
            assert answer.status_code == 503, f"{path}: {answer.text}"
            assert answer.headers["Retry-After"] == "60"


def test_a_slow_read_is_given_up_on(league: FakeSleeperAPI) -> None:
    with _api() as api:
        _list(api.app, waits=0.001)
        assert api.get(PLAIN).status_code == 503


def test_with_the_list_held_an_unknown_player_is_not_found(league: FakeSleeperAPI) -> None:
    with _api() as api:
        _list(api.app)
        assert api.get("/api/v1/players/nobody").status_code == 404


def test_views_asked_at_once_share_one_read(league: FakeSleeperAPI) -> None:
    with _api() as api:
        held = _list(api.app)
        with ThreadPoolExecutor(4) as pool:
            answers = list(pool.map(api.get, [PLAIN] * 4))
    assert [a.status_code for a in answers] == [200] * 4
    assert held.reads == 1
