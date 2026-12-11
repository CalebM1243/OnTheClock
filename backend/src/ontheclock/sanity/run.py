"""Run the sanity checker over a grid of leagues and report what the advice drafted.

Every draft is seeded from the run's seed and the league's name, so a run is the same
every time (and a finding can be drafted again with ``--league`` and ``--seed``).
"""

from __future__ import annotations

import statistics
import time
import zlib
from collections import Counter, deque
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ProcessPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import asdict, dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from scipy.stats import binom

from ontheclock.backtest.run import _stop_now
from ontheclock.domain.enums import Position
from ontheclock.prediction.adp import AdpTable
from ontheclock.prediction.models import PickModel
from ontheclock.recommend.picks import AdviceSettings
from ontheclock.sanity.checks import ODD_KINDS, SPARE, Limits, judge
from ontheclock.sanity.leagues import Grid, League
from ontheclock.sanity.simulate import Board, DraftResult, Opponents, World, run_draft

Seats = Literal["one", "all"]
MAX_DRAFTS = 1_000
MAX_WORKERS = 64
DRAFT_TIMEOUT_S = 300.0
"""Far longer than any one draft takes (a few seconds); past it the run is stuck."""
ALPHA = 0.01
"""How sure the check must be that an odd roster is more common than its limit before
it fails a league (a one-sided binomial test). A few drafts per league can't show a
share is over 10%; with this, three of four teams can, and one of four can't."""
POSITIONS = (Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF)


class SanityTimeoutError(RuntimeError):
    """A draft took far longer than any should: the run is stuck, not slow."""


class ReportModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Absurd(ReportModel):
    seed: int
    seat: int
    finding: str
    roster: str
    """The team in pick order, e.g. ``1:WR 2:RB ... 15:K``."""


class OddCount(ReportModel):
    teams: int
    share: float
    limit: float
    p_value: float
    """Chance of at least this many such teams if the true share were the limit."""
    over: bool
    """``p_value`` is under :data:`ALPHA`: the share is over its limit beyond doubt."""


class LeagueReport(ReportModel):
    league: str
    settings: dict[str, object]
    drafts: int
    teams_judged: int
    seconds: float
    drafts_with_odds: int
    mean_count: dict[str, float]
    """Per position, players per advised team."""
    count_spread: dict[str, dict[int, int]]
    """Per position: how many advised teams ended with each count."""
    first_spare_round: dict[str, float]
    """Median round of the first kicker and defense."""
    absurd: tuple[Absurd, ...] = ()
    odd_teams: tuple[Absurd, ...] = ()
    """Every team with an odd finding (one entry per kind), to draft it again."""
    odd: dict[str, OddCount] = Field(default_factory=dict)
    passed: bool


class SanityReport(ReportModel):
    grid: str
    projections: str
    opponents: str
    model: str
    seats: str
    drafts_per_league: int
    runs: int
    seed: int
    seconds: float
    stopped_early: bool
    leagues: tuple[LeagueReport, ...]
    grid_odd: dict[str, OddCount] = Field(default_factory=dict)
    """Each odd kind over every advised team of the run, with the same test as per
    league: a few drafts per league can't show a 30% rate is over a 10% limit, the
    whole grid can."""
    passed: bool


@dataclass(frozen=True)
class SanityConfig:
    drafts: int = 4
    """Drafts per league."""
    seats: Seats = "one"
    """``one``: one advised seat per draft (a different column each draft); ``all``:
    every seat follows the advice."""
    opponents: Opponents = "model"
    odds: bool = True
    runs: int = 300
    seed: int = 2027
    time_budget_s: float | None = None
    """Start no new draft after this long (the report says it stopped early)."""
    limits: Limits = field(default_factory=Limits)

    def __post_init__(self) -> None:
        if not 1 <= self.drafts <= MAX_DRAFTS:
            raise ValueError(f"drafts must be in 1..{MAX_DRAFTS}")
        if self.seats not in ("one", "all") or self.opponents not in ("model", "adp"):
            raise ValueError("unknown seats or opponents")
        if not 1 <= self.runs <= 10_000:
            raise ValueError("runs must be in 1..10000")
        if self.time_budget_s is not None and not self.time_budget_s > 0:
            raise ValueError("time_budget_s must be > 0")


def league_seed(seed: int, league: League, draft: int) -> int:
    return (seed * 1_000_003 + zlib.crc32(league.name.encode()) + draft * 7_919) % 2**32


def _seats(config: SanityConfig, league: League, draft: int) -> list[int]:
    if config.seats == "all":
        return list(range(1, league.teams + 1))
    return [draft % league.teams + 1]


Job = tuple[World, int, list[int], Opponents, float]


def _draft(job: Job) -> DraftResult:
    world, seed, seats, opponents, timeout = job
    return run_draft(
        world,
        seed=seed,
        advice_seats=seats,
        opponents=opponents,
        deadline=time.monotonic() + timeout,
    )


