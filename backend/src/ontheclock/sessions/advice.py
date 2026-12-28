"""Pick advice for the drafts the server follows.

Advice joins three things the server already has or can get: the followed draft (the
engine), the availability report for the team (see :mod:`.predictions`) and projected
season points for every player in the league's scoring (the **baselines**). This
module gets the third and serves the result.

**Projections** are read from the platform once per season and kept
(:class:`ProjectionStore`): the payload is a few megabytes and changes at most daily.
It is read again after ``projections_ttl_seconds``. Advice on a followed draft wants
the players' injury statuses from the same day, so for it the payload is stale after
``projections_live_ttl_seconds``: the one held is served and the new one is read
behind it (nobody on the clock waits for that). If that read fails, the payload
already held keeps being used, and nothing is asked of the platform again for
``projections_retry_seconds``, so an outage there costs one call a minute, not one per
request. Each league's own scoring of the payload is worked out once and kept.

**A restart** does not lose them: each good read is also saved (:mod:`.kept`), and at
start the saved copies are used at once while a fresh read is made. A read that fails,
or answers with under half the players of the copy held, keeps that copy. It is never
taken for "not projected yet": only with no copy at all does the season before stand
in, and the answer says the season could not be read (``projections.unread``).

**Which seasons.** The season comes from the draft, and anyone can ask about any draft,
so it is not the caller who decides what the server reads: there is advice for the
season being played and the next one (:func:`seasons_with_projections`), and a draft of
any other season is refused before anything is read. The store has its own floor as
well: once it holds ``max_seasons`` seasons, a read that would push one of them out
happens at most once per ``projections_retry_seconds``.

**Before next season is projected.** Drafts for next season are held months before
the platform projects it (mock drafts above all; in December 2026 the 2027 payload
is every player with draft positions and no points). Such a draft is advised on the
projections of the season being played, and the answer says so
(``projections.stands_in_for``). One step back only, and only for next season.

**Research is optional too.** With a research folder (:mod:`.findings`), the findings
in it are applied to the projections, after they have passed the check of a researched
board. Without one, or when the findings fail the check or are too old, every player's
number is his projection, and the answer says so (``research``).

**Odds are optional.** A draft that can't be predicted, or a server with no models,
still gets advice: players are then ranked by what they add today, and the answer says
why there are no odds. Only "the prediction is not ready yet" is passed on as *ask
again*, because a moment later the better answer exists.

**Advice doesn't wait for the newest odds.** A simulation takes a second or more on a
small server, and the moment that matters, the team's turn coming up, is right after
a pick. So advice uses the most recent report that is still about the team's next two
picks (:meth:`PredictionService.recent`): one from a board a pick or a few old, worked
out while the other teams were picking. The answer names the board its odds come from
(``odds_engine_version``); the report for the board as it is now is started at the
same time, and advice asked for once it is in uses it. Only when there is no such
report (the first one of a draft, or right after the team's own pick) does advice wait
for the simulation.

**Working it out** takes 20 to 100 ms of processor time, so like the simulations it
happens on a worker thread, on a copy of the draft's engine:

* **on several processors**: with ``AdviceLimits.workers`` of 2 or more the calculations
  run in that many worker processes (:class:`_ProcessWorkers`), so advice uses every
  core the server has, not the one a thread of this process is held to by the
  interpreter. With 1 (a one core server) they stay on a thread, with no process and no
  extra memory. Either way the answer is the same. A worker is sent the draft's engine
  copy and the report; the season's rows go once, through a file every worker reads and
  keeps (two at most), not with every request;
* one calculation per draft and team at a time; requests that arrive while it runs
  for the same state get its result;
* the last advice per draft and team is kept and served until the draft, the odds or
  the projections change;
* at most ``workers + max_queued`` calculations are running or waiting, and one client
  may have ``per_client`` of its own; past that a request is told to come back;
* a request waits at most ``timeout_seconds``; a calculation that is under way
  finishes and its result is there for the retry.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import multiprocessing
import os
import pickle
import shutil
import tempfile
import threading
import time
from collections import Counter, OrderedDict
from collections.abc import Awaitable, Callable, Iterable, Mapping
from concurrent.futures import Future, ProcessPoolExecutor, ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import NamedTuple, Protocol

from pydantic import Field

from ontheclock.adapters.espn.players import SleeperIndex, is_unnamed
from ontheclock.adapters.sleeper.projections import (
    LIST_FIELDS,
    MAX_ROWS,
    ProjectionBoard,
    SleeperStatRow,
    listed_places,
    player_name,
    position_of,
    season_baselines,
    standard_points,
)
from ontheclock.adapters.yahoo.players import is_unnamed as is_unnamed_yahoo
from ontheclock.domain.enums import DraftType, DynastyDraftKind, Platform, PlayerPool, Position
from ontheclock.domain.models import DomainModel, DraftContext, PlayerRef, ScoringSettings
from ontheclock.dynasty import live as dynasty_live
from ontheclock.dynasty.live import (
    DynastyView,
    dynasty_baselines,
    dynasty_view,
    pool_baselines,
    room_pool,
)
from ontheclock.engine import DraftEngine
from ontheclock.prediction.corpus import scoring_bucket
from ontheclock.prediction.live import AvailabilityReport, PredictionUnavailableError
from ontheclock.recommend.live import AdviceUnavailableError, DraftAdvice, advise_draft
from ontheclock.recommend.picks import AdviceSettings
from ontheclock.sessions.consensus import ExpertMix, ExpertRanksUsed
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.sessions.findings import FindingsSource, Researched, ResearchUsed
from ontheclock.sessions.hub import DraftSession
from ontheclock.sessions.kept import KeptCopies
from ontheclock.sessions.news import NewsChecks
from ontheclock.sessions.places import AdvicePlaces
from ontheclock.sessions.planning import Planning, PlanRequest
from ontheclock.sessions.predictions import (
    PlanningBasis,
    PredictionService,
    PredictionSupersededError,
    Words,
)
from ontheclock.sessions.tasks import looked_at, stop_tasks
from ontheclock.sessions.urgency import UrgentGate, make_room, picks_away

log = logging.getLogger(__name__)

ProjectionFetch = Callable[[str], Awaitable[list[SleeperStatRow]]]
"""Reads one season's projection rows from the platform."""


class AdviceNotSetUpError(AdviceUnavailableError):
    """This server has no projection source, so it gives no advice."""


class ProjectionsUnavailableError(Exception):
    """The projections could not be read and none are held. Ask again later."""


class AdviceFullError(Exception):
    """Every place for advice is taken (:mod:`.places`): this draft is asked to wait."""


class AdviceBusyError(Exception):
    """The advice is not ready in time, or too much is waiting. Ask again."""


MAX_AUTO_WORKERS = 4
"""Most advice worker processes chosen by themselves (each costs memory)."""


def advice_cores() -> int:
    """Advice workers for this machine: one per core this process may run on, at most
    :data:`MAX_AUTO_WORKERS`."""
    try:
        cores = len(os.sched_getaffinity(0))
    except AttributeError:  # not on every system
        cores = os.cpu_count() or 1
    return max(1, min(cores, MAX_AUTO_WORKERS))


