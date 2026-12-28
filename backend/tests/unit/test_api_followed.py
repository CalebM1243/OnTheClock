"""``followed`` on a (fake) live Sleeper league and on a league read on ESPN (issue #1980)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.alerts_push.loop import SleeperWaiverReader
from ontheclock.alerts_push.store import League
from ontheclock.api import swap as swap_api
from ontheclock.api.waivers import game_lines_of, get_waivers_of
from ontheclock.config import Settings
from ontheclock.followed import Followed
from ontheclock.main import create_app
from ontheclock.waivers.matchup import Slate
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import LEAGUE, MINE, ROUTE, install
from tests.unit import test_api_swap_espn as espn

USER = {"user": "me_user"}
ESPN = f"/api/v1/espn/leagues/{espn.LEAGUE}/followed"
FOLLOWED = f"{ROUTE}/followed"


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    install(fake_sleeper)
    return fake_sleeper


def _app(**settings: Any) -> TestClient:
    return TestClient(
        create_app(Settings(environment="test", api_requests_per_minute=100_000, **settings))
    )


@pytest.fixture
def api(league: FakeSleeperAPI) -> Iterator[TestClient]:
    del league
    with _app() as client:
        yield client


def _follow(api: TestClient, *ids: str, path: str = FOLLOWED, **query: str) -> None:
    for pid in ids:
        response = api.put(f"{path}/{pid}", params=query or USER)
        assert response.status_code == 204, response.text


def _list(api: TestClient, path: str = FOLLOWED, **query: str) -> dict[str, Any]:
    response = api.get(path, params=query or USER)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _ids(body: dict[str, Any]) -> list[str]:
    return [row["player"]["playerId"] for row in body["players"]]


def test_each_row_says_what_the_player_route_says(api: TestClient) -> None:
    _follow(api, "theirs", "fa")
    body = _list(api)
    assert _ids(body) == ["theirs", "fa"]
    theirs, free = body["players"]
    assert (theirs["status"], theirs["owner"], theirs["listed"]) == ("taken", "The Rivals", True)
    assert (free["status"], free["owner"]) == ("free", None)
    for row in body["players"]:
        one = api.get(f"{ROUTE}/player", params={**USER, "name": row["player"]["playerId"]}).json()
        assert row["player"] == one["player"]
        assert row["addable"] == one["addable"]
        assert row["thisWeek"] == one["weeks"][0]["points"]
        assert row["ahead"] == pytest.approx(sum(w["points"] for w in one["weeks"]), abs=0.2)
        assert body["weeks"] == len(one["weeks"])
        assert body["week"] == one["week"]


def test_unfollowing_removes_him_and_an_empty_list_reads_no_league(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _follow(api, "fa")
    assert api.delete(f"{FOLLOWED}/fa").status_code == 204
    assert api.delete(f"{FOLLOWED}/fa").status_code == 204  # again is fine

    async def unwanted(*_: Any, **__: Any) -> Any:
        raise AssertionError("the league was read")

    monkeypatch.setattr(swap_api, "_sleeper", unwanted)
    assert _list(api) == {"week": None, "weeks": None, "players": [], "projectionsAt": None}


def test_one_context_is_read_for_thirty_players(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = api.app.state.followed  # type: ignore[attr-defined]
    _follow(api, "fa", "theirs")
    for n in range(28):
        store.add("testclient", "sleeper", LEAGUE, Followed(f"x{n}", f"Gone {n}", "RB", None))
    read = swap_api._sleeper
    calls: list[int] = []

    async def counted(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return await read(*args, **kwargs)

    monkeypatch.setattr(swap_api, "_sleeper", counted)
    body = _list(api)
    assert len(body["players"]) == 30
    assert len(calls) == 1
    response = api.put(f"{FOLLOWED}/fb", params=USER)
    assert response.status_code == 409
    assert "at most 30 players" in response.json()["detail"]


def test_a_player_no_longer_listed_keeps_his_name_and_can_be_removed(api: TestClient) -> None:
    _follow(api, "fa")
    store = api.app.state.followed  # type: ignore[attr-defined]
    store.add("testclient", "sleeper", LEAGUE, Followed("gone", "Old Name", "WR", "KC"))
    row = _list(api)["players"][1]
    assert row["listed"] is False
    assert row["player"]["name"] == "Old Name"
    assert (row["status"], row["thisWeek"], row["ahead"]) == (None, None, None)
    assert api.delete(f"{FOLLOWED}/gone").status_code == 204
    assert _ids(_list(api)) == ["fa"]


def test_one_who_joins_your_team_leaves_the_list_for_good(api: TestClient) -> None:
    _follow(api, "fa", MINE[0])
    assert _ids(_list(api)) == ["fa"]
    store = api.app.state.followed  # type: ignore[attr-defined]
    assert [f.player_id for f in store.all("testclient", "sleeper", LEAGUE)] == ["fa"]


def test_a_player_the_league_does_not_list_is_refused(api: TestClient) -> None:
    assert api.put(f"{FOLLOWED}/nobody", params=USER).status_code == 404


def test_an_espn_league(api: TestClient) -> None:
    espn._send(api)
    _follow(api, "9", "8", path=ESPN, user="")
    body = _list(api, ESPN, user="")
    assert [(row["player"]["playerId"], row["status"]) for row in body["players"]] == [
        ("9", "free"),
        ("8", "taken"),
    ]
    assert body["players"][1]["owner"] == "The Rivals"
    one = api.get(espn.PLAYER, params={"name": "9"}).json()
    assert body["players"][0]["thisWeek"] == one["weeks"][0]["points"]
    assert api.delete(f"{ESPN}/9").status_code == 204
    assert _ids(_list(api, ESPN, user="")) == ["8"]


def test_a_player_on_waivers_says_when_claims_run(api: TestClient) -> None:
    runs = int((time.time() + 86_400 * 2) * 1000)
    players = [espn._player(i) for i in espn.NAMES if i != 9]
    players.append(espn._player(9, status="WAIVERS", waiverProcessDate=runs))
    espn._send(api, players=players)
    _follow(api, "9", "10", path=ESPN, user="")
    claimed, other = _list(api, ESPN, user="")["players"]
    assert claimed["addable"] == "claim"
    assert datetime.fromisoformat(claimed["claimRuns"]).timestamp() == pytest.approx(runs / 1000)
    assert "claimRuns" not in other


def test_an_espn_league_never_read_is_not_found(api: TestClient) -> None:
    assert api.get(ESPN).status_code == 404


def test_signed_out_is_refused_and_each_account_sees_its_own(
    league: FakeSleeperAPI, tmp_path: Path
) -> None:
    del league
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts) as store:
        jake, sam = (
            {"Authorization": f"Bearer {store.create(name)[1]}"} for name in ("jake", "sam")
        )
    with _app(accounts_db=accounts) as api:
        for root in (FOLLOWED, ESPN):
            assert api.get(root, params=USER).status_code == 401
            assert api.put(f"{root}/fa", params=USER).status_code == 401
            assert api.delete(f"{root}/fa").status_code == 401
        assert api.put(f"{FOLLOWED}/fa", params=USER, headers=jake).status_code == 204
        assert api.get(FOLLOWED, params=USER, headers=sam).json()["players"] == []
        assert api.delete(f"{FOLLOWED}/fa", headers=sam).status_code == 204
        assert len(api.get(FOLLOWED, params=USER, headers=jake).json()["players"]) == 1


def test_only_one_followed_while_on_a_team_still_needs_telling(api: TestClient) -> None:
    """The evening messages say when a followed player comes free (issue #1987): one who
    was free as he was followed needs no telling."""
    _follow(api, "theirs", "fa")
    app: Any = api.app
    [account] = [row[0] for row in app.state.followed._db.execute("SELECT account FROM followed")][
        :1
    ]
    rows = app.state.followed.watched(account, "sleeper", LEAGUE)
    assert [(player.player_id, told) for player, told in rows] == [("theirs", False), ("fa", True)]


def test_the_sleeper_reads_pool_says_who_has_whom(api: TestClient) -> None:
    app: Any = api.app
    reader = SleeperWaiverReader(get_waivers_of(app), game_lines_of(app))
    slate = Slate(2026, 11, {})
    read = asyncio.run(reader(1, League("sleeper", LEAGUE, "me_user"), slate))
    assert read.pool is not None, read
    pool = asyncio.run(read.pool(["fa", "theirs", "r1"]))
    assert {"theirs", "r1"} <= pool.taken
    assert "fa" not in pool.taken
