"""Run a backtest: replay past drafts with each strategy in one seat and compare how the
teams really did.

For every draft used, a few seats are chosen (the same ones for every strategy), and
each strategy drafts the seat in its own replay of the draft. The seat's team is
scored on the season's actual points (:mod:`ontheclock.backtest.scoring`), and placed
against the league's **real** other teams, as they really drafted. (Placing it against
the replay's other teams would flatter a strategy that takes players others wanted:
their stand-ins are usually worse.) Strategies are compared seat by seat, so the
draft, the seat and the opponents are the same on both sides of every difference.

Nothing a strategy sees comes from after the draft: the ADP behind the stand-ins and
the ADP drafter is built from drafts of earlier weeks only (``AdpBook``), and the
projections are one payload the caller vouches for (see ``docs/BACKTEST.md`` for how
the 2025 one was checked), and with a pick model only drafts its training run held out
are replayed. Research findings are never used: the models that write them know how
past seasons went.
"""

from __future__ import annotations

import hashlib
import time
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field

from ontheclock.adapters.sleeper.projections import SleeperStatRow, season_baselines
from ontheclock.backtest.auction import (
    PAY_RULES,
    AuctionBidder,
    auction_left_out,
    replay_auction,
)
from ontheclock.backtest.luck import DealtWeek, DealtWire, bootstrap_means, deal
from ontheclock.backtest.replay import (
    ROOMS,
    Drafter,
    Ranking,
    Room,
    context_for,
    left_out,
    player_key,
    ranking_from,
    replay,
)
from ontheclock.backtest.scoring import (
    ReplayLeague,
    ReplaySeason,
    WireWeeks,
    league_scoring,
    points_by_player,
    ranks,
    team_weeks,
    week_points,
)
from ontheclock.backtest.season import (
    SCHEDULES,
    SeasonFormat,
    SeasonOdds,
    round_robin,
    season_odds,
)
from ontheclock.backtest.strategies import AdpDrafter, AdviceDrafter
from ontheclock.domain.enums import Position
from ontheclock.domain.models import PlayerRef
from ontheclock.domain.nfl import normalize_position
from ontheclock.prediction.adp import AdpTable
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.live import (
    LivePredictor,
    PredictionUnavailableError,
    check_predictable,
    live_max_rounds,
)
from ontheclock.prediction.models import PickModel
from ontheclock.prediction.pipeline import Split
from ontheclock.recommend.picks import AdviceSettings
from ontheclock.recommend.team import TeamSettings
from ontheclock.sealed import in_tune_part, is_sealed
from ontheclock.valuation.value import Baseline
from ontheclock.workers import run_jobs

ADVICE = "advice"
ADVICE_PLANNED = "advice-planned"
"""Snake replays only: the same advice put in the whole-draft planner's order, as the live
server serves it for the pick on the clock (see ``AdviceDrafter.planned``). Never in the
default set, so ``advice`` rows keep their meaning."""
ADVICE_NO_ODDS = "advice-no-odds"
ADP = "adp"
LINEUPS = ("best", "projected", "wire", "replay")
"""How a week's lineup is set; see :attr:`BacktestConfig.lineups`."""
ACTUAL = "actual"
STRATEGIES = (ADVICE, ADVICE_NO_ODDS, ADP, ACTUAL)
OPTIONAL_STRATEGIES = (ADVICE_PLANNED,)
"""Strategies a run can ask for by name that the default set leaves out."""
PREDICTING = (ADVICE, ADVICE_PLANNED)
"""The strategies that need a pick model."""
AUCTION_STRATEGIES = (ADVICE, ACTUAL)
"""What an auction replay compares: the auction advice (it uses no pick odds) and the
real manager."""

MAX_SEATS = 20
MAX_BOOTSTRAP = 20_000
MAX_WORKERS = 64
MAX_SCHEDULES = 10_000
MAX_WORLDS = 500
SEASON_WORLDS = 100
DRAFT_TIMEOUT_S = 1_800.0
"""Longer than any one draft's replays take (about a minute at most); past it the run
is stuck, not slow."""