@dataclass(frozen=True)
class AdviceLimits:
    workers: int = 1
    processes: bool = True
    """With 2 or more ``workers``: run them as processes (False: threads of this process,
    which tests use to hold a calculation)."""
    max_queued: int = 8
    """Calculations that may wait for a worker."""
    per_client: int = 4
    timeout_seconds: float = 10.0
    max_kept: int = 200
    """Advice kept, one per draft and team, the least recently asked for dropped first."""
    projections_ttl_seconds: float = 6 * 3600.0
    projections_live_ttl_seconds: float = 3600.0
    """While a draft is open: how old the payload may get before it is read again."""
    projections_retry_seconds: float = 60.0
    max_seasons: int = 3
    """Three can be in play: from March to August the season before (standing in), this
    one and the next. With fewer, a request for one pushes another out, and its good
    copy with it."""
    max_boards: int = 16
    """League scorings of a payload kept at once."""

    def __post_init__(self) -> None:
        for name in ("workers", "per_client", "max_kept", "max_seasons", "max_boards"):
            if getattr(self, name) < 1:
                raise ValueError(f"{name} must be at least 1")
        if self.max_queued < 0:
            raise ValueError("max_queued must not be negative")
        for name in (
            "timeout_seconds",
            "projections_ttl_seconds",
            "projections_live_ttl_seconds",
            "projections_retry_seconds",
        ):
            if not getattr(self, name) > 0:
                raise ValueError(f"{name} must be more than 0")

    @property
    def capacity(self) -> int:
        return self.workers + self.max_queued


# ---------------------------------------------------------------------- projections


@dataclass(frozen=True)
class Payload:
    """One season's rows as read at one moment."""

    season: str
    rows: tuple[SleeperStatRow, ...]
    stamp: int
    """Goes up with every read: two payloads with the same stamp are the same rows."""
    read_at: float
    """On the store's monotonic clock (for its age)."""
    fetched: datetime | None = None
    """The same moment as a date and time, to tell people."""
    saved_copy: bool = False
    """Loaded from the copy on disk at start, and not read again since."""
    unread: bool = False
    """Standing in for a season that could not be read."""
    expert_ranks: ExpertRanksUsed | None = None
    """Set when the server mixes expert ranks into draft advice (:mod:`.consensus`):
    whether these rows have them. ``None``: the server doesn't."""

    @property
    def projected(self) -> int:
        """Rows that carry a projection. A season the platform has not projected yet
        can come back as no rows, or as rows of players with nothing in them."""
        return sum("pts_std" in row.stats for row in self.rows)


def _scoring_key(scoring: ScoringSettings) -> tuple[object, ...]:
    return (
        tuple(sorted(scoring.raw.items())),
        scoring.points_per_reception,
        scoring.passing_td_points,
        scoring.te_reception_bonus,
    )


class Boards(Protocol):
    """Something that scores a payload in a league's scoring: a :class:`BoardCache` or
    the :class:`ProjectionStore`."""

    def board(self, payload: Payload, scoring: ScoringSettings) -> ProjectionBoard: ...


class BoardCache:
    """Payloads in leagues' scorings, the latest ``size`` kept. The store has one, and so
    has each advice worker process."""

    def __init__(self, size: int) -> None:
        self._size = size
        self._boards: OrderedDict[tuple[object, ...], ProjectionBoard] = OrderedDict()
        self._lock = threading.Lock()

    def board(self, payload: Payload, scoring: ScoringSettings) -> ProjectionBoard:
        """The payload in one league's scoring. Safe to call from worker threads; two
        that ask for the same new board at once may both work it out, which is only
        wasted effort."""
        key = (payload.stamp, *_scoring_key(scoring))
        with self._lock:
            board = self._boards.get(key)
            if board is not None:
                self._boards.move_to_end(key)
                return board
        board = season_baselines(payload.rows, scoring)
        with self._lock:
            self._boards[key] = board
            self._boards.move_to_end(key)
            while len(self._boards) > self._size:
                self._boards.popitem(last=False)
        return board


class ProjectionStore:
    """Season projections, read rarely and shared by every draft (see the module
    docstring)."""

    def __init__(
        self,
        fetch: ProjectionFetch,
        limits: AdviceLimits | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        kept: KeptCopies | None = None,
    ) -> None:
        self._kept_copies = kept or KeptCopies(None)
        self._saving: set[asyncio.Task[None]] = set()
        self.limits = limits or AdviceLimits()
        self._fetch = fetch
        self._clock = clock
        self._payloads: OrderedDict[str, Payload] = OrderedDict()
        self._failed: dict[str, tuple[float, str]] = {}
        """Per season: when the last read failed, and how."""
        self._reading: dict[str, asyncio.Task[Payload]] = {}
        self._displaced_at: float | None = None
        """When a read was last started that pushes a held season out."""
        self._stamp = 0
        self._boards = BoardCache(self.limits.max_boards)
        self.reads = 0
        """How many times the platform was asked (for tests and logs)."""

    async def payload(self, season: str, *, live: bool = False) -> Payload:
        """The season's rows: the ones held if they are fresh enough, else read now.

        ``live`` (a draft is being followed): rows older than
        ``projections_live_ttl_seconds`` are still returned, and read again behind.

        Raises :class:`ProjectionsUnavailableError` if they can't be read and none
        are held.
        """
        held = self._payloads.get(season)
        now = self._clock()
        if held is not None and held.saved_copy:
            # Used at once; the fresh read is nobody's to wait for.
            self._payloads.move_to_end(season)
            self._refresh(season, now)
            return held
        if held is not None and now - held.read_at < self.limits.projections_ttl_seconds:
            self._payloads.move_to_end(season)
            if live and now - held.read_at >= self.limits.projections_live_ttl_seconds:
                self._refresh(season, now)
            return held
        failed = self._failed.get(season)
        if failed is not None and now - failed[0] < self.limits.projections_retry_seconds:
            if held is not None:
                return held
            raise ProjectionsUnavailableError(failed[1])
        reading = self._reading.get(season)
        if reading is None:
            if held is None and len(self._payloads) >= self.limits.max_seasons:
                # This read pushes another season out. Asking for seasons in turn must
                # not become a read per request.
                last = self._displaced_at
                if last is not None and now - last < self.limits.projections_retry_seconds:
                    raise ProjectionsUnavailableError(
                        f"projections for {season} are not held yet; ask again in a minute"
                    )
                self._displaced_at = now
            reading = self._start_read(season)
        try:
            # Shielded: the read is for everyone, whoever asked first.
            return await asyncio.shield(reading)
        except ProjectionsUnavailableError:
            held = self._payloads.get(season)
            if held is None:
                raise
            return held

    def load_kept(self, today: date) -> None:
        """Take up the saved copies of the seasons advice can be asked about, and start
        reading them again. Call once, at start, before the first request."""
        self._kept_copies.clear_unfinished()
        playing, upcoming = seasons_with_projections(today)
        wanted = {str(int(playing) - 1), playing, upcoming}
        seasons = [s for s in self._kept_copies.seasons() if s in wanted]
        for season in seasons[-self.limits.max_seasons :]:
            saved = self._kept_copies.load_projections(season)
            if saved is None:
                continue
            rows, fetched = saved
            self._stamp += 2
            self._payloads[season] = Payload(
                season, rows, self._stamp, self._clock(), fetched, saved_copy=True
            )
        now = self._clock()
        for season in list(self._payloads):
            self._refresh(season, now)

    def unread(self, stand_in: Payload) -> Payload:
        """``stand_in`` marked as used because another season could not be read. It has
        a stamp of its own, so advice worked out from the two is never mixed up."""
        return replace(stand_in, stamp=stand_in.stamp + 1, unread=True)

    def _start_read(self, season: str) -> asyncio.Task[Payload]:
        reading = asyncio.create_task(self._read(season), name=f"projections-{season}")
        self._reading[season] = reading
        reading.add_done_callback(looked_at)
        return reading

    def _refresh(self, season: str, now: float) -> None:
        """Read a held season again without anyone waiting: one read at a time, and
        none soon after one that failed."""
        failed = self._failed.get(season)
        if failed is not None and now - failed[0] < self.limits.projections_retry_seconds:
            return
        if season not in self._reading:
            self._start_read(season)

    async def _read(self, season: str) -> Payload:
        self.reads += 1
        try:
            rows = await self._fetch(season)
            if len(rows) > MAX_ROWS or any(row.week is not None for row in rows):
                raise ValueError("not a season's projections")
            payload = Payload(
                season, tuple(rows), self._stamp + 2, self._clock(), datetime.now(UTC)
            )
            held = self._payloads.get(season)
            if (
                held is not None
                and held.projected >= MIN_PROJECTED
                and payload.projected < held.projected * MIN_SHARE
            ):
                raise ValueError("far fewer players than the last good read")
        except Exception as exc:
            # Whatever it was (the platform, the payload, a fault of ours): no read
            # again for a while. The text may quote the platform; keep the kind, which
            # is enough to act on.
            problem = f"projections for {season} could not be read ({type(exc).__name__})"
            now, wait = self._clock(), self.limits.projections_retry_seconds
            self._failed = {s: f for s, f in self._failed.items() if now - f[0] < wait}
            self._failed[season] = (now, problem)
            log.warning("%s", problem)
            raise ProjectionsUnavailableError(problem) from None
        finally:
            # Over, however it ended: the next request that needs a read starts one.
            del self._reading[season]
        self._failed.pop(season, None)
        # Another season's read may have taken a stamp while this one was made.
        self._stamp += 2
        payload = replace(payload, stamp=self._stamp)
        if payload.projected >= MIN_PROJECTED and payload.fetched is not None:
            saving = asyncio.create_task(
                asyncio.to_thread(
                    self._kept_copies.save_projections, season, payload.rows, payload.fetched
                )
            )
            self._saving.add(saving)
            saving.add_done_callback(self._saving.discard)
            saving.add_done_callback(looked_at)
        self._payloads[season] = payload
        self._payloads.move_to_end(season)
        while len(self._payloads) > self.limits.max_seasons:
            self._payloads.popitem(last=False)
        return payload

    def new_stamp(self) -> int:
        """A stamp no other payload has, for rows made from one of the store's."""
        self._stamp += 2
        return self._stamp

    def board(self, payload: Payload, scoring: ScoringSettings) -> ProjectionBoard:
        """The payload in one league's scoring (:meth:`BoardCache.board`)."""
        return self._boards.board(payload, scoring)

    async def close(self) -> None:
        await stop_tasks(*self._reading.values())
        # A copy being written is finished, not cut off.
        await asyncio.gather(*self._saving, return_exceptions=True)


