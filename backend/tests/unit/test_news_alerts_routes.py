"""What the alert fields do on the real routes (issue #810): Sleeper and ESPN."""

from __future__ import annotations

import pytest

from ontheclock.waivers.alerts import LiveAlert
from ontheclock.waivers.espn import espn_advice
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import LEAGUE, ROUTE, _api, league
from tests.unit.test_espn_sleeper_word import ALERT, VISIT, _games, _snapshot

__all__ = ["league"]  # the Sleeper fixture, used by name


def _with_starters(league: FakeSleeperAPI, starters: object) -> None:
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[0] = {**rosters[0], "starters": starters}


def test_sleeper_sends_where_the_player_sits(league: FakeSleeperAPI) -> None:
    _with_starters(league, ["q1", "r2", "0"])  # "0" is an empty slot
    with _api() as api:
        body = api.get(ROUTE, params={"user": "me_user"}).json()
    (alert,) = body["alerts"]
    assert alert["player"]["playerId"] == "r2"
    assert alert["inSetLineup"] is True
    assert alert["started"] is False
    assert body["played"] == []


def test_a_bench_player_is_known_to_be_on_the_bench(league: FakeSleeperAPI) -> None:
    _with_starters(league, ["q1", "r1", "w1"])
    with _api() as api:
        (alert,) = api.get(ROUTE, params={"user": "me_user"}).json()["alerts"]
    assert alert["inSetLineup"] is False


@pytest.mark.parametrize("starters", [None, [], ["0", "0"]])
def test_without_starters_it_is_not_known(league: FakeSleeperAPI, starters: object) -> None:
    _with_starters(league, starters)
    with _api() as api:
        (alert,) = api.get(ROUTE, params={"user": "me_user"}).json()["alerts"]
    assert alert["inSetLineup"] is None


def _espn(**change: object) -> list[LiveAlert]:
    snapshot = _snapshot(**change)
    return list(espn_advice(snapshot, VISIT, _games(), ALERT).alerts)


def test_espn_bench_and_missing_lineup() -> None:
    slots = [
        {"playerId": 1, "slotId": 20, "locked": False},  # bench
        {"playerId": 2, "slotId": 21, "locked": False},  # IR
    ]
    (bench,) = _espn(lineup=slots)
    assert bench.in_set_lineup is False
    (unknown,) = _espn()
    assert unknown.in_set_lineup is None
    (starter,) = _espn(lineup=[{"playerId": 1, "slotId": 4, "locked": False}])
    assert starter.in_set_lineup is True


def test_the_espn_route_passes_the_fields_on() -> None:
    import json

    from tests.unit.test_espn_sleeper_word import ROUTE as ESPN_ROUTE
    from tests.unit.test_espn_sleeper_word import _app, _raw

    raw = _raw(lineup=[{"playerId": 1, "slotId": 4, "locked": False}])
    from fastapi.testclient import TestClient

    with TestClient(_app()) as api:
        body = api.post(f"{ESPN_ROUTE}/waivers", content=json.dumps(raw)).json()
    (alert,) = body["alerts"]
    assert alert["inSetLineup"] is True
    assert alert["started"] is False
    assert body["played"] == []


def test_an_ir_slot_is_not_the_set_lineup() -> None:
    """A player ESPN has in an IR slot but still on the active roster is not starting."""
    (alert,) = _espn(lineup=[{"playerId": 1, "slotId": 21, "locked": False}])
    assert alert.in_set_lineup is False


def test_a_started_player_is_marked_on_the_espn_route() -> None:
    import json

    from fastapi.testclient import TestClient

    from tests.unit.test_espn_projection_average import Lines
    from tests.unit.test_espn_sleeper_word import ROUTE as ESPN_ROUTE
    from tests.unit.test_espn_sleeper_word import _app, _player, _raw

    lines = Lines()
    lines.kicked_off = True  # the clock is past every kickoff
    app = _app()
    app.state.game_lines = lines
    raw = _raw(
        regularWeeks=17,
        finalScoringPeriod=17,
        lineup=[{"playerId": 1, "slotId": 4, "locked": True}],
        players=[
            {**_player(1, 0.0, "OUT"), "seasonPerGame": 30.0, "seasonProjected": 360.0},
            _player(2, 12.0),
            _player(3, 10.0),
        ],
    )
    with TestClient(app) as api:
        body = api.post(f"{ESPN_ROUTE}/waivers", content=json.dumps(raw)).json()
    (alert,) = body["alerts"]
    assert alert["started"] is True
    assert alert["action"] == "played"
    assert "1" in body["played"]
