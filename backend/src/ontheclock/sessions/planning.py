"""Running the whole-draft planner (:mod:`ontheclock.recommend.planner`) beside the advice.

Today's advice is served as always. When it is for the pick **on the clock** in a snake
redraft, a plan is started for that exact board. Once it is in, the draft is notified,
and the advice asked for then is today's with the options in the planner's order
(``ordered_by``). Nothing ever waits for it, and whatever goes wrong with it, today's
advice stands. While a plan is being worked out the advice says so (``plan_pending``),
and the draft is notified when it ends, whether or not it made one, so that flag clears:

* one thread works out all plans, one at a time, at the priority of the rest of the
  server; while one is wanted, pick odds and advice for teams far from their turn wait
  (:attr:`Planning.busy`, :mod:`.urgency`). At most one plan per draft and team, and at
  most :data:`MAX_WAITING` at once, one of them for each account: the account's next
  draft waits its turn and is told to ask again when that one ends;
* no plan is started while the server's container is using more than
  :data:`MEMORY_CEILING` of its memory;
* a plan has ``seconds`` from the moment it is asked for. A late one ends by itself at
  its next check (between the room's picks and between options), and so does one whose
  board has moved on;
* why there is no plan is logged: late, an error, numba missing, no pick odds, or a
  draft the planner was not tested on (auction, keeper, dynasty, best ball, linear).

The compiler library (numba) is only imported on the planner's thread, so a server with
the planner off (``seconds`` 0) pays neither its memory nor its start-up time.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from ontheclock.domain.enums import DraftType, LeagueKind, Position
from ontheclock.domain.models import DraftContext
from ontheclock.engine import DraftEngine
from ontheclock.prediction.live import AvailabilityReport
from ontheclock.prediction.simulate import SimulationStopped
from ontheclock.recommend.limits import has_a_use, room_left
from ontheclock.recommend.live import advise_draft, open_levels
from ontheclock.recommend.picks import AdviceSettings, LaterPlayer, LaterTurn, NextPicks, Option
from ontheclock.recommend.taken import found_by_name, gone_keys
from ontheclock.valuation.findings import Finding
from ontheclock.valuation.value import Adjusted, Baseline, adjust

if TYPE_CHECKING:
    from ontheclock.recommend.planner import PlanInputs, Ranking
    from ontheclock.sessions.advice import ServedAdvice
    from ontheclock.sessions.hub import DraftSession
    from ontheclock.sessions.predictions import PlanningBasis

log = logging.getLogger(__name__)

MAX_WAITING = 5
"""Plans running or waiting for the planner's thread (one runs, four wait); past that a
pick gets none. With 2, a third final answer wanted at once was turned away (load test of
25 December 2026: 16 to 21 of 46 turns at 100 drafts on one CPU)."""
MEMORY_CEILING = 0.85
"""The share of the container's memory in use above which no plan is started."""
CGROUP = Path("/sys/fs/cgroup")
MAX_KEPT = 200


def _memory_use(root: Path) -> tuple[int, int] | None:
    """(bytes in use with file pages the system can take back left out, the limit in
    bytes) of this container; ``None`` where there is no limit or it can't be read."""
    for folder, limit_file, used_file, stat_key in (
        ("", "memory.max", "memory.current", "inactive_file"),  # cgroup v2
        ("memory", "memory.limit_in_bytes", "memory.usage_in_bytes", "total_inactive_file"),
    ):
        try:
            limit = int((root / folder / limit_file).read_text())  # "max": no limit
            used = int((root / folder / used_file).read_text())
            stats = (root / folder / "memory.stat").read_text().split()
            used -= int(dict(zip(stats[::2], stats[1::2], strict=False)).get(stat_key, 0))
        except (OSError, ValueError):
            continue
        if 0 < limit < 1 << 50:  # v1 says "no limit" with a huge number
            return used, limit
    return None


def memory_share(root: Path = CGROUP) -> float | None:
    """How much of its memory limit this container is using, file pages the system can
    take back not counted; ``None`` where there is no limit or it can't be read."""
    use = _memory_use(root)
    return None if use is None else use[0] / use[1]


