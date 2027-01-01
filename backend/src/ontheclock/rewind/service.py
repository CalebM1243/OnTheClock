"""Rewinding a person's past Sleeper draft on the server (docs/REWIND.md).

The replay is plain number work and takes seconds, so it never runs on the event loop
or beside the live drafts' threads: it runs in **one worker process** at low priority,
one rewind at a time, under a time limit (:data:`TIME_LIMIT_S`), and not at all while a
live draft is under way on the server (a pick must never wait for a rewind). A rewind
past the limit ends the worker (the next one starts a fresh process) instead of running
on. A few requests may wait their
turn; past :data:`MAX_WAITING` the answer is "busy". Answers are kept in memory per
caller (:data:`CACHE_SIZE` in all), until the season's files change, and dropped with
the caller's account.
"""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import gc
import hashlib
import logging
import multiprocessing
import os
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from ontheclock.adapters.epoch import from_epoch_ms
from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.corpus import NO_LEAGUE_IDS, _week, is_mock, to_corpus_draft
from ontheclock.adapters.sleeper.history import _with_order
from ontheclock.adapters.sleeper.schemas import SleeperDraftSummary
from ontheclock.backtest.rewind import (
    CLEAN_SEASONS,
    DraftRewind,
    RewindRefusedError,
    refusal,
    rewind_seat,
)
from ontheclock.backtest.run import BacktestConfig, SeasonData
from ontheclock.jobs.memory import free_bytes
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.rewind.data import (
    WEEKS,
    SeasonNotReadyError,
    SeasonSource,
    ensure_season,
    files_signature,
    load_season,
    season_dir,
)
from ontheclock.rewind.hindsight import Hindsight, best_team
from ontheclock.rewind.hindsight import refusal as hindsight_refusal
from ontheclock.workers import stop_now

log = logging.getLogger(__name__)

TIME_LIMIT_S = 40.0
"""The most one rewind may take. Measured (December 2026, one core): 0.7-0.9 s without
pick odds, 9-13 s with them for a 12-team, 15-round seat; the limit leaves room for a
slower host, and the worker runs at low priority."""
FIRST_TIME_LIMIT_S = 60.0
"""The first rewind of a season also reads its files into the worker (a few seconds
for 17 weeks of stats); it gets longer."""
MAX_WAITING = 4
CACHE_SIZE = 64
IDLE_STOP_S = 60.0
"""The worker process ends after this long without a job (it holds the season it read)."""
IDLE_CHECK_S = 5.0
"""How often an idle worker checks whether to end (idle long enough, or a live draft)."""
WORKER_NEEDS_BYTES = 300 * 1024 * 1024
"""Memory a worker needs (measured up to 271 MB, docs/REWIND.md): it isn't started with
less available, so a rewind can't push the server out of memory."""
RUNS = 300
"""Simulated drafts behind each pick's odds: what the fair backtests ran with
(docs/BACKTEST.md, "Running it"), so a rewind equals ``backtest run --runs 300``."""


def rewind_config() -> BacktestConfig:
    """The backtest settings a rewind uses: the live advice, ``--runs 300``, the
    default seed and schedules."""
    return BacktestConfig(runs=RUNS)


class RewindNotFoundError(LookupError):
    """No such draft or user, or the user has no seat in the draft (message for people)."""


class RewindBusyError(RuntimeError):
    """Too many rewinds are waiting."""


class RewindNoMemoryError(RuntimeError):
    """Too little memory is free to start the worker."""


class RewindTimeoutError(RuntimeError):
    """The rewind took longer than its limit and was stopped."""


@dataclass(frozen=True)
class RewindJob:
    root: str
    season: str
    draft: str
    """The :class:`CorpusDraft`, as JSON."""
    seat: int
    kind: str = "rewind"
    """``rewind``, or ``hindsight`` (:mod:`ontheclock.rewind.hindsight`)."""


_LOADED: dict[str, tuple[tuple[tuple[str, int, int], ...], SeasonData]] = {}
"""In the worker: the last season's data, with the files it was read from. One season
only: each holds 130 to 270 MB in the worker (docs/REWIND.md), and the server has 512."""


def run_job(job: RewindJob) -> str:
    """In the worker process: the rewind, as JSON."""
    root = Path(job.root)
    signature = files_signature(season_dir(root, job.season))
    kept = _LOADED.get(job.season)
    if kept is None or kept[0] != signature:
        _LOADED.clear()
        _give_back_memory()
        _LOADED[job.season] = (signature, load_season(root, job.season))
    data = _LOADED[job.season][1]
    draft = CorpusDraft.model_validate_json(job.draft)
    if job.kind == "hindsight":
        return best_team(draft, job.seat, data).model_dump_json()
    return rewind_seat(draft, job.seat, data, rewind_config()).model_dump_json()


