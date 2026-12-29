"""Whether a new models folder gives worse advice than the live one: the same made-up
drafts, played once with each (docs/DEPLOY.md, "New models without a deploy").

    ontheclock admin models replay FOLDER [--against FOLDER]

``ontheclock admin models promote`` and ``push`` run it before anything is sent. In
December 2026 a new folder led with kickers early and lost season points for five days
before a rehearsal showed it. The table check (:mod:`ontheclock.prediction.tablecheck`)
knows that one fault; this looks at what the advice does, whatever the cause.

Each draft: our seat takes what the server would put first (today's advice in the
whole-draft planner's order), the others go by the season's projected average picks with
some noise and roster sense, never by a models folder. The finished team is worth what
the planner's simulated season gives it, on the same draws for both folders. So a
difference comes from the folders alone. No draft of a real person is used.
"""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

import numpy as np

from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.domain.enums import Position
from ontheclock.engine import DraftEngine
from ontheclock.prediction.live import RebuildMemo, load_book
from ontheclock.recommend.live import advise_draft
from ontheclock.sanity.leagues import League, manager_id
from ontheclock.sanity.simulate import Board, pick_made
from ontheclock.sessions.advice import ProjectionsUsed, ServedAdvice
from ontheclock.sessions.planning import PlanRequest, make_plan
from ontheclock.sessions.predictions import ModelStore, PlanningBasis
from ontheclock.valuation.value import Baseline
from ontheclock.workers import run_jobs

ROOMS = (
    League(teams=12, scoring="ppr", bench=7),
    League(teams=12, scoring="half", bench=7),
    League(teams=14, scoring="std", bench=8),
    League(teams=14, scoring="ppr", lineup="sf", bench=7),
    League(teams=10, scoring="half", lineup="sf", bench=7),
    League(teams=16, scoring="half", lineup="sf", bench=9),
)
"""One league per pick list and lineup, the deep ones too: a thin table runs out there
first."""
DRAFTS_EACH = 2
SEED = 4700
RUNS = 600
"""Simulated drafts behind the pick odds (the server takes 3,000; the planner's own
number is the server's)."""

EARLY = 10
"""A kicker or defense that leads in this round or before is odd."""
MORE_ODD = 2
"""Drafts with one more than the live folder has: stop."""
WORSE_BY = 10.0
"""Season points a draft: a smaller loss never stops a folder."""
SURE = 2.0
"""Standard errors the loss must be past zero to stop a folder."""

MAX_WORKERS = 4
MINUTES = 10.0
"""No draft starts after this (the PC's task is ended after 20)."""
DRAFT_MINUTES = 6.0
SEASON_DRAWS = 150
SPREAD = 0.10
MOOD = 0.12
_LATE = (Position.K, Position.DEF)


class ReplayError(RuntimeError):
    """The drafts could not be played, so nothing is known about the folder."""


@dataclass(frozen=True)
class Played:
    """What one draft came to with one folder."""

    points: float
    """Simulated season points of the finished team."""
    odd: str | None
    """The first kicker or defense that led in round :data:`EARLY` or before."""


@dataclass(frozen=True)
class Verdict:
    stop: tuple[str, ...]
    """Why the folder should not go live. Empty: nothing against it."""
    summary: str


def _error(values: Sequence[float]) -> float:
    return float(np.std(values, ddof=1) / np.sqrt(len(values))) if len(values) > 1 else 0.0


def judge(new: Sequence[Played], live: Sequence[Played] | None) -> Verdict:
    """``new`` and ``live``: the same drafts in the same order. ``live`` is ``None``
    when the live folder is not on this computer: then only early kickers count."""
    odd = [one.odd for one in new if one.odd]
    before = 0 if live is None else sum(one.odd is not None for one in live)
    stop = []
    if len(odd) >= before + MORE_ODD:
        stop.append(
            f"a kicker or defense leads by round {EARLY} in {len(odd)} of {len(new)} drafts, "
            f"{before} with the live models (first: {odd[0]})"
        )
    said = f"{len(new)} replayed drafts"
    if live is None:
        return Verdict(
            tuple(stop),
            f"{said}, early kickers or defenses in {len(odd)}; not "
            "compared: the live models are in no models-* folder here",
        )
    change = [one.points - other.points for one, other in zip(new, live, strict=True)]
    mean, error = float(np.mean(change)), _error(change)
    text = f"{mean:+.0f} season points a draft, give or take {2 * error:.0f}"
    if mean <= -WORSE_BY and mean + SURE * error < 0:
        stop.append(f"the advice is worse than the live models': {text}")
    warning = "WARNING, maybe worse: " if not stop and mean + error < 0 else ""
    return Verdict(
        tuple(stop),
        f"{warning}{said} against the live models: {text}; early kickers or defenses in "
        f"{len(odd)}, {before} live",
    )