class DraftTimeoutError(RuntimeError):
    """A draft's replays took far longer than any should: the run is stuck."""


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
    lineups: str = "best"
    """How a week's lineup is set when scoring with weekly stats: ``best`` (best ball,
    with hindsight), ``projected`` (by preseason projections among the players who
    played, without hindsight) or ``wire`` (``projected``, and a starting slot nobody
    on the roster can fill goes to the best free agent by projection who played) or
    ``replay`` (lineups by estimates that move toward each week's results, free agents
    sometimes replacing weak starters; :class:`ontheclock.backtest.scoring.ReplayLeague`)."""
    part: str | None = None
    """``"tune"`` or ``"test"``: only that part of the usable drafts, split by a hash of
    the draft id (:data:`ontheclock.sealed.TUNE_SHARE` tune). Choose the advice's
    settings on the tune part and report on the test part, so the result isn't fitted
    to its own drafts."""
    team: TeamSettings | None = None
    """The advice's team settings (``None``: what the live advice uses)."""
    advice: AdviceSettings | None = None
    """The advice's settings (``None``: the live ones). Tests pass a narrow look ahead
    here: the live one makes a replayed draft several times the work."""
    schedules: int = SCHEDULES
    """Random schedules each league's season is played over for the head-to-head
    numbers (weekly win rate, playoffs, titles; see :mod:`ontheclock.backtest.season`).
    0 leaves them out. They need weekly stats."""
    season_worlds: int = SEASON_WORLDS
    """Other ways the season could have gone, on which every drafted roster is scored
    again for the season-luck range of a comparison (:mod:`ontheclock.backtest.luck`).
    0 leaves it out. Needs weekly stats and lineups other than ``best``."""
    open_seal: bool = False
    """Replay ONLY the sealed drafts (:func:`is_sealed`). Off, they are left out of
    every run. Open the seal only for a major go/no-go decision, once, after every
    setting has been chosen on other drafts; the report says it was opened."""
    auction: str | None = None
    """Replay auctions instead of snake drafts (:mod:`ontheclock.backtest.auction`),
    the advice paying ``"next"`` ($1 over the real buyer's limit) or ``"max"`` (its
    own most) for a player it outbids another team for. Only the strategies of
    :data:`AUCTION_STRATEGIES`."""
    auction_margin: float | None = None
    """How far over the real price the team that really bought a player is taken to
    have been willing to go: ``None`` the headroom measured for his price band
    (:data:`ontheclock.backtest.auction.HEADROOM`), else a flat share (0.25: a quarter
    more; ``inf``: without limit, so the advice never outbids anyone). The advice must
    bid more than that to win him."""

    room: Room = "gone"
    """What the other teams do once the seat drafts differently, in a snake replay
    (:func:`ontheclock.backtest.replay.replay`)."""

    def __post_init__(self) -> None:
        self._check_room()
        if self.lineups not in LINEUPS:
            raise ValueError(f"lineups must be one of {', '.join(LINEUPS)}")
        if self.part not in (None, "tune", "test"):
            raise ValueError("part must be tune or test")
        if self.open_seal and self.part is not None:
            raise ValueError("the sealed drafts are in neither part: open the seal without one")
        unknown = set(self.strategies) - set(STRATEGIES) - set(OPTIONAL_STRATEGIES)
        if unknown or not self.strategies:
            raise ValueError(
                f"unknown strategies: {sorted(unknown)} (have {STRATEGIES + OPTIONAL_STRATEGIES})"
            )
        if len(set(self.strategies)) != len(self.strategies):
            raise ValueError("a strategy is listed twice")
        if self.auction is not None:
            self._check_auction()
        if not 1 <= self.seats_per_draft <= MAX_SEATS:
            raise ValueError(f"seats_per_draft must be in 1..{MAX_SEATS}")
        if self.max_drafts is not None and self.max_drafts < 1:
            raise ValueError("max_drafts must be >= 1")
        if not 1 <= self.runs <= 10_000:
            raise ValueError("runs must be in 1..10000")
        if not 0 <= self.schedules <= MAX_SCHEDULES:
            raise ValueError(f"schedules must be in 0..{MAX_SCHEDULES}")
        if not 0 <= self.season_worlds <= MAX_WORLDS:
            raise ValueError(f"season_worlds must be in 0..{MAX_WORLDS}")
        if not 0 <= self.bootstrap <= MAX_BOOTSTRAP:
            raise ValueError(f"bootstrap must be in 0..{MAX_BOOTSTRAP}")
        if self.time_budget_s is not None and not self.time_budget_s > 0:
            raise ValueError("time_budget_s must be > 0")
        if self.weeks is not None and self.weeks[0] > self.weeks[1]:
            raise ValueError("the first week is after the last")

    def _check_room(self) -> None:
        if self.room not in ROOMS:
            raise ValueError(f"room must be one of {', '.join(ROOMS)}")
        if self.auction is not None and self.room != "gone":
            raise ValueError("an auction replay has no room rule")

    def _check_auction(self) -> None:
        if self.auction not in PAY_RULES:
            raise ValueError(f"auction must be one of {', '.join(PAY_RULES)}")
        if self.auction_margin is not None and not self.auction_margin >= 0:
            raise ValueError("auction_margin must be >= 0")
        if set(self.strategies) - set(AUCTION_STRATEGIES):
            raise ValueError(f"an auction replay compares only {', '.join(AUCTION_STRATEGIES)}")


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
    """Strategy -> the seat's place among the league's real other teams (1 is first)."""
    substitutions: dict[str, int] = Field(default_factory=dict)
    gone: dict[str, int] = Field(default_factory=dict)
    """Strategy -> the real manager's players that left the board unpicked by it."""
    kickers_defenses: dict[str, int] = Field(default_factory=dict)
    """Strategy -> kickers and defenses the seat drafted (a sanity check: a team needs
    as many as it has K and DEF slots)."""
    win_rate: dict[str, float] = Field(default_factory=dict)
    """Strategy -> the seat's all-play share of regular-season weeks won against the
    league's real other teams (head-to-head numbers need weekly stats; see
    :mod:`ontheclock.backtest.season`)."""
    playoffs: dict[str, float] = Field(default_factory=dict)
    """Strategy -> share of random schedules in which the seat made the playoffs."""
    titles: dict[str, float] = Field(default_factory=dict)
    """Strategy -> share of random schedules in which the seat won the title."""
    outbid: dict[str, int] = Field(default_factory=dict)
    """Auctions only. Strategy -> players it bought that another team really bought."""
    money_left: dict[str, int] = Field(default_factory=dict)
    """Auctions only. Strategy -> dollars left unspent."""
    world_points: dict[str, tuple[float, ...]] = Field(default_factory=dict, exclude=True)
    """Strategy -> the same team's points in each world of the season (see
    ``BacktestConfig.season_worlds``). Not written with the report: it is only what
    the comparisons' season luck is worked out from."""
    plans: dict[str, tuple[int, int, int]] = Field(
        default_factory=dict,
        exclude_if=lambda value: not value,
        json_schema_extra={"x-omitted": True},
    )
    """``advice-planned`` only. Strategy -> (picks planned, picks the server makes no plan
    for, picks whose plan failed) at this seat. Left out of the report for every other
    run, so older rows stay byte for byte the same."""
    roster: dict[str, list[str]] = Field(
        default_factory=dict,
        exclude_if=lambda value: not value,
        json_schema_extra={"x-omitted": True},
    )
    """Only when ``advice-planned`` ran. Strategy -> the players it drafted (platform ids; the
    real manager's too), for the pooled "without the most helpful player" row
    (:mod:`ontheclock.backtest.pooled`)."""
    outbid_sales: dict[str, list[tuple[str, int, int]]] = Field(default_factory=dict)
    """Auctions only. Strategy -> each player it outbid another team for: (player id,
    what that team really paid, what the strategy paid)."""


