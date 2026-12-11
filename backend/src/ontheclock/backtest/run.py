"""Run a backtest: replay past drafts with each strategy in one seat and compare how the
teams really did.

For every draft used, a few seats are chosen (the same ones for every strategy), and
each strategy drafts the seat in its own replay of the draft. Every team of the replay
is scored on the season's actual points (:mod:`ontheclock.backtest.scoring`), which
gives the seat's points and its place in the league. Strategies are compared seat by
seat, so the draft, the seat and the league's other managers are the same on both
sides of every difference.

Nothing a strategy sees comes from after the draft: the ADP behind the stand-ins and
the ADP drafter is built from drafts of earlier weeks only (``AdpBook``), and the
projections are one payload the caller vouches for (see ``docs/BACKTEST.md`` for how
the 2025 one was checked). Research findings are never used: the models that write
them know how past seasons went.
"""

from __future__ import annotations

import hashlib
import time
from collections import Counter, defaultdict, deque
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import Future, ProcessPoolExecutor
from dataclasses import dataclass, field

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from ontheclock.adapters.sleeper.projections import SleeperStatRow, season_baselines
from ontheclock.backtest.replay import (
    Drafter,
    Ranking,
    context_for,
    left_out,
    ranking_from,
    replay,
)
from ontheclock.backtest.scoring import lineup_points, points_by_player, ranks
from ontheclock.backtest.strategies import AdpDrafter, AdviceDrafter
from ontheclock.domain.models import PlayerRef, ScoringSettings
from ontheclock.prediction.adp import AdpTable
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.live import LivePredictor, PredictionUnavailableError, check_predictable
from ontheclock.prediction.models import PickModel
from ontheclock.valuation.value import Baseline

ADVICE = "advice"
ADVICE_NO_ODDS = "advice-no-odds"
ADP = "adp"
ACTUAL = "actual"
STRATEGIES = (ADVICE, ADVICE_NO_ODDS, ADP, ACTUAL)

MAX_SEATS = 20
MAX_BOOTSTRAP = 20_000
MAX_WORKERS = 64
DRAFT_TIMEOUT_S = 1_800.0
"""Longer than any one draft's replays take (about a minute at most); past it the run
is stuck, not slow."""


class ReportModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


@dataclass(frozen=True)
class BacktestConfig:
    weeks: tuple[str, str] | None = None
    """First and last ISO week a draft may start in, e.g. ``("2025-W34", "2025-W36")``."""
    strategies: tuple[str, ...] = (ADVICE, ADVICE_NO_ODDS, ADP, ACTUAL)
    seats_per_draft: int = 2
    max_drafts: int | None = None
    include_mocks: bool = False
    runs: int = 500
    """Simulated drafts behind each availability prediction."""
    seed: int = 2025
    time_budget_s: float | None = None
    """Stop starting new drafts after this long (the report says so)."""
    bootstrap: int = 2_000

    def __post_init__(self) -> None:
        unknown = set(self.strategies) - set(STRATEGIES)
        if unknown or not self.strategies:
            raise ValueError(f"unknown strategies: {sorted(unknown)} (have {STRATEGIES})")
        if len(set(self.strategies)) != len(self.strategies):
            raise ValueError("a strategy is listed twice")
        if not 1 <= self.seats_per_draft <= MAX_SEATS:
            raise ValueError(f"seats_per_draft must be in 1..{MAX_SEATS}")
        if self.max_drafts is not None and self.max_drafts < 1:
            raise ValueError("max_drafts must be >= 1")
        if not 1 <= self.runs <= 10_000:
            raise ValueError("runs must be in 1..10000")
        if not 0 <= self.bootstrap <= MAX_BOOTSTRAP:
            raise ValueError(f"bootstrap must be in 0..{MAX_BOOTSTRAP}")
        if self.time_budget_s is not None and not self.time_budget_s > 0:
            raise ValueError("time_budget_s must be > 0")
        if self.weeks is not None and self.weeks[0] > self.weeks[1]:
            raise ValueError("the first week is after the last")


class SeatResult(ReportModel):
    draft: str
    """The corpus's hashed draft id."""
    week: str | None
    bucket: str
    teams: int
    seat: int
    points: dict[str, float]
    """Strategy -> the seat's best-lineup points on actual results."""
    rank: dict[str, float]
    """Strategy -> the seat's place in its replayed league (1 is first)."""
    substitutions: dict[str, int] = Field(default_factory=dict)


class StrategySummary(ReportModel):
    seats: int
    mean_points: float
    mean_rank: float
    first_share: float
    """Share of seats that finished first in their league."""
    top3_share: float


