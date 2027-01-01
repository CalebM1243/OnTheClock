"""A live Sleeper draft as a stream of domain events.

Sleeper has no public push feed for drafts, so this polls:

* ``GET /draft/<id>/picks`` every ``picks_seconds`` (2 s) while the draft is running,
  diffing by ``pick_no`` to find new picks and commissioner undos;
* ``GET /draft/<id>`` (+ traded picks) every ``draft_seconds`` (30 s) while drafting, and
  every ``idle_seconds`` (15 s) before the draft starts or while paused, to catch status
  changes, the draft order being set, and pick trades. Around the start time the draft
  gives (from ``NEAR_BEFORE`` it until ``NEAR_AFTER`` it) a waiting draft alone is read
  every ``NEAR_START_SECONDS``, and the rest when it changed or is ``pre_draft_seconds``
  old;
* the league, its users and rosters once, and again when the draft starts, when its
  order or settings change, and every few minutes before the start;
* while paused, the picks too, every ``idle_seconds``: a draft can be opened during a
  pause, and a commissioner undoes picks during one;
* before the start of a keeper league's draft the picks too, whenever the draft and its
  league are read: the commissioner puts the kept players on the board beforehand.

**Looking sooner when told to.** The Sleeper draft page itself hears each pick the
moment it is made, and the browser extension says so (it sends no pick, only "look
now"). :meth:`SleeperDraftSource.look_now` then cuts the wait short: the picks are read
at once (at most one read every ``NUDGE_MIN_GAP_SECONDS``), and if the pick is not there
yet, read again after ``FOLLOW_UP_SECONDS``. What a hint can cost is capped:
``nudged_polls_per_minute`` reads a minute per draft, with bursts of ``NUDGE_BURST``;
a hint past that is ignored and the regular polling carries on. The picks still come
only from Sleeper, so a hint can make the board quicker but never wrong.

**When Sleeper won't answer.** After ``degrade_after_failures`` failed polls, or one still
unanswered after ``SLOW_SECONDS``, the board is reported as degraded. Sleeper may refuse
or ignore the server while it still answers the person's browser, so picks the extension
feeds go on the board while the server waits to try again (the one-viewer and add-only
rules below still hold), and such a draft is not given up on.

**Auctions.** Who is up for bids, the high bid and who holds it are in the draft's
``metadata``, not in the picks, so while an auction is running the *draft* is read
every ``picks_seconds`` instead of the picks, and each change is sent as an
:class:`AuctionBlockChanged`. The picks are read only when the draft's ``last_picked``
says a player has been sold since they were last read (once more on the next read if
the sale isn't on Sleeper's picks answer yet), and at every regular refresh (an undo
shows up there). Those sale reads are paid from the hint allowance, and an auction
takes no hints: the draft page's socket talks about every bid and hover, so its hints
would spend the allowance a sale needs, and the draft read every ``picks_seconds``
already says when a player sold.

**Fed by the extension.** The extension reads the picks (and the draft) from Sleeper in
the person's own browser, from their own address, and hands them over
(:meth:`SleeperDraftSource.accept_feed`). While that data is fresh
(``fed_fresh_seconds``) the server makes no regular reads of its own: the picks come from
the feed, the draft is re-read only every ``fed_draft_seconds``, and one picks read in
``verify_seconds`` checks the feed against Sleeper itself. A feed can only *add* picks
to the board: a list that disagrees with a pick already on it is dropped and Sleeper is
asked at once. A fed draft or fed traded picks that say something else than Sleeper's
last answer (the status, the order, the settings, a trade) make the server read Sleeper
at once: they are a hint, never the board, and are paid from the hint allowance.
When the feed goes quiet the source is back to the polling above.
So a fed draft costs about 3 calls a minute (:attr:`PollingConfig.fed_calls_per_minute`);
the budget only has to carry the drafts nobody is feeding.

**A feed is only for the one who sends it.** Nobody can check a made-up block or pick
against Sleeper without reading it, so fed data is used only while the draft has a single
viewer (:meth:`SleeperDraftSource.watched_by`), the one feeding it. Once a second person
watches or feeds, the server reads Sleeper itself, as for a draft nobody feeds, for as
long as the source lasts; no one's feed can then show anything on another's board.

Polling alone is at most about 54 calls a minute per live draft, snake or auction, far below
Sleeper's 1,000/min/IP limit.

The loop always ends. It stops when the draft completes, when the consumer stops
iterating or the task is cancelled, after ``give_up_after_failures`` failed polls in a
row (raises :class:`PlatformUnavailableError`), or after ``max_watch_seconds`` (raises
:class:`WatchTimeoutError`). Every HTTP request has a timeout and a bounded number of
retries, and backoff between failed polls is capped.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
import zlib
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Protocol

from ontheclock.adapters.epoch import from_epoch_ms
from ontheclock.adapters.errors import (
    AdapterError,
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
    WatchTimeoutError,
)
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.mapping import (
    build_context,
    fitting_position,
    map_block,
    map_pick,
    map_player,
)
from ontheclock.adapters.sleeper.schemas import (
    SleeperDraft,
    SleeperLeague,
    SleeperPick,
    SleeperRoster,
    SleeperTradedPick,
    SleeperUser,
)
from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Position
from ontheclock.domain.events import (
    AuctionBlock,
    AuctionBlockChanged,
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from ontheclock.domain.models import DraftContext, DraftPick

log = logging.getLogger(__name__)


if TYPE_CHECKING:

    class _HasPosition(Protocol):
        @property
        def position(self) -> Position | None: ...


NEAR_BEFORE = timedelta(minutes=5)
NEAR_AFTER = timedelta(minutes=60)
NEAR_START_SECONDS = 5.0
"""Around a draft's start time it is looked at often. Many leagues start late, and some
keep a start time of days ago while they wait for the commissioner: past
``NEAR_AFTER`` those are read at the waiting pace again. In between, the draft is read
every ``NEAR_START_SECONDS`` (``near_start_seconds``), so a start is noticed within
that long."""

SLOW_SECONDS = 12.0
"""A poll of a running draft still unanswered after this long marks the board as
degraded: a Sleeper that hangs takes half a minute to fail once."""

type Listing = Callable[[], Mapping[str, _HasPosition] | None]
"""Sleeper's player list by player id, or ``None`` while it isn't held."""


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class PollingConfig:
    picks_seconds: float = 2.0
    draft_seconds: float = 30.0
    idle_seconds: float = 15.0
    pre_draft_seconds: float = 60.0
    """Before the draft has started, the draft is read this often (a draft that has not
    started costs next to nothing and takes no reading place, so it is read rarely; it
    is picked up within this long of starting). While paused it is read every
    ``idle_seconds``."""
    nudged_polls_per_minute: float = 20.0
    """Extra picks reads a minute that :meth:`SleeperDraftSource.look_now` may ask for
    (follow-up reads included); in an auction, the picks reads after a sale. 0 turns
    the hints off (and leaves an auction's sales to the regular refresh)."""
    fed_fresh_seconds: float = 30.0
    """How long after its last arrival a fed read still counts as fresh."""
    fed_draft_seconds: float = 120.0
    """While fed: how often the draft (and its traded picks) is read."""
    verify_seconds: float = 60.0
    """While fed: how often the picks (and, in an auction, the draft) are read from
    Sleeper to check the feed."""
    distrust_seconds: float = 300.0
    """How long feeds are refused after Sleeper contradicted one (a pick it supplied is
    gone or different, or an auction's block was not what Sleeper says)."""
    degrade_after_failures: int = 2
    """Consecutive failed polls before a :class:`SourceDegraded` event (one blip is normal)."""
    give_up_after_failures: int = 30
    """Consecutive failed polls before giving up (about 25 minutes at the backoff cap)."""
    max_backoff_seconds: float = 60.0
    max_watch_seconds: float = 24 * 3600
    """Hard cap on how long one ``events()`` stream may run, pre-draft wait included."""

    def __post_init__(self) -> None:
        for name in (
            "picks_seconds",
            "draft_seconds",
            "idle_seconds",
            "pre_draft_seconds",
            "max_backoff_seconds",
            "fed_fresh_seconds",
            "fed_draft_seconds",
            "verify_seconds",
            "distrust_seconds",
        ):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be > 0")
        if self.max_watch_seconds <= 0:
            raise ValueError("max_watch_seconds must be > 0")
        if not 0 <= self.nudged_polls_per_minute <= MAX_NUDGED_POLLS_PER_MINUTE:
            raise ValueError(
                f"nudged_polls_per_minute must be between 0 and {MAX_NUDGED_POLLS_PER_MINUTE}"
            )
        if not 1 <= self.degrade_after_failures <= self.give_up_after_failures:
            raise ValueError("need 1 <= degrade_after_failures <= give_up_after_failures")

    @property
    def calls_per_minute(self) -> float:
        """The most calls following one draft can cost a minute. While drafting: the
        picks every ``picks_seconds``, the draft with its traded picks every
        ``draft_seconds``, and a picks read per hint. (An auction reads the draft
        instead of the picks every ``picks_seconds``, and the picks at each regular
        refresh and after a sale from the same allowance as the hints: the same sum.)
        While it is paused: the draft, traded picks and picks every ``idle_seconds``,
        and the draft with its traded picks per hint. (Before it starts, the first two
        only.) League data is read now and then. This takes the dearer of the two."""
        hints = self.nudged_polls_per_minute
        drafting = 60 / self.picks_seconds + 2 * 60 / self.draft_seconds + hints
        waiting = 3 * 60 / self.idle_seconds + 2 * hints
        return max(drafting, waiting)

    @property
    def fed_calls_per_minute(self) -> float:
        """What a fed draft costs a minute: the draft with its traded picks, and the
        check of the picks."""
        return 2 * 60 / self.fed_draft_seconds + 60 / self.verify_seconds


@dataclass(slots=True)
class _Fed:
    picks: list[SleeperPick]
    draft: SleeperDraft | None
    at: float
    draft_at: float


@dataclass(slots=True)
class _LeagueData:
    league: SleeperLeague | None
    users: list[SleeperUser]
    rosters: list[SleeperRoster]


class SleeperDraftSource:
    """Implements :class:`ontheclock.adapters.base.DraftSource` for Sleeper."""

    def __init__(
        self,
        client: SleeperClient,
        draft_id: str,
        *,
        config: PollingConfig | None = None,
        clock: Callable[[], datetime] = _utcnow,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        players: Listing | None = None,
        near_start_seconds: float = NEAR_START_SECONDS,
        slow_seconds: float = SLOW_SECONDS,
    ) -> None:
        if near_start_seconds <= 0:
            raise ValueError("near_start_seconds must be > 0")
        self._near_start_seconds = near_start_seconds
        if slow_seconds <= 0:
            raise ValueError("slow_seconds must be > 0")
        self._slow_seconds = slow_seconds
        self._client = client
        self._draft_id = draft_id
        self._config = config or PollingConfig()
        self._clock = clock
        self._monotonic = monotonic
        self._sleep = sleep
        self._players = players
        self._league_data: _LeagueData | None = None
        # Live-stream state.
        self._context: DraftContext | None = None
        self._seen: dict[int, _Made] = {}  # pick_no -> who, by which team, for what
        self._unmapped: set[int] = set()  # picks that didn't fit the board when seen
        self._stuck: set[int] = set()  # ... and still don't after the draft was re-read
        self._empty_polls = 0
        self._next_draft_check = 0.0
        self._pending: list[DraftEvent] = []
        self._synced = asyncio.Event()
        # True once the final picks were read from Sleeper: no feed counts any more.
        self._finished = False
        # True once this stream has read the picks in full.
        self._polled = False
        self._slowdown = 1.0
        self._start_slowdown = 1.0
        self._all_read_at = -math.inf
        """When the draft was last read with its traded picks and league."""
        self._picks_were_fed = False
        # Auctions (see _tick): the block last sent, and the draft's last_picked as of
        # the last picks read that had every sale (with the reads made since it moved).
        self._block: AuctionBlock | None = None
        self._block_said: tuple[AuctionBlock | None, int | None] = (None, None)
        """The block and the choosing team as last passed on."""
        self._picks_mark: int | None = None
        self._picks_tries = 0
        # What the extension handed over last, and when Sleeper itself last had a say
        # on the picks.
        self._fed: _Fed | None = None
        self._viewers: set[str] = set()
        """Who has watched or fed this draft, up to the second: past that it makes no
        difference (see :attr:`_shared`)."""
        self._reread = False
        """The next tick reads everything from Sleeper (see :meth:`watched_by`)."""
        self._distrust_until = -math.inf
        self._draft_read_at = -math.inf
        """When Sleeper itself last answered about the draft (see :meth:`_fed_draft`)."""
        self._checked_moment = 0
        """Sleeper's time of the latest action at the last check of the fed block; a
        fed draft from before it is not used (see :func:`_moment`)."""
        self._verified_at = -math.inf
        self._init_hints()
        self._init_change_state()

    def _init_hints(self) -> None:
        """Hints that a pick was just made (see :meth:`look_now`)."""
        self._wake = asyncio.Event()
        self._tokens = float(NUDGE_BURST)
        self._tokens_at = self._monotonic()
        self._last_tick_at = -math.inf
        self._follow_ups: list[float] = []
        self._hinted = False  # the wake was a hint (look_now), not a feed
        self._read_asked = False  # the wake is for a read of Sleeper, not only a feed

    def _init_change_state(self) -> None:
        """What is kept to notice what a commissioner changes mid-draft."""
        self._sent: dict[int, tuple[Position | None, DraftPick]] = {}
        """Every pick on the board as last sent, with the position its own data gave."""
        self._fitted: tuple[object, object] = (None, None)
        """The player list and roster the positions on the board were last read with."""
        self._league_stale = False
        """The kept league data is to be read again (see :meth:`_load_league_data`)."""
        self._league_read_at = -math.inf
        self._league_life = LEAGUE_SECONDS + zlib.crc32(self._draft_id.encode()) % LEAGUE_SPREAD
        """How long before the start the league data is kept: its own for each draft,
        so drafts that start on the hour don't all read at once."""
        self._doubted = False
        """A feed said the draft changed: the next tick reads it (see :meth:`_weigh`)."""
        self._claim: tuple[object, object] | None = None
        self._claim_at = -math.inf
        self._put_off: tuple[SleeperDraft | None, list[SleeperTradedPick] | None] | None = None
        """What a feed said of the draft when the hint allowance was spent (picks spend
        it too): weighed again with the next feed, which is seldom one with the draft."""
        self._known: tuple[SleeperDraft, frozenset[_Trade] | None] | None = None
        """Sleeper's last answer about the draft and its traded picks (``None``: a
        draft of no league, whose trades are not read)."""
        self._paused_read_at = -math.inf
        """When a paused draft's picks were last read (see :meth:`_paused_picks_due`)."""

    @property
    def draft_id(self) -> str:
        return self._draft_id

    @property
    def synced(self) -> bool:
        """True once the stream has sent the result of a successful poll: from then on
        a consumer's board is the platform's board as of the last poll."""
        return self._synced.is_set()

    @property
    def order_set(self) -> bool:
        """Whether the last read draft has its order. Before it is set Sleeper still puts
        every roster in a column (the first in column 1), which is nobody's pick yet."""
        return self._known is not None and bool(self._known[0].draft_order)

    @property
    def polling(self) -> bool:
        """True unless a feed from the extension is in use: only then does this draft
        cost the server regular platform calls."""
        return not self._fed_in_use()

    @property
    def _shared(self) -> bool:
        return len(self._viewers) > 1

    def watched_by(self, viewer: str) -> None:
        """``viewer`` (one key per person) is about to watch or feed this draft; say so
        before anything of theirs is taken or shown to them. When the second arrives,
        what was fed stops being used, and :attr:`synced` is false until the board and
        the block have been read from Sleeper again, so the newcomer never sees what
        the first one fed."""
        if viewer in self._viewers or self._shared:
            return
        self._viewers.add(viewer)
        if self._shared and not self._finished:
            self._reread = True
            self._synced.clear()
            self._wake.set()

    def _fed_fresh(self) -> bool:
        fed = self._fed
        return fed is not None and self._monotonic() - fed.at < self._config.fed_fresh_seconds

    def _fed_in_use(self) -> bool:
        return not self._shared and self._fed_fresh()

    def accept_feed(
        self, picks: list[Any], draft: Any | None, traded: list[Any] | None = None
    ) -> bool:
        """Take the picks (and the draft and traded picks) a client read from Sleeper. Anything that
        isn't what Sleeper sends is refused with :class:`UnexpectedPayloadError`: the
        data is only ever used in the way the source's own reads are, and a feed that
        is wrong is corrected by the next check against Sleeper."""
        if self._monotonic() < self._distrust_until:
            return False  # Sleeper contradicted a feed lately: the server reads for itself
        try:
            parsed = [SleeperPick.model_validate(p) for p in picks]
            parsed_draft = None if draft is None else SleeperDraft.model_validate(draft)
            trades = (
                None if traded is None else [SleeperTradedPick.model_validate(t) for t in traded]
            )
        except ValueError as exc:
            raise UnexpectedPayloadError("the fed draft data is not what Sleeper sends") from exc
        if any(p.draft_id != self._draft_id for p in parsed) or (
            parsed_draft is not None and parsed_draft.draft_id != self._draft_id
        ):
            raise UnexpectedPayloadError("the fed data is about another draft")
        if self._context is not None and self._context.status is DraftStatus.COMPLETE:
            return False  # nothing left to feed
        now = self._monotonic()
        before = self._fed
        if parsed_draft is not None:
            self._fed = _Fed(parsed, parsed_draft, now, now)
        elif before is not None:
            self._fed = _Fed(parsed, before.draft, now, before.draft_at)
        else:
            self._fed = _Fed(parsed, None, now, now)
        if parsed_draft is None and trades is None and self._put_off is not None:
            parsed_draft, trades = self._put_off
        self._weigh(parsed_draft, trades)
        self._wake.set()
        return True

    def _weigh(self, draft: SleeperDraft | None, traded: list[SleeperTradedPick] | None) -> None:
        """A fed draft or traded picks that differ from Sleeper's last answer ask for a
        read of Sleeper now. Nothing of them is used otherwise. One claim is looked
        into once in ``draft_seconds``, and each costs two calls of the hint allowance,
        so a feed that keeps claiming what isn't so costs no more than hints do."""
        self._put_off = None
        if self._known is None:
            return
        known, trades = self._known
        said_draft = None
        if draft is not None and _shape(draft) != _shape(known):
            said_draft = _shape(draft)
        said_trades = None
        if traded is not None and trades is not None:
            claimed = _trades(traded, known.season)
            if claimed != trades:
                said_trades = claimed
        claim = (said_draft, said_trades)
        if claim == (None, None):
            return
        now = self._monotonic()
        if claim == self._claim and now - self._claim_at < self._config.draft_seconds:
            return
        if not self._take_token(2):
            self._put_off = (draft, traded)
            return  # asked again with the next feed
        self._claim, self._claim_at = claim, now
        self._doubted = True
        self._read_asked = True

    def feed_unreadable(self, viewer: str | None = None) -> bool:
        """The extension could not read Sleeper. What it fed stays true only until its
        next good feed, so stop using it now and read Sleeper ourselves, at once, instead
        of showing "Live" for up to ``fed_fresh_seconds`` over a feed that has stopped.
        Only acts while a feed is in use, and takes a token of the same budget as a hint,
        so a client cannot make the server read Sleeper without end. If our read fails
        too, the regular path degrades the draft after ``degrade_after_failures``."""
        if viewer is not None and viewer not in self._viewers:
            return False  # not the one who feeds: another account can't drop their feed
        if not self._fed_in_use() or not self._take_token():
            return False
        self._fed = None
        self._read_asked = True
        self._wake.set()
        return True

    def _fed_picks(self) -> list[SleeperPick] | None:
        """The fed picks to use in place of a read of Sleeper's: only while fresh, not
        past the time Sleeper is asked to check them, and only if they agree with every
        pick already on the board (a feed can add picks, never change or take away)."""
        fed = self._fed
        if fed is None or not self._fed_in_use():
            return None
        if self._monotonic() - self._verified_at >= self._config.verify_seconds:
            return None
        by_no = {p.pick_no: _made(p) for p in fed.picks}
        if any(by_no.get(no) != made for no, made in self._seen.items()):
            self._fed = None
            return None
        return fed.picks

    def _distrust(self, why: str) -> None:
        """Sleeper contradicted what was fed: drop it and refuse feeds for a while, so
        a feed that keeps saying the same wrong thing can't keep it on the board."""
        log.warning("draft %s: %s; reading Sleeper itself for a while", self._draft_id, why)
        self._fed = None
        self._distrust_until = self._monotonic() + self._config.distrust_seconds

    def _check_fed_block(self, real: SleeperDraft, fed: _Fed | None, read_at: float) -> None:
        """A read of the draft, begun at ``read_at`` when ``fed`` was the latest feed,
        that contradicts what was fed about the block. ``fed`` was read from Sleeper
        before ``real``, so a different block is only news if Sleeper says something
        has happened since. It is a lie if Sleeper says nothing has, or if the fed
        draft tells of an action later than any Sleeper knows of."""
        self._checked_moment = _moment(real)
        if fed is None or fed.draft is None:
            return
        if read_at - fed.draft_at >= 2 * self._config.picks_seconds:
            return
        claimed = _moment(fed.draft)
        if claimed < self._checked_moment:
            return  # older than Sleeper's answer: _fed_draft won't use it again
        if claimed > self._checked_moment or _said(map_block(fed.draft)) != _said(map_block(real)):
            self._distrust("the fed auction block is not what Sleeper says")

    def _fed_draft(self) -> SleeperDraft | None:
        """The fed draft, if it is as new as a read of the draft would be (an auction's
        block changes by the second, so the extension feeds its draft that often)."""
        fed = self._fed
        if fed is None or fed.draft is None or not self._fed_in_use():
            return None
        now = self._monotonic()
        # As new as a read would be, and Sleeper itself has had its say lately.
        fresh = now - fed.draft_at < 2 * self._config.picks_seconds
        checked = now - self._draft_read_at <= self._config.verify_seconds
        current = _moment(fed.draft) >= self._checked_moment
        return fed.draft if fresh and checked and current else None

    def _draft_interval(self) -> float:
        if not self._fed_in_use():
            return self._config.draft_seconds * self._slowdown
        if self._is_auction:
            return self._config.verify_seconds  # its block is fed: check it as often
        return self._config.fed_draft_seconds

    async def wait_synced(self) -> None:
        """Return once :attr:`synced` is true."""
        await self._synced.wait()

    @classmethod
    async def for_league(
        cls, client: SleeperClient, league_id: str, *, config: PollingConfig | None = None
    ) -> SleeperDraftSource:
        """The source for a league's current draft: one that is under way if there is
        one, else the one the league names as its own (a draft set up and never used can
        be left beside it), else one still to come, else the most recent finished one.
        The order Sleeper lists them in is not relied on."""
        drafts = await client.get_league_drafts(league_id)
        if not drafts:
            raise NotFoundError(f"league {league_id} has no drafts")
        current = max(drafts, key=_currency)
        if len(drafts) > 1 and _STATUS_RANK.get(current.status, 0) < _STATUS_RANK["drafting"]:
            named = await _named_draft(client, league_id)
            current = next((d for d in drafts if d.draft_id == named), current)
        return cls(client, current.draft_id, config=config)

    # ------------------------------------------------------------ one-shot reads

    async def load_context(self) -> DraftContext:
        draft = await self._client.get_draft(self._draft_id, fresh=True)
        return await self._context_for(draft)

    async def _time_of_latest(self, observed_at: datetime) -> datetime | None:
        """When the latest pick of a picks read was made: the draft's ``last_picked``,
        read *after* the picks. That read is about the latest pick Sleeper has; it is
        the one the picks read saw unless another was made in between, and such a pick
        has a time after ``observed_at`` (when the picks were read), so a time after
        it is not taken. ``None`` when Sleeper gives none or the read fails: the pick
        then only says when it was seen.

        Sleeper does put a shared cache in front of these endpoints, so every read
        here asks for a fresh answer (``fresh=True``, see
        :data:`~ontheclock.adapters.sleeper.client.FRESH_PARAM`); a cached draft
        answer older than the picks answer would give an earlier pick's time."""
        try:
            draft = await self._client.get_draft(self._draft_id, fresh=True)
        except (PlatformUnavailableError, UnexpectedPayloadError) as exc:
            log.info("draft %s: no time for the latest pick (%s)", self._draft_id, exc)
            return None
        made = from_epoch_ms(draft.last_picked)
        if made is None or made > observed_at:
            return None
        return made

    async def fetch_picks(self, context: DraftContext) -> list[DraftPick]:
        """Every pick made so far. A pick that doesn't fit ``context`` (e.g. it is past
        the last pick) raises :class:`UnexpectedPayloadError`: reload the context."""
        observed_at = self._clock()
        picks = await self._client.get_draft_picks(self._draft_id, fresh=True)
        return [self._map(p, context, observed_at) for p in sorted(picks, key=_pick_no)]

    def _map(self, pick: SleeperPick, context: DraftContext, observed_at: datetime) -> DraftPick:
        listing = None if self._players is None else self._players()
        entry = None if listing is None else listing.get(pick.player_id)
        try:
            listed = None if entry is None else entry.position
            return map_pick(pick, context, observed_at, listed=listed)
        except (ValueError, KeyError) as exc:  # includes pydantic's ValidationError
            raise UnexpectedPayloadError(
                f"pick {pick.pick_no} does not fit draft {self._draft_id}: {exc}"
            ) from exc

    async def _context_for(self, draft: SleeperDraft) -> DraftContext:
        league_data = older = traded = None
        if draft.league_id is not None:
            older = self._league_data
            if self._league_outdated(draft):
                self._league_stale = True
            league_data = await self._load_league_data(draft.league_id)
            traded = await self._client.get_traded_picks(draft.draft_id, fresh=True)
        self._known = (draft, None if traded is None else _trades(traded, draft.season))
        try:
            return self._build(draft, league_data, traded)
        except (UnexpectedPayloadError, ValueError, KeyError) as exc:
            if older is not None and older is not league_data:
                # What the league says now can't be used: a draft never loses its
                # board for that.
                log.warning("draft %s: new league settings can't be used (%s)", self.draft_id, exc)
                self._league_data = older
                self._league_stale = True  # read again at the next refresh
                with suppress(UnexpectedPayloadError, ValueError, KeyError):
                    return self._build(draft, older, traded)
            raise UnexpectedPayloadError(
                f"draft {self._draft_id} has settings we can't use: {exc}"
            ) from exc

    def _build(
        self,
        draft: SleeperDraft,
        league_data: _LeagueData | None,
        traded: list[SleeperTradedPick] | None,
    ) -> DraftContext:
        if league_data is None:
            return build_context(draft)
        return build_context(
            draft,
            league=league_data.league,
            users=league_data.users,
            rosters=league_data.rosters,
            traded_picks=traded or [],
        )

    def _league_outdated(self, draft: SleeperDraft) -> bool:
        """Whether a commissioner may have changed the league since it was read: the
        draft has started, its order or settings changed, or it has not started and the
        copy is a few minutes old."""
        if self._league_data is None or self._known is None:
            return False
        before = self._known[0]
        if before.status == "pre_draft" and draft.status != "pre_draft":
            return True
        if _shape(before)[2:] != _shape(draft)[2:]:  # settings, order, rosters
            return True
        age = self._monotonic() - self._league_read_at
        return draft.status == "pre_draft" and age >= self._league_life

    async def _load_league_data(self, league_id: str) -> _LeagueData:
        """League, users and rosters, kept until they may have changed. A read that
        replaces a kept copy may fail: the old one stands, and the next refresh tries
        again."""
        older = self._league_data
        if older is not None and not self._league_stale:
            return older
        if older is not None and (
            self._monotonic() - self._league_read_at < self._config.draft_seconds
        ):
            return older  # still marked stale: a refresh a little later reads it
        fresh = older is not None
        if fresh:
            self._league_read_at = self._monotonic()  # a failed read counts too
        try:
            league, users, rosters = await asyncio.gather(
                self._client.get_league(league_id, fresh=fresh),
                self._client.get_league_users(league_id, fresh=fresh),
                self._client.get_league_rosters(league_id, fresh=fresh),
            )
        except (PlatformUnavailableError, UnexpectedPayloadError, NotFoundError) as exc:
            if older is None:
                raise
            log.info("draft %s: kept the league as it was (%s)", self._draft_id, exc)
            return older
        self._league_data = _LeagueData(league=league, users=users, rosters=rosters)
        self._league_stale = False
        self._league_read_at = self._monotonic()
        return self._league_data

    # ------------------------------------------------------------- live stream

    async def events(self) -> AsyncIterator[DraftEvent]:
        """Stream draft events until the draft completes.

        The first event is always :class:`ContextLoaded`, followed by a :class:`PickMade`
        for every pick already made (so a client that joins mid-draft catches up).
        Failing to load the draft at all raises; failures after that (Sleeper
        unreachable, or an answer we can't read) are retried with backoff and reported
        as :class:`SourceDegraded` / :class:`SourceRecovered`, until
        ``give_up_after_failures`` in a row, which raises
        :class:`PlatformUnavailableError`. ``max_watch_seconds`` without news of the
        draft raises :class:`WatchTimeoutError`.

        A single pick that doesn't fit the board (the commissioner added a round and we
        haven't re-read the draft yet) never ends the stream: it is held back, the draft
        is re-read at once, and the pick is sent as soon as it fits. If it still doesn't
        fit after the re-read, a :class:`SourceDegraded` says which pick is missing, so
        a client can warn that the board is incomplete; :class:`SourceRecovered` follows
        once no pick is missing (and the platform is reachable).
        """
        self._news_came()
        context = await self.load_context()
        self._start_over(context)
        yield ContextLoaded(context=context)

        failures = 0
        said_slow = False
        while True:
            if self._monotonic() >= self._deadline:
                raise WatchTimeoutError("nothing has happened in it for a long time")
            had_stuck_picks = bool(self._stuck)
            self._last_tick_at = self._monotonic()
            self._wake.clear()  # a hint from now on is about a pick this read may miss
            self._read_asked = False
            tick = asyncio.ensure_future(self._tick())
            try:
                if failures < self._config.degrade_after_failures and await self._is_slow(tick):
                    said_slow = True
                    yield SourceDegraded(
                        consecutive_failures=max(failures, 1),
                        message="Sleeper is slow to answer",
                    )
                done = await tick
            except (PlatformUnavailableError, UnexpectedPayloadError) as exc:
                for event in self._drain():
                    yield event
                failures += 1
                log.warning("Sleeper poll failed (%d in a row): %s", failures, exc)
                if failures >= self._config.give_up_after_failures and not self._fed_in_use():
                    raise PlatformUnavailableError(
                        f"gave up on draft {self._draft_id} after {failures} failed polls: {exc}"
                    ) from exc
                if failures == self._config.degrade_after_failures:
                    yield SourceDegraded(consecutive_failures=failures, message=str(exc))
                async for event in self._fed_until_retry(self._backoff(failures)):
                    yield event
                continue
            finally:
                if not tick.done():
                    tick.cancel()
                    await asyncio.gather(tick, return_exceptions=True)

            was_degraded = (
                failures >= self._config.degrade_after_failures or had_stuck_picks or said_slow
            )
            said_slow = False
            if was_degraded and not self._stuck:
                yield SourceRecovered()
            failures = 0
            events = self._drain()
            for event in events:
                yield event
            # The consumer asked for the next event, so it has handled all of these.
            # (Not synced if a second viewer arrived while this tick was reading.)
            if done or not self._reread:
                self._synced.set()
            if done:
                self._finished = True
                return
            if any(isinstance(e, PickMade | PicksInvalidated) for e in events):
                self._news_came()
            await self._wait_for_next_read()

    def _start_over(self, context: DraftContext) -> None:
        """A new stream: nothing of an earlier one's board is kept."""
        self._context = context
        self._seen.clear()
        self._unmapped.clear()
        self._stuck.clear()
        self._empty_polls, self._polled = 0, False
        self._synced.clear()
        self._finished, self._block, self._picks_mark, self._picks_tries = False, None, None, 0
        self._block_said = (None, None)
        self._checked_moment = 0
        self._doubted, self._claim, self._put_off = False, None, None
        self._sent.clear()
        self._fitted = (None, None)
        self._next_draft_check = self._monotonic() + self._draft_interval()

    async def _is_slow(self, tick: asyncio.Future[bool]) -> bool:
        """True if ``tick``, on a running draft, is still unanswered after
        ``SLOW_SECONDS``."""
        if self._live_context.status is not DraftStatus.DRAFTING:
            return False
        answered, _ = await asyncio.wait({tick}, timeout=self._slow_seconds)
        return not answered

    async def _fed_until_retry(self, seconds: float) -> AsyncIterator[DraftEvent]:
        """Wait ``seconds`` before asking Sleeper again, sending on meanwhile the picks
        the extension feeds. Asks Sleeper nothing."""
        until = self._monotonic() + seconds
        while True:
            self._wake.clear()
            self._take_fed_unchecked()
            events = self._drain()
            if any(isinstance(e, PickMade) for e in events):
                self._news_came()
            for event in events:
                yield event
            left = until - self._monotonic()
            if left <= 0 or not await self._nap(left):
                return

    def _take_fed_unchecked(self) -> None:
        """Add the fed picks although Sleeper could not be asked to check them: a fresh
        feed of the draft's only viewer, agreeing with every pick on the board."""
        fed = self._fed
        if fed is None or not self._fed_in_use() or self._finished:
            return
        current = {p.pick_no: p for p in fed.picks}
        if any(no not in current or _made(current[no]) != made for no, made in self._seen.items()):
            return
        self._add_new(current, self._clock())

    def _news_came(self) -> None:
        """The draft was opened, or a pick was made or taken back: the pick a hint was
        about is in, and ``max_watch_seconds`` runs from here (a slow draft goes on for
        weeks)."""
        self._follow_ups.clear()
        self._deadline = self._monotonic() + self._config.max_watch_seconds

    async def _wait_for_next_read(self) -> None:
        wait = self._next_wait()
        due = self._monotonic() + wait
        while True:
            if not await self._nap(wait):
                return
            if self._read_asked or self._reread or self._feed_worth_a_look():
                break
            self._wake.clear()  # the regular read stands
            wait = due - self._monotonic()
            if wait <= 0:
                return
        # Told a pick was just made, or fed: read now.
        gap = self._last_tick_at + NUDGE_MIN_GAP_SECONDS - self._monotonic()
        if gap > 0:
            await self._sleep(gap)
        if self._hinted:
            # Read again shortly if it isn't on Sleeper's answer yet. (Not after a
            # feed: it brings its own picks, and the follow-ups would use up the hint
            # allowance, which an auction's sales are paid from.)
            self._follow_ups = list(FOLLOW_UP_SECONDS)
            self._hinted = False

    def look_now(self) -> bool:
        """A hint that a pick was just made (the draft page heard it): read the picks
        now instead of at the next regular poll. True if the hint was taken; False
        when the stream isn't running, the draft is over, it is an auction (whose
        draft is read every ``picks_seconds`` anyway, see :meth:`_tick`), or the hint
        budget (``nudged_polls_per_minute``) is spent, and polling carries on as usual."""
        context = self._context
        if context is None or context.status is DraftStatus.COMPLETE:
            return False
        if context.settings.draft_type is DraftType.AUCTION:
            return False
        if self._wake.is_set() and self._read_asked:
            self._hinted = True
            return True  # a read is already coming
        if not self._take_token():
            return False
        self._hinted = True
        self._read_asked = True
        self._wake.set()
        return True

    def _feed_worth_a_look(self) -> bool:
        """Whether a feed is looked at now, before the next regular read: when it answers
        without a call to Sleeper, or, while the draft is not running, when it has picks
        the board doesn't and the hint allowance pays for the read (the draft, its traded
        picks and maybe the picks)."""
        if self._live_context.status is DraftStatus.DRAFTING:
            if self._fed_picks() is None:
                return False
            return not self._is_auction or self._fed_draft() is not None
        # (Before the start no picks have been checked, so ``_fed_picks`` has none.)
        fed = self._fed
        if fed is None or not self._fed_in_use():
            return False
        return any(p.pick_no not in self._seen for p in fed.picks) and self._take_token(2)

    def _take_token(self, calls: int = 1) -> bool:
        rate = self._config.nudged_polls_per_minute / 60 / self._slowdown
        if rate <= 0:
            return False
        now = self._monotonic()
        self._tokens = min(NUDGE_BURST, self._tokens + max(0.0, now - self._tokens_at) * rate)
        self._tokens_at = now
        if self._tokens < calls:
            return False
        self._tokens -= calls
        return True

    def _next_wait(self) -> float:
        """Until the next read: a follow-up after a hint, while the pick it was about
        hasn't shown up and the budget allows; otherwise the regular cadence."""
        if (
            self._follow_ups
            and self._live_context.status is DraftStatus.DRAFTING
            and self._take_token()
        ):
            return self._follow_ups.pop(0)
        self._follow_ups.clear()
        return self._interval()

    async def _nap(self, seconds: float) -> bool:
        """Wait ``seconds``, or less if :meth:`look_now` is called. True if it was."""
        if not self._wake.is_set():
            sleeping = asyncio.ensure_future(self._sleep(seconds))
            woken = asyncio.ensure_future(self._wake.wait())
            try:
                await asyncio.wait({sleeping, woken}, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in (sleeping, woken):
                    task.cancel()
                await asyncio.gather(sleeping, woken, return_exceptions=True)
        return self._wake.is_set()

    @property
    def _live_context(self) -> DraftContext:
        if self._context is None:
            raise RuntimeError("events() has not loaded the draft yet")
        return self._context

    def _drain(self) -> list[DraftEvent]:
        events, self._pending = self._pending, []
        return events

    def slow_by(self, factor: float) -> None:
        """Read this draft ``factor`` times less often, picks, extra reads for hints and
        the draft itself alike (the server reads more drafts than its call budget pays
        for)."""
        self._slowdown = max(1.0, factor)

    def slow_start_by(self, factor: float) -> None:
        """Look ``factor`` times less often for the start (more drafts are about to start
        than the call budget can watch that closely); never slower than the waiting pace."""
        self._start_slowdown = max(1.0, factor)

    @property
    def near_start(self) -> bool:
        """True while the draft is waiting and its start time is close."""
        return self._context is not None and self._until_near_start() == 0.0

    def _until_near_start(self) -> float | None:
        """Seconds until the draft is looked at often (0: it is now); ``None`` if never."""
        context = self._live_context
        start = context.start_time
        if context.status is not DraftStatus.PRE_DRAFT or start is None:
            return None
        now = self._clock()
        if now > start + NEAR_AFTER:
            return None
        return max(0.0, (start - NEAR_BEFORE - now).total_seconds())

    def _interval(self) -> float:
        if self._live_context.status is DraftStatus.DRAFTING:
            return self._config.picks_seconds * self._slowdown
        until = self._until_near_start()
        if until == 0.0:
            slowed = self._near_start_seconds * max(self._slowdown, self._start_slowdown)
            return min(slowed, self._config.pre_draft_seconds)
        # Waiting for the draft to start: a fed draft is looked at half as often.
        base = (
            self._config.pre_draft_seconds
            if self._live_context.status is DraftStatus.PRE_DRAFT
            else self._config.idle_seconds
        )
        wait = base * (2 if self._fed_in_use() else 1)
        return wait if until is None else min(wait, max(until, 1.0))  # not past the opening

    def _backoff(self, failures: int) -> float:
        base = self._interval()
        # Capped: a fed draft is never given up on, and 2 ** 1000 would overflow a float.
        return float(min(base * 2 ** min(failures - 1, 20), self._config.max_backoff_seconds))

    @property
    def _is_auction(self) -> bool:
        return self._live_context.settings.draft_type is DraftType.AUCTION

    async def _tick(self) -> bool:
        """One polling step. Appends events to ``self._pending``; True when finished.

        In an auction the draft is read every time, for who is up for bids, and the
        picks only when :meth:`_picks_due` says so."""
        if await self._still_waiting():
            return False
        status = self._live_context.status
        reread = self._reread  # set during this tick, it stays set for the next one
        doubted = self._doubted
        refreshed = (
            reread
            or doubted
            or status is not DraftStatus.DRAFTING
            or self._monotonic() >= self._next_draft_check
        )
        draft: SleeperDraft | None = None
        if refreshed:
            fed, read_at = self._fed, self._monotonic()
            self._doubted = False  # a feed during this read asks for another
            try:
                draft = await self._refresh_context()
            except (PlatformUnavailableError, UnexpectedPayloadError):
                self._doubted = self._doubted or doubted
                raise
            status = self._live_context.status
            if self._is_auction:
                self._check_fed_block(draft, fed, read_at)
        elif self._is_auction:
            draft = self._fed_draft() or await self._read_draft()
        if draft is not None and self._is_auction:
            self._note_block(draft)

        if (
            status is DraftStatus.COMPLETE
            or (status is DraftStatus.DRAFTING and self._picks_due(draft, refreshed))
            or (status is DraftStatus.PAUSED and self._paused_picks_due())
            or (status is DraftStatus.PRE_DRAFT and self._has_keepers())
        ):
            changed = await self._poll_picks()
            if draft is not None and self._is_auction:
                self._picks_read(draft, changed)
        self._refit()
        if status is not DraftStatus.PAUSED:
            self._paused_read_at = -math.inf  # the next pause reads at once
        if reread:
            self._reread = False
        # An empty answer not yet believed is not the final board: look again.
        return status is DraftStatus.COMPLETE and self._empty_polls in (0, EMPTY_POLLS_TO_BELIEVE)

    async def _still_waiting(self) -> bool:
        """Near the start the draft alone is read: True when it says what it said before,
        so there is nothing else to do this time. The traded picks and the league are
        still read every ``pre_draft_seconds``."""
        if self._reread or self._doubted or not self.near_start or self._known is None:
            return False
        if self._monotonic() - self._all_read_at >= self._config.pre_draft_seconds:
            return False
        draft, known = await self._read_draft(), self._known[0]
        return _shape(draft) == _shape(known) and draft.start_time == known.start_time

    def _note_block(self, draft: SleeperDraft) -> None:
        news = map_block(draft)
        said = _said(news)
        if said != self._block_said:
            self._block = news.block
            self._block_said = said
            self._pending.append(news)

    def _picks_due(self, draft: SleeperDraft | None, refreshed: bool) -> bool:
        """Whether this tick reads the picks: always, but in an auction. There: on the
        stream's first read and at every regular refresh, and when the draft says a
        player has been sold since the picks last had every sale, paid from the hint
        allowance (so an auction costs no more a minute than a snake). Fed picks cost no
        read of Sleeper, so none of the allowance."""
        if draft is None or not self._is_auction or refreshed or not self._polled:
            return True
        if draft.last_picked == self._picks_mark:
            return False
        return self._fed_picks() is not None or self._take_token()

    def _refit(self) -> None:
        """The player list has arrived (or changed), or the league's spots have: picks
        already sent whose position reads differently now are sent again."""
        listing = None if self._players is None else self._players()
        roster = self._live_context.roster
        if listing is None or (listing is self._fitted[0] and roster == self._fitted[1]):
            return
        self._fitted = (listing, roster)
        for pick_no, (own, pick) in self._sent.items():
            entry = listing.get(pick.player.platform_id)
            listed = None if entry is None else entry.position
            position = fitting_position(own, listed, roster)
            if position is not pick.player.position:
                player = pick.player.model_copy(update={"position": position})
                pick = pick.model_copy(update={"player": player})
                self._sent[pick_no] = (own, pick)
                self._pending.append(PickMade(pick=pick))

    def _has_keepers(self) -> bool:
        """Whether kept players may already sit on the board of a draft that has not
        started: the commissioner puts each one in its round beforehand."""
        context = self._live_context
        return context.league_kind is LeagueKind.KEEPER or bool(context.keepers)

    def _paused_picks_due(self) -> bool:
        """While paused the picks are read every ``idle_seconds``, however often the
        stream is woken; fed picks cost nothing and are always looked at."""
        if self._fed_picks() is not None:
            return True
        now = self._monotonic()
        if now - self._paused_read_at < self._config.idle_seconds:
            return False
        self._paused_read_at = now
        return True

    def _picks_read(self, draft: SleeperDraft, changed: bool) -> None:
        """An auction's picks were just read, with ``draft`` read before them. The sale
        the draft told of is in once the board changed, or after a second read (Sleeper's
        picks answer can lag its draft answer by a moment; the regular refresh catches
        anything later still). A fed list without it is not a read: the next may have it."""
        if draft.last_picked == self._picks_mark or (self._picks_were_fed and not changed):
            return
        self._picks_tries += 1
        if changed or self._picks_tries >= SALE_READS:
            self._picks_mark, self._picks_tries = draft.last_picked, 0

    async def _read_draft(self) -> SleeperDraft:
        draft = await self._client.get_draft(self._draft_id, fresh=True)
        self._draft_read_at = self._monotonic()
        return draft

    async def _refresh_context(self) -> SleeperDraft:
        """Read the draft (and its traded picks) again; returns the draft read."""
        old = self._live_context
        draft = await self._read_draft()
        self._all_read_at = -math.inf  # until it works, no short looks near the start
        new = await self._context_for(draft)
        self._all_read_at = self._monotonic()
        self._next_draft_check = self._monotonic() + self._draft_interval()
        self._context = new
        if new.model_copy(update={"status": old.status}) != old:
            self._pending.append(ContextLoaded(context=new))
        if new.status is not old.status:
            log.info("draft %s: %s -> %s", self._draft_id, old.status, new.status)
            self._pending.append(StatusChanged(previous=old.status, current=new.status))
        return draft

    async def _poll_picks(self) -> bool:
        """Read the picks. True if the board changed (a pick made, undone or changed)."""
        held = len(self._pending)
        await self._read_picks()
        return any(isinstance(e, PickMade | PicksInvalidated) for e in self._pending[held:])

    async def _picks_now(self) -> list[SleeperPick]:
        """The picks to work from: the fed ones while they can be trusted, else Sleeper's.
        Once the draft is complete the picks are the last word, so they are Sleeper's."""
        over = self._live_context.status is DraftStatus.COMPLETE
        fed = None if over else self._fed_picks()
        self._picks_were_fed = fed is not None
        if fed is not None:
            return fed
        raw = await self._client.get_draft_picks(self._draft_id, fresh=True)
        self._verified_at = self._monotonic()
        return raw

    def _invalidate(self, from_pick_no: int) -> None:
        """Picks from ``from_pick_no`` were undone or changed. If a feed supplied them,
        it was wrong (or the commissioner undid them): it is not believed for a while."""
        log.info("draft %s: picks from %d were undone or changed", self._draft_id, from_pick_no)
        self._seen = {k: v for k, v in self._seen.items() if k < from_pick_no}
        self._sent = {k: v for k, v in self._sent.items() if k < from_pick_no}
        self._pending.append(PicksInvalidated(from_pick_no=from_pick_no))
        if self._fed is not None:
            self._distrust("Sleeper removed a pick that was fed")

    async def _read_picks(self) -> None:
        raw = await self._picks_now()
        # A board that had picks and is suddenly empty is more often a glitch than a
        # reset. Believe it only when the next poll says so too.
        if raw or len(self._seen) <= 1:
            self._empty_polls = 0
        else:
            self._empty_polls += 1
            if self._empty_polls < EMPTY_POLLS_TO_BELIEVE:
                log.warning(
                    "draft %s: Sleeper returned no picks (%d were on the board); checking again",
                    self._draft_id, len(self._seen),
                )  # fmt: skip
                return
        current = {p.pick_no: p for p in raw}

        changed = [
            pick_no
            for pick_no, made_as in self._seen.items()
            if pick_no not in current or _made(current[pick_no]) != made_as
        ]
        if changed:
            self._invalidate(min(changed))

        observed_at = self._clock()
        # Only the picks already on the board when the stream starts (someone opening
        # the panel mid-draft) need the platform's time: a pick seen live is seen
        # within one poll of being made.
        # A keeper sits on a late pick number but was not the latest pick made.
        latest = (
            max((no for no, p in current.items() if not p.is_keeper), default=None)
            if not self._polled
            else None
        )
        stamp = self._add_new(current, observed_at, latest)
        self._polled = True
        if stamp is not None:
            made = await self._time_of_latest(observed_at)
            event = self._pending[stamp]
            if made is not None and isinstance(event, PickMade):
                stamped = event.pick.model_copy(update={"picked_at": made})
                self._pending[stamp] = PickMade(pick=stamped)
                self._sent[stamped.pick_no] = (self._sent[stamped.pick_no][0], stamped)

        if (
            self._live_context.status is DraftStatus.DRAFTING
            and len(self._seen) >= self._live_context.settings.total_picks
        ):
            # Board is full: check for "complete" on the next tick, not in up to 30 s.
            self._next_draft_check = self._monotonic()

    def _add_new(
        self,
        current: Mapping[int, SleeperPick],
        observed_at: datetime,
        latest: int | None = None,
    ) -> int | None:
        """Append a :class:`PickMade` for each pick of ``current`` not yet on the board.
        Returns where in ``_pending`` pick ``latest`` went, if it did."""
        self._unmapped &= current.keys()
        self._stuck &= current.keys()
        newly_held: list[str] = []
        stamp: int | None = None
        for pick_no in sorted(current.keys() - self._seen.keys()):
            sleeper_pick = current[pick_no]
            try:
                pick = self._map(sleeper_pick, self._live_context, observed_at)
            except UnexpectedPayloadError as exc:
                if pick_no not in self._unmapped:
                    self._unmapped.add(pick_no)
                    newly_held.append(str(exc))
                elif pick_no not in self._stuck:
                    # The draft has been re-read since the first try and the pick still
                    # has no place: tell the consumer its board is missing a pick.
                    self._stuck.add(pick_no)
                    log.warning("%s, even after re-reading the draft", exc)
                    self._pending.append(
                        SourceDegraded(
                            consecutive_failures=2,
                            message=f"{exc}; the board is missing this pick",
                        )
                    )
                continue
            if pick_no == latest:
                stamp = len(self._pending)
            self._unmapped.discard(pick_no)
            self._stuck.discard(pick_no)
            self._seen[pick_no] = _made(sleeper_pick)
            self._sent[pick_no] = (map_player(sleeper_pick).position, pick)
            self._pending.append(PickMade(pick=pick))

        if newly_held:
            # Most likely our copy of the draft is out of date: re-read it on the next
            # tick. If the same pick still doesn't fit afterwards it is reported once as
            # missing, and waits for the regular refresh (no re-read on every poll).
            more = f" (and {len(newly_held) - 1} more)" if len(newly_held) > 1 else ""
            log.warning("%s%s; re-reading the draft and trying again", newly_held[0], more)
            self._next_draft_check = self._monotonic()
        return stamp


def _said(news: AuctionBlockChanged) -> tuple[AuctionBlock | None, int | None]:
    """What the draft says about the block: who is up, or with nobody up, who chooses."""
    return (news.block, news.nominating_slot)


def _moment(draft: SleeperDraft) -> int:
    """Sleeper's time (epoch milliseconds) of the latest thing a read of the draft
    tells of: a nomination, bid or sale in an auction. 0 when it says none."""
    action = None if draft.metadata is None else draft.metadata.last_action_at
    return max(action or 0, draft.last_picked or 0)


def _pick_no(pick: SleeperPick) -> int:
    return pick.pick_no


LEAGUE_SECONDS = 300.0
"""Before the start the league is read again this long after it was read, plus up to
LEAGUE_SPREAD seconds."""
LEAGUE_SPREAD = 60
EMPTY_POLLS_TO_BELIEVE = 2
NUDGE_MIN_GAP_SECONDS = 0.4
"""The least time between two picks reads, however many hints come."""
NUDGE_BURST = 3
"""Hinted reads that may come together before ``nudged_polls_per_minute`` paces them."""
FOLLOW_UP_SECONDS = (0.6, 1.2)
"""After a hinted read that found nothing new, read again after these waits in turn:
Sleeper's picks answer may lag its own page by a moment."""
MAX_NUDGED_POLLS_PER_MINUTE = 120.0
SALE_READS = 2
"""Picks reads an auction spends on one sale the draft told of, at most."""
_STATUS_RANK = {"drafting": 3, "paused": 3, "pre_draft": 2, "complete": 1}


_Trade = tuple[int, int, int]


def _trades(traded: list[SleeperTradedPick], season: str) -> frozenset[_Trade]:
    """The trades of this season's picks that move a pick: round, whose, who has it."""
    return frozenset(
        (t.round, t.roster_id, t.owner_id)
        for t in traded
        if t.season == season and t.roster_id != t.owner_id
    )


def _shape(draft: SleeperDraft) -> tuple[object, ...]:
    """What of a draft changes the board: not its metadata, which an auction changes
    with every bid."""
    return (
        draft.type,
        draft.status,
        draft.settings.model_dump_json(),
        tuple(sorted((draft.draft_order or {}).items())),
        tuple(sorted((draft.slot_to_roster_id or {}).items())),
    )


_Made = tuple[str, int, int | None]


def _made(pick: SleeperPick) -> _Made:
    """What of a pick the board shows: the player, the team and the price. Not who
    pressed the button, which may arrive late."""
    team = pick.roster_id if pick.roster_id is not None else pick.draft_slot
    return pick.player_id, team, pick.metadata.amount


async def _named_draft(client: SleeperClient, league_id: str) -> str | None:
    """The league's own ``draft_id``; ``None`` when it names none or can't be read."""
    try:
        return (await client.get_league(league_id)).draft_id
    except AdapterError as exc:
        log.info("league %s: its own draft is not known (%s)", league_id, exc)
        return None


def _currency(draft: SleeperDraft) -> tuple[int, str, int]:
    """Sort key for "which of a league's drafts is the current one"."""
    return (_STATUS_RANK.get(draft.status, 0), draft.season, draft.start_time or 0)
