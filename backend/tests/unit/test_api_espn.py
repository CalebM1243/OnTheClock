"""The ESPN routes: start a feed, push the room's lines, watch the board."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from ontheclock.accounts import AccountStore
from ontheclock.adapters.espn import source
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import (
    PICK_ORDER,
    espn_league,
    espn_players,
    sleeper_players_payload,
    whole_list,
)
from tests.prediction_helpers import add_adp_season, write_sleeper_models

FEEDS = "/api/v1/espn/feeds"


def espn_api(**settings: object) -> TestClient:
    values = {"environment": "test", "api_requests_per_minute": 100_000, **settings}
    return TestClient(create_app(Settings(**values)))  # type: ignore[arg-type]


def start_body(**league: object) -> dict[str, Any]:
    return {
        "leagueId": "424242",
        "season": "2027",
        "league": espn_league(**league),  # type: ignore[arg-type]
        "players": espn_players(),
    }


def start(api: TestClient, **league: object) -> dict[str, Any]:
    response = api.post(FEEDS, json=start_body(**league))
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def owner_line(context: dict[str, Any], pick_no: int, player: int) -> str:
    teams = context["settings"]["teams"]
    rnd, index = divmod(pick_no - 1, teams)
    slot = index + 1 if rnd % 2 == 0 else teams - index
    return f"SELECTED {context['slotToManagerId'][str(slot)]} {player} 20"


def until[T](get: Callable[[], T], wanted: Callable[[T], bool]) -> T:
    for _ in range(400):
        answer = get()
        if wanted(answer):
            return answer
    raise AssertionError("never got there")


def test_a_feed_from_start_to_board(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    with espn_api() as api:
        started = start(api)
        feed_id, key, context = started["feedId"], started["writeKey"], started["context"]
        assert feed_id.startswith("espn-")
        assert context["platform"] == "espn"
        assert context["draftId"] == feed_id
        assert started["scoringNotRead"] == [209]
        lines = ["STATE 1", owner_line(context, 1, 4429795), owner_line(context, 2, -16008)]
        pushed = api.post(f"{FEEDS}/{feed_id}/frames", json={"writeKey": key, "lines": lines})
        assert pushed.status_code == 200, pushed.text
        assert pushed.json() == {"lines": 3, "picks": 2, "missing": [], "complete": False}
        live = until(
            lambda: api.get(f"{FEEDS}/{feed_id}/live").json(),
            lambda body: len(body["snapshot"]["picks"]) == 2,
        )
        assert live["feed"] == "following"
        first, second = live["snapshot"]["picks"]
        assert first["player"]["playerKey"] == "sleeper:9221"
        assert first["player"]["name"] == "Jahmyr Gibbs"
        assert second["player"]["playerKey"] == "sleeper:DET"
        version = live["snapshot"]["version"]
        assert api.get(f"{FEEDS}/{feed_id}/live", params={"since": version}).status_code == 204
    assert "/players/nfl" in fake_sleeper.calls


def test_sleepers_list_is_read_once_for_many_feeds(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    with espn_api() as api:
        for _ in range(3):
            start(api)
    assert fake_sleeper.calls.count("/players/nfl") == 1


def test_without_sleepers_list_players_are_matched_by_name(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.broken["/players/nfl"] = 500
    with espn_api(sleeper_retry_backoff_seconds=0) as api:
        started = start(api)
        key, feed_id = started["writeKey"], started["feedId"]
        line = owner_line(started["context"], 1, 4429795)
        api.post(f"{FEEDS}/{feed_id}/frames", json={"writeKey": key, "lines": [line]})
        live = until(
            lambda: api.get(f"{FEEDS}/{feed_id}/live").json(),
            lambda body: len(body["snapshot"]["picks"]) == 1,
        )
        # No Sleeper names to match against either: the ESPN key and name stay.
        assert live["snapshot"]["picks"][0]["player"]["playerKey"] == "espn:4429795"
        assert live["snapshot"]["picks"][0]["player"]["name"] == "Jahmyr Gibbs"


def test_the_list_can_be_switched_off(fake_sleeper: FakeSleeperAPI) -> None:
    with espn_api(espn_player_list=False) as api:
        start(api)
    assert "/players/nfl" not in fake_sleeper.calls


def test_writes_need_the_feeds_key(fake_sleeper: FakeSleeperAPI) -> None:
    with espn_api() as api:
        started = start(api)
        url = f"{FEEDS}/{started['feedId']}/frames"
        assert api.post(url, json={"writeKey": "nope", "lines": []}).status_code == 403
        assert api.post(url, json={"writeKey": "", "lines": []}).status_code == 403
        other = f"{FEEDS}/espn-{'0' * 32}/frames"
        assert api.post(other, json={"writeKey": "x", "lines": []}).status_code == 404


def test_the_goodbye_needs_the_feeds_key_and_changes_nothing_else(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    with espn_api() as api:
        started = start(api)
        url = f"{FEEDS}/{started['feedId']}/goodbye"
        assert api.post(url, json={"writeKey": "nope"}).status_code == 403
        assert api.post(url, json={"writeKey": ""}).status_code == 403
        assert (
            api.post(f"{FEEDS}/espn-{'0' * 32}/goodbye", json={"writeKey": "x"}).status_code == 404
        )
        assert api.post(url, content=b"x" * 5000).status_code == 413
        feed = api.app.state.espn_feeds.get(started["feedId"])  # type: ignore[attr-defined]
        assert feed.source._goodbye_at is None  # a refused goodbye leaves no mark
        for _ in range(2):  # repeats are harmless
            ok = api.post(url, json={"writeKey": started["writeKey"]})
            assert ok.status_code == 204
        assert feed.source._goodbye_at is not None
        # The feed is still there and takes batches: only the board's trust changed.
        pushed = api.post(
            f"{FEEDS}/{started['feedId']}/frames",
            json={"writeKey": started["writeKey"], "lines": []},
        )
        assert pushed.status_code == 200
        assert feed.source._goodbye_at is None


def test_a_feed_sending_too_fast_is_told_to_wait(fake_sleeper: FakeSleeperAPI) -> None:
    with espn_api() as api:
        started = start(api)
        feed = api.app.state.espn_feeds.get(started["feedId"])  # type: ignore[attr-defined]
        feed._tokens, feed._tokens_at = 0.0, time.monotonic() + 3600  # bucket empty
        url = f"{FEEDS}/{started['feedId']}/frames"
        response = api.post(url, json={"writeKey": started["writeKey"], "lines": []})
        assert response.status_code == 429
        assert response.headers["Retry-After"] == "1"


def test_a_start_that_fails_after_the_feed_was_made_gives_its_place_back(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    with espn_api() as api:
        hub = api.app.state.espn_hub  # type: ignore[attr-defined]

        async def broken(draft_id: str) -> None:
            raise RuntimeError("boom")

        monkeypatch.setattr(hub, "open", broken)
        with pytest.raises(RuntimeError):
            api.post(FEEDS, json=start_body())
        assert len(api.app.state.espn_feeds) == 0  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "path",
    [f"{FEEDS}/42/live", f"{FEEDS}/espn-XYZ/live", f"{FEEDS}/espn-{'a' * 31}/live"],
)
def test_feed_ids_are_checked(fake_sleeper: FakeSleeperAPI, path: str) -> None:
    with espn_api() as api:
        assert api.get(path).status_code == 422


def test_bodies_are_limited_before_they_are_read(fake_sleeper: FakeSleeperAPI) -> None:
    with espn_api() as api:
        big = b"{" + b" " * 2_100_000 + b"}"
        response = api.post(FEEDS, content=big, headers={"content-type": "application/json"})
        assert response.status_code == 413
        started = start(api)
        url = f"{FEEDS}/{started['feedId']}/frames"
        too_many = {"writeKey": started["writeKey"], "lines": ["STATE 1"] * 501}
        assert api.post(url, json=too_many).status_code == 422
        chunks = iter([b'{"writeKey": "x", "lines": ["', b"x" * 1_100_000, b'"]}'])
        assert api.post(url, content=chunks).status_code == 413


def test_unreadable_bodies_say_where_without_quoting(fake_sleeper: FakeSleeperAPI) -> None:
    with espn_api() as api:
        body = start_body()
        body["leagueId"] = "secret-league-name"
        response = api.post(FEEDS, json=body)
        assert response.status_code == 422
        assert "secret-league-name" not in response.text
        assert "leagueId" in response.text
        assert api.post(FEEDS, content=b"not json").status_code == 422


def test_a_league_that_cant_be_followed_is_a_422(fake_sleeper: FakeSleeperAPI) -> None:
    with espn_api() as api:
        response = api.post(FEEDS, json=start_body(draft_type="OFFLINE"))
        assert response.status_code == 422
        assert "offline" in response.json()["detail"]
        response = api.post(FEEDS, json=start_body(teams=[]))
        assert response.status_code == 422


def test_routes_need_the_token(fake_sleeper: FakeSleeperAPI) -> None:
    with espn_api(api_token="s3cret-token") as api:
        assert api.post(FEEDS, json=start_body()).status_code == 401
        response = api.post(
            FEEDS, json=start_body(), headers={"Authorization": "Bearer s3cret-token"}
        )
        assert response.status_code == 201
        feed_id = response.json()["feedId"]
        assert api.get(f"{FEEDS}/{feed_id}/live").status_code == 401
        with api.websocket_connect(f"{FEEDS}/{feed_id}/channel") as socket:
            socket.send_json({"token": "wrong"})
            with pytest.raises(WebSocketDisconnect) as closed:
                socket.receive_json()
            assert closed.value.code == 4401


def test_the_server_limit_on_feeds(fake_sleeper: FakeSleeperAPI) -> None:
    with espn_api(espn_max_feeds=2, espn_feeds_per_client=1) as api:
        first = start(api)
        # The same client replaces its feed rather than holding two, even for
        # another league.
        second = api.post(FEEDS, json={**start_body(), "leagueId": "515151"}).json()
        url = f"{FEEDS}/{first['feedId']}/frames"
        assert api.post(url, json={"writeKey": first["writeKey"], "lines": []}).status_code == 404
        url = f"{FEEDS}/{second['feedId']}/frames"
        assert api.post(url, json={"writeKey": second["writeKey"], "lines": []}).status_code == 200
    with espn_api(espn_max_feeds=1) as api:
        start(api)
        response = api.post(FEEDS, json={**start_body(), "leagueId": "515151"})
        assert response.status_code == 503
        assert response.headers["Retry-After"] == "60"


def test_the_channel_sends_the_board(fake_sleeper: FakeSleeperAPI) -> None:
    with espn_api() as api:
        started = start(api)
        feed_id, key = started["feedId"], started["writeKey"]
        with api.websocket_connect(f"{FEEDS}/{feed_id}/channel") as socket:
            socket.send_json({})
            first = socket.receive_json()
            assert first["type"] == "live"
            line = owner_line(started["context"], 1, 4429795)
            api.post(f"{FEEDS}/{feed_id}/frames", json={"writeKey": key, "lines": [line]})
            message = until(socket.receive_json, lambda m: len(m["snapshot"]["picks"]) == 1)
            assert message["snapshot"]["picks"][0]["platform"] == "espn"


def test_an_unknown_feed_on_the_channel_is_a_4404(fake_sleeper: FakeSleeperAPI) -> None:
    with (
        espn_api() as api,
        api.websocket_connect(f"{FEEDS}/espn-{'0' * 32}/channel") as socket,
    ):
        socket.send_json({})
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 4404


def test_predictions_for_an_espn_draft_use_the_matched_sleeper_ids(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    models_dir = write_sleeper_models(tmp_path / "models")
    add_adp_season(models_dir, "2027/ppr")
    # ESPN ids 7000+i are Sleeper's 5000+i, the players the test models know.
    payload = {
        str(5000 + i): {
            "full_name": f"Player {5000 + i}",
            "position": "WR",
            "team": "DET",
            "espn_id": 7000 + i,
        }
        for i in range(300)
    }
    fake_sleeper.responses["/players/nfl"] = whole_list(payload)
    with espn_api(models_dir=models_dir, prediction_runs=200) as api:
        started = start(api)
        feed_id, key, context = started["feedId"], started["writeKey"], started["context"]
        lines = [owner_line(context, n, 7000 + n) for n in range(1, 4)]
        api.post(f"{FEEDS}/{feed_id}/frames", json={"writeKey": key, "lines": lines})
        slot = 4
        with api.websocket_connect(f"{FEEDS}/{feed_id}/channel") as socket:
            socket.send_json({"slot": slot, "top": 20})
            report = until(
                socket.receive_json, lambda m: m["type"] in ("availability", "unavailable")
            )
            assert report["type"] == "availability", report
            players = {p["playerId"] for p in report["report"]["players"]}
            # Drafted players are not on the board's odds; the rest are Sleeper ids.
            assert "5001" not in players
            assert players <= {str(5000 + i) for i in range(300)} | {"4984"}


def test_openapi_lists_the_espn_routes(fake_sleeper: FakeSleeperAPI) -> None:
    with espn_api() as api:
        paths = json.loads(api.get("/openapi.json").text)["paths"]
    assert f"{FEEDS}" in paths
    assert f"{FEEDS}/{{feed_id}}/frames" in paths
    assert f"{FEEDS}/{{feed_id}}/goodbye" in paths
    assert f"{FEEDS}/{{feed_id}}/live" in paths
    assert f"{FEEDS}/mine" in paths


def test_an_espn_feed_is_one_of_the_accounts_live_drafts(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        keys = [store.create(name)[1] for name in ("a", "b")]
    first, second = ({"Authorization": f"Bearer {key}"} for key in keys)
    with espn_api(accounts_db=path, live_drafts_per_account=1) as api:
        started = api.post(FEEDS, json=start_body(), headers=first)
        assert started.status_code == 201
        feed_id = started.json()["feedId"]
        frames = {"writeKey": started.json()["writeKey"], "lines": []}
        assert api.post(f"{FEEDS}/{feed_id}/frames", json=frames, headers=first).status_code == 200
        assert api.get(f"{FEEDS}/{feed_id}/live", headers=first).status_code == 200
        # A second feed is past this account's allowance, and its place is given back.
        refused = api.post(FEEDS, json={**start_body(), "leagueId": "515151"}, headers=first)
        assert refused.status_code == 429
        assert refused.headers["Retry-After"] == "60"
        assert len(api.app.state.espn_feeds) == 1  # type: ignore[attr-defined]
        # Feeds count per account, not per address: the other account has its own.
        assert api.post(FEEDS, json=start_body(), headers=second).status_code == 201
        # Someone else's feed is not theirs to watch (see test_only_the_owner_reads_a_feed).
        assert api.get(f"{FEEDS}/{feed_id}/live", headers=second).status_code == 404
        # Wrong or missing keys get nothing.
        assert api.post(FEEDS, json=start_body()).status_code == 401


def test_the_espn_channel_takes_account_keys(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        _, key = store.create("a")
    headers = {"Authorization": f"Bearer {key}"}
    with espn_api(accounts_db=path) as api:
        started = api.post(FEEDS, json=start_body(), headers=headers).json()
        url = f"{FEEDS}/{started['feedId']}/channel"
        with api.websocket_connect(url) as socket:
            socket.send_json({"token": key})
            assert socket.receive_json()["type"] == "live"
        with api.websocket_connect(url) as socket:
            socket.send_json({"token": "wrong"})
            with pytest.raises(WebSocketDisconnect) as closed:
                socket.receive_json()
            assert closed.value.code == 4401


def test_reloading_the_draft_room_replaces_the_feed(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        _, key = store.create("a")
    headers = {"Authorization": f"Bearer {key}"}
    with espn_api(accounts_db=path, live_drafts_per_account=3) as api:
        ids = []
        for _ in range(5):
            started = api.post(FEEDS, json=start_body(), headers=headers)
            assert started.status_code == 201, started.text
            ids.append(started.json()["feedId"])
        assert len(api.app.state.espn_feeds) == 1  # type: ignore[attr-defined]
        assert api.get(f"{FEEDS}/{ids[-1]}/live", headers=headers).status_code == 200
        allowance = api.app.state.draft_allowance  # type: ignore[attr-defined]
        caller = next(iter(allowance._drafts))
        assert list(allowance._drafts[caller]) == [ids[-1]]
        # Another league is a second draft; the replaced feeds are gone for good (an
        # older page is told to follow the newest one instead: see the 409 tests).
        other = {**start_body(), "leagueId": "515151"}
        assert api.post(FEEDS, json=other, headers=headers).status_code == 201
        assert len(api.app.state.espn_feeds) == 2  # type: ignore[attr-defined]
        old = {"writeKey": "x" * 64, "lines": []}
        gone = api.post(f"{FEEDS}/{ids[0]}/frames", json=old, headers=headers)
        assert gone.status_code == 409
        assert gone.json() == {"movedTo": ids[-1]}


def test_only_the_account_that_started_a_feed_reads_it(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    """A feed is a private league's live board: another account that learns its id gets
    the same answer as for an id never used, on every way in."""
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        owner_key, other_key = (store.create(name)[1] for name in ("owner", "other"))
    owner = {"Authorization": f"Bearer {owner_key}"}
    other = {"Authorization": f"Bearer {other_key}"}
    with espn_api(accounts_db=path, api_token="t" * 40) as api:
        started = api.post(FEEDS, json=start_body(), headers=owner).json()
        feed = f"{FEEDS}/{started['feedId']}"
        assert api.get(f"{feed}/live", headers=owner).status_code == 200
        never_used = api.get(f"{FEEDS}/espn-{'0' * 32}/live", headers=other)
        refused = api.get(f"{feed}/live", headers=other)
        assert refused.status_code == never_used.status_code == 404
        assert refused.json() == never_used.json()
        said = api.put(f"{feed}/presence?slot=1", json={"presence": "autopick"}, headers=other)
        assert said.status_code == 404
        # The operator's shared token may read any feed.
        shared = {"Authorization": f"Bearer {'t' * 40}"}
        assert api.get(f"{feed}/live", headers=shared).status_code == 200
        with api.websocket_connect(f"{feed}/channel") as socket:
            socket.send_json({"token": other_key})
            with pytest.raises(WebSocketDisconnect) as closed:
                socket.receive_json()
            assert closed.value.code == 4404
        with api.websocket_connect(f"{feed}/channel") as socket:
            socket.send_json({"token": owner_key})
            assert socket.receive_json()["type"] == "live"


def test_a_feed_started_with_the_shared_token_is_open_to_accounts(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    """Without an account behind it there is no owner to keep it for (as before)."""
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        _, key = store.create("a")
    with espn_api(accounts_db=path, api_token="t" * 40) as api:
        shared = {"Authorization": f"Bearer {'t' * 40}"}
        started = api.post(FEEDS, json=start_body(), headers=shared).json()
        account = {"Authorization": f"Bearer {key}"}
        assert api.get(f"{FEEDS}/{started['feedId']}/live", headers=account).status_code == 200


def test_the_owner_can_still_say_who_is_picking(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        _, key = store.create("owner")
    headers = {"Authorization": f"Bearer {key}"}
    with espn_api(accounts_db=path) as api:
        started = api.post(FEEDS, json=start_body(), headers=headers).json()
        said = api.put(
            f"{FEEDS}/{started['feedId']}/presence?slot=1",
            json={"presence": "autopick"},
            headers=headers,
        )
        assert said.status_code == 200, said.text


def test_an_auction_rooms_sales_and_block_reach_the_channel(fake_sleeper: FakeSleeperAPI) -> None:
    """ESPN's salary cap room: the block card and every team's budget follow its lines."""
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    with espn_api() as api:
        started = start(api, draft_type="AUCTION")
        feed_id, key = started["feedId"], started["writeKey"]
        team = started["context"]["managers"][0]["platformId"]

        def push(*lines: str) -> None:
            body = {"writeKey": key, "lines": list(lines)}
            assert api.post(f"{FEEDS}/{feed_id}/frames", json=body).status_code == 200

        with api.websocket_connect(f"{FEEDS}/{feed_id}/channel") as socket:
            socket.send_json({})
            assert socket.receive_json()["type"] == "live"
            push("STATE 1", f"NOMINATION {team} 25000", f"BID {team} 4429795 7 25000 18998")
            news = until(socket.receive_json, lambda m: m["type"] == "block" and m["block"])
            assert news["block"]["platformId"] == "9221"  # Jahmyr Gibbs, matched to Sleeper
            assert news["block"]["bid"] == 7
            push(f"SOLD {team} 4429795 2 46")
            board = until(
                socket.receive_json,
                lambda m: m["type"] == "live" and len(m["snapshot"]["picks"]) == 1,
            )
            (sale,) = board["snapshot"]["picks"]
            assert sale["auctionAmount"] == 46
            mine = next(t for t in board["snapshot"]["teams"] if t["managerId"] == team)
            assert (mine["budgetSpent"], mine["budgetLeft"]) == (46, 154)


def test_the_advice_service_is_given_espns_ranking_of_a_feeds_players(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    from types import SimpleNamespace

    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    with espn_api() as api:
        places = api.app.state.advice.espn_places  # type: ignore[attr-defined]
        assert places is not None
        body = start_body()
        for rank, player in enumerate(body["players"], 1):
            player["draftRanks"] = {kind: rank for kind in ("STANDARD", "PPR", "SUPERFLEX")}
        response = api.post(FEEDS, json=body)
        assert response.status_code == 201, response.text
        feed_id = response.json()["feedId"]
        feed = api.app.state.espn_feeds.get(feed_id)  # type: ignore[attr-defined]
        assert feed is not None
        assert places(SimpleNamespace(draft_id=feed_id)) == {
            "9221": 1.0,
            "6794": 2.0,
            "6786": 3.0,
            "9509": 4.0,
            "7564": 5.0,
            "4881": 6.0,
            "4983": 7.0,
            "1466": 8.0,
            "9493": 9.0,
            "4984": 10.0,
        }
        assert places(SimpleNamespace(draft_id="espn-missing")) is None


def test_a_newer_extension_can_start_feed_and_say_presence(fake_sleeper: FakeSleeperAPI) -> None:
    """Fields a newer extension adds are read past, not refused with a 422."""
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    with espn_api() as api:
        response = api.post(FEEDS, json=start_body() | {"extensionVersion": "9.9.9"})
        assert response.status_code == 201, response.text
        started = response.json()
        feed_id, key, context = started["feedId"], started["writeKey"], started["context"]
        line = owner_line(context, 1, 4429795)
        body = {"writeKey": key, "lines": [line], "sentAt": 1765000000000}
        pushed = api.post(f"{FEEDS}/{feed_id}/frames", json=body)
        assert pushed.status_code == 200, pushed.text
        assert pushed.json()["picks"] == 1
        said = api.put(
            f"{FEEDS}/{feed_id}/presence?slot=1", json={"presence": "autopick", "why": "clock"}
        )
        assert said.status_code == 200, said.text
        # A missing or wrong field is still refused.
        assert api.post(f"{FEEDS}/{feed_id}/frames", json={"lines": [line]}).status_code == 422
        bad = api.put(f"{FEEDS}/{feed_id}/presence?slot=1", json={"presence": "maybe"})
        assert bad.status_code == 422


def account_headers(path: Path, *names: str) -> list[dict[str, str]]:
    with AccountStore(path) as store:
        return [{"Authorization": f"Bearer {store.create(name)[1]}"} for name in names]


def test_an_account_is_listed_only_its_own_drafts(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    path = tmp_path / "accounts.sqlite3"
    mine, theirs = account_headers(path, "ann", "bob")
    with espn_api(accounts_db=path) as api:
        body = {**start_body(), "teamId": PICK_ORDER[2]}
        started = api.post(FEEDS, json=body, headers=mine).json()
        calls = len(fake_sleeper.calls)
        listed = api.get(f"{FEEDS}/mine", headers=mine)
        assert listed.status_code == 200, listed.text
        assert listed.headers["cache-control"] == "no-store"
        assert listed.json() == {
            "feeds": [
                {
                    "feedId": started["feedId"],
                    "leagueName": "Synthetic League",
                    "season": "2027",
                    "teams": 10,
                    "slot": 3,
                    "picks": 0,
                }
            ]
        }
        assert started["writeKey"] not in listed.text
        assert len(fake_sleeper.calls) == calls  # the list asks no platform anything
        assert api.get(f"{FEEDS}/mine", headers=theirs).json() == {"feeds": []}
        assert api.get(f"{FEEDS}/mine").status_code == 401


def test_the_shared_token_is_not_listed_accounts_drafts(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    (account,) = account_headers(path, "ann")
    shared = {"Authorization": f"Bearer {'t' * 40}"}
    with espn_api(accounts_db=path, api_token="t" * 40) as api:
        api.post(FEEDS, json=start_body(), headers=account)
        assert api.get(f"{FEEDS}/mine", headers=shared).json() == {"feeds": []}
        ours = api.post(FEEDS, json=start_body(), headers=shared).json()
        listed = api.get(f"{FEEDS}/mine", headers=shared).json()["feeds"]
        assert [(f["feedId"], f["slot"]) for f in listed] == [(ours["feedId"], None)]


@pytest.mark.parametrize("draft_type", ["SNAKE", "AUCTION"])
def test_a_reload_sends_the_other_device_to_the_new_feed(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, draft_type: str
) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    path = tmp_path / "accounts.sqlite3"
    mine, theirs = account_headers(path, "ann", "bob")
    token = mine["Authorization"].removeprefix("Bearer ")
    hello = {"token": token, "slot": 1}
    # One live draft per account: the phone holding the old feed must not block the new.
    with espn_api(accounts_db=path, live_drafts_per_account=1) as api:
        body = start_body(draft_type=draft_type)
        old = api.post(FEEDS, json=body, headers=mine).json()
        with api.websocket_connect(f"{FEEDS}/{old['feedId']}/channel") as phone:
            phone.send_json(hello)
            assert phone.receive_json()["type"] == "live"
            reloaded = time.monotonic()
            response = api.post(FEEDS, json=body, headers=mine)
            assert response.status_code == 201, response.text
            new = response.json()
            moved = until(phone.receive_json, lambda m: m["type"] == "moved")
            column = 1  # the same order: the same team stays where it was
            assert moved == {"type": "moved", "draftId": new["feedId"], "slot": column}
            assert time.monotonic() - reloaded < 5
            with pytest.raises(WebSocketDisconnect) as closed:
                phone.receive_json()
            assert closed.value.code == 4404
        # A phone that was asleep meanwhile is told too, even after a second reload.
        newest = api.post(FEEDS, json=body, headers=mine).json()
        with api.websocket_connect(f"{FEEDS}/{old['feedId']}/channel") as phone:
            phone.send_json(hello)
            # Asleep, only the old id to go by, and no team id from the extension.
            assert phone.receive_json() == {
                "type": "moved",
                "draftId": newest["feedId"],
                "slot": None,
            }
        # Another account asking about an old id learns nothing about the new one.
        other = {"token": theirs["Authorization"].removeprefix("Bearer "), "slot": 1}
        with api.websocket_connect(f"{FEEDS}/{old['feedId']}/channel") as stranger:
            stranger.send_json(other)
            with pytest.raises(WebSocketDisconnect) as refused:
                stranger.receive_json()
            assert refused.value.code == 4404
        old_live = f"{FEEDS}/{old['feedId']}/live"
        assert api.get(old_live, headers=theirs).status_code == 404
        with api.websocket_connect(f"{FEEDS}/{newest['feedId']}/channel") as stranger:
            stranger.send_json(other)
            with pytest.raises(WebSocketDisconnect) as refused:
                stranger.receive_json()
            assert refused.value.code == 4404


def test_the_memory_of_replaced_feeds_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(source, "MAX_REMEMBERED_FEEDS", 2)
    feeds = source.EspnFeeds()
    league = EspnLeague.model_validate(espn_league())
    made = [
        feeds.create(league, league_id="1", season="2027", players=[], index=None, client="a")
        for _ in range(5)
    ]
    assert feeds.moved_to(made[-2].feed_id) is made[-1]
    assert feeds.moved_to(made[0].feed_id) is None  # forgotten
    assert feeds.moved_to(made[-1].feed_id) is None
    feeds.close()


def test_a_reload_after_the_order_changed_keeps_the_team(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    (mine,) = account_headers(path, "ann")
    token = mine["Authorization"].removeprefix("Bearer ")
    own, watched = PICK_ORDER[2], PICK_ORDER[0]
    turned = list(reversed(PICK_ORDER))
    with espn_api(accounts_db=path) as api:
        old = api.post(FEEDS, json={**start_body(), "teamId": own}, headers=mine).json()
        url = f"{FEEDS}/{old['feedId']}/channel"
        with api.websocket_connect(url) as phone:
            phone.send_json({"token": token, "slot": 1})  # following another's team
            assert phone.receive_json()["type"] == "live"
            body = {**start_body(pick_order=turned), "teamId": own}
            new = api.post(FEEDS, json=body, headers=mine).json()
            moved = until(phone.receive_json, lambda m: m["type"] == "moved")
            assert moved["slot"] == turned.index(watched) + 1
        with api.websocket_connect(url) as phone:
            phone.send_json({"token": token, "slot": 3})
            assert phone.receive_json() == {
                "type": "moved",
                "draftId": new["feedId"],
                "slot": turned.index(own) + 1,
            }


def _frames(api: TestClient, feed: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
    body = {"writeKey": feed["writeKey"], "lines": []}
    return api.post(f"{FEEDS}/{feed['feedId']}/frames", json=body, headers=headers or {})


def test_an_older_page_is_told_which_feed_leads(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    """Two tabs for one league: the older page's batch gets a 409 naming the newer feed
    (never its write key); the newer feed is untouched; a stranger gets a 404."""
    path = tmp_path / "accounts.sqlite3"
    mine, theirs = account_headers(path, "ann", "bob")
    with espn_api(accounts_db=path) as api:
        old = api.post(FEEDS, json=start_body(), headers=mine).json()
        new = api.post(FEEDS, json=start_body(), headers=mine).json()
        answer = _frames(api, old, mine)
        assert answer.status_code == 409
        assert answer.json() == {"movedTo": new["feedId"]}
        assert new["writeKey"] not in answer.text
        # Asking again, and again, changes nothing for the newer feed.
        for _ in range(3):
            assert _frames(api, old, mine).status_code == 409
        assert _frames(api, new, mine).status_code == 200
        feeds = api.app.state.espn_feeds  # type: ignore[attr-defined]
        assert [f.feed_id for f in feeds.open_feeds()] == [new["feedId"]]
        # Another account in the same league never hears of this one.
        assert _frames(api, old, theirs).status_code == 404
        # A third page leads: the first one is told of it through the chain.
        newest = api.post(FEEDS, json=start_body(), headers=mine).json()
        assert _frames(api, old, mine).json() == {"movedTo": newest["feedId"]}


def test_two_accounts_in_one_league_never_get_a_409_about_each_other(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    mine, theirs = account_headers(path, "ann", "bob")
    with espn_api(accounts_db=path) as api:
        first = api.post(FEEDS, json=start_body(), headers=mine).json()
        second = api.post(FEEDS, json=start_body(), headers=theirs).json()
        assert _frames(api, first, mine).status_code == 200
        assert _frames(api, second, theirs).status_code == 200


def test_the_older_page_gets_a_404_once_the_newer_feed_is_gone(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    """The newer feed was told goodbye and its grace is over, or went quiet: the older
    page takes over (404, as before). After a restart neither feed exists: also 404."""
    path = tmp_path / "accounts.sqlite3"
    (mine,) = account_headers(path, "ann")
    with espn_api(accounts_db=path) as api:
        old = api.post(FEEDS, json=start_body(), headers=mine).json()
        new = api.post(FEEDS, json=start_body(), headers=mine).json()
        assert _frames(api, old, mine).status_code == 409
        feed = api.app.state.espn_feeds.get(new["feedId"])  # type: ignore[attr-defined]
        clock = feed.source._monotonic
        shift = 0.0
        feed.source._monotonic = lambda: clock() + shift  # type: ignore[method-assign]
        # Goodbye, within the grace: still leading.
        said = api.post(
            f"{FEEDS}/{new['feedId']}/goodbye", json={"writeKey": new["writeKey"]}, headers=mine
        )
        assert said.status_code == 204
        assert _frames(api, old, mine).status_code == 409
        shift = feed.source.limits.goodbye_grace_seconds + 1
        assert _frames(api, old, mine).status_code == 404
        # A quiet feed (no batch for the quiet time) is not led either.
        shift = 0.0
        feed.source._goodbye_at = None
        assert _frames(api, old, mine).status_code == 409
        shift = feed.source.limits.quiet_seconds + 1
        assert _frames(api, old, mine).status_code == 404
    # A server restart: a fresh app knows neither feed.
    with espn_api(accounts_db=path) as fresh:
        assert _frames(fresh, old, mine).status_code == 404
        assert _frames(fresh, new, mine).status_code == 404


def _send(api: TestClient, feed: dict[str, Any], headers: dict[str, str], lines: list[str]) -> Any:
    body = {"writeKey": feed["writeKey"], "lines": lines}
    return api.post(f"{FEEDS}/{feed['feedId']}/frames", json=body, headers=headers)


def test_the_lead_changes_only_when_the_leader_has_no_lines_and_the_follower_hears_one(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    """A newest page whose room connection died still beats every 10 s: that must not
    freeze the older page that hears every pick. Two live tabs and a paused room (no
    lines anywhere) change nothing; a dead leader is replaced by a follower's line."""
    path = tmp_path / "accounts.sqlite3"
    (mine,) = account_headers(path, "ann")
    quiet = 0.0
    with espn_api(accounts_db=path) as api:
        old = api.post(FEEDS, json=start_body(), headers=mine).json()
        new = api.post(FEEDS, json=start_body(), headers=mine).json()
        feed = api.app.state.espn_feeds.get(new["feedId"])  # type: ignore[attr-defined]
        real = feed.source._monotonic
        feed.source._monotonic = lambda: real() + quiet  # type: ignore[method-assign]
        limit = feed.source.limits.quiet_seconds

        # Two live tabs: the leader has lines, the follower asks with lines: 409.
        quiet = limit - 5
        assert _send(api, new, mine, ["STATE 1"]).status_code == 200
        quiet = limit + 20
        assert _send(api, old, mine, ["STATE 1"]).status_code == 409
        # A paused room: nobody has lines, the follower's ask is empty: 409, as ever.
        quiet = limit * 3
        assert _send(api, new, mine, []).status_code == 200  # heartbeat only
        assert _send(api, old, mine, []).status_code == 409
        # A dead leader (heartbeats, no lines for the quiet time): an empty ask keeps
        # following, a line it just heard takes over, and is never applied to the leader.
        picks = feed.source.lines_read
        taken = _send(api, old, mine, ["STATE 1"])
        assert taken.status_code == 404
        assert feed.source.lines_read == picks
        assert "movedTo" not in taken.text
