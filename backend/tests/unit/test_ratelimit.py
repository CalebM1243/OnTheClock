from __future__ import annotations

import asyncio
import itertools

import httpx
import pytest
import respx

from ontheclock.adapters.errors import PlatformUnavailableError, RequestBudgetExceededError
from ontheclock.adapters.ratelimit import (
    MAX_ALLOWED_PER_MINUTE,
    SHARED_BURST,
    Headroom,
    Limiter,
    LimiterChain,
    RateLimiter,
    WhileQuiet,
)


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


# ------------------------------------------------------------------- bursts


async def test_a_burst_goes_at_once_then_the_spacing_sets_in() -> None:
    t = FakeTime()
    limiter = RateLimiter(60, burst=5, monotonic=t.monotonic, sleep=t.sleep)
    starts = []
    for _ in range(9):
        await limiter.acquire()
        starts.append(t.now)
    assert starts == pytest.approx([0, 0, 0, 0, 0, 1, 2, 3, 4])


async def test_saved_up_turns_stop_at_the_burst_size() -> None:
    t = FakeTime()
    limiter = RateLimiter(60, burst=3, monotonic=t.monotonic, sleep=t.sleep)
    for _ in range(3):
        await limiter.acquire()
    t.now = 1000.0  # a long quiet spell saves three turns, not a thousand
    starts = []
    for _ in range(6):
        await limiter.acquire()
        starts.append(t.now)
    assert starts == pytest.approx([1000, 1000, 1000, 1001, 1002, 1003])


async def test_with_a_burst_a_minute_still_holds_no_more_than_rate_plus_burst() -> None:
    t = FakeTime()
    limiter = RateLimiter(120, burst=20, monotonic=t.monotonic, sleep=t.sleep)
    starts = []
    for n in range(1000):
        if n % 97 == 0:
            t.now += 7.3  # pauses, so turns are saved up again and again
        await limiter.acquire()
        starts.append(t.now)
    for i, start in enumerate(starts):
        in_window = sum(1 for other in starts[i:] if other < start + 60)
        assert in_window <= 120 + 20


async def test_a_burst_limiter_refuses_once_the_wait_is_too_long() -> None:
    t = FakeTime()
    limiter = RateLimiter(60, burst=4, max_wait_seconds=0, monotonic=t.monotonic, sleep=t.sleep)
    for _ in range(4):
        await limiter.acquire()
    with pytest.raises(RequestBudgetExceededError):
        await limiter.acquire()
    t.now += 1
    await limiter.acquire()
    assert (limiter.requests, limiter.refused) == (5, 1)


def test_a_burst_below_one_is_refused() -> None:
    with pytest.raises(ValueError, match="burst"):
        RateLimiter(60, burst=0)


# ------------------------------------------------------- keeping part of a budget


def _budgets(t: FakeTime, *, total: float, background: float) -> tuple[RateLimiter, Limiter]:
    shared = RateLimiter(total, monotonic=t.monotonic, sleep=t.sleep)
    slow = RateLimiter(background, monotonic=t.monotonic, sleep=t.sleep)
    return shared, LimiterChain(slow, shared)


async def test_a_chain_takes_a_turn_at_every_limiter() -> None:
    t = FakeTime()
    shared, background = _budgets(t, total=600, background=60)
    starts = []
    for _ in range(5):
        await background.acquire()
        starts.append(t.now)
    # Paced by the slower limiter (one a second), and each one used a shared slot.
    assert starts == pytest.approx([0, 1, 2, 3, 4])
    assert shared.requests == 5


async def test_background_work_cannot_use_more_than_its_share() -> None:
    """A flood of lookups, and a live draft polling at the same time: over a minute the
    lookups get their share and no more, and every poll still goes out on time."""
    t = FakeTime()
    shared, background = _budgets(t, total=600, background=120)
    done = {"background": 0, "live": 0}
    late: list[float] = []

    async def flood() -> None:
        while t.now < 60:
            await background.acquire()
            done["background"] += 1

    async def poll() -> None:
        for due in range(0, 60, 3):
            if t.now < due:
                await t.sleep(due - t.now)
            before = t.now
            await shared.acquire()
            late.append(t.now - before)
            done["live"] += 1

    await asyncio.wait_for(asyncio.gather(flood(), poll()), timeout=5)
    assert done["live"] == 20
    assert done["background"] <= 121
    assert shared.requests <= 601
    # The shared limiter hands out a slot every 0.1 s, so a poll waits at most about
    # one slot behind the lookup in front of it.
    assert max(late) <= 0.2 + 1e-9