class StrategySummary(ReportModel):
    seats: int
    mean_kickers_defenses: float = 0.0
    """Kickers and defenses drafted per seat."""
    mean_points: float
    mean_rank: float
    first_share: float
    """Share of seats that finished first in their league."""
    top3_share: float
    win_rate: float | None = None
    """Mean all-play weekly win rate (``None`` without head-to-head numbers)."""
    playoff_share: float | None = None
    """Mean share of schedules in which the seat made the playoffs."""
    title_share: float | None = None
    """Mean share of schedules in which the seat won the title."""


class Gain(ReportModel):
    """A seat-by-seat mean difference with its 95% bootstrap interval."""

    value: float
    low: float | None
    high: float | None


class Comparison(ReportModel):
    first: str
    second: str
    seats: int
    mean_points_gain: float
    """Mean of first's points minus second's, seat by seat."""
    low: float | None
    high: float | None
    """95% bootstrap interval of the mean gain over these drafts, resampling whole
    drafts (``None`` without a bootstrap)."""
    season_luck: float | None = None
    """Standard deviation of the mean gain from one world of the season to another:
    the same rosters, other players breaking out (``None`` without worlds)."""
    season_low: float | None = None
    season_high: float | None = None
    """95% range of the mean gain in any season: the season luck and these drafts'
    bootstrap variance together."""
    first_better_share: float
    """Share of seats where first scored more (a tie counts half)."""
    mean_rank_gain: float
    """Mean of second's place minus first's (above 0: first finishes higher)."""
    win_rate_gain: Gain | None = None
    """First's weekly win rate minus second's (head-to-head numbers only)."""
    playoff_gain: Gain | None = None
    title_gain: Gain | None = None


class GroupResult(ReportModel):
    seats: int
    strategies: dict[str, StrategySummary]
    comparisons: tuple[Comparison, ...]


class BacktestReport(ReportModel):
    season: str
    weeks: tuple[str, str] | None
    scoring: str
    """How teams were scored: weekly best ball over N weeks, or season totals."""
    model_held_out: str | None = None
    """Which drafts the pick model's training held out, if a model was used."""
    strategies: tuple[str, ...]
    drafts_seen: int
    drafts_used: int
    left_out: dict[str, int]
    stopped_early: bool
    seconds: float
    advice_fell_back: int = 0
    """Seat picks the advice had no option for (the ADP drafter made them)."""
    planner_picks: dict[str, int] | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        json_schema_extra={"x-omitted": True},
    )
    """``advice-planned`` only: seat picks \"planned\", \"not_planned\" (the server makes no
    plan for the draft, or there are no pick odds) and \"failed\" (the plan raised); in
    all three today's advice picked, or the planner's order did."""
    seal_opened: bool = False
    """Whether this run replayed the sealed final-test drafts (and only those)."""
    auction: str | None = None
    """Auctions replayed, and how the advice paid for a player it outbid another team
    for (``None``: snake and linear drafts; see :class:`BacktestConfig`)."""
    auction_margin: float | None = None
    """Auctions: how far over the real price the real buyer is taken to have gone
    (``None``: the headroom measured for each price band)."""
    room: Room = Field(
        default="gone",
        exclude_if=lambda value: value == "gone",
        json_schema_extra={"x-omitted": True},
    )
    """The room rule of a snake replay (see :class:`BacktestConfig`); not written when it
    is the usual one."""
    league_tables: int = 0
    """Replayed drafts scored by their league's own table of points per stat (the
    corpus keeps one since version 2); the rest by standard scoring with their points
    per reception and TE premium (4 points a passing touchdown)."""
    overall: GroupResult | None
    by_bucket: dict[str, GroupResult]
    by_seat_third: dict[str, GroupResult]
    seats: tuple[SeatResult, ...]


ScoringKey = tuple[float, float, tuple[tuple[str, float], ...]]

MAX_SCORINGS = 16
"""League scorings whose points a :class:`SeasonData` keeps at once. Leagues with their
own tables can number in the thousands; rebuilding one is fast next to a replay."""


def _scoring_key(ppr: float, te: float, table: Mapping[str, float] | None) -> ScoringKey:
    return (ppr, te, tuple(sorted((table or {}).items())))


def _remember[T](cache: OrderedDict[ScoringKey, T], key: ScoringKey, make: Callable[[], T]) -> T:
    """``cache[key]``, made by ``make`` if missing; the least recently used entry goes
    once the cache holds more than :data:`MAX_SCORINGS`."""
    if key in cache:
        cache.move_to_end(key)
        return cache[key]
    value = cache[key] = make()
    while len(cache) > MAX_SCORINGS:
        cache.popitem(last=False)
    return value