def memory_mb(root: Path = CGROUP) -> dict[str, int]:
    """The container's memory limit and the most it has used since it started, in whole
    MB, as ``memoryLimitMb`` and ``memoryPeakMb`` (for ``/healthz``), and what is in use
    now (``memoryUsedMb``, file pages the system can take back left out). The peak is the
    system's own and counts file pages too, so it can show the limit with nothing near a
    kill; the used number is the one to read. Each is left out where it is not known: no
    limit, or no file for it. cgroup v2 first, then v1."""
    shown: dict[str, int] = {}
    for folder, limit_file, peak_file in (
        ("", "memory.max", "memory.peak"),  # cgroup v2
        ("memory", "memory.limit_in_bytes", "memory.max_usage_in_bytes"),
    ):
        try:
            limit = int((root / folder / limit_file).read_text())  # "max": no limit
        except (OSError, ValueError):
            limit = 0
        if 0 < limit < 1 << 50:  # v1 says "no limit" with a huge number
            shown["memoryLimitMb"] = limit >> 20
        with contextlib.suppress(OSError, ValueError):
            shown["memoryPeakMb"] = int((root / folder / peak_file).read_text()) >> 20
        if shown:
            break
    use = _memory_use(root)
    if use is not None:
        shown["memoryUsedMb"] = max(0, use[0]) >> 20
    return shown


def not_planned(context: DraftContext) -> str | None:
    """Why this kind of draft gets no plan, or ``None``: only snake redrafts were
    tested. A mock draft (no league behind it) is one unless it is dynasty or has
    keepers."""
    if context.settings.draft_type is DraftType.AUCTION:
        return "an auction"
    if context.settings.draft_type is not DraftType.SNAKE:
        return f"a {context.settings.draft_type.value} draft"
    if context.dynasty_kind is not None:
        return "a dynasty draft"
    if context.league_kind not in (LeagueKind.REDRAFT, LeagueKind.MOCK):
        return f"a {context.league_kind.value} draft"
    if context.keepers:
        return "a keeper draft"
    if context.best_ball:
        return "a best ball draft"
    return None


@dataclass(frozen=True)
class Plan:
    """The planner's order for one board."""

    order: tuple[tuple[str, float], ...]
    """(player key, season points behind the pick), the pick first."""
    extras: dict[str, Option]
    """Options of the planner's that today's advice doesn't list."""
    next_picks: tuple[NextPicks, ...] = ()
    """For the pick and each option level with it: whom we would probably get next."""


def reordered(served: ServedAdvice, plan: Plan) -> ServedAdvice:
    """``served`` with the planner's options first, by its score, and the rest in
    today's order. ``score`` and ``behind_best`` agree with the order shown (on today's
    scale: the pick keeps today's best score); every other field stays."""
    advice = served.advice.advice
    by_id = {**plan.extras, **{option.player_id: option for option in advice.options}}
    planned = [(by_id[key], behind) for key, behind in plan.order if key in by_id]
    if not planned or not advice.options:
        return served
    anchor = advice.options[0].score
    options = [
        option.model_copy(update={"score": anchor - behind, "behind_best": behind})
        for option, behind in planned
    ]
    first = {option.player_id for option in options}
    lowest = options[-1].score
    for option in advice.options:
        if option.player_id in first:
            continue
        lowest = min(lowest, option.score)
        options.append(option.model_copy(update={"score": lowest, "behind_best": None}))
    ranked = advice.model_copy(
        update={
            "options": tuple(options),
            "ordered_by": "planner",
            "next_picks": tuple(one for one in plan.next_picks if one.player_id in first),
        }
    )
    return served.model_copy(update={"advice": served.advice.model_copy(update={"advice": ranked})})


@dataclass(frozen=True)
class PlanRequest:
    """What one plan is worked out from. The engine is a copy, the planner's alone."""

    engine: DraftEngine
    manager_id: str
    baselines: Callable[[], Sequence[Baseline]]
    """The players' baselines in the league's scoring (worked out on the planner's
    thread)."""
    findings: tuple[Finding, ...]
    report: AvailabilityReport
    settings: AdviceSettings | None
    basis: PlanningBasis
    served: ServedAdvice


