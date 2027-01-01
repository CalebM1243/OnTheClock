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
from tests.unit.test_api_practice import LEAGUE, PRACTICE, espn_snapshot, practice_api, until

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
        # Against computer teams: nothing before the person's own first pick; never in an auction.
        assert api.delete(f"{PRACTICE}/{draft_id}").status_code == 204
        other = api.post(PRACTICE, json={"teams": 8, "slot": 3}).json()["draftId"]
        refused = api.post(f"{PRACTICE}/{other}/undo")
        assert refused.status_code == 409
        assert refused.json()["detail"] == "You have no pick to take back yet."
        sale = api.post(PRACTICE, json={"teams": 8, "slot": 3, "draftType": "auction"}).json()
        refused = api.post(f"{PRACTICE}/{sale['draftId']}/undo")
        assert refused.status_code == 422
        assert "auction" in refused.json()["detail"]


def test_a_by_hand_draft_is_refused_for_what_it_cant_do(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        sales = [{"player": "p001", "slot": 1, "price": 1}]
        stray_sale = api.post(PRACTICE, json={"teams": 8, "slot": 3, "sales": sales})
        assert stray_sale.status_code == 422
        stray = api.post(PRACTICE, json={"teams": 8, "slot": 3, "picks": ["p001"]})
        assert stray.status_code == 422
        no_place = api.post(PRACTICE, json={"teams": 8, "mode": "byHand"})
        assert no_place.status_code == 422
        assert "Choose your draft spot first" in no_place.json()["detail"]
        huge = api.post(PRACTICE, json={**BODY, "picks": ["p001"] * 601})
        assert huge.status_code == 422
        first = players(api, hand(api)["draftId"], 1)[0]
        bad = api.post(PRACTICE, json={**BODY, "picks": [first, first]})
        assert bad.status_code == 409
        assert "Pick 2" in bad.json()["detail"]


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
        assert refused.status_code == 409
        assert "by hand" in refused.json()["detail"]
        assert api.get(f"{PRACTICE}/{mine}").status_code == 200


def test_the_person_can_end_their_by_hand_drafts_and_start_a_practice_draft(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path, practice_per_client=2) as api:
        first = hand(api)["draftId"]
        second = hand(api)["draftId"]
        assert api.post(PRACTICE, json={"teams": 8, "slot": 3}).status_code == 409
        ended = api.delete(f"{PRACTICE}/by-hand")
        assert ended.status_code == 200
        assert ended.json() == {"ended": 2}
        assert api.get(f"{PRACTICE}/{first}").status_code == 404
        assert api.get(f"{PRACTICE}/{second}").status_code == 404
        assert api.post(PRACTICE, json={"teams": 8, "slot": 3}).status_code == 201
        # Nothing left to end is not an error.
        assert api.delete(f"{PRACTICE}/by-hand").json() == {"ended": 0}


def test_ending_by_hand_drafts_leaves_a_practice_draft_alone(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        practice = api.post(PRACTICE, json={"teams": 8, "slot": 3}).json()["draftId"]
        hand(api)
        assert api.delete(f"{PRACTICE}/by-hand").json() == {"ended": 1}
        assert api.get(f"{PRACTICE}/{practice}").status_code == 200


@pytest.mark.parametrize("path", ["/undo"])
def test_the_openapi_lists_undo(fake_sleeper: FakeSleeperAPI, tmp_path: Path, path: str) -> None:
    with practice_api(tmp_path) as api:
        paths = api.get("/openapi.json").json()["paths"]
        assert f"{PRACTICE}/{{draft_id}}{path}" in paths


def test_a_pick_or_undo_for_a_board_that_moved_on_changes_nothing(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        state = hand(api)
        url = f"{PRACTICE}/{state['draftId']}"
        ids = players(api, state["draftId"], 5)
        assert api.post(f"{url}/pick", json={"playerId": ids[0], "pickNo": 1}).status_code == 200
        # An answer was lost: the page still believes pick 1 is next.
        stale = api.post(f"{url}/pick", json={"playerId": ids[1], "pickNo": 1})
        assert stale.status_code == 409
        assert "moved on" in stale.json()["detail"]
        assert api.get(url).json()["picksMade"] == 1
        # The page believes 2 picks are on the board; there is 1.
        late = api.post(f"{url}/undo", json={"lastPickNo": 2})
        assert late.status_code == 409
        assert "moved on" in late.json()["detail"]
        assert api.get(url).json()["picksMade"] == 1
        assert api.post(f"{url}/undo", json={"lastPickNo": 1}).json()["picksMade"] == 0


def test_someone_not_on_the_list_can_be_entered_and_the_copy_keeps_it(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        state = hand(api)
        url = f"{PRACTICE}/{state['draftId']}"
        ids = players(api, state["draftId"], 5)
        api.post(f"{url}/pick", json={"playerId": ids[0]})
        entered = api.post(f"{url}/pick", json={"playerId": "unlisted"})
        assert entered.status_code == 200, entered.text
        after = entered.json()
        assert after["entered"] == [ids[0], "unlisted"]
        assert after["recent"][-1]["name"] == "Someone not on the list"
        again = hand(api, picks=after["entered"])
        assert again["entered"] == after["entered"]
        assert again["picksMade"] == 2
        # The draft goes on from there, and the advice is still served.
        assert api.post(f"{PRACTICE}/{again['draftId']}/pick", json={"playerId": ids[2]}).is_success
        assert api.post(f"{PRACTICE}/{again['draftId']}/undo").json()["entered"] == after["entered"]


def test_a_league_without_a_draft_order_is_refused_by_hand_and_not_shuffled(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        sent = api.post("/api/v1/espn/leagues/424242/practice", json=espn_snapshot(pick_order=[]))
        assert sent.status_code == 200, sent.text
        refused = api.post(PRACTICE, json={"espnLeague": "424242", "mode": "byHand"})
        assert refused.status_code == 422
        assert "draft order isn't set yet" in refused.json()["detail"]
        # A practice draft in the same league is still drawn at random.
        assert api.post(PRACTICE, json={"espnLeague": "424242"}).status_code == 201
        # With an order, by hand keeps it, start after start.
        api.post("/api/v1/espn/leagues/424242/practice", json=espn_snapshot())
        slots = {
            api.post(PRACTICE, json={"espnLeague": "424242", "mode": "byHand"}).json()["slot"]
            for _ in range(3)
        }
        assert slots == {6}


def test_a_sleeper_league_without_a_draft_order_is_refused_by_hand(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"][0]["slot_to_roster_id"] = {}
    with practice_api(tmp_path) as api:
        team = api.get(f"{PRACTICE}/leagues/{LEAGUE}").json()["teams"][4]["teamId"]
        refused = api.post(PRACTICE, json={"sleeperLeague": LEAGUE, "team": team, "mode": "byHand"})
        assert refused.status_code == 422
        assert "draft order isn't set yet" in refused.json()["detail"]
        assert api.post(PRACTICE, json={"sleeperLeague": LEAGUE, "team": team}).status_code == 201


def test_a_finished_by_hand_draft_makes_room_for_a_practice_draft(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path, practice_per_client=1) as api:
        first = hand(api)
        ids = players(api, first["draftId"], 300)
        full = hand(api, picks=ids[: first["totalPicks"]])
        assert full["complete"]
        assert api.post(PRACTICE, json={"teams": 8, "slot": 3}).status_code == 201
        assert api.get(f"{PRACTICE}/{full['draftId']}").status_code == 404
