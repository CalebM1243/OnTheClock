"""A live ESPN draft, fed by the browser extension.

ESPN publishes no picks until a draft is over, and the server can't open the draft
room's socket itself (ESPN allows one connection per team, and the user's login stays
in their browser). So the server does not poll anything for ESPN: the extension in the
user's draft room forwards the room's lines, and :class:`EspnDraftSource` turns them
into the same domain events the Sleeper adapter produces. To everything downstream
(the hub, the engine, predictions, advice, the live channel) an ESPN draft is just
another :class:`~ontheclock.adapters.base.DraftSource`.

A followed ESPN draft is a **feed**. The extension starts one with the league's
settings (read from ESPN with the user's login, in their browser) and gets two
secrets back: the feed id, which anyone with an API token may use to watch the board,
and a write key, which only the extension holds and which every batch of lines must
carry. A feed id can't be guessed, so nobody can watch or write to a draft whose id
they were not given; a write key keeps a viewer from writing.

Nothing waits or grows without an end:

* a batch is at most ``max_lines`` lines, each at most :data:`~.frames.MAX_LINE_CHARS`;
  decoding an ``INIT`` is bounded work, and only one is read per batch;
* a feed may send about two batches a second (``batches_per_second``, ``batch_burst``);
* a feed nobody follows is ended by the registry on the same time limits;
* the extension says something at least every 10 seconds (an empty batch is a
  heartbeat; an older extension beats every 30). After ``quiet_seconds`` without one
  the board is marked stale (``SourceDegraded``); after ``give_up_seconds`` the feed
  ends with an error and the hub drops it;
* when the draft tab's connection to the extension closes, the extension says so once
  (:meth:`EspnDraftSource.goodbye`). If no batch (and no new feed, which ends this one)
  follows within ``goodbye_grace_seconds``, the board is marked stale at once: a tab
  closed, or a computer asleep, is not left 40 seconds as "Live". The feed does not
  end: the next batch clears it;
* the heartbeat says the tab is there, not that its room is heard. ESPN changing its
  draft room (a socket the tap doesn't know, lines it can't read) would leave a tab
  beating over a board that never moves. So the board is marked stale too when, in a
  draft under way, no pick line has been read from the room for ``room_quiet_seconds``
  (or three pick timers, if longer), or when ``unreadable_picks`` pick lines in a row
  can't be read;
* a feed ends when the board is full, and after ``max_watch_seconds`` in any case;
* the registry holds at most ``max_feeds`` feeds, ``per_client`` per client, and
  forgets a feed once its draft session is over.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import math
import secrets
import time
from collections import Counter, OrderedDict
from collections.abc import (
    AsyncIterator,
    Callable,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from dataclasses import dataclass, field
from datetime import UTC, datetime

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
    WatchTimeoutError,
)
from ontheclock.adapters.espn.board import PickTracker
from ontheclock.adapters.espn.frames import (
    FORWARDED,
    MAX_LINE_CHARS,
    SECRET,
    Bid,
    Frame,
    Init,
    Nomination,
    Selected,
    Selecting,
    Sold,
    Unknown,
    parse_line,
)
from ontheclock.adapters.espn.history import EspnPastSeason, past_drafts
from ontheclock.adapters.espn.mapping import build_context, keeper_picks
from ontheclock.adapters.espn.players import (
    PlayerResolver,
    SleeperIndex,
    catalog_from,
)
from ontheclock.adapters.espn.rankings import rank_type, room_places
from ontheclock.adapters.espn.schemas import EspnLeague, EspnPlayer
from ontheclock.domain.enums import DraftStatus
from ontheclock.domain.events import (
    ContextLoaded,
    DraftEvent,
    SourceDegraded,
    SourceRecovered,
)
from ontheclock.domain.models import DraftContext, DraftPick
from ontheclock.prediction.adp import RoomList
from ontheclock.prediction.corpus import CorpusDraft

log = logging.getLogger(__name__)

PICK_COMMANDS = frozenset({"SELECTED", "SELECTING", "SOLD", "NOMINATION", "BID"})
"""Lines that say who picked or who is picking (in an auction: who won, who is putting
a player up, who bid): one we can't read means a change."""

