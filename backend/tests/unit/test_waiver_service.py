"""The waiver service's projections cache: one fetch at a time per key, kept 30 min."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from typing import Any

import pytest

from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.waivers import service as service_module
from ontheclock.waivers.service import (
    FORCED_MIN_SECONDS,
    NEWS_GOOD_SECONDS,
    PROJECTIONS_TTL_SECONDS,
    STALE_FALLBACK_SECONDS,
    TRENDING_RETRY_SECONDS,
    TRENDING_TTL_SECONDS,
    WaiverService,
)

ROWS = [{"player_id": "1", "stats": {"pts_std": 10.0}, "player": {"position": "RB"}}]


class _Client:
    def __init__(self) -> None:
        self.week_calls = 0
        self.season_calls = 0

    async def get_week_projections(self, season: str, week: int) -> Any:
        self.week_calls += 1
        await asyncio.sleep(0.01)  # concurrent callers overlap here
        return ROWS

    async def get_season_projections(self, season: str) -> Any:
        self.season_calls += 1
        return ROWS


def _service(client: _Client, now: list[float]) -> WaiverService:
    return WaiverService(client, monotonic=lambda: now[0])  # type: ignore[arg-type]


def test_concurrent_callers_share_one_fetch() -> None:
    client, now = _Client(), [0.0]
    service = _service(client, now)

    async def run() -> None:
        kept = await asyncio.gather(*(service._rows("2026", 15) for _ in range(5)))
        assert all(k is kept[0] for k in kept)

    asyncio.run(run())
    assert client.week_calls == 1


def test_projections_are_read_again_after_half_an_hour() -> None:
    client, now = _Client(), [0.0]
    service = _service(client, now)

    async def run() -> None:
        await service._rows("2026", 15)
        now[0] = PROJECTIONS_TTL_SECONDS - 1
        await service._rows("2026", 15)
        assert client.week_calls == 1
        now[0] = PROJECTIONS_TTL_SECONDS + 1
        await service._rows("2026", 15)
        assert client.week_calls == 2
        await service._rows("2026", 0)  # the season's own key
        assert (client.week_calls, client.season_calls) == (2, 1)

    asyncio.run(run())


def test_this_weeks_news_can_be_kept_for_less_and_a_refresh_reads_it_again() -> None:
    client, now = _Client(), [0.0]
    service = _service(client, now)

    async def run() -> None:
        await service._rows("2026", 15, max_age=300)
        now[0] = 299
        await service._rows("2026", 15, max_age=300)
        assert client.week_calls == 1
        now[0] = 300  # a news window: five minutes
        await service._rows("2026", 15, max_age=300)
        assert client.week_calls == 2
        now[0] = 300 + FORCED_MIN_SECONDS - 1  # Refresh, but read under a minute ago
        await service._rows("2026", 15, min_age=FORCED_MIN_SECONDS)
        assert client.week_calls == 2
        now[0] = 300 + FORCED_MIN_SECONDS
        await service._rows("2026", 15, min_age=FORCED_MIN_SECONDS)
        assert client.week_calls == 3

    asyncio.run(run())


class _Failing(_Client):
    def __init__(self) -> None:
        super().__init__()
        self.fail = False

    async def get_week_projections(self, season: str, week: int) -> Any:
        if self.fail:
            self.week_calls += 1
            raise PlatformUnavailableError("down")
        return await super().get_week_projections(season, week)


def test_a_failed_re_read_shows_the_kept_copy_while_under_an_hour_old() -> None:
    client, now = _Failing(), [0.0]
    service = _service(client, now)

    async def run() -> None:
        first = await service._rows("2026", 15, max_age=300)
        client.fail = True
        now[0] = 300
        assert await service._rows("2026", 15, max_age=300) is first  # read failed: kept
        now[0] = STALE_FALLBACK_SECONDS - 1
        assert await service._rows("2026", 15, max_age=300) is first
        assert client.week_calls == 3  # each ask tried again
        now[0] = STALE_FALLBACK_SECONDS
        with pytest.raises(PlatformUnavailableError):
            await service._rows("2026", 15, max_age=300)
        with pytest.raises(PlatformUnavailableError):  # nothing kept: the failure shows
            await service._rows("2026", 16)

    asyncio.run(run())


class _Hanging(_Client):
    def __init__(self) -> None:
        super().__init__()
        self.answer = asyncio.Event()
        self.answer.set()

    async def get_week_projections(self, season: str, week: int) -> Any:
        rows = await super().get_week_projections(season, week)
        await self.answer.wait()
        return rows


@pytest.mark.usefixtures("hand_clock")
def test_a_slow_re_read_shows_the_kept_copy_and_the_next_ask_the_new_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sleeper's projections hang: every page used to wait behind the one before it until
    its time was up, and got an error though it had numbers five minutes old."""
    monkeypatch.setattr(service_module, "REREAD_WAIT_SECONDS", 0.01)
    client, now = _Hanging(), [0.0]
    service = _service(client, now)

    async def run() -> None:
        first = await service._rows("2026", 15, max_age=300)
        client.answer.clear()
        now[0] = 300
        async with asyncio.timeout(5):
            pages = await asyncio.gather(
                *(service._rows("2026", 15, max_age=300) for _ in range(3))
            )
        assert all(page is first for page in pages)
        assert client.week_calls == 2  # one read for the three of them
        # The last ask waits for the read: 10 ms was not enough on a busy runner.
        monkeypatch.setattr(service_module, "REREAD_WAIT_SECONDS", 4.0)
        client.answer.set()
        async with asyncio.timeout(5):
            assert (await service._rows("2026", 15, max_age=300)).at == 300
        assert client.week_calls == 2  # it was that read, never given up

    asyncio.run(run())


