"""League calculations take turns (:mod:`ontheclock.api.turns`)."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from types import SimpleNamespace
from typing import Annotated, Any

import httpx
import pytest
from fastapi import Header, HTTPException, Request
from fastapi.testclient import TestClient

from ontheclock.api import trades as trades_api
from ontheclock.api import waivers as waivers_api
from ontheclock.api.security import Caller, require_token
from ontheclock.api.turns import (
    MAX_PAGES,
    PAGES_AT_ONCE,
    Places,
    TooManyWaiting,
    Turns,
    places_of,
    turns_of,
)
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.waivers.elimination import league_advice
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.service import LeagueNotReadyError
from tests.unit.test_espn_injury_news import KICKER, SNAPSHOT, League, league  # noqa: F401
from tests.unit.test_espn_numbers import BEFORE, snapshot

WAIT = 10.0


class Work:
    """Blocks on its thread until let go, and records who runs."""

    def __init__(self) -> None:
        self.go = threading.Event()
        self.running: list[str] = []
        self.most = 0
        self.started: list[str] = []

    def __call__(self, name: str) -> str:
        self.started.append(name)
        self.running.append(name)
        self.most = max(self.most, len(self.running))
        assert self.go.wait(WAIT)
        self.running.remove(name)
        return name


async def until(true: Callable[[], bool]) -> None:
    async with asyncio.timeout(WAIT):
        while not true():  # noqa: ASYNC110 (the flag is set on a thread)
            await asyncio.sleep(0.005)


async def test_one_account_runs_one_at_a_time_and_leaves_room_for_others() -> None:
    turns, work = Turns(at_once=2), Work()
    mine = [asyncio.create_task(turns.run("a", work, f"a{i}")) for i in range(4)]
    await until(lambda: work.started == ["a0"])
    other = asyncio.create_task(turns.run("b", work, "b0"))
    await until(lambda: work.started == ["a0", "b0"])
    third = asyncio.create_task(turns.run("c", work, "c0"))
    await asyncio.sleep(0.05)
    assert work.started == ["a0", "b0"]  # the server's two are taken
    work.go.set()
    assert await asyncio.gather(*mine, other, third) == ["a0", "a1", "a2", "a3", "b0", "c0"]
    assert work.most <= 2


async def test_the_server_runs_two_at_a_time() -> None:
    turns, work = Turns(), Work()
    asks = [asyncio.create_task(turns.run(name, work, name)) for name in "abcd"]
    await until(lambda: len(work.started) == 2)
    await asyncio.sleep(0.05)
    assert len(work.started) == 2
    work.go.set()
    await asyncio.gather(*asks)


def test_uploads_take_turns_and_a_kept_league_is_still_shown(
    league: League,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Through the real routes: one upload runs, five wait, the seventh is refused."""
    before = league.post()
    go, started = threading.Event(), []

    def slow(*args: Any, **kwargs: Any) -> Any:
        started.append(args)
        assert go.wait(WAIT)
        return league_advice(*args, **kwargs)

    monkeypatch.setattr(waivers_api, "league_advice", slow)

    def upload(number: int) -> int:
        url = f"/api/v1/espn/leagues/{number}/waivers"
        return league.client.post(url, json=SNAPSHOT).status_code

    with ThreadPoolExecutor(8) as pool:
        asks = [pool.submit(upload, n) for n in range(1, 8)]
        try:
            # The refused one is the only one that can end while the work is held.
            first, _ = wait(asks, timeout=WAIT, return_when=FIRST_COMPLETED)
            assert [ask.result() for ask in first] == [429]
            league.sleeper.says(KICKER, "Out")  # news that would work the league out again
            shown = pool.submit(league.get).result(timeout=WAIT / 2)
            assert shown["starters"] == before["starters"]
            assert len(started) == 1
        finally:
            go.set()
        assert sorted(ask.result(timeout=WAIT) for ask in asks) == [200] * 6 + [429]
    assert str(KICKER) not in league.get()["starters"]  # worked out on a later ask


async def test_an_account_with_too_many_waiting_is_told_to_come_back() -> None:
    turns, work = Turns(per_account=2), Work()
    held = [asyncio.create_task(turns.run("a", work, str(i))) for i in range(2)]
    await until(lambda: work.started == ["0"])
    with pytest.raises(HTTPException) as refused:
        await turns.run("a", work, "2")
    assert refused.value.status_code == 429
    assert refused.value.headers == {"Retry-After": "30"}
    work.go.set()
    await asyncio.gather(*held)
    assert await turns.run("a", work, "3") == "3"


async def test_a_request_given_up_on_keeps_its_turn_until_its_thread_ends() -> None:
    turns, work = Turns(at_once=1), Work()
    gone = asyncio.create_task(turns.run("a", work, "gone"))
    await until(lambda: work.started == ["gone"])
    gone.cancel()
    with pytest.raises(asyncio.CancelledError):
        await gone
    following = asyncio.create_task(turns.run("b", work, "next"))
    await asyncio.sleep(0.05)
    assert work.started == ["gone"]
    work.go.set()
    assert await following == "next"
    assert work.most == 1


async def test_a_failure_reaches_the_caller_and_frees_the_turn() -> None:
    turns = Turns(at_once=1, per_account=1)

    def fail() -> None:
        raise ValueError("no")

    for _ in range(3):
        with pytest.raises(ValueError, match="no"):
            await turns.run("a", fail)


