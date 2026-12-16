"""Run waiver strategies over many real league seasons and compare them seat by seat.

Every chosen seat of every usable league is played once by each strategy and once as
the real manager really played it. Differences are taken seat by seat (same league,
same rivals, same draft), and their 95% intervals come from resampling whole leagues,
since seats of one league share a season.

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

from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.sealed import in_tune_part, is_sealed
from ontheclock.waivers.knowledge import Estimate, Knowledge, News
from ontheclock.waivers.replay import (
    ReplayError,
    ReplayLeague,
    SeatSeason,
    Strategy,
    real_season,
    replay,
)
from ontheclock.waivers.stats import SeasonStats

BOOTSTRAP_DRAWS = 2000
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
    handcuff: float = 0.0
    """:attr:`Knowledge.handcuff` for every strategy (the lead-back-out experiment)."""
    estimate: Estimate = Estimate.FORM
    """:attr:`Knowledge.estimate` for every strategy."""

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
        if not 0 <= self.handcuff <= 5:
            raise ValueError("handcuff must be between 0 and 5")


@dataclass(frozen=True)
class SeatResult:
    league: str
    seat: int
    seasons: Mapping[str, SeatSeason]


@dataclass
class WaiverReport:
    config: WaiverBacktestConfig
    strategies: tuple[str, ...]
    results: list[SeatResult] = field(default_factory=list)
    skipped: Counter[str] = field(default_factory=Counter)
    leagues: int = 0

    # ---------------------------------------------------------------- numbers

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

    def summary(self) -> str:
        seats = len(self.results)
        lines = [
            f"{self.leagues} leagues, {seats} seats ({self.config.part or 'all'} part, "
            f"news: {self.config.news}). Skipped: "
            + (", ".join(f"{k} {v}" for k, v in self.skipped.most_common()) or "none"),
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
        return "\n".join(lines)

    def _difference_line(self, first: str, second: str) -> str:
        parts = []
        for metric, scale, unit in (("per_week", 1, " pts/wk"), ("playoffs", 100, " pp"),
                                    ("all_play", 100, " pp")):  # fmt: skip
            mean, low, high = self.difference(first, second, metric)
            parts.append(
                f"{metric} {mean * scale:+.2f}{unit} [{low * scale:+.2f}, {high * scale:+.2f}]"
            )
        return f"{first} - {second}: " + "; ".join(parts)

    def to_json(self) -> str:
        rows = [
            {
                "league": r.league,
                "seat": r.seat,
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


# ---------------------------------------------------------------------- run


def run_waiver_backtest(
    seasons: Iterable[LeagueSeason],
    stats_for: Callable[[LeagueSeason], SeasonStats],
    strategies: Sequence[Strategy],
    config: WaiverBacktestConfig,
) -> WaiverReport:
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
                handcuff=config.handcuff,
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
                played[strategy.name] = replay(league, seat, strategy, knowledge)
            report.results.append(SeatResult(season.league_hash, seat, played))
    return report


def _left_out(season: LeagueSeason, config: WaiverBacktestConfig) -> str | None:
    key = _ByLeague(season.league_hash)
    if is_sealed(key):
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
