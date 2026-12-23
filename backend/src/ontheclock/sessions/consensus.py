"""Expert consensus ranks for draft advice: read daily, never in a draft's way.

The ranks only refine Sleeper's projections (:mod:`ontheclock.valuation.blend`), so
everything here fails soft. Nobody waits for a read: advice uses the last good ranking
while a new one is read behind it, and Sleeper's numbers alone while there is none. A
read that fails, takes longer than its timeout or returns garbage keeps the last good
ranking, and the next try waits :attr:`ConsensusSource.retry_seconds`.

Only the numbers a draft is advised on are mixed (:meth:`ExpertMix.mixed`). The rows
the server holds and saves stay Sleeper's own, so what reads the store directly
(league pages, the saved copies, the 2027 test's files) never sees the mix.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date

import httpx

from ontheclock.adapters.consensus import (
    ECR_URL,
    IDS_URL,
    MAX_BYTES,
    Snapshot,
    consensus_ranks,
)
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.domain.models import DomainModel
from ontheclock.sessions.tasks import looked_at, stop_tasks
from ontheclock.valuation.blend import DEFAULT_WEIGHT, blend_rows

log = logging.getLogger(__name__)

FetchFiles = Callable[[], Awaitable[tuple[bytes, bytes]]]
"""Reads the rankings file and the id map (in that order)."""

MAX_AGE_DAYS = 14
"""An older ranking is not used."""

NOT_READ = "they have not been read"
TOO_OLD = f"the newest are more than {MAX_AGE_DAYS} days old"
OTHER_SEASON = "they are for another season"
NOT_PROJECTED = "this season's projections are not out yet"
NONE_MATCHED = "they match no projected player"


class ExpertRanksUsed(DomainModel):
    """Whether expert ranks are mixed into the projections behind an advice."""

    used: bool
    weight: float
    scraped: date | None = None
    """The date of the ranking held."""
    reason: str | None = None
    """Why they are not used."""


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
    """The newest consensus ranking, re-read every ``refresh_seconds``."""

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
        self._held: Snapshot | None = None
        self._read_at: float | None = None
        self._failed_at: float | None = None
        self._reading: asyncio.Task[None] | None = None
        self.reads = 0

    def latest(self) -> Snapshot | None:
        """The last good ranking, at once (``None``: none yet). Starts a read behind
        when one is due."""
        now = self._clock()
        due = self._read_at is None or now - self._read_at >= self.refresh_seconds
        resting = self._failed_at is not None and now - self._failed_at < self.retry_seconds
        if due and not resting and self._reading is None:
            self._reading = asyncio.create_task(self._read(), name="consensus-ranks")
            self._reading.add_done_callback(looked_at)
        return self._held

    async def settled(self) -> None:
        """Wait for the read under way, if any."""
        if self._reading is not None:
            await asyncio.shield(self._reading)

    async def close(self) -> None:
        if self._reading is not None:
            await stop_tasks(self._reading)

    async def _read(self) -> None:
        self.reads += 1
        try:
            ecr, ids = await asyncio.wait_for(self._fetch(), self.timeout_seconds)
            found = await asyncio.to_thread(consensus_ranks, ecr, ids)
        except Exception as exc:  # the source is optional: any failure means "without it"
            self._failed_at = self._clock()
            log.warning("consensus ranks could not be read (%s)", type(exc).__name__)
        else:
            self._held, self._read_at, self._failed_at = found, self._clock(), None
            log.info(
                "consensus ranks read: %d players, scraped %s", len(found.ranks), found.scraped
            )
        finally:
            self._reading = None


def ranking_season(scraped: date) -> str:
    """The season a ranking scraped on this day is for."""
    return str(scraped.year if scraped.month >= 3 else scraped.year - 1)


@dataclass(frozen=True)
class Mixed:
    """Rows to advise on in place of the store's, and what to say about them."""

    rows: tuple[SleeperStatRow, ...]
    ranks: ExpertRanksUsed
    stamp: int
    """Its own, so advice worked out from other rows or ranks is never mixed up."""


class ExpertMix:
    """Sleeper's rows mixed with the ranks, worked out once per read of either."""

    KEPT = 3

    def __init__(self, source: ConsensusSource, weight: float = DEFAULT_WEIGHT) -> None:
        self.source = source
        self.weight = weight
        self._kept: OrderedDict[tuple[int, date | None, str | None], Mixed] = OrderedDict()

    async def mixed(
        self,
        rows: Sequence[SleeperStatRow],
        stamp: int,
        *,
        rows_season: str,
        draft_season: str,
        today: date,
        new_stamp: Callable[[], int],
    ) -> Mixed:
        """``rows`` (read as ``stamp``) for a draft of ``draft_season``: mixed with the
        ranks when there are current ones for that season, else as they are with the
        reason."""
        snapshot = self.source.latest()
        reason = None
        if snapshot is None:
            reason = NOT_READ
        elif (today - snapshot.scraped).days > MAX_AGE_DAYS:
            reason = TOO_OLD
        elif rows_season != draft_season:
            reason = NOT_PROJECTED
        elif ranking_season(snapshot.scraped) != draft_season:
            reason = OTHER_SEASON
        scraped = None if snapshot is None else snapshot.scraped
        key = (stamp, scraped, reason)
        held = self._kept.get(key)
        if held is not None:
            self._kept.move_to_end(key)
            return held
        out = tuple(rows)
        if snapshot is not None and reason is None:
            order = {player: rank.ecr for player, rank in snapshot.ranks.items()}
            try:
                result = await asyncio.to_thread(blend_rows, rows, order, self.weight)
            except Exception as exc:  # a fault here must not cost the projections
                log.warning("projection mix failed (%s); using Sleeper's", type(exc).__name__)
                reason = NONE_MATCHED
            else:
                if result.ranked:
                    out = result.rows
                else:
                    reason = NONE_MATCHED
        used = ExpertRanksUsed(
            used=reason is None, weight=self.weight, scraped=scraped, reason=reason
        )
        mixed = self._kept.get(key) or Mixed(out, used, new_stamp())
        self._kept[key] = mixed
        while len(self._kept) > self.KEPT:
            self._kept.popitem(last=False)
        return mixed

    async def close(self) -> None:
        await self.source.close()
