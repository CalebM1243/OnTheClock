"""What every browser-fed draft shares: ESPN's and Yahoo's.

ESPN and Yahoo publish no picks while a draft is under way, and the server can't open
their draft rooms itself (each allows one connection per team, and the user's login
stays in their browser). So the extension in the user's draft room forwards what the
room says, and a *source* turns it into the same domain events the Sleeper adapter
produces. To everything downstream (the hub, the engine, predictions, advice, the live
channel) such a draft is just another :class:`~ontheclock.adapters.base.DraftSource`.

A followed draft is a **feed**. The extension starts one with the league's settings and
gets two secrets back: the feed id, which anyone with an API token may use to watch the
board, and a write key, which only the extension holds and which every batch must carry.
A feed id can't be guessed, so nobody can watch or write to a draft whose id they were
not given; a write key keeps a viewer from writing.

This module holds the parts that don't depend on which platform's lines arrive:

* :class:`FeedLimits`: nothing waits or grows without an end. A batch is at most
  ``max_lines`` lines; a feed may send about two batches a second; a feed nobody follows
  is ended by the registry on the same time limits; the extension says something at least
  every 10 seconds (an empty batch is a heartbeat) and after ``quiet_seconds`` without
  one the board is marked stale (``SourceDegraded``); after ``give_up_seconds`` the feed
  ends with an error; a feed ends when the board is full, and after ``max_watch_seconds``
  in any case; the registry holds at most ``max_feeds`` feeds, ``per_client`` per client.
* :class:`LiveFeedSource`: the event queue, the staleness rules (quiet tab, closed tab,
  a room whose picks can't be read any more) and the way a source ends.
* :class:`LiveFeed` and :class:`FeedRegistry`: one feed's secrets and rate, and the
  registry of every feed of one platform.

Each platform's source adds what it reads (``push``) and each platform's registry adds
how a feed is made (``create``). The ESPN rules are in
:mod:`ontheclock.adapters.espn.source`, Yahoo's in
:mod:`ontheclock.adapters.yahoo.source`.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import math
import secrets
import time
from collections import Counter, OrderedDict
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    WatchTimeoutError,
)
from ontheclock.domain.enums import DraftStatus
from ontheclock.domain.events import (
    ContextLoaded,
    DraftEvent,
    SourceDegraded,
    SourceRecovered,
)
from ontheclock.domain.models import DraftContext, DraftPick
from ontheclock.prediction.adp import RoomList

log = logging.getLogger(__name__)

MAX_KEPT_LISTS = 16
"""Player lists kept for a restarted feed that couldn't read its own."""
MAX_QUEUED_EVENTS = 20_000
"""Far more than one draft makes (every pick twice over). A source whose consumer stopped
reading can't make the server hold more."""
MAX_REMEMBERED_FEEDS = 1000
"""How many replaced feeds, and last feeds per league, the registry remembers."""


def utcnow() -> datetime:
    return datetime.now(UTC)


LINE_SILENCE_SECONDS = {"ESPN": 75.0}
"""By platform: in a draft under way, batches without a single line for this long mean the
room is not heard, though the tab still beats. An ESPN room sends a ``CLOCK`` line every
five seconds while a clock runs. Not shorter: Chrome slows a hidden tab's timers to one a
minute, so they can come in bunches. A platform whose rhythm isn't recorded is left out."""


