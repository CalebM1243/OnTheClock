"""One read of a league for everyone who asks for it while it runs.

The read is a task of its own and belongs to no caller. One that goes away (a phone alert
or an assistant's question past its time limit) neither stops the read for the others nor
hands them its own cancellation, which would end the phone alerts' loop.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any

from ontheclock.sessions.tasks import looked_at


class SharedReads[T]:
    def __init__(self) -> None:
        self._running: dict[str, asyncio.Task[T]] = {}

    async def get(self, key: str, read: Callable[[], Coroutine[Any, Any, T]]) -> T:
        """What ``read`` gives; joined, not started again, while one for ``key`` runs. An
        error goes to everyone waiting and isn't kept."""
        task = self._running.get(key)
        if task is None:
            task = asyncio.create_task(read(), name="shared-read")
            self._running[key] = task
            task.add_done_callback(looked_at)
            task.add_done_callback(lambda _: self._running.pop(key, None))
        return await asyncio.shield(task)