def _next_picks(
    inputs: PlanInputs,
    ranking: Ranking,
    order: Sequence[tuple[str, float]],
    known: Mapping[str, Adjusted],
) -> tuple[NextPicks, ...]:
    """The next turns after the pick and after each option level with it."""
    from ontheclock.recommend import planner

    index = {key: n for n, key in enumerate(inputs.board_ids)}

    def player(n: int, times: int) -> LaterPlayer:
        key = inputs.board_ids[n]
        his = known[key].baseline
        return LaterPlayer(player_id=key, name=his.name, nfl_team=his.nfl_team, times=times)

    out: list[NextPicks] = []
    for key, behind in order:
        if behind > planner.NEAR:
            continue
        turns = tuple(
            LaterTurn(
                pick_no=turn.pick_no,
                runs=turn.runs,
                position=turn.position,
                times=turn.times,
                players=tuple(player(n, times) for n, times in turn.players),
            )
            for turn in planner.next_turns(inputs, ranking, index[key])
        )
        if turns:
            out.append(NextPicks(player_id=key, turns=turns))
    return tuple(out)


def board_inputs(
    engine: DraftEngine,
    manager_id: str,
    baselines: Sequence[Baseline],
    findings: Sequence[Finding],
    report: AvailabilityReport | None,
) -> tuple[PlanInputs, dict[str, Adjusted]]:
    """What the planner plays ``manager_id``'s next pick from, the simulated room apart,
    and the players still there by key."""
    from ontheclock.recommend import planner

    context = engine.context
    everyone, _ = adjust(baselines, findings, None)
    taken_keys = gone_keys(engine, everyone)
    snapshot = engine.snapshot()
    me = next(team for team in snapshot.teams if team.manager_id == manager_id)
    by_name = found_by_name(engine, snapshot.teams, everyone)
    available = {key: one for key, one in everyone.items() if key not in taken_keys}
    # Not the advice's own levels: those are lowered by what will still be there at the
    # next pick, which the planner plays out itself (and was tested without).
    levels = open_levels(context.roster, snapshot.teams, available.values())
    mine: dict[str, tuple[Position | None, float]] = {}
    for entry in me.entries:
        player = entry.player
        known = everyone.get(player.player_key) or by_name.get(player.player_key)
        if known is not None:
            position, points = known.baseline.position or player.position, known.points
        else:
            position = player.position
            points = levels.of(position)
        mine[player.player_key] = (position, points)
    inputs = planner.make_inputs(
        roster=context.roster,
        available=[(key, one.baseline.position, one.points) for key, one in available.items()],
        mine=list(mine.values()),
        picks=[p.pick_no for p in engine.remaining_picks() if p.manager_id == manager_id],
        room=room_left(snapshot.teams, me, context.roster.position_limits, report),
        waiver=levels.waiver,
    )
    return inputs, available


def make_plan(request: PlanRequest, stop: Callable[[], bool]) -> Plan:
    """On the planner's thread. Raises :class:`~ontheclock.recommend.planner.PlanStopped`
    or :class:`SimulationStopped` once ``stop`` says so."""
    from ontheclock.recommend import planner  # numba: only where a plan is made

    engine, manager_id = request.engine, request.manager_id
    context = engine.context
    if stop():
        raise planner.PlanStopped
    baselines = request.baselines()
    inputs, available = board_inputs(
        engine, manager_id, baselines, request.findings, request.report
    )
    basis = request.basis
    predictor = basis.predictor_for(context)
    digest = hashlib.sha256(
        f"plan:{context.draft_id}:{manager_id}:{engine.version}".encode()
    ).digest()
    rng = np.random.default_rng(int.from_bytes(digest[:8], "big"))
    player_ids, taken = predictor.room_to_the_end(
        engine,
        manager_id,
        runs=planner.RUNS,
        rng=rng,
        priors=basis.priors,
        presence=basis.presence,
        room_list=basis.room_list,
        memo=basis.memo,
        stop=stop,
    )
    ranking = planner.rank(
        inputs, planner.taken_on_board(inputs, player_ids, taken), rng, stop=stop
    )
    order: list[tuple[str, float]] = []
    for n in np.argsort(-ranking.scores, kind="stable"):
        score = float(ranking.scores[n])
        if score <= -1e8:
            continue
        key = inputs.board_ids[int(ranking.options[n])]
        if not has_a_use(available[key].baseline.position, context.roster.slots):
            continue
        behind = 0.0 if not order else max(0.0, ranking.best_played - score)
        order.append((key, behind))
    listed = {option.player_id for option in request.served.advice.advice.options}
    missing = {key for key, _ in order} - listed
    extras: dict[str, Option] = {}
    if missing:
        again = advise_draft(
            engine,
            manager_id,
            baselines,
            request.findings,
            request.report,
            settings=request.settings,
            also=missing,
        )
        extras = {o.player_id: o for o in again.advice.options if o.player_id in missing}
    return Plan(tuple(order), extras, _next_picks(inputs, ranking, order, available))