FEED_ID_PREFIX = "espn-"
FEED_ID_PATTERN = r"^espn-[0-9a-f]{32}$"
MAX_KEPT_LISTS = 16
"""Player lists kept for a restarted feed that couldn't read its own."""
MAX_QUEUED_EVENTS = 20_000
"""Far more than one draft makes (every pick twice over). A source whose consumer stopped
reading can't make the server hold more."""
MAX_REMEMBERED_FEEDS = 1000
"""How many replaced feeds, and last feeds per league, the registry remembers."""


def _utcnow() -> datetime:
    return datetime.now(UTC)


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
    """``INIT`` lines read per batch (a room sends one each time it joins), the newest
    ones; the rest are refused. Decoding one is bounded but not free (tens of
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
    """Pick lines (``SELECTED``, ``SELECTING``) in a row that can't be read before the
    board is marked stale: ESPN has changed how it says picks."""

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


def _command(line: str) -> str:
    return line.lstrip()[:16].split(" ", 1)[0].upper()


def _is_init(line: object) -> bool:
    """A line :meth:`EspnDraftSource.push` would read as an ``INIT``."""
    return isinstance(line, str) and len(line) <= MAX_LINE_CHARS and _command(line) == "INIT"


class EspnDraftSource:
    """One ESPN draft as a :class:`DraftSource`, fed by :meth:`push`."""

    def __init__(
        self,
        context: DraftContext,
        players: PlayerResolver,
        *,
        keepers: Sequence[tuple[int, ...]] = (),
        limits: FeedLimits | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = _utcnow,
    ) -> None:
        self.limits = limits or FeedLimits()
        self.tracker = PickTracker(context, players)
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
        self._league_id = _int_or_none(context.league_id)
        if context.status is DraftStatus.PRE_DRAFT:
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
            raise RuntimeError("an ESPN feed's events can be read once")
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
                    raise PlatformUnavailableError("the ESPN feed fell behind")
                if self.tracker.status is DraftStatus.COMPLETE:
                    return
                if self._monotonic() - self.started_at >= self.limits.max_watch_seconds:
                    raise WatchTimeoutError("followed this ESPN draft for as long as allowed")
                quiet = self._monotonic() - self.last_push
                if quiet >= self.limits.give_up_seconds:
                    raise PlatformUnavailableError(
                        "the draft room stopped sending updates (was its tab closed?)"
                    )
                trouble, wait = self._trouble()
                if trouble is not None and self._reported is None:
                    self._reported = trouble
                    log.warning("ESPN feed for draft %s: %s", self.context.draft_id, trouble)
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
        if self._goodbye_at is not None:
            gone = now - self._goodbye_at
            if gone >= self.limits.goodbye_grace_seconds:
                return (
                    "the draft room's tab was closed or lost its connection; "
                    "the board may be behind",
                    math.inf,
                )
            until_goodbye = self.limits.goodbye_grace_seconds - gone
        if quiet >= self.limits.quiet_seconds:
            return (
                "no word from the draft room's tab for a while; the board may be behind",
                math.inf,
            )
        if self.unreadable >= self.limits.unreadable_picks:
            return (
                "the draft room sends picks in a form the server can't read (ESPN may "
                "have changed it); the board may be behind",
                math.inf,
            )
        until_quiet = min(self.limits.quiet_seconds - quiet, until_goodbye)
        if self.tracker.status is not DraftStatus.DRAFTING:
            return None, until_quiet
        silent = now - self.last_heard
        limit = self._room_quiet_limit()
        if silent >= limit:
            return (
                f"no pick read from the draft room for {silent / 60:.0f} minutes while "
                "its tab is open (ESPN may have changed it, or the draft is paused); "
                "the board may be behind",
                math.inf,
            )
        return None, min(until_quiet, limit - silent)

    # ------------------------------------------------------------------- input

    def _newest_inits(self, batch: list[str]) -> dict[int, Frame]:
        """The ``INIT`` lines of ``batch`` to read, parsed, by their place in it: the
        newest ``inits_per_batch`` that hold a board. One more than that is decoded at
        most, so an unreadable newest one falls back on the one before."""
        places = [index for index, line in enumerate(batch) if _is_init(line)]
        found: dict[int, Frame] = {}
        for index in reversed(places[-(self.limits.inits_per_batch + 1) :]):
            frame = parse_line(batch[index], league_id=self._league_id)
            if isinstance(frame, Init) and (frame.picks or frame.board):
                found[index] = frame
                if len(found) == self.limits.inits_per_batch:
                    break
        if not found and places:  # none holds a board: the newest is read as it is
            found[places[-1]] = parse_line(batch[places[-1]], league_id=self._league_id)
        return found

    def _readable(
        self, batch: list[str], inits: Mapping[int, Frame]
    ) -> Iterator[tuple[int, str, str]]:
        """The lines of ``batch`` to read, each with its place and command. The rest
        are counted as refused: of the ``INIT`` lines, only those in ``inits`` are read."""
        for index, line in enumerate(batch):
            if not isinstance(line, str) or len(line) > MAX_LINE_CHARS:
                self.lines_refused += 1
                continue
            command = _command(line)
            # The extension forwards only FORWARDED commands; anything else is dropped
            # here too, unread.
            unwanted = command in SECRET or command not in FORWARDED
            if unwanted or (command == "INIT" and index not in inits):
                self.lines_refused += 1
                continue
            yield index, command, line

    def push(self, lines: Iterable[str]) -> PushResult:
        """Apply one batch of draft-room lines from the extension. An empty batch is a
        heartbeat. Lines that carry account data are refused and counted, never read.
        Raises :class:`ValueError` for a batch that is too long."""
        if self._closed:
            raise NotFoundError("this ESPN feed has ended")
        batch = list(lines)
        if len(batch) > self.limits.max_lines:
            raise ValueError(f"at most {self.limits.max_lines} lines per batch")
        observed_at = self._now()
        events: list[DraftEvent] = []
        read = 0
        # A room that rejoins sends a newer INIT, and the extension may send both in one
        # batch (after a server restart it sends every line again): the newest is read.
        # Pick lines ahead of it wait for it: without the INIT skipped before them they
        # would be placed at the wrong picks. Its picks are every one made before it, so
        # those lines are then dropped: one it doesn't hold was undone or replaced.
        inits = self._newest_inits(batch)
        newest = max(inits, default=-1)
        held: list[Frame] = []
        for index, command, line in self._readable(batch, inits):
            read += 1
            frame = inits.get(index) or parse_line(line, league_id=self._league_id)
            if index < newest and command in ("SELECTED", "SOLD"):
                held.append(frame)
                continue
            due = [frame]
            if index == newest and held:
                # Someone has picked, so the INIT's players are not all keepers.
                events.extend(self.tracker.drafting())
                if not (isinstance(frame, Init) and frame.picks):
                    due += held  # no INIT could be read: the lines are all there is
            for each in due:
                self._heard(each)
                events.extend(self.tracker.apply(each, observed_at))
        self.lines_read += read
        self.last_push = self._monotonic()
        if batch:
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

    def rematch(self, index: SleeperIndex) -> None:
        """Match the board's players again, now that Sleeper's player list is here."""
        if self._closed:
            return
        for event in self.tracker.rematch(index, self._now()):
            self._enqueue(event)
        self._wake.set()

    def _enqueue(self, event: DraftEvent) -> bool:
        if self._queue.qsize() >= MAX_QUEUED_EVENTS:
            self._overflowed = True
            return False
        self._queue.put_nowait(event)
        return True

    def _heard(self, frame: Frame) -> None:
        """Count what the room said about picks: read, or a pick line that could not be
        read. Clock ticks (every five seconds) and keep-alives don't count: a room whose
        pick lines ESPN renamed still ticks."""
        if isinstance(frame, Unknown):
            if frame.command in PICK_COMMANDS:
                self.unreadable += 1
        elif isinstance(frame, Selected | Selecting | Init | Sold | Nomination | Bid):
            self.unreadable = 0
            self.last_heard = self._monotonic()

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


def _int_or_none(text: str | None) -> int | None:
    if text is None or not text.isdecimal() or len(text) > 12:
        return None
    return int(text)


# ------------------------------------------------------------------------ registry


@dataclass
class EspnFeed:
    feed_id: str
    write_key: str
    client: str
    source: EspnDraftSource
    players: PlayerResolver
    unmapped_scoring: tuple[int, ...] = ()
    created_at: float = field(default=0.0)
    league_key: tuple[str, str] = ("", "")
    """(league id, season): a client's new feed for the same league replaces its old
    one (a reload of the draft room)."""
    room_list: RoomList = field(default_factory=lambda: RoomList(()), repr=False, compare=False)
    """ESPN's ranking for this league's kind (see :mod:`.rankings`): each player's
    place by the id the pick models know him by. Empty if the extension sent none."""
    owner: object | None = field(default=None, repr=False, compare=False)
    """Whoever started it, for ``on_end`` (the API keeps its caller here)."""
    team_id: int | None = None
    """The person's own ESPN team, when their draft room's address named it."""
    history: tuple[CorpusDraft, ...] = field(default=(), repr=False, compare=False)
    """The league's earlier seasons' drafts that the extension sent (see
    :mod:`.history`), newest first; ``team_managers`` hold owner keys. In memory only."""
    history_notes: tuple[str, ...] = field(default=(), repr=False, compare=False)
    """Why a past season the extension sent was left out."""
    listed: tuple[EspnPlayer, ...] = field(default=(), repr=False, compare=False)
    sent_history: tuple[EspnPastSeason, ...] = field(default=(), repr=False, compare=False)
    """The player list and past seasons as sent, to match again if Sleeper's list was
    missing when the feed started (see :meth:`rematch`)."""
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

    def rematch(self, index: SleeperIndex) -> None:
        """Sleeper's player list has arrived after the feed started: the board, ESPN's
        ranking and the past drafts are matched again."""
        self.source.rematch(index)
        context = self.source.context
        self.room_list = room_places(self.listed, self.players, rank_type(context))
        self.history, self.history_notes = past_drafts(
            self.sent_history,
            index,
            league_id=self.league_key[0],
            current_season=self.league_key[1],
        )

    def allows(self, write_key: str | None) -> bool:
        if not write_key:
            return False
        return hmac.compare_digest(write_key.encode(), self.write_key.encode())


class TooManyFeedsError(PlatformUnavailableError):
    """The server, or this client, is following as many ESPN drafts as allowed."""


class EspnFeeds:
    """Every ESPN feed of this process."""

    def __init__(
        self,
        limits: FeedLimits | None = None,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = _utcnow,
        token: Callable[[int], str] = secrets.token_hex,
        on_end: Callable[[EspnFeed], None] | None = None,
    ) -> None:
        """``on_end``: told of every feed that ends, however it ends (finished, timed
        out, replaced), so what was counted for it can be given back."""
        self.limits = limits or FeedLimits()
        self._on_end = on_end
        self._monotonic = monotonic
        self._now = now
        self._token = token
        self._feeds: dict[str, EspnFeed] = {}
        # (client, league key) -> the last feed started for it, and replaced feed id ->
        # the one started after it, so a viewer of the old one can be sent on.
        self._last: OrderedDict[tuple[str, tuple[str, str]], str] = OrderedDict()
        self._moved: OrderedDict[str, str] = OrderedDict()
        self._ended_owners: OrderedDict[str, object | None] = OrderedDict()
        """Who started each ended feed: its board can be read for some minutes more."""
        self._lists: dict[tuple[str, str, str], tuple[EspnPlayer, ...]] = {}
        """The last player list each client sent for a league and season."""

    def __len__(self) -> int:
        self._prune()
        return len(self._feeds)

    def _prune(self) -> None:
        for feed_id in [f for f, feed in self._feeds.items() if self._over(feed)]:
            self.end(feed_id)

    @staticmethod
    def _over(feed: EspnFeed) -> bool:
        # Ended, or past its time limits: a feed nobody follows has no stream to end
        # it, so the registry does.
        return feed.source.closed or feed.source.expired()

    def get(self, feed_id: str) -> EspnFeed | None:
        feed = self._feeds.get(feed_id)
        if feed is not None and self._over(feed):
            self.end(feed_id)
            return None
        return feed

    def source_for(self, feed_id: str) -> EspnDraftSource:
        """The hub's source factory: only for a feed that exists and has not ended."""
        feed = self.get(feed_id)
        if feed is None:
            raise NotFoundError("no such ESPN draft feed (it may have ended)")
        return feed.source

    def _player_list(
        self, key: tuple[str, str, str], sent: Sequence[EspnPlayer]
    ) -> Sequence[EspnPlayer]:
        """``sent``, kept for later; or, with none, what the same client sent for the
        same league before (a reload whose read of ESPN's list failed)."""
        if not sent:
            return self._lists.get(key, ())
        self._lists.pop(key, None)
        self._lists[key] = tuple(sent)
        while len(self._lists) > MAX_KEPT_LISTS:
            del self._lists[next(iter(self._lists))]
        return sent

    def create(
        self,
        league: EspnLeague,
        *,
        league_id: str,
        season: str,
        players: Sequence[EspnPlayer],
        index: SleeperIndex | None,
        client: str,
        history: Sequence[EspnPastSeason] = (),
    ) -> EspnFeed:
        """A new feed for this league. Raises :class:`UnexpectedPayloadError` for a
        league that can't be followed and :class:`TooManyFeedsError` past the limits."""
        self._prune()
        # A reload of the draft room starts a new feed for the same league: it
        # replaces the client's old one rather than adding to its count.
        for old in [
            f.feed_id
            for f in self._feeds.values()
            if f.client == client and f.league_key == (league_id, season)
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
                f"already following {len(self._feeds)} ESPN drafts, which is this "
                "server's limit; try again in a few minutes"
            )
        feed_id = FEED_ID_PREFIX + self._token(16)
        context, unmapped = build_context(
            league, draft_id=feed_id, league_id=league_id, season=season
        )
        players = self._player_list((client, league_id, season), players)
        resolver = PlayerResolver(index, catalog_from(players))
        past, past_notes = past_drafts(history, index, league_id=league_id, current_season=season)
        source = EspnDraftSource(
            context,
            resolver,
            keepers=keeper_picks(league),
            limits=self.limits,
            monotonic=self._monotonic,
            now=self._now,
        )
        feed = EspnFeed(
            feed_id=feed_id,
            write_key=self._token(32),
            client=client,
            source=source,
            players=resolver,
            unmapped_scoring=unmapped,
            created_at=self._monotonic(),
            league_key=(league_id, season),
            room_list=room_places(players, resolver, rank_type(context)),
            history=past,
            history_notes=past_notes,
            listed=tuple(players) if index is None else (),
            sent_history=tuple(history) if index is None else (),
        )
        self._feeds[feed_id] = feed
        self._remember(feed)
        log.info(
            "ESPN feed %s started: %d teams, %s, %d rounds, %d players ranked, "
            "%d past drafts",
            feed_id, context.settings.teams, context.settings.draft_type.value,
            context.settings.rounds, len(feed.room_list), len(past),
        )  # fmt: skip
        return feed

    def _remember(self, feed: EspnFeed) -> None:
        key = (feed.client, feed.league_key)
        old = self._last.pop(key, None)
        self._last[key] = feed.feed_id
        if old is not None:
            self._moved[old] = feed.feed_id
        for held in (self._last, self._moved):
            while len(held) > MAX_REMEMBERED_FEEDS:
                held.popitem(last=False)

    def moved_to(self, feed_id: str) -> EspnFeed | None:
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

    def open_feeds(self) -> list[EspnFeed]:
        """Every feed that has not ended, oldest first."""
        self._prune()
        return list(self._feeds.values())

    def without_player_list(self) -> list[EspnFeed]:
        """The feeds that have had no Sleeper player list to match with."""
        self._prune()
        return [feed for feed in self._feeds.values() if not feed.players.has_index]

    def take_batch(self, feed: EspnFeed) -> float | None:
        """Count a batch against the feed's rate: None to go ahead, else seconds to wait."""
        return feed.take_batch(self._monotonic())

    def end(self, feed_id: str) -> None:
        feed = self._feeds.pop(feed_id, None)
        if feed is not None:
            self._ended_owners[feed_id] = feed.owner
            while len(self._ended_owners) > MAX_REMEMBERED_FEEDS:
                self._ended_owners.popitem(last=False)
            feed.source.close()
            if self._on_end is not None:
                try:
                    self._on_end(feed)
                except Exception:
                    log.exception("ESPN feed %s: on_end failed", feed_id)

    def of_client(self, client: str) -> list[EspnFeed]:
        """The client's feeds that have not ended."""
        self._prune()
        return [feed for feed in self._feeds.values() if feed.client == client]

    def end_client(self, client: str) -> int:
        """End every feed of this client (its account was deleted), and forget the leagues
        and player lists remembered for it. How many ended."""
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
    "FEED_ID_PATTERN",
    "EspnDraftSource",
    "EspnFeed",
    "EspnFeeds",
    "FeedLimits",
    "PushResult",
    "TooManyFeedsError",
    "UnexpectedPayloadError",
]
