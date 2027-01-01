"""Who gets a free worker first: the person whose pick is nearest.

Pick odds and advice are worked out by a few workers. While they keep up, the order they
take requests in doesn't matter. On a busy draft evening it decides everything: served in
the order they came, everyone waits for everyone, and the person on the clock gets his
advice after his pick is gone (load test of 25 December 2026: 100 drafts on one CPU, half
the ESPN turns waited over 10 s, some 3 minutes). So a free worker goes to the waiting
request whose team picks soonest, worked out when the worker is free (the board moves while
they wait), and a full queue gives up its least urgent request for a more urgent one.

A final answer (the whole-draft planner's, :mod:`.planning`) is worked out on a thread of
its own, and odds and advice for teams far from their turn would take the processor from
it. So while one is wanted a gate is *held*: a free place goes only to a request at most
:data:`NEAR` picks from its turn, and the rest wait for it to end.

Fair turns between accounts: among requests equally near, the account with the fewest
running goes first, then the one served longest ago; a full queue puts off a request of
the account with the most waiting. So that nobody far from their turn waits for ever,
one who has waited :data:`LONG_WAIT` seconds or more (of those, the account served longest
ago) gets every :data:`EVERY`-th place while no gate is held, and while one is held a
free place at most once in :data:`HELD_EVERY` seconds, also when somebody near waits.
"""

from __future__ import annotations

import asyncio
import time
from collections import Counter, OrderedDict
from collections.abc import Callable, Collection
from itertools import count
from typing import Any, NamedTuple, Protocol

from ontheclock.domain.enums import DraftType
from ontheclock.engine import DraftEngine

NO_MORE_PICKS = 10_000
NEAR = 1
"""While a gate is held, the most picks away a team may be and still get a free place."""
EVERY = 5
LONG_WAIT = 6.0
"""Below the 10 s a request for odds or advice waits before it gives up its place
(``prediction_timeout_seconds``, ``advice_timeout_seconds``), or it would never count."""
HELD_EVERY = 5.0
RECENT = 1000
"""How many accounts a gate remembers the last turn of."""


def picks_away(engine: DraftEngine, manager_id: str) -> int:
    """How many picks other teams make before ``manager_id``'s next one: 0 is on the clock.
    0 too where nobody can say: an auction (anyone may bid now), an order not set yet."""
    if engine.context.settings.draft_type is DraftType.AUCTION or not engine.has_pick_order:
        return 0
    for away, pick in enumerate(engine.remaining_picks()):
        if pick.manager_id == manager_id:
            return away
    return NO_MORE_PICKS


class _Waiter(NamedTuple):
    urgency: Callable[[], int]
    who: str | None
    since: float
    future: asyncio.Future[None]


class UrgentGate:
    """Lets ``places`` through at once; the rest wait, the most urgent first (the lowest
    ``urgency()`` when a place comes free), then by account (see the module docstring),
    the oldest among equals. ``who`` is the account or address asking (``None``: nobody
    in particular, all of them counted as one). While ``held()`` says so, only a request
    at most :data:`NEAR` picks away gets a free place; whoever says it must call
    :meth:`wake` when that ends."""

    def __init__(
        self,
        places: int,
        held: Callable[[], bool] | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.held = held
        self._clock = clock
        self._free = places
        self._waiting: dict[int, _Waiter] = {}
        self._numbers = count()
        self._running: Counter[str | None] = Counter()
        self._served: OrderedDict[str | None, int] = OrderedDict()
        """The turn each account last got a place on, the latest last."""
        self._turns = 0
        self._passed_at = float("-inf")
        """When one who had waited long last got a place through a hold."""

    async def acquire(self, urgency: Callable[[], int], who: str | None = None) -> None:
        number = next(self._numbers)
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waiting[number] = _Waiter(urgency, who, self._clock(), future)
        # Also lets through whoever waits and has come near since it was last looked at.
        self.wake()
        try:
            await future
        except asyncio.CancelledError:
            if future.done() and not future.cancelled():
                self.release(who)  # it was given a place as it was cancelled: pass it on
            raise
        finally:
            self._waiting.pop(number, None)

    def release(self, who: str | None = None) -> None:
        self._free += 1
        self._running[who] -= 1
        if self._running[who] <= 0:
            del self._running[who]
        self.wake()

    def wake(self) -> None:
        """Hand out the free places, as far as they may go now."""
        while self._free > 0:
            waiter = self._next()
            if waiter is None:
                return
            self._free -= 1
            self._turns += 1
            self._running[waiter.who] += 1
            self._served[waiter.who] = self._turns
            self._served.move_to_end(waiter.who)
            while len(self._served) > RECENT:
                self._served.popitem(last=False)
            waiter.future.set_result(None)

    def _next(self) -> _Waiter | None:
        """Who the next free place goes to; ``None``: nobody may have it now."""
        ready = [(n, w) for n, w in self._waiting.items() if not w.future.done()]
        if not ready:
            return None
        held = self.held is not None and self.held()
        now = self._clock()
        turn = now - self._passed_at >= HELD_EVERY if held else (self._turns + 1) % EVERY == 0
        if turn:
            # Through a hold only for one who is kept out by it.
            long = [
                (self._served.get(w.who, 0), n, w)
                for n, w in ready
                if now - w.since >= LONG_WAIT and (not held or w.urgency() > NEAR)
            ]
            if long:
                if held:
                    self._passed_at = now
                return min(long)[2]
        away, _running, _served, _number, waiter = min(
            (w.urgency(), self._running[w.who], self._served.get(w.who, 0), n, w) for n, w in ready
        )
        return waiter if not held or away <= NEAR else None


class Job(Protocol):
    """A calculation as the services keep them."""

    put_off: bool
    """Its place in the queue went to a more urgent one."""

    @property
    def client(self) -> str | None: ...

    @property
    def has_worker(self) -> bool: ...

    @property
    def urgency(self) -> Callable[[], int]: ...

    @property
    def task(self) -> asyncio.Task[Any]: ...


def make_room(
    jobs: Collection[Job], capacity: int, urgency: Callable[[], int], client: str | None = None
) -> Callable[[], None] | None:
    """Whether one more job of this urgency, of ``client``, may join ``jobs``: ``None``
    when they are at ``capacity`` and none that waits is less urgent, or as urgent and of
    an account with more waiting (the new one counted). Else what to call when it joins:
    it puts off the one if there was no room."""
    active = [job for job in jobs if not job.task.done() and not job.task.cancelling()]
    if len(active) < capacity:
        return lambda: None
    waiting = [job for job in active if not job.has_worker]
    if not waiting:
        return None
    load = Counter(job.client for job in waiting)
    last = max(waiting, key=lambda job: (job.urgency(), load[job.client]))
    if (last.urgency(), load[last.client]) <= (urgency(), load[client] + 1):
        return None

    def put_off() -> None:
        last.put_off = True
        last.task.cancel()

    return put_off
