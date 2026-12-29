"""Sleeper's player list, kept for matching ESPN players (see
:mod:`ontheclock.adapters.espn.players`).

The list is about 5 MB and Sleeper asks that it be read at most once a day, so it is
read once, kept for ``ttl_seconds`` (a day), and shared by every ESPN draft. A read
that fails is not tried again for ``retry_seconds``, except while an open ESPN draft has
no list: then :class:`FeedMatcher` retries after ``rematch_delays`` and matches that
draft again once the list is here. Until then its players have no Sleeper match.

Only one read runs at a time, however many feeds start together, and a caller waits for it
at most ``wait_seconds``.

Each good read is saved (:mod:`.kept`). After a restart the saved list is used at once
while a fresh one is read. A list under half the size of the one held is a failed read,
as is one under ``min_players``.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.adapters.espn.source import EspnFeeds
from ontheclock.adapters.live_feed import FeedRegistry
from ontheclock.sessions.depth_chart import Condition, Depth, condition_chart, depth_chart
from ontheclock.sessions.kept import KeptCopies
from ontheclock.sessions.tasks import looked_at, stop_tasks

log = logging.getLogger(__name__)

PlayersFetch = Callable[[], Awaitable[Any]]


@dataclass(frozen=True, slots=True)
class PlayerListLimits:
    ttl_seconds: float = 24 * 3600.0
    retry_seconds: float = 600.0
    wait_seconds: float = 20.0
    min_players: int = 2000
    """A list with fewer players is a failed read (Sleeper's has over 10,000)."""
    rematch_delays: tuple[float, ...] = (15.0, 30.0, 60.0)
    """Waits between reads while an open ESPN draft has no list; the last one repeats."""

    def __post_init__(self) -> None:
        for name in ("ttl_seconds", "retry_seconds", "wait_seconds"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be > 0")
        if self.min_players < 0:
            raise ValueError("min_players must be >= 0")
        if not self.rematch_delays or min(self.rematch_delays) <= 0:
            raise ValueError("rematch_delays must be waits > 0")


LIST_FIELDS = frozenset(
    {
        "player_id",
        "position",
        "fantasy_positions",
        "full_name",
        "first_name",
        "last_name",
        "team",
        "espn_id",
        "birth_date",
        "yahoo_id",
        "depth_chart_position",
        "depth_chart_order",
        "status",
        "injury_status",
        "injury_body_part",
    }
)
"""What is read of each player: by the index, the depth charts and who is hurt
(``tests/unit/test_player_fields.py``)."""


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
        self._depth: dict[str, Depth] = {}
        self._conditions: dict[str, Condition] = {}
        self.seen_at: datetime | None = None
        """When the list was last read from Sleeper since the last start."""
        self.depth_date: date | None = None
        """The day :meth:`depth` was read."""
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

    def positions(self) -> Mapping[str, SleeperPlayer] | None:
        """The players by Sleeper id as held now (each knows the position he fills),
        for reading drafted players' positions."""
        index = self.index_now()
        return None if index is None else index.players

    def depth(self) -> Mapping[str, Depth]:
        """Each player's place on his club's depth chart as last read; empty until a read
        since the last start has come."""
        return self._depth

    def conditions(self) -> Mapping[str, Condition]:
        """Who is hurt or on a practice squad, as :meth:`depth` was last read."""
        return self._conditions

    @property
    def can_arrive(self) -> bool:
        """Whether a read could still bring a list."""
        return self._fetch is not None

    @property
    def waiting_to_read(self) -> bool:
        """No list is held and none is being read."""
        return self._index is None and (self._reading is None or self._reading.done())

    async def todays(self) -> SleeperIndex | None:
        """The list only if it was read within the last day: not a saved copy, and not
        one held on to because a newer read failed."""
        await self.index()
        return self._index if self._fresh() else None

    async def index(self, *, again: bool = False) -> SleeperIndex | None:
        """The list as an index, read if it is missing or a day old. ``None`` if it
        can't be had right now (the last one is kept and used while a new read fails).

        ``again``: try even if a read failed a moment ago."""
        if self._fetch is None or self._fresh() or (self._resting() and not again):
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
            if len(index) < self.limits.min_players:
                raise ValueError(f"Sleeper's player list holds only {len(index)} players")
            if self._index is not None and len(index) < len(self._index) / 2:
                raise ValueError("far fewer players than the last good read")
        except BaseException:
            self._failed_at = self._monotonic()
            raise
        self._index, self._read_at, self._failed_at = index, self._monotonic(), None
        self._depth = depth_chart(payload)
        self._conditions = condition_chart(payload)
        self.seen_at = datetime.now(UTC)
        self.depth_date = datetime.now(UTC).date()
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


class _Feeds:
    """Several platforms' feed registries, asked as one."""

    def __init__(self, registries: Sequence[FeedRegistry[Any]]) -> None:
        self._registries = registries

    def without_player_list(self) -> list[Any]:
        return [feed for registry in self._registries for feed in registry.without_player_list()]


class FeedMatcher:
    """Gets Sleeper's player list to the ESPN feeds that started without it.

    :meth:`wake` is called when a feed starts. While any open feed has no list, one
    task reads it again (waiting ``rematch_delays`` between tries), and then has each
    such feed match its players again. It ends when none is left.
    """

    def __init__(
        self,
        players: SleeperPlayerList,
        feeds: EspnFeeds,
        *,
        rematched: Callable[[str], None] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        also: Sequence[FeedRegistry[Any]] = (),
    ) -> None:
        """``rematched``: told the id of each feed that was matched again. ``also``:
        other platforms' feeds (Yahoo's), matched on the same list."""
        self._players = players
        self._feeds = _Feeds((feeds, *also))
        self._rematched = rematched
        self._sleep = sleep
        self._task: asyncio.Task[None] | None = None

    def wake(self) -> None:
        idle = self._task is None or self._task.done()
        if idle and self._players.can_arrive and self._feeds.without_player_list():
            self._task = asyncio.create_task(self._run(), name="espn-rematch")
            self._task.add_done_callback(looked_at)

    async def _run(self) -> None:
        delays = self._players.limits.rematch_delays
        tries = 0
        while self._feeds.without_player_list():
            # A read still under way (a slow one) is waited for, not waited after.
            if self._players.waiting_to_read:
                await self._sleep(delays[min(tries, len(delays) - 1)])
                tries += 1
            index = await self._players.index(again=True)
            if index is not None:
                self._match(index)

    def _match(self, index: SleeperIndex) -> None:
        for feed in self._feeds.without_player_list():
            try:
                feed.rematch(index)
                if self._rematched is not None:
                    self._rematched(feed.feed_id)
            except Exception:  # one odd draft must not keep the others unmatched
                log.exception("feed %s: its players could not be matched again", feed.feed_id)
                feed.players.use(index)

    async def close(self) -> None:
        task, self._task = self._task, None
        if task is not None and not task.done():
            await stop_tasks(task)
