"""The planner on the live channel: today's advice at once, and again in the planner's
order when the team is on the clock."""

from __future__ import annotations

import asyncio

import pytest

from ontheclock.sessions.advice import AdviceService
from tests.unit.test_channel import room as room
from tests.unit.test_channel_advice import ADVICE, Advised
from tests.unit.test_sessions_advice import draft_season

pytestmark = pytest.mark.timeout(120)


async def test_the_advice_is_sent_again_in_the_planners_order() -> None:
    advised = Advised()
    advised.advice = AdviceService(
        advised.store,
        advised.service,
        ADVICE,
        today=draft_season,
        planner_seconds=60.0,
    )
    advised.channels.advice = advised.advice
    ready = advised.advice.planning.ready
    assert ready is not None
    try:
        # Without a cache (CI) the planner is compiled first: about ten seconds, as long
        # as ``until`` waits below.
        await asyncio.wait_for(asyncio.wrap_future(ready), 90)
        socket = advised.connect({"slot": 1, "advice": True})  # m1 picks first
        await socket.until(
            lambda: any(
                m["advice"]["advice"]["orderedBy"] == "planner" for m in socket.of("advice")
            )
        )
        orders = [m["advice"]["advice"]["orderedBy"] for m in socket.of("advice")]
        assert orders[0] == "advice"  # today's came first and waited for nothing
        assert orders.count("planner") >= 1
    finally:
        await advised.close()
