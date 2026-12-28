"""Whom everybody adds and drops (issue #2199). Made-up league and players."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from ontheclock.api import trending as trending_api
from ontheclock.domain.enums import Position
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.trending_page import (
    KEPT_SECONDS,
    TrendingLists,
    snap_change,
    teammate_away,
)
from tests.conftest import FakeSleeperAPI
from tests.unit.test_espn_sleeper_word import ROUTE, _raw
from tests.unit.test_espn_sleeper_word import _player as _espn_player
from tests.unit.test_trades_api import LEAGUE, _api, league

__all__ = ["league"]  # the Sleeper fixture, used by name

ADD = "/players/nfl/trending/add"
DROP = "/players/nfl/trending/drop"


def _player(
    pid: str, per_game: float, injury: str | None = None, position: Position = Position.RB
) -> LivePlayer:
    return LivePlayer(pid, f"P {pid}", position, "KC", injury, 0.0, per_game)


def test_the_man_above_him_being_out_is_the_fact() -> None:
    backup = _player("b", 4)
    players = {p.player_id: p for p in (backup, _player("s", 14, "Out"), _player("t", 9, "IR"))}
    assert teammate_away(backup, players) == "P s is out"
    # Not one behind him, one only Questionable, or one at another position.
    others = (_player("u", 2, "Out"), _player("v", 20, "Questionable"))
    receiver = _player("w", 20, "Out", Position.WR)
    assert teammate_away(backup, {p.player_id: p for p in (*others, receiver)}) is None


def test_snaps_are_said_only_when_they_moved_enough() -> None:
    def weeks(before: float, last: float) -> dict[int, dict[str, float]]:
        return {7: {"off_snp": before}, 8: {"off_snp": last}}

    assert snap_change(weeks(20, 26), 9) == "6 more snaps than the week before"
    assert snap_change(weeks(40, 31), 9) == "9 fewer snaps than the week before"
    assert snap_change(weeks(20, 24), 9) is None
    assert snap_change({8: {"off_snp": 30}}, 9) is None


def test_the_lists_are_kept_and_outlast_a_failed_read() -> None:
    now = [0.0]
    broken = [False]
    asked: list[str] = []

    class Client:
        async def get_raw_trending(self, kind: str, *, limit: int) -> Any:
            asked.append(kind)
            if broken[0]:
                raise TimeoutError
            return [{"player_id": "a", "count": 3}, {"player_id": "b", "count": 9}]

    async def run() -> None:
        lists = TrendingLists(lambda: now[0])
        client: Any = Client()
        first = await lists.read(client)
        assert first is not None
        assert [p for p, _ in first.added] == ["b", "a"]
        await lists.read(client)
        assert len(asked) == 2
        now[0], broken[0] = KEPT_SECONDS + 1, True
        assert await lists.read(client) == first
        assert await TrendingLists(lambda: now[0]).read(client) is None

    asyncio.run(run())


def _trending(fake: FakeSleeperAPI) -> None:
    fake.responses[ADD] = [
        {"player_id": "fa", "count": 500},
        {"player_id": "nobody we know", "count": 400},
        {"player_id": "r2", "count": 300},
    ]
    fake.responses[DROP] = [{"player_id": "w1", "count": 90}]


def test_the_page_lists_them_in_sleepers_order_with_names(league: FakeSleeperAPI) -> None:
    _trending(league)
    with _api() as api:
        body = api.get("/api/v1/trending").json()
    assert (body["hours"], body["week"]) == (24, 9)
    assert [(p["playerId"], p["count"]) for p in body["added"]] == [("fa", 500), ("r2", 300)]
    assert [p["name"] for p in body["dropped"]] == ["P w1"]


def test_a_league_says_who_is_free_in_it(league: FakeSleeperAPI) -> None:
    _trending(league)
    with _api() as api:
        body = api.get("/api/v1/trending/leagues", params={"sleeper": [LEAGUE, "404"]}).json()
    mine, gone = body["leagues"]
    # An id nobody can name is free too; the list itself leaves him out.
    assert (mine["known"], mine["free"]) == (True, ["fa", "nobody we know"])
    assert (gone["known"], gone["free"]) == (False, [])


def test_an_espn_league_not_sent_is_not_known(league: FakeSleeperAPI) -> None:
    _trending(league)
    with _api() as api:
        body = api.get("/api/v1/trending/leagues", params={"espn": "12345"}).json()
    assert [(one["platform"], one["known"]) for one in body["leagues"]] == [("espn", False)]


def test_an_espn_league_says_who_is_free_in_it(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    _trending(league)
    # ESPN's player 1 is on a team, its player 4 is not; both are trending.
    by_espn = {1: "r2", 4: "fa"}

    async def known(request: object, player: Any) -> str | None:
        return by_espn.get(player.id)

    monkeypatch.setattr(trending_api, "sleeper_key", known)
    raw = _raw(players=[_espn_player(n, 10.0) for n in (1, 2, 3, 4)])
    with _api() as api:
        assert api.post(f"{ROUTE}/waivers", content=json.dumps(raw)).status_code == 200
        body = api.get("/api/v1/trending/leagues", params={"espn": "11111111"}).json()
    (one,) = body["leagues"]
    assert (one["known"], one["free"], one["ids"]) == (True, ["fa"], {"r2": "1", "fa": "4"})


def test_every_league_asked_is_answered_up_to_ten_of_each_site(league: FakeSleeperAPI) -> None:
    _trending(league)
    ids = [str(n) for n in range(1, 9)]
    with _api() as api:
        body = api.get("/api/v1/trending/leagues", params={"sleeper": ids, "espn": ids}).json()
        too_many = [str(n) for n in range(11)]
        refused = api.get("/api/v1/trending/leagues", params={"sleeper": too_many})
    assert len(body["leagues"]) == 16
    assert refused.status_code == 422


def test_a_league_named_twice_is_read_once(league: FakeSleeperAPI) -> None:
    _trending(league)
    with _api() as api:
        body = api.get(
            "/api/v1/trending/leagues", params={"sleeper": [LEAGUE] * 10, "espn": ["7"] * 10}
        ).json()
    assert [one["leagueId"] for one in body["leagues"]] == [LEAGUE, "7"]
    read = [c for c in league.router.calls if c.request.url.path.endswith(f"{LEAGUE}/rosters")]
    assert len(read) == 1


def test_no_list_ever_read_is_a_503(league: FakeSleeperAPI) -> None:
    league.broken[ADD] = 500
    with _api() as api:
        assert api.get("/api/v1/trending").status_code == 503