class Comparison(ReportModel):
    first: str
    second: str
    seats: int
    mean_points_gain: float
    """Mean of first's points minus second's, seat by seat."""
    low: float | None
    high: float | None
    """95% bootstrap interval of the mean gain (``None`` without a bootstrap)."""
    first_better_share: float
    """Share of seats where first scored more (a tie counts half)."""
    mean_rank_gain: float
    """Mean of second's place minus first's (above 0: first finishes higher)."""


class GroupResult(ReportModel):
    seats: int
    strategies: dict[str, StrategySummary]
    comparisons: tuple[Comparison, ...]


class BacktestReport(ReportModel):
    season: str
    weeks: tuple[str, str] | None
    strategies: tuple[str, ...]
    drafts_seen: int
    drafts_used: int
    left_out: dict[str, int]
    stopped_early: bool
    seconds: float
    advice_fell_back: int = 0
    """Seat picks the advice had no option for (the ADP drafter made them)."""
    overall: GroupResult | None
    by_bucket: dict[str, GroupResult]
    by_seat_third: dict[str, GroupResult]
    seats: tuple[SeatResult, ...]


@dataclass
class SeasonData:
    """What a backtest knows about one season."""

    season: str
    projections: Sequence[SleeperStatRow]
    stats: Sequence[SleeperStatRow]
    book: AdpBook
    model: PickModel | None = None
    max_rounds: int | None = None
    team_range: tuple[int, int] | None = None
    _baselines: dict[tuple[float, float], tuple[Baseline, ...]] = field(default_factory=dict)
    _actual: dict[tuple[float, float], dict[str, float]] = field(default_factory=dict)
    _players: dict[str, PlayerRef] | None = None

    def baselines(self, ppr: float, te: float) -> tuple[Baseline, ...]:
        key = (ppr, te)
        if key not in self._baselines:
            scoring = ScoringSettings(points_per_reception=ppr, te_reception_bonus=te)
            self._baselines[key] = season_baselines(self.projections, scoring).baselines
        return self._baselines[key]

    def actual(self, ppr: float, te: float) -> dict[str, float]:
        key = (ppr, te)
        if key not in self._actual:
            self._actual[key] = points_by_player(self.stats, ppr=ppr, te_premium=te)
        return self._actual[key]

    def players(self) -> dict[str, PlayerRef]:
        """Every projected player with a position, by Sleeper id."""
        if self._players is None:
            self._players = {
                one.player_id.removeprefix("sleeper:"): PlayerRef(
                    platform_id=one.player_id.removeprefix("sleeper:"),
                    player_key=one.player_id,
                    name=one.name,
                    position=one.position,
                    nfl_team=one.nfl_team,
                )
                for one in self.baselines(1.0, 0.0)
                if one.position is not None
            }
        return self._players


def _seed(seed: int, text: str) -> int:
    return int.from_bytes(hashlib.sha256(f"{seed}:{text}".encode()).digest()[:8], "big")


def _seat_third(seat: int, teams: int) -> str:
    third = (seat - 1) * 3 // teams
    return ("early", "middle", "late")[third]


def _comparison(
    first: str,
    second: str,
    rows: Sequence[SeatResult],
    config: BacktestConfig,
    rng: np.random.Generator,
) -> Comparison | None:
    pairs = [
        (r.points[first], r.points[second], r.rank[first], r.rank[second])
        for r in rows
        if first in r.points and second in r.points
    ]
    if not pairs:
        return None
    gains = np.array([a - b for a, b, _, _ in pairs])
    low = high = None
    if config.bootstrap and len(gains) > 1:
        means = rng.choice(gains, size=(config.bootstrap, len(gains))).mean(axis=1)
        low, high = (float(x) for x in np.quantile(means, [0.025, 0.975]))
    better = sum(1.0 if g > 0 else 0.5 if g == 0 else 0.0 for g in gains)
    return Comparison(
        first=first,
        second=second,
        seats=len(pairs),
        mean_points_gain=round(float(gains.mean()), 2),
        low=None if low is None else round(low, 2),
        high=None if high is None else round(high, 2),
        first_better_share=round(better / len(pairs), 4),
        mean_rank_gain=round(float(np.mean([rb - ra for _, _, ra, rb in pairs])), 3),
    )


