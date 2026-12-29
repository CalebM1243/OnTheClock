"""The rivalry service: its cache, its eviction, a read shared by concurrent callers,
and what callers get when the one who started it leaves."""

from __future__ import annotations

import asyncio
from typing import Any, cast

import pytest

from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.weeks import without_matchups
from ontheclock.rivalry.service import (
    KEEP_SECONDS,
    MAX_KEPT,
    RivalriesNotReadyError,
    RivalryService,
)


class FakeClient:
    """Every league is a one-season, one-game league; counts league reads."""

    def __init__(self, gate: asyncio.Event | None = None) -> None:
        self.reads: list[str] = []
        self.gate = gate

    async def get_raw_nfl_state(self) -> Any:
        return {"season": "2026", "season_type": "post", "week": 18}

    async def get_raw(self, path: str) -> Any:
        parts = path.strip("/").split("/")
        if len(parts) == 2:  # /league/<id>
            self.reads.append(parts[1])
            if self.gate is not None:
                await self.gate.wait()
            return {"season": "2026", "settings": {"last_scored_leg": 1}}
        if parts[-1] == "rosters":
            return [{"roster_id": 1, "owner_id": "a"}, {"roster_id": 2, "owner_id": "b"}]
        return [
            {"roster_id": 1, "matchup_id": 1, "points": 100.0},
            {"roster_id": 2, "matchup_id": 1, "points": 90.0},
        ]


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _service(client: FakeClient, clock: Clock) -> RivalryService:
    return RivalryService(cast(SleeperClient, client), monotonic=clock)


async def test_a_league_is_kept_for_ten_minutes() -> None:
    client, clock = FakeClient(), Clock()
    service = _service(client, clock)
    first = await service.report("1")
    clock.now = KEEP_SECONDS - 1
    assert await service.report("1") is first
    assert client.reads == ["1"]
    clock.now = KEEP_SECONDS
    await service.report("1")
    assert client.reads == ["1", "1"]


async def test_past_the_limit_the_oldest_league_is_dropped() -> None:
    client, clock = FakeClient(), Clock()
    service = _service(client, clock)
    for league in range(MAX_KEPT):
        await service.report(str(league))
    await service.report("0")
    assert len(client.reads) == MAX_KEPT  # league 0 still kept
    await service.report(str(MAX_KEPT))  # one more league: league 0 goes
    await service.report("0")
    assert client.reads[-1] == "0"
    assert len(client.reads) == MAX_KEPT + 2


async def test_concurrent_callers_share_one_read() -> None:
    gate = asyncio.Event()
    client, clock = FakeClient(gate), Clock()
    service = _service(client, clock)
    calls = [asyncio.create_task(service.report("7")) for _ in range(3)]
    await asyncio.sleep(0)
    gate.set()
    results = await asyncio.wait_for(asyncio.gather(*calls), 5)
    assert client.reads == ["7"]
    assert results[0] is results[1] is results[2]


async def test_one_who_leaves_does_not_stop_the_read_for_the_others() -> None:
    gate = asyncio.Event()
    client, clock = FakeClient(gate), Clock()
    service = _service(client, clock)
    reader = asyncio.create_task(service.report("7"))
    await asyncio.sleep(0)
    waiter = asyncio.create_task(service.report("7"))
    await asyncio.sleep(0)
    reader.cancel()
    with pytest.raises(asyncio.CancelledError):
        await reader
    gate.set()
    assert (await asyncio.wait_for(waiter, 5)).games
    assert client.reads == ["7"]


async def test_a_league_without_matchups_has_no_rivalries() -> None:
    class Points(FakeClient):
        async def get_raw(self, path: str) -> Any:
            got = await super().get_raw(path)
            if "/matchups/" in path:
                return [{**row, "matchup_id": None} for row in got]
            return got

    with pytest.raises(RivalriesNotReadyError, match="don't play each other"):
        await _service(Points(), Clock()).report("1")


def test_without_matchups_waits_for_a_score() -> None:
    row = {"roster_id": 1, "matchup_id": None, "points": 0}
    assert not without_matchups([[row], None, ["x"]])
    assert without_matchups([[row], [{**row, "points": 90.5}]])
    pair = {**row, "matchup_id": 1, "points": 90.5}
    assert not without_matchups([[{**row, "points": 90.5}], [pair, {**pair, "roster_id": 2}]])
    # A guillotine league: every team has a matchup number, and no two the same one.
    assert without_matchups([[pair, {**pair, "roster_id": 2, "matchup_id": 2}]])