@dataclass(frozen=True)
class _World:
    """One world's weekly points and free agents (no one taken)."""

    weeks: tuple[DealtWeek, ...]
    wire: WireWeeks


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
    weekly: Sequence[Sequence[SleeperStatRow]] = ()
    """Weekly stats, one list of rows per week (empty: score on season totals)."""
    split: Split | None = None
    """Which drafts the pick model was trained on (from its report.json). Required with
    a model: a draft it was trained on is not replayed."""
    _baselines: OrderedDict[ScoringKey, tuple[Baseline, ...]] = field(default_factory=OrderedDict)
    _actual: OrderedDict[ScoringKey, tuple[dict[str, float], ...]] = field(
        default_factory=OrderedDict
    )
    _players: dict[str, PlayerRef] | None = None
    _wire: OrderedDict[ScoringKey, WireWeeks] = field(default_factory=OrderedDict)
    _replays: OrderedDict[ScoringKey, ReplaySeason] = field(default_factory=OrderedDict)
    _weekly_positions: dict[str, Position] | None = None
    _deals: tuple[tuple[int, int], tuple[dict[str, str], ...]] | None = None
    """The worlds' deals, with the seed and number they were made for."""

    def baselines(
        self, ppr: float, te: float, table: Mapping[str, float] | None = None
    ) -> tuple[Baseline, ...]:
        """Every player's projection in a league's scoring: its own ``table`` of points
        per stat where the corpus kept one, else standard with ``ppr`` and ``te``."""
        return _remember(
            self._baselines,
            _scoring_key(ppr, te, table),
            lambda: season_baselines(self.projections, league_scoring(ppr, te, table)).baselines,
        )

    @property
    def scoring(self) -> str:
        return self.scoring_for("best")

    def scoring_for(self, lineups: str) -> str:
        """How teams are scored, in words, for ``lineups`` (see :class:`BacktestConfig`)."""
        if not self.weekly:
            return "season totals"
        if lineups == "replay":
            return (
                f"weekly, {len(self.weekly)} weeks, lineups by estimates that follow the"
                " season, free agents sometimes replacing weak starters"
            )
        if lineups == "projected":
            return f"weekly, {len(self.weekly)} weeks, lineups set by preseason projections"
        if lineups == "wire":
            return (
                f"weekly, {len(self.weekly)} weeks, lineups set by preseason projections,"
                " empty slots from free agents"
            )
        return f"weekly best ball, {len(self.weekly)} weeks"

    def actual(
        self, ppr: float, te: float, table: Mapping[str, float] | None = None
    ) -> tuple[dict[str, float], ...]:
        """Actual points per player id in a league's scoring (as :meth:`baselines`):
        one table per week, or one for the season."""
        scoring = league_scoring(ppr, te, table)

        def make() -> tuple[dict[str, float], ...]:
            if self.weekly:
                return tuple(week_points(rows, ppr=ppr, scoring=scoring) for rows in self.weekly)
            return (points_by_player(self.stats, ppr=ppr, scoring=scoring),)

        return _remember(self._actual, _scoring_key(ppr, te, table), make)

    def wire(self, ppr: float, te: float, table: Mapping[str, float] | None = None) -> WireWeeks:
        """Every week's players by position, best projection first (no one taken)."""

        def make() -> WireWeeks:
            projected = {
                one.player_id.removeprefix("sleeper:"): one.points
                for one in self.baselines(ppr, te, table)
            }
            positions = {p: one.position for p, one in self.players().items()}
            return WireWeeks.build(self.actual(ppr, te, table), positions, projected)

        return _remember(self._wire, _scoring_key(ppr, te, table), make)

    def replay_season(
        self, ppr: float, te: float, table: Mapping[str, float] | None = None
    ) -> ReplaySeason:
        """The season as the replay score reads it, in a league's scoring. Players
        nobody projected are in it too, at the position their weekly stats give."""

        def make() -> ReplaySeason:
            projected = {
                one.player_id.removeprefix("sleeper:"): one.points
                for one in self.baselines(ppr, te, table)
            }
            positions = self._positions_played() | {
                p: one.position for p, one in self.players().items()
            }
            return ReplaySeason.build(self.actual(ppr, te, table), positions, projected)

        return _remember(self._replays, _scoring_key(ppr, te, table), make)

    def _positions_played(self) -> dict[str, Position | None]:
        if self._weekly_positions is None:
            self._weekly_positions = {
                row.player_id: position
                for rows in self.weekly
                for row in rows
                if row.player is not None
                and (position := normalize_position(row.player.position)) is not None
            }
        return dict(self._weekly_positions)

    def deals(self, count: int, seed: int) -> tuple[dict[str, str], ...]:
        """``count`` other ways the season could have gone, each as player -> the player
        whose season he has (:func:`ontheclock.backtest.luck.deal`). The season has one
        set of results, so there is one deal per world for every draft, scoring and
        strategy, made from standard PPR projections. A world depends only on ``seed``
        and its number."""
        if self._deals is None or self._deals[0] != (seed, count):
            ranked = self._ranked(1.0, 0.0)
            groups = [ranked[position] for position in sorted(ranked)]
            self._deals = (
                (seed, count),
                tuple(
                    deal(groups, np.random.default_rng(_seed(seed, f"world:{u}")))
                    for u in range(count)
                ),
            )
        return self._deals[1]

    def _ranked(
        self, ppr: float, te: float, table: Mapping[str, float] | None = None
    ) -> dict[Position, list[str]]:
        """Each position's players, best projection in a league's scoring first."""
        players = self.players()
        projected = {
            one.player_id.removeprefix("sleeper:"): one.points
            for one in self.baselines(ppr, te, table)
        }
        ranked: dict[Position, list[str]] = {}
        for p in sorted(projected, key=lambda p: (-projected[p], p)):
            if p in players and (position := players[p].position) is not None:
                ranked.setdefault(position, []).append(p)
        return ranked

    def worlds(
        self,
        count: int,
        seed: int,
        ppr: float,
        te: float,
        table: Mapping[str, float] | None = None,
    ) -> Iterator[_World]:
        """The season's ``count`` worlds (:meth:`deals`) in a league's scoring."""
        ranked = self._ranked(ppr, te, table)
        actual = self.actual(ppr, te, table)
        for source in self.deals(count, seed):
            weeks = tuple(DealtWeek(week, source) for week in actual)
            yield _World(weeks, WireWeeks(tuple(DealtWire(ranked, week) for week in weeks)))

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


def _gain(
    gains: np.ndarray,
    drafts: Sequence[str],
    config: BacktestConfig,
    rng: np.random.Generator,
    digits: int,
) -> tuple[Gain, float | None]:
    """The mean gain with its interval over whole drafts, and that resampling's
    variance (``None`` without one)."""
    low = high = variance = None
    means = bootstrap_means(gains, drafts, samples=config.bootstrap, rng=rng)
    if means is not None:
        low, high = (round(float(x), digits) for x in np.quantile(means, [0.025, 0.975]))
        variance = float(means.var())
    return Gain(value=round(float(gains.mean()), digits), low=low, high=high), variance


