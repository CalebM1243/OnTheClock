"""The Yahoo routes: start a feed, push the room's frames, watch the board."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import sleeper_players_payload
from tests.yahoo_helpers import (
    ORDER,
    order_line,
    pick_line,
    snake_owners,
    yahoo_league,
    yahoo_players,
)

FEEDS = "/api/v1/yahoo/feeds"
OWNERS = snake_owners(ORDER)


def yahoo_api(**settings: object) -> TestClient:
    values = {"environment": "test", "api_requests_per_minute": 100_000, **settings}
    return TestClient(create_app(Settings(**values)))  # type: ignore[arg-type]


def start_body(**league: Any) -> dict[str, Any]:
    return {
        "leagueId": "9001",
        "season": "2027",
        "league": yahoo_league(**league),
        "players": yahoo_players(),
    }


def start(api: TestClient, **league: Any) -> dict[str, Any]:
    response = api.post(FEEDS, json=start_body(**league))
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def until[T](get: Callable[[], T], wanted: Callable[[T], bool]) -> T:
    for _ in range(400):
        answer = get()
        if wanted(answer):
            return answer
    raise AssertionError("never got there")


def test_a_feed_from_start_to_board(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    with yahoo_api() as api:
        started = start(api)
        feed_id, key, context = started["feedId"], started["writeKey"], started["context"]
        assert feed_id.startswith("yahoo-")
        assert context["platform"] == "yahoo"
        assert context["draftId"] == feed_id
        assert started["scoringNotRead"] == []
        lines = [order_line(OWNERS), pick_line(1, 40001, 7), pick_line(2, 40011, 3)]
        pushed = api.post(f"{FEEDS}/{feed_id}/frames", json={"writeKey": key, "lines": lines})
        assert pushed.status_code == 200, pushed.text
        assert pushed.json() == {"lines": 3, "picks": 2, "missing": [], "complete": False}
        live = until(
            lambda: api.get(f"{FEEDS}/{feed_id}/live").json(),
            lambda body: len(body["snapshot"]["picks"]) == 2,
        )
        assert live["feed"] == "following"
        first, second = live["snapshot"]["picks"]
        assert first["platform"] == "yahoo"
        assert first["player"]["playerKey"] == "sleeper:9221"
        assert first["player"]["name"] == "Jahmyr Gibbs"
        assert first["manager"]["platformId"] == "7"
        assert first["draftSlot"] == 1
        assert second["player"]["playerKey"] == "sleeper:DET"
        assert live["snapshot"]["context"]["settings"]["teams"] == 12
        version = live["snapshot"]["version"]
        assert api.get(f"{FEEDS}/{feed_id}/live", params={"since": version}).status_code == 204
    assert "/players/nfl" in fake_sleeper.calls


def test_scoring_that_cannot_be_read_is_said_when_the_feed_starts(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    scoring = [
        {"name": "Passing Yards", "position_type": "O", "value": 0.04, "stat_id": 4},
        {"name": "Tackles for Loss", "position_type": "DT", "value": 1, "stat_id": 71},
    ]
    with yahoo_api() as api:
        started = start(api, scoring=scoring)
    assert started["scoringNotRead"] == [71]
    assert started["context"]["scoring"]["raw"]["yahoo_stat_71"] == 1


def test_without_sleepers_list_players_are_matched_by_name_and_kept_by_yahoos_key(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.broken["/players/nfl"] = 500
    with yahoo_api(sleeper_retry_backoff_seconds=0) as api:
        started = start(api)
        key, feed_id = started["writeKey"], started["feedId"]
        lines = [order_line(OWNERS), pick_line(1, 40001, 7)]
        api.post(f"{FEEDS}/{feed_id}/frames", json={"writeKey": key, "lines": lines})
        live = until(
            lambda: api.get(f"{FEEDS}/{feed_id}/live").json(),
            lambda body: len(body["snapshot"]["picks"]) == 1,
        )
        assert live["snapshot"]["picks"][0]["player"]["playerKey"] == "yahoo:40001"
        assert live["snapshot"]["picks"][0]["player"]["name"] == "Jahmyr Gibbs"


@pytest.mark.parametrize(
    ("league", "words"),
    [
        ({"is_auction": True}, "auction"),
        ({"draft_type": "auction"}, "auction"),
        ({"draft_type": "offline"}, "no live draft room"),
        ({"team_ids": []}, "no teams"),
    ],
)
def test_a_league_that_cannot_be_followed_is_refused_with_the_reason(
    fake_sleeper: FakeSleeperAPI, league: dict[str, Any], words: str
) -> None:
    with yahoo_api() as api:
        response = api.post(FEEDS, json=start_body(**league))
        assert response.status_code == 422
        assert words in response.json()["detail"]
        assert len(api.app.state.yahoo_feeds) == 0  # type: ignore[attr-defined]


def test_a_start_that_is_not_a_league_says_where_and_never_what(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    with yahoo_api() as api:
        bad = api.post(FEEDS, json={"leagueId": "x", "season": "2027", "league": "Secret Name"})
        assert bad.status_code == 422
        assert "Secret Name" not in bad.text
        assert "leagueId" in bad.text
        huge = api.post(FEEDS, content=b"x" * 2_000_001)
        assert huge.status_code == 413


def test_writes_need_the_feeds_key(fake_sleeper: FakeSleeperAPI) -> None:
    with yahoo_api() as api:
        started = start(api)
        url = f"{FEEDS}/{started['feedId']}/frames"
        assert api.post(url, json={"writeKey": "nope", "lines": []}).status_code == 403
        assert api.post(url, json={"writeKey": "", "lines": []}).status_code == 403
        other = f"{FEEDS}/yahoo-{'0' * 32}/frames"
        assert api.post(other, json={"writeKey": "x", "lines": []}).status_code == 404
        espn_id = f"/api/v1/yahoo/feeds/espn-{'0' * 32}/frames"
        assert api.post(espn_id, json={"writeKey": "x", "lines": []}).status_code == 422


def test_the_goodbye_needs_the_feeds_key_and_marks_the_board_stale(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    with yahoo_api() as api:
        started = start(api)
        url = f"{FEEDS}/{started['feedId']}/goodbye"
        assert api.post(url, json={"writeKey": "nope"}).status_code == 403
        assert api.post(url, json={"writeKey": started["writeKey"]}).status_code == 204
        missing = f"{FEEDS}/yahoo-{'1' * 32}/goodbye"
        assert api.post(missing, json={"writeKey": "x"}).status_code == 404


def test_a_batch_of_too_many_lines_is_refused_and_a_fast_feed_is_slowed(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    with yahoo_api() as api:
        started = start(api)
        url = f"{FEEDS}/{started['feedId']}/frames"
        key = started["writeKey"]
        # The clock stands still, so a slow machine can't win back the allowance between
        # two batches.
        api.app.state.yahoo_feeds._monotonic = lambda: 1000.0  # type: ignore[attr-defined]
        assert api.post(url, json={"writeKey": key, "lines": ["C|1"] * 501}).status_code == 422
        seen = {api.post(url, json={"writeKey": key, "lines": []}).status_code for _ in range(60)}
        assert seen == {200, 429}
        slowed = api.post(url, json={"writeKey": key, "lines": []})
        assert slowed.status_code == 429
        assert int(slowed.headers["Retry-After"]) >= 1


def test_the_board_follows_an_undo_and_a_reset(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    with yahoo_api() as api:
        started = start(api)
        feed_id, key = started["feedId"], started["writeKey"]

        def push(*lines: str) -> None:
            api.post(f"{FEEDS}/{feed_id}/frames", json={"writeKey": key, "lines": list(lines)})

        def picks() -> list[int]:
            body = api.get(f"{FEEDS}/{feed_id}/live").json()
            return [p["pickNo"] for p in body["snapshot"]["picks"]]

        push(order_line(OWNERS), pick_line(1, 40001, 7), pick_line(2, 40002, 3))
        until(picks, lambda got: got == [1, 2])
        push("u|2|3|40002")
        until(picks, lambda got: got == [1])
        push("r")
        until(picks, lambda got: got == [])


def test_a_feed_that_ended_is_gone(fake_sleeper: FakeSleeperAPI) -> None:
    with yahoo_api() as api:
        started = start(api)
        api.app.state.yahoo_feeds.end(started["feedId"])  # type: ignore[attr-defined]
        url = f"{FEEDS}/{started['feedId']}/frames"
        assert api.post(url, json={"writeKey": started["writeKey"], "lines": []}).status_code == 404


def test_the_channel_follows_a_feed(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    with yahoo_api() as api:
        started = start(api)
        feed_id, key = started["feedId"], started["writeKey"]
        with api.websocket_connect(f"{FEEDS}/{feed_id}/channel") as socket:
            socket.send_json({})
            first = socket.receive_json()
            assert first["type"] == "live"
            lines = [order_line(OWNERS), pick_line(1, 40001, 7)]
            api.post(f"{FEEDS}/{feed_id}/frames", json={"writeKey": key, "lines": lines})
            message = until(socket.receive_json, lambda m: len(m["snapshot"]["picks"]) == 1)
            assert message["snapshot"]["picks"][0]["platform"] == "yahoo"


def test_an_unknown_feed_on_the_channel_is_a_4404(fake_sleeper: FakeSleeperAPI) -> None:
    with (
        yahoo_api() as api,
        api.websocket_connect(f"{FEEDS}/yahoo-{'0' * 32}/channel") as socket,
    ):
        socket.send_json({})
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 4404


def test_the_presence_route_says_who_picks_for_a_team(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    with yahoo_api() as api:
        positions = {team: place for place, team in enumerate(ORDER, start=1)}
        started = start(api, draft_positions=positions)
        url = f"{FEEDS}/{started['feedId']}/presence"
        said = api.put(url, params={"slot": 3}, json={"presence": "autopick"})
        assert said.status_code == 200, said.text
        assert api.put(f"{FEEDS}/yahoo-{'0' * 32}/presence", params={"slot": 3},
                       json={"presence": "autopick"}).status_code == 404  # fmt: skip


def test_openapi_lists_the_yahoo_routes(fake_sleeper: FakeSleeperAPI) -> None:
    with yahoo_api() as api:
        paths = json.loads(api.get("/openapi.json").text)["paths"]
    for route in ("", "/{feed_id}/frames", "/{feed_id}/goodbye", "/{feed_id}/live", "/mine"):
        assert f"{FEEDS}{route}" in paths, route


def test_every_route_needs_the_api_token(fake_sleeper: FakeSleeperAPI) -> None:
    with yahoo_api(api_token="t" * 40) as api:
        assert api.post(FEEDS, json=start_body()).status_code == 401
        assert api.get(f"{FEEDS}/mine").status_code == 401
        assert api.get(f"{FEEDS}/yahoo-{'0' * 32}/live").status_code == 401


# ---------------------------------------------------------------------- accounts


def test_a_yahoo_feed_is_one_of_the_accounts_live_drafts(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        keys = [store.create(name)[1] for name in ("a", "b")]
    first, second = ({"Authorization": f"Bearer {key}"} for key in keys)
    with yahoo_api(accounts_db=path, live_drafts_per_account=2) as api:
        started = api.post(FEEDS, json=start_body(), headers=first)
        assert started.status_code == 201
        feed_id = started.json()["feedId"]
        # A second feed is past this account's allowance, and its place is given back.
        more = {**start_body(), "leagueId": "515151"}
        assert api.post(FEEDS, json=more, headers=first).status_code == 201
        refused = api.post(FEEDS, json={**start_body(), "leagueId": "777"}, headers=first)
        assert refused.status_code == 429
        assert len(api.app.state.yahoo_feeds) == 2  # type: ignore[attr-defined]
        other = api.post(FEEDS, json=start_body(), headers=second)
        assert other.status_code == 201, other.text
        # Someone else's feed is not theirs to watch: the answer for an id never used.
        never = api.get(f"{FEEDS}/yahoo-{'0' * 32}/live", headers=second)
        theirs = api.get(f"{FEEDS}/{feed_id}/live", headers=second)
        assert theirs.status_code == never.status_code == 404
        assert theirs.json() == never.json()
        assert api.post(FEEDS, json=start_body()).status_code == 401


def test_a_device_finds_its_accounts_open_drafts_and_no_one_elses(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        keys = [store.create(name)[1] for name in ("a", "b")]
    first, second = ({"Authorization": f"Bearer {key}"} for key in keys)
    positions = {team: place for place, team in enumerate(ORDER, start=1)}
    with yahoo_api(accounts_db=path) as api:
        body = {**start_body(draft_positions=positions), "teamId": 11}
        started = api.post(FEEDS, json=body, headers=first).json()
        mine = api.get(f"{FEEDS}/mine", headers=first)
        assert mine.headers["Cache-Control"] == "no-store"
        (feed,) = mine.json()["feeds"]
        assert feed["feedId"] == started["feedId"]
        assert (feed["teams"], feed["slot"], feed["picks"]) == (12, 3, 0)
        assert api.get(f"{FEEDS}/mine", headers=second).json() == {"feeds": []}


def test_a_reload_of_the_draft_room_replaces_the_feed(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        _, key = store.create("a")
    headers = {"Authorization": f"Bearer {key}"}
    with yahoo_api(accounts_db=path, live_drafts_per_account=3) as api:
        ids = [
            api.post(FEEDS, json=start_body(), headers=headers).json()["feedId"] for _ in range(4)
        ]
        assert len(api.app.state.yahoo_feeds) == 1  # type: ignore[attr-defined]
        old = {"writeKey": "x" * 64, "lines": []}
        assert api.post(f"{FEEDS}/{ids[0]}/frames", json=old, headers=headers).status_code == 404
        assert api.get(f"{FEEDS}/{ids[-1]}/live", headers=headers).status_code == 200


def test_deleting_the_account_ends_its_yahoo_feeds(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        _, key = store.create("a")
    headers = {"Authorization": f"Bearer {key}"}
    with yahoo_api(accounts_db=path) as api:
        assert api.post(FEEDS, json=start_body(), headers=headers).status_code == 201
        assert len(api.app.state.yahoo_feeds) == 1  # type: ignore[attr-defined]
        holders = api.app.state.account_data  # type: ignore[attr-defined]
        assert "yahoo-live-drafts" in holders.names
        (account,) = [
            store_id
            for store_id in range(1, 5)
            if holders.counts(store_id).get("yahoo-live-drafts")
        ]
        holders.forget(account)
        assert len(api.app.state.yahoo_feeds) == 0  # type: ignore[attr-defined]


def test_espn_and_yahoo_feeds_do_not_see_each_other(fake_sleeper: FakeSleeperAPI) -> None:
    from tests.unit.test_api_espn import FEEDS as ESPN_FEEDS
    from tests.unit.test_api_espn import start as start_espn

    with yahoo_api() as api:
        espn = start_espn(api)
        yahoo = start(api)
        assert api.get(f"{ESPN_FEEDS}/{yahoo['feedId']}/live").status_code == 422
        assert api.get(f"{FEEDS}/{espn['feedId']}/live").status_code == 422
        assert len(api.app.state.espn_feeds) == 1  # type: ignore[attr-defined]
        assert len(api.app.state.yahoo_feeds) == 1  # type: ignore[attr-defined]


def test_a_yahoo_room_and_an_espn_room_make_the_same_board(fake_sleeper: FakeSleeperAPI) -> None:
    """Same players picked in the same order: the board the engine builds is the same,
    whichever platform's frames carried it."""
    from tests.unit.test_api_espn import FEEDS as ESPN_FEEDS
    from tests.unit.test_api_espn import owner_line
    from tests.unit.test_api_espn import start as start_espn

    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()

    def shape(live: dict[str, Any]) -> list[tuple[Any, ...]]:
        return [
            (p["pickNo"], p["round"], p["player"]["playerKey"]) for p in live["snapshot"]["picks"]
        ]

    with yahoo_api() as api:
        espn = start_espn(api)
        lines = [
            "STATE 1",
            owner_line(espn["context"], 1, 4429795),
            owner_line(espn["context"], 2, -16008),
        ]
        api.post(
            f"{ESPN_FEEDS}/{espn['feedId']}/frames",
            json={"writeKey": espn["writeKey"], "lines": lines},
        )
        yahoo = start(api)
        yahoo_lines = [order_line(OWNERS), pick_line(1, 40001, 7), pick_line(2, 40011, 3)]
        api.post(
            f"{FEEDS}/{yahoo['feedId']}/frames",
            json={"writeKey": yahoo["writeKey"], "lines": yahoo_lines},
        )
        espn_live = until(
            lambda: api.get(f"{ESPN_FEEDS}/{espn['feedId']}/live").json(),
            lambda body: len(body["snapshot"]["picks"]) == 2,
        )
        yahoo_live = until(
            lambda: api.get(f"{FEEDS}/{yahoo['feedId']}/live").json(),
            lambda body: len(body["snapshot"]["picks"]) == 2,
        )
        assert shape(yahoo_live) == shape(espn_live)


