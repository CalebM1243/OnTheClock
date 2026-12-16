"""A practice draft's source: every event kept, replayed, and the end said once."""

from __future__ import annotations

import asyncio

from ontheclock.domain.enums import DraftStatus
from ontheclock.domain.events import ContextLoaded, DraftEvent, PickMade, StatusChanged
from ontheclock.practice.source import PracticeSource
from tests.factories import make_context, make_pick


async def everything(source: PracticeSource) -> list[DraftEvent]:
    return [event async for event in source.events()]


async def test_a_pick_is_not_the_last_unless_said() -> None:
    context = make_context(teams=2, rounds=1)
    source = PracticeSource(context)
    assert source.synced
    await source.wait_synced()
    assert await source.load_context() is context
    source.add(make_pick(context, 1, "a"))
    assert await source.fetch_picks(context) == [make_pick(context, 1, "a")]
    reader = asyncio.create_task(everything(source))
    await asyncio.sleep(0.01)
    assert not reader.done(), "one pick of two: the draft goes on"
    source.add(make_pick(context, 2, "b"), last=True)
    events = await asyncio.wait_for(reader, 1)
    assert [type(e) for e in events] == [ContextLoaded, PickMade, PickMade, StatusChanged]
    end = events[-1]
    assert isinstance(end, StatusChanged)
    assert (end.previous, end.current) == (DraftStatus.DRAFTING, DraftStatus.COMPLETE)


async def test_the_end_is_said_once_and_a_closed_source_says_nothing_more() -> None:
    context = make_context(teams=2, rounds=2)
    source = PracticeSource(context)
    source.add(make_pick(context, 1, "a"), last=True)
    source.add(make_pick(context, 2, "b"), last=True)
    events = await asyncio.wait_for(everything(source), 1)
    assert [type(e) for e in events] == [ContextLoaded, PickMade, StatusChanged, PickMade]
    closed = PracticeSource(context)
    closed.close()
    assert [type(e) for e in await asyncio.wait_for(everything(closed), 1)] == [ContextLoaded]