async def test_a_refusal_at_the_tighter_limit_does_not_use_the_shared_budget() -> None:
    t = FakeTime()
    shared = RateLimiter(600, monotonic=t.monotonic, sleep=t.sleep)
    slow = RateLimiter(1, max_wait_seconds=0, monotonic=t.monotonic, sleep=t.sleep)
    chain = LimiterChain(slow, shared)
    await chain.acquire()
    for _ in range(3):
        with pytest.raises(RequestBudgetExceededError):
            await chain.acquire()
    assert slow.refused == 3
    assert shared.requests == 1


def test_an_empty_chain_is_refused() -> None:
    with pytest.raises(ValueError, match="at least one"):
        LimiterChain()


# ------------------------------------------- pages use the whole budget while no draft runs


class Waits:
    """A clock that stands still: every sleep is only written down, so many callers can
    be seen starting at the same moment (as they do when pages load side by side)."""

    def __init__(self) -> None:
        self.now = 0.0
        self.waits: list[float] = []

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)


def _server(t: Waits, polled: list[int]) -> tuple[RateLimiter, RateLimiter, WhileQuiet]:
    shared = RateLimiter(
        600, burst=SHARED_BURST, max_wait_seconds=5, monotonic=t.monotonic, sleep=t.sleep
    )
    background = RateLimiter(
        180, burst=20, max_wait_seconds=5, monotonic=t.monotonic, sleep=t.sleep
    )
    pages = WhileQuiet(
        Headroom(shared, 1.0), LimiterChain(background, shared), lambda: polled[0] > 0
    )
    return shared, background, pages


async def test_with_no_draft_forty_page_calls_start_at_once() -> None:
    t = Waits()
    _, background, pages = _server(t, [0])
    for _ in range(40):
        await pages.acquire()
    assert t.waits == []  # inside the shared burst of 60
    assert background.requests == 0


async def test_with_a_draft_page_calls_are_spaced_as_before() -> None:
    t = Waits()
    shared, background, pages = _server(t, [1])
    for _ in range(30):
        await pages.acquire()
    assert background.requests == 30
    assert shared.requests == 30
    # The background burst of 20 goes at once, then its own even spacing (1/3 s) sets in.
    assert len(t.waits) == 10
    assert t.waits[-1] == pytest.approx(10 / 3, rel=0.1)


async def test_a_draft_starting_or_ending_midway_switches_the_next_call() -> None:
    t = Waits()
    polled = [0]
    shared, background, pages = _server(t, polled)
    for _ in range(5):
        await pages.acquire()
    assert background.requests == 0
    polled[0] = 1
    for _ in range(5):
        await pages.acquire()
    assert background.requests == 5
    polled[0] = 0
    for _ in range(5):
        await pages.acquire()
    assert background.requests == 5
    assert shared.requests == 15


async def test_in_any_minute_all_clients_together_stay_within_660() -> None:
    t = FakeTime()
    shared = RateLimiter(600, burst=SHARED_BURST, monotonic=t.monotonic, sleep=t.sleep)
    assert 600 + SHARED_BURST <= MAX_ALLOWED_PER_MINUTE
    starts: list[float] = []
    for _ in range(2000):
        await shared.acquire()
        starts.append(t.now)
    for i, first in enumerate(starts):
        in_window = sum(1 for s in starts[i:] if s < first + 60)
        assert in_window <= 600 + SHARED_BURST
        if i > 200:
            break


async def test_a_draft_starting_after_a_full_page_burst_still_gets_its_first_poll() -> None:
    """Pages may queue only up to a second short of the shared limit, so the first live
    poll (which has no share of its own, only the shared limit) waits at most 4.1 s."""
    t = Waits()
    shared, _, pages = _server(t, [0])
    refused = 0
    for _ in range(200):
        try:
            await pages.acquire()
        except RequestBudgetExceededError:
            refused += 1
    assert refused > 0
    assert shared.queue_wait() <= 4.1 + 1e-9
    await shared.acquire()  # the draft's first poll: not refused
    assert t.waits[-1] <= 4.1 + 1e-9


async def test_headroom_without_a_wait_limit_never_refuses() -> None:
    t = Waits()
    limiter = RateLimiter(600, monotonic=t.monotonic, sleep=t.sleep)
    for _ in range(30):
        await Headroom(limiter, 1.0).acquire()
    assert limiter.refused == 0
