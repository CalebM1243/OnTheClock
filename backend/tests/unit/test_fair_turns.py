"""Accounts take turns at the Sleeper limiter; one asking without pause can't starve others."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Awaitable, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from ontheclock.adapters.errors import RequestBudgetExceededError
from ontheclock.adapters.fair import (
    _REQUEST,
    FINISH_CALLS,
    AccountScope,
    FairTurns,
    Request,
    current_account,
    note_account,
)
from ontheclock.adapters.ratelimit import RateLimiter
from ontheclock.adapters.sleeper import SharedSleeperClient
from ontheclock.adapters.sleeper.client import DEFAULT_BASE_URL
from ontheclock.adapters.sleeper.shared import UNKNOWN_LEAGUES
from ontheclock.api import swap as swap_module
from ontheclock.api.turns import TooManyWaiting, turns_of
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import ROUTE as SLEEPER_ROUTE
from tests.swap_helpers import install
from tests.unit.test_api_swap_espn import LEAGUE as ESPN_LEAGUE
from tests.unit.test_api_swap_espn import _body as espn_body


async def test_a_sixth_account_waits_for_one_turn_each_not_for_the_flood() -> None:
    who = {"current": "x"}
    turns = FairTurns(RateLimiter(600, burst=1), who=lambda: who["current"])  # 0.1 s a call

    async def ask(account: str) -> float:
        # the account is read when the call is made (before any await in acquire)
        who["current"] = account
        started = time.monotonic()
        await turns.acquire()
        return time.monotonic() - started

    async def hammer(account: str) -> None:
        while True:
            await ask(account)

    flooders = [asyncio.create_task(hammer(f"flood{n}")) for n in range(5)]
    try:
        await asyncio.sleep(0.5)  # the queue is deep
        waited = await ask("ordinary")
    finally:
        for task in flooders:
            task.cancel()
        await asyncio.gather(*flooders, return_exceptions=True)
    assert waited < 1.0, waited  # 5 other accounts x 0.1 s, not the whole queue


async def test_one_account_is_served_in_order_and_errors_go_to_their_own_call() -> None:
    class Refusing:
        def __init__(self) -> None:
            self.n = 0

        async def acquire(self) -> None:
            self.n += 1
            if self.n == 2:
                raise RequestBudgetExceededError("no")

    turns = FairTurns(Refusing(), who=lambda: "a")
    await turns.acquire()
    with pytest.raises(RequestBudgetExceededError):
        await turns.acquire()
    await turns.acquire()  # the next one is fine
    assert turns.waiting() == 0


async def test_a_call_waiting_too_long_is_refused_and_leaves_no_trace() -> None:
    held = asyncio.Event()

    class Stuck:
        async def acquire(self) -> None:
            await held.wait()

    turns = FairTurns(Stuck(), max_wait_seconds=0.2, who=lambda: "a")
    first = asyncio.create_task(turns.acquire())  # holds the limiter
    await asyncio.sleep(0)
    with pytest.raises(RequestBudgetExceededError):
        await turns.acquire()
    await asyncio.sleep(0)
    assert turns.waiting() == 0
    held.set()
    await first


async def test_the_scope_gives_each_request_its_own_account_box() -> None:
    seen: list[str | None] = []

    async def app(scope, receive, send):  # type: ignore[no-untyped-def]
        assert current_account() is None
        note_account(scope["who"])
        await asyncio.sleep(0.01)
        seen.append(current_account())

    scoped = AccountScope(app)
    await asyncio.gather(
        scoped({"type": "http", "who": "account:1"}, None, None),  # type: ignore[arg-type]
        scoped({"type": "http", "who": "account:2"}, None, None),  # type: ignore[arg-type]
    )
    assert sorted(x for x in seen if x) == ["account:1", "account:2"]
    assert current_account() is None


async def test_asking_for_many_unknown_leagues_is_stopped_for_that_account_only() -> None:
    clock = [1000.0]
    with respx.mock(assert_all_called=False) as router:
        router.get(url__regex=rf"{DEFAULT_BASE_URL}/league/\d+$").mock(
            return_value=httpx.Response(200, content=b"null")
        )

        async def no_sleep(_: float) -> None:
            return None

        async with SharedSleeperClient(
            sleep=no_sleep, backoff_seconds=0, clock=lambda: clock[0]
        ) as client:

            async def scoped(account: str, league: int) -> object:
                async def run() -> object:
                    note_account(account)
                    try:
                        return await client.get_raw(f"/league/{league}")
                    except Exception as exc:
                        return exc

                scope: dict[str, object] = {"type": "http"}
                await AccountScope(_Once(run))(scope, None, None)  # type: ignore[arg-type]
                return scope["result"]

            for n in range(UNKNOWN_LEAGUES):
                assert type(await scoped("account:greedy", 100 + n)).__name__ == "NotFoundError"
            refused = await scoped("account:greedy", 999)
            assert isinstance(refused, RequestBudgetExceededError)
            assert type(await scoped("account:other", 999)).__name__ == "NotFoundError"
            clock[0] += 601  # the window passes
            assert type(await scoped("account:greedy", 998)).__name__ == "NotFoundError"


class _Once:
    """An ASGI app that runs ``run`` and keeps its result as the call's value."""

    def __init__(self, run: Callable[[], Awaitable[object]]) -> None:
        self.run = run

    async def __call__(self, scope: dict[str, object], receive: object, send: object) -> None:
        scope["result"] = await self.run()