def _season_gain(
    first: str,
    second: str,
    rows: Sequence[SeatResult],
    numbers: Callable[[SeatResult], dict[str, float]],
    config: BacktestConfig,
    rng: np.random.Generator,
) -> Gain | None:
    """First's head-to-head number minus second's, seat by seat, where both have it."""
    both = [r for r in rows if {first, second} <= numbers(r).keys()]
    gains = np.array([numbers(r)[first] - numbers(r)[second] for r in both])
    return _gain(gains, [r.draft for r in both], config, rng, 4)[0] if both else None


def _season_luck(first: str, second: str, rows: Sequence[SeatResult]) -> float | None:
    """The sd, over the worlds of the season, of first's mean points gain over second
    (``None`` with fewer than two worlds)."""
    both = [r for r in rows if {first, second} <= r.world_points.keys()]
    if not both:
        return None
    gains = np.array(
        [np.subtract(r.world_points[first], r.world_points[second]) for r in both]
    ).mean(axis=0)
    return float(gains.std(ddof=1)) if len(gains) > 1 else None


def _comparison(
    first: str,
    second: str,
    rows: Sequence[SeatResult],
    config: BacktestConfig,
    rng: np.random.Generator,
) -> Comparison | None:
    both = [r for r in rows if first in r.points and second in r.points]
    if not both:
        return None
    gains = np.array([r.points[first] - r.points[second] for r in both])
    points, variance = _gain(gains, [r.draft for r in both], config, rng, 2)
    luck = _season_luck(first, second, both)
    season_low = season_high = None
    if luck is not None and variance is not None:
        half = 1.96 * float(np.sqrt(luck**2 + variance))
        mean = float(gains.mean())
        season_low, season_high = round(mean - half, 2), round(mean + half, 2)
    better = sum(1.0 if g > 0 else 0.5 if g == 0 else 0.0 for g in gains)
    return Comparison(
        first=first,
        second=second,
        seats=len(both),
        mean_points_gain=points.value,
        low=points.low,
        high=points.high,
        season_luck=None if luck is None else round(luck, 2),
        season_low=season_low,
        season_high=season_high,
        first_better_share=round(better / len(both), 4),
        mean_rank_gain=round(float(np.mean([r.rank[second] - r.rank[first] for r in both])), 3),
        win_rate_gain=_season_gain(first, second, rows, lambda r: r.win_rate, config, rng),
        playoff_gain=_season_gain(first, second, rows, lambda r: r.playoffs, config, rng),
        title_gain=_season_gain(first, second, rows, lambda r: r.titles, config, rng),
    )


def _planner_picks(rows: Sequence[SeatResult]) -> dict[str, int] | None:
    """Picks planned, not planned and failed over every ``advice-planned`` seat, or
    ``None`` when that strategy did not run."""
    plans = [one for row in rows for name, one in row.plans.items() if name == ADVICE_PLANNED]
    if not plans:
        return None
    return {
        "planned": sum(p[0] for p in plans),
        "not_planned": sum(p[1] for p in plans),
        "failed": sum(p[2] for p in plans),
    }