# ------------------------------------------------------------------------- one draft


class _Room:
    """The other teams: projected average picks, each team with its own mood, no more
    players at a position than people take, kickers and defenses at the end. Two teams
    take the list's next name as it comes, as an absent manager's team does."""

    def __init__(self, board: Board, league: League, seed: int, seat: int) -> None:
        self.rng = np.random.default_rng(seed)
        self.players, self.league = board.players, league
        self.adp = {entry.player_id: entry.adp for entry in board.adp_table(league).entries}
        self.pool = list(self.adp)[:420]
        noisy = sorted(self.pool, key=lambda i: self.adp[i] * (1 + SPREAD * self.rng.normal()))
        self.rank = {player: n + 1 for n, player in enumerate(noisy)}
        teams = league.teams
        self.absent = {(seed * 3) % teams + 1, (seed * 7 + 2) % teams + 1} - {seat}
        two = league.lineup != "1qb"
        self.most = {
            Position.QB: 3 if two else 2,
            Position.RB: 7,
            Position.WR: 7,
            Position.TE: 2,
            Position.K: 1,
            Position.DEF: 1,
        }

    def pick(self, seat: int, mine: Sequence[str], gone: set[str]) -> str:
        have = [self.players[i].position for i in mine]
        left = self.league.rounds - len(mine)
        missing = [p for p in _LATE if p not in have]
        free = [i for i in self.pool if i not in gone]
        if missing and left <= len(missing):
            for player in free:
                if self.players[player].position is missing[0]:
                    return player
        absent = seat in self.absent
        fits = []
        for player in free:
            position = self.players[player].position
            if position is None or have.count(position) >= self.most.get(position, 0):
                continue
            if position not in _LATE or absent or left <= 4:
                fits.append(player)
        if not fits:
            return free[0]
        if absent:
            return min(fits, key=lambda i: self.rank[i])

        def wanted(player: str) -> float:
            position = self.players[player].position
            place = 0.6 * self.adp[player] + 0.4 * self.rank[player]
            place *= 1 + MOOD * self.rng.normal()
            if position in (Position.QB, Position.TE) and position in have:
                place *= 1.5 if self.league.lineup == "1qb" else 1.0
            if position in (Position.RB, Position.WR) and len(have) >= 4:
                place *= 0.85 if have.count(position) < 2 else 1.0
            return float(place)

        return min(fits[:60], key=wanted)


def _season_points(
    league: League, baselines: Sequence[Baseline], mine: Sequence[str], gone: set[str]
) -> float:
    """What the planner's simulated season gives the finished team, with the best of
    those left as free agents."""
    from ontheclock.recommend import planner  # numba

    number = {position: n for n, position in enumerate(planner.POSITIONS)}
    known = {b.player_id.removeprefix("sleeper:"): b for b in baselines if b.position in number}
    team = [known[i] for i in mine if i in known]
    free = sorted((b for i, b in known.items() if i not in gone), key=lambda b: -b.points)
    wire: list[Baseline] = []
    offered = np.full((len(number), 14), -1, np.int64)
    for position, n in number.items():
        best = [b for b in free if b.position is position][: offered.shape[1]]
        offered[n, : len(best)] = np.arange(len(best)) + len(team) + len(wire)
        wire += best
    everyone = team + wire
    pos = np.array([number[b.position] for b in everyone if b.position], np.int64)
    pts = np.array([b.points for b in everyone], float)
    slots = np.array(planner.slot_masks(league.roster), np.int64)
    need = np.array([sum((int(s) >> p) & 1 for s in slots) for p in range(len(number))], np.int64)
    rng = np.random.default_rng(SEED)
    draws = planner.DRAWS_PER_RUN * SEASON_DRAWS
    believed = planner._beliefs(pos, pts, draws, rng)
    compete = rng.random(draws) < planner.WIRE_SHARE
    agents = planner._free_agents(believed, offered, need)
    seat = np.arange(len(team))
    return float(
        np.mean(
            [
                planner._season(run, seat, len(team), pos, slots, believed, compete, agents)
                for run in range(SEASON_DRAWS)
            ]
        )
    )