def _give_back_memory() -> None:
    """Returns the memory of the season just dropped to the system (glibc keeps freed
    memory otherwise), so the worker's size is one season's, not the sum."""
    gc.collect()
    # Not glibc: the memory is reused, not returned.
    with contextlib.suppress(OSError, AttributeError):
        ctypes.CDLL("libc.so.6").malloc_trim(0)


class Runner(Protocol):
    async def run(self, job: RewindJob, timeout_s: float) -> str: ...

    def close(self) -> None: ...


def _lower_priority() -> None:
    """In the worker: let the live drafts' process go first."""
    if hasattr(os, "nice"):
        os.nice(10)


def _cgroup_free(folder: Path = Path("/sys/fs/cgroup")) -> int | None:
    """The container's memory limit less what it uses (cgroup v2), if it has one."""
    try:
        limit = (folder / "memory.max").read_text().strip()
        used = int((folder / "memory.current").read_text().strip())
    except (OSError, ValueError):
        return None
    return int(limit) - used if limit.isdecimal() else None


def available_bytes() -> int | None:
    """Memory a new process can use now: the machine's free memory, or the container's
    room under its limit when that is smaller. ``None`` when neither is known."""
    known = [n for n in (free_bytes(), _cgroup_free()) if n is not None]
    return min(known) if known else None


class ProcessRunner:
    """Runs jobs in one worker process; a job past its time ends the process.

    The worker keeps the season it read (its memory is measured in docs/REWIND.md), so
    it also ends after ``idle_stop_s`` without a job, and as soon as ``busy()`` says a
    live draft is under way: a draft must not share the server's memory with it. It is
    not started at all with less than :data:`WORKER_NEEDS_BYTES` available."""

    def __init__(
        self,
        work: Callable[[RewindJob], str] = run_job,
        idle_stop_s: float = IDLE_STOP_S,
        *,
        busy: Callable[[], bool] = lambda: False,
        available: Callable[[], int | None] = available_bytes,
        check_s: float = IDLE_CHECK_S,
    ) -> None:
        self._work = work
        self._idle_stop_s = idle_stop_s
        self._busy = busy
        self._available = available
        self._check_s = check_s
        self._pool: ProcessPoolExecutor | None = None
        self._warm: set[str] = set()
        self._running = 0
        self._idle: asyncio.TimerHandle | None = None
        self._idle_since = 0.0

    def _start(self) -> ProcessPoolExecutor:
        if self._pool is None:
            free = self._available()
            if free is not None and free < WORKER_NEEDS_BYTES:
                raise RewindNoMemoryError(
                    "The server is short of memory right now; try the rewind again later."
                )
            self._pool = ProcessPoolExecutor(
                1, mp_context=multiprocessing.get_context("spawn"), initializer=_lower_priority
            )
        return self._pool

    async def run(self, job: RewindJob, timeout_s: float) -> str:
        self._cancel_idle()
        pool = self._start()
        limit = timeout_s if job.season in self._warm else max(timeout_s, FIRST_TIME_LIMIT_S)
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(pool, self._work, job)
        self._running += 1
        try:
            answer = await asyncio.wait_for(future, limit)
        except TimeoutError as exc:
            self._stop()
            raise RewindTimeoutError(f"the rewind took over {limit:.0f} s") from exc
        except BaseException:
            # A worker that died or a job that raised: the next job gets a fresh one
            # only if the pool broke (a raised error leaves it working).
            if getattr(pool, "_broken", False):
                self._stop()
            raise
        finally:
            self._running -= 1
            if self._running == 0 and self._pool is not None:
                self._idle_since = loop.time()
                self._idle = loop.call_later(self._check_s, self._check_idle)
        self._warm = {job.season}  # the worker keeps only the last season read
        return answer

    def _check_idle(self) -> None:
        loop = asyncio.get_running_loop()
        if self._busy() or loop.time() - self._idle_since >= self._idle_stop_s:
            self._stop()
        else:
            self._idle = loop.call_later(self._check_s, self._check_idle)

    def _cancel_idle(self) -> None:
        if self._idle is not None:
            self._idle.cancel()
            self._idle = None

    def _stop(self) -> None:
        self._cancel_idle()
        self._warm = set()  # a new worker reads every season afresh
        if self._pool is not None:
            stop_now(self._pool)
            self._pool = None

    def close(self) -> None:
        self._stop()


class InlineRunner:
    """Runs jobs in this process (tests, and a server without a worker)."""

    def __init__(self, work: Callable[[RewindJob], str] = run_job) -> None:
        self._work = work

    async def run(self, job: RewindJob, timeout_s: float) -> str:
        async with asyncio.timeout(max(timeout_s, FIRST_TIME_LIMIT_S)):
            return await asyncio.to_thread(self._work, job)

    def close(self) -> None:
        pass


