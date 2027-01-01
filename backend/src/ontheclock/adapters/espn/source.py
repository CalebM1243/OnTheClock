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

import logging
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from ontheclock.adapters import live_feed
from ontheclock.adapters.errors import NotFoundError, UnexpectedPayloadError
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
from ontheclock.adapters.live_feed import (
    FeedLimits,
    FeedRegistry,
    LiveFeed,
    LiveFeedSource,
    PushResult,
    TooManyFeedsError,
    int_or_none,
    utcnow,
)
from ontheclock.domain.events import DraftEvent
from ontheclock.domain.models import DraftContext
from ontheclock.prediction.corpus import CorpusDraft

log = logging.getLogger(__name__)

PICK_COMMANDS = frozenset({"SELECTED", "SELECTING", "SOLD", "NOMINATION", "BID"})
"""Lines that say who picked or who is picking (in an auction: who won, who is putting
a player up, who bid): one we can't read means a change."""

FEED_ID_PREFIX = "espn-"
FEED_ID_PATTERN = r"^espn-[0-9a-f]{32}$"
_utcnow = utcnow
_int_or_none = int_or_none
MAX_KEPT_LISTS = live_feed.MAX_KEPT_LISTS
MAX_QUEUED_EVENTS = live_feed.MAX_QUEUED_EVENTS
MAX_REMEMBERED_FEEDS = live_feed.MAX_REMEMBERED_FEEDS
"""Read from here, not from :mod:`~ontheclock.adapters.live_feed`: what the tests turn
down to reach a bound quickly."""


def _command(line: str) -> str:
    return line.lstrip()[:16].split(" ", 1)[0].upper()


def _is_init(line: object) -> bool:
    """A line :meth:`EspnDraftSource.push` would read as an ``INIT``."""
    return isinstance(line, str) and len(line) <= MAX_LINE_CHARS and _command(line) == "INIT"


class EspnDraftSource(LiveFeedSource):
    """One ESPN draft as a :class:`DraftSource`, fed by :meth:`push`."""

    platform_name = "ESPN"
    tracker: PickTracker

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
        super().__init__(
            PickTracker(context, players),
            keepers=keepers,
            limits=limits,
            monotonic=monotonic,
            now=now,
        )
        self._league_id = _int_or_none(context.league_id)

    def _max_queued(self) -> int:
        return MAX_QUEUED_EVENTS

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
        self._finish_push(events, carried_lines=bool(batch))
        return self._result(read)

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


# ------------------------------------------------------------------------ registry


@dataclass
class EspnFeed(LiveFeed):
    source: EspnDraftSource
    players: PlayerResolver
    history: tuple[CorpusDraft, ...] = field(default=(), repr=False, compare=False)
    """The league's earlier seasons' drafts that the extension sent (see
    :mod:`.history`), newest first; ``team_managers`` hold owner keys. In memory only."""
    history_notes: tuple[str, ...] = field(default=(), repr=False, compare=False)
    """Why a past season the extension sent was left out."""
    listed: tuple[EspnPlayer, ...] = field(default=(), repr=False, compare=False)
    sent_history: tuple[EspnPastSeason, ...] = field(default=(), repr=False, compare=False)
    """The player list and past seasons as sent, to match again if Sleeper's list was
    missing when the feed started (see :meth:`rematch`)."""

    def rematch(self, index: SleeperIndex) -> None:
        """Sleeper's player list has arrived after the feed started: the board, ESPN's
        ranking and the past drafts are matched again."""
        self.source.rematch(index)
        context = self.source.context
        self.room_list = room_places(self.listed, self.players, rank_type(context), index)
        self.history, self.history_notes = past_drafts(
            self.sent_history,
            index,
            league_id=self.league_key[0],
            current_season=self.league_key[1],
        )


class EspnFeeds(FeedRegistry[EspnFeed]):
    """Every ESPN feed of this process."""

    platform_name = "ESPN"

    def _max_remembered(self) -> int:
        return MAX_REMEMBERED_FEEDS

    def _max_kept_lists(self) -> int:
        return MAX_KEPT_LISTS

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
        self._make_room(client, (league_id, season))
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
            room_list=room_places(players, resolver, rank_type(context), index),
            history=past,
            history_notes=past_notes,
            listed=tuple(players) if index is None else (),
            sent_history=tuple(history) if index is None else (),
        )
        self._add(feed)
        log.info(
            "ESPN feed %s started: %d teams, %s, %d rounds, %d players ranked, "
            "%d past drafts",
            feed_id, context.settings.teams, context.settings.draft_type.value,
            context.settings.rounds, len(feed.room_list), len(past),
        )  # fmt: skip
        return feed

    def end_client(self, client: str) -> int:
        """End every feed of this client (its account was deleted), and forget the leagues
        and player lists remembered for it. How many ended."""
        return self._end_client(client)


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
