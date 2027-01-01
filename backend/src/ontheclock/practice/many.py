"""Your first six rounds, drafted many times (issue #2379).

The practice draft's own room plays the first rounds over and over: the computer seats draft
as they do in practice and the person's seat follows the first advice each time. What comes
back is the person's picks in each run, nothing else. The page counts them.

The server is small and a live draft goes first: one run at a time for everybody, on one
low-priority thread with a pause after each draft, and none while a live draft is followed
(a run it was in the middle of is played again, the same, afterwards). Results are kept in
memory for a day per caller, settings and season; a restart forgets them.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import threading
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Literal, Protocol

import numpy as np

from ontheclock.adapters.errors import AdapterError
from ontheclock.engine import DraftEngine
from ontheclock.practice import starts
from ontheclock.practice.drafts import PracticeDraft, PracticeDrafts, PracticeError, Rehearsals
from ontheclock.practice.espn import KeptLeague
from ontheclock.practice.league import PracticeSettings
from ontheclock.prediction.live import LivePredictor, PredictionUnavailableError
from ontheclock.recommend.live import AdviceUnavailableError, advise_draft
from ontheclock.scouting.styles import TeamStyles
from ontheclock.sessions.advice import AdviceService, Inputs
from ontheclock.valuation.findings import Finding
from ontheclock.valuation.value import Baseline

log = logging.getLogger(__name__)

ROUNDS = 6
RUNS = 40
SOON = 5
"""Runs in hand before an answer shows them, while the rest are played."""
PAUSE_SECONDS = 0.05
"""Rest after each draft: a moment for whatever else the server has to answer. The thread
runs at the lowest priority, so a longer rest only makes the person wait."""
QUIET_SECONDS = 5.0
"""How often a run waiting for a live draft to end looks again."""
MAX_KEPT = 64
MAX_WAITING = 12
"""Jobs not finished yet, the one being played included: one of each person's."""


class FirstRoundsFullError(PracticeError):
    """Too many are waiting to be played."""


@dataclass(frozen=True)
class Took:
    """One of the person's picks in one run."""

    pick_no: int
    round: int
    player_id: str
    name: str
    position: str | None
    nfl_team: str | None


State = Literal["working", "done", "failed"]


@dataclass
class Job:
    settings: PracticeSettings
    client: str
    seed: int
    total: int
    day: date
    state: State = "working"
    runs: list[tuple[Took, ...]] = field(default_factory=list)
    played: datetime | None = None
    left_out: tuple[str, ...] = ()
    error: str | None = None
    cancelled: bool = False
    styles: TeamStyles | None = None
    """Where an ESPN league's teams start from."""
    league: KeptLeague | None = None
    """Last season's copy of an ESPN league, when the newer read has run out."""
    question: starts.Question | None = None
    """Set: ways to start are compared (:mod:`.starts`), and ``runs`` stays empty."""
    beginnings: list[starts.Beginning] = field(default_factory=list)

    @property
    def done(self) -> int:
        return len(self.runs) if self.question is None else len(self.beginnings)


class _LiveDraftError(Exception):
    """A live draft started, or the person stopped the job: this run is set aside."""