@dataclass(frozen=True)
class RewindDraft:
    """One of a person's past drafts, as the rewind page lists them."""

    draft_id: str
    season: str
    name: str | None
    started_at: int | None
    """Epoch milliseconds."""
    week: str | None
    draft_type: str | None
    mock: bool
    teams: int | None
    rounds: int | None
    problem: str | None
    """Why it can't be rewound, if that is known before reading it whole."""


def _hash(raw: str | None) -> str | None:
    if raw is None:
        return None
    return hashlib.sha256(f"ontheclock-rewind\n{raw}".encode()).hexdigest()[:16]


def _nfl_weeks(state: Any, season: str) -> tuple[int, bool]:
    """Weeks of ``season`` with final stats, and whether the season is over, from
    Sleeper's ``/state/nfl`` (read leniently: an odd answer means "over" for a past
    season and "nothing played" for the current one)."""
    current = str(state.get("season", "")) if isinstance(state, Mapping) else ""
    if not current.isdecimal() or season < current:
        return WEEKS, True
    if season > current:
        return 0, False
    kind = state.get("season_type")
    week = state.get("week")
    if kind in ("post", "off"):
        return WEEKS, True
    if kind != "regular" or not isinstance(week, int):
        return 0, False
    return max(0, min(week - 1, WEEKS)), False


Key = tuple[str, str, int]


