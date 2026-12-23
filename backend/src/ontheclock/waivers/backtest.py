"""Run waiver strategies over many real league seasons and compare them seat by seat.

Every chosen seat of every usable league is played once by each strategy and once as
the real manager really played it. Differences are taken seat by seat (same league,
same rivals, same draft), and their 95% intervals come from resampling whole leagues,
since seats of one league share a season. The intervals on points per week resample
players too: the same few hundred players decide every league, so resampling leagues
alone gives ranges far too narrow (:meth:`WaiverReport.points_difference`). Only what a
start scored above an average start at the position is resampled with the player: had he
not been there, somebody else would have started.

Leagues are split like the draft backtest (:mod:`ontheclock.sealed`), by a hash of the
league: settings are tried on the ``tune`` part and reported on the ``test`` part, and
the sealed share is never read here.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.sealed import in_tune_part, is_left_out
from ontheclock.waivers.form import FormWeights
from ontheclock.waivers.knowledge import Estimate, Knowledge, News
from ontheclock.waivers.replay import (
    ACTIVE_ADDS,
    ACTIVE_EMPTY,
    ReplayError,
    ReplayLeague,
    SeatSeason,
    Strategy,
    is_active_manager,
    real_season,
    replay,
)
from ontheclock.waivers.reports import SeasonReports
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.week_projections import ThisWeek

BOOTSTRAP_DRAWS = 2000
DRAWS_AT_ONCE = 250
"""Bootstrap draws multiplied together, to bound memory on a big run."""
REAL = "real"


@dataclass(frozen=True)
class _ByLeague:
    """Adapts a season to the sealed split's interface (keyed by the league's hash)."""

    draft_hash: str


@dataclass(frozen=True)
class WaiverBacktestConfig:
    part: str | None = None
    news: News = News.RESULTS
    seats_per_league: int | None = None
    """``None``: every seat with a manager."""
    max_leagues: int | None = None
    leg_offset: int = 0
    seed: int = 0
    usage: float = 0.0
    """:attr:`Knowledge.usage` for every strategy (the RB snap-share experiment): 1 for
    the fitted gain, 0 for none."""
    estimate: Estimate = Estimate.FORM
    """:attr:`Knowledge.estimate` for every strategy."""
    second_look: bool = False
    """A second round of free-agent adds before Sunday (``reports`` news only)."""
    form_weights: Mapping[Position, FormWeights] | None = None
    """:attr:`Knowledge.form_weights` for every strategy."""

    def __post_init__(self) -> None:
        if self.part not in (None, "tune", "test"):
            raise ValueError("part must be tune or test")
        if self.seats_per_league is not None and self.seats_per_league < 1:
            raise ValueError("seats_per_league must be at least 1")
        if self.max_leagues is not None and self.max_leagues < 1:
            raise ValueError("max_leagues must be at least 1")
        if self.leg_offset not in (0, 1):
            raise ValueError("leg_offset must be 0 or 1")
        if not 0 <= self.usage <= 5:
            raise ValueError("usage must be between 0 and 5")
        if self.second_look and self.news is not News.REPORTS:
            raise ValueError("a second look needs the reports news mode")


@dataclass(frozen=True)
class SeatResult:
    league: str
    seat: int
    seasons: Mapping[str, SeatSeason]
    active: bool = False
    """The real manager kept playing (:func:`~ontheclock.waivers.replay.is_active_manager`)."""
    positions: Mapping[str, Position] = field(default_factory=dict)
    """Of everyone who started for the seat in any of ``seasons``."""


@dataclass
class WaiverReport:
    config: WaiverBacktestConfig
    strategies: tuple[str, ...]
    results: list[SeatResult] = field(default_factory=list)
    skipped: Counter[str] = field(default_factory=Counter)
    leagues: int = 0

    # ---------------------------------------------------------------- numbers

    def active_only(self) -> WaiverReport:
        """This report over the seats whose real manager kept playing."""
        seats = [r for r in self.results if r.active]
        leagues = len({r.league for r in seats})
        return WaiverReport(self.config, self.strategies, seats, self.skipped, leagues)

    def mean(self, strategy: str, metric: str) -> float:
        values = [_metric(r.seasons[strategy], metric) for r in self.results]
        return float(np.mean(values)) if values else float("nan")

    def difference(
        self, first: str, second: str, metric: str, *, seed: int = 0
    ) -> tuple[float, float, float]:
        """Mean of ``first - second`` per seat, and its 95% interval (leagues
        resampled)."""
        by_league: dict[str, list[float]] = {}
        for r in self.results:
            delta = _metric(r.seasons[first], metric) - _metric(r.seasons[second], metric)
            by_league.setdefault(r.league, []).append(delta)
        if not by_league:
            return (float("nan"),) * 3
        groups = list(by_league.values())
        sums = np.array([sum(g) for g in groups])
        counts = np.array([len(g) for g in groups])
        mean = float(sums.sum() / counts.sum())
        rng = np.random.default_rng(seed)
        draws = rng.integers(0, len(groups), size=(BOOTSTRAP_DRAWS, len(groups)))
        boot = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)
        low, high = np.percentile(boot, [2.5, 97.5])
        return mean, float(low), float(high)

    def points_difference(
        self, first: str, second: str, *, seed: int = 0
    ) -> tuple[float, float, float]:
        """Mean of ``first - second`` in points per week, and its 95% interval with both
        leagues and players resampled (:meth:`points_draws`)."""
        mean, draws = self.points_draws(first, second, seed=seed)
        if draws is None:
            return mean, mean, mean
        low, high = np.percentile(draws, [2.5, 97.5])
        return mean, float(low), float(high)

    def points_draws(
        self, first: str, second: str, *, seed: int = 0
    ) -> tuple[float, NDArray[np.float64] | None]:
        """Mean of ``first - second`` in points per week and its bootstrap draws (``None``:
        no seats, or nobody started). The difference is written, per league, as each
        player's points above an average start at his position (:meth:`_average_starts`)
        for one side less the other, plus the average starts themselves. Each draw weighs
        every league and, independently, every player; the average starts follow the
        league only. So a player drawn out counts as an average starter, not as nobody:
        counting him as 0 points makes the range about three times too wide. Players are
        taken by name, so saved seats read back give the same draws."""
        averages = self._average_starts()
        leagues: dict[str, int] = {}
        players: dict[str, int] = {}
        cells: dict[tuple[int, int], float] = {}
        level: dict[int, float] = {}
        seats: list[int] = []
        for r in self.results:
            league = leagues.setdefault(r.league, len(leagues))
            if league == len(seats):
                seats.append(0)
            seats[league] += 1
            for name, sign in ((first, 1.0), (second, -1.0)):
                season = r.seasons[name]
                for player, starts in sorted(season.starts.items()):
                    average = starts * averages[r.league, r.positions.get(player)]
                    above = season.started.get(player, 0.0) - average
                    share = sign / len(season.points)
                    cell = (league, players.setdefault(player, len(players)))
                    cells[cell] = cells.get(cell, 0.0) + share * above
                    level[league] = level.get(league, 0.0) + share * average
        if not leagues:
            return float("nan"), None
        counts = np.array(seats, dtype=float)
        if not players:
            return 0.0, None
        table = np.zeros((len(leagues), len(players)))
        for cell, value in cells.items():
            table[cell] = value
        fixed = np.array([level.get(i, 0.0) for i in range(len(leagues))])
        rng = np.random.default_rng(seed)
        boot = []
        for _ in range(BOOTSTRAP_DRAWS // DRAWS_AT_ONCE):
            by_league = _weights(rng, len(leagues))
            by_player = _weights(rng, len(players))
            drawn = ((by_league @ table) * by_player).sum(axis=1) + by_league @ fixed
            boot.append(drawn / (by_league @ counts))
        mean = (table.sum() + fixed.sum()) / counts.sum()
        return float(mean), np.concatenate(boot)

    def _average_starts(self) -> dict[tuple[str, Position | None], float]:
        """What a start brought on average, by league and position, over the seats and
        every strategy and real manager in this report."""
        points: dict[tuple[str, Position | None], float] = {}
        starts: Counter[tuple[str, Position | None]] = Counter()
        for r in self.results:
            for season in r.seasons.values():
                if unknown := season.started.keys() - season.starts.keys():
                    raise ValueError(f"{len(unknown)} starters without a number of starts")
                for player, count in season.starts.items():
                    key = (r.league, r.positions.get(player))
                    points[key] = points.get(key, 0.0) + season.started.get(player, 0.0)
                    starts[key] += count
        return {key: points[key] / count for key, count in starts.items()}

    def summary(self) -> str:
        second = ", second look" if self.config.second_look else ""
        lines = [
            f"{self.leagues} leagues, {len(self.results)} seats ({self.config.part or 'all'} part, "
            f"news: {self.config.news}{second}). Skipped: "
            + (", ".join(f"{k} {v}" for k, v in self.skipped.most_common()) or "none"),
            *self._table(),
        ]
        active = self.active_only()
        lines.append(
            f"\nActive managers only ({ACTIVE_ADDS}+ adds, at most {ACTIVE_EMPTY} empty starting "
            f"slots): {len(active.results)} seats in {active.leagues} leagues"
        )
        if active.results:
            lines += active._table()
        return "\n".join(lines)

    def _table(self) -> list[str]:
        lines = [
            f"{'strategy':<10} {'pts/week':>9} {'wins':>6} {'all-play':>9} {'playoffs':>9}"
            f" {'adds':>5} {'FAAB':>5}",
        ]
        for name in (REAL, *self.strategies):
            lines.append(
                f"{name:<10} {self.mean(name, 'per_week'):9.2f} {self.mean(name, 'wins'):6.2f}"
                f" {self.mean(name, 'all_play'):9.1%} {self.mean(name, 'playoffs'):9.1%}"
                f" {self.mean(name, 'adds'):5.1f} {self.mean(name, 'spent'):5.1f}"
            )
        for first in self.strategies:
            for second in (REAL, "nothing"):
                if first == second or second not in (REAL, *self.strategies):
                    continue
                lines.append(self._difference_line(first, second))
        if "nothing" in self.strategies:
            lines.append(self._difference_line(REAL, "nothing"))
        lines.append(
            "95% intervals: per_week resamples leagues and players (against an average start "
            "at the position); playoffs and all_play leagues only."
        )
        return lines

    def _difference_line(self, first: str, second: str) -> str:
        mean, low, high = self.points_difference(first, second)
        parts = [f"per_week {mean:+.2f} pts/wk [{low:+.2f}, {high:+.2f}]"]
        for metric in ("playoffs", "all_play"):
            mean, low, high = self.difference(first, second, metric)
            parts.append(f"{metric} {mean * 100:+.2f} pp [{low * 100:+.2f}, {high * 100:+.2f}]")
        return f"{first} - {second}: " + "; ".join(parts)

    def to_json(self) -> str:
        rows = [
            {
                "league": r.league,
                "seat": r.seat,
                "active": r.active,
                **{
                    name: {m: _metric(s, m) for m in METRICS}
                    for name, s in sorted(r.seasons.items())
                },
            }
            for r in self.results
        ]
        return json.dumps({"summary": self.summary(), "seats": rows}, indent=1)


METRICS = ("per_week", "wins", "all_play", "playoffs", "adds", "spent")


def _metric(season: SeatSeason, metric: str) -> float:
    if metric == "per_week":
        return season.total / len(season.points) if season.points else 0.0
    if metric == "playoffs":
        return 1.0 if season.made_playoffs else 0.0
    return float(getattr(season, metric))


def _weights(rng: np.random.Generator, size: int) -> NDArray[np.float64]:
    """:data:`DRAWS_AT_ONCE` bootstrap draws of ``size`` items: how often each came up."""
    return rng.multinomial(size, np.full(size, 1.0 / size), DRAWS_AT_ONCE).astype(float)


# ---------------------------------------------------------------------- run


def run_waiver_backtest(
    seasons: Iterable[LeagueSeason],
    stats_for: Callable[[LeagueSeason], SeasonStats],
    strategies: Sequence[Strategy],
    config: WaiverBacktestConfig,
    reports: SeasonReports | None = None,
    this_week_for: Callable[[LeagueSeason], ThisWeek] | None = None,
) -> WaiverReport:
    """``this_week_for``: the weekly projections in a league's scoring, read for the
    week being played; ``None``: our own estimate."""
    report = WaiverReport(config, tuple(s.name for s in strategies))
    rng = np.random.default_rng(config.seed)
    for season in seasons:
        if config.max_leagues is not None and report.leagues >= config.max_leagues:
            break
        if reason := _left_out(season, config):
            report.skipped[reason] += 1
            continue
        try:
            stats = stats_for(season)
            league = ReplayLeague.build(season, stats, leg_offset=config.leg_offset)
            knowledge = Knowledge(
                stats,
                news=config.news,
                estimate=config.estimate,
                usage=config.usage,
                reports=reports,
                form_weights=config.form_weights,
                this_week=None if this_week_for is None else this_week_for(season),
            )
        except (ReplayError, ValueError) as exc:
            report.skipped[_reason(exc)] += 1
            continue
        seats = [
            t.roster_id for t in season.rosters if t.owner_hash and t.roster_id in league.initial
        ]
        if config.seats_per_league is not None and len(seats) > config.seats_per_league:
            seats = sorted(
                int(s) for s in rng.choice(seats, config.seats_per_league, replace=False)
            )
        if not seats:
            report.skipped["no seats"] += 1
            continue
        report.leagues += 1
        for seat in seats:
            played = {REAL: real_season(league, seat)}
            for strategy in strategies:
                played[strategy.name] = replay(
                    league, seat, strategy, knowledge, second_look=config.second_look
                )
            positions = {
                player: stats.positions[player]
                for one in played.values()
                for player in one.starts
                if player in stats.positions
            }
            active = is_active_manager(league, seat)
            report.results.append(SeatResult(season.league_hash, seat, played, active, positions))
    return report


def _left_out(season: LeagueSeason, config: WaiverBacktestConfig) -> str | None:
    key = _ByLeague(season.league_hash)
    if is_left_out(season.season, season.league_hash):
        return "sealed"
    if config.part is not None and in_tune_part(key) != (config.part == "tune"):
        return "other part"
    if season.best_ball:
        return "best ball"
    return None


def _reason(exc: Exception) -> str:
    """The error's message without any value from the data (quoted names cut off)."""
    text = str(exc).split("'", 1)[0].strip()
    return text[:60] if text else type(exc).__name__