# --------------------------------------------------------------------------- advice


class ProjectionsUsed(DomainModel):
    """Where the baselines behind an advice came from."""

    season: str | None
    source: str | None
    as_of: datetime | None
    players: int
    rules_not_applied: dict[str, float]
    """League scoring rules no projection has a stat for; nobody's points include
    them."""
    standard_stats_unpaid: tuple[str, ...]
    stands_in_for: str | None = None
    """The draft's own season, when these are the season before's projections because
    its own are not out yet (a mock draft held months ahead). ``None``: they are the
    draft's season's."""
    read_at: datetime | None = None
    """When the server read the projections, and the injury statuses with them."""
    unread: bool = False
    """With ``stands_in_for``: the draft's season could not be read (it may well be
    out)."""
    days_old: int | None = None
    """Whole days since the platform was read, when that is one or more."""
    expert_ranks: ExpertRanksUsed | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        json_schema_extra={"x-omitted": True},
    )
    """Whether FantasyPros' expert ranks are mixed into these projections. Sent only by
    a server that has the mix switched on."""

    @classmethod
    def of(cls, board: ProjectionBoard, payload: Payload, draft_season: str) -> ProjectionsUsed:
        days = 0
        if payload.fetched is not None:
            days = (datetime.now(UTC) - payload.fetched).days
        return cls(
            season=board.season,
            source=board.source,
            as_of=board.as_of,
            players=len(board.baselines),
            read_at=payload.fetched,
            rules_not_applied=board.rules_not_applied,
            standard_stats_unpaid=board.standard_stats_unpaid,
            stands_in_for=draft_season if draft_season != payload.season else None,
            unread=payload.unread,
            days_old=days if days >= 1 else None,
            expert_ranks=payload.expert_ranks,
        )


class ServedAdvice(DomainModel):
    advice: DraftAdvice
    projections: ProjectionsUsed
    no_odds_because: str | None = None
    """Why the advice has no pick predictions behind it, when it has none."""
    injuries: dict[str, str] = Field(default_factory=dict)
    """Injury status by player key, as the source words it (``IR``, ``Out``,
    ``Questionable`` ...), for every player who has one: the suggestions' and those of
    the odds, which are sent apart. Read at ``projections.read_at``. Empty while another
    season's projections stand in (their statuses are that season's). Shown only:
    no value, order or chance depends on it."""
    research: ResearchUsed | None = None
    """The research findings behind the players' numbers, or why there are none.
    ``None``: this server has no research folder."""
    dynasty: DynastyView | None = None
    """In a dynasty draft: which one (startup or rookie draft), and the options' ages
    and points over the next seasons. ``None`` in any other draft."""
    plan_pending: bool = False
    """True only while a whole-draft check (:mod:`.planning`) is really under way for
    this board: these options are today's order, and the planner's may replace it. It
    clears (and the watchers are told) however the check ends."""

    def top(self, options: int) -> ServedAdvice:
        """This advice with its best ``options`` options only (in an auction, the
        players most worth to the team)."""
        advice = self.advice
        ranked = advice.advice.options
        if len(ranked) > options:
            trimmed = advice.advice.model_copy(update={"options": ranked[:options]})
            advice = advice.model_copy(update={"advice": trimmed})
        auction = advice.auction
        if auction is not None and len(auction.options) > options:
            cut = auction.model_copy(update={"options": auction.options[:options]})
            advice = advice.model_copy(update={"auction": cut})
        return self if advice is self.advice else self.model_copy(update={"advice": advice})

    def with_block(self, player_key: str | None) -> ServedAdvice:
        """In an auction, this advice with the row of the player up for bids
        (``player_key``) filled in, whatever his rank: the best-first list stays as it
        is. Unchanged when it is not an auction, nobody is up, or he has no row."""
        auction = self.advice.auction
        if auction is None or player_key is None:
            return self
        row = auction.row_of(player_key)
        if row is None:
            return self
        advice = self.advice.model_copy(
            update={"auction": auction.model_copy(update={"on_block": row})}
        )
        return self.model_copy(update={"advice": advice})