def play(board: Board, league: League, seed: int, store: ModelStore) -> Played:
    """One whole draft with the models in ``store``."""
    baselines = board.baselines(league)
    seat = 1 + (seed * 5) % league.teams
    context = league.context(f"replay-{seed}")
    engine = DraftEngine(context, player_pool=board.players.values())
    predictor = store.predictor_for(context)
    room = _Room(board, league, seed, seat)
    teams: dict[int, list[str]] = {n: [] for n in range(1, league.teams + 1)}
    gone: set[str] = set()
    used = ProjectionsUsed(
        season=board.season,
        source=None,
        as_of=None,
        players=len(baselines),
        rules_not_applied={},
        standard_stats_unpaid=(),
    )
    odd = None
    while (clock := engine.on_the_clock()) is not None:
        slot, me = clock.slot, clock.manager_id
        if me == manager_id(seat):
            memo = RebuildMemo()
            rng = np.random.default_rng(seed * 1000 + clock.pick_no)
            report = predictor.predict(engine, me, rng=rng, memo=memo)
            advice = advise_draft(engine, me, baselines, report=report)
            plan = make_plan(
                PlanRequest(
                    engine=engine,
                    manager_id=me,
                    baselines=lambda: baselines,
                    findings=(),
                    report=report,
                    settings=None,
                    basis=PlanningBasis(
                        predictor_for=lambda _: predictor,
                        priors={},
                        presence={},
                        room_list=None,
                        memo=memo,
                        generation=0,
                    ),
                    served=ServedAdvice(advice=advice, projections=used),
                ),
                lambda: False,
            )
            first = plan.order[0][0] if plan.order else advice.advice.options[0].player_id
            chosen = first.removeprefix("sleeper:")
            if odd is None and clock.round <= EARLY and board.players[chosen].position in _LATE:
                odd = f"{board.players[chosen].name} in round {clock.round} of {league.name}"
        else:
            chosen = room.pick(slot, teams[slot], gone)
        gone.add(chosen)
        teams[slot].append(chosen)
        engine.apply(pick_made(context, clock, board.players[chosen]))
    return Played(_season_points(league, baselines, teams[seat], gone), odd)


# ------------------------------------------------------------------------ all of them


@cache
def _store(folder: Path) -> ModelStore:
    return ModelStore(folder, runs=RUNS)


@dataclass(frozen=True)
class _Job:
    league: League
    seed: int
    folders: tuple[Path, ...]


_board: Board | None = None


def _set_up(board: Board) -> None:
    global _board
    _board = board


def _play_job(job: _Job) -> tuple[Played, ...]:
    if _board is None:
        raise ReplayError("no projections in this process")
    return tuple(play(_board, job.league, job.seed, _store(folder)) for folder in job.folders)


def read_board(season: str) -> Board:
    """The season's projections and average picks, from Sleeper (one call, public)."""

    async def read() -> Board:
        async with SleeperClient() as client:
            return Board.from_rows(await client.get_season_projections(season))

    return asyncio.run(read())


def newest_season(folder: Path) -> str:
    seasons = {key.split("/", 1)[0] for key in load_book(folder).tables if "@" not in key}
    if not seasons:
        raise ReplayError("the folder has no average-pick tables")
    return max(seasons)


def compare(
    folder: Path,
    live: Path | None,
    *,
    board: Board | None = None,
    workers: int | None = None,
    seed: int = SEED,
    minutes: float = MINUTES,
    progress: Callable[[str], None] | None = None,
) -> Verdict:
    """Plays the drafts with ``folder`` and with ``live`` (``None``: not known) and
    judges. Raises :class:`ReplayError` when they can't be played."""
    from ontheclock.recommend import planner  # numba

    end = time.monotonic() + 60 * minutes
    folders = (folder,) if live is None else (folder, live)
    if workers is None:
        workers = min(MAX_WORKERS, max(1, (os.cpu_count() or 2) - 1))
    try:
        season = newest_season(folder)
        if board is None:
            board = read_board(season)
        planner.warm()  # compiled once, before the workers need it
        jobs = [
            _Job(replace(league, season=season), seed + n * len(ROOMS) + k, folders)
            for n in range(DRAFTS_EACH)
            for k, league in enumerate(ROOMS)
        ]
        results: list[tuple[Played, ...]] = []

        def take(result: tuple[Played, ...]) -> None:
            results.append(result)
            if progress is not None:
                progress(f"{len(results)} of {len(jobs)} drafts replayed")

        if not workers:
            _set_up(board)
        run_jobs(
            jobs,
            take,
            here=_play_job,
            workers=workers,
            initializer=_set_up,
            initargs=(board,),
            wait_s=60 * DRAFT_MINUTES,
            stuck=lambda: ReplayError("a draft took far too long"),
            out_of_time=lambda: time.monotonic() > end,
        )
    except ReplayError:
        raise
    except Exception as exc:  # a boundary: whatever stops the drafts, nothing is known
        raise ReplayError(f"{type(exc).__name__}: {exc}"[:200]) from exc
    if 2 * len(results) < len(jobs):
        raise ReplayError(f"only {len(results)} of {len(jobs)} drafts in {minutes:g} minutes")
    return judge([r[0] for r in results], None if live is None else [r[1] for r in results])