@dataclass(eq=False)
class _State:
    """The plan of one draft and team for one board."""

    session: DraftSession
    key: tuple[object, ...]
    version: int
    stop: threading.Event = field(default_factory=threading.Event)
    plan: Plan | None = None
    applied: tuple[ServedAdvice, ServedAdvice] | None = None
    """(today's advice, the same reordered), so that it is made once."""
    running: bool = False
    """The plan is being worked out: from its start until it ends, however it ends."""
    marked: tuple[ServedAdvice, ServedAdvice] | None = None
    """(today's advice, the same marked ``plan_pending``), so that it is made once."""
    limit: asyncio.TimerHandle | None = None
    """Ends ``running`` at the time limit, also for a plan still waiting for the thread."""
    client: str | None = None


@dataclass(frozen=True)
class _Parked:
    """A board whose account already has a plan running or waiting."""

    client: str
    session: DraftSession
    served: ServedAdvice
    marked: ServedAdvice


class Planning:
    """The planner for every draft (see the module docstring). Used from the event loop."""

    def __init__(self, seconds: float, *, clock: Callable[[], float] = time.monotonic) -> None:
        """``seconds``: how long a plan may take; 0 turns the planner off."""
        if not seconds >= 0:  # (also refuses NaN)
            raise ValueError("planner seconds must not be negative")
        self.seconds = seconds
        self._clock = clock
        self._states: OrderedDict[tuple[object, ...], _State] = OrderedDict()
        self._waiting: set[asyncio.Future[Plan]] = set()
        self._owners: dict[asyncio.Future[Plan], _State] = {}
        self._parked: OrderedDict[tuple[object, ...], _Parked] = OrderedDict()
        self._closed = False
        self._ended: list[Callable[[], None]] = []
        self._broken: str | None = None
        """Why no plan can be made on this server (numba missing)."""
        self._pool: ThreadPoolExecutor | None = None
        if seconds > 0:
            # At the priority of the rest of the server: somebody on the clock waits for it.
            self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="planner")
            self.ready: Future[None] | None = self._pool.submit(self._warm)
        else:
            self.ready = None
        self.plans = 0
        """How many were started (for tests and logs)."""
        self.finished = self.late = self.failed = self.dropped = 0
        """How every started plan ended, since the server started: a plan in time, one
        over its limit, one that raised, one whose board moved on (or that was cancelled
        at shutdown). Each started plan ends in exactly one of them."""
        self.skipped_busy = self.skipped_memory = 0
        """Boards that got no plan because too many waited, or memory was high."""
        self.last_seconds: float | None = None
        self.slowest_seconds: float | None = None
        """Time of the latest and the slowest plan that finished in time."""

    def _warm(self) -> None:
        """Load the compiled planner before any draft needs it."""
        started = time.monotonic()
        try:
            from ontheclock.recommend import planner

            cached = planner.warm()
        except Exception as exc:  # ImportError, or the compiler's own
            self._broken = f"the planner can't run here ({type(exc).__name__}: {exc})"
            log.warning("no whole-draft plans: %s", self._broken)
            return
        log.info(
            "whole-draft planner ready in %.2f s (%s)",
            time.monotonic() - started,
            "compiled code from the cache" if cached else "compiled now",
        )

    def health(self) -> dict[str, str | int]:
        """What ``/healthz`` shows (docs/MONITORING.md): counts and times only, nothing
        about a draft, a league or a person; the text of ``_broken`` can hold a path, so
        only the state says it."""
        if self._pool is None:
            state = "off"
        elif self._broken is not None:
            state = "broken"
        elif self.ready is None or not self.ready.done():
            state = "loading"
        else:
            state = "ok"

        def seconds(value: float | None) -> str:
            return "" if value is None else f"{value:.2f}"

        return {
            "planner": state,
            "plannerStarted": self.plans,
            "plannerFinished": self.finished,
            "plannerLate": self.late,
            "plannerFailed": self.failed,
            "plannerDropped": self.dropped,
            "plannerSkippedBusy": self.skipped_busy,
            "plannerSkippedMemory": self.skipped_memory,
            "plannerLastSeconds": seconds(self.last_seconds),
            "plannerSlowestSeconds": seconds(self.slowest_seconds),
        }

    @property
    def pending(self) -> int:
        return len(self._waiting)

    @property
    def busy(self) -> bool:
        """Whether a final answer is being worked out or waits for the planner's thread."""
        return bool(self._waiting) and not self._closed

    def on_end(self, call: Callable[[], None]) -> None:
        """``call`` (on the event loop) whenever a plan ends, however it ends, and at
        shutdown."""
        self._ended.append(call)

    def _tell_ended(self) -> None:
        for call in self._ended:
            call()

    def _forget(self, key: tuple[object, ...]) -> None:
        state = self._states.pop(key, None)
        if state is not None:
            state.stop.set()

    def apply(
        self,
        session: DraftSession,
        manager_id: str,
        served: ServedAdvice,
        *,
        stamp: object,
        basis: Callable[[], PlanningBasis | None],
        request: Callable[[PlanningBasis, AvailabilityReport], PlanRequest],
        report: AvailabilityReport | None,
        words: object = (),
        client: str | None = None,
    ) -> ServedAdvice:
        """``served`` (today's advice for the board as it is) in the planner's order if
        the plan for this board is in; else ``served`` itself, with a plan started for
        it if it is for the pick on the clock. Never waits and never raises."""
        if self._pool is None or self._closed:
            return served
        key = (session.draft_id, manager_id, words)  # a plan per account's marks
        try:
            return self._applied(
                key,
                session,
                served,
                stamp=stamp,
                basis=basis,
                request=request,
                report=report,
                client=client,
            )
        except Exception:
            log.exception("no plan for draft %s", session.draft_id)
            return served

    def _applied(
        self,
        key: tuple[object, ...],
        session: DraftSession,
        served: ServedAdvice,
        *,
        stamp: object,
        basis: Callable[[], PlanningBasis | None],
        request: Callable[[PlanningBasis, AvailabilityReport], PlanRequest],
        report: AvailabilityReport | None,
        client: str | None,
    ) -> ServedAdvice:
        advice = served.advice
        version = session.engine.version
        if not advice.on_the_clock or advice.engine_version != version:
            self._parked.pop(key, None)
            held = self._states.get(key)
            if held is not None and held.version != version:
                self._forget(key)
            return served
        why = self._broken or not_planned(session.engine.context)
        known = None
        if why is None:
            known = basis() if report is not None else None
            if known is None or report is None or not advice.advice.options:
                why = "no pick odds"
        board = (id(session), version, stamp, None if known is None else known.generation, why)
        state = self._states.get(key)
        if state is None or state.session is not session or state.key != board:
            self._forget(key)
            if why is None and client is not None and self._planning_for(client):
                return self._park(key, client, session, served)
            self._parked.pop(key, None)
            state = _State(session, board, version, client=client)
            self._states[key] = state
            while len(self._states) > MAX_KEPT:
                self._states.popitem(last=False)[1].stop.set()
            if why is None and len(self._waiting) >= MAX_WAITING:
                why = "too many plans waiting"
                self.skipped_busy += 1
            if why is None and (memory_share() or 0.0) > MEMORY_CEILING:
                why = "the server's memory is high"
                self.skipped_memory += 1
            if why is not None:
                log.info("no plan for draft %s, version %d: %s", key[0], version, why)
                return served
            assert known is not None  # noqa: S101 - why is None
            assert report is not None  # noqa: S101
            try:
                work = request(known, report)
            except Exception:
                # Asked for but never made: started and failed, so it shows in /healthz.
                self.plans += 1
                self.failed += 1
                raise
            self._start(state, work)
            return self._marked(state, served)
        self._states.move_to_end(key)
        if state.plan is None:
            return self._marked(state, served)
        if state.applied is None or state.applied[0] is not served:
            state.applied = (served, reordered(served, state.plan))
        return state.applied[1]

    def _planning_for(self, client: str) -> bool:
        """Whether a plan of this account is running or waiting for a board that stands."""
        return any(
            state.client == client
            and not state.stop.is_set()
            and state.session.engine.version == state.version
            for state in self._owners.values()
        )

    def _park(
        self, key: tuple[object, ...], client: str, session: DraftSession, served: ServedAdvice
    ) -> ServedAdvice:
        """``served``, marked as waiting for its plan; the draft is told to ask again when
        the account's plan ends."""
        parked = self._parked.get(key)
        if parked is None or parked.served is not served or parked.session is not session:
            marked = served.model_copy(update={"plan_pending": True})
            parked = self._parked[key] = _Parked(client, session, served, marked)
            while len(self._parked) > MAX_KEPT:
                self._parked.popitem(last=False)
        return parked.marked

    def _next_of(self, client: str) -> None:
        for key, parked in list(self._parked.items()):
            if parked.client == client:
                del self._parked[key]
                parked.session.notify()

    @staticmethod
    def _marked(state: _State, served: ServedAdvice) -> ServedAdvice:
        """``served``, saying so while a plan for its board is being worked out."""
        if not state.running:
            return served
        if state.marked is None or state.marked[0] is not served:
            state.marked = (served, served.model_copy(update={"plan_pending": True}))
        return state.marked[1]

    def _start(self, state: _State, request: PlanRequest) -> None:
        assert self._pool is not None  # noqa: S101 - apply() checked
        asked = self._clock()
        deadline = asked + self.seconds
        engine = state.session.engine

        def stop() -> bool:
            return (
                state.stop.is_set() or self._clock() > deadline or engine.version != state.version
            )

        self.plans += 1
        state.running = True
        # All plans share one thread, so this one may wait behind another: the flag
        # still ends at the limit, since a result that late is thrown away.
        state.limit = asyncio.get_running_loop().call_later(self.seconds, self._expired, state)
        work = asyncio.wrap_future(self._pool.submit(make_plan, request, stop))
        self._waiting.add(work)
        self._owners[work] = state
        work.add_done_callback(lambda done: self._finished(state, done, asked))

    @staticmethod
    def _expired(state: _State) -> None:
        """The time limit passed with the plan still running: "checking" is over."""
        if state.running and not state.stop.is_set():
            state.running = False
            state.session.notify()

    def _finished(self, state: _State, done: asyncio.Future[Plan], asked: float) -> None:
        self._waiting.discard(done)
        self._owners.pop(done, None)
        if state.client is not None:
            self._next_of(state.client)
        self._tell_ended()
        if state.limit is not None:
            state.limit.cancel()
        told = not state.running  # the limit already said "checking" is over
        state.running = False
        draft_id = state.session.draft_id
        if done.cancelled():
            self.dropped += 1
            return
        error = done.exception()
        took = self._clock() - asked
        if state.stop.is_set() or state.session.engine.version != state.version:
            self.dropped += 1
            log.info("plan for draft %s dropped: the board moved on", draft_id)
            return
        stopped = error is not None and (
            isinstance(error, (SimulationStopped, CancelledError))
            or type(error).__name__ == "PlanStopped"
        )
        if stopped or (error is None and took > self.seconds):
            self.late += 1
            log.warning(
                "no plan for draft %s, version %d: over the time limit (%.2f s)",
                draft_id,
                state.version,
                took,
            )
            if not told:
                state.session.notify()  # "checking" is over: whoever watches asks again
            return
        if error is not None:
            self.failed += 1
            log.warning(
                "no plan for draft %s, version %d: it failed (%s)",
                draft_id,
                state.version,
                type(error).__name__,
                exc_info=error,
            )
            if not told:
                state.session.notify()
            return
        state.plan = done.result()
        self.finished += 1
        self.last_seconds = took
        self.slowest_seconds = (
            took if self.slowest_seconds is None else max(self.slowest_seconds, took)
        )
        log.info("plan for draft %s, version %d: %.2f s", draft_id, state.version, took)
        state.session.notify()  # whoever is watching asks again and gets it

    async def close(self) -> None:
        self._closed = True
        for state in self._states.values():
            state.stop.set()
            if state.limit is not None:
                state.limit.cancel()
        self._states.clear()
        self._parked.clear()
        self._tell_ended()  # no longer busy
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