def run_sanity(
    board: Board,
    grid: Grid,
    config: SanityConfig,
    *,
    model: PickModel,
    projections: str = "payload",
    adp_for: Callable[[League], AdpTable | None] | None = None,
    prediction_limits: tuple[int | None, tuple[int, int] | None] = (None, None),
    settings: AdviceSettings | None = None,
    workers: int = 0,
    draft_timeout_s: float = DRAFT_TIMEOUT_S,
    progress: Callable[[int, int], None] | None = None,
) -> SanityReport:
    """Draft every league of ``grid`` ``config.drafts`` times and judge the advised teams.

    ``adp_for``: the ADP table the pick model drafts from in a league (``None``: the
    payload's own list). ``prediction_limits``: the deepest board and the league sizes
    the model was trained on; outside them the advice gets no odds, as live.
    ``workers`` >= 1 drafts in that many processes, and a draft that takes longer than
    ``draft_timeout_s`` ends them and raises :class:`SanityTimeoutError` (in this
    process, a draft past it stops and is reported as failed)."""
    if not 0 <= workers <= MAX_WORKERS:
        raise ValueError(f"workers must be in 0..{MAX_WORKERS}")
    if not draft_timeout_s > 0:
        raise ValueError("draft_timeout_s must be > 0")
    start = time.monotonic()
    max_rounds, team_range = prediction_limits
    jobs: list[Job] = []
    for league in grid.leagues:
        adp = adp_for(league) if adp_for is not None else None
        world = World(
            league=league,
            baselines=board.baselines(league),
            players=board.players,
            adp=adp or board.adp_table(league),
            model=model,
            odds=config.odds,
            runs=config.runs,
            max_rounds=max_rounds,
            team_range=team_range,
            settings=settings,
        )
        for draft in range(config.drafts):
            seed = league_seed(config.seed, league, draft)
            jobs.append(
                (world, seed, _seats(config, league, draft), config.opponents, draft_timeout_s)
            )

    def out_of_time() -> bool:
        return config.time_budget_s is not None and time.monotonic() - start > config.time_budget_s

    results: list[DraftResult] = []
    started = 0
    if workers == 0:
        for job in jobs:
            if out_of_time():
                break
            started += 1
            results.append(_draft(job))
            if progress is not None:
                progress(len(results), len(jobs))
    else:
        pool = ProcessPoolExecutor(max_workers=workers)
        try:
            waiting: deque[Future[DraftResult]] = deque()
            queue = iter(jobs)
            while True:
                while len(waiting) < 2 * workers and not out_of_time():
                    one = next(queue, None)
                    if one is None:
                        break
                    waiting.append(pool.submit(_draft, one))
                    started += 1
                if not waiting:
                    break
                try:
                    results.append(waiting.popleft().result(timeout=draft_timeout_s + 30))
                except FutureTimeout as exc:
                    raise SanityTimeoutError(
                        f"a draft took over {draft_timeout_s:.0f} s; the run is stuck"
                    ) from exc
                if progress is not None:
                    progress(len(results), len(jobs))
        except BaseException:
            _stop_now(pool)
            raise
        pool.shutdown(wait=True)

    leagues = tuple(
        _league_report(league, [r for r in results if r.league == league], config.limits)
        for league in grid.leagues
        if any(r.league == league for r in results)
    )
    grid_odd = _grid_odd(leagues, config.limits)
    model_name = getattr(model, "name", type(model).__name__)
    return SanityReport(
        grid=grid.name,
        projections=projections,
        opponents=config.opponents,
        model=str(model_name),
        seats=config.seats,
        drafts_per_league=config.drafts,
        runs=config.runs,
        seed=config.seed,
        seconds=round(time.monotonic() - start, 1),
        stopped_early=started < len(jobs),
        leagues=leagues,
        grid_odd=grid_odd,
        # A run cut short checked less than it was asked to: it does not pass.
        passed=started == len(jobs)
        and bool(leagues)
        and all(one.passed for one in leagues)
        and not any(one.over for one in grid_odd.values()),
    )


def _roster_text(picks: Sequence[tuple[int, object]]) -> str:
    out = []
    for round_no, player in sorted(picks, key=lambda pick: pick[0]):
        position = getattr(player, "position", None)
        out.append(f"{round_no}:{position.value if position else '?'}")
    return " ".join(out)


