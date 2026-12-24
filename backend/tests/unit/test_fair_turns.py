"""Accounts take turns at the Sleeper limiter; one asking without pause can't starve others."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

import httpx
import pytest
import respx

from ontheclock.adapters.errors import RequestBudgetExceededError
from ontheclock.adapters.fair import AccountScope, FairTurns, current_account, note_account
from ontheclock.adapters.ratelimit import RateLimiter
from ontheclock.adapters.sleeper import SharedSleeperClient
from ontheclock.adapters.sleeper.client import DEFAULT_BASE_URL
from ontheclock.adapters.sleeper.shared import UNKNOWN_LEAGUES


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
    from ontheclock.adapters.fair import _ACCOUNT, alert_turn

    def note_account_here(key: str) -> None:
        _ACCOUNT.set([key])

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
