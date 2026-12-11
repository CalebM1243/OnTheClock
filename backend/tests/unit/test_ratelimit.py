from __future__ import annotations

import asyncio
import itertools

import httpx
import pytest
import respx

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