def _group(
    rows: Sequence[SeatResult], strategies: Sequence[str], config: BacktestConfig
) -> GroupResult:
    summaries: dict[str, StrategySummary] = {}
    for name in strategies:
        points = [r.points[name] for r in rows if name in r.points]
        places = [r.rank[name] for r in rows if name in r.rank]
        if not points:
            continue
        summaries[name] = StrategySummary(
            seats=len(points),
            mean_points=round(float(np.mean(points)), 2),
            mean_rank=round(float(np.mean(places)), 3),
            first_share=round(sum(1 for p in places if p <= 1) / len(places), 4),
            top3_share=round(sum(1 for p in places if p <= 3) / len(places), 4),
        )
    rng = np.random.default_rng(config.seed)
    comparisons: list[Comparison] = []
    pairs = [
        (ADVICE, ADP),
        (ADVICE_NO_ODDS, ADP),
        (ADVICE, ADVICE_NO_ODDS),
        (ADVICE, ACTUAL),
        (ADP, ACTUAL),
        (ADVICE_NO_ODDS, ACTUAL),
    ]
    for first, second in pairs:
        if first in strategies and second in strategies:
            one = _comparison(first, second, rows, config, rng)
            if one is not None:
                comparisons.append(one)
    return GroupResult(seats=len(rows), strategies=summaries, comparisons=tuple(comparisons))


def _drafter(
    name: str,
    draft: CorpusDraft,
    seat: int,
    data: SeasonData,
    config: BacktestConfig,
    ranking: Ranking,
    table: AdpTable,
) -> tuple[Drafter | None, AdviceDrafter | None]:
    players = data.players()
    adp = AdpDrafter(ranking, players)
    if name == ACTUAL:
        return None, None
    if name == ADP:
        return adp, None
    predictor = None
    if name == ADVICE and data.model is not None:
        predictor = LivePredictor(
            data.model,
            table,
            runs=config.runs,
            max_rounds=data.max_rounds,
            team_range=data.team_range,
        )
    advice = AdviceDrafter(
        data.baselines(draft.ppr, draft.te_premium),
        players,
        adp,
        predictor=predictor,
        rng=np.random.default_rng(_seed(config.seed, f"{draft.draft_hash}:{seat}")),
    )
    return advice, advice


def _usable(
    drafts: Iterable[CorpusDraft], data: SeasonData, config: BacktestConfig
) -> tuple[list[CorpusDraft], int, Counter[str]]:
    reasons: Counter[str] = Counter()
    seen = 0
    usable: list[CorpusDraft] = []
    predicts = ADVICE in config.strategies and data.model is not None
    for draft in drafts:
        if draft.season != data.season:
            continue
        seen += 1
        reason = left_out(draft, include_mocks=config.include_mocks, weeks=config.weeks)
        if reason is None and data.book.table_for(draft) is None:
            reason = "no ADP from earlier weeks"
        if reason is None and predicts:
            try:
                check_predictable(
                    context_for(draft), max_rounds=data.max_rounds, team_range=data.team_range
                )
            except PredictionUnavailableError:
                reason = "outside what the pick model was fitted on"
        if reason is None:
            usable.append(draft)
        else:
            reasons[reason] += 1
    usable.sort(key=lambda draft: _seed(config.seed, draft.draft_hash))
    if config.max_drafts is not None and len(usable) > config.max_drafts:
        reasons["past --max-drafts"] += len(usable) - config.max_drafts
        usable = usable[: config.max_drafts]
    return usable, seen, reasons


def replay_draft(
    draft: CorpusDraft, data: SeasonData, config: BacktestConfig, strategies: Sequence[str]
) -> tuple[list[SeatResult], int]:
    """Every chosen seat of one draft under every strategy; also how many seat picks
    the advice had no option for."""
    table = data.book.table_for(draft)
    if table is None:
        raise ValueError(f"draft {draft.draft_hash} has no ADP from earlier weeks")
    players = data.players()
    baselines = data.baselines(draft.ppr, draft.te_premium)
    actual = data.actual(draft.ppr, draft.te_premium)
    ranking = ranking_from(
        (entry.player_id for entry in table.entries),
        players,
        extra=[one.player_id.removeprefix("sleeper:") for one in baselines],
    )
    positions = {pick.player_id: pick.position for pick in draft.picks}
    positions.update({pid: player.position for pid, player in players.items()})
    picker = np.random.default_rng(_seed(config.seed, draft.draft_hash))
    count = min(config.seats_per_draft, draft.teams)
    seats = sorted(int(x) + 1 for x in picker.choice(draft.teams, size=count, replace=False))
    rows: list[SeatResult] = []
    fell_back = 0
    for seat in seats:
        points: dict[str, float] = {}
        place: dict[str, float] = {}
        subs: dict[str, int] = {}
        for name in strategies:
            drafter, advice = _drafter(name, draft, seat, data, config, ranking, table)
            result = replay(draft, seat, drafter, players=players, ranking=ranking)
            if advice is not None:
                fell_back += advice.fell_back
            scores = {
                team: lineup_points(
                    draft.roster_slots,
                    [(positions.get(pid), actual.get(pid, 0.0)) for pid in roster],
                )
                for team, roster in result.rosters.items()
            }
            points[name] = round(scores[seat], 2)
            place[name] = ranks(scores)[seat]
            subs[name] = result.substitutions
        rows.append(
            SeatResult(
                draft=draft.draft_hash,
                week=draft.start_week,
                bucket=draft.scoring_bucket,
                teams=draft.teams,
                seat=seat,
                points=points,
                rank=place,
                substitutions=subs,
            )
        )
    return rows, fell_back


