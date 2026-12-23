"""Turns for the league calculations that run on a thread (waiver advice for an ESPN
league, docs/WAIVERS.md).

A big league takes a while, and the server's threads are shared by every page and
account. So one account works out one league at a time, the server :data:`MAX_AT_ONCE`,
and the rest wait here, where waiting costs no thread. An account with
:data:`MAX_PER_ACCOUNT` already running or waiting is told to try again.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Callable
from typing import Any
from weakref import WeakValueDictionary

from fastapi import FastAPI, HTTPException

from ontheclock.sessions.tasks import looked_at

MAX_AT_ONCE = 2
MAX_PER_ACCOUNT = 6


class TooManyWaiting(HTTPException):
    """The account has :data:`MAX_PER_ACCOUNT` calculations running or waiting."""

    def __init__(self) -> None:
        super().__init__(
            status_code=429,
            detail="Your other leagues are still being worked out. Try again in a minute.",
            headers={"Retry-After": "30"},
        )


class Turns:
    def __init__(self, at_once: int = MAX_AT_ONCE, per_account: int = MAX_PER_ACCOUNT) -> None:
        self._slots = asyncio.Semaphore(at_once)
        self._per_account = per_account
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        self._held: Counter[str] = Counter()
        self._tasks: set[asyncio.Task[Any]] = set()

    async def run[**P, T](
        self, caller: str, work: Callable[P, T], *args: P.args, **kwargs: P.kwargs
    ) -> T:
        """``work`` on a thread when it is ``caller``'s turn; :class:`TooManyWaiting`
        (a 429) when the caller has too many already. A request given up on
        keeps its turn until its thread is done."""
        if self._held[caller] >= self._per_account:
            raise TooManyWaiting
        self._held[caller] += 1

        async def turn() -> T:
            try:
                lock = self._locks.get(caller)
                if lock is None:
                    lock = self._locks[caller] = asyncio.Lock()
                async with lock, self._slots:
                    return await asyncio.to_thread(work, *args, **kwargs)
            finally:
                self._held[caller] -= 1
                if not self._held[caller]:
                    del self._held[caller]

        task = asyncio.create_task(turn(), name="league-turn")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        task.add_done_callback(looked_at)
        return await asyncio.shield(task)


def turns_of(app: FastAPI) -> Turns:
    turns: Turns | None = getattr(app.state, "league_turns", None)
    if turns is None:
        turns = app.state.league_turns = Turns()
    return turns