class Inputs(NamedTuple):
    """What advice on a draft is worked out from (see :meth:`AdviceService.inputs`)."""

    store: ProjectionStore
    payload: Payload
    researched: Researched | None


@dataclass(eq=False)
class _Job:
    version: int
    report: AvailabilityReport | None
    stamp: tuple[int, int, int]
    client: str | None
    urgency: Callable[[], int]
    """Picks until its team's turn, as the board stands when asked."""
    task: asyncio.Task[ServedAdvice] = field(init=False)
    has_worker: bool = False
    put_off: bool = False


@dataclass(eq=False)
class _Kept:
    session: DraftSession
    version: int
    report: AvailabilityReport | None
    stamp: tuple[int, int, int]
    served: ServedAdvice


_WORKER_BOARDS = BoardCache(4)
"""In a worker process: the payloads it has scored, in leagues' scorings."""
_WORKER_PAYLOADS: OrderedDict[str, Payload] = OrderedDict()
"""In a worker process: the payload files it has read, the newest two."""


def _work_remote(
    payload_file: str,
    engine: DraftEngine,
    manager_id: str,
    researched: Researched | None,
    report: AvailabilityReport | None,
    no_odds_because: str | None,
    settings: AdviceSettings | None,
    births: Mapping[str, date] | None,
    places: Mapping[str, float] | None,
) -> ServedAdvice:
    """In a worker process: :meth:`AdviceService._work` on the payload in ``payload_file``
    (read once, then kept)."""
    payload = _WORKER_PAYLOADS.get(payload_file)
    if payload is None:
        with open(payload_file, "rb") as handle:
            payload = pickle.load(handle)  # noqa: S301 - written by this server
        _WORKER_PAYLOADS[payload_file] = payload
        while len(_WORKER_PAYLOADS) > 2:
            _WORKER_PAYLOADS.popitem(last=False)
    else:
        _WORKER_PAYLOADS.move_to_end(payload_file)
    return AdviceService._work(
        _WORKER_BOARDS,
        engine,
        manager_id,
        payload,
        researched,
        report,
        no_odds_because,
        settings,
        births,
        places,
    )


class _ProcessWorkers:
    """Advice calculations in ``workers`` processes, started when first needed (and
    again after one dies). The payload's rows go to the workers as a file written once
    per read of the projections, not with every request."""

    KEPT_FILES = 3

    def __init__(self, workers: int) -> None:
        self._workers = workers
        self._pool: ProcessPoolExecutor | None = None
        self._dir: Path | None = None
        self._files: OrderedDict[int, Path] = OrderedDict()

    def submit(
        self,
        payload: Payload,
        engine: DraftEngine,
        manager_id: str,
        researched: Researched | None,
        report: AvailabilityReport | None,
        no_odds_because: str | None,
        settings: AdviceSettings | None,
        births: Mapping[str, date] | None,
        places: Mapping[str, float] | None,
    ) -> tuple[Future[ServedAdvice], ProcessPoolExecutor]:
        """The calculation, and the pool it runs in (to end that pool, and no other, if
        its worker dies)."""
        args = (
            str(self._payload_file(payload)),
            engine,
            manager_id,
            researched,
            report,
            no_odds_because,
            settings,
            births,
            places,
        )
        pool = self._pool_now()
        try:
            return pool.submit(_work_remote, *args), pool
        except BrokenProcessPool:
            # A worker died since the last calculation: start new ones.
            self.reset(pool)
            pool = self._pool_now()
            return pool.submit(_work_remote, *args), pool

    def _pool_now(self) -> ProcessPoolExecutor:
        if self._pool is None:
            # Workers come from a fork server that has imported the app once: they share
            # those pages with it instead of each importing (about 110 MB) its own.
            context = multiprocessing.get_context("forkserver")
            context.set_forkserver_preload([__name__])
            self._pool = ProcessPoolExecutor(max_workers=self._workers, mp_context=context)
        return self._pool

    def _payload_file(self, payload: Payload) -> Path:
        path = self._files.get(payload.stamp)
        if path is not None:
            self._files.move_to_end(payload.stamp)
            return path
        if self._dir is None:
            self._dir = Path(tempfile.mkdtemp(prefix="otc-advice-"))
        path = self._dir / f"payload-{payload.stamp}.pkl"
        part = path.with_suffix(".part")
        with part.open("wb") as handle:
            pickle.dump(payload, handle, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(part, path)
        self._files[payload.stamp] = path
        while len(self._files) > self.KEPT_FILES:
            _stamp, old = self._files.popitem(last=False)
            old.unlink(missing_ok=True)
        return path

    def reset(self, broken: ProcessPoolExecutor | None = None) -> None:
        """A worker died (its pool is unusable): end that pool; the next calculation
        starts a new one. Every job of a dead pool fails, one after another: only the
        pool that failed is ended, never a newer one that took its place. ``None``:
        whichever pool there is."""
        if broken is not None and broken is not self._pool:
            broken.shutdown(wait=False, cancel_futures=True)
            return
        pool, self._pool = self._pool, None
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)

    def close(self) -> None:
        self.reset()
        if self._dir is not None:
            shutil.rmtree(self._dir, ignore_errors=True)
            self._dir = None
        self._files.clear()


def _succeeded(done: asyncio.Task[ServedAdvice]) -> bool:
    """Whether a finished calculation has advice to give (not cancelled, no error)."""
    return not done.cancelled() and done.exception() is None


def seasons_with_projections(today: date) -> tuple[str, str]:
    """The seasons there can be projections for on this day: the one being played and
    the next. (January and February still belong to the season that started the year
    before.)"""
    playing = today.year if today.month >= 3 else today.year - 1
    return str(playing), str(playing + 1)


def draft_season(today: date) -> str:
    """The season a draft held around ``today`` is for: drafts run in late summer, so
    from October on the next one is next year's. (:func:`seasons_with_projections`
    turns over in March instead: from then until October the draft season is the one
    "being played" there, not the next.)"""
    return str(today.year + 1 if today.month >= 10 else today.year)


def season_started(season: str, today: date) -> bool:
    """Whether ``season``'s games have begun (1 September is close enough: they start a
    few days later)."""
    return today >= date(int(season), 9, 1)


def stand_in_season(season: str, today: date) -> str | None:
    """The season that stands in while ``season`` has nothing of its own: the one before,
    for a season that has not started; ``None`` for one under way or already over."""
    playing, upcoming = seasons_with_projections(today)
    if season == upcoming:
        return playing
    if season == playing and not season_started(season, today):
        return str(int(season) - 1)
    return None


MIN_PROJECTED = 10
"""A season's payload with fewer projected players than this is not projected yet."""
MIN_SHARE = 0.5
"""A season's own projections are used once they cover at least this share of the
players projected for the season before it; until then that one stands in."""
WHOLE_BOARD = 300
"""A season not yet started with this many players projected has its whole board out
(Sleeper projects 600 to 700), so the season before is not read to compare."""
NO_AUCTION_ODDS = "an auction has no pick order to predict"
"""Why an auction's advice comes without odds."""


