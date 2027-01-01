"""Owned and started percent: parsing, one shared read, and both sites' answers (#2004)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock import outside, outside_ask
from ontheclock.adapters.errors import NotFoundError, PlatformUnavailableError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.client import DEFAULT_WEEKLY_PROJECTIONS_URL
from ontheclock.api import ownership as api_ownership
from ontheclock.api import swap
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.outside import Outside, listening
from ontheclock.waivers.ownership import (
    KEEP,
    MOST_PLAYERS,
    RETRY,
    STALE,
    Ownership,
    Share,
    parse_shares,
)
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import ROUTE, install
from tests.unit import test_api_swap_espn as espn

LIST = {"9": {"owned": 94.5, "started": 76.4}, "KC": {"owned": 0.4}}


def test_the_list_is_read_by_player() -> None:
    assert parse_shares(LIST) == {"9": Share(94.5, 76.4), "KC": Share(0.4, None)}


@pytest.mark.parametrize(
    "raw",
    [None, [], "x", {}, {"9": None}, {"9": {"started": 3}}, {"9": {"owned": "94"}},
     {"9": {"owned": True}}, {"9": {"owned": 0}}, {"9": {"owned": 101}},
     {"9": {"owned": float("nan")}}, {"": {"owned": 5}}],
)  # fmt: skip
def test_what_isnt_a_share_is_left_out(raw: object) -> None:
    assert parse_shares(raw) == {}


def test_a_huge_answer_is_refused() -> None:
    with pytest.raises(ValueError, match="ownership"):
        parse_shares({str(n): {"owned": 1} for n in range(MOST_PLAYERS + 1)})


class Feed:
    def __init__(self) -> None:
        self.now = datetime(2027, 10, 5, tzinfo=UTC)
        self.answer: Any = LIST
        self.asked: list[tuple[str, int]] = []

    async def read(self, season: str, week: int) -> Any:
        self.asked.append((season, week))
        await asyncio.sleep(0)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def held(self) -> Ownership:
        return Ownership(self.read, lambda: self.now)


def test_one_read_for_many_askers_until_it_is_old() -> None:
    feed = Feed()
    held = feed.held()

    async def go() -> None:
        both = await asyncio.gather(held.week("2027", 5), held.week("2027", 5))
        assert set(both[0]) == set(both[1]) == {"9", "KC"}
        feed.now += KEEP - timedelta(seconds=1)
        await held.week("2027", 5)
        assert len(feed.asked) == 1
        feed.now += timedelta(seconds=2)
        await held.week("2027", 5)
        assert len(feed.asked) == 2

    asyncio.run(go())


@pytest.mark.parametrize(
    "failure", [PlatformUnavailableError("down"), NotFoundError("none"), RuntimeError("odd"), {}]
)
def test_a_failed_read_uses_the_last_good_one_then_nothing(failure: Any) -> None:
    feed = Feed()
    held = feed.held()

    async def go() -> None:
        await held.week("2027", 5)
        feed.answer = failure
        feed.now += KEEP
        assert "9" in await held.week("2027", 5)
        asked = len(feed.asked)
        await held.week("2027", 5)
        assert len(feed.asked) == asked  # not asked again at once
        feed.now += RETRY
        await held.week("2027", 5)
        assert len(feed.asked) == asked + 1
        feed.now += STALE
        assert await held.week("2027", 5) == {}

    asyncio.run(go())


def test_a_week_with_no_list_is_empty() -> None:
    feed = Feed()
    feed.answer = NotFoundError("null")
    assert asyncio.run(feed.held().week("2027", 17)) == {}


def test_only_a_few_weeks_are_held() -> None:
    feed = Feed()
    held = feed.held()

    async def go() -> None:
        for week in range(1, 10):
            await held.week("2027", week)

    asyncio.run(go())
    assert len(held._kept) == 4


def test_the_client_asks_the_research_list() -> None:
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(f"{request.url.host}{request.url.path}")
        return httpx.Response(200, json=LIST)

    async def go() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
            client = SleeperClient(http=http)
            assert await client.get_raw_ownership("2027", 5) == LIST
            for season, week in (("27", 5), ("2027", 0), ("2027", 19)):
                with pytest.raises(ValueError, match="not a"):
                    await client.get_raw_ownership(season, week)

    asyncio.run(go())
    assert asked == ["api.sleeper.app/players/nfl/research/regular/2027/5"]


class Service:
    def __init__(self, state: tuple[str, int] | None) -> None:
        self.state = state

    async def nfl_week(self) -> tuple[str, int] | None:
        if self.state == ("down", 0):
            raise PlatformUnavailableError("down")
        return self.state


class App:
    def __init__(self, lists: dict[int, Any]) -> None:
        async def feed(season: str, week: int) -> Any:
            return lists.get(week, {})

        self.state = type("State", (), {"ownership": Ownership(feed)})()


def owned(
    state: tuple[str, int] | None, lists: dict[int, Any], *, change: bool = True
) -> dict[str, api_ownership.Owned]:
    found = api_ownership.owned_now(
        App(lists),  # type: ignore[arg-type]
        Service(state),  # type: ignore[arg-type]
        ["9", "KC", "nobody"],
        change=change,
    )
    return dict(asyncio.run(found))


def test_whole_percents_and_the_change_since_the_week_before() -> None:
    found = owned(("2027", 5), {5: LIST, 4: {"9": {"owned": 82.2}}})
    assert found == {
        "9": api_ownership.Owned(94, 76, 12),
        "KC": api_ownership.Owned(0, None, None),
    }
    assert owned(("2027", 1), {1: LIST})["9"].change is None
    assert owned(("2027", 5), {5: LIST}, change=False)["9"].change is None


@pytest.mark.parametrize("state", [None, ("down", 0), ("2027", 19)])
def test_nothing_without_a_week(state: tuple[str, int] | None) -> None:
    assert owned(state, {5: LIST}) == {}


# ------------------------------------------------------------------- the two sites' answers

USER = {"user": "me_user"}
SHARES = {"fa": {"owned": 41.6, "started": 12.0}, "fb": {"owned": 0.4}}


def _research(fake: FakeSleeperAPI, lists: dict[int, Any]) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        week = int(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, json=lists.get(week, {}))

    fake.router.get(url__startswith=f"{DEFAULT_WEEKLY_PROJECTIONS_URL}/players/").mock(
        side_effect=answer
    )


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def _get(api: TestClient, path: str, **query: str) -> Any:
    response = api.get(path, params=query)
    assert response.status_code == 200, response.text
    return response.json()


def test_sleeper_rows_and_the_player_view_carry_it(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper)
    _research(fake_sleeper, {11: SHARES, 10: {"fa": {"owned": 30}}})
    with _api() as api:
        free = _get(api, f"{ROUTE}/free", **USER)["players"]
        view = _get(api, f"{ROUTE}/players/fa", **USER)
        unlisted = _get(api, f"{ROUTE}/players/s1", **USER)
    rows = {row["player"]["playerId"]: row for row in free}
    assert (rows["fa"]["owned"], rows["fa"]["started"]) == (42, 12)
    assert rows["fb"]["owned"] == 0
    assert "started" not in rows["fb"]
    assert "owned" not in rows["s1"]
    assert (view["owned"], view["started"], view["ownedChange"]) == (42, 12, 12)
    assert not {"owned", "started", "ownedChange"} & set(unlisted)


def test_a_feed_that_is_gone_leaves_the_answers_whole(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper)
    fake_sleeper.router.get(url__startswith=f"{DEFAULT_WEEKLY_PROJECTIONS_URL}/players/").mock(
        return_value=httpx.Response(404)
    )
    with _api() as api:
        free = _get(api, f"{ROUTE}/free", **USER)["players"]
        view = _get(api, f"{ROUTE}/players/fa", **USER)
    assert free
    assert all("owned" not in row for row in free)
    assert "owned" not in view


def test_an_espn_leagues_players_are_matched_to_sleepers(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def keys(request: object, player: Any) -> str | None:
        return "fa" if player.full_name == "Fay Free" else None

    monkeypatch.setattr(swap, "sleeper_key", keys)
    with _api() as api:
        espn._send(api)
        state = {"season": "2026", "season_type": "regular", "week": 11}
        fake_sleeper.responses["/state/nfl"] = state
        _research(fake_sleeper, {11: SHARES})
        rows = _get(api, f"/api/v1/espn/leagues/{espn.LEAGUE}/free")["players"]
    found = {row["player"]["name"]: row.get("owned") for row in rows}
    assert found.pop("Fay Free") == 42
    assert set(found.values()) == {None}


@pytest.mark.parametrize(("players", "state"), [(300, "ok"), (0, "failed")])
def test_the_servers_own_look_asks_for_the_list_in_season(players: int, state: str) -> None:
    keeper = Outside(None, lambda: datetime(2027, 10, 5, tzinfo=UTC))

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/state/nfl"):
            return httpx.Response(200, json={"season": "2027", "season_type": "regular", "week": 5})
        if "research" in request.url.path:
            return httpx.Response(200, json=held)
        return httpx.Response(200, json=[{"player_id": "1", "stats": {"pts_ppr": 1}}] * 300)

    async def look() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
            with listening(keeper):
                await outside_ask.ask(SleeperClient(http=http), datetime(2027, 10, 5, tzinfo=UTC))

    held: dict[str, Any] = {str(n): {"owned": 1} for n in range(players)}
    asyncio.run(look())
    assert keeper.shown()[outside.OWNED]["state"] == state
    assert keeper.shown()[outside.NUMBERS]["state"] == "ok"
