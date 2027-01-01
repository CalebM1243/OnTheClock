"""Play every path of the four-pick draft once.

It uses the parts the live practice draft uses (the computer seats, the pick odds, the
advice, the planner and the draft report), but holds its drafts itself: none is in a
registry, so none counts as a draft under way, takes a practice place or an advice
place. Nothing here asks who is looking: no expert-rank mix and no live news.

Every path is played from an empty board with the same seed and draft id, so the same
picks give the same room and the same odds.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import threading
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

import numpy as np

from ontheclock.domain.models import DraftContext, DraftPick, PlayerRef
from ontheclock.engine import DraftEngine
from ontheclock.practice.drafts import PracticeDraft, PracticeLimits
from ontheclock.practice.league import PracticeSettings, context_for, manager_id
from ontheclock.prediction.live import LivePredictor, RebuildMemo
from ontheclock.recommend.live import DraftAdvice, advise_draft
from ontheclock.recommend.picks import Option
from ontheclock.report.build import report_draft
from ontheclock.report.simulate import SimSettings
from ontheclock.sessions.advice import (
    AdviceService,
    Inputs,
    ProjectionsUsed,
    ServedAdvice,
    format_list,
)
from ontheclock.sessions.planning import PlanRequest, make_plan, not_planned, reordered
from ontheclock.sessions.predictions import PlanningBasis, PredictionService
from ontheclock.trydraft.pack import (
    CHOICES,
    TURNS,
    Board,
    Choice,
    Ending,
    Kept,
    Pack,
    Part,
    Passed,
    Result,
    Seen,
    paths,
)

log = logging.getLogger(__name__)

LEAGUE: Final = PracticeSettings(
    teams=12, lineup="1qb", scoring="ppr", bench=6, flex=1, kicker=True, slot=6
)
_MOST: Final = {"QB": 2, "TE": 2, "K": 0, "DEF": 0}
"""Of the positions the later rounds limit, how many the person may hold before the
last rounds (a kicker and a defense are taken in the last two)."""
_UNHURRIED: Final = PracticeLimits(cpu_seconds=600.0)
"""The computer seats must never be cut off: the same path has to give the same room."""


class BuildError(Exception):
    """A pack can't be made now; the message says why."""


class StalePartError(BuildError):
    """The part made before a restart no longer fits: the room drafts differently now
    (new code or new numbers). The part is to be dropped and the pack begun again."""


async def _keep_nothing(_part: Part) -> None:
    return None


async def _no_wait() -> None:
    return None


@dataclass(frozen=True)
class _Room:
    context: DraftContext
    predictor: LivePredictor
    inputs: Inputs
    room_list: dict[str, float] | None
    extra: tuple[PlayerRef, ...]
    seed: int