def auction_list(
    context: DraftContext,
    rows: Iterable[SleeperStatRow],
    espn_places: Mapping[str, float] | None = None,
) -> dict[str, float] | None:
    """For an auction: each player's place on the list a Sleeper draft room shows for the
    league's format (:data:`~ontheclock.adapters.sleeper.projections.LIST_FIELDS`), by
    player key, which the prices follow; the pick predictions read the same list for a
    room on autopick. In an ESPN room, ``espn_places`` (ESPN's own ranking, as its draft
    room lists players and its computer teams nominate and bid from them) replaces it,
    when it places at least as many players as the league's rosters hold (a player it
    does not place goes for $1, so a short ranking must not be used): measured
    on a recorded ESPN mock auction the first prices came out $2.3 closer a sale (root
    mean square, $3.6 before). ``None`` for any other draft."""
    if context.settings.draft_type is not DraftType.AUCTION:
        return None
    sleeper = format_list(context, rows)
    if context.platform is not Platform.ESPN or espn_places is None:
        return sleeper
    if len(espn_places) < context.settings.teams * context.roster.size:
        return sleeper
    return {f"sleeper:{key}": place for key, place in espn_places.items()}


def format_list(context: DraftContext, rows: Iterable[SleeperStatRow]) -> dict[str, float]:
    """Each player's place on the list a Sleeper draft room shows for the league's format
    (:data:`~ontheclock.adapters.sleeper.projections.LIST_FIELDS`), by player key."""
    bucket = scoring_bucket(context.scoring.points_per_reception, context.roster.is_superflex)
    places = listed_places(rows, LIST_FIELDS[bucket])
    return {f"sleeper:{player_id}": place for player_id, place in places.items()}


def current_date() -> date:
    """Today, in UTC."""
    return _today()


def current_draft_season() -> str:
    """:func:`draft_season` for today."""
    return draft_season(_today())


def _today() -> date:
    return datetime.now(UTC).date()


def check_advisable(context: DraftContext) -> None:
    """Raise :class:`AdviceUnavailableError` for a draft there is no advice for, before
    anything is read for it."""
    if context.platform is Platform.ESPN and not context.scoring.raw:
        # An ESPN league's scoring is translated into Sleeper's stat keys by the
        # adapter; without any, the projections would be scored as standard.
        raise AdviceUnavailableError("this ESPN league's scoring could not be read")
    if context.platform is Platform.YAHOO and not context.scoring.raw:
        raise AdviceUnavailableError("this Yahoo league's scoring could not be read")
    if context.platform not in (Platform.SLEEPER, Platform.ESPN, Platform.YAHOO):
        raise AdviceUnavailableError(
            "there are projections for Sleeper, ESPN and Yahoo drafts only"
        )


UNIDENTIFIED = (
    "ESPN's player list didn't load, so it isn't known who has been drafted. No "
    "suggestions until it does: reload the draft room, and pick from ESPN's own list."
)


UNIDENTIFIED_YAHOO = (
    "Yahoo's player list didn't load, so it isn't known who has been drafted. No "
    "suggestions until it does: reload the draft room, and pick from Yahoo's own list."
)


def _check_identified(engine: DraftEngine) -> None:
    """No suggestions while more than one drafted player in ten is only a number (see
    :func:`~ontheclock.adapters.espn.players.is_unnamed`): most would be gone already."""
    picks = engine.picks
    if engine.context.platform is Platform.YAHOO:
        if sum(is_unnamed_yahoo(pick.player) for pick in picks) * 10 > len(picks):
            raise AdviceUnavailableError(UNIDENTIFIED_YAHOO)
        return
    if sum(is_unnamed(pick.player) for pick in picks) * 10 > len(picks):
        raise AdviceUnavailableError(UNIDENTIFIED)


_DRAFTED_POSITIONS = frozenset(
    {Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF}
)


