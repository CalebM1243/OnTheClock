"""Weeks of rows kept for everyone: who waits for whom, how many, and for how long."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from ontheclock.waivers.kept_weeks import KeptWeeks

SEASON = 2026


class Weeks:
    """A made-up Sleeper: counts its reads, and holds those of a week in ``slow``."""

    def __init__(self, most: int = 3) -> None:
        self.now = 0.0
        self.kept = KeptWeeks(most, monotonic=lambda: self.now)
        self.read: list[int] = []
        self.slow: dict[int, asyncio.Event] = {}
        self.error: Exception | None = None

    async def get(self, week: int, seconds: float = 60.0) -> Any:
        async def read() -> Any:
            self.read.append(week)
            if week in self.slow:
                await self.slow[week].wait()
            if self.error is not None:
                raise self.error
            return [f"{week} at {self.now:.0f}"]

        return await asyncio.wait_for(self.kept.get(SEASON, week, seconds, read), 5)


async def test_a_kept_week_does_not_wait_for_another_ones_read() -> None:
    weeks = Weeks()
    await weeks.get(16)
    weeks.slow[3] = asyncio.Event()
    other = asyncio.create_task(weeks.get(3))
    await asyncio.sleep(0)
    assert await asyncio.wait_for(weeks.get(16), 0.5) == ["16 at 0"]
    assert await asyncio.wait_for(weeks.get(5), 0.5) == ["5 at 0"]  # nor does another read
    assert not other.done()
    weeks.slow[3].set()
    assert await other == ["3 at 0"]


async def test_two_who_ask_for_one_week_share_its_read() -> None:
    weeks = Weeks()
    weeks.slow[3] = asyncio.Event()
    asked = [asyncio.create_task(weeks.get(3)) for _ in range(4)]
    await asyncio.sleep(0)
    weeks.slow[3].set()
    assert await asyncio.gather(*asked) == [["3 at 0"]] * 4
    assert weeks.read == [3]


async def test_a_week_is_read_again_once_it_is_too_old_for_the_asker() -> None:
    weeks = Weeks()
    await weeks.get(3)
    weeks.now = 40.0
    assert await weeks.get(3) == ["3 at 0"]
    assert await weeks.get(3, seconds=30.0) == ["3 at 40"]
    assert weeks.read == [3, 3]


async def test_the_week_everyone_asks_for_stays_while_the_others_go() -> None:
    weeks = Weeks(most=3)
    await weeks.get(16)
    for week in range(1, 12):
        await weeks.get(week)
        await weeks.get(16)
    assert weeks.read.count(16) == 1
    assert [w for w in range(1, 19) if weeks.kept.held(SEASON, w) is not None] == [10, 11, 16]


async def test_a_failed_read_leaves_what_was_kept() -> None:
    weeks = Weeks()
    await weeks.get(3)
    weeks.now, weeks.error = 100.0, ValueError("no answer")
    with pytest.raises(ValueError, match="no answer"):
        await weeks.get(3)
    kept: Any = weeks.kept.held(SEASON, 3)
    assert kept == ["3 at 0"]
    assert weeks.kept.held(SEASON, 4) is None
    weeks.error = None
    assert await weeks.get(3) == ["3 at 100"]
