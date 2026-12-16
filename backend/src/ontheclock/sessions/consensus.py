"""Expert consensus ranks for live advice: read once a day, never in a draft's way.

The ranks only refine Sleeper's projections (:mod:`ontheclock.valuation.blend`), so
everything here fails soft: a read that fails, hangs past its timeout or returns
garbage leaves the projections as Sleeper's alone (or keeps the last good ranks), and
the next try waits :attr:`ConsensusSource.retry_seconds`. Reads are shared: whoever
asks first starts one, and everyone else waits on that same read.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

import httpx

from ontheclock.adapters.consensus import (
    ECR_URL,
    IDS_URL,
    MAX_BYTES,
    ConsensusRanks,
    consensus_ranks,
    sleeper_ids,
)
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.valuation.blend import DEFAULT_WEIGHT, SOURCE_NAME, blend_rows

log = logging.getLogger(__name__)

FetchFiles = Callable[[], Awaitable[tuple[bytes, bytes]]]
"""Reads the rankings file and the id map (in that order)."""

ProjectionFetch = Callable[[str], Awaitable[list[SleeperStatRow]]]


async def _download(client: httpx.AsyncClient, url: str) -> bytes:
    async with client.stream("GET", url) as response:
        response.raise_for_status()
        body = bytearray()
        async for chunk in response.aiter_bytes():
            body.extend(chunk)
            if len(body) > MAX_BYTES:
                raise ValueError("file too large")
        return bytes(body)


def http_fetch(timeout_seconds: float = 20.0) -> FetchFiles:
    """Reads both files from GitHub's raw file host."""

    async def fetch() -> tuple[bytes, bytes]:
        async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
            return await _download(client, ECR_URL), await _download(client, IDS_URL)

    return fetch


class ConsensusSource:
    """The newest consensus ranks, re-read every ``refresh_seconds``."""

    def __init__(
        self,
        fetch: FetchFiles,
        *,
        refresh_seconds: float = 24 * 3600,
        retry_seconds: float = 3600,
        timeout_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._fetch = fetch
        self.refresh_seconds = refresh_seconds
        self.retry_seconds = retry_seconds
        self.timeout_seconds = timeout_seconds
        self._clock = clock
        self._held: ConsensusRanks | None = None
        self._read_at: float | None = None
        self._failed_at: float | None = None
        self._reading: asyncio.Task[ConsensusRanks | None] | None = None
        self.reads = 0

    async def ranks(self) -> ConsensusRanks | None:
        """The ranks to use now, or ``None`` if there are none. Never raises."""
        now = self._clock()
        if self._read_at is not None and now - self._read_at < self.refresh_seconds:
            return self._held
        if self._failed_at is not None and now - self._failed_at < self.retry_seconds:
            return self._held
        if self._reading is None:
            self._reading = asyncio.create_task(self._read(), name="consensus-ranks")
        try:
            return await asyncio.shield(self._reading)
        except Exception:  # pragma: no cover - _read catches everything
            return self._held

    async def _read(self) -> ConsensusRanks | None:
        self.reads += 1
        try:
            ecr, ids = await asyncio.wait_for(self._fetch(), self.timeout_seconds)
            ranks = await asyncio.to_thread(lambda: consensus_ranks(ecr, sleeper_ids(ids)))
        except Exception as exc:  # the source is optional: any failure means "without it"
            self._failed_at = self._clock()
            log.warning("consensus ranks could not be read (%s)", type(exc).__name__)
            return self._held
        finally:
            self._reading = None
        self._held, self._read_at, self._failed_at = ranks, self._clock(), None
        log.info("consensus ranks read: %d players, scraped %s", len(ranks.ranks), ranks.scraped)
        return ranks


def blended_fetch(
    fetch: ProjectionFetch, source: ConsensusSource, weight: float = DEFAULT_WEIGHT
) -> ProjectionFetch:
    """``fetch`` with its rows blended with the consensus ranks when there are any.

    Blended rows name the blend in ``company`` (the payload's source, shown with the
    advice), so the panel can say where the projections came from.
    """

    async def read(season: str) -> list[SleeperStatRow]:
        rows = await fetch(season)
        ranks = await source.ranks()
        if ranks is None:
            return rows
        try:
            result = await asyncio.to_thread(blend_rows, rows, ranks.ranks, weight)
        except Exception as exc:  # a blend fault must not cost the projections
            log.warning("projection blend failed (%s); using Sleeper's alone", type(exc).__name__)
            return rows
        if result.blended == 0:
            return rows
        label = blend_label(weight)
        return [
            row.model_copy(update={"company": f"{row.company or 'Sleeper'} + {label}"})
            for row in result.rows
        ]

    return read


def blend_label(weight: float) -> str:
    return f"{SOURCE_NAME} ({round(weight * 100)}%)"