class PackBuilder:
    def __init__(
        self,
        predictions: PredictionService,
        advice: AdviceService,
        *,
        planner: bool = True,
        between: Callable[[], Awaitable[None]] = _no_wait,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        sim: SimSettings | None = None,
        turns: int = TURNS,
    ) -> None:
        """``between``: awaited before every board and ending (the keeper waits there
        for the server to be quiet, and rests). ``turns``: fewer than the live pack's
        makes a small one, for tests."""
        self._turns = turns
        self._predictions = predictions
        self._advice = advice
        self._planner = planner
        self._between = between
        self._clock = clock
        self._sim = sim
        self._stop = threading.Event()

    async def build(
        self,
        *,
        seed: int,
        models: str,
        part: Part | None = None,
        keep: Callable[[Part], Awaitable[None]] = _keep_nothing,
    ) -> Pack:
        """``part``: what an earlier build (before a restart) made with the same seed,
        models and season; its boards and endings are not made again. ``keep`` is
        awaited with the part so far after every new board and ending. A part whose
        room no longer drafts the same raises :class:`StalePartError`."""
        started = time.monotonic()
        room = await self._room(seed)
        fits = part is not None and (part.seed, part.models, part.season, part.turns) == (
            seed,
            models,
            room.context.season,
            self._turns,
        )
        so_far = part if fits and part is not None else None
        boards: dict[str, Board] = dict(so_far.boards) if so_far else {}
        endings: dict[str, Ending] = dict(so_far.endings) if so_far else {}
        kept: dict[str, tuple[str, ...]] = dict(so_far.picks) if so_far else {}
        before = so_far.worked_seconds if so_far else 0.0
        began = so_far.started if so_far else self._clock()

        async def done() -> None:
            await keep(
                Part(
                    turns=self._turns,
                    seed=seed,
                    models=models,
                    season=room.context.season,
                    started=began,
                    worked_seconds=round(before + time.monotonic() - started, 1),
                    boards=boards,
                    endings=endings,
                    picks=kept,
                )
            )

        self._stop.clear()
        worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="trydraft")
        try:
            for length in range(self._turns):
                for path in paths(length):
                    if path in boards:
                        continue
                    await self._between()
                    draft = await self._replay(room, boards, path)
                    boards[path] = await self._on(worker, self._board, room, draft)
                    await done()
            for path in paths(self._turns):
                if path in endings:
                    continue
                await self._between()
                draft = await self._replay(room, boards, path)
                picks = tuple(p.player.platform_id for p in draft.engine.picks)
                ending = await self._ending(worker, room, boards, path, draft)
                kept[path], endings[path] = picks, ending
                await done()
        finally:
            # Never wait here: a cancelled build would hold the event loop until the
            # running step ends.
            self._stop.set()
            worker.shutdown(wait=False, cancel_futures=True)
        used = room.inputs.payload
        digest = hashlib.sha256(
            f"{seed}|{sorted(boards.items())!r}|{sorted(endings.items())!r}".encode()
        ).hexdigest()
        return Pack(
            turns=self._turns,
            id=digest[:16],
            made=self._clock(),
            took_seconds=round(before + time.monotonic() - started, 1),
            season=room.context.season,
            numbers_season=used.season,
            numbers_date=None if used.fetched is None else used.fetched.date(),
            stands_in=used.season != room.context.season,
            models=models,
            boards=boards,
            endings=endings,
            kept=Kept(seed=seed, settings=LEAGUE, picks=kept),
        )

    async def _room(self, seed: int) -> _Room:
        season = self._advice.upcoming_season()
        draft_id = "practice-" + hashlib.sha256(f"trydraft:{seed}".encode()).hexdigest()[:32]
        context = context_for(LEAGUE, draft_id=draft_id, season=season, slot=LEAGUE.slot or 1)
        inputs = await self._advice.season_inputs(season)
        room_list = await self._predictions.room_places(context)
        return _Room(
            context=context,
            predictor=self._predictions.predictor(context),
            inputs=inputs,
            room_list=None if room_list is None else dict(room_list),
            extra=tuple(await self._advice.projected_players(season)),
            seed=seed,
        )

    async def _replay(self, room: _Room, boards: dict[str, Board], path: str) -> PracticeDraft:
        """A new draft from an empty board with the choices of ``path`` taken."""
        draft = PracticeDraft(
            draft_id=room.context.draft_id,
            context=room.context,
            me=room.context.manager(manager_id(LEAGUE.slot or 1)),
            owner=None,
            client="trydraft",
            predictor=room.predictor,
            priors={},
            room_list=room.room_list,
            notes=(),
            rng=np.random.default_rng(room.seed),
            limits=_UNHURRIED,
            monotonic=time.monotonic,
            extra=room.extra,
        )
        await draft.start()
        for turn, digit in enumerate(path):
            board = boards[path[:turn]]
            _same_room(board, draft)
            await draft.pick(board.choices[int(digit)].player_id)
        return draft

    @staticmethod
    async def _on[**P, R](
        worker: ThreadPoolExecutor, work: Callable[P, R], *args: P.args, **kwargs: P.kwargs
    ) -> R:
        return await asyncio.get_running_loop().run_in_executor(
            worker, lambda: work(*args, **kwargs)
        )

    def _board(self, room: _Room, draft: PracticeDraft) -> Board:
        engine = draft.engine.copy()
        me = draft.me.platform_id
        clock = engine.on_the_clock()
        if clock is None or clock.manager_id != me:
            raise BuildError("the draft is not at the person's turn")
        famous = self._famous(room, engine)
        advice = self._advise(room, engine, me, famous)
        options = advice.advice.options
        if len(options) < CHOICES:
            raise BuildError("the advice has too few players to choose from")
        top = list(options[: CHOICES - 1])
        named = next((o for o in options if o.player_id == famous), None)
        fourth = named if named is not None and named not in top else options[CHOICES - 1]
        mine = [p for p in engine.picks if p.manager.platform_id == me]
        last = mine[-1].pick_no if mine else 0
        return Board(
            pick_no=clock.pick_no,
            round=clock.round,
            round_pick=clock.round_pick,
            since=tuple(_seen(p) for p in engine.picks if p.pick_no > last),
            team=tuple(_seen(p) for p in mine),
            open_slots=advice.advice.open_slots,
            ordered_by=advice.advice.ordered_by,
            choices=tuple(_choice(o) for o in (*top, fourth)),
        )

    @staticmethod
    def _famous(room: _Room, engine: DraftEngine) -> str | None:
        """The key of the best player left by ADP: the name people reach for."""
        adp = format_list(engine.context, room.inputs.payload.rows)
        taken = engine.taken_player_keys()
        left = [(place, key) for key, place in adp.items() if key not in taken]
        return min(left)[1] if left else None

    def _advise(self, room: _Room, engine: DraftEngine, me: str, famous: str | None) -> DraftAdvice:
        """What the live panel would show, with the planner's order waited for."""
        store, payload, researched = room.inputs
        findings = tuple(researched.findings) if researched is not None else ()
        baselines = store.board(payload, engine.context.scoring).baselines
        version = engine.version
        seed = hashlib.sha256(f"{engine.context.draft_id}:{me}:{version}".encode()).digest()
        report = room.predictor.predict(
            engine,
            me,
            rng=np.random.default_rng(int.from_bytes(seed[:8], "big")),
            priors={},
            room_list=room.room_list,
        )
        also = {famous} if famous is not None else set()
        advice = advise_draft(engine, me, baselines, findings, report, also=also)
        if not self._planner or not_planned(engine.context) is not None:
            return advice
        served = ServedAdvice(
            advice=advice,
            projections=ProjectionsUsed.of(
                store.board(payload, engine.context.scoring), payload, engine.context.season
            ),
        )
        basis = PlanningBasis(self._predictions.predictor, {}, {}, room.room_list, RebuildMemo(), 0)
        plan = make_plan(
            PlanRequest(
                engine.copy(), me, lambda: baselines, findings, report, None, basis, served
            ),
            self._stop.is_set,
        )
        return reordered(served, plan).advice

    async def _ending(
        self,
        worker: ThreadPoolExecutor,
        room: _Room,
        boards: dict[str, Board],
        path: str,
        draft: PracticeDraft,
    ) -> Ending:
        me = draft.me.platform_id
        made = list(draft.engine.picks)
        mine = [p.pick_no for p in made if p.manager.platform_id == me]
        clock = draft.engine.on_the_clock()
        upto = clock.pick_no if clock is not None else len(made) + 1
        since = tuple(_seen(p) for p in made if p.pick_no > mine[-1])
        passed: list[Passed] = []
        for turn, digit in enumerate(path):
            end = mine[turn + 1] if turn + 1 < len(mine) else upto
            went = {p.player.platform_id: p.pick_no for p in made if mine[turn] < p.pick_no < end}
            passed += [
                Passed(
                    player_id=c.player_id,
                    name=c.name,
                    position=c.position,
                    nfl_team=c.nfl_team,
                    chance=c.stays,
                    taken_at=went.get(c.player_id),
                )
                for n, c in enumerate(boards[path[:turn]].choices)
                if n != int(digit)
            ]
        while not draft.complete:
            await draft.pick(await _by_adp(draft))
        result = await self._on(worker, self._result, room, draft, self._sim)
        return Ending(since=since, passed=tuple(passed), result=result)

    @staticmethod
    def _result(room: _Room, draft: PracticeDraft, sim: SimSettings | None = None) -> Result:
        store, payload, researched = room.inputs
        engine = draft.engine.copy()
        report = report_draft(
            engine,
            store.board(payload, engine.context.scoring).baselines,
            researched.findings if researched is not None else (),
            adp=format_list(engine.context, payload.rows),
            sim=sim,
        )
        me = draft.me.platform_id
        team = next(t for t in report.teams if t.manager_id == me)
        return Result(
            grade=team.grade,
            win_rate=round(team.win_rate, 3),
            playoffs=None if team.playoffs is None else round(team.playoffs, 3),
            rank=team.power_rank,
            strengths=team.strengths,
            weak_spots=team.weak_spots,
            team=tuple(_seen(p) for p in engine.picks if p.manager.platform_id == me),
        )