async def test_with_nobody_waiting_the_limiter_alone_decides() -> None:
    """A limit of no waiting at all still lets a call through when a slot is free."""
    turns = FairTurns(
        RateLimiter(60, burst=2, max_wait_seconds=0), max_wait_seconds=0, who=lambda: "a"
    )
    await turns.acquire()
    await turns.acquire()
    with pytest.raises(RequestBudgetExceededError):
        await turns.acquire()


async def test_the_servers_own_calls_get_every_second_turn_and_wait_longer() -> None:
    who: dict[str, str | None] = {"now": None}
    order: list[str] = []

    class Inner:
        async def acquire(self) -> None:
            await asyncio.sleep(0.01)

    turns = FairTurns(Inner(), max_wait_seconds=0.05, alert_wait_seconds=5, who=lambda: who["now"])

    async def ask(name: str | None) -> None:
        who["now"] = name
        await turns.acquire()
        order.append(name or "server")

    tasks = [asyncio.create_task(ask("a"))]  # takes the limiter at once
    await asyncio.sleep(0)
    tasks += [asyncio.create_task(ask(f"b{n}")) for n in range(8)]
    await asyncio.sleep(0)
    tasks += [asyncio.create_task(ask(None)) for _ in range(3)]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    # the accounts' calls that waited past 0.05 s were refused; the server's were not
    assert order.count("server") == 3, (order, results)
    assert order.index("server") <= 2  # not left to the back of 8 accounts


def test_a_request_nobody_named_is_not_the_servers_own_call() -> None:
    from ontheclock.adapters.fair import UNNAMED, current_turn

    assert current_turn() is None  # no request around: the server's own work

    async def run() -> str | None:
        seen: list[str | None] = []

        async def app(scope, receive, send):  # type: ignore[no-untyped-def]
            seen.append(current_turn())

        await AccountScope(app)({"type": "http"}, None, None)  # type: ignore[arg-type]
        return seen[0]

    assert asyncio.run(run()) == UNNAMED


async def test_each_accounts_alerts_take_their_own_turn_among_busy_accounts() -> None:
    from ontheclock.adapters.fair import alert_turn

    def note_account_here(key: str) -> None:
        _REQUEST.set(Request(key))

    inner = RateLimiter(600, burst=1)  # 0.1 s a call
    turns = FairTurns(inner, max_wait_seconds=5, alert_wait_seconds=30)
    refused = 0
    done = 0

    async def busy(n: int) -> None:
        note_account_here(f"account:{n}")  # one call always waiting, a page of account n
        while True:
            await turns.acquire()

    async def alert(n: int) -> None:
        nonlocal refused, done
        with alert_turn(n):
            try:
                await turns.acquire()
                done += 1
            except RequestBudgetExceededError:
                refused += 1

    flooders = [asyncio.create_task(busy(n)) for n in range(20)]
    try:
        await asyncio.sleep(0.5)
        await asyncio.gather(*(alert(n) for n in range(10)))
    finally:
        for task in flooders:
            task.cancel()
        await asyncio.gather(*flooders, return_exceptions=True)
    assert (done, refused) == (10, 0)


class Gate:
    """A limiter that lets a call through each time the test says so."""

    def __init__(self) -> None:
        self.places = asyncio.Semaphore(0)

    async def acquire(self) -> None:
        await self.places.acquire()


def page(turns: FairTurns, account: str, calls: int, done: list[str]) -> asyncio.Task[None]:
    """A page of ``account`` that needs ``calls`` calls, one after the other."""

    async def run() -> None:
        with_request = Request(account)
        _REQUEST.set(with_request)
        for _ in range(calls):
            await turns.acquire()
            done.append(account)

    return asyncio.create_task(run())


async def let_through(gate: Gate, calls: int) -> None:
    for _ in range(calls):
        gate.places.release()
        await asyncio.sleep(0.01)


async def test_a_page_that_was_started_is_finished_before_another_is_started() -> None:
    gate, done = Gate(), list[str]()
    turns = FairTurns(gate)
    pages = [page(turns, name, 3, done) for name in "abc"]
    await asyncio.sleep(0)
    await let_through(gate, 9)
    await asyncio.gather(*pages)
    # (a's first call went straight to the limiter, so b was served while a's second call
    # was still on its way; from then on whole pages, not one call each in turn.)
    assert done[-3:] == ["c", "c", "c"]
    assert sorted(done) == [*"aaabbbccc"]