@dataclass(frozen=True, slots=True)
class FeedLimits:
    max_lines: int = 500
    """Lines in one batch."""
    quiet_seconds: float = 40.0
    """Without a batch for this long, the board is marked stale. The extension beats
    every 10 s; this leaves room for an older one that beats every 30 s."""
    goodbye_grace_seconds: float = 3.0
    """After the extension says its tab's connection closed, this long without a batch
    (a reload sends one, or starts a new feed, within it) marks the board stale."""
    give_up_seconds: float = 1800.0
    """Without a batch for this long, the feed ends (the draft tab was closed)."""
    max_watch_seconds: float = 12 * 3600.0
    max_feeds: int = 200
    per_client: int = 4
    """Feeds one client may have open at once (one draft tab or two, and a restart)."""
    inits_per_batch: int = 1
    """``INIT`` lines read per batch (an ESPN room sends one each time it joins), the
    newest ones; the rest are refused. Decoding one is bounded but not free (tens of
    milliseconds at worst)."""
    batches_per_second: float = 2.0
    """Batches a feed may send per second, on average. A room sends a few lines a
    second; the extension's backlog of up to 20,000 lines is 40 batches."""
    batch_burst: int = 20
    """Batches a feed may send at once before ``batches_per_second`` applies."""
    room_quiet_seconds: float = 300.0
    """In a draft under way, no pick line read from the room for this long (or three
    pick timers, if longer) marks the board stale, though the tab still beats and the
    room's clock still ticks."""
    unreadable_picks: int = 2
    """Pick lines in a row that can't be read before the board is marked stale: the
    platform has changed how it says picks."""

    def __post_init__(self) -> None:
        for name in (
            "quiet_seconds",
            "give_up_seconds",
            "max_watch_seconds",
            "room_quiet_seconds",
            "goodbye_grace_seconds",
        ):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be > 0")
        if self.quiet_seconds >= self.give_up_seconds:
            raise ValueError("quiet_seconds must be shorter than give_up_seconds")
        if self.batches_per_second <= 0:
            raise ValueError("batches_per_second must be > 0")
        for name in (
            "max_lines",
            "max_feeds",
            "per_client",
            "inits_per_batch",
            "batch_burst",
            "unreadable_picks",
        ):
            if getattr(self, name) < 1:
                raise ValueError(f"{name} must be >= 1")


@dataclass(frozen=True, slots=True)
class PushResult:
    lines: int
    picks: int
    """Picks on the board after the batch."""
    missing: tuple[int, ...]
    complete: bool


class BoardTracker(Protocol):
    """What a source needs of the board its platform's lines build."""

    context: DraftContext
    picks: dict[int, DraftPick]
    status: DraftStatus

    @property
    def complete(self) -> bool: ...

    def missing(self) -> tuple[int, ...]: ...

    def keepers(
        self, kept: Sequence[tuple[int, ...]], observed_at: datetime
    ) -> list[DraftEvent]: ...

    def rematch(self, index: Any, observed_at: datetime) -> list[DraftEvent]: ...


