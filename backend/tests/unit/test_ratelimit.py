from __future__ import annotations

import asyncio
import itertools

import httpx
import pytest
import respx

from ontheclock.adapters.errors import PlatformUnavailableError, RequestBudgetExceededError
from ontheclock.adapters.ratelimit import MAX_ALLOWED_PER_MINUTE, RateLimiter


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


async def test_requests_are_evenly_spaced() -> None:
    t = FakeTime()
    limiter = RateLimiter(600, monotonic=t.monotonic, sleep=t.sleep)
    starts = []
    for _ in range(50):
        await limiter.acquire()
        starts.append(t.now)
    assert starts[0] == 0.0
    gaps = [b - a for a, b in itertools.pairwise(starts)]
    assert all(g == pytest.approx(0.1) for g in gaps)
    assert limiter.requests == 50


async def test_never_more_than_limit_in_any_minute() -> None:
    t = FakeTime()
    limiter = RateLimiter(900, monotonic=t.monotonic, sleep=t.sleep)
    starts = []
    for _ in range(2000):
        await limiter.acquire()
        starts.append(t.now)
    j = 0
    for i, start in enumerate(starts):
        while starts[j] <= start - 60.0:
            j += 1
        assert i - j + 1 <= 901  # per_minute + 1 at most


async def test_idle_time_is_not_banked() -> None:
    t = FakeTime()
    limiter = RateLimiter(60, monotonic=t.monotonic, sleep=t.sleep)
    await limiter.acquire()
    t.now = 100.0  # long idle
    await limiter.acquire()
    await limiter.acquire()
    assert t.sleeps == [pytest.approx(1.0)]


async def test_concurrent_callers_share_the_budget() -> None:
    t = FakeTime()
    limiter = RateLimiter(60, monotonic=t.monotonic, sleep=t.sleep)
    await asyncio.gather(*(limiter.acquire() for _ in range(5)))
    assert t.now == pytest.approx(4.0)


@pytest.mark.parametrize("rate", [0, -1, MAX_ALLOWED_PER_MINUTE + 1, 1000])
def test_rejects_unsafe_rates(rate: float) -> None:
    with pytest.raises(ValueError, match="per_minute"):
        RateLimiter(rate)


async def test_httpx_hook_throttles_every_request() -> None:
    t = FakeTime()
    limiter = RateLimiter(120, monotonic=t.monotonic, sleep=t.sleep)
    with respx.mock() as router:
        router.get("https://example.test/x").mock(return_value=httpx.Response(200, json={}))
        async with httpx.AsyncClient(event_hooks={"request": [limiter.on_request]}) as http:
            for _ in range(3):
                await http.get("https://example.test/x")
    assert limiter.requests == 3
    assert t.now == pytest.approx(1.0)


# ------------------------------------------------------------------- bounded waiting


async def test_a_request_that_would_wait_too_long_is_refused() -> None:
    t = FakeTime()

    async def nothing(_: float) -> None:  # callers queue up without time moving
        return None

    limiter = RateLimiter(60, max_wait_seconds=2.5, monotonic=t.monotonic, sleep=nothing)
    for _ in range(3):  # slots at 0 s, 1 s and 2 s
        await limiter.acquire()
    with pytest.raises(RequestBudgetExceededError, match=r"next free slot in 3\.0s"):
        await limiter.acquire()
    assert (limiter.requests, limiter.refused) == (3, 1)
    # A refused request takes no slot: once time has passed, the next one gets the 3 s slot.
    t.now = 1.0
    await limiter.acquire()
    assert limiter.requests == 4
    t.now = 10.0
    await limiter.acquire()
    assert limiter.refused == 1


async def test_refusing_keeps_a_flood_under_the_limit() -> None:
    """Far more callers than the budget at once: the ones that fit are spaced as usual,
    the rest fail at once, and nobody waits longer than the cap."""
    waits: list[float] = []

    async def wait(seconds: float) -> None:  # everyone arrives at the same moment
        waits.append(seconds)

    limiter = RateLimiter(60, max_wait_seconds=10, monotonic=lambda: 0.0, sleep=wait)
    results = await asyncio.gather(*(limiter.acquire() for _ in range(500)), return_exceptions=True)
    refused = [r for r in results if isinstance(r, RequestBudgetExceededError)]
    assert limiter.requests == 11  # slots at 0 s, 1 s, ... 10 s
    assert limiter.refused == len(refused) == 489
    assert waits == [float(n) for n in range(1, 11)]


async def test_zero_wait_means_no_queue_at_all() -> None:
    t = FakeTime()
    limiter = RateLimiter(60, max_wait_seconds=0, monotonic=t.monotonic, sleep=t.sleep)
    await limiter.acquire()
    with pytest.raises(RequestBudgetExceededError):
        await limiter.acquire()
    t.now = 1.0
    await limiter.acquire()
    assert t.sleeps == []


async def test_without_a_cap_callers_wait_as_long_as_it_takes() -> None:
    t = FakeTime()
    limiter = RateLimiter(1, monotonic=t.monotonic, sleep=t.sleep)
    await limiter.acquire()
    await limiter.acquire()
    assert t.sleeps == [pytest.approx(60.0)]
    assert limiter.refused == 0


async def test_real_concurrent_waiters_each_get_their_own_slot() -> None:
    """With real sleeping, tasks that wait at the same time must not share a slot."""
    limiter = RateLimiter(900, max_wait_seconds=5)
    starts: list[float] = []

    async def one() -> None:
        await limiter.acquire()
        starts.append(asyncio.get_running_loop().time())

    await asyncio.gather(*(one() for _ in range(6)))
    starts.sort()
    gaps = [b - a for a, b in itertools.pairwise(starts)]
    assert all(g >= limiter.interval * 0.5 for g in gaps)  # ~67 ms apart, never bunched
    assert starts[-1] - starts[0] >= limiter.interval * 4


def test_rejects_a_negative_wait() -> None:
    with pytest.raises(ValueError, match="max_wait_seconds"):
        RateLimiter(60, max_wait_seconds=-1)


def test_a_used_up_budget_counts_as_the_platform_being_unavailable() -> None:
    """So the live feed backs off and retries, and the API answers 503."""
    assert issubclass(RequestBudgetExceededError, PlatformUnavailableError)
