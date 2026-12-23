"""The by-hand routes: start, pick for whoever is on the clock, undo, start again from a
copy, who may use it, and how fast a long catch-up is."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_practice import PRACTICE, practice_api, until

BODY = {"teams": 8, "slot": 3, "mode": "byHand"}


def hand(api: TestClient, **body: object) -> dict[str, Any]:
    response = api.post(PRACTICE, json={**BODY, **body})
    assert response.status_code == 201, response.text
    state: dict[str, Any] = response.json()
    return state


def players(api: TestClient, draft_id: str, limit: int = 60) -> list[str]:
    found = api.get(f"{PRACTICE}/{draft_id}/players", params={"limit": limit}).json()
    return [p["playerId"] for p in found["players"]]


def test_a_by_hand_draft_takes_every_teams_pick_and_undoes_the_last(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        state = hand(api)
        draft_id = state["draftId"]
        assert state["byHand"]
        assert not state["canUndo"]
        assert state["picksMade"] == 0
        assert state["clock"]["slot"] == 1
        assert not state["yourTurn"]
        ids = players(api, draft_id, 10)
        for n in range(3):
            answer = api.post(f"{PRACTICE}/{draft_id}/pick", json={"playerId": ids[n]})
            assert answer.status_code == 200, answer.text
            state = answer.json()
        assert state["picksMade"] == 3
        assert state["canUndo"]
        assert state["clock"]["slot"] == 4
        assert [p["team"] for p in state["recent"]] == ["Team 1", "Team 2", "You"]
        undone = api.post(f"{PRACTICE}/{draft_id}/undo")
        assert undone.status_code == 200, undone.text
        assert undone.json()["picksMade"] == 2
        assert undone.json()["yourTurn"]
        assert ids[2] in players(api, draft_id, 60)


def test_a_by_hand_draft_that_is_refused_says_why(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        state = hand(api)
        draft_id = state["draftId"]
        ids = players(api, draft_id, 300)
        url = f"{PRACTICE}/{draft_id}"
        undo = api.post(f"{url}/undo")
        assert (undo.status_code, "no pick to take back" in undo.json()["detail"]) == (409, True)
        assert api.post(f"{url}/pick", json={"playerId": ids[0]}).status_code == 200
        taken = api.post(f"{url}/pick", json={"playerId": ids[0]})
        assert taken.status_code == 409
        assert "already taken" in taken.json()["detail"]
        unknown = api.post(f"{url}/pick", json={"playerId": "nobody"})
        assert unknown.status_code == 409
        assert "not on the list" in unknown.json()["detail"]
        total = state["totalPicks"]
        full = api.post(
            PRACTICE, json={**BODY, "picks": ids[:total]}
        ).json()  # a whole draft in one request
        assert full["complete"]
        after = api.post(f"{PRACTICE}/{full['draftId']}/pick", json={"playerId": ids[total]})
        assert after.status_code == 409
        assert "already on the board" in after.json()["detail"]
        over = api.post(f"{PRACTICE}/{full['draftId']}/undo")
        assert over.status_code == 409
        assert "over" in over.json()["detail"]
        # Undo is for by-hand drafts only.
        assert api.delete(f"{PRACTICE}/{draft_id}").status_code == 204
        other = api.post(PRACTICE, json={"teams": 8, "slot": 3}).json()["draftId"]
        refused = api.post(f"{PRACTICE}/{other}/undo")
        assert refused.status_code == 422
        assert "by hand" in refused.json()["detail"]


def test_a_by_hand_draft_is_refused_for_what_it_cant_do(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        auction = api.post(PRACTICE, json={**BODY, "draftType": "auction"})
        assert auction.status_code == 422
        stray = api.post(PRACTICE, json={"teams": 8, "slot": 3, "picks": ["p001"]})
        assert stray.status_code == 422
        no_place = api.post(PRACTICE, json={"teams": 8, "mode": "byHand"})
        assert no_place.status_code == 422
        assert "which place" in no_place.json()["detail"]
        huge = api.post(PRACTICE, json={**BODY, "picks": ["p001"] * 401})
        assert huge.status_code == 422
        first = players(api, hand(api)["draftId"], 1)[0]
        bad = api.post(PRACTICE, json={**BODY, "picks": [first, first]})
        assert bad.status_code == 409
        assert "pick 2" in bad.json()["detail"]


def test_started_again_from_the_pages_copy_it_is_the_same_board(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        first = hand(api)
        ids = players(api, first["draftId"], 30)[:12]
        for player in ids:
            state = api.post(
                f"{PRACTICE}/{first['draftId']}/pick", json={"playerId": player}
            ).json()
        # The server forgets the draft; the page sends its own copy in one request.
        assert api.delete(f"{PRACTICE}/{first['draftId']}").status_code == 204
        again = hand(api, picks=ids)
        assert again["draftId"] != first["draftId"]
        for key in ("picksMade", "clock", "recent", "mine", "yourTurn"):
            assert again[key] == state[key]


def test_sixty_picks_at_once_are_on_the_board_with_odds_within_ten_seconds(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        ids = players(api, hand(api)["draftId"], 100)[:60]
        started = time.monotonic()
        state = hand(api, picks=ids)
        assert state["picksMade"] == 60
        with api.websocket_connect(f"{PRACTICE}/drafts/{state['draftId']}/channel") as socket:
            socket.send_json({"slot": 3, "top": 20})
            live = until(socket.receive_json, lambda m: m["type"] == "live")
            assert live["snapshot"]["picksMade"] == 60
            odds = until(socket.receive_json, lambda m: m["type"] == "availability")
            assert odds["report"]["onTheClock"] in (True, False)
        assert time.monotonic() - started < 10


def test_other_accounts_cant_use_a_by_hand_draft(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts) as store:
        _, first = store.create("first")
        _, second = store.create("second")
    with practice_api(tmp_path, accounts_db=accounts, api_token=None) as api:
        mine = {"Authorization": f"Bearer {first}"}
        theirs = {"Authorization": f"Bearer {second}"}
        started = api.post(PRACTICE, json=BODY, headers=mine)
        assert started.status_code == 201, started.text
        url = f"{PRACTICE}/{started.json()['draftId']}"
        assert api.post(f"{url}/pick", json={"playerId": "p001"}, headers=theirs).status_code == 404
        assert api.post(f"{url}/undo", headers=theirs).status_code == 404
        assert api.get(url, headers=theirs).status_code == 404
        listed = api.get(f"{url}/players", params={"limit": 1}, headers=mine).json()
        best = listed["players"][0]["playerId"]
        assert api.post(f"{url}/pick", json={"playerId": best}, headers=mine).status_code == 200
        assert api.post(f"{url}/undo", headers=mine).status_code == 200


def test_a_practice_draft_never_ends_a_by_hand_draft_through_the_api(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path, practice_per_client=1) as api:
        mine = hand(api)["draftId"]
        refused = api.post(PRACTICE, json={"teams": 8, "slot": 3})
        assert refused.status_code == 422
        assert "by hand" in refused.json()["detail"]
        assert api.get(f"{PRACTICE}/{mine}").status_code == 200


@pytest.mark.parametrize("path", ["/undo"])
def test_the_openapi_lists_undo(fake_sleeper: FakeSleeperAPI, tmp_path: Path, path: str) -> None:
    with practice_api(tmp_path) as api:
        paths = api.get("/openapi.json").json()["paths"]
        assert f"{PRACTICE}/{{draft_id}}{path}" in paths
