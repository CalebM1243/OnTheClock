"""Stopping background tasks: everything given ends, and a cancellation of the task
that does the stopping is neither swallowed nor swapped for a child's."""

from __future__ import annotations

import asyncio
import contextlib
import gc
from typing import Any

import pytest

from ontheclock.sessions.tasks import stop_tasks


async def _for_ever() -> None:
    await asyncio.Event().wait()


async def _stops_when_let(go: asyncio.Event, patience: int = 5) -> str:
    """Takes its time to stop: it ends when ``go`` is set, and not as cancelled.

    (It gives way after a few cancellations, so a failing test cannot leave a task
    behind that nothing can end.)
    """
    for _ in range(patience):
        with contextlib.suppress(asyncio.CancelledError):
            await go.wait()
            return "tidied up"
    await go.wait()
    return "tidied up"


async def _fails_when_stopped() -> None:
    try:
        await asyncio.Event().wait()
    finally:
        raise RuntimeError("could not even stop properly")


async def _started(*tasks: asyncio.Task[Any]) -> None:
    for _ in range(3):
        await asyncio.sleep(0)
    assert not any(task.done() for task in tasks)


async def test_every_task_is_over_however_it_ends() -> None:
    lost: list[dict[str, Any]] = []
    asyncio.get_running_loop().set_exception_handler(lambda _loop, context: lost.append(context))
    waiting = asyncio.create_task(_for_ever())
    go = asyncio.Event()
    slow = asyncio.create_task(_stops_when_let(go))
    failing = asyncio.create_task(_fails_when_stopped())
    finished = asyncio.create_task(asyncio.sleep(0, "done before"))
    await _started(waiting, slow, failing)
    asyncio.get_running_loop().call_later(0.01, go.set)
    async with asyncio.timeout(2.0):
        await stop_tasks(waiting, None, slow, failing, finished)
    assert waiting.cancelled()
    assert slow.result() == "tidied up"
    assert finished.result() == "done before"
    # The failure has been looked at: when the task is thrown away, the loop has
    # nothing to report as "never retrieved".
    del failing
    gc.collect()
    await asyncio.sleep(0)
    assert lost == []


async def test_stopping_nothing_is_fine() -> None:
    async with asyncio.timeout(2.0):
        await stop_tasks()
        await stop_tasks(None, None)


async def test_a_cancellation_while_stopping_comes_out_as_it_was_sent() -> None:
    # The case that made the websocket tests fail now and then: the connection is
    # cancelled, starts stopping its own tasks, and is cancelled again while it waits
    # for them. The second cancellation must come out with its own message (anyio's
    # cancel scopes look for theirs), not as one of the children's.
    go = asyncio.Event()
    child = asyncio.create_task(_stops_when_let(go))
    try:
        await _started(child)
        stopping = asyncio.create_task(stop_tasks(child))
        await asyncio.sleep(0)  # the child has been cancelled and is being waited for
        assert not stopping.done()
        stopping.cancel("the canceller's own words")
        await asyncio.wait([stopping], timeout=1.0)
        assert stopping.cancelled(), "the cancellation was swallowed"
        with pytest.raises(asyncio.CancelledError) as caught:
            await stopping
        assert caught.value.args == ("the canceller's own words",)
        assert not child.done()
    finally:
        go.set()
    # What was being stopped still ends by itself.
    async with asyncio.timeout(2.0):
        assert await child == "tidied up"


async def test_a_cancellation_while_stopping_is_not_swallowed() -> None:
    # A timeout around a stop that takes too long must still be a timeout.
    go = asyncio.Event()
    stubborn = asyncio.create_task(_stops_when_let(go))

    async def stop_in_time() -> None:
        async with asyncio.timeout(0.01):
            await stop_tasks(stubborn)

    try:
        await _started(stubborn)
        stopping = asyncio.create_task(stop_in_time())
        await asyncio.wait([stopping], timeout=1.0)
        assert stopping.done(), "the timeout was swallowed"
        assert isinstance(stopping.exception(), TimeoutError)
        assert not stubborn.done()
    finally:
        go.set()
    async with asyncio.timeout(2.0):
        assert await stubborn == "tidied up"
