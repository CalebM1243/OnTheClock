"""Stopping background tasks."""

from __future__ import annotations

import asyncio
from typing import Any


async def stop_tasks(*tasks: asyncio.Task[Any] | None) -> None:
    """Cancel tasks and wait until they are over, whatever way each one ends.

    If the task that waits here is cancelled itself while it waits, that
    cancellation comes out of this call as it was sent, message and all, and the
    stopped tasks finish on their own.

    The two usual ways of writing this both get that case wrong. ``asyncio.gather``
    hands the waiting task one of the children's cancellations in place of its own, so
    the canceller's message is lost; anyio's cancel scopes (Starlette runs on them)
    look for theirs and take a cancellation without it for somebody else's.
    ``suppress(CancelledError)`` around ``await task`` swallows the waiting task's own
    cancellation along with the child's, so a timeout or a shutdown is missed.
    """
    live = [task for task in tasks if task is not None]
    for task in live:
        task.add_done_callback(looked_at)
        task.cancel()
    if live:
        await asyncio.wait(live)


def looked_at(task: asyncio.Task[Any]) -> None:
    """Mark a finished task's outcome as seen, so that a failure nobody waited for is not
    reported by the loop as lost (or logged twice). As a done-callback on a task whose
    result is shared or dropped: whoever needs the result awaits the task and gets it."""
    if not task.cancelled():
        task.exception()
