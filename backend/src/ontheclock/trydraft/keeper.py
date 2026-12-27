"""When the next try-draft pack is made.

Once a day from 1 July to 15 September, once a week otherwise, and when the season or the pick
models change. It starts only with no live or practice draft in use, looks again before every
board and waits while there is one, rests as long as it worked (about half a CPU) and stays
under the planner's memory ceiling. After an error, or three hours of work (waiting and resting
not counted), it stops, logs once and tries again a day later: the last good pack stays.

What is made so far is kept on disk each minute, so a restart of the server (every deploy is
one) goes on from there, for a day. Without that, a server deployed more often than a pack
takes would work on one for ever and never have it.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import secrets
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

from ontheclock.sessions.planning import MEMORY_CEILING, memory_share
from ontheclock.trydraft.answers import Answers, answers_of
from ontheclock.trydraft.build import PackBuilder, StalePartError
from ontheclock.trydraft.pack import Pack, PackStore, Part

log = logging.getLogger(__name__)

TOOK_TOO_LONG: Final = 3 * 3600.0
RETRY_AFTER: Final = timedelta(days=1)
LOOK_EVERY: Final = 600.0
FIRST_LOOK: Final = 300.0
"""A new server is left alone for a while (it is reading models and projections)."""
BUSY_WAIT: Final = 60.0
KEEP_EVERY: Final = 60.0
"""Seconds between two saves of the part being made: a restart loses at most this much
work (and the step under way)."""
PART_GOOD_FOR: Final = timedelta(days=1)
"""A part older than this is begun again: its numbers are yesterday's."""


class Progress:
    """The part of a pack made before a restart, and where the part so far is kept."""

    def __init__(
        self, store: PackStore, part: Part | None, monotonic: Callable[[], float] = time.monotonic
    ) -> None:
        self.part = part
        self._store = store
        self._monotonic = monotonic
        self._kept_at = monotonic()

    async def keep(self, part: Part) -> None:
        """Save ``part`` if the last save is a while ago. A save that fails (a full
        disk) is logged and the build goes on: only the restart's saving is lost."""
        if self._monotonic() - self._kept_at < KEEP_EVERY:
            return
        self._kept_at = self._monotonic()
        try:
            await asyncio.to_thread(self._store.save_part, part)
        except Exception as exc:
            log.warning("the try-draft part was not kept (%s)", type(exc).__name__)


Make = Callable[[int, str, Callable[[], Awaitable[None]], Progress], Awaitable[Pack]]
"""``(seed, models, between, progress)``: makes a pack, awaiting ``between`` before
every step, going on from ``progress.part`` and keeping what it makes with it."""


def models_fingerprint(folder: Path | None) -> str:
    """Changes when the pick models do (their names, sizes and times)."""
    if folder is None:
        return "none"
    try:
        found = sorted(
            (str(p.relative_to(folder)), s.st_size, s.st_mtime_ns)
            for p in folder.rglob("*")
            if (s := p.stat()) and p.is_file()
        )
    except OSError:
        return "unreadable"
    return hashlib.sha256(repr(found).encode()).hexdigest()[:16]


def builder_make(make: Callable[[Callable[[], Awaitable[None]]], PackBuilder]) -> Make:
    async def run(
        seed: int, models: str, between: Callable[[], Awaitable[None]], progress: Progress
    ) -> Pack:
        return await make(between).build(
            seed=seed, models=models, part=progress.part, keep=progress.keep
        )

    return run