class AdviceService:
    """Advice for followed drafts (see the module docstring)."""

    def __init__(
        self,
        projections: ProjectionStore | None,
        predictions: PredictionService,
        limits: AdviceLimits | None = None,
        *,
        settings: AdviceSettings | None = None,
        today: Callable[[], date] | None = None,
        findings: FindingsSource | None = None,
        players: SleeperPlayerList | None = None,
        timed: Callable[[float], None] | None = None,
        espn_places: Callable[[DraftContext], Mapping[str, float] | None] | None = None,
        news: NewsChecks | None = None,
        planner_seconds: float = 0.0,
        experts: ExpertMix | None = None,
        places: AdvicePlaces | None = None,
    ) -> None:
        """``projections=None``: advice is not set up; every request says so.
        ``places``: how many drafts may be advised on the live channel at once (none
        without it: no limit).
        ``espn_places``: ESPN's own ranking for an ESPN draft, which prices its auction
        (see :func:`auction_list`); the ESPN feeds are made after this service, so it
        can be set later (``service.espn_places``).
        ``today``: the date that decides which seasons are advised on (the clock's).
        ``findings``: the research to apply to the projections (none without it).
        ``players``: Sleeper's player list, for ages in dynasty drafts (none without
        it: the dynasty view then shows no ages).
        ``timed``: told how many seconds people waited for advice on a new board
        (:meth:`waited`; the server's monitor, ``ontheclock.monitor``).
        ``experts``: FantasyPros' expert ranks, mixed into the projections a draft is
        advised on (:meth:`inputs`), never into the store's, and only for a caller that says
        it is the operator (everyone else gets the store's numbers and no
        ``expert_ranks``, whatever ``ONTHECLOCK_ADVICE_CONSENSUS`` says).
        ``news``: the live news checks between picks (:mod:`.news`), which the live
        channel starts from the advice it sends and closed with this service. They
        never hold the advice up.
        ``planner_seconds``: how long the whole-draft planner may take to reorder the
        advice for a pick on the clock (:mod:`.planning`); 0: no planner."""
        self.planning = Planning(planner_seconds)
        self.places = places if places is not None else AdvicePlaces(0)
        self.news = news
        self.experts = experts
        """Expert ranks to mix into what a draft is advised on (none without it)."""
        self.limits = limits or (projections.limits if projections else AdviceLimits())
        self._today = today if today is not None else _today
        self._projections = projections
        self._predictions = predictions
        self.espn_places = espn_places
        self._findings = findings
        self.players = players if players is not None else SleeperPlayerList(None)
        """Sleeper's player list (shared with ESPN matching, which owns closing it)."""
        self._births: tuple[SleeperIndex, dict[str, date]] | None = None
        self._births_read = 0
        """Goes up each time the birth dates are taken from a new read of the list."""
        self._settings = settings
        in_processes = self.limits.workers > 1 and self.limits.processes
        self._pool = (
            None
            if in_processes
            else ThreadPoolExecutor(max_workers=self.limits.workers, thread_name_prefix="advice")
        )
        self._processes = _ProcessWorkers(self.limits.workers) if in_processes else None
        self._kept: OrderedDict[tuple[str, str, Words], _Kept] = OrderedDict()
        planning = self.planning
        self._gate = UrgentGate(self.limits.workers, held=lambda: planning.busy)
        # A final answer is wanted: odds and advice for teams far from their turn wait.
        predictions.hold_while(lambda: planning.busy)
        planning.on_end(self._gate.wake)
        planning.on_end(predictions.wake)
        self._running: dict[tuple[str, str, Words], _Job] = {}
        self._jobs: set[_Job] = set()
        self._by_client: Counter[str] = Counter()
        self._refreshing: dict[tuple[str, str, Words], asyncio.Task[AvailabilityReport]] = {}
        self._closed = False
        self._timed = timed
        self.calculations = 0
        """How many were started (for tests and logs)."""

    def pending(self) -> int:
        return len(self._jobs)

    def waited(self, seconds: float) -> None:
        """Someone waited ``seconds`` from the board changing to advice on it being sent
        (the live channels say so). Told to ``timed``: that, and not how long one
        calculation took, is what the person feels, and it includes everything on the
        way (waiting for the odds, a full queue asked again, the board moving on while
        it was worked out)."""
        if self._timed is not None:
            self._timed(seconds)

    def today(self) -> date:
        """The date that decides which seasons are advised on."""
        return self._today()

    def peek(self, session: DraftSession, manager_id: str) -> ServedAdvice | None:
        """Advice already worked out for this team on the board as it is now, or ``None``.
        Starts nothing."""
        for key, kept in reversed(self._kept.items()):
            if (
                key[:2] == (session.draft_id, manager_id)
                and kept.session is session
                and kept.version == session.engine.version
            ):
                return kept.served
        return None

    async def advice(
        self,
        session: DraftSession,
        manager_id: str,
        *,
        client: str | None = None,
        owner: bool = False,
    ) -> ServedAdvice:
        """Advice for ``manager_id`` in the session's draft as it stands now.
        ``owner``: the caller is the server's operator (only then are the expert ranks mixed in).

        Raises :class:`AdviceUnavailableError` (no advice for this draft, with the
        reason; :class:`AdviceNotSetUpError` when it is the server that has none),
        :class:`ProjectionsUnavailableError`, :class:`AdviceBusyError` or
        ``PredictionBusyError`` (ask again), or ``KeyError`` (no such manager).
        """
        context = session.engine.context
        self._check(context)
        if manager_id not in context.slot_to_manager_id.values():
            raise KeyError(f"no manager {manager_id!r} in draft {session.draft_id}")
        _store, payload, researched = await self.inputs(session, live=True, owner=owner)
        births = self._birth_dates() if context.dynasty_kind is not None else None
        places = self._espn_places(context)
        words = self._predictions.words(session, client)
        report = self._predictions.recent(session, manager_id, client)
        no_odds_because: str | None = None
        if report is None:
            report, no_odds_because = await self._odds(session, manager_id, client)
        elif not self._predictions.is_current(session, report, client):
            # From an older board, or from before the past drafts were read or the
            # account said who is picking for a team: good to advise on now, and the
            # report that replaces it is started.
            self._refresh(session, manager_id, client, words)
        if self._closed:
            raise AdviceBusyError("the server is shutting down")
        # The board as it is now, after the waits above.
        _check_identified(session.engine)
        version = session.engine.version
        # What the numbers come from: the projections and the findings on top of them.
        # The third part: which read of the player list the ages come from (0: none),
        # so advice worked out before the list arrived is not reused once it has.
        stamp = (
            payload.stamp,
            researched.stamp if researched is not None else 0,
            self._births_read if births else 0,
        )
        key = (session.draft_id, manager_id, words)
        kept = self._kept.get(key)
        if kept is None:
            # Advice the account's earlier marks (or none) got on this very report is
            # as good for it: odds that stand in until its own are worked out are not
            # advised on a second time.
            kept = next(
                (
                    other
                    for other_key, other in self._kept.items()
                    if other_key[:2] == key[:2] and other.report is report and report is not None
                ),
                None,
            )

        def planned(served: ServedAdvice) -> ServedAdvice:
            return self._planned(
                session, manager_id, served, payload, researched, report, stamp, client, words
            )

        if (
            kept is not None
            and kept.session is session
            and (kept.version, kept.stamp) == (version, stamp)
            and kept.report is report
        ):
            if key in self._kept:
                self._kept.move_to_end(key)
            return planned(kept.served)
        job = self._running.get(key)
        # A job that has just finished stays listed, and its result is not kept yet,
        # until its done-callback runs one turn of the loop later. A request that lands
        # in that turn takes the result instead of working the same advice out again.
        if (
            job is None
            or (job.task.done() and not _succeeded(job.task))
            or (job.version, job.stamp) != (version, stamp)
            or job.report is not report
        ):
            job = self._start(
                session,
                manager_id,
                payload,
                researched,
                report,
                no_odds_because,
                client,
                words,
                births,
                places,
            )
        try:
            # Shielded: one impatient request must not cancel what others wait for.
            served = await asyncio.wait_for(asyncio.shield(job.task), self.limits.timeout_seconds)
        except TimeoutError:
            raise AdviceBusyError(
                "the advice is still being worked out; try again in a moment"
            ) from None
        except asyncio.CancelledError:
            current = asyncio.current_task()
            if job.task.cancelled() and not (current is not None and current.cancelling()):
                raise AdviceBusyError(
                    "the server is shutting down"
                    if self._closed
                    else "the server is busy with other advice; try again in a moment"
                ) from None
            raise
        return planned(served)

    def _planned(
        self,
        session: DraftSession,
        manager_id: str,
        served: ServedAdvice,
        payload: Payload,
        researched: Researched | None,
        report: AvailabilityReport | None,
        stamp: tuple[int, int, int],
        client: str | None,
        words: Words,
    ) -> ServedAdvice:
        """``served`` in the whole-draft planner's order, once that is in (see
        :mod:`.planning`): never waited for."""
        store = self._projections
        assert store is not None  # noqa: S101 - advice() checked

        def request(basis: PlanningBasis, odds: AvailabilityReport) -> PlanRequest:
            engine = session.engine.copy()
            return PlanRequest(
                engine=engine,
                manager_id=manager_id,
                baselines=lambda: store.board(payload, engine.context.scoring).baselines,
                findings=tuple(researched.findings) if researched is not None else (),
                report=odds,
                settings=self._settings,
                basis=basis,
                served=served,
            )

        return self.planning.apply(
            session,
            manager_id,
            served,
            stamp=stamp,
            basis=lambda: self._predictions.planning_basis(session, client),
            words=words,
            request=request,
            report=report,
            client=client,
        )

    def _espn_places(self, context: DraftContext) -> Mapping[str, float] | None:
        """ESPN's ranking for an ESPN auction (see :func:`auction_list`), else ``None``."""
        if (
            self.espn_places is None
            or context.platform is not Platform.ESPN
            or context.settings.draft_type is not DraftType.AUCTION
        ):
            return None
        return self.espn_places(context)

    def _check(self, context: DraftContext) -> None:
        self._check_ready()
        check_advisable(context)
        self._check_season(context.season)

    def _check_ready(self) -> None:
        if self._closed:
            raise AdviceBusyError("the server is shutting down")
        if self._projections is None:
            raise AdviceNotSetUpError("pick advice is not set up on this server")

    def _check_season(self, season: str) -> None:
        # Before anything is read: which seasons the server reads is not the caller's
        # choice (a draft of any season can be asked about).
        seasons = seasons_with_projections(self._today())
        if season not in seasons:
            raise AdviceUnavailableError(
                f"there is advice for drafts of the {seasons[0]} and {seasons[1]} seasons only"
            )

    def playing_season(self) -> str:
        """The season being played (or, from March, about to be): the one whose drafts
        have numbers of their own."""
        return seasons_with_projections(self._today())[0]

    async def grading_inputs(self, context: DraftContext) -> Inputs:
        """What a finished draft nobody follows is graded from (#2108): the same as
        :meth:`inputs`, without the operator's own expert ranks. The caller has checked
        that the draft is of :meth:`playing_season`."""
        self._check_ready()
        check_advisable(context)
        return await self._inputs_of(context.season)

    def upcoming_season(self) -> str:
        """The season whose drafts are being held now (:func:`draft_season`): what a
        draft with no draft of its own is advised for."""
        return draft_season(self._today())

    async def season_inputs(self, season: str | None = None) -> Inputs:
        """What advice for a draft of ``season`` (the next season's by default) is
        worked out from, with no draft: the keeper calculator reads these."""
        self._check_ready()
        season = season or self.upcoming_season()
        self._check_season(season)
        return await self._inputs_of(season)

    async def own_rows(self, season: str) -> Payload:
        """``season``'s own payload, with no stand-in: before anyone projects a season it
        already lists where players go, which the early picks show (#2260)."""
        self._check_ready()
        self._check_season(season)
        assert self._projections is not None  # noqa: S101 - _check_ready
        return await self._projections.payload(season)

    async def inputs(
        self, session: DraftSession, *, live: bool = False, owner: bool = False
    ) -> Inputs:
        """What advice on the session's draft is worked out from: the projections (and
        the store that scores them in a league's scoring) and the research on top, after
        the same checks as :meth:`advice`. The draft report uses the same numbers.
        ``owner``: whether the caller is the operator; only then are the expert ranks
        mixed in. The mixed rows carry a stamp of their own, so
        what is kept or shared by stamp never serves one kind to the other."""
        context = session.engine.context
        self._check(context)
        inputs = await self._inputs_of(context.season, live=live)
        if self.experts is None or not owner:
            return inputs
        payload = inputs.payload
        mixed = await self.experts.mixed(
            payload.rows,
            payload.stamp,
            rows_season=payload.season,
            draft_season=context.season,
            today=self._today(),
            new_stamp=inputs.store.new_stamp,
        )
        return inputs._replace(
            payload=replace(payload, rows=mixed.rows, stamp=mixed.stamp, expert_ranks=mixed.ranks)
        )

    async def projected_players(self, season: str) -> list[PlayerRef]:
        """Every player the projections for a draft of ``season`` give a number (best
        first by projected points): the players advice can name. Empty when the
        projections can't be read; used by practice drafts, which hold a list of their own
        and add whoever this has that theirs lacks."""
        if self._projections is None:
            return []
        try:
            payload = await self._payload_for(self._projections, season, self._today())
        except ProjectionsUnavailableError:
            return []
        ranked: list[tuple[float, PlayerRef]] = []
        for row in payload.rows:
            points = standard_points(row)
            position = position_of(row)
            player = row.player
            if points is None or player is None or position not in _DRAFTED_POSITIONS:
                continue
            ranked.append(
                (
                    points,
                    PlayerRef(
                        platform_id=row.player_id,
                        player_key=f"sleeper:{row.player_id}",
                        name=player_name(row),
                        position=position,
                        nfl_team=player.team or row.team,
                    ),
                )
            )
        ranked.sort(key=lambda entry: (-entry[0], entry[1].platform_id))
        return [player for _, player in ranked]

    async def _inputs_of(self, season: str, *, live: bool = False) -> Inputs:
        store = self._projections
        assert store is not None  # noqa: S101 - the caller checked
        payload = await self._payload_for(store, season, self._today(), live=live)
        researched = None
        if self._findings is not None:
            # Findings adjust the projections they were made on: the payload's season.
            researched = await self._findings.researched(
                payload.season, payload.rows, payload.stamp
            )
        return Inputs(store, payload, researched)

    def _refresh(
        self, session: DraftSession, manager_id: str, client: str | None, words: Words
    ) -> None:
        """Start the report for the board as it is now, without waiting for it (one at a
        time per draft and team; the prediction service shares the simulation with
        anyone else asking for it)."""
        key = (session.draft_id, manager_id, words)
        running = self._refreshing.get(key)
        if running is not None and not running.done():
            return
        task = asyncio.create_task(
            self._predictions.availability(session, manager_id, client=client),
            name=f"advice-odds-{session.draft_id}",
        )
        self._refreshing[key] = task

        def done(finished: asyncio.Task[AvailabilityReport]) -> None:
            if self._refreshing.get(key) is finished:
                del self._refreshing[key]
            looked_at(finished)  # whoever needs it asks again

        task.add_done_callback(done)

    async def _odds(
        self, session: DraftSession, manager_id: str, client: str | None
    ) -> tuple[AvailabilityReport | None, str | None]:
        if session.engine.context.settings.draft_type is DraftType.AUCTION:
            # Nothing to ask the predictions: they would only say no.
            return None, NO_AUCTION_ODDS
        try:
            return await self._predictions.availability(session, manager_id, client=client), None
        except PredictionUnavailableError as exc:
            # Not set up, or not a draft the models can predict: advice without odds.
            return None, str(exc)

    def _start(
        self,
        session: DraftSession,
        manager_id: str,
        payload: Payload,
        researched: Researched | None,
        report: AvailabilityReport | None,
        no_odds_because: str | None,
        client: str | None,
        words: Words,
        births: Mapping[str, date] | None = None,
        places: Mapping[str, float] | None = None,
    ) -> _Job:

        def urgency() -> int:
            return picks_away(session.engine, manager_id)

        place = make_room(self._jobs, self.limits.capacity, urgency, client)
        if place is None:
            raise AdviceBusyError("the server is busy with other advice; try again in a moment")
        if client is not None and self._by_client[client] >= self.limits.per_client:
            raise AdviceBusyError(
                "your earlier requests are still being worked out; try again in a moment"
            )
        store = self._projections
        assert store is not None  # noqa: S101 - advice() checked
        place()
        key = (session.draft_id, manager_id, words)

        def submit() -> tuple[Future[ServedAdvice], ProcessPoolExecutor | None]:
            # The copy is the worker's alone; the feed keeps updating the original.
            engine = session.engine.copy()
            rest = (researched, report, no_odds_because, self._settings, births, places)
            if self._processes is not None:
                return self._processes.submit(payload, engine, manager_id, *rest)
            assert self._pool is not None  # noqa: S101 - one or the other
            args = (store, engine, manager_id, payload, *rest)
            return self._pool.submit(self._work, *args), None

        stamp = (
            payload.stamp,
            researched.stamp if researched is not None else 0,
            self._births_read if births else 0,
        )
        job = _Job(session.engine.version, report, stamp, client, urgency)
        job.task = asyncio.create_task(
            self._in_turn(session, job, submit), name=f"advice-{session.draft_id}"
        )
        self._running[key] = job
        self._jobs.add(job)
        if client is not None:
            self._by_client[client] += 1
        job.task.add_done_callback(lambda _done: self._finished(session, key, job))
        return job

    async def _in_turn(
        self,
        session: DraftSession,
        job: _Job,
        submit: Callable[[], tuple[Future[ServedAdvice], ProcessPoolExecutor | None]],
    ) -> ServedAdvice:
        """Wait for a worker (the team that picks soonest goes first), then work it out."""
        await self._gate.acquire(job.urgency, job.client)
        loop = asyncio.get_running_loop()

        def release(_done: object) -> None:
            # When the worker has really finished, also if nobody wants the result.
            with contextlib.suppress(RuntimeError):  # no loop after shutdown
                loop.call_soon_threadsafe(self._gate.release, job.client)

        try:
            if session.engine.version != job.version:
                # Nobody is shown advice on a board that has moved on: leave the worker to
                # the one for the board as it is now.
                raise PredictionSupersededError("the board has moved on; ask again")
            work, pool = submit()
        except BaseException:
            self._gate.release(job.client)
            raise
        job.has_worker = True
        self.calculations += 1
        work.add_done_callback(release)
        return await self._result_of(work, pool)

    def _finished(self, session: DraftSession, key: tuple[str, str, Words], job: _Job) -> None:
        if self._running.get(key) is job:
            del self._running[key]
        self._jobs.discard(job)
        if job.client is not None:
            self._by_client[job.client] -= 1
            if self._by_client[job.client] <= 0:
                del self._by_client[job.client]
        if job.task.cancelled():
            return
        error = job.task.exception()  # looked at, so a result nobody waited for is quiet
        if error is not None:
            if not isinstance(error, (AdviceUnavailableError, PredictionSupersededError, KeyError)):
                log.error("advice for draft %s failed (%s)", key[0], type(error).__name__)
            return
        kept = self._kept.get(key)
        if kept is not None and kept.session is session and kept.version > job.version:
            return  # a newer one finished first
        self._kept[key] = _Kept(session, job.version, job.report, job.stamp, job.task.result())
        self._kept.move_to_end(key)
        while len(self._kept) > self.limits.max_kept:
            self._kept.popitem(last=False)

    async def _result_of(
        self, work: Future[ServedAdvice], pool: ProcessPoolExecutor | None
    ) -> ServedAdvice:
        try:
            return await asyncio.wrap_future(work)
        except BrokenProcessPool:
            # A worker died (killed for memory, say), which ends the whole pool.
            log.error("an advice worker process died; starting new ones")
            if self._processes is not None:
                self._processes.reset(pool)
            raise AdviceBusyError("the advice could not be worked out; try again") from None

    @staticmethod
    async def _payload_for(
        store: ProjectionStore, season: str, today: date, *, live: bool = False
    ) -> Payload:
        """The projections to advise a draft of ``season`` on: its own, or, for a
        season that has not started and is not projected yet, the season before's.

        Drafts are held months before anyone projects their season (mock drafts above
        all, and every draft from March until the platform's projections come out), and
        last season's projections are then the best there are. The advice says so
        (``stands_in_for``). Only that one step back: a draft of a season under way
        with nothing to go on is refused."""
        playing, _ = seasons_with_projections(today)
        previous = stand_in_season(season, today)
        if previous is None:
            return await store.payload(season, live=live)
        unread = False
        try:
            payload: Payload | None = await store.payload(season, live=live)
        except ProjectionsUnavailableError:
            payload, unread = None, True
        own = payload is not None and payload.projected >= MIN_PROJECTED
        if payload is not None and season == playing and payload.projected >= WHOLE_BOARD:
            return payload
        try:
            stand_in = await store.payload(previous)
        except ProjectionsUnavailableError as exc:
            if payload is not None and own:
                return payload
            raise ProjectionsUnavailableError(
                f"there are no projections for the {season} season yet, and {exc}"
            ) from None
        # Projections can come out in batches (rookies first, say). A board of the
        # few players projected so far is worse advice than last season's whole one.
        if payload is not None and own and payload.projected >= stand_in.projected * MIN_SHARE:
            return payload
        if stand_in.projected < MIN_PROJECTED:
            if payload is not None and own:
                return payload
            if unread:
                raise ProjectionsUnavailableError(
                    f"the {season} projections could not be read, "
                    f"and there are none for {previous} to stand in"
                )
            raise AdviceUnavailableError(
                f"there are no projections for the {season} season yet, "
                f"nor for {previous} to stand in"
            )
        return store.unread(stand_in) if unread else stand_in

    @staticmethod
    def _work(
        boards: Boards,
        engine: DraftEngine,
        manager_id: str,
        payload: Payload,
        researched: Researched | None,
        report: AvailabilityReport | None,
        no_odds_because: str | None,
        settings: AdviceSettings | None,
        births: Mapping[str, date] | None = None,
        places: Mapping[str, float] | None = None,
    ) -> ServedAdvice:
        """On a worker thread. Touches nothing but its own copy of the engine, rows and
        findings that are never changed, and the locked table of boards."""
        started = time.monotonic()
        board = boards.board(payload, engine.context.scoring)
        if not board.baselines:
            raise AdviceUnavailableError(
                f"there are no projections for the {payload.season} season yet"
            )
        findings = researched.findings if researched is not None else ()
        context = engine.context
        adp = auction_list(context, payload.rows, places)
        baselines = board.baselines
        pool = room_pool(context)
        if pool is not PlayerPool.ALL:
            baselines = tuple(pool_baselines(baselines, payload.rows, pool, int(context.season)))
            if not baselines:
                raise AdviceUnavailableError(
                    f"there are no projections for the {context.season} rookies yet"
                    if pool is PlayerPool.ROOKIES
                    else f"there are no projections for the {payload.season} season yet"
                )
        ordered = baselines
        if dynasty_live.CALIBRATED and context.dynasty_kind is DynastyDraftKind.STARTUP:
            # Ranked by dynasty value; the view below still shows the season's points.
            ordered = tuple(dynasty_baselines(context, baselines, births or {}))
        advice = advise_draft(
            engine, manager_id, ordered, findings, report, settings=settings, adp=adp
        )
        dynasty = None
        if context.dynasty_kind is not None:
            by_key = {b.player_id: b for b in baselines}
            shown = [o.player_id for o in advice.advice.options]
            if advice.auction is not None:
                shown = [o.player_id for o in advice.auction.options]
            dynasty = dynasty_view(context, shown, by_key, births or {})
        log.info(
            "advice for draft %s at version %d (odds from %s): %.2f s",
            engine.context.draft_id,
            engine.version,
            "none" if report is None else report.engine_version,
            time.monotonic() - started,
        )
        return ServedAdvice(
            advice=advice,
            projections=ProjectionsUsed.of(board, payload, engine.context.season),
            injuries=(
                {b.player_id: b.injury for b in board.baselines if b.injury}
                if engine.context.season == payload.season
                else {}
            ),
            no_odds_because=no_odds_because,
            research=researched.summary if researched is not None else None,
            dynasty=dynasty,
        )

    def _birth_dates(self) -> dict[str, date]:
        """Birth dates by Sleeper id from the shared player list, without waiting for it
        (read at most once a day): empty until the first read lands, when the advice
        after it shows ages."""
        index = self.players.index_now()
        if index is None:
            return {}
        if self._births is None or self._births[0] is not index:
            born = {
                player_id: player.birth_date
                for player_id, player in index.players.items()
                if player.birth_date is not None
            }
            self._births = (index, born)
            self._births_read += 1
        return self._births[1]

    async def close(self) -> None:
        """Stop taking requests. Calculations under way finish on their threads (each
        is short) and their results are dropped."""
        self._closed = True
        await stop_tasks(*(job.task for job in self._jobs), *self._refreshing.values())
        if self._projections is not None:
            await self._projections.close()
        if self._findings is not None:
            await self._findings.close()
        if self.news is not None:
            await self.news.close()
        if self.experts is not None:
            await self.experts.close()
        self._kept.clear()
        await self.planning.close()
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
        if self._processes is not None:
            self._processes.close()