async def test_a_restored_league_waits_for_its_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    """A read worked out again after a restart goes through the same turns."""
    ran: list[str] = []

    async def run(self: Turns, caller: str, work: Any, *args: Any, **kwargs: Any) -> Any:
        ran.append(caller)
        return work(*args, **kwargs)

    async def no_byes(season: int) -> None:
        return None

    async def no_week(season: int, week: int) -> None:
        return None

    monkeypatch.setattr(Turns, "run", run)
    lines = SimpleNamespace(byes=no_byes, week=no_week)
    state = SimpleNamespace(game_lines=lines, settings=Settings(environment="test"))
    app: Any = SimpleNamespace(state=state)
    payload = EspnWaiverSnapshot.model_validate(snapshot()).model_dump_json(by_alias=True).encode()
    copy: Any = SimpleNamespace(payload=payload, read_at=BEFORE, league_id="1")
    await waivers_api.restore_waivers(app, "account:1", copy, 0.0)
    assert ran == ["account:1"]
    assert turns_of(app) is turns_of(app)


async def test_an_accounts_sleeper_pages_wait_for_each_other_only() -> None:
    places, go, inside = Places(), asyncio.Event(), []

    async def page(caller: str) -> None:
        async with places.place(caller):
            inside.append(caller)
            await go.wait()

    mine = [asyncio.create_task(page("a")) for _ in range(MAX_PAGES)]
    other = asyncio.create_task(page("b"))
    await asyncio.sleep(0.01)
    assert (inside.count("a"), inside.count("b")) == (PAGES_AT_ONCE, 1)
    with pytest.raises(TooManyWaiting):
        await page("a")
    mine[-1].cancel()  # someone who left gives the place back
    await asyncio.sleep(0.01)
    mine[-1] = asyncio.create_task(page("a"))
    go.set()
    await asyncio.gather(*mine, other)
    assert inside.count("a") == MAX_PAGES


@pytest.mark.parametrize(
    ("method", "page", "body"),
    [
        ("GET", "waivers?user=me", None),
        ("GET", "lineup?user=me", None),
        ("GET", "trade-league", None),
        ("GET", "transactions", None),
        ("GET", "draft-report", None),
        ("GET", "playoff-odds", None),
        ("GET", "power", None),
        ("GET", "rivalries", None),
        ("GET", "scouting", None),
        ("POST", "trade-ideas", {"team": "1"}),
        ("POST", "trade-analysis", {"teamA": "1", "teamB": "2", "aGives": ["1"], "bGives": ["2"]}),
    ],
)
def test_the_sleeper_league_pages_ask_for_a_place(method: str, page: str, body: object) -> None:
    app = create_app(Settings(environment="test"))
    app.state.league_places = Places(most=0)
    with TestClient(app) as client:
        answer = client.request(method, f"/api/v1/sleeper/leagues/123/{page}", json=body)
    assert (answer.status_code, answer.headers.get("Retry-After")) == (429, "30")


async def test_the_servers_own_places_hold_each_account_apart() -> None:
    """Over the real routes: the app keeps one count, and one per account."""
    app = create_app(Settings(environment="test"))
    go, reading = asyncio.Event(), []

    class Held:
        async def advice(self, *_: Any, **__: Any) -> Any:
            reading.append(1)
            await go.wait()
            raise LeagueNotReadyError("held")

        advice_and_roster_size = advice

    def signed_in(request: Request, x_who: Annotated[str, Header()]) -> None:
        request.state.caller = Caller(key=x_who)

    app.dependency_overrides[waivers_api.get_waivers] = Held
    app.dependency_overrides[require_token] = signed_in
    lines = SimpleNamespace(now=lambda: BEFORE)
    app.dependency_overrides[waivers_api.get_game_lines] = lambda: lines
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:

        def ask(who: str, league: int) -> asyncio.Task[httpx.Response]:
            url = f"/api/v1/sleeper/leagues/{league}/waivers?user=me"
            return asyncio.create_task(client.get(url, headers={"X-Who": who}))

        mine = [ask("a", n) for n in range(PAGES_AT_ONCE + 2)]
        await until(lambda: len(reading) == PAGES_AT_ONCE)
        await asyncio.sleep(0.05)
        assert len(reading) == PAGES_AT_ONCE
        other = ask("b", 99)
        await until(lambda: len(reading) == PAGES_AT_ONCE + 1)
        go.set()
        answers = await asyncio.gather(*mine, other)
    assert {a.status_code for a in answers} == {409}


async def test_trade_ideas_keep_their_place_only_while_the_league_is_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app(Settings(environment="test"))
    held: list[int] = []

    def places_held() -> int:
        return sum(places_of(app)._held.values())

    async def read(*_: Any, **__: Any) -> Any:
        held.append(places_held())
        return SimpleNamespace(team=lambda _: object())

    async def search(*_: Any, **__: Any) -> list[Any]:
        held.append(places_held())
        raise HTTPException(status_code=503, detail="searched")

    monkeypatch.setattr(trades_api, "_sleeper_league", read)
    monkeypatch.setattr(trades_api, "unavailable", lambda _: None)
    monkeypatch.setattr(trades_api, "_ideas_key", lambda *_: "key")
    monkeypatch.setattr(trades_api, "_worked_out", search)
    with TestClient(app) as client:
        answer = client.post("/api/v1/sleeper/leagues/123/trade-ideas", json={"team": "1"})
    assert (answer.status_code, held) == (503, [1, 0])
