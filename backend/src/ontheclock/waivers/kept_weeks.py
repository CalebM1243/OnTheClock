"""A few weeks' rows from Sleeper, kept a while and shared by everyone who asks.

Whoever asks for a week that is kept never waits for someone else's read of another week.
Two who ask for the same week while it is read share that one read.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable, Coroutine
from typing import Any

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.shared_read import SharedReads

Rows = list[SleeperStatRow]


class KeptWeeks:
    """At most ``most`` weeks; the one unasked for the longest goes first."""

    def __init__(self, most: int, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._most = most
        self._monotonic = monotonic
        self._kept: OrderedDict[tuple[int, int], tuple[float, Rows]] = OrderedDict()
        self._reads = SharedReads[Rows]()

    async def get(
        self,
        season: int,
        week: int,
        seconds: float,
        read: Callable[[], Coroutine[Any, Any, Rows]],
    ) -> Rows:
        """The week's rows, read again when older than ``seconds``. What ``read`` raises
        goes to everyone who waits for it; the rows kept before stay (:meth:`held`)."""
        key = (season, week)
        found = self._kept.get(key)
        if found is not None and self._monotonic() - found[0] < seconds:
            self._kept.move_to_end(key)
            return found[1]

        async def reading() -> Rows:
            rows = await read()
            self._kept[key] = (self._monotonic(), rows)
            self._kept.move_to_end(key)
            while len(self._kept) > self._most:
                self._kept.popitem(last=False)
            return rows

        return await self._reads.get(f"{season}/{week}", reading)

    def held(self, season: int, week: int) -> Rows | None:
        """What is kept of the week, however old."""
        found = self._kept.get((season, week))
        return None if found is None else found[1]
