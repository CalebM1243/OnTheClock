"""Availability predictions for the drafts the server follows.

A prediction is a simulation: about a second of processor time for a few thousand
simulated drafts. The server must stay responsive while it runs, and a room full of
people asking about the same pick must not start a room full of simulations. So:

* simulations run on a small pool of worker threads, on a **copy** of the draft's
  engine, never on the event loop and never on the engine the feed is updating;
* at most ``workers`` run at once. A request waits for a free worker in the event loop
  and takes its copy of the draft only when it gets one, so a queued request never
  works on a board that has since moved on. A worker counts as busy until its thread
  has really finished, also when nobody wants the result any more;
* one simulation per draft and team at a time: requests that arrive while it runs get
  its result;
* the last report per draft and team is kept and served until the draft's state
  changes, so polling costs nothing between picks. A draft that can't be predicted is
  remembered the same way, so asking again costs no worker;
* **the queue is short**: at most ``workers + max_queued`` simulations are running or
  waiting. Past that a request is told to come back, and nothing is queued for it, so
  the wait of a request that does get a place is a few simulations at most;
* **one client can't fill the queue**: a client may have ``per_client`` simulations of
  its own running or waiting. Joining one that someone else started is free;
* a request waits at most ``timeout_seconds``. A simulation that has a worker carries on
  (a thread can't be stopped) and its result is there for the retry; one that is still
  waiting for a worker when its last request gives up is dropped;
* reports are kept for at most ``max_drafts`` drafts, the least recently asked about
  dropped first.

**Past drafts.** With a :data:`~ontheclock.sessions.history.HistorySource`, the first
report for a draft also starts reading its managers' past drafts, once, in the
background, one draft at a time, for at most ``history_timeout_seconds`` (a draft that
can't be predicted never gets that far, so it costs the platform no calls). Reports
don't wait for it:
until it is done they start every manager from the population and say that past drafts
are still being read. When it is done the kept reports are dropped, so the next request
gets one that uses it. If it fails, the report says so and nothing is tried again for
that session.

The models are read once, by the first prediction, from the folder
``ontheclock predict train --out`` wrote. A server without that folder, or with one it
can't read, answers that predictions are not set up; nothing else on it depends on them.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import threading
import time
from collections import Counter, OrderedDict
from collections.abc import Awaitable, Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ontheclock.domain.enums import DraftType, Platform, Presence
from ontheclock.domain.models import DraftContext, PlayerRef
from ontheclock.engine import DraftEngine
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.live import (
    AUCTION_NOT_PREDICTED,
    TEAM_RANGE,
    AvailabilityReport,
    LivePredictor,
    PredictionUnavailableError,
    RebuildMemo,
    adp_for,
    check_predictable,
    live_max_rounds,
    load_book,
)
from ontheclock.prediction.models import PickModel, load_model
from ontheclock.prediction.pipeline import trained_max_rounds, trained_team_range
from ontheclock.prediction.priors import HistoryReport
from ontheclock.prediction.simulate import MAX_RUNS, SimulationStopped
from ontheclock.sessions.history import Array, HistorySource, no_history
from ontheclock.sessions.hub import DraftSession
from ontheclock.sessions.tasks import stop_tasks

log = logging.getLogger(__name__)

PredictorFactory = Callable[[DraftContext], LivePredictor]
RoomListSource = Callable[[DraftContext], Awaitable[Mapping[str, float] | None]]
"""Reads the draft room's own list for a draft: each player's place on it, by the id
the ADP tables use (see :meth:`LivePredictor.predict`). ``None``: the room has no list
that can be read."""
"""The predictor for a draft, or :class:`PredictionUnavailableError` with the reason.
Called on a worker thread, once per simulation."""


class PredictionsNotSetUpError(PredictionUnavailableError):
    """This server has no models folder (``ONTHECLOCK_MODELS_DIR``)."""


class PredictionBusyError(Exception):
    """No report this time (the simulation did not finish in time, or the queue is
    full); asking again shortly will get it."""


class PredictionSupersededError(PredictionBusyError):
    """The simulation was stopped for one of a newer board: ask again at once."""


@dataclass(frozen=True)
class PredictionLimits:
    runs: int = 3000
    """Simulated drafts per report."""
    workers: int = 2
    timeout_seconds: float = 10.0
    max_drafts: int = 30
    idle_seconds: float = 300.0
    """A draft not asked about for this long (and not being simulated) is dropped with
    its reports: by then the hub has stopped following it. The live server sets it to
    ``live_idle_seconds``. ``max_drafts`` bounds the rest."""
    max_queued: int | None = None
    """Simulations that may wait for a worker. ``None``: twice the workers."""
    per_client: int = 2
    """Simulations one client may have running or waiting at once."""

    @property
    def capacity(self) -> int:
        """Simulations running or waiting, at most."""
        queued = 2 * self.workers if self.max_queued is None else self.max_queued
        return self.workers + queued

    history_timeout_seconds: float = 180.0
    """How long reading a draft's past drafts may take, once its turn has come,
    before it is given up."""
    list_timeout_seconds: float = 20.0
    """How long reading the draft room's own list may take before it is given up
    (the draft is then predicted without it)."""
    list_wait_seconds: float = 1.0
    """How long a report waits for that read before it is worked out without the
    list. The list is usually held already; when it comes later, reports are worked
    out again."""
    list_retry_seconds: float = 60.0
    """How long after a read of that list ended without one (an error, a timeout, or
    nothing to read) before it is read again, when the next report is asked for. One
    failed read then does not cost the whole draft its list."""

    def __post_init__(self) -> None:
        if not 1 <= self.runs <= MAX_RUNS:
            raise ValueError(f"runs must be in 1..{MAX_RUNS}")
        if not 1 <= self.workers <= 16:
            raise ValueError("workers must be in 1..16")
        if self.timeout_seconds <= 0 or self.history_timeout_seconds <= 0:
            raise ValueError("timeout_seconds and history_timeout_seconds must be > 0")
        if self.list_timeout_seconds <= 0 or self.list_wait_seconds < 0:
            raise ValueError("list_timeout_seconds must be > 0 and list_wait_seconds >= 0")
        if self.list_retry_seconds <= 0:
            raise ValueError("list_retry_seconds must be > 0")
        if self.max_drafts < 1:
            raise ValueError("max_drafts must be >= 1")
        if self.idle_seconds <= 0:
            raise ValueError("idle_seconds must be > 0")
        if self.max_queued is not None and self.max_queued < 0:
            raise ValueError("max_queued must be >= 0")
        if self.per_client < 1:
            raise ValueError("per_client must be >= 1")


RELOAD_AFTER_SECONDS = 30.0
"""How long a models folder that could not be read is left alone before it is tried
again. Reading it can mean parsing megabytes; a poll must not repeat that."""


class ModelStore:
    """The fitted model and ADP tables in a models folder, read once and shared by
    every draft. Safe to use from several threads.

    A folder that is missing its model, or can't be read, is the server's problem and
    not the draft's: it raises :class:`PredictionsNotSetUpError`. A missing file is
    looked for again on the next request (the folder may be filled in later, and looking
    is cheap); a file that failed to parse is tried again after
    :data:`RELOAD_AFTER_SECONDS`.
    """

    def __init__(
        self,
        models_dir: Path,
        *,
        model: str = "archetypes",
        runs: int = 3000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.models_dir = models_dir
        self.model_name = model
        self.runs = runs
        self._clock = clock
        self._lock = threading.Lock()
        self._loaded: tuple[PickModel, AdpBook, int | None] | None = None
        # Until the folder says otherwise, the careful answer (never "no limit").
        self._team_range: tuple[int, int] | None = TEAM_RANGE
        self._failed_at: float | None = None

    def _load(self) -> tuple[PickModel, AdpBook, int | None]:
        with self._lock:
            if self._loaded is None:
                unreadable = PredictionsNotSetUpError("the server's models could not be read")
                if (
                    self._failed_at is not None
                    and self._clock() - self._failed_at < RELOAD_AFTER_SECONDS
                ):
                    raise unreadable
                path = self.models_dir / f"{self.model_name}.json"
                if not path.is_file():
                    raise PredictionsNotSetUpError(f"the server's models folder has no {path.name}")
                try:
                    loaded = (
                        load_model(path),
                        load_book(self.models_dir),
                        trained_max_rounds(self.models_dir),
                    )
                except PredictionUnavailableError:
                    # A file is missing. No path in what a client is told.
                    raise PredictionsNotSetUpError(
                        "the server's models folder has no adp.json"
                    ) from None
                except Exception as exc:  # a boundary: any bad file means "unreadable"
                    # A wrong-shaped file raises anything (AttributeError for a list in
                    # archetypes.json or adp.json); it must not escape as a server error,
                    # nor be parsed again on every request.
                    log.warning("the models folder could not be read (%s)", type(exc).__name__)
                    self._failed_at = self._clock()
                    raise unreadable from None
                self._team_range = trained_team_range(self.models_dir)
                self._loaded = loaded
                log.info("prediction models loaded (%s)", self.model_name)
            return self._loaded

    def reset(self) -> None:
        """Forgets what was loaded: the next use reads the folder again (after its files
        were replaced, see :mod:`ontheclock.model_upload`). Reports already worked out
        stay until their draft's board changes."""
        with self._lock:
            self._loaded = None
            self._failed_at = None
            self._team_range = TEAM_RANGE

    def loaded(self) -> tuple[PickModel, AdpBook, int | None]:
        """The model, its ADP tables and the deepest board it was fitted on. Reads the
        folder the first time: call it off the event loop."""
        return self._load()

    def predictor_for(self, context: DraftContext) -> LivePredictor:
        model, book, trained = self._load()
        max_rounds = live_max_rounds(trained)
        team_range = self._team_range
        check_predictable(context, max_rounds=max_rounds, team_range=team_range)
        return LivePredictor(
            model,
            adp_for(book, context),
            runs=self.runs,
            max_rounds=max_rounds,
            team_range=team_range,
            player_id_of=player_id_for(context.platform),
        )


