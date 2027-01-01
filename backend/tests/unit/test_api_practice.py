"""The practice routes: start, pick, who is left, the live channel, who may use it."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import espn_league
from tests.prediction_helpers import add_adp_season, write_sleeper_models

PRACTICE = "/api/v1/practice"
LEAGUE = "1180000000000000001"


@pytest.fixture(autouse=True)
def season(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ontheclock.main.current_draft_season", lambda: "2027")


def practice_api(tmp_path: Path, **settings: object) -> TestClient:
    models = write_sleeper_models(tmp_path / "models")
    add_adp_season(models, "2027/ppr")
    add_adp_season(models, "2027/half")  # the auction league fixture
    values = {
        "environment": "test",
        "api_requests_per_minute": 100_000,
        "models_dir": models,
        "prediction_runs": 100,
        **settings,
    }
    return TestClient(create_app(Settings(**values)))  # type: ignore[arg-type]


def until[T](get: Callable[[], T], wanted: Callable[[T], bool]) -> T:
    for _ in range(400):
        answer = get()
        if wanted(answer):
            return answer
    raise AssertionError("never got there")


def start(api: TestClient, **body: object) -> dict[str, Any]:
    response = api.post(PRACTICE, json={"teams": 8, "slot": 3, **body})
    assert response.status_code == 201, response.text
    state: dict[str, Any] = response.json()
    return state


def test_a_draft_from_start_to_finish(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with practice_api(tmp_path) as api:
        state = start(api)
        draft_id = state["draftId"]
        assert draft_id.startswith("practice-")
        assert state["slot"] == 3
        assert state["yourTurn"]
        assert state["picksMade"] == 2
        assert state["clock"]["slot"] == 3
        assert [m["name"] for m in state["leaguemates"]] == [
            "Team 1",
            "Team 2",
            "You",
            *[f"Team {n}" for n in range(4, 9)],
        ]
        while not state["complete"]:
            players = api.get(f"{PRACTICE}/{draft_id}/players", params={"limit": 1}).json()
            best = players["players"][0]["playerId"]
            answer = api.post(f"{PRACTICE}/{draft_id}/pick", json={"playerId": best})
            assert answer.status_code == 200, answer.text
            state = answer.json()
        assert state["picksMade"] == state["totalPicks"] == 8 * state["rounds"]
        assert len(state["mine"]) == state["rounds"]
        assert api.get(f"{PRACTICE}/{draft_id}").json()["complete"] is True
        with api.websocket_connect(f"{PRACTICE}/drafts/{draft_id}/channel") as socket:
            socket.send_json({"top": 5})
            live = until(socket.receive_json, lambda m: m["type"] == "live")
            assert live["snapshot"]["status"] == "complete"
        assert api.delete(f"{PRACTICE}/{draft_id}").status_code == 204
        assert api.get(f"{PRACTICE}/{draft_id}").status_code == 404


def test_a_bad_pick_is_a_conflict(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with practice_api(tmp_path) as api:
        draft_id = start(api)["draftId"]
        assert api.post(f"{PRACTICE}/{draft_id}/pick", json={"playerId": "nope"}).status_code == 409
        assert api.post(f"{PRACTICE}/{draft_id}/pick", json={}).status_code == 422
        too_big = {"playerId": "x" * 10_000}
        assert api.post(f"{PRACTICE}/{draft_id}/pick", json=too_big).status_code == 413


def test_going_back_to_a_pick_starts_a_new_draft(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        state = start(api)
        draft_id = state["draftId"]
        early = api.post(f"{PRACTICE}/{draft_id}/again", json={"pickNo": 3})
        assert early.status_code == 422
        while not state["complete"]:
            players = api.get(f"{PRACTICE}/{draft_id}/players", params={"limit": 1}).json()
            best = players["players"][0]["playerId"]
            state = api.post(f"{PRACTICE}/{draft_id}/pick", json={"playerId": best}).json()
        pick_no = state["mine"][1]["pickNo"]
        for body, status in (({}, 422), ({"pickNo": 0}, 422), ({"pickNo": 1}, 422)):
            assert api.post(f"{PRACTICE}/{draft_id}/again", json=body).status_code == status
        answer = api.post(f"{PRACTICE}/{draft_id}/again", json={"pickNo": pick_no})
        assert answer.status_code == 201, answer.text
        twin = answer.json()
        assert twin["draftId"] != draft_id
        assert twin["yourTurn"]
        assert twin["clock"]["pickNo"] == pick_no
        assert twin["picksMade"] == pick_no - 1
        assert api.get(f"{PRACTICE}/{draft_id}").json()["complete"] is True
        gone = "practice-" + "0" * 32
        assert api.post(f"{PRACTICE}/{gone}/again", json={"pickNo": 3}).status_code == 404


def test_settings_that_cant_be_drafted_are_refused(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        assert api.post(PRACTICE, json={"teams": 2}).status_code == 422
        assert api.post(PRACTICE, json={"lineup": "3qb"}).status_code == 422
        assert api.post(PRACTICE, json={"surprise": 1}).status_code == 422
        assert api.get(f"{PRACTICE}/practice-{'0' * 32}").status_code == 404
        assert api.get(f"{PRACTICE}/not-an-id").status_code == 422


def test_no_models_means_no_practice(fake_sleeper: FakeSleeperAPI) -> None:
    with TestClient(create_app(Settings(environment="test"))) as api:
        answer = api.post(PRACTICE, json={"teams": 8})
        assert answer.status_code == 422
        assert "model" in answer.json()["detail"]


def test_the_live_channel_serves_the_board_and_advice(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        state = start(api)
        draft_id = state["draftId"]
        url = f"{PRACTICE}/drafts/{draft_id}/channel"
        with api.websocket_connect(url) as socket:
            socket.send_json({"slot": 3, "top": 20})
            seen = {}
            for _ in range(60):
                message = socket.receive_json()
                seen[message["type"]] = message
                if "availability" in seen and "live" in seen:
                    break
            assert seen["live"]["snapshot"]["picksMade"] == 2
            assert seen["availability"]["report"]["onTheClock"] is True
            best = api.get(f"{PRACTICE}/{draft_id}/players", params={"limit": 1}).json()
            api.post(
                f"{PRACTICE}/{draft_id}/pick", json={"playerId": best["players"][0]["playerId"]}
            )
            # The rest of round one (picks 4-8) and round two's slots 8 to 4: ten
            # computer picks, then the person again at pick 14.
            moved = until(
                socket.receive_json,
                lambda m: m["type"] == "live" and m["snapshot"]["picksMade"] == 3 + 10,
            )
            assert moved["snapshot"]["onTheClock"]["slot"] == 3


def test_a_league_is_practiced_with_its_leaguemates(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with practice_api(tmp_path) as api:
        teams = api.get(f"{PRACTICE}/leagues/{LEAGUE}")
        assert teams.status_code == 200, teams.text
        listed = teams.json()["teams"]
        assert len(listed) == 12
        answer = api.post(PRACTICE, json={"sleeperLeague": LEAGUE, "team": listed[4]["teamId"]})
        assert answer.status_code == 201, answer.text
        state = answer.json()
        assert state["teams"] == 12
        assert state["rounds"] == 16
        assert [m["name"] for m in state["leaguemates"]].count("You") == 1
        assert state["yourTurn"]
        # The league's own name and ids never reach the practice draft's answer.
        assert LEAGUE not in json.dumps(state)


def test_a_linear_league_is_practiced_in_the_same_order_every_round(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    drafts = fake_sleeper.responses[f"/league/{LEAGUE}/drafts"]
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"] = [d | {"type": "linear"} for d in drafts]
    with practice_api(tmp_path) as api:
        listed = api.get(f"{PRACTICE}/leagues/{LEAGUE}").json()["teams"]
        # A team that traded none of its picks.
        answer = api.post(PRACTICE, json={"sleeperLeague": LEAGUE, "team": listed[3]["teamId"]})
        assert answer.status_code == 201, answer.text
        state = answer.json()
        first = state["picksMade"]
        draft_id = state["draftId"]
        found = api.get(f"{PRACTICE}/{draft_id}/players", params={"limit": 1}).json()
        pick = {"playerId": found["players"][0]["playerId"]}
        after = api.post(f"{PRACTICE}/{draft_id}/pick", json=pick)
        assert after.status_code == 200, after.text
        # Twelve teams: the next turn is a whole round on (a snake would turn back).
        assert after.json()["picksMade"] == first + 12


def bid_through(api: TestClient, state: dict[str, Any]) -> dict[str, Any]:
    """The person puts up the best player left (willing to pay $2) and bids $2 on
    everyone the room puts up, to the end."""
    draft_id = state["draftId"]
    while not state["complete"]:
        auction = state["auction"]
        most = min(2, auction["maxBid"])
        if auction["phase"] == "nominate":
            players = api.get(f"{PRACTICE}/{draft_id}/players", params={"limit": 1}).json()
            body = {"playerId": players["players"][0]["playerId"], "maxBid": max(most, 1)}
            answer = api.post(f"{PRACTICE}/{draft_id}/nominate", json=body)
        else:
            assert auction["block"]["name"]
            answer = api.post(f"{PRACTICE}/{draft_id}/bid", json={"maxBid": most})
        assert answer.status_code == 200, answer.text
        state = answer.json()
    return state


def test_an_auction_from_start_to_finish(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with practice_api(tmp_path) as api:
        state = start(api, draftType="auction", budget=150)
        assert state["yourTurn"]
        assert state["auction"]["budget"] == 150
        assert state["auction"]["phase"] in ("nominate", "bid")
        draft_id = state["draftId"]
        assert api.post(f"{PRACTICE}/{draft_id}/pick", json={"playerId": "x"}).status_code == 422
        wrong = "bid" if state["auction"]["phase"] == "nominate" else "nominate"
        body = {"maxBid": 1} if wrong == "bid" else {"playerId": "4046", "maxBid": 1}
        assert api.post(f"{PRACTICE}/{draft_id}/{wrong}", json=body).status_code == 409
        assert api.post(f"{PRACTICE}/{draft_id}/bid", json={"maxBid": -1}).status_code == 422
        with api.websocket_connect(f"{PRACTICE}/drafts/{draft_id}/channel") as socket:
            socket.send_json({"top": 5})
            until(socket.receive_json, lambda m: m["type"] == "live")
            if state["auction"]["phase"] == "bid":  # the panel sees who is up
                block = until(socket.receive_json, lambda m: m["type"] == "block")
                assert block["block"]["platformId"] == state["auction"]["block"]["playerId"]
        final = bid_through(api, state)
        assert final["picksMade"] == final["totalPicks"]
        assert final["auction"]["phase"] is None
        assert all(m["budgetLeft"] >= 0 for m in final["leaguemates"])
        assert all(p["price"] >= 1 for p in final["mine"])


def test_a_sleeper_auction_league_practices_as_an_auction(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_auction")
    with practice_api(tmp_path) as api:
        teams = api.get(f"{PRACTICE}/leagues/1180000000000000003").json()["teams"]
        assert len(teams) == 10
        team = teams[0]["teamId"]
        started = api.post(PRACTICE, json={"sleeperLeague": "1180000000000000003", "team": team})
        assert started.status_code == 201, started.text
        state = started.json()
        assert state["teams"] == 10
        assert state["auction"] is not None
        assert state["picksMade"] < state["totalPicks"]
        assert "1180000000000000003" not in started.text


def test_only_the_account_that_started_a_draft_may_use_it(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts) as store:
        _, first = store.create("first")
        _, second = store.create("second")
    with practice_api(tmp_path, accounts_db=accounts, api_token=None) as api:
        mine = {"Authorization": f"Bearer {first}"}
        theirs = {"Authorization": f"Bearer {second}"}
        started = api.post(PRACTICE, json={"teams": 8, "slot": 3}, headers=mine)
        assert started.status_code == 201, started.text
        draft_id = started.json()["draftId"]
        assert api.get(f"{PRACTICE}/{draft_id}", headers=mine).status_code == 200
        assert api.get(f"{PRACTICE}/{draft_id}", headers=theirs).status_code == 404
        assert api.delete(f"{PRACTICE}/{draft_id}", headers=theirs).status_code == 404
        assert api.get(f"{PRACTICE}/{draft_id}/players", headers=theirs).status_code == 404
        assert (
            api.post(
                f"{PRACTICE}/{draft_id}/pick", json={"playerId": "p001"}, headers=theirs
            ).status_code
            == 404
        )
        # The live channel too: another account's hello is answered as for no draft.
        with api.websocket_connect(f"{PRACTICE}/drafts/{draft_id}/channel") as socket:
            socket.send_json({"token": second})
            with pytest.raises(WebSocketDisconnect) as closed:
                socket.receive_json()
            assert closed.value.code == 4404
        with api.websocket_connect(f"{PRACTICE}/drafts/{draft_id}/channel") as socket:
            socket.send_json({"token": first, "top": 5})
            live = until(socket.receive_json, lambda m: m["type"] == "live")
            assert live["snapshot"]["picks"]


def test_accounts_on_one_address_keep_their_own_drafts(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    """The per-person limit counts accounts, not addresses: friends at one draft party
    don't end each other's drafts."""
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts) as store:
        _, first = store.create("first")
        _, second = store.create("second")
    with practice_api(tmp_path, accounts_db=accounts, api_token=None) as api:
        mine = {"Authorization": f"Bearer {first}"}
        theirs = {"Authorization": f"Bearer {second}"}
        kept = [
            api.post(PRACTICE, json={"teams": 8}, headers=mine).json()["draftId"] for _ in range(2)
        ]
        for _ in range(3):  # past their own limit of 2: their oldest goes, never mine
            assert api.post(PRACTICE, json={"teams": 8}, headers=theirs).status_code == 201
        for draft_id in kept:
            assert api.get(f"{PRACTICE}/{draft_id}", headers=mine).status_code == 200


def test_openapi_lists_the_practice_routes(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with practice_api(tmp_path) as api:
        paths = json.loads(api.get("/openapi.json").text)["paths"]
    for path in (PRACTICE, f"{PRACTICE}/{{draft_id}}", f"{PRACTICE}/{{draft_id}}/pick"):
        assert path in paths


def test_deleting_the_account_ends_its_practice_drafts(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts) as store:
        _, key = store.create("solo")
    with practice_api(tmp_path, accounts_db=accounts, api_token=None) as api:
        mine = {"Authorization": f"Bearer {key}"}
        draft_id = api.post(PRACTICE, json={"teams": 8}, headers=mine).json()["draftId"]
        kept = api.get("/api/v1/account", headers=mine).json()["kept"]
        assert {"what": "Practice drafts being held", "count": 1} in kept
        deleted = api.request("DELETE", "/api/v1/account", json={"confirm": "solo"}, headers=mine)
        assert deleted.status_code == 200, deleted.text
        assert api.app.state.practice_drafts.get(draft_id) is None  # type: ignore[attr-defined]


def espn_snapshot(team: int = 3, **league: object) -> dict[str, Any]:
    return {"season": 2026, "teamId": team, "league": espn_league(**league)}  # type: ignore[arg-type]


def _with_date(date: object) -> dict[str, Any]:
    snapshot = espn_snapshot()
    snapshot["league"]["settings"]["draftSettings"]["date"] = date
    return snapshot


def test_the_espn_leagues_list_has_the_draft_date_and_how_old_the_read_is(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    moved = 1_787_000_000_000  # a date in 2026, in epoch milliseconds
    with practice_api(tmp_path) as api:
        api.post("/api/v1/espn/leagues/424242/practice", json=_with_date(moved))
        (listed,) = api.get(f"{PRACTICE}/espn-leagues").json()
        assert listed["draftDate"] == moved
        assert 0 <= listed["readAgeSeconds"] < 60
        # A date ESPN left at 0, in the past of any league, or far off is "no date set".
        for odd in (0, 5, 99_999_999_999_999):
            api.post("/api/v1/espn/leagues/424242/practice", json=_with_date(odd))
            (listed,) = api.get(f"{PRACTICE}/espn-leagues").json()
            assert listed["draftDate"] is None
        # The fixture's own league has a date (the one ESPN set for the draft).
        api.post("/api/v1/espn/leagues/424242/practice", json=espn_snapshot())
        (listed,) = api.get(f"{PRACTICE}/espn-leagues").json()
        assert listed["draftDate"] == 1_819_324_800_000


def test_the_setup_hears_the_leagues_own_time_for_a_pick(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    drafts_of = f"/league/{LEAGUE}/drafts"
    with practice_api(tmp_path) as api:
        for sent, said in ((90, 90), (0, None)):
            fake_sleeper.responses[drafts_of][0]["settings"]["pick_timer"] = sent
            assert api.get(f"{PRACTICE}/leagues/{LEAGUE}").json()["pickSeconds"] == said
            snapshot = espn_snapshot()
            snapshot["league"]["settings"]["draftSettings"]["timePerSelection"] = sent
            api.post("/api/v1/espn/leagues/424242/practice", json=snapshot)
            (listed,) = api.get(f"{PRACTICE}/espn-leagues").json()
            assert listed["pickSeconds"] == said


def test_a_pick_for_a_turn_that_is_over_changes_nothing(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        state = start(api)
        url = f"{PRACTICE}/{state['draftId']}"
        turn = state["clock"]["pickNo"]
        ids = [p["playerId"] for p in api.get(f"{url}/players").json()["players"]]
        first = api.post(f"{url}/pick", json={"playerId": ids[0], "pickNo": turn})
        assert first.status_code == 200
        left = [p["playerId"] for p in api.get(f"{url}/players").json()["players"]]
        late = api.post(f"{url}/pick", json={"playerId": left[0], "pickNo": turn})
        assert late.status_code == 409
        assert api.get(url).json()["picksMade"] == first.json()["picksMade"]


def test_the_espn_leagues_list_says_whether_the_draft_has_started(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        for detail, expected in (
            ({}, False),
            ({"drafted": False, "inProgress": True}, True),
            ({"drafted": True, "inProgress": False}, True),
        ):
            snapshot = espn_snapshot()
            snapshot["league"]["draftDetail"] = detail
            api.post("/api/v1/espn/leagues/424242/practice", json=snapshot)
            (listed,) = api.get(f"{PRACTICE}/espn-leagues").json()
            assert listed["drafted"] is expected


def test_the_read_age_counts_from_when_the_league_was_sent() -> None:
    from ontheclock.practice.espn import EspnPracticeLeagues, EspnPracticeSnapshot

    clock = [1000.0]
    kept = EspnPracticeLeagues(monotonic=lambda: clock[0])
    snapshot = EspnPracticeSnapshot.model_validate(espn_snapshot())
    league = kept.put("caller", "424242", snapshot)
    clock[0] += 90.0
    assert kept.age(league) == 90.0
    clock[0] -= 500.0  # a clock that goes back never gives a negative age
    assert kept.age(league) == 0.0


def test_an_espn_league_sent_by_the_extension_can_be_practiced(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        assert api.get(f"{PRACTICE}/espn-leagues").json() == []
        refused = api.post(PRACTICE, json={"espnLeague": "424242"})
        assert refused.status_code == 422
        assert "Open this league on ESPN" in refused.json()["detail"]
        sent = api.post("/api/v1/espn/leagues/424242/practice", json=espn_snapshot())
        assert sent.status_code == 200, sent.text
        assert sent.json()["name"] == "Synthetic League"
        (listed,) = api.get(f"{PRACTICE}/espn-leagues").json()
        assert listed["leagueId"] == "424242"
        assert listed["teams"] == 10
        assert listed["draftType"] == "snake"
        assert listed["yourTeam"]
        # What the prep pages take from the same read: the real spot, never a made-up one.
        assert listed["draftSlot"] == 6
        assert (listed["scoring"], listed["passTd"], listed["tePremium"]) == ("ppr", 4, 0.0)
        assert listed["slots"]["QB"] == 1
        assert listed["budget"] is None
        sent_again = api.post(
            "/api/v1/espn/leagues/424242/practice", json=espn_snapshot(pick_order=[])
        )
        assert sent_again.json()["draftSlot"] is None
        api.post("/api/v1/espn/leagues/424242/practice", json=espn_snapshot())
        started = api.post(PRACTICE, json={"espnLeague": "424242"})
        assert started.status_code == 201, started.text
        state = started.json()
        assert state["teams"] == 10
        assert state["slot"] == 6  # team 3 picks sixth in the league's order
        names = {m["name"] for m in state["leaguemates"]}
        assert "You" in names
        assert "424242" not in started.text


def test_an_espn_snapshot_must_name_a_team_of_its_league(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        url = "/api/v1/espn/leagues/424242/practice"
        assert api.post(url, json=espn_snapshot(team=99)).status_code == 422
        assert api.post(url, json={"season": 2026}).status_code == 422
        too_big = {"season": 2026, "teamId": 3, "league": {"x": "y" * 500_000}}
        assert api.post(url, json=too_big).status_code == 413
        assert (
            api.post("/api/v1/espn/leagues/abc/practice", json=espn_snapshot()).status_code == 422
        )


def test_an_accounts_espn_leagues_are_its_own_and_go_with_it(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts) as store:
        _, first = store.create("first")
        _, second = store.create("second")
    with practice_api(tmp_path, accounts_db=accounts, api_token=None) as api:
        mine = {"Authorization": f"Bearer {first}"}
        theirs = {"Authorization": f"Bearer {second}"}
        url = "/api/v1/espn/leagues/424242/practice"
        assert api.post(url, json=espn_snapshot(), headers=mine).status_code == 200
        assert api.get(f"{PRACTICE}/espn-leagues", headers=theirs).json() == []
        assert api.post(PRACTICE, json={"espnLeague": "424242"}, headers=theirs).status_code == 422
        kept = api.get("/api/v1/account", headers=mine).json()["kept"]
        assert {
            "what": "ESPN leagues sent for practice drafts",
            "count": 1,
        } in kept
        held = api.app.state.practice_drafts.espn_leagues  # type: ignore[attr-defined]
        assert held.count("account:1") == 1
        deleted = api.request("DELETE", "/api/v1/account", json={"confirm": "first"}, headers=mine)
        assert deleted.status_code == 200, deleted.text
        assert held.count("account:1") == 0


def test_an_espn_league_sent_while_the_account_is_deleted_is_not_kept(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    """Review L1 on PR 346 (issue #226): the snapshot lands after the delete's last
    drop; it is dropped again, not kept for 14 days under the dead account."""
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts) as store:
        account, key = store.create("first")
    with practice_api(tmp_path, accounts_db=accounts, api_token=None) as api:
        app: Any = api.app
        held = app.state.practice_drafts.espn_leagues
        real = held.put

        def delete_then_put(*args: Any) -> Any:
            app.state.accounts.delete("first")
            app.state.account_data.forget(account.id)  # the delete's last drop
            return real(*args)  # the snapshot is kept after it

        held.put = delete_then_put
        sent = api.post(
            "/api/v1/espn/leagues/424242/practice",
            json=espn_snapshot(),
            headers={"Authorization": f"Bearer {key}"},
        )
        assert sent.status_code == 401
        assert held.count(f"account:{account.id}") == 0


def test_a_newer_extensions_extra_fields_are_ignored(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        body = {**espn_snapshot(), "addedLater": {"x": 1}}
        sent = api.post("/api/v1/espn/leagues/424242/practice", json=body)
        assert sent.status_code == 200, sent.text


def test_the_servers_practice_drafts_add_the_players_its_advice_can_name(tmp_path: Path) -> None:
    """PR 898: without this wiring the practice pool lacks every player the table of the
    pick model doesn't list, and the advice names some of them."""
    with practice_api(tmp_path, api_token=None) as api:
        state: Any = cast(Any, api.app).state
        assert state.practice_drafts._extra_players == state.advice.projected_players


def test_a_dynasty_league_is_refused_with_a_code(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    """The page goes by the code, so the sentence beside it can be reworded (#1618)."""
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.responses[f"/league/{LEAGUE}"]["settings"]["type"] = 2
    with practice_api(tmp_path) as api:
        refused = api.get(f"{PRACTICE}/leagues/{LEAGUE}")
        assert refused.status_code == 422
        assert refused.json()["code"] == "dynasty"
        assert refused.json()["detail"]
        started = api.post(PRACTICE, json={"sleeperLeague": LEAGUE, "team": "1"})
        assert started.json()["code"] == "dynasty"