_WORKER: tuple[SeasonData, BacktestConfig, tuple[str, ...]] | None = None


def _start_worker(data: SeasonData, config: BacktestConfig, strategies: tuple[str, ...]) -> None:
    global _WORKER
    _WORKER = (data, config, strategies)


def _in_worker(draft: CorpusDraft) -> tuple[list[SeatResult], int]:
    if _WORKER is None:  # pragma: no cover - the pool's initializer sets it
        raise RuntimeError("worker not started")
    return replay_draft(draft, *_WORKER)


def run_backtest(
    drafts: Iterable[CorpusDraft],
    data: SeasonData,
    config: BacktestConfig,
    *,
    workers: int = 1,
    progress: Callable[[int, int], None] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> BacktestReport:
    """Replay the usable drafts of ``data.season`` among ``drafts`` and compare the
    strategies of ``config``. Without a pick model, ``advice`` is left out (it would be
    the same as ``advice-no-odds``).

    ``workers`` > 1 replays drafts in that many processes. No new draft is started
    once ``config.time_budget_s`` has passed, and a draft that takes longer than
    :data:`DRAFT_TIMEOUT_S` stops the run with an error instead of hanging it.
    """
    if not 1 <= workers <= MAX_WORKERS:
        raise ValueError(f"workers must be in 1..{MAX_WORKERS}")
    start = clock()
    strategies = tuple(
        name for name in config.strategies if name != ADVICE or data.model is not None
    )
    if not strategies:
        raise ValueError("no strategy left to run (advice needs a pick model)")
    usable, seen, reasons = _usable(drafts, data, config)
    data.players()  # built once here, not in every worker

    def out_of_time() -> bool:
        return config.time_budget_s is not None and clock() - start > config.time_budget_s

    rows: list[SeatResult] = []
    fell_back = 0
    used = 0
    started = 0
    if workers == 1:
        for draft in usable:
            if out_of_time():
                break
            started += 1
            seat_rows, missed = replay_draft(draft, data, config, strategies)
            rows.extend(seat_rows)
            fell_back += missed
            used += 1
            if progress is not None:
                progress(used, len(usable))
    else:
        with ProcessPoolExecutor(
            max_workers=workers, initializer=_start_worker, initargs=(data, config, strategies)
        ) as pool:
            waiting: deque[Future[tuple[list[SeatResult], int]]] = deque()
            queue = iter(usable)
            while True:
                while len(waiting) < 2 * workers and not out_of_time():
                    one = next(queue, None)
                    if one is None:
                        break
                    waiting.append(pool.submit(_in_worker, one))
                    started += 1
                if not waiting:
                    break
                seat_rows, missed = waiting.popleft().result(timeout=DRAFT_TIMEOUT_S)
                rows.extend(seat_rows)
                fell_back += missed
                used += 1
                if progress is not None:
                    progress(used, len(usable))
    stopped = started < len(usable)
    if stopped:
        reasons["time budget ran out"] += len(usable) - started

    by_bucket: dict[str, list[SeatResult]] = defaultdict(list)
    by_third: dict[str, list[SeatResult]] = defaultdict(list)
    for row in rows:
        by_bucket[row.bucket].append(row)
        by_third[_seat_third(row.seat, row.teams)].append(row)
    return BacktestReport(
        season=data.season,
        weeks=config.weeks,
        strategies=strategies,
        drafts_seen=seen,
        drafts_used=used,
        left_out=dict(sorted(reasons.items())),
        stopped_early=stopped,
        seconds=round(clock() - start, 1),
        advice_fell_back=fell_back,
        overall=_group(rows, strategies, config) if rows else None,
        by_bucket={
            key: _group(group, strategies, config) for key, group in sorted(by_bucket.items())
        },
        by_seat_third={
            key: _group(by_third[key], strategies, config)
            for key in ("early", "middle", "late")
            if key in by_third
        },
        seats=tuple(rows),
    )