def _league_report(league: League, drafts: list[DraftResult], limits: Limits) -> LeagueReport:
    counts: dict[Position, list[int]] = {p: [] for p in POSITIONS}
    firsts: dict[Position, list[int]] = {p: [] for p in SPARE}
    odd: Counter[str] = Counter()
    absurd: list[Absurd] = []
    odd_teams: list[Absurd] = []
    teams = 0
    for draft in drafts:
        for seat in draft.seats.values():
            teams += 1
            verdict = judge(league, seat, limits)
            for position in POSITIONS:
                counts[position].append(verdict.counts[position])
            for position, round_no in verdict.first_spare_round.items():
                firsts[position].append(round_no)
            odd.update(verdict.odd)
            odd_teams.extend(
                Absurd(
                    seed=draft.seed, seat=seat.seat, finding=text, roster=_roster_text(seat.picks)
                )
                for text in verdict.odd
            )
            absurd.extend(
                Absurd(
                    seed=draft.seed, seat=seat.seat, finding=text, roster=_roster_text(seat.picks)
                )
                for text in verdict.absurd
            )
    odd_counts = {
        kind: _odd_count(odd[kind], teams, limits.limit(kind))
        for kind in ODD_KINDS
        if odd[kind] or kind in ("second K", "second DEF", "QB +2")
    }
    return LeagueReport(
        league=league.name,
        settings={k: v for k, v in asdict(league).items()},
        drafts=len(drafts),
        teams_judged=teams,
        seconds=round(sum(d.seconds for d in drafts), 1),
        drafts_with_odds=sum(d.odds_used for d in drafts),
        mean_count={p.value: round(statistics.fmean(v), 2) for p, v in counts.items() if v},
        count_spread={p.value: dict(sorted(Counter(v).items())) for p, v in counts.items() if v},
        first_spare_round={p.value: float(statistics.median(v)) for p, v in firsts.items() if v},
        absurd=tuple(absurd),
        odd_teams=tuple(odd_teams),
        odd=odd_counts,
        passed=not absurd and not any(one.over for one in odd_counts.values()),
    )


def _odd_count(count: int, teams: int, limit: float) -> OddCount:
    """``count`` of ``teams`` showed an odd roster: is that clearly over ``limit``?"""
    share = count / teams if teams else 0.0
    p_value = float(binom.sf(count - 1, teams, limit)) if count else 1.0
    return OddCount(
        teams=count,
        share=round(share, 4),
        limit=limit,
        p_value=round(p_value, 6),
        over=p_value < ALPHA,
    )


def _grid_odd(leagues: Sequence[LeagueReport], limits: Limits) -> dict[str, OddCount]:
    teams = sum(one.teams_judged for one in leagues)
    return {
        kind: _odd_count(
            sum(one.odd[kind].teams for one in leagues if kind in one.odd),
            teams,
            limits.limit(kind),
        )
        for kind in ODD_KINDS
        if teams
    }


def render(report: SanityReport) -> str:
    """The report as text: one block per league, findings first."""
    lines = [
        f"Sanity check: grid {report.grid}, projections {report.projections}, "
        f"opponents {report.opponents} ({report.model}), seats {report.seats}, "
        f"{report.drafts_per_league} drafts per league, seed {report.seed}, "
        f"{report.seconds:.0f} s",
    ]
    if report.stopped_early:
        lines.append("STOPPED EARLY: the time budget ran out; later drafts were not run.")
    for league in report.leagues:
        mark = "ok  " if league.passed else "FAIL"
        mean = " ".join(
            f"{p}{league.mean_count.get(p, 0):.1f}" for p in ("QB", "RB", "WR", "TE", "K", "DEF")
        )
        spare = " ".join(f"{p} r{r:g}" for p, r in league.first_spare_round.items())
        odds = (
            ""
            if league.drafts_with_odds == league.drafts
            else f" (odds in {league.drafts_with_odds}/{league.drafts})"
        )
        lines.append(
            f"{mark} {league.league}: {league.teams_judged} teams, mean {mean}; first {spare}{odds}"
        )
        for kind, one in league.odd.items():
            if one.teams:
                flag = "  OVER" if one.over else ""
                lines.append(
                    f"       odd: {kind} {one.teams}/{league.teams_judged} ({one.share:.0%}, "
                    f"limit {one.limit:.0%}, p {one.p_value:.3f}){flag}"
                )
        over = {kind for kind, one in league.odd.items() if one.over}
        for found in [t for t in league.odd_teams if t.finding in over][:5]:
            lines.append(
                f"       odd seed {found.seed} seat {found.seat}: {found.finding} | {found.roster}"
            )
        for found in league.absurd[:10]:
            lines.append(
                f"       ABSURD seed {found.seed} seat {found.seat}: "
                f"{found.finding} | {found.roster}"
            )
        if len(league.absurd) > 10:
            lines.append(f"       ... and {len(league.absurd) - 10} more absurd findings")
    teams = sum(one.teams_judged for one in report.leagues)
    for kind, one in report.grid_odd.items():
        if one.teams:
            flag = "  OVER" if one.over else ""
            lines.append(
                f"grid odd: {kind} {one.teams}/{teams} ({one.share:.0%}, "
                f"limit {one.limit:.0%}, p {one.p_value:.3f}){flag}"
            )
    lines.append("PASSED" if report.passed else "FAILED")
    return "\n".join(lines)