class FirstRounds:
    def __init__(
        self,
        drafts: PracticeDrafts,
        advice: AdviceService,
        *,
        busy: Callable[[], bool],
        runs: int = RUNS,
        beginnings: int = starts.BEGINNINGS,
        pause: float = PAUSE_SECONDS,
        quiet: float = QUIET_SECONDS,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._drafts = drafts
        self._advice = advice
        self._busy = busy
        self._runs = runs
        self._beginnings = beginnings
        self._pause = pause
        self._quiet = quiet
        self._now = now
        self._sleep = sleep
        self._jobs: dict[str, Job] = {}
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._worker: asyncio.Task[None] | None = None
        self._pool = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="first-rounds", initializer=_lowest_priority
        )
        self._stop = threading.Event()
        self._filling: dict[str, int] = {}
        """Callers whose early rounds are being picked, with the round it is in."""

    def ask(
        self,
        settings: PracticeSettings,
        client: str,
        styles: TeamStyles | None = None,
        league: KeptLeague | None = None,
        question: starts.Question | None = None,
    ) -> Job:
        """The job for these settings today, started if there is none. ``styles``: an ESPN
        league's, as for a practice draft; read again with new ones, it is a new job.
        ``question``: compare ways to start instead, in the same line."""
        today = self._now().date()
        season = self._advice.upcoming_season()
        mark = "" if styles is None else styles.mark
        mark += "" if league is None else f"|{league.last_season}"
        mark += "" if question is None else f"|{question}"
        key = hashlib.sha256(
            f"{client}|{season}|{today}|{mark}|{settings.model_dump_json()}".encode()
        ).hexdigest()
        job = self._jobs.get(key)
        if job is not None:
            # A failure is told once; the next ask plays it again.
            if job.state == "failed":
                del self._jobs[key]
            return job
        self._forget_old(today)
        working = [j for j in self._jobs.values() if j.state == "working"]
        if any(j.client == client for j in working):
            raise FirstRoundsFullError(
                "Your last draft is still being played out. Try again in a few minutes."
            )
        if len(working) >= MAX_WAITING:
            raise FirstRoundsFullError("Others are being played out. Try again in a few minutes.")
        # The same for everyone with these settings today, so a reload after a restart
        # shows the same numbers. Whatever is compared starts from the same drafts.
        seed = int.from_bytes(
            hashlib.sha256(f"{season}|{today}|{settings.model_dump_json()}".encode()).digest()[:8],
            "big",
        )
        job = Job(
            settings=settings, client=client, seed=seed, day=today,
            total=self._runs if question is None else self._beginnings,
            styles=styles, league=league, question=question,
        )  # fmt: skip
        self._jobs.pop(key, None)
        self._jobs[key] = job
        self._queue.put_nowait(key)
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._work(), name="first-rounds")
        return job

    def cancel(self, client: str) -> None:
        """Stop what this caller still has being played or waiting, and forget it. The
        pick being worked out is finished first."""
        for key, job in list(self._jobs.items()):
            if job.client == client and job.state == "working":
                job.cancelled = True
                del self._jobs[key]

    def _forget_old(self, today: date) -> None:
        for key, job in list(self._jobs.items()):
            if job.state != "working" and (job.day != today or len(self._jobs) >= MAX_KEPT):
                del self._jobs[key]

    def filling(self, client: str) -> int | None:
        """The round being picked for ``client``'s new draft; ``None``: none is."""
        return self._filling.get(client)

    async def fill(
        self,
        draft: PracticeDraft,
        client: str,
        start_round: int,
        plan: Mapping[int, Sequence[str]],
    ) -> None:
        """Pick the rounds before ``start_round`` of a new practice draft. The person's
        seat takes the first player of ``plan``'s round still there, else the advice's
        first. It runs on this class's one low-priority thread, so a live draft goes
        first; past the draft's own time limit the rest take the best player left."""
        if client in self._filling or len(self._filling) >= MAX_WAITING:
            raise FirstRoundsFullError("Others are being played out. Try again in a few minutes.")
        self._filling[client] = 1
        try:
            inputs = await self._advice.season_inputs(draft.context.season)
            choose = self._chooser(draft, client, inputs, plan)
            await draft.fill(start_round, choose, self._pool)
        finally:
            del self._filling[client]

    def _chooser(
        self,
        draft: PracticeDraft,
        client: str,
        inputs: Inputs,
        plan: Mapping[int, Sequence[str]],
    ) -> Callable[[DraftEngine], str]:
        store, payload, researched = inputs
        context = draft.context
        baselines = store.board(payload, context.scoring).baselines
        findings = tuple(researched.findings) if researched is not None else ()
        me = draft.me.platform_id
        deadline = time.monotonic() + self._drafts.limits.cpu_seconds

        def choose(engine: DraftEngine) -> str:
            clock = engine.on_the_clock()
            number = 1 if clock is None else clock.round
            self._filling[client] = number
            for wanted in plan.get(number, ()):
                player_id = wanted.split(":", 1)[-1]
                if draft.takeable(player_id):
                    return player_id
            if time.monotonic() > deadline or self._stop.is_set():
                return draft.best_left()
            seed = hashlib.sha256(f"{context.draft_id}:{me}:{engine.version}".encode()).digest()
            rng = np.random.default_rng(int.from_bytes(seed[:8], "big"))
            return first_advice(draft, engine, me, baselines, findings, rng)

        return choose

    @property
    def advice(self) -> AdviceService:
        return self._advice

    async def when_quiet[T](self, work: Callable[[Callable[[], bool]], T | None]) -> T:
        """Run ``work`` on the same thread, after everything people are waiting for.
        ``work`` is given a question to ask as it goes, whether to stop for now; it then
        answers ``None`` and is run again, to go on where it was."""
        loop = asyncio.get_running_loop()
        while True:
            if self._busy() or any(j.state == "working" for j in self._jobs.values()):
                await self._sleep(self._quiet)
                continue
            done = await loop.run_in_executor(
                self._pool, work, lambda: self._stop.is_set() or self._busy()
            )
            await self._sleep(self._pause)
            if done is not None:
                return done

    async def close(self) -> None:
        self._stop.set()
        if self._worker is not None:
            self._worker.cancel()
            await asyncio.gather(self._worker, return_exceptions=True)
        self._pool.shutdown(wait=False, cancel_futures=True)
        self._jobs.clear()

    async def _work(self) -> None:
        while True:
            job = self._jobs.get(await self._queue.get())
            # Stopped and asked again, a key can be queued twice: play it once.
            if job is None or job.state != "working":
                continue
            try:
                await self._play(job)
            except (PracticeError, AdviceUnavailableError) as exc:
                job.state, job.error = "failed", str(exc)
            except PredictionUnavailableError:
                job.state, job.error = "failed", "Drafts like this one can't be played out yet."
            except AdapterError:
                job.state, job.error = "failed", "Sleeper is unavailable. Try again."
            except Exception:
                log.exception("first rounds: the job failed")
                job.state, job.error = "failed", "That didn't work. Try again."

    async def _play(self, job: Job) -> None:
        digest = hashlib.sha256(f"first-rounds:{job.seed}".encode()).hexdigest()
        rehearsals = await self._drafts.rehearsals(
            job.settings, job.client, f"practice-{digest[:32]}", job.seed,
            styles=job.styles, league=job.league,
        )  # fmt: skip
        job.left_out = rehearsals.left_out
        if job.question is not None and (said := starts.why_not(rehearsals.context)) is not None:
            raise PracticeError(said)
        inputs = await self._advice.season_inputs(rehearsals.context.season)
        loop = asyncio.get_running_loop()
        # Whom the person's seat took, by the board it was asked at: runs that reach the
        # same board get the same advice, so it is worked out once.
        advised: dict[tuple[str, ...], str] = {}
        while job.done < job.total and not job.cancelled:
            if self._busy():
                await self._sleep(self._quiet)
                continue
            draft = rehearsals.new(np.random.default_rng([job.seed, job.done]))
            try:
                if job.question is not None:
                    job.beginnings.append(
                        await loop.run_in_executor(self._pool, self._begin, job, draft, inputs)
                    )
                    await self._sleep(self._pause)
                    continue
                took = await loop.run_in_executor(
                    self._pool, self._one, job, draft, rehearsals, inputs, advised
                )
            except _LiveDraftError:
                continue
            job.runs.append(took)
            await self._sleep(self._pause)
        job.state, job.played = "done", self._now()

    def _stopped(self, job: Job) -> bool:
        return self._stop.is_set() or job.cancelled or self._busy()

    def _begin(self, job: Job, draft: PracticeDraft, inputs: Inputs) -> starts.Beginning:
        """One beginning played on from every way to start, on the worker thread."""
        assert job.question is not None  # noqa: S101 - _play asks first
        rng = np.random.default_rng([job.seed, job.done, 1])
        found = starts.play(draft, job.question, inputs, rng, lambda: self._stopped(job))
        if found is None:
            raise _LiveDraftError
        return found

    def _one(
        self,
        job: Job,
        draft: PracticeDraft,
        rehearsals: Rehearsals,
        inputs: Inputs,
        advised: dict[tuple[str, ...], str],
    ) -> tuple[Took, ...]:
        """One run, on the worker thread."""
        store, payload, researched = inputs
        context = draft.context
        baselines = store.board(payload, context.scoring).baselines
        findings = tuple(researched.findings) if researched is not None else ()
        me = draft.me.platform_id

        def choose(engine: DraftEngine) -> str:
            board = tuple(pick.player.platform_id for pick in engine.picks)
            if (known := advised.get(board)) is not None:
                return known
            seed = hashlib.sha256(f"{context.draft_id}:{me}:{engine.version}".encode()).digest()
            rng = np.random.default_rng(int.from_bytes(seed[:8], "big"))
            advised[board] = first_advice(rehearsals, engine, me, baselines, findings, rng)
            return advised[board]

        mine = draft.rehearse(ROUNDS, choose, lambda: self._stopped(job))
        if mine is None:
            raise _LiveDraftError
        return tuple(
            Took(
                pick_no=pick.pick_no,
                round=pick.round,
                player_id=pick.player.platform_id.split(":", 1)[-1],
                name=pick.player.name,
                position=None if pick.player.position is None else pick.player.position.value,
                nfl_team=pick.player.nfl_team,
            )
            for pick in mine
        )


class Room(Protocol):
    """What the advice is asked with: a draft's pick model and its room's list."""

    @property
    def predictor(self) -> LivePredictor: ...

    @property
    def room_list(self) -> Mapping[str, float] | None: ...


def first_advice(
    rehearsals: Room,
    engine: DraftEngine,
    me: str,
    baselines: Sequence[Baseline],
    findings: Sequence[Finding],
    rng: np.random.Generator,
) -> str:
    """Whom the advice names first for team ``me``, on the clock in ``engine``."""
    report = rehearsals.predictor.predict(
        engine, me, rng=rng, priors={}, room_list=rehearsals.room_list
    )
    options = advise_draft(engine, me, baselines, findings, report).advice.options
    if not options:
        raise PracticeError("There is no advice for this league's draft yet.")
    return options[0].player_id.split(":", 1)[-1]


def _lowest_priority() -> None:
    try:
        os.nice(19)
    except (AttributeError, OSError):  # pragma: no cover - a system without niceness
        log.info("first rounds: the thread keeps the usual priority")


__all__ = [
    "MAX_WAITING",
    "ROUNDS",
    "RUNS",
    "SOON",
    "FirstRounds",
    "FirstRoundsFullError",
    "Job",
    "Took",
    "first_advice",
]
