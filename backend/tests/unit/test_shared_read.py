"""One read shared by everyone who asks for a league while it runs."""

from __future__ import annotations

import asyncio

import pytest

from ontheclock.shared_read import SharedReads


class Reader:
    def __init__(self) -> None:
        self.release = asyncio.Event()
        self.started = 0
        self.error: Exception | None = None

    async def __call__(self) -> int:
        self.started += 1
        await self.release.wait()
        if self.error is not None:
            raise self.error
        return self.started


async def test_nobody_gets_the_cancellation_of_the_one_who_asked_first() -> None:
    reads, reader = SharedReads[int](), Reader()

    async def with_a_limit() -> None:
        async with asyncio.timeout(0.01):
            await reads.get("1", reader)

    first = asyncio.create_task(with_a_limit())
    await asyncio.sleep(0)
    second = asyncio.create_task(reads.get("1", reader))
    with pytest.raises(TimeoutError):
        await first
    reader.release.set()
    assert await asyncio.wait_for(second, 5) == 1


async def test_a_read_nobody_waits_for_any_more_is_finished_and_the_next_starts_afresh() -> None:
    reads, reader = SharedReads[int](), Reader()
    alone = asyncio.create_task(reads.get("1", reader))
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    alone.cancel()
    with pytest.raises(asyncio.CancelledError):
        await alone
    joined = asyncio.create_task(reads.get("1", reader))
    await asyncio.sleep(0)
    reader.release.set()
    assert await joined == 1
    assert await reads.get("1", reader) == 2


async def test_an_error_goes_to_all_and_is_not_kept() -> None:
    reads, reader = SharedReads[int](), Reader()
    reader.error = ValueError("no such league")
    reader.release.set()
    found = await asyncio.gather(
        reads.get("1", reader), reads.get("1", reader), return_exceptions=True
    )
    assert [type(x) for x in found] == [ValueError, ValueError]
    assert reader.started == 1
    reader.error = None
    assert await reads.get("1", reader) == 2


async def test_leagues_do_not_share() -> None:
    reads, reader = SharedReads[int](), Reader()
    reader.release.set()
    found = await asyncio.gather(reads.get("1", reader), reads.get("2", reader))
    assert len(found) == reader.started == 2