def _same_room(board: Board, draft: PracticeDraft) -> None:
    """Raise :class:`StalePartError` unless the draft stands where ``board`` was made:
    the same pick, the same team and the same picks by the other teams since. Always so
    within one build (the same picks give the same room); a board kept from before a
    restart can have been made by a room that drafted differently."""
    me = draft.me.platform_id
    made = draft.engine.picks
    mine = [p for p in made if p.manager.platform_id == me]
    last = mine[-1].pick_no if mine else 0
    clock = draft.engine.on_the_clock()
    same = (
        clock is not None
        and clock.pick_no == board.pick_no
        and tuple(_seen(p) for p in mine) == board.team
        and tuple(_seen(p) for p in made if p.pick_no > last) == board.since
    )
    if not same:
        raise StalePartError("the room no longer drafts as it did for the kept part")


async def _by_adp(draft: PracticeDraft) -> str:
    """The person's later rounds: the best player left by ADP that the roster has a use
    for."""
    counts = Counter(p.position for p in draft._view().mine)
    left = draft.context.settings.rounds - sum(counts.values())
    need = [p for p in ("K", "DEF") if not counts[p]]
    if left <= len(need):
        forced = await draft.available(position=need[0], limit=1)
        if forced:
            return forced[0].player_id
    for player in await draft.available(limit=300):
        position = player.position or ""
        if position not in _MOST or counts[position] < _MOST[position]:
            return player.player_id
    raise BuildError("no players are left to draft")


def _seen(pick: DraftPick) -> Seen:
    return Seen(
        pick_no=pick.pick_no,
        player_id=pick.player.platform_id.split(":", 1)[-1],
        name=pick.player.name,
        position=pick.player.position,
        nfl_team=pick.player.nfl_team,
    )


def _choice(option: Option) -> Choice:
    return Choice(
        player_id=option.player_id.split(":", 1)[-1],
        name=option.name,
        position=option.position,
        nfl_team=option.nfl_team,
        role=option.role,
        slot=option.slot,
        depth=option.depth,
        replaces=option.replaces,
        behind_best=None if option.behind_best is None else round(option.behind_best, 1),
        stays=None if option.stays is None else round(option.stays, 3),
        next_best=None if option.next_best is None else round(option.next_best, 1),
    )