class LiveFeedSource:
    """One followed draft as a :class:`DraftSource`, fed by its platform's ``push``."""

    platform_name = "ESPN"
    """How the platform is named in what is logged and told to the user."""

    def __init__(
        self,
        tracker: BoardTracker,
        *,
        keepers: Sequence[tuple[int, ...]] = (),
        limits: FeedLimits | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = utcnow,
    ) -> None:
        self.limits = limits or FeedLimits()
        self.tracker = tracker
        self._keepers = list(keepers)
        self._monotonic = monotonic
        self._now = now
        self._queue: asyncio.Queue[DraftEvent] = asyncio.Queue()
        self._wake = asyncio.Event()
        self._synced = asyncio.Event()
        self._closed = False
        self._streaming = False
        self._overflowed = False
        self.started_at = self.last_push = self.last_heard = self.last_lines = monotonic()
        """``last_lines``: when a batch that carried lines (not just a heartbeat) was
        last applied: a page whose room is dead still beats every 10 s."""
        """``last_heard``: when a pick line (or the room's state on join) was last read."""
        self.unreadable = 0
        """Pick lines in a row that could not be read."""
        self._goodbye_at: float | None = None
        """When the extension said its tab closed, until the next batch."""
        self._reported: str | None = None
        """Why the board was marked stale by this feed (not by missing picks)."""
        self.lines_read = 0
        self.lines_refused = 0
        if tracker.context.status is DraftStatus.PRE_DRAFT:
            # Nothing to catch up on: the board is right as it is. A draft already
            # running is synced by the extension's first batch (its backlog).
            self._synced.set()

    # ---------------------------------------------------------------- protocol

    @property
    def context(self) -> DraftContext:
        return self.tracker.context

    @property
    def synced(self) -> bool:
        return self._synced.is_set()

    async def wait_synced(self) -> None:
        await self._synced.wait()

    @property
    def closed(self) -> bool:
        """True once :meth:`events` has ended (or been started and abandoned): the
        source can't be followed again."""
        return self._closed

    async def load_context(self) -> DraftContext:
        return self.context

    async def fetch_picks(self, context: DraftContext) -> list[DraftPick]:
        return [self.tracker.picks[n] for n in sorted(self.tracker.picks)]

    async def events(self) -> AsyncIterator[DraftEvent]:
        if self._streaming or self._closed:
            raise RuntimeError(f"an {self.platform_name} feed's events can be read once")
        self._streaming = True
        try:
            yield ContextLoaded(context=self.context)
            for event in self.tracker.keepers(self._keepers, self._now()):
                yield event
            while True:
                while not self._queue.empty():
                    event = self._queue.get_nowait()
                    yield event
                if self._overflowed:
                    raise PlatformUnavailableError(f"the {self.platform_name} feed fell behind")
                if self.tracker.status is DraftStatus.COMPLETE:
                    return
                if self._monotonic() - self.started_at >= self.limits.max_watch_seconds:
                    raise WatchTimeoutError(
                        f"followed this {self.platform_name} draft for as long as allowed"
                    )
                quiet = self._monotonic() - self.last_push
                if quiet >= self.limits.give_up_seconds:
                    raise PlatformUnavailableError(
                        "the draft room stopped sending updates (was its tab closed?)"
                    )
                trouble, wait = self._trouble()
                if trouble is not None and self._reported is None:
                    self._reported = trouble
                    log.warning(
                        "%s feed for draft %s: %s",
                        self.platform_name, self.context.draft_id, trouble,
                    )  # fmt: skip
                    yield SourceDegraded(consecutive_failures=1, message=trouble)
                wait = min(wait, self.limits.give_up_seconds - quiet)
                self._wake.clear()
                if self._queue.empty():
                    try:
                        async with asyncio.timeout(max(0.05, min(wait, 60.0))):
                            await self._wake.wait()
                    except TimeoutError:
                        pass
        finally:
            self._closed = True

    def _room_quiet_limit(self) -> float:
        timer = self.context.settings.pick_timer_seconds or 0
        return max(self.limits.room_quiet_seconds, 3.0 * timer)

    def _trouble(self) -> tuple[str | None, float]:
        """Why the board can't be trusted right now (None: no reason), and how long
        until that could change by the clock alone."""
        now = self._monotonic()
        quiet = now - self.last_push
        until_goodbye = math.inf
        lost = "the draft room's tab was closed or lost its connection; the board may be behind"
        if self._goodbye_at is not None:
            gone = now - self._goodbye_at
            if gone >= self.limits.goodbye_grace_seconds:
                return lost, math.inf
            until_goodbye = self.limits.goodbye_grace_seconds - gone
        if quiet >= self.limits.quiet_seconds:
            return (
                "no word from the draft room's tab for a while; the board may be behind",
                math.inf,
            )
        if self.unreadable >= self.limits.unreadable_picks:
            return (
                "the draft room sends picks in a form the server can't read "
                f"({self.platform_name} may have changed it); the board may be behind",
                math.inf,
            )
        until_quiet = min(self.limits.quiet_seconds - quiet, until_goodbye)
        if self.tracker.status is not DraftStatus.DRAFTING:
            return None, until_quiet
        silent = now - self.last_heard
        limit = self._room_quiet_limit()
        silence = LINE_SILENCE_SECONDS.get(self.platform_name)
        if silence is not None:
            left = silence - (now - self.last_lines)
            if left <= 0:
                # A pause that also stops the clock lines looks the same from here.
                return (
                    "the draft room's tab was closed or lost its connection, or the "
                    "draft is paused; the board may be behind",
                    math.inf,
                )
            until_quiet = min(until_quiet, left)
        if silent >= limit:
            return (
                f"no pick read from the draft room for {silent / 60:.0f} minutes while "
                f"its tab is open ({self.platform_name} may have changed it, or the "
                "draft is paused); the board may be behind",
                math.inf,
            )
        return None, min(until_quiet, limit - silent)

    # ------------------------------------------------------------------- input

    def _finish_push(self, events: list[DraftEvent], *, carried_lines: bool = True) -> None:
        """After a batch was read into ``events``: the feed has been heard from, a
        pending goodbye is void, and what the batch made is queued for the stream.
        ``carried_lines``: the batch held lines (it was not just a heartbeat)."""
        self.last_push = self._monotonic()
        if carried_lines:
            self.last_lines = self.last_push
        self._goodbye_at = None
        if self._reported is not None:
            # Missing picks filled meanwhile must not clear what this feed reported.
            events = [e for e in events if not isinstance(e, SourceRecovered)]
            if self._trouble()[0] is None:
                self._reported = None
                if not self.tracker.missing():
                    events.append(SourceRecovered())
        for event in events:
            if not self._enqueue(event):
                break
        self._synced.set()
        self._wake.set()

    def _result(self, read: int) -> PushResult:
        self.lines_read += read
        return PushResult(
            lines=read,
            picks=len(self.tracker.picks),
            missing=self.tracker.missing(),
            complete=self.tracker.complete,
        )

    def goodbye(self) -> None:
        """The extension says the draft tab's connection to it closed. If no batch
        follows within ``goodbye_grace_seconds``, the board is marked stale (the feed
        does not end). Repeats are harmless: the first one counts."""
        if self._closed:
            return
        if self._goodbye_at is None:
            self._goodbye_at = self._monotonic()
        self._wake.set()

    def leading(self) -> bool:
        """True while a page is plainly feeding this source: it has not ended, was not
        told goodbye for longer than the grace, and was heard within ``quiet_seconds``.
        Another page of the same account follows a feed only while this holds; past it,
        that page takes over with a feed of its own."""
        if self._closed:
            return False
        now = self._monotonic()
        if (
            self._goodbye_at is not None
            and now - self._goodbye_at >= self.limits.goodbye_grace_seconds
        ):
            return False
        return now - self.last_push < self.limits.quiet_seconds

    def lines_quiet(self) -> bool:
        """True when no batch has carried a line for ``quiet_seconds``, whatever the
        heartbeats say: the page feeding this source hears nothing from its room."""
        return self._monotonic() - self.last_lines >= self.limits.quiet_seconds

    def rematch(self, index: Any) -> None:
        """Match the board's players again, now that Sleeper's player list is here."""
        if self._closed:
            return
        for event in self.tracker.rematch(index, self._now()):
            self._enqueue(event)
        self._wake.set()

    def _max_queued(self) -> int:
        return MAX_QUEUED_EVENTS

    def _enqueue(self, event: DraftEvent) -> bool:
        if self._queue.qsize() >= self._max_queued():
            self._overflowed = True
            return False
        self._queue.put_nowait(event)
        return True

    def expired(self) -> bool:
        """Past the feed's time limits, whether or not anyone follows it: silent for
        ``give_up_seconds``, or older than ``max_watch_seconds``. (A followed feed ends
        by these in :meth:`events`; this ends one nobody follows.)"""
        now = self._monotonic()
        return (
            now - self.last_push >= self.limits.give_up_seconds
            or now - self.started_at >= self.limits.max_watch_seconds
        )

    def wake(self) -> None:
        """Make :meth:`events` look at the time now rather than at its next timer (for
        a clock that is not the real one)."""
        self._wake.set()

    def close(self) -> None:
        """Stop: :meth:`events` ends at its next look."""
        if not self._streaming:
            self._closed = True
        self.tracker.status = DraftStatus.COMPLETE if self.tracker.complete else self.tracker.status
        self.last_push = -float("inf")
        self._wake.set()