def test_a_watched_yahoo_draft_is_a_draft_under_way(fake_sleeper: FakeSleeperAPI) -> None:
    """What waits for a quiet server (a deploy, model uploads, rewinds) must wait."""
    from ontheclock.api import rewind

    fake_sleeper.responses["/players/nfl"] = sleeper_players_payload()
    with yahoo_api() as api:
        started = start(api)
        assert api.get("/healthz").json()["liveDrafts"] == 0
        with api.websocket_connect(f"{FEEDS}/{started['feedId']}/channel") as socket:
            socket.send_json({})
            socket.receive_json()
            lines = [order_line(OWNERS), pick_line(1, 40001, 7)]
            body = {"writeKey": started["writeKey"], "lines": lines}
            api.post(f"{FEEDS}/{started['feedId']}/frames", json=body)
            until(socket.receive_json, lambda m: len(m["snapshot"]["picks"]) == 1)
            assert api.get("/healthz").json()["liveDrafts"] == 1
            assert rewind.drafts_under_way(api.app) == 1  # type: ignore[arg-type]


def test_only_the_account_that_started_a_feed_may_say_who_picks_for_a_team(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        owner_key, other_key = (store.create(name)[1] for name in ("owner", "other"))
    owner = {"Authorization": f"Bearer {owner_key}"}
    other = {"Authorization": f"Bearer {other_key}"}
    with yahoo_api(accounts_db=path) as api:
        positions = {team: place for place, team in enumerate(ORDER, start=1)}
        body = start_body(draft_positions=positions)
        started = api.post(FEEDS, json=body, headers=owner).json()
        url = f"{FEEDS}/{started['feedId']}/presence?slot=3"
        assert api.put(url, json={"presence": "autopick"}, headers=other).status_code == 404
        assert api.put(url, json={"presence": "autopick"}, headers=owner).status_code == 200


def test_a_finished_draft_is_not_one_of_the_accounts_open_drafts(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        key = store.create("a")[1]
    headers = {"Authorization": f"Bearer {key}"}
    with yahoo_api(accounts_db=path) as api:
        body = {**start_body(team_ids=[1, 2]), "teamId": 1}
        started = api.post(FEEDS, json=body, headers=headers).json()
        assert len(api.get(f"{FEEDS}/mine", headers=headers).json()["feeds"]) == 1
        lines = [order_line([1, 2]), pick_line(1, 40001, 1), pick_line(2, 40002, 2)]
        pushed = api.post(
            f"{FEEDS}/{started['feedId']}/frames",
            json={"writeKey": started["writeKey"], "lines": lines},
            headers=headers,
        )
        assert pushed.json()["complete"] is True
        assert api.get(f"{FEEDS}/mine", headers=headers).json() == {"feeds": []}


class Ticking:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_a_push_keeps_the_feed_counted_as_one_of_the_accounts_drafts(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        key = store.create("a")[1]
    headers = {"Authorization": f"Bearer {key}"}
    with yahoo_api(accounts_db=path, live_drafts_per_account=1) as api:
        clock = Ticking()
        allowance = api.app.state.draft_allowance  # type: ignore[attr-defined]
        allowance._monotonic = clock
        started = api.post(FEEDS, json=start_body(), headers=headers).json()
        near_end = allowance.idle_seconds - 1
        push = {"writeKey": started["writeKey"], "lines": []}
        url = f"{FEEDS}/{started['feedId']}/frames"
        for _ in range(2):  # twice the idle time in all, but the room kept talking
            clock.now += near_end
            assert api.post(url, json=push, headers=headers).status_code == 200
        other = {**start_body(), "leagueId": "4242"}
        assert api.post(FEEDS, json=other, headers=headers).status_code == 429


def test_a_feed_the_hub_will_not_follow_gives_its_place_back(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    from ontheclock.adapters.errors import NotFoundError

    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        key = store.create("a")[1]
    headers = {"Authorization": f"Bearer {key}"}
    with yahoo_api(accounts_db=path, live_drafts_per_account=1) as api:
        hub = api.app.state.yahoo_hub  # type: ignore[attr-defined]
        real = hub.open

        async def refuse(_draft_id: str) -> None:
            raise NotFoundError("no")

        hub.open = refuse
        assert api.post(FEEDS, json=start_body(), headers=headers).status_code >= 400
        assert len(api.app.state.yahoo_feeds) == 0  # type: ignore[attr-defined]
        hub.open = real
        assert api.post(FEEDS, json=start_body(), headers=headers).status_code == 201


def test_a_yahoo_feed_started_without_sleepers_list_is_one_the_matcher_waits_on(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.broken["/players/nfl"] = 500
    with yahoo_api(sleeper_retry_backoff_seconds=0) as api:
        started = start(api)
        waiting = api.app.state.espn_matcher._feeds.without_player_list()  # type: ignore[attr-defined]
        assert [feed.feed_id for feed in waiting] == [started["feedId"]]