def test_a_slow_re_read_is_waited_for_when_the_kept_copy_is_too_old(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(service_module, "REREAD_WAIT_SECONDS", 0.01)
    client, now = _Hanging(), [0.0]
    service = _service(client, now)

    async def ask(good_for: float) -> bool:
        """Whether the ask is still waiting for the read after the short wait."""
        asked = asyncio.create_task(service._rows("2026", 15, max_age=300, good_for=good_for))
        done, _ = await asyncio.wait({asked}, timeout=0.1)
        asked.cancel()
        return not done

    async def run() -> None:
        await service._rows("2026", 15, max_age=300)
        client.answer.clear()
        now[0] = NEWS_GOOD_SECONDS
        assert await ask(NEWS_GOOD_SECONDS)  # the alerts: who is hurt must be newer
        assert not await ask(STALE_FALLBACK_SECONDS)  # a page shows its age
        now[0] = STALE_FALLBACK_SECONDS
        assert await ask(STALE_FALLBACK_SECONDS)
        client.answer.set()

    asyncio.run(run())


class _Trending(_Client):
    def __init__(self) -> None:
        super().__init__()
        self.trending_calls = 0
        self.fail = False

    async def get_raw_trending(self, kind: str, **_: Any) -> Any:
        self.trending_calls += 1
        if self.fail:
            raise PlatformUnavailableError("down")
        return [{"player_id": "1", "count": self.trending_calls}]


def test_trending_is_kept_15_minutes_and_a_failed_read_keeps_the_last_list() -> None:
    client, now = _Trending(), [0.0]
    service = _service(client, now)

    async def run() -> None:
        first = await service._trending_adds()
        assert first is not None
        assert first.adds == {"1": 1}
        now[0] = TRENDING_TTL_SECONDS - 1
        assert await service._trending_adds() is first
        now[0] = TRENDING_TTL_SECONDS + 1
        second = await service._trending_adds()
        assert second is not None
        assert second.adds == {"1": 2}
        client.fail = True
        now[0] = 2 * TRENDING_TTL_SECONDS + 2
        assert await service._trending_adds() is second  # stale, with its own read time
        calls = client.trending_calls
        # A failure is remembered: no request asks Sleeper again for a few minutes.
        now[0] += TRENDING_RETRY_SECONDS - 1
        assert await service._trending_adds() is second
        assert client.trending_calls == calls
        client.fail = False
        now[0] += 1
        third = await service._trending_adds()
        assert third is not None
        assert third.adds == {"1": calls + 1}

    asyncio.run(run())
    fresh = _service(_Trending(), [0.0])
    fresh._client.fail = True  # type: ignore[attr-defined]
    assert asyncio.run(fresh._trending_adds()) is None


class _Slow(_Client):
    def __init__(self) -> None:
        super().__init__()
        self.trending_calls = 0

    async def get_raw_trending(self, kind: str, **_: Any) -> Any:
        self.trending_calls += 1
        await asyncio.sleep(10)
        return []


def test_a_slow_trending_read_never_holds_the_advice_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service_module, "TRENDING_READ_SECONDS", 0.05)
    client = _Slow()
    service = _service(client, [0.0])

    async def run() -> list[object]:
        return list(await asyncio.gather(*(service._trending_adds() for _ in range(5))))

    started = time.perf_counter()
    assert asyncio.run(run()) == [None] * 5
    assert time.perf_counter() - started < 1.0
    assert client.trending_calls == 1  # the others found the failure remembered


def test_trending_is_read_again_exactly_when_it_turns_fifteen_minutes_old() -> None:
    client, now = _Trending(), [0.0]
    service = _service(client, now)

    async def run() -> None:
        first = await service._trending_adds()
        now[0] = TRENDING_TTL_SECONDS
        second = await service._trending_adds()
        assert second is not first
        assert client.trending_calls == 2

    asyncio.run(run())


class _NoRows(_Client):
    async def get_week_projections(self, season: str, week: int) -> Any:
        self.week_calls += 1
        return []

    async def get_season_projections(self, season: str) -> Any:
        return []

    async def get_week_stats(self, season: str, week: int) -> Any:
        return []


@pytest.mark.parametrize(
    ("at", "kept_seconds"),
    [
        (datetime(2026, 12, 25, 17, tzinfo=UTC), 300),  # Christmas Friday, noon Eastern
        (datetime(2026, 12, 23, 17, tzinfo=UTC), 1800),  # Wednesday noon
    ],
)
def test_the_lineup_tabs_players_are_read_sooner_on_a_game_day(
    at: datetime, kept_seconds: int
) -> None:
    client, now = _NoRows(), [0.0]
    service = WaiverService(
        client,  # type: ignore[arg-type]
        monotonic=lambda: now[0],
        clock=lambda: at,
    )

    async def run() -> None:
        await service.league_players({}, "2026", 16)
        first = client.week_calls
        now[0] = kept_seconds - 1
        await service.league_players({}, "2026", 16)
        assert client.week_calls == first
        now[0] = kept_seconds
        await service.league_players({}, "2026", 16)
        assert client.week_calls > first

    asyncio.run(run())