def int_or_none(text: str | None) -> int | None:
    if text is None or not text.isdecimal() or len(text) > 12:
        return None
    return int(text)


# ------------------------------------------------------------------------ registry


@dataclass
class LiveFeed:
    """One followed draft: the secrets that guard it, its rate, and who started it."""

    feed_id: str
    write_key: str
    client: str
    source: LiveFeedSource
    players: Any
    """The platform's player resolver (it knows ``has_index``)."""
    unmapped_scoring: tuple[int, ...] = ()
    created_at: float = field(default=0.0)
    league_key: tuple[str, str] = ("", "")
    """(league id, season): a client's new feed for the same league replaces its old
    one (a reload of the draft room)."""
    room_list: RoomList = field(default_factory=lambda: RoomList(()), repr=False, compare=False)
    """The platform's own ranking for this league's kind: each player's place by the id
    the pick models know him by. Empty if the extension sent none."""
    owner: object | None = field(default=None, repr=False, compare=False)
    """Whoever started it, for ``on_end`` (the API keeps its caller here)."""
    team_id: int | None = None
    """The person's own team, when their draft room's address named it."""
    _tokens: float = field(default=-1.0, repr=False)
    _tokens_at: float = field(default=0.0, repr=False)

    def take_batch(self, now: float) -> float | None:
        """Count one batch against the feed's rate (a token bucket). None when it may
        go ahead, else the seconds to wait."""
        limits = self.source.limits
        if self._tokens < 0:
            self._tokens, self._tokens_at = float(limits.batch_burst), now
        elapsed = max(0.0, now - self._tokens_at)
        self._tokens = min(
            float(limits.batch_burst), self._tokens + elapsed * limits.batches_per_second
        )
        self._tokens_at = now
        if self._tokens >= 1.0:
            self._tokens -= 1.0
            return None
        return (1.0 - self._tokens) / limits.batches_per_second

    def allows(self, write_key: str | None) -> bool:
        if not write_key:
            return False
        return hmac.compare_digest(write_key.encode(), self.write_key.encode())