class PackKeeper:
    def __init__(
        self,
        store: PackStore,
        make: Make,
        *,
        busy: Callable[[], bool],
        season: Callable[[], str],
        models: Callable[[], str],
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        memory: Callable[[], float | None] = memory_share,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        limit_seconds: float = TOOK_TOO_LONG,
    ) -> None:
        self.store = store
        self.pack: Pack | None = None
        """The newest good pack, read from disk at the start (:meth:`run`)."""
        self.answers: dict[str, Answers] = {}
        """What the routes hand out, by pack id: the newest pack and the one before,
        so a visit isn't cut off by a new one. Replaced whole, never changed."""
        self.newest_answers: Answers | None = None
        self._make = make
        self._busy = busy
        self._season = season
        self._models = models
        self._now = now
        self._memory = memory
        self._sleep = sleep
        self._monotonic = monotonic
        self._limit = limit_seconds
        self._failed_at: datetime | None = None
        self._failure: str | None = None
        self._rested_from: float | None = None
        self._deadline: asyncio.Timeout | None = None

    async def load(self) -> None:
        def read() -> tuple[Pack | None, list[Answers]]:
            current, before = self.store.current(), self.store.before()
            return current, [answers_of(p) for p in (current, before) if p is not None]

        self.pack, made = await asyncio.to_thread(read)
        self._hand_out(made)

    def _hand_out(self, newest_first: list[Answers]) -> None:
        kept = newest_first[:2]
        self.answers = {a.pack_id: a for a in kept}
        self.newest_answers = kept[0] if kept else None

    def status(self) -> str:
        """The admin line: when the pack was made and how long it took, and why there is
        none (or why the newest try failed)."""
        if self.pack is None:
            return f"none: {self._failure or 'not made yet'}"
        made = f"made {self.pack.made:%Y-%m-%d %H:%M} UTC in {self.pack.took_seconds:.0f} s"
        return made if self._failure is None else f"{made}; last try failed: {self._failure}"

    def due(self) -> bool:
        now = self._now()
        if self._failed_at is not None and now - self._failed_at < RETRY_AFTER:
            return False
        pack = self.pack
        if pack is None or pack.season != self._season() or pack.models != self._models():
            return True
        busy_months = (7, 1) <= (now.month, now.day) <= (9, 15)
        return now - pack.made >= timedelta(days=1 if busy_months else 7)

    async def make_one(self) -> None:
        """One try. Never raises (but for cancellation)."""
        self._rested_from, self._deadline = None, None
        models = self._models()
        part = await asyncio.to_thread(self._usable_part, models)
        seed = secrets.randbits(32) if part is None else part.seed
        progress = Progress(self.store, part, self._monotonic)
        try:
            async with asyncio.timeout(self._limit) as self._deadline:
                pack = await self._make(seed, models, self._between, progress)
            await asyncio.to_thread(self.store.save, pack)
            made = await asyncio.to_thread(answers_of, pack)
        except StalePartError:
            # Not a failed try: the next look begins the pack again, without the part.
            await asyncio.to_thread(self.store.drop_part)
            log.info("the kept try-draft part no longer fits; the pack is begun again")
        except TimeoutError:
            await asyncio.to_thread(self.store.drop_part)
            self._failed("it took too long")
        except Exception as exc:
            # A part could be what broke it: the next try begins again.
            await asyncio.to_thread(self.store.drop_part)
            # /healthz shows the status: the error's type only, its words go to the log.
            self._failed(type(exc).__name__, f"{type(exc).__name__}: {exc}"[:200])
        else:
            await asyncio.to_thread(self.store.drop_part)
            self.pack, self._failed_at, self._failure = pack, None, None
            before = [self.newest_answers] if self.newest_answers is not None else []
            self._hand_out([made, *before])
            log.info("try-draft pack made in %.0f s", pack.took_seconds)

    def _usable_part(self, models: str) -> Part | None:
        """The part a restart cut off, if it is of these models, this season and recent.
        Any other is removed. Blocks: call it off the event loop."""
        part = self.store.part()
        if part is None:
            return None
        age = self._now() - part.started
        fits = (part.models, part.season) == (models, self._season())
        if fits and timedelta(0) <= age <= PART_GOOD_FOR:
            log.info(
                "going on with a try-draft pack: %d boards and %d endings are made",
                len(part.boards),
                len(part.endings),
            )
            return part
        self.store.drop_part()
        return None

    def _failed(self, why: str, detail: str = "") -> None:
        self._failed_at, self._failure = self._now(), why
        log.warning("no new try-draft pack (%s); trying again in a day", detail or why)

    async def _between(self) -> None:
        """Rest as long as the last step worked, then wait for a quiet server. The time
        limit stands still meanwhile: in the busiest weeks a pack takes days, not never."""
        loop = asyncio.get_running_loop()
        deadline = self._deadline
        when = None if deadline is None else deadline.when()
        left = None if when is None else when - loop.time()
        if deadline is not None:
            deadline.reschedule(None)
        if self._rested_from is not None:
            await self._sleep(self._monotonic() - self._rested_from)
        while self._busy() or (self._memory() or 0.0) > MEMORY_CEILING:
            await self._sleep(BUSY_WAIT)
        self._rested_from = self._monotonic()
        if deadline is not None and left is not None:
            deadline.reschedule(loop.time() + left)

    async def run(self) -> None:
        await self.load()
        await self._sleep(FIRST_LOOK)
        while True:
            if self.due() and not self._busy():
                await self.make_one()
            await self._sleep(LOOK_EVERY)
