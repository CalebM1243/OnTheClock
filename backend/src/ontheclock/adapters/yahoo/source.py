"""A live Yahoo draft, fed by the browser extension.

Yahoo publishes no picks while a draft is under way, and the server can't open the draft
room's socket itself (the user's login stays in their browser). So the extension in the
user's draft room forwards the room's frames, and :class:`YahooDraftSource` turns them
into the same domain events the Sleeper and ESPN adapters produce. The limits, the
staleness rules and the registry are shared with ESPN
(:mod:`ontheclock.adapters.live_feed`); what is Yahoo's own is reading its frames
(:mod:`.frames`), the board they build (:mod:`.board`) and how a league is matched
(:mod:`.mapping`, :mod:`.players`).

A frame that carries a pick or the pick order (``R``, ``P``, ``0``, ``u``) which can't be
read is counted: ``unreadable_picks`` of them in a row mark the board stale, because Yahoo
may have changed how it says picks. Auction drafts are refused when the feed starts.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.live_feed import (
    FeedLimits,
    FeedRegistry,
    LiveFeed,
    LiveFeedSource,
    PushResult,
    TooManyFeedsError,
    utcnow,
)
from ontheclock.adapters.yahoo.board import YahooBoard
from ontheclock.adapters.yahoo.frames import (
    FORWARDED,
    MAX_LINE_CHARS,
    PICK_COMMANDS,
    Frame,
    Order,
    Pick,
    Picks,
    Undone,
    Unknown,
    command_of,
    parse_line,
)
from ontheclock.adapters.yahoo.mapping import build_context
from ontheclock.adapters.yahoo.players import (
    YahooPlayerResolver,
    catalog_from,
    room_places,
)
from ontheclock.adapters.yahoo.schemas import YahooLeague, YahooPlayer
from ontheclock.domain.events import DraftEvent
from ontheclock.domain.models import DraftContext

log = logging.getLogger(__name__)

FEED_ID_PREFIX = "yahoo-"
FEED_ID_PATTERN = r"^yahoo-[0-9a-f]{32}$"

__all__ = [
    "FEED_ID_PATTERN",
    "FeedLimits",
    "PushResult",
    "TooManyFeedsError",
    "YahooDraftSource",
    "YahooFeed",
    "YahooFeeds",
]


class YahooDraftSource(LiveFeedSource):
    """One Yahoo draft as a :class:`DraftSource`, fed by :meth:`push`."""

    platform_name = "Yahoo"
    tracker: YahooBoard

    def __init__(
        self,
        context: DraftContext,
        players: YahooPlayerResolver,
        *,
        limits: FeedLimits | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = utcnow,
    ) -> None:
        super().__init__(YahooBoard(context, players), limits=limits, monotonic=monotonic, now=now)

    def push(self, lines: Iterable[str]) -> PushResult:
        """Apply one batch of draft-room frames from the extension. An empty batch is a
        heartbeat. Frames the extension should not forward are refused and counted.
        Raises :class:`ValueError` for a batch that is too long."""
        if self._closed:
            raise NotFoundError("this Yahoo feed has ended")
        batch = list(lines)
        if len(batch) > self.limits.max_lines:
            raise ValueError(f"at most {self.limits.max_lines} lines per batch")
        observed_at = self._now()
        events: list[DraftEvent] = []
        frames: list[Frame] = []
        for line in batch:
            if not isinstance(line, str) or len(line) > MAX_LINE_CHARS:
                self.lines_refused += 1
                continue
            if command_of(line) not in FORWARDED:
                self.lines_refused += 1
                continue
            frame = parse_line(line)
            self._heard(frame)
            frames.append(frame)
        # A whole record (``R``, ``P``) is the room's word as of its time, so of a batch
        # only the newest of each is read: one of 500 would cost seconds, and a room
        # that replays its record on every reconnect sends many. Picks and undos after
        # it are read in order.
        last_order = max((i for i, f in enumerate(frames) if isinstance(f, Order)), default=-1)
        last_picks = max((i for i, f in enumerate(frames) if isinstance(f, Picks)), default=-1)
        for i, frame in enumerate(frames):
            if (isinstance(frame, Order) and i != last_order) or (
                isinstance(frame, Picks) and i != last_picks
            ):
                continue
            events.extend(self.tracker.apply(frame, observed_at))
        self._finish_push(events, carried_lines=bool(batch))
        return self._result(len(frames))

    def _heard(self, frame: object) -> None:
        """Count what the room said about picks: read, or a pick frame that could not be
        read. Clock ticks, status lines and notes that a team is picked for hold no
        pick, so they don't count (three unreadable picks with notes between them are
        still three): a room whose pick frames Yahoo
        changed still ticks."""
        if isinstance(frame, Unknown):
            if frame.command in PICK_COMMANDS:
                self.unreadable += 1
        elif isinstance(frame, Order | Picks | Pick | Undone):
            self.unreadable = 0
            self.last_heard = self._monotonic()


# ------------------------------------------------------------------------ registry


@dataclass
class YahooFeed(LiveFeed):
    source: YahooDraftSource
    players: YahooPlayerResolver
    listed: tuple[YahooPlayer, ...] = field(default=(), repr=False, compare=False)
    """The player list as sent, to match again if Sleeper's list was missing when the
    feed started (see :meth:`rematch`)."""

    def rematch(self, index: SleeperIndex) -> None:
        """Sleeper's player list has arrived after the feed started: the board and
        Yahoo's ranking are matched again."""
        self.source.rematch(index)
        self.room_list = room_places(self.listed, self.players, index)


class YahooFeeds(FeedRegistry[YahooFeed]):
    """Every Yahoo feed of this process."""

    platform_name = "Yahoo"

    def create(
        self,
        league: YahooLeague,
        *,
        league_id: str,
        season: str,
        players: Sequence[YahooPlayer],
        index: SleeperIndex | None,
        client: str,
    ) -> YahooFeed:
        """A new feed for this league. Raises :class:`UnexpectedPayloadError` for a
        league that can't be followed (an auction, an offline draft) and
        :class:`TooManyFeedsError` past the limits."""
        self._make_room(client, (league_id, season))
        feed_id = FEED_ID_PREFIX + self._token(16)
        context, unmapped = build_context(
            league, draft_id=feed_id, league_id=league_id, season=season
        )
        players = self._player_list((client, league_id, season), players)
        resolver = YahooPlayerResolver(index, catalog_from(players))
        source = YahooDraftSource(
            context,
            resolver,
            limits=self.limits,
            monotonic=self._monotonic,
            now=self._now,
        )
        feed = YahooFeed(
            feed_id=feed_id,
            write_key=self._token(32),
            client=client,
            source=source,
            players=resolver,
            unmapped_scoring=unmapped,
            created_at=self._monotonic(),
            league_key=(league_id, season),
            room_list=room_places(players, resolver, index),
            listed=tuple(players) if index is None else (),
        )
        self._add(feed)
        log.info(
            "Yahoo feed %s started: %d teams, %d rounds, %d players ranked",
            feed_id, context.settings.teams, context.settings.rounds, len(feed.room_list),
        )  # fmt: skip
        return feed

    def end_client(self, client: str) -> int:
        """End every feed of this client (its account was deleted), and forget the leagues
        and player lists remembered for it. How many ended."""
        return self._end_client(client)
