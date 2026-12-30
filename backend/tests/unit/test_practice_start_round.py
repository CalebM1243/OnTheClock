"""Practice from round 4, 7 or 10 (#3235): the rounds before are picked for the person."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.practice.many import MAX_WAITING
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api import serve_projections
from tests.unit.test_api_practice import LEAGUE, PRACTICE, practice_api, season
from tests.unit.test_practice_leagues import keeper_league

__all__ = ["season"]


@pytest.fixture(autouse=True)
def projections(fake_sleeper: FakeSleeperAPI) -> None:
    serve_projections(fake_sleeper)


def serving(tmp_path: Path, **settings: object) -> TestClient:
    return practice_api(tmp_path, advice_projections="sleeper", **settings)


def started(api: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    answer = api.post(PRACTICE, json=body)
    assert answer.status_code == 201, answer.text
    got: dict[str, Any] = answer.json()
    return got


@pytest.mark.timeout(120)  # six rounds of real advice
@pytest.mark.parametrize("slot", [1, 12])
def test_round_seven_opens_on_the_persons_first_turn_in_it(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, slot: int
) -> None:
    with serving(tmp_path) as api:
        got = started(api, {"teams": 12, "slot": slot, "startRound": 7})
        assert got["yourTurn"]
        assert got["clock"]["round"] == 7
        assert (got["startRound"], got["pickedForYou"]) == (7, 6)
        assert [p["round"] for p in got["mine"]] == [1, 2, 3, 4, 5, 6]
        assert len({p["playerId"] for p in got["mine"]}) == 6
        # Those picks can't be taken back.
        assert not got["canUndo"]
        undo = api.post(f"{PRACTICE}/{got['draftId']}/undo", json={})
        assert undo.status_code == 409, undo.text
        assert "no pick to take back" in undo.json()["detail"]
        assert api.get(f"{PRACTICE}/filling").json() == {"round": None}


def test_a_start_past_the_last_round_or_in_an_auction_is_refused(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with serving(tmp_path) as api:
        short = {"teams": 8, "slot": 1, "startRound": 10, "bench": 0, "kicker": False}
        for body, words in (
            (short, "only"),
            ({"teams": 8, "slot": 1, "startRound": 4, "draftType": "auction"}, "snake"),
            ({"teams": 8, "slot": 1, "startRound": 4, "mode": "byHand"}, "snake"),
        ):
            answer = api.post(PRACTICE, json=body)
            assert answer.status_code == 422, answer.text
            assert words in answer.json()["detail"]
        assert api.post(PRACTICE, json={"startRound": 5}).status_code == 422


def test_a_full_line_is_refused(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with serving(tmp_path) as api:
        jobs: Any = api.app.state.first_rounds  # type: ignore[attr-defined]
        jobs._filling.update({f"c{i}": 1 for i in range(MAX_WAITING)})
        answer = api.post(PRACTICE, json={"teams": 8, "slot": 1, "startRound": 4})
        assert answer.status_code == 429, answer.text
        jobs._filling.clear()


@pytest.mark.timeout(120)
def test_the_leagues_plan_is_used_and_a_kept_player_keeps_his_round(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    keeper_league(fake_sleeper)  # "4984" costs team 4 pick 26, round 3
    with serving(tmp_path) as api:
        body = {"sleeperLeague": LEAGUE, "team": "4", "slot": 4, "startRound": 4}
        advised = started(api, body)
        assert advised["pickedForYou"] == 2  # rounds 1 and 2; round 3 is the kept player's
        assert [p["round"] for p in advised["mine"] if p["playerId"] == "4984"] == [3]
        listed = api.get(f"{PRACTICE}/{advised['draftId']}/players", params={"limit": 80}).json()
        late = listed["players"][-1]
        round_one = [{"playerId": f"sleeper:{late['playerId']}", "name": late["name"]}]
        plan = {"rounds": [{"round": 1, "players": round_one}]}
        assert api.put(f"/api/v1/plans/sleeper:{LEAGUE}", json=plan).status_code == 200
        planned = started(api, {**body, "early": "plan"})
        first = next(p for p in planned["mine"] if p["round"] == 1)
        assert first["playerId"] == late["playerId"]
        assert planned["pickedForYou"] == 2