async def test_a_page_refused_before_its_first_call_costs_nothing_and_a_started_one_waits() -> None:
    gate, done = Gate(), list[str]()
    turns = FairTurns(gate, max_wait_seconds=0.1, finish_wait_seconds=5.0)
    started = page(turns, "a", 2, done)
    await asyncio.sleep(0)
    await let_through(gate, 1)
    refused = page(turns, "b", 2, done)
    with pytest.raises(RequestBudgetExceededError):
        await refused
    assert done == ["a"]  # nothing spent on b, and a still waits past the 0.1 s
    assert not started.done()
    await let_through(gate, 1)
    await started
    assert done == ["a", "a"]
    assert turns.waiting() == 0


async def test_a_long_read_gets_ahead_for_its_first_calls_only() -> None:
    gate, done = Gate(), list[str]()
    turns = FairTurns(gate)
    long = page(turns, "long", 40, done)
    await asyncio.sleep(0)
    await let_through(gate, 1)
    short = page(turns, "short", 3, done)
    await asyncio.sleep(0)
    await let_through(gate, 18)
    await short  # done long before the 40 calls are
    assert done.count("long") <= FINISH_CALLS + 6
    long.cancel()
    await asyncio.gather(long, return_exceptions=True)


async def test_calls_side_by_side_of_one_page_get_ahead_together() -> None:
    gate, order = Gate(), list[str]()
    turns = FairTurns(gate)

    def beside(account: str, calls: int) -> list[asyncio.Task[None]]:
        request = Request(account)

        async def one() -> None:
            _REQUEST.set(request)
            await turns.acquire()
            order.append(account)

        return [asyncio.create_task(one()) for _ in range(calls)]

    tasks = beside("first", 1)
    await asyncio.sleep(0)
    for name in "abc":
        tasks += beside(name, 3)
    await asyncio.sleep(0)
    await let_through(gate, 10)
    await asyncio.gather(*tasks)
    assert "".join(name[0] for name in order[1:]) == "aaabbbccc"


# ------------------------------------------------ swap and player pricing (issue #1926)

SWAP_ROUTES = [("sleeper", "swap"), ("sleeper", "player"), ("espn", "swap"), ("espn", "player")]
PRICED = {"swap": "ontheclock.api.swap.swap", "player": "ontheclock.api.swap.look"}


@pytest.fixture
def swap_api(fake_sleeper: FakeSleeperAPI) -> Iterator[TestClient]:
    """The server with a made-up Sleeper league and the same kind of ESPN league read."""
    install(fake_sleeper)
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as client:
        read = client.post(f"/api/v1/espn/leagues/{ESPN_LEAGUE}/waivers", json=espn_body())
        assert read.status_code == 200, read.text
        yield client


def _asked(platform: str, route: str, name: str) -> tuple[str, dict[str, str]]:
    query = {"add" if route == "swap" else "name": name}
    if platform == "sleeper":
        return f"{SLEEPER_ROUTE}/{route}", {"user": "me_user", **query}
    return f"/api/v1/espn/leagues/{ESPN_LEAGUE}/{route}", query


@pytest.mark.parametrize(("platform", "route"), SWAP_ROUTES)
def test_others_are_answered_while_a_swap_or_a_player_is_priced(
    swap_api: TestClient, monkeypatch: pytest.MonkeyPatch, platform: str, route: str
) -> None:
    priced = getattr(swap_module, "swap" if route == "swap" else "look")
    started, release, finished = threading.Event(), threading.Event(), threading.Event()

    def slow(*args: Any, **kwargs: Any) -> Any:
        started.set()
        # Only runs out when nothing else can be answered: half a second was also reached
        # on a loaded test machine, with the pricing off the shared thread as it should be.
        release.wait(5)
        finished.set()
        return priced(*args, **kwargs)

    monkeypatch.setattr(PRICED[route], slow)
    url, query = _asked(platform, route, "Fay Free")
    with ThreadPoolExecutor(1) as pool:
        asking = pool.submit(swap_api.get, url, params=query)
        assert started.wait(10)
        assert swap_api.get("/healthz").status_code == 200
        answered_first = not finished.is_set()
        release.set()
        response = asking.result(timeout=10)
    assert response.status_code == 200, response.text
    assert answered_first, "the cheap request waited for the pricing"


@pytest.mark.parametrize(("platform", "route"), SWAP_ROUTES)
def test_only_a_known_player_takes_a_turn(
    swap_api: TestClient, monkeypatch: pytest.MonkeyPatch, platform: str, route: str
) -> None:
    async def full(*_: Any, **__: Any) -> Any:
        raise TooManyWaiting

    url, query = _asked(platform, route, "Fay Free")
    assert swap_api.get(url, params=query).status_code == 200  # the league is read
    run = turns_of(swap_api.app).run  # type: ignore[arg-type]

    async def only_the_league(caller: str, work: Any, *args: Any) -> Any:
        if work.__name__ == "kept_context":  # an ESPN league's read takes its own turn
            return await run(caller, work, *args)
        return await full()

    monkeypatch.setattr(turns_of(swap_api.app), "run", only_the_league)  # type: ignore[arg-type]
    for name, status in (("Nobody Atall", 404), ("Smith", 422), ("Fay Free", 429)):
        url, query = _asked(platform, route, name)
        response = swap_api.get(url, params=query)
        assert response.status_code == status, (name, response.text)
    assert response.headers["Retry-After"] == "30"
