"""The event loop's clock, moved by hand, for tests of time limits.

A test that gives a run a tiny real time budget counts on the machine's speed: on a busy
runner less fits in it, and the check fails by chance (issue #1934). Under this clock work
takes no time at all, work on a thread included. Time moves only when every task waits
for a timer, and then straight to the next one, so a sleep or a time limit ends in the
same order on any machine.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

import pytest

START = 1000.0


@pytest.fixture
def hand_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """For every event loop of the test, the ones ``asyncio.run`` makes included."""
    loop_class: Any = asyncio.BaseEventLoop
    run_once, on_thread = loop_class._run_once, loop_class.run_in_executor
    join_threads = loop_class.shutdown_default_executor
    now = START
    threads = 0

    def done(_: asyncio.Future[Any]) -> None:
        nonlocal threads
        threads -= 1

    def run_in_executor(loop: Any, executor: Any, func: Callable[..., Any], *args: Any) -> Any:
        nonlocal threads
        threads += 1
        future = on_thread(loop, executor, func, *args)
        future.add_done_callback(done)
        return future

    async def shutdown(loop: Any, timeout: float | None = None) -> None:  # noqa: ASYNC109
        # Joins the threads on one of its own, under a time limit: that one counts too.
        nonlocal threads
        threads += 1
        try:
            await join_threads(loop, timeout)
        finally:
            threads -= 1

    def step(loop: Any) -> None:
        nonlocal now
        if not loop._ready and not threads and not loop._stopping:
            ahead = [timer.when() for timer in loop._scheduled if not timer.cancelled()]
            if ahead:
                now = max(now, min(ahead))
        run_once(loop)

    monkeypatch.setattr(loop_class, "time", lambda _: now)
    monkeypatch.setattr(loop_class, "run_in_executor", run_in_executor)
    monkeypatch.setattr(loop_class, "shutdown_default_executor", shutdown)
    monkeypatch.setattr(loop_class, "_run_once", step)