class RewindService:
    def __init__(
        self,
        client: SleeperClient,
        root: Path,
        runner: Runner | None = None,
        *,
        time_limit_s: float = TIME_LIMIT_S,
        clock: Callable[[], float] = time.time,
        live_drafts: Callable[[], int] = lambda: 0,
    ) -> None:
        """``live_drafts``: how many drafts the server is following now; no rewind
        starts while there are any."""
        self._client = client
        self._root = root
        self._runner: Runner = runner or ProcessRunner(busy=lambda: live_drafts() > 0)
        self._time_limit_s = time_limit_s
        self._clock = clock
        self._live_drafts = live_drafts
        self._slot = asyncio.Semaphore(1)
        self._waiting = 0
        self._cache: OrderedDict[tuple[str, Key], tuple[Any, DraftRewind | Hindsight]] = (
            OrderedDict()
        )

    def close(self) -> None:
        self._runner.close()

    # ---------------------------------------------------------------- listing

    async def drafts(self, username: str) -> list[RewindDraft]:
        """The person's finished drafts of the seasons rewinds cover, newest first."""
        user = await self._user(username)
        out: list[RewindDraft] = []
        for season in sorted(CLEAN_SEASONS, reverse=True):
            leagues = {
                league.league_id: league.name
                for league in await self._client.get_user_leagues(user, season)
            }
            for one in await self._client.get_user_drafts(user, season, on_bad_entry=_skip):
                if one.status == "complete" and one.sport in (None, "nfl"):
                    name = leagues.get(one.league_id) if one.league_id else None
                    out.append(_listed(one, season, name))
        out.sort(key=lambda d: d.started_at or 0, reverse=True)
        return out

    async def _user(self, username: str) -> str:
        try:
            user = await self._client.get_user(username)
        except NotFoundError as exc:
            raise RewindNotFoundError("No Sleeper user by that name.") from exc
        return user.user_id

    # -------------------------------------------------------------- rewinding

    async def rewind(
        self, caller: str, draft_id: str, *, username: str | None = None, seat: int | None = None
    ) -> DraftRewind:
        draft, seat = await self._draft(draft_id, username, seat)
        return await self.rewind_of(caller, draft_id, draft, seat)

    async def rewind_of(self, caller: str, key: str, draft: CorpusDraft, seat: int) -> DraftRewind:
        """:meth:`rewind` of a draft already read (an ESPN league's, #2263)."""
        reason = refusal(draft, seat)
        if reason is not None:
            raise RewindRefusedError(reason)
        await self._ensure(draft.season)
        return await self._answer(caller, "sleeper", key, draft, seat, DraftRewind)

    async def hindsight(self, caller: str, draft_id: str, username: str) -> Hindsight:
        """The best team ``username`` could have drafted (#2149), once the season's last
        week has been played. Same worker and limits as a rewind."""
        draft, seat = await self._draft(draft_id, username, None)
        return await self.hindsight_of(caller, draft_id, draft, seat)

    async def hindsight_of(self, caller: str, key: str, draft: CorpusDraft, seat: int) -> Hindsight:
        """:meth:`hindsight` of a draft already read (an ESPN league's, #2263). ``key``
        names it in this caller's cache."""
        reason = hindsight_refusal(draft, seat)
        if reason is not None:
            raise RewindRefusedError(reason)
        await self._ensure(draft.season)
        played, finished = _nfl_weeks(await self._client.get_raw_nfl_state(), draft.season)
        if not finished and played < WEEKS:
            raise RewindRefusedError(f"This opens after the {draft.season} season's last week.")
        return await self._answer(caller, "hindsight", key, draft, seat, Hindsight)

    async def _answer[A: (DraftRewind, Hindsight)](
        self, caller: str, kind: str, draft_id: str, draft: CorpusDraft, seat: int, shape: type[A]
    ) -> A:
        signature = files_signature(season_dir(self._root, draft.season))
        key = (caller, (kind, draft_id, seat))
        kept = self._cache.get(key)
        if kept is not None and kept[0] == signature and isinstance(kept[1], shape):
            self._cache.move_to_end(key)
            return kept[1]
        job = RewindJob(
            str(self._root),
            draft.season,
            draft.model_dump_json(),
            seat,
            "hindsight" if kind == "hindsight" else "rewind",
        )
        answer = shape.model_validate_json(await self._run(job))
        self._cache[key] = (signature, answer)
        while len(self._cache) > CACHE_SIZE:
            self._cache.popitem(last=False)
        return answer

    async def _run(self, job: RewindJob) -> str:
        if self._live_drafts() > 0:
            raise RewindBusyError(
                "A live draft is under way on the server. Rewinds wait until it is over,"
                " so they never slow a pick; try again later."
            )
        if self._waiting >= MAX_WAITING:
            raise RewindBusyError("Other rewinds are running; try again in a minute.")
        self._waiting += 1
        try:
            async with self._slot:
                raw = await self._runner.run(job, self._time_limit_s)
        finally:
            self._waiting -= 1
        return raw

    async def _ensure(self, season: str) -> None:
        state = await self._client.get_raw_nfl_state()
        played, finished = _nfl_weeks(state, season)
        if played == 0:
            raise SeasonNotReadyError(f"No week of the {season} season has been played yet.")
        source = SeasonSource(
            projections=self._client.get_raw_season_projections,
            stats=self._client.get_raw_season_stats,
            week_stats=self._client.get_raw_week_stats,
        )
        await ensure_season(
            self._root, season, source, weeks_played=played, finished=finished, now=self._clock
        )

    async def _draft(
        self, draft_id: str, username: str | None, seat: int | None
    ) -> tuple[CorpusDraft, int]:
        try:
            raw = await self._client.get_draft(draft_id)
        except NotFoundError as exc:
            raise RewindNotFoundError("No Sleeper draft with that id.") from exc
        if raw.status != "complete":
            raise RewindRefusedError("That draft hasn't finished.")
        if raw.season not in CLEAN_SEASONS:
            raise RewindRefusedError(refusal_for_season(raw.season))
        league = None
        if not is_mock(raw) and raw.league_id is not None:
            league = await self._client.get_league(raw.league_id)
            raw = await _with_order(self._client, raw, raw.league_id)
        picks = await self._client.get_draft_picks(draft_id)
        if username is not None:
            user = await self._user(username)
            slot = (raw.draft_order or {}).get(user)
            if slot is None:
                raise RewindNotFoundError("That user had no team in this draft.")
            seat = slot
        if seat is None:
            raise RewindNotFoundError("Say whose team to rewind (a Sleeper username).")
        return to_corpus_draft(raw, picks, league=league, hasher=_hash), seat

    # ------------------------------------------------------- account data

    def count(self, caller: str) -> int:
        return sum(1 for owner, _ in self._cache if owner == caller)

    def forget(self, caller: str) -> int:
        mine = [key for key in self._cache if key[0] == caller]
        for key in mine:
            del self._cache[key]
        return len(mine)


def refusal_for_season(season: str) -> str:
    seasons = " and ".join(sorted(CLEAN_SEASONS))
    return (
        f"Rewinds cover {seasons} drafts only. The projections saved for {season} were"
        " updated during that season, so the advice would know how it went."
    )


def _skip(_: Exception) -> None:
    """A user draft we can't read is left out of the list."""


def _listed(one: SleeperDraftSummary, season: str, name: str | None) -> RewindDraft:
    started = from_epoch_ms(one.start_time)
    week = _week(started) if started is not None else None
    problem = None
    window = CLEAN_SEASONS[season]
    if one.type not in ("snake", "linear"):
        problem = "Only snake and linear drafts can be rewound."
    elif week is None:
        problem = "This draft has no start date."
    elif week < window[0]:
        problem = "Held before the projections we have (late August)."
    elif week > window[1]:
        problem = "Held after the season began."
    return RewindDraft(
        draft_id=one.draft_id,
        season=season,
        name=name,
        started_at=one.start_time,
        week=week,
        draft_type=one.type,
        mock=one.league_id is None or one.league_id in NO_LEAGUE_IDS,
        teams=one.settings.teams if one.settings else None,
        rounds=one.settings.rounds if one.settings else None,
        problem=problem,
    )