def _sleeper_id(player: PlayerRef) -> str:
    """The Sleeper id an ESPN pick was matched to (``sleeper:<id>``); an ESPN key
    (no match) is returned whole, which no ADP table holds, so the player counts as
    someone the models don't know."""
    return player.player_key.removeprefix("sleeper:")


def player_id_for(platform: Platform) -> Callable[[PlayerRef], str]:
    """How a pick's player is found in the ADP tables, which are Sleeper's: by the
    Sleeper id itself, or by the Sleeper id an ESPN player was matched to."""
    if platform is Platform.SLEEPER:
        return lambda player: player.platform_id
    return _sleeper_id


def _next_two(engine: DraftEngine, manager_id: str) -> tuple[int | None, int | None]:
    """The team's next two picks, as a report names them."""
    mine = [pick.pick_no for pick in engine.remaining_picks() if pick.manager_id == manager_id]
    return (mine[0] if mine else None, mine[1] if len(mine) > 1 else None)


def _on_the_clock(engine: DraftEngine, manager_id: str) -> bool:
    upcoming = next(iter(engine.remaining_picks()), None)
    return upcoming is not None and upcoming.manager_id == manager_id


def _seed(draft_id: str, manager_id: str, version: int) -> int:
    """The same draft state gives the same report, on any process."""
    digest = hashlib.sha256(f"{draft_id}:{manager_id}:{version}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


PRESENCE_DRAFTS_KEPT = 4
"""What users said about managers is kept for this many times ``max_drafts`` drafts
(the least recently changed go first): a few words per draft, and a feed dropped as
idle mid-draft must not forget them."""
_NOT_FOLLOWED = "the draft is over or no longer followed, so its past drafts were not read"


@dataclass(eq=False)
class _Job:
    """One simulation, from the request that started it to its result."""

    client: str | None
    """Who started it; it counts against that client until it is done."""
    task: asyncio.Task[AvailabilityReport] = field(init=False)
    waiting: int = 0
    """Requests waiting for the result right now."""
    has_worker: bool = False
    version: int | None = None
    """The engine version of the board it works on, once it has taken its copy."""
    stop: threading.Event = field(default_factory=threading.Event)
    """Set when a newer board's simulation takes over: the thread stops early."""


@dataclass
class _Draft:
    session: DraftSession
    reports: dict[str, AvailabilityReport] = field(default_factory=dict)
    earlier: dict[str, AvailabilityReport] = field(default_factory=dict)
    """Reports from before the last change of ``priors``: not served as the report for
    any board, but still good as a recent one (see :meth:`PredictionService.recent`)."""
    running: dict[str, _Job] = field(default_factory=dict)
    refused: tuple[int, str] | None = None
    """The engine version at which the draft could not be predicted, and why."""
    priors: Mapping[str, Array] = field(default_factory=dict)
    history: HistoryReport | None = None
    reading: asyncio.Task[None] | None = None
    """The read of this draft's past drafts, once it has been started."""
    generation: int = 0
    """Goes up when ``priors``, ``room_list`` or what the user said about a manager
    change; a report worked out before that is not kept."""
    room_list: Mapping[str, float] | None = None
    """The draft room's own list, once it has been read (``None``: not read, or the
    room has none that can be)."""
    listing: asyncio.Task[None] | None = None
    """The latest read of that list, once one has been started."""
    unlisted_at: float | None = None
    """When the latest read ended without a list (it is read again some time later)."""
    asked_at: float = 0.0
    """When a report for it was last asked for (it is dropped once idle)."""
    memo: RebuildMemo = field(default_factory=RebuildMemo)
    """The draft so far as the model last read it (dropped with the draft)."""


@dataclass(frozen=True)
class PlanningBasis:
    """What the whole-draft planner simulates a draft's room from: what the draft's
    predictions are made from."""

    predictor_for: PredictorFactory
    priors: Mapping[str, Array]
    presence: Mapping[str, Presence]
    room_list: Mapping[str, float] | None
    memo: RebuildMemo
    generation: int
    """Goes up when any of the three above changes."""


class PredictionService:
    """Availability reports for followed drafts (see the module docstring)."""

    def __init__(
        self,
        predictor_for: PredictorFactory | None,
        limits: PredictionLimits | None = None,
        *,
        history: HistorySource | None = None,
        room_list: RoomListSource | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """``predictor_for=None``: predictions are not set up; every request says so.
        ``history=None``: past drafts are not used. ``room_list=None``: no draft
        room's own list is read (autopick is taken to follow the ADP order).
        ``clock`` times the wait before a failed read of that list is tried again."""
        self.limits = limits or PredictionLimits()
        self._clock = clock
        self._predictor_for = predictor_for
        self._history = history if predictor_for is not None else None
        self._room_list = room_list if predictor_for is not None else None
        self._pool = ThreadPoolExecutor(
            max_workers=self.limits.workers, thread_name_prefix="prediction"
        )
        self._free = asyncio.Semaphore(self.limits.workers)
        self._drafts: OrderedDict[str, _Draft] = OrderedDict()
        self._jobs: set[_Job] = set()
        self._reading_turn = asyncio.Semaphore(1)
        self._by_client: Counter[str] = Counter()
        self._presence: OrderedDict[str, dict[str, Presence]] = OrderedDict()
        self._closed = False
        self.simulations = 0
        """How many simulations have been started (for tests and logs)."""

    # ------------------------------------------------------------------- cache

    def _draft(self, session: DraftSession) -> _Draft:
        draft = self._drafts.get(session.draft_id)
        if draft is None or draft.session is not session:
            # A new session for the same draft counts its versions from zero again, so
            # nothing kept for the old one may be served for it.
            if draft is not None:
                self._forget(draft)
            draft = _Draft(session)
            self._drafts[session.draft_id] = draft
        self._drafts.move_to_end(session.draft_id)
        now = self._clock()
        draft.asked_at = now
        # Oldest asked first. Dropped: those idle (left alone since; each holds its
        # session and reports), then the oldest while there are too many.
        for draft_id in list(self._drafts):
            old = self._drafts[draft_id]
            idle = now - old.asked_at >= self.limits.idle_seconds
            if not idle and len(self._drafts) <= self.limits.max_drafts:
                break
            if old is not draft and not old.running:
                self._forget(old)  # a read of its past drafts may still be going
                del self._drafts[draft_id]
        return draft

    @staticmethod
    def _forget(draft: _Draft) -> None:
        for job in draft.running.values():
            job.task.cancel()
        if draft.reading is not None:
            draft.reading.cancel()
        if draft.listing is not None:
            draft.listing.cancel()

    def reread(self, draft_id: str) -> None:
        """The draft's room list and past drafts have changed (an ESPN draft's players
        were matched again): both are read again, and reports worked out anew."""
        draft = self._drafts.get(draft_id)
        if draft is None:
            return
        for job in draft.running.values():
            job.stop.set()
        for task in (draft.listing, draft.reading):
            if task is not None:
                task.cancel()
        draft.listing, draft.room_list, draft.unlisted_at = None, None, None
        draft.reading, draft.history, draft.priors = None, None, {}
        self._outdate(draft)

    # ----------------------------------------------------------- the room's list

    async def _listed(self, draft: _Draft) -> None:
        """Start reading the draft room's own list and give the read a moment: it is
        usually answered from what the server already holds, and the first report then
        has it. Once per followed draft if it gives a list; a read that ended without
        one is made again after ``list_retry_seconds``, one read at a time."""
        source = self._room_list
        if source is None or self._closed:
            return
        again = (
            draft.listing is not None
            and draft.listing.done()
            and draft.room_list is None
            and draft.unlisted_at is not None
            and self._clock() - draft.unlisted_at >= self.limits.list_retry_seconds
        )
        if draft.listing is None or again:
            draft.listing = asyncio.create_task(
                self._listing(draft, source, draft.session.engine.context),
                name=f"prediction-list-{draft.session.draft_id}",
            )
        if not draft.listing.done() and self.limits.list_wait_seconds > 0:
            # ``wait`` neither cancels the read when the time is up nor raises what it
            # raised: the read goes on, and whatever it ends with is its own business.
            await asyncio.wait({draft.listing}, timeout=self.limits.list_wait_seconds)

    async def _listing(self, draft: _Draft, source: RoomListSource, context: DraftContext) -> None:
        places = await self._read_list(source, context)
        if not places:
            draft.unlisted_at = self._clock()
            return
        draft.room_list = places
        if draft.reports or any(job.has_worker for job in draft.running.values()):
            # Something was worked out (or is being) without the list.
            self._outdate(draft)

    async def _read_list(
        self, source: RoomListSource, context: DraftContext
    ) -> Mapping[str, float] | None:
        try:
            async with asyncio.timeout(self.limits.list_timeout_seconds):
                places = await source(context)
        except TimeoutError:
            log.warning("draft %s: reading the room's list took too long", context.draft_id)
            return None
        except Exception as exc:  # the list must never be why a prediction fails
            log.warning(
                "draft %s: the room's list could not be read (%s)",
                context.draft_id,
                type(exc).__name__,
            )
            return None
        return places

    # ------------------------------------------------------------- past drafts

    def _read_history(self, draft: _Draft) -> None:
        """Start reading the draft's past drafts, once, when its first report is out:
        a draft that can't be predicted costs the platform no calls."""
        if self._history is None or draft.reading is not None or self._closed:
            return
        context = draft.session.engine.context
        draft.reading = asyncio.create_task(
            self._reading(draft, self._history, context),
            name=f"prediction-history-{context.draft_id}",
        )

    async def _reading(self, draft: _Draft, source: HistorySource, context: DraftContext) -> None:
        priors: Mapping[str, Array]
        try:
            # One draft at a time: the reads share one slow allowance of platform
            # calls, and drafts opened together would otherwise all run out of time.
            # The time limit starts when the draft's turn does.
            async with self._reading_turn:
                if draft.session.ended:
                    # It waited its turn and nobody is watching any more (the draft
                    # finished, or the feed was dropped as idle): a read now would
                    # only hold up the drafts behind it.
                    priors, report = {}, no_history(context, _NOT_FOLLOWED)
                else:
                    async with asyncio.timeout(self.limits.history_timeout_seconds):
                        priors, report = await source(context)
        except TimeoutError:
            log.warning("draft %s: reading past drafts took too long", context.draft_id)
            priors, report = {}, no_history(context, "reading past drafts took too long")
        except Exception as exc:  # past drafts must never be why a prediction fails
            log.warning(
                "draft %s: past drafts could not be used (%s)", context.draft_id, type(exc).__name__
            )
            priors = {}
            report = no_history(context, f"past drafts could not be used ({type(exc).__name__})")
        draft.priors, draft.history = priors, report
        self._outdate(draft)

    @staticmethod
    def _outdate(draft: _Draft) -> None:
        """What the draft's reports were worked out from has changed: they are not
        served as the board's report any more (still good as a recent one)."""
        draft.generation += 1
        draft.earlier = {**draft.earlier, **draft.reports}
        draft.reports.clear()
        draft.session.notify()  # whoever is watching the draft can ask for the new one

    # ------------------------------------------------- the user's word on a manager

    @staticmethod
    def _said_for(session: DraftSession) -> str:
        """What the words about a draft are kept under. A Sleeper draft has one id for
        good. An ESPN draft is followed under a feed id that is made anew each time the
        room is opened (a reload of the page, a second person in the same league), so
        its words go by league and season: there is one draft of a league in a season."""
        context = session.engine.context
        if context.platform in (Platform.ESPN, Platform.YAHOO) and context.league_id:
            return f"{context.platform.value}:{context.league_id}:{context.season}"
        return session.draft_id

    def presence(self, session: DraftSession) -> Mapping[str, Presence]:
        """What has been said about the managers of this session's draft (those left to
        the model are not listed)."""
        return dict(self._presence.get(self._said_for(session), {}))

    def set_presence(
        self, session: DraftSession, manager_id: str, presence: Presence
    ) -> Mapping[str, Presence]:
        """Say who is picking for ``manager_id`` (``AUTO`` takes the word back), for
        everyone watching this draft. Reports worked out before are outdated and a
        simulation still running is stopped. Kept by the draft (see :meth:`_said_for`),
        so it outlives a restart of the draft's feed. Returns what now holds for the
        draft; raises ``KeyError`` for a manager not in it."""
        if manager_id not in session.engine.context.slot_to_manager_id.values():
            raise KeyError(f"no manager {manager_id!r} in draft {session.draft_id}")
        key = self._said_for(session)
        said = dict(self._presence.get(key, {}))
        before = said.get(manager_id, Presence.AUTO)
        if presence is Presence.AUTO:
            said.pop(manager_id, None)
        else:
            said[manager_id] = presence
        if said:
            self._presence[key] = said
            self._presence.move_to_end(key)
            while len(self._presence) > self.limits.max_drafts * PRESENCE_DRAFTS_KEPT:
                self._presence.popitem(last=False)
        else:
            self._presence.pop(key, None)
        if before is not presence:
            # Every feed of the draft that is being predicted (an ESPN draft can have
            # one per person watching it).
            for draft in self._drafts.values():
                if self._said_for(draft.session) == key:
                    for job in draft.running.values():
                        job.stop.set()  # its answer would be for the old word
                    self._outdate(draft)
        return dict(said)

    def is_current(self, session: DraftSession, report: AvailabilityReport) -> bool:
        """Whether ``report`` is the one kept for the board as it is now: worked out at
        this version of the board and from what is known now (the past drafts read, the
        words said). A report :meth:`recent` gives can fail either way."""
        draft = self._drafts.get(session.draft_id)
        return (
            draft is not None
            and draft.session is session
            and report.engine_version == session.engine.version
            and any(kept is report for kept in draft.reports.values())
        )

    # ------------------------------------------- for drafts the server plays itself

    def predictor(self, context: DraftContext) -> LivePredictor:
        """The predictor for ``context`` (what a practice draft's computer seats draft
        from). Raises :class:`PredictionsNotSetUpError` on a server with no models, or
        :class:`PredictionUnavailableError` for a draft the models don't cover."""
        if self._predictor_for is None:
            raise PredictionsNotSetUpError("this server has no pick models set up")
        return self._predictor_for(context)

    async def room_places(self, context: DraftContext) -> Mapping[str, float] | None:
        """The room's own list for ``context`` (``None``: none can be read)."""
        if self._room_list is None or self._closed:
            return None
        return await self._read_list(self._room_list, context)

    async def starting_styles(self, context: DraftContext) -> tuple[Mapping[str, Array], str]:
        """The managers' starting styles from their past drafts, and a one-line note on
        what was used. ``({}, why)`` when nothing can be read: never raises. Waits its
        turn with the reads of followed drafts and takes at most
        ``history_timeout_seconds``."""
        source = self._history
        if source is None or self._closed:
            return {}, "past drafts are not used on this server"
        try:
            async with self._reading_turn, asyncio.timeout(self.limits.history_timeout_seconds):
                priors, report = await source(context)
        except TimeoutError:
            return {}, "reading past drafts took too long"
        except Exception as exc:  # past drafts are never why a practice draft fails
            return {}, f"past drafts could not be used ({type(exc).__name__})"
        if not priors:
            return {}, report.notes[0] if report.notes else "no past drafts were found"
        return priors, (
            f"{report.managers_matched} of {report.managers_total} leaguemates "
            f"have past drafts ({report.drafts_used} drafts)"
        )

    def __len__(self) -> int:
        return len(self._drafts)

    @property
    def pending(self) -> int:
        """Simulations running or waiting for a worker."""
        return len(self._jobs)

    def planning_basis(self, session: DraftSession) -> PlanningBasis | None:
        """For the whole-draft planner; ``None`` if this draft has no predictions."""
        draft = self._drafts.get(session.draft_id)
        if self._predictor_for is None or draft is None or draft.session is not session:
            return None
        return PlanningBasis(
            self._predictor_for,
            draft.priors,
            self.presence(session),
            draft.room_list,
            draft.memo,
            draft.generation,
        )

    def recent(self, session: DraftSession, manager_id: str) -> AvailabilityReport | None:
        """The last report worked out for ``manager_id`` in this session's draft, as
        long as it is still about the team's next two picks: the board may have moved
        on since, by any number of other teams' picks, but not past one of the team's
        own. ``None`` when there is none such. Starts nothing.

        This is what advice uses while the report for the board as it is now is
        being worked out: its odds are for the right picks, from a board a few picks
        old, and the players taken since are no longer offered anyway."""
        if self._predictor_for is None:
            return None
        draft = self._drafts.get(session.draft_id)
        if draft is None or draft.session is not session:
            return None
        report = draft.reports.get(manager_id) or draft.earlier.get(manager_id)
        if report is None or report.engine_version > session.engine.version:
            return None
        mine = _next_two(session.engine, manager_id)
        if (report.next_pick_no, report.following_pick_no) != mine:
            return None
        return report

    # ----------------------------------------------------------------- reports

    async def availability(
        self, session: DraftSession, manager_id: str, *, client: str | None = None
    ) -> AvailabilityReport:
        """The report for ``manager_id`` in the session's draft as it stands now.

        ``client`` says who is asking (the API passes the client's address), for the
        limit on simulations per client; ``None`` is not limited.

        Raises :class:`PredictionUnavailableError` (this draft can't be predicted, with
        the reason), :class:`PredictionBusyError` (not ready in time, or the queue is
        full; ask again), or ``KeyError`` (no such manager in the draft).
        """
        if self._closed:
            raise PredictionBusyError("the server is shutting down")
        predictor_for = self._predictor_for
        if predictor_for is None:
            raise PredictionsNotSetUpError("predictions are not set up on this server")
        engine = session.engine
        if manager_id not in engine.context.slot_to_manager_id.values():
            raise KeyError(f"no manager {manager_id!r} in draft {session.draft_id}")
        if engine.context.settings.draft_type is DraftType.AUCTION:
            # Said here, before a worker is asked: an auction has no order of picks.
            raise PredictionUnavailableError(AUCTION_NOT_PREDICTED)
        draft = self._draft(session)
        if self._history is not None and draft.history is None:
            draft.history = no_history(engine.context, "past drafts are still being read")
        kept = draft.reports.get(manager_id)
        if kept is not None and kept.engine_version == engine.version:
            return kept
        if draft.refused is not None and draft.refused[0] == engine.version:
            raise PredictionUnavailableError(draft.refused[1])
        job = draft.running.get(manager_id)
        if (
            job is not None
            and job.version is not None
            and job.version < engine.version
            and not job.task.done()
            and _on_the_clock(engine, manager_id)
        ):
            # The team is on the clock and the simulation running is for an older
            # board: its result would only be asked for again. Stop it, so the one for
            # this board gets the worker at once. (Between the team's turns a running
            # simulation is left to finish: picks can come faster than simulations,
            # and the last finished report is what advice uses meanwhile.)
            job.stop.set()
            job = None
        if job is None or job.task.done() or job.task.cancelling():
            # (Listed but over, or being dropped: it has not been cleared away yet. Its
            # result, if it had one, would have been found above.)
            job = self._start(draft, manager_id, client, predictor_for)
        job.waiting += 1
        try:
            # Shielded: one impatient request must not cancel what others wait for.
            return await asyncio.wait_for(asyncio.shield(job.task), self.limits.timeout_seconds)
        except TimeoutError:
            raise PredictionBusyError(
                "the prediction is still being worked out; try again in a moment"
            ) from None
        except asyncio.CancelledError:
            current = asyncio.current_task()
            if job.task.cancelled() and not (current is not None and current.cancelling()):
                # The simulation was dropped (the draft's feed restarted, or the server
                # is stopping), not this request. The next try starts a fresh one.
                raise PredictionBusyError(
                    "the server is shutting down"
                    if self._closed
                    else "the draft's feed restarted; try again in a moment"
                ) from None
            raise
        finally:
            job.waiting -= 1
            if job.waiting == 0 and not job.has_worker and not job.task.done():
                # Nobody is waiting and no thread is working on it: give up its place
                # in the queue instead of simulating for no one.
                job.task.cancel()

    def _start(
        self, draft: _Draft, manager_id: str, client: str | None, predictor_for: PredictorFactory
    ) -> _Job:
        if len(self._jobs) >= self.limits.capacity:
            raise PredictionBusyError(
                "the server is busy with other predictions; try again in a moment"
            )
        if client is not None and self._by_client[client] >= self.limits.per_client:
            raise PredictionBusyError(
                "your earlier predictions are still being worked out; try again in a moment"
            )
        job = _Job(client)
        job.task = asyncio.create_task(
            self._simulate(draft, manager_id, job, predictor_for),
            name=f"prediction-{draft.session.draft_id}",
        )
        draft.running[manager_id] = job
        self._jobs.add(job)
        if client is not None:
            self._by_client[client] += 1
        job.task.add_done_callback(lambda _done: self._finished(draft, manager_id, job))
        return job

    def _finished(self, draft: _Draft, manager_id: str, job: _Job) -> None:
        if draft.running.get(manager_id) is job:
            del draft.running[manager_id]
        self._jobs.discard(job)
        if job.client is not None:
            self._by_client[job.client] -= 1
            if self._by_client[job.client] <= 0:
                del self._by_client[job.client]
        if job.task.cancelled():
            return
        error = job.task.exception()  # retrieved here, so a result nobody waited for is quiet
        if error is not None and not isinstance(
            error, (PredictionUnavailableError, PredictionSupersededError, KeyError)
        ):
            log.error(
                "prediction for draft %s failed (%s)", draft.session.draft_id, type(error).__name__
            )

    async def _simulate(
        self, draft: _Draft, manager_id: str, job: _Job, predictor_for: PredictorFactory
    ) -> AvailabilityReport:
        await self._listed(draft)
        await self._free.acquire()
        loop = asyncio.get_running_loop()

        def release(_done: object) -> None:
            # On the worker thread, when it has really finished (or at once if the
            # work never started). After shutdown there is no loop to tell.
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(self._free.release)

        try:
            # Taken now, not when the request came in: this is the board as it stands
            # when a worker is free. The copy is the worker's alone.
            engine = draft.session.engine.copy()
            job.version = engine.version
            generation, priors, history = draft.generation, draft.priors, draft.history
            said, room_list = self.presence(draft.session), draft.room_list
            started = time.monotonic()
            work = self._pool.submit(
                self._work,
                predictor_for,
                engine,
                manager_id,
                priors,
                history,
                job.stop.is_set,
                said,
                room_list,
                draft.memo,
            )
        except BaseException:
            self._free.release()
            raise
        job.has_worker = True
        self.simulations += 1
        work.add_done_callback(release)
        try:
            report = await asyncio.wrap_future(work)
        except SimulationStopped:
            raise PredictionSupersededError(
                "the board has moved on; the prediction for it is being worked out"
            ) from None
        except PredictionsNotSetUpError:
            raise  # the server's problem, not this draft's: nothing to remember
        except PredictionUnavailableError as exc:
            draft.refused = (engine.version, str(exc))
            raise
        log.info(
            "prediction for draft %s, pick %s: %.2f s",
            engine.context.draft_id,
            report.next_pick_no,
            time.monotonic() - started,
        )
        kept = draft.reports.get(manager_id)
        if draft.generation == generation and (
            kept is None or kept.engine_version <= report.engine_version
        ):
            draft.reports[manager_id] = report
        self._read_history(draft)
        return report

    @staticmethod
    def _work(
        predictor_for: PredictorFactory,
        engine: DraftEngine,
        manager_id: str,
        priors: Mapping[str, Array],
        history: HistoryReport | None,
        stop: Callable[[], bool] | None = None,
        presence: Mapping[str, Presence] | None = None,
        room_list: Mapping[str, float] | None = None,
        memo: RebuildMemo | None = None,
    ) -> AvailabilityReport:
        """On a worker thread. Touches nothing but its own copy of the engine (the
        starting styles are never changed once they exist, only replaced)."""
        predictor = predictor_for(engine.context)
        seed = _seed(engine.context.draft_id, manager_id, engine.version)
        return predictor.predict(
            engine,
            manager_id,
            rng=np.random.default_rng(seed),
            priors=priors,
            history=history,
            stop=stop,
            presence=presence,
            room_list=room_list,
            memo=memo,
        )

    async def close(self) -> None:
        """Stop taking requests and wait for nothing: running simulations finish on
        their threads (each is bounded) and their results are dropped."""
        self._closed = True
        tasks: list[asyncio.Task[AvailabilityReport] | asyncio.Task[None]] = [
            job.task for draft in self._drafts.values() for job in draft.running.values()
        ]
        tasks += [draft.reading for draft in self._drafts.values() if draft.reading is not None]
        tasks += [draft.listing for draft in self._drafts.values() if draft.listing is not None]
        await stop_tasks(*tasks)
        self._drafts.clear()
        self._pool.shutdown(wait=False, cancel_futures=True)