def _group(
    rows: Sequence[SeatResult], strategies: Sequence[str], config: BacktestConfig
) -> GroupResult:
    summaries: dict[str, StrategySummary] = {}
    for name in strategies:
        points = [r.points[name] for r in rows if name in r.points]
        places = [r.rank[name] for r in rows if name in r.rank]
        if not points:
            continue
        kd = [r.kickers_defenses[name] for r in rows if name in r.kickers_defenses]

        def mean(
            numbers: Callable[[SeatResult], dict[str, float]], name: str = name
        ) -> float | None:
            values = [numbers(r)[name] for r in rows if name in numbers(r)]
            return round(float(np.mean(values)), 4) if values else None

        summaries[name] = StrategySummary(
            seats=len(points),
            mean_kickers_defenses=round(float(np.mean(kd)), 3) if kd else 0.0,
            mean_points=round(float(np.mean(points)), 2),
            mean_rank=round(float(np.mean(places)), 3),
            first_share=round(sum(1 for p in places if p <= 1) / len(places), 4),
            top3_share=round(sum(1 for p in places if p <= 3) / len(places), 4),
            win_rate=mean(lambda r: r.win_rate),
            playoff_share=mean(lambda r: r.playoffs),
            title_share=mean(lambda r: r.titles),
        )
    rng = np.random.default_rng(config.seed)
    comparisons: list[Comparison] = []
    pairs = [
        (ADVICE_PLANNED, ADVICE),
        (ADVICE_PLANNED, ADP),
        (ADVICE_PLANNED, ACTUAL),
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
    if name in PREDICTING and data.model is not None:
        predictor = LivePredictor(
            data.model,
            table,
            runs=config.runs,
            max_rounds=live_max_rounds(data.max_rounds),
            team_range=data.team_range,
        )
    advice = AdviceDrafter(
        data.baselines(draft.ppr, draft.te_premium, draft.scoring_table),
        players,
        adp,
        predictor=predictor,
        rng=np.random.default_rng(_seed(config.seed, f"{draft.draft_hash}:{seat}")),
        settings=config.advice,
        team=config.team,
        planned=name == ADVICE_PLANNED,
    )
    return advice, advice


def _check_split(data: SeasonData, config: BacktestConfig) -> None:
    """Refuse a pick model that can't fairly replay ``data``'s season."""
    split = data.split
    if split is None:
        raise ValueError("a pick model needs its split (which drafts it was trained on)")
    # Fitted on every season up to its test season, most of that one included
    # (``predict train --fit-latest-season``): its held-out fifth of that season is not
    # a fair replay, because the model has seen the season's other drafts.
    if split.earlier_train and data.season == split.test_season:
        raise ValueError(
            f"this pick model was fitted on {data.season} drafts"
            " (predict train --fit-latest-season), so it can't replay that season:"
            f" train one that holds {data.season} out"
        )
    if config.open_seal and (split.by_hash or split.test_season > data.season):
        raise ValueError(
            "the sealed drafts need a pick model that never trained on their season"
            f" (this one held out {split.test_season}"
            + (" by draft id" if split.by_hash else "")
            + f"; train one on seasons before {data.season})"
        )


def _usable(
    drafts: Iterable[CorpusDraft], data: SeasonData, config: BacktestConfig
) -> tuple[list[CorpusDraft], int, Counter[str]]:
    reasons: Counter[str] = Counter()
    seen = 0
    usable: list[CorpusDraft] = []
    predicts = (
        any(n in config.strategies for n in PREDICTING)
        and data.model is not None
        and config.auction is None
    )
    if predicts:
        _check_split(data, config)
    for draft in drafts:
        if draft.season != data.season:
            continue
        seen += 1
        unusable = left_out if config.auction is None else auction_left_out
        reason = unusable(draft, include_mocks=config.include_mocks, weeks=config.weeks)
        if reason is None and data.book.table_for(draft) is None:
            reason = "no ADP from earlier weeks"
        if reason is None and predicts and data.split is not None:
            if data.split.role(draft) == "train":
                reason = "the pick model was trained on it"
            else:
                try:
                    check_predictable(
                        context_for(draft),
                        max_rounds=live_max_rounds(data.max_rounds),
                        team_range=data.team_range,
                    )
                except PredictionUnavailableError:
                    reason = "outside what the pick model was fitted on"
        if reason is None and is_sealed(draft) != config.open_seal:
            reason = "sealed for the final test" if not config.open_seal else "not sealed"
        if reason is None and config.part is not None:
            tune = in_tune_part(draft)
            if tune != (config.part == "tune"):
                reason = f"in the {'tune' if tune else 'test'} part"
        if reason is None:
            usable.append(draft)
        else:
            reasons[reason] += 1
    usable.sort(key=lambda draft: _seed(config.seed, draft.draft_hash))
    if config.max_drafts is not None and len(usable) > config.max_drafts:
        reasons["past --max-drafts"] += len(usable) - config.max_drafts
        usable = usable[: config.max_drafts]
    return usable, seen, reasons


def _lineup_inputs(
    draft: CorpusDraft, data: SeasonData, config: BacktestConfig, baselines: Sequence[Baseline]
) -> tuple[dict[str, float] | None, WireWeeks | None]:
    """The projections that set weekly lineups and the free agents of the wire, as
    ``config.lineups`` asks (``None`` for best ball or season totals)."""
    if config.lineups not in ("projected", "wire") or not data.weekly:
        return None, None
    projected = {one.player_id.removeprefix("sleeper:"): one.points for one in baselines}
    if config.lineups != "wire":
        return projected, None
    wire = data.wire(draft.ppr, draft.te_premium, draft.scoring_table).with_taken(
        frozenset(pick.player_id for pick in draft.picks)
    )
    return projected, wire


@dataclass(frozen=True)
class _League:
    """A draft's real teams' weekly points, and the schedules its seasons are played
    over (none when there are no head-to-head numbers to give)."""

    weeks: dict[int, list[float]]
    fmt: SeasonFormat | None
    schedules: list[NDArray[np.int64]]

    @classmethod
    def of(
        cls, draft: CorpusDraft, weeks: dict[int, list[float]], config: BacktestConfig
    ) -> _League:
        played = len(next(iter(weeks.values()), []))
        fmt = None
        if config.schedules and played > 1:
            fmt = SeasonFormat.for_league(len(weeks), played)
        schedules = []
        if fmt is not None:
            dice = np.random.default_rng(_seed(config.seed, f"season:{draft.draft_hash}"))
            schedules = [round_robin(len(weeks), played, dice) for _ in range(config.schedules)]
        return cls(weeks, fmt, schedules)

    def season(self, seat: int, mine: list[float]) -> SeasonOdds | None:
        """The seat's head-to-head season with ``mine`` as its weekly points, against
        the real other teams."""
        if self.fmt is None:
            return None
        teams = sorted(self.weeks)
        points = np.array([mine if t == seat else self.weeks[t] for t in teams])
        return season_odds(points, teams.index(seat), self.fmt, self.schedules)


@dataclass
class _Played:
    """One strategy's team in a seat."""

    roster: Sequence[str]
    weeks: list[float]
    substitutions: int = 0
    gone: int = 0
    outbid: int | None = None
    money_left: int | None = None
    outbid_sales: list[tuple[str, int, int]] | None = None
    plans: tuple[int, int, int] | None = None
    """``advice-planned`` only: picks planned, picks the server makes no plan for, picks
    whose plan failed."""


def _seat_result(
    draft: CorpusDraft,
    seat: int,
    played: Mapping[str, _Played],
    league: _League,
    positions: Mapping[str, Position | None],
    in_worlds: Callable[[Sequence[str]], tuple[float, ...]],
) -> SeatResult:
    """The seat's row: each strategy's team placed against the league's real other
    teams."""
    real_scores = {team: sum(w) for team, w in league.weeks.items()}
    points: dict[str, float] = {}
    place: dict[str, float] = {}
    season: dict[str, SeasonOdds] = {}
    for name, team in played.items():
        mine = sum(team.weeks)
        points[name] = round(mine, 2)
        place[name] = ranks({**real_scores, seat: mine})[seat]
        odds = league.season(seat, team.weeks)
        if odds is not None:
            season[name] = odds
    late = (Position.K, Position.DEF)
    return SeatResult(
        draft=draft.draft_hash,
        week=draft.start_week,
        bucket=draft.scoring_bucket,
        teams=draft.teams,
        seat=seat,
        points=points,
        rank=place,
        substitutions={name: team.substitutions for name, team in played.items()},
        gone={name: team.gone for name, team in played.items()},
        kickers_defenses={
            name: sum(1 for pid in team.roster if positions.get(pid) in late)
            for name, team in played.items()
        },
        win_rate={name: odds.win_rate for name, odds in season.items()},
        playoffs={name: odds.playoffs for name, odds in season.items()},
        titles={name: odds.title for name, odds in season.items()},
        outbid={n: t.outbid for n, t in played.items() if t.outbid is not None},
        money_left={n: t.money_left for n, t in played.items() if t.money_left is not None},
        outbid_sales={n: t.outbid_sales for n, t in played.items() if t.outbid_sales},
        plans={n: t.plans for n, t in played.items() if t.plans is not None},
        roster=(
            {n: list(t.roster) for n, t in played.items()}
            if any(t.plans is not None for t in played.values())
            else {}
        ),
        world_points={
            name: scores for name, team in played.items() if (scores := in_worlds(team.roster))
        },
    )


WeekScorer = Callable[[Sequence[str]], list[float]]
"""A roster's score in each week of one season."""


def _scorers(
    draft: CorpusDraft,
    data: SeasonData,
    config: BacktestConfig,
    positions: Mapping[str, Position | None],
    baselines: Sequence[Baseline],
) -> tuple[WeekScorer, Callable[[Sequence[str]], tuple[float, ...]]]:
    """A roster's points in each week by ``config.lineups``, and its season total in
    each world of the season: the same rule with the same players taken, nothing
    redrafted. No worlds if none were asked for, without weekly stats, or with best-ball
    lineups (which no projection sets)."""
    scoring = (draft.ppr, draft.te_premium, draft.scoring_table)
    weeks = data.actual(*scoring)
    taken = frozenset(pick.player_id for pick in draft.picks)
    wanted = config.season_worlds if data.weekly and config.lineups != "best" else 0
    real: WeekScorer
    worlds: list[WeekScorer] = []
    if config.lineups == "replay" and data.weekly:
        league = ReplayLeague(data.replay_season(*scoring), draft.roster_slots, taken)
        real = league.team_weeks
        if wanted:
            worlds = [league.dealt(s).team_weeks for s in data.deals(wanted, config.seed)]
    else:
        projected, wire = _lineup_inputs(draft, data, config, baselines)

        def by_projection(
            weekly: Sequence[Mapping[str, float]], free: WireWeeks | None
        ) -> WeekScorer:
            return lambda roster: team_weeks(
                draft.roster_slots, roster, positions, weekly, projected, free
            )

        real = by_projection(weeks, wire)
        if wanted:
            worlds = [
                by_projection(world.weeks, None if wire is None else world.wire.with_taken(taken))
                for world in data.worlds(wanted, config.seed, *scoring)
            ]

    def in_worlds(roster: Sequence[str]) -> tuple[float, ...]:
        return tuple(sum(score(roster)) for score in worlds)

    return real, in_worlds


def _seats(draft: CorpusDraft, config: BacktestConfig) -> list[int]:
    """The board columns replayed (the same for every strategy)."""
    picker = np.random.default_rng(_seed(config.seed, draft.draft_hash))
    count = min(config.seats_per_draft, draft.teams)
    return sorted(int(x) + 1 for x in picker.choice(draft.teams, size=count, replace=False))


def replay_draft(
    draft: CorpusDraft, data: SeasonData, config: BacktestConfig, strategies: Sequence[str]
) -> tuple[list[SeatResult], int]:
    """Every chosen seat of one draft under every strategy; also how many seat picks
    the advice had no option for."""
    if config.auction is not None:
        return _replay_auction(draft, data, config, strategies)
    table = data.book.table_for(draft)
    if table is None:
        raise ValueError(f"draft {draft.draft_hash} has no ADP from earlier weeks")
    players = data.players()
    baselines = data.baselines(draft.ppr, draft.te_premium, draft.scoring_table)
    ranking = ranking_from(
        (entry.player_id for entry in table.entries),
        players,
        extra=[one.player_id.removeprefix("sleeper:") for one in baselines],
    )
    positions = _positions(draft, players)
    score_weeks, in_worlds = _scorers(draft, data, config, positions, baselines)

    # The league as it really drafted: what every strategy's seat is placed against.
    real = replay(draft, 1, None, players=players, ranking=ranking).rosters
    league = _League.of(draft, {team: score_weeks(roster) for team, roster in real.items()}, config)

    rows: list[SeatResult] = []
    fell_back = 0
    for seat in _seats(draft, config):
        played: dict[str, _Played] = {}
        for name in strategies:
            drafter, advice = _drafter(name, draft, seat, data, config, ranking, table)
            if drafter is None:
                played[name] = _Played(real[seat], league.weeks[seat])
            else:
                result = replay(
                    draft, seat, drafter, players=players, ranking=ranking, room=config.room
                )
                roster = result.rosters[seat]
                played[name] = _Played(
                    roster, score_weeks(roster), result.substitutions, len(result.gone)
                )
                if advice is not None and advice.planned:
                    played[name].plans = (
                        advice.plans_made,
                        advice.plans_skipped,
                        advice.plans_failed,
                    )
            if advice is not None:
                fell_back += advice.fell_back
        rows.append(_seat_result(draft, seat, played, league, positions, in_worlds))
    return rows, fell_back


def _positions(draft: CorpusDraft, players: Mapping[str, PlayerRef]) -> dict[str, Position | None]:
    positions = {pick.player_id: pick.position for pick in draft.picks}
    positions.update({pid: player.position for pid, player in players.items()})
    return positions


def _replay_auction(
    draft: CorpusDraft, data: SeasonData, config: BacktestConfig, strategies: Sequence[str]
) -> tuple[list[SeatResult], int]:
    """Every chosen seat of one auction, bid for by the auction advice
    (:mod:`ontheclock.backtest.auction`) and as it really went; also how many spots
    the advice had no option to fill."""
    table = data.book.table_for(draft)
    if table is None:
        raise ValueError(f"draft {draft.draft_hash} has no ADP from earlier weeks")
    pay = config.auction or PAY_RULES[0]
    players = data.players()
    baselines = data.baselines(draft.ppr, draft.te_premium, draft.scoring_table)
    adp = {player_key(entry.player_id): entry.adp for entry in table.entries}
    positions = _positions(draft, players)
    score_weeks, in_worlds = _scorers(draft, data, config, positions, baselines)

    real = replay_auction(draft, 1, None, players=players)
    league = _League.of(
        draft, {team: score_weeks(roster) for team, roster in real.rosters.items()}, config
    )
    rows: list[SeatResult] = []
    fell_back = 0
    for seat in _seats(draft, config):
        played: dict[str, _Played] = {}
        for name in strategies:
            bidder = None if name == ACTUAL else AuctionBidder(baselines, adp, team=config.team)
            result = replay_auction(
                draft, seat, bidder, players=players, pay=pay, margin=config.auction_margin
            )
            roster = result.rosters[seat]
            my_weeks = league.weeks[seat] if bidder is None else score_weeks(roster)
            played[name] = _Played(
                roster,
                my_weeks,
                gone=len(result.gone),
                outbid=len(result.outbid),
                money_left=result.money_left,
                outbid_sales=[
                    (pid, result.outbid_prices[pid], result.paid[pid]) for pid in result.outbid
                ],
            )
            if bidder is not None:
                fell_back += bidder.fell_back
        rows.append(_seat_result(draft, seat, played, league, positions, in_worlds))
    return rows, fell_back


_WORKER: tuple[SeasonData, BacktestConfig, tuple[str, ...]] | None = None


def _start_worker(data: SeasonData, config: BacktestConfig, strategies: tuple[str, ...]) -> None:
    global _WORKER
    _WORKER = (data, config, strategies)


def _in_worker(draft: CorpusDraft) -> tuple[list[SeatResult], int]:
    if _WORKER is None:  # pragma: no cover - the pool's initializer sets it
        raise RuntimeError("worker not started")
    return replay_draft(draft, *_WORKER)


Outcome = tuple[list[SeatResult], int] | str
"""A draft's rows and fall-backs, or why its replay failed."""


def _failed(exc: Exception) -> str:
    return f"replay failed ({type(exc).__name__})"


def run_backtest(
    drafts: Iterable[CorpusDraft],
    data: SeasonData,
    config: BacktestConfig,
    *,
    workers: int = 0,
    draft_timeout_s: float = DRAFT_TIMEOUT_S,
    progress: Callable[[int, int], None] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> BacktestReport:
    """Replay the usable drafts of ``data.season`` among ``drafts`` and compare the
    strategies of ``config``. Without a pick model, ``advice`` is left out of a snake
    backtest (it would be the same as ``advice-no-odds``); an auction's advice uses no
    odds and is always run.

    ``workers`` >= 1 replays drafts in that many processes, and a draft that takes
    longer than ``draft_timeout_s`` ends the workers and raises
    :class:`DraftTimeoutError` instead of hanging. ``workers=0`` replays in this
    process, with no such guard (for tests and debugging). No new draft is started once
    ``config.time_budget_s`` has passed. A draft whose replay raises is left out and
    counted under its error's type.
    """
    if not 0 <= workers <= MAX_WORKERS:
        raise ValueError(f"workers must be in 0..{MAX_WORKERS}")
    if not draft_timeout_s > 0:
        raise ValueError("draft_timeout_s must be > 0")
    start = clock()
    strategies = tuple(
        name
        for name in config.strategies
        if name not in PREDICTING or data.model is not None or config.auction is not None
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
    done = 0

    def take(outcome: Outcome) -> None:
        nonlocal fell_back, used, done
        done += 1
        if isinstance(outcome, str):
            reasons[outcome] += 1
        else:
            rows.extend(outcome[0])
            fell_back += outcome[1]
            used += 1
        if progress is not None:
            progress(done, len(usable))

    def here(draft: CorpusDraft) -> Outcome:
        return replay_draft(draft, data, config, strategies)

    def stuck() -> DraftTimeoutError:
        return DraftTimeoutError(f"a draft took over {draft_timeout_s:.0f} s; the run is stuck")

    started = run_jobs(
        usable,
        take,
        here=here,
        workers=workers,
        there=_in_worker,
        initializer=_start_worker,
        initargs=(data, config, strategies),
        wait_s=draft_timeout_s,
        stuck=stuck,
        out_of_time=out_of_time,
        failed=_failed,
    )
    stopped = started < len(usable)
    if stopped:
        reasons["time budget ran out"] += len(usable) - started

    tabled = {draft.draft_hash for draft in usable if draft.scoring_table}
    by_bucket: dict[str, list[SeatResult]] = defaultdict(list)
    by_third: dict[str, list[SeatResult]] = defaultdict(list)
    for row in rows:
        by_bucket[row.bucket].append(row)
        by_third[_seat_third(row.seat, row.teams)].append(row)
    held_out = None
    if (
        data.model is not None
        and data.split is not None
        and any(n in strategies for n in PREDICTING)
    ):
        split = data.split
        held_out = (
            f"{split.test_share:.0%} of {split.test_season} by draft id"
            if split.by_hash
            else f"season {split.test_season} (trained on earlier seasons)"
        )
    return BacktestReport(
        season=data.season,
        weeks=config.weeks,
        scoring=data.scoring_for(config.lineups),
        model_held_out=held_out,
        strategies=strategies,
        drafts_seen=seen,
        drafts_used=used,
        left_out=dict(sorted(reasons.items())),
        stopped_early=stopped,
        seconds=round(clock() - start, 1),
        advice_fell_back=fell_back,
        planner_picks=_planner_picks(rows),
        seal_opened=config.open_seal,
        room=config.room,
        auction=config.auction,
        auction_margin=None if config.auction is None else config.auction_margin,
        league_tables=len({row.draft for row in rows} & tabled),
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