class TooManyFeedsError(PlatformUnavailableError):
    """The server, or this client, is following as many drafts as allowed."""


class FeedRegistry[F: LiveFeed]:
    """Every feed of one platform in this process."""

    platform_name = "ESPN"

    def __init__(
        self,
        limits: FeedLimits | None = None,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = utcnow,
        token: Callable[[int], str] = secrets.token_hex,
        on_end: Callable[[F], None] | None = None,
    ) -> None:
        """``on_end``: told of every feed that ends, however it ends (finished, timed
        out, replaced), so what was counted for it can be given back."""
        self.limits = limits or FeedLimits()
        self._on_end = on_end
        self._monotonic = monotonic
        self._now = now
        self._token = token
        self._feeds: dict[str, F] = {}
        # (client, league key) -> the last feed started for it, and replaced feed id ->
        # the one started after it, so a viewer of the old one can be sent on.
        self._last: OrderedDict[tuple[str, tuple[str, str]], str] = OrderedDict()
        self._moved: OrderedDict[str, str] = OrderedDict()
        self._ended_owners: OrderedDict[str, object | None] = OrderedDict()
        """Who started each ended feed: its board can be read for some minutes more."""
        self._lists: dict[tuple[str, str, str], tuple[Any, ...]] = {}
        """The last player list each client sent for a league and season."""

    def __len__(self) -> int:
        self._prune()
        return len(self._feeds)

    def _prune(self) -> None:
        for feed_id in [f for f, feed in self._feeds.items() if self._over(feed)]:
            self.end(feed_id)

    @staticmethod
    def _over(feed: F) -> bool:
        # Ended, or past its time limits: a feed nobody follows has no stream to end
        # it, so the registry does.
        return feed.source.closed or feed.source.expired()

    def get(self, feed_id: str) -> F | None:
        feed = self._feeds.get(feed_id)
        if feed is not None and self._over(feed):
            self.end(feed_id)
            return None
        return feed

    def source_for(self, feed_id: str) -> Any:
        """The hub's source factory: only for a feed that exists and has not ended."""
        feed = self.get(feed_id)
        if feed is None:
            raise NotFoundError(f"no such {self.platform_name} draft feed (it may have ended)")
        return feed.source

    def _player_list(self, key: tuple[str, str, str], sent: Sequence[Any]) -> Sequence[Any]:
        """``sent``, kept for later; or, with none, what the same client sent for the
        same league before (a reload whose read of the list failed)."""
        if not sent:
            return self._lists.get(key, ())
        self._lists.pop(key, None)
        self._lists[key] = tuple(sent)
        while len(self._lists) > self._max_kept_lists():
            del self._lists[next(iter(self._lists))]
        return sent

    def _make_room(self, client: str, league_key: tuple[str, str]) -> None:
        """Before a new feed: a reload of the draft room starts a new feed for the same
        league, which replaces the client's old one rather than adding to its count.
        Raises :class:`TooManyFeedsError` when the server is full."""
        self._prune()
        for old in [
            f.feed_id
            for f in self._feeds.values()
            if f.client == client and f.league_key == league_key
        ]:
            self.end(old)
        mine = Counter(feed.client for feed in self._feeds.values())
        if mine[client] >= self.limits.per_client:
            # The client's oldest feed is replaced: a restarted extension makes a new
            # one, and its old one would otherwise hold the place until it times out.
            oldest = min(
                (feed for feed in self._feeds.values() if feed.client == client),
                key=lambda feed: feed.created_at,
            )
            self.end(oldest.feed_id)
        if len(self._feeds) >= self.limits.max_feeds:
            raise TooManyFeedsError(
                f"already following {len(self._feeds)} {self.platform_name} drafts, which "
                "is this server's limit; try again in a few minutes"
            )

    def _add(self, feed: F) -> None:
        self._feeds[feed.feed_id] = feed
        self._remember(feed)

    def _max_remembered(self) -> int:
        return MAX_REMEMBERED_FEEDS

    def _max_kept_lists(self) -> int:
        return MAX_KEPT_LISTS

    def _remember(self, feed: F) -> None:
        key = (feed.client, feed.league_key)
        old = self._last.pop(key, None)
        self._last[key] = feed.feed_id
        if old is not None:
            self._moved[old] = feed.feed_id
        for held in (self._last, self._moved):
            while len(held) > self._max_remembered():
                held.popitem(last=False)

    def moved_to(self, feed_id: str) -> F | None:
        """The open feed that took over from ``feed_id``: the newest one the same
        client started for the same league and season. None if there is none."""
        latest = feed_id
        for _ in range(len(self._moved)):
            newer = self._moved.get(latest)
            if newer is None:
                break
            latest = newer
        return None if latest == feed_id else self.get(latest)

    def owner_of(self, feed_id: str) -> object | None:
        """Who started ``feed_id``, also after it ended; ``None``: not known, or started
        without a caller."""
        feed = self.get(feed_id)
        return feed.owner if feed is not None else self._ended_owners.get(feed_id)

    def open_feeds(self) -> list[F]:
        """Every feed that has not ended, oldest first."""
        self._prune()
        return list(self._feeds.values())

    def without_player_list(self) -> list[F]:
        """The feeds that have had no Sleeper player list to match with."""
        self._prune()
        return [feed for feed in self._feeds.values() if not feed.players.has_index]

    def take_batch(self, feed: F) -> float | None:
        """Count a batch against the feed's rate: None to go ahead, else seconds to wait."""
        return feed.take_batch(self._monotonic())

    def end(self, feed_id: str) -> None:
        feed = self._feeds.pop(feed_id, None)
        if feed is not None:
            self._ended_owners[feed_id] = feed.owner
            while len(self._ended_owners) > self._max_remembered():
                self._ended_owners.popitem(last=False)
            feed.source.close()
            if self._on_end is not None:
                try:
                    self._on_end(feed)
                except Exception:
                    log.exception("%s feed %s: on_end failed", self.platform_name, feed_id)

    def of_client(self, client: str) -> list[F]:
        """The client's feeds that have not ended."""
        self._prune()
        return [feed for feed in self._feeds.values() if feed.client == client]

    def _end_client(self, client: str) -> int:
        """End every feed of this client (its account was deleted), and forget the leagues
        and player lists remembered for it. How many ended. (Each platform's registry
        names this ``end_client``: the account-deletion check finds stores by that name.)"""
        mine = [feed.feed_id for feed in self.of_client(client)]
        for feed_id in mine:
            self.end(feed_id)
        for remembered in [key for key in self._last if key[0] == client]:
            del self._last[remembered]
        for listed in [key for key in self._lists if key[0] == client]:
            del self._lists[listed]
        return len(mine)

    def close(self) -> None:
        for feed_id in list(self._feeds):
            self.end(feed_id)


__all__ = [
    "BoardTracker",
    "FeedLimits",
    "FeedRegistry",
    "LiveFeed",
    "LiveFeedSource",
    "PushResult",
    "TooManyFeedsError",
]
