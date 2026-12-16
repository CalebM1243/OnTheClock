"""Does the trade analyzer foresee what real trades did? (docs/TRADES.md)

For every completed two-team trade in crawled league seasons (``sleeper seasons``),
both sides are looked at from the week the trade first shows in the rosters:

* **Forecast** (what the page shows): the players' expected points added up, gets minus
  gives, over the regular-season weeks left (:class:`~ontheclock.trades.points.
  PlayerPoints`), with only what was known when the trade was made
  (:class:`~ontheclock.waivers.knowledge.Knowledge`: the preseason projection and the
  games before that week, the schedule).
* **Real**: what the trade really did over the same weeks, by the report card's
  method (:func:`ontheclock.transactions.grade.grade_move`: best lineup by real points
  with the trade against the same roster without it).

The measure is how well the forecast tracks the real result: the correlation across
trade sides, and how often it names the side that really gained more (trades whose real
gap is under :data:`CLEAR_WINNER` points are left out of that rate). The test part of
the split is the reported number (docs/TRADES.md). A best-lineup forecast with playoff
odds was measured worse and is kept off the page (docs/TRADES.md says where its code is).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.sealed import in_tune_part, is_sealed
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.points import PlayerPoints
from ontheclock.transactions.grade import Move, MoveKind, SeasonData, grade_move
from ontheclock.transactions.season import season_input
from ontheclock.waivers.knowledge import Knowledge, News
from ontheclock.waivers.replay import NOT_ROSTER, lineup_seats
from ontheclock.waivers.stats import SeasonStats

MIN_WEEKS_LEFT = 2
"""A trade made with fewer regular-season weeks left than this is left out: its result
is mostly one week's luck."""
CLEAR_WINNER = 5.0
"""Real point gaps under this count as no clear winner (left out of the winner rate)."""


@dataclass(frozen=True)
class SideCheck:
    league: str
    week: int
    weeks: int
    forecast: float
    real: float


@dataclass(frozen=True)
class TradeCheck:
    sides: tuple[SideCheck, SideCheck]


@dataclass
class TradeBacktest:
    trades: list[TradeCheck] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)

    def skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1

    def summary(self) -> str:
        sides = [s for t in self.trades for s in t.sides]
        lines = [f"trades: {len(self.trades)} ({len(sides)} sides); left out: {self.skipped}"]
        if len(sides) < 3:
            return "\n".join(lines)
        real = [s.real for s in sides]
        guess = [s.forecast for s in sides]
        lines.append(
            f"points added up: correlation with real {pearson(guess, real):+.3f}, "
            f"winner right {winner_rate(self.trades):.1%}"
        )
        return "\n".join(lines)


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    return 0.0 if sxx == 0 or syy == 0 else sxy / math.sqrt(sxx * syy)


def winner_rate(trades: Sequence[TradeCheck]) -> float:
    """Share of trades with a clear real winner whose winner the forecast named."""
    right = total = 0
    for trade in trades:
        a, b = trade.sides
        gap = a.real - b.real
        if abs(gap) < CLEAR_WINNER:
            continue
        total += 1
        right += (a.forecast - b.forecast) * gap > 0
    return right / total if total else 0.0


def run_trade_backtest(
    seasons: Iterable[LeagueSeason],
    stats_for: Callable[[LeagueSeason], SeasonStats],
    *,
    part: str | None = None,
    news: News = News.RESULTS,
) -> TradeBacktest:
    """``stats_for``: the season's games in each league's scoring. ``part``: ``tune``
    or ``test`` for one part of the split (``None``: both); sealed leagues never."""
    out = TradeBacktest()
    for season in seasons:
        key = _ByLeague(season.league_hash)
        if is_sealed(key):
            out.skip("sealed")
            continue
        if part is not None and in_tune_part(key) != (part == "tune"):
            out.skip("other part")
            continue
        if season.best_ball:
            out.skip("best ball")
            continue
        try:
            check_season(season, stats_for(season), news, out)
        except ValueError:
            out.skip("season can't be read")
    return out


@dataclass(frozen=True)
class _ByLeague:
    draft_hash: str


def check_season(season: LeagueSeason, stats: SeasonStats, news: News, out: TradeBacktest) -> None:
    data, moves = season_input(season, stats.positions)
    regular = int(season.settings.get("playoff_week_start", 15)) - 1
    regular_data = SeasonData(
        data.seats,
        data.positions,
        {w: r for w, r in data.rosters.items() if w <= regular},
        data.points,
        data.replacement,
    )
    knowledge = Knowledge(stats, news=news)
    cap = sum(1 for p in season.roster_positions if p not in NOT_ROSTER)
    for move in moves:
        if move.kind is not MoveKind.TRADE:
            continue
        check = _check_trade(season, regular_data, regular, cap, knowledge, move)
        if isinstance(check, str):
            out.skip(check)
        else:
            out.trades.append(check)


def _check_trade(
    season: LeagueSeason,
    data: SeasonData,
    regular: int,
    cap: int,
    knowledge: Knowledge,
    move: Move,
) -> TradeCheck | str:
    grade = grade_move(data, move)
    firsts = {s.first_week for s in grade.sides}
    if len(firsts) != 1 or None in firsts:
        return "trade not seen in both rosters"
    week = min(w for w in firsts if w is not None)
    if regular - week + 1 < MIN_WEEKS_LEFT:
        return "too late in the season"
    rosters = data.rosters[week]
    league = TradeLeague(
        week=week,
        regular_weeks=regular,
        playoff_teams=2,
        playoff_weeks=0,
        seats=lineup_seats(season.roster_positions),
        roster_cap=cap,
        players={},
        teams=tuple(TradeTeam(str(t), f"Team {t}", tuple(sorted(r))) for t, r in rosters.items()),
        free=frozenset(),
    )
    points = PlayerPoints(league, knowledge)
    sides = []
    for side, graded in zip(move.sides, grade.sides, strict=True):
        forecast = sum(points.of(p) for p in side.gets) - sum(points.of(p) for p in side.gives)
        sides.append(SideCheck(season.league_hash, week, graded.weeks, forecast, graded.gain))
    return TradeCheck((sides[0], sides[1]))
