"""A practice draft as a :class:`~ontheclock.adapters.base.DraftSource`.

Nothing is read from a platform: the practice draft (see :mod:`.drafts`) adds picks as
they are made, by the person and by the computer seats, and the hub follows them like
any other draft, so the live channel, the pick odds, the advice and the draft report all
work on it unchanged.

The source keeps every event in order, and each :meth:`events` call replays them from
the start before following. That lets the hub drop an idle session (and the person come
back to the same draft) without the draft being lost: the practice draft, not the hub's
session, is what holds the board.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from ontheclock.domain.enums import DraftStatus
from ontheclock.domain.events import (
    AuctionBlockChanged,
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    StatusChanged,
)
from ontheclock.domain.models import DraftContext, DraftPick, PlayerRef


class PracticeSource:
    players: tuple[PlayerRef, ...] = ()
    """The names behind the ids of a kept player who costs no pick (the hub's board knows
    him by id alone)."""

    def __init__(self, context: DraftContext) -> None:
        self.context = context
        self._log: list[DraftEvent] = [ContextLoaded(context=context)]
        self._wake = asyncio.Event()
        self._done = False

    @property
    def synced(self) -> bool:
        return True

    async def wait_synced(self) -> None:
        return None

    async def load_context(self) -> DraftContext:
        return self.context

    async def fetch_picks(self, context: DraftContext) -> list[DraftPick]:
        del context
        picks: dict[int, DraftPick] = {}
        for event in self._log:
            if isinstance(event, PickMade):
                picks[event.pick.pick_no] = event.pick
            elif isinstance(event, PicksInvalidated):
                picks = {n: p for n, p in picks.items() if n < event.from_pick_no}
        return [picks[n] for n in sorted(picks)]

    def add(self, pick: DraftPick, *, last: bool = False) -> None:
        """One more pick, in pick order. ``last``: the board is full."""
        self._log.append(PickMade(pick=pick))
        if last and not self._done:
            # The board is full: the draft is over, as a platform would say.
            self._log.append(
                StatusChanged(previous=DraftStatus.DRAFTING, current=DraftStatus.COMPLETE)
            )
        self._done = self._done or last
        self._poke()

    def invalidate(self, from_pick_no: int) -> None:
        """Picks from ``from_pick_no`` on were taken back (a by-hand draft's undo); a
        consumer that replays the log drops them as it does for a platform's."""
        self._log.append(PicksInvalidated(from_pick_no=from_pick_no))
        self._poke()

    def block(self, event: AuctionBlockChanged) -> None:
        """In an auction: who is up for bids now (the panel's auction card follows it)."""
        self._log.append(event)
        self._poke()

    def close(self) -> None:
        """No more picks will come (the practice draft was ended)."""
        self._done = True
        self._poke()

    def _poke(self) -> None:
        wake, self._wake = self._wake, asyncio.Event()
        wake.set()

    async def events(self) -> AsyncIterator[DraftEvent]:
        seen = 0
        while True:
            wake = self._wake  # taken before the look, so a pick in between is not missed
            while seen < len(self._log):
                yield self._log[seen]
                seen += 1
            if self._done:
                return
            await wake.wait()
