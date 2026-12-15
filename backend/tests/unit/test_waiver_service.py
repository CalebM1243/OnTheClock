"""The waiver service's projections cache: one fetch at a time per key, kept 30 min."""

from __future__ import annotations

import asyncio
from typing import Any

from ontheclock.waivers.service import PROJECTIONS_TTL_SECONDS, WaiverService

ROWS = [{"player_id": "1", "stats": {"pts_std": 10.0}, "player": {"position": "RB"}}]


class _Client:
    def __init__(self) -> None:
        self.week_calls = 0
        self.season_calls = 0

    async def get_raw_week_projections(self, season: str, week: int) -> Any:
        self.week_calls += 1
        await asyncio.sleep(0.01)  # concurrent callers overlap here
        return ROWS

    async def get_raw_season_projections(self, season: str) -> Any:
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
