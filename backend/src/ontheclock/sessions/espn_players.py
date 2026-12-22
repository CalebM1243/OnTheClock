"""Sleeper's player list, kept for matching ESPN players (see
:mod:`ontheclock.adapters.espn.players`).

The list is about 5 MB and Sleeper asks that it be read at most once a day, so it is
read once, kept for ``ttl_seconds`` (a day), and shared by every ESPN draft. A read
that fails is not tried again for ``retry_seconds``: in between, ESPN drafts are
matched by name alone. Only one read runs at a time, however many feeds start
together, and a caller waits for it at most ``wait_seconds``.

Each good read is saved (:mod:`.kept`). After a restart the saved list is used at once
while a fresh one is read. A list under half the size of the one held is a failed read.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.sessions.kept import KeptCopies
from ontheclock.sessions.tasks import looked_at, stop_tasks

log = logging.getLogger(__name__)

PlayersFetch = Callable[[], Awaitable[Any]]


@dataclass(frozen=True, slots=True)
class PlayerListLimits:
    ttl_seconds: float = 24 * 3600.0
    retry_seconds: float = 600.0
    wait_seconds: float = 20.0

    def __post_init__(self) -> None:
        for name in ("ttl_seconds", "retry_seconds", "wait_seconds"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be > 0")


class SleeperPlayerList:
    def __init__(
        self,
        fetch: PlayersFetch | None,
        limits: PlayerListLimits | None = None,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        kept: KeptCopies | None = None,
    ) -> None:
        """``fetch=None``: there is no list; ESPN players are matched by name only."""
        self._fetch = fetch
        self.limits = limits or PlayerListLimits()
        self._monotonic = monotonic
        self._kept = kept or KeptCopies(None)
        self._saving: asyncio.Task[None] | None = None
        self._saved_copy = False
        self._index: SleeperIndex | None = None
        self._read_at: float | None = None
        self._failed_at: float | None = None
        self._reading: asyncio.Task[SleeperIndex] | None = None
        self.reads = 0
        """How many times the list was asked for (for tests and logs)."""

    def _fresh(self) -> bool:
        return self._read_at is not None and (
            self._monotonic() - self._read_at < self.limits.ttl_seconds
        )

    def _resting(self) -> bool:
        return self._failed_at is not None and (
            self._monotonic() - self._failed_at < self.limits.retry_seconds
        )

    def load_kept(self) -> None:
        """Take up the saved list, if any, and start reading a fresh one. Call once, at
        start, before the first request."""
        if self._fetch is None:
            return
        self._index = self._kept.load_players()
        self._saved_copy = self._index is not None
        if self._saved_copy:
            self.index_now()

    def index_now(self) -> SleeperIndex | None:
        """The list as it is held now, without waiting: a read is started in the
        background if the list is missing or a day old, for whoever asks next."""
        idle = self._reading is None or self._reading.done()
        if self._fetch is not None and idle and not self._fresh() and not self._resting():
            self._reading = asyncio.create_task(self._read(self._fetch), name="sleeper-players")
            self._reading.add_done_callback(looked_at)
        return self._index

    async def index(self) -> SleeperIndex | None:
        """The list as an index, read if it is missing or a day old. ``None`` if it
        can't be had right now (the last one is kept and used while a new read fails)."""
        if self._fetch is None or self._fresh() or self._resting():
            return self._index
        if self._saved_copy:
            return self.index_now()  # a saved list is not worth waiting to replace
        if self._reading is None or self._reading.done():
            self._reading = asyncio.create_task(self._read(self._fetch), name="sleeper-players")
            self._reading.add_done_callback(looked_at)
        try:
            async with asyncio.timeout(self.limits.wait_seconds):
                return await asyncio.shield(self._reading)
        except TimeoutError:
            log.warning("Sleeper's player list is taking long; matching ESPN players by name")
            return self._index
        except Exception as exc:  # the list is a help, never the reason a feed fails
            log.warning("Sleeper's player list could not be read (%s)", type(exc).__name__)
            return self._index

    async def _read(self, fetch: PlayersFetch) -> SleeperIndex:
        self.reads += 1
        try:
            payload = await fetch()
            index = await asyncio.to_thread(SleeperIndex.from_payload, payload)
            if self._index is not None and len(index) < len(self._index) / 2:
                raise ValueError("far fewer players than the last good read")
        except BaseException:
            self._failed_at = self._monotonic()
            raise
        self._index, self._read_at, self._failed_at = index, self._monotonic(), None
        self._saved_copy = False
        if len(index):
            self._saving = asyncio.create_task(
                asyncio.to_thread(self._kept.save_players, index, datetime.now(UTC))
            )
            self._saving.add_done_callback(looked_at)
        log.info("Sleeper's player list read: %d players", len(index))
        return index

    async def close(self) -> None:
        reading, self._reading = self._reading, None
        if reading is not None and not reading.done():
            await stop_tasks(reading)
        if self._saving is not None:
            await asyncio.gather(self._saving, return_exceptions=True)
