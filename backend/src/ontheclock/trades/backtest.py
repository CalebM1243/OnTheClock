"""Does the trade analyzer foresee what real trades did? (docs/TRADES.md)

For every completed two-team trade in crawled league seasons (``sleeper seasons``),
both sides are looked at from the week the trade first shows in the rosters:

* **Forecasts**, with only what was known when the trade was made
  (:class:`~ontheclock.waivers.knowledge.Knowledge`: the preseason projection and the
  games before that week, the schedule), over the regular-season weeks left:
  ``lineup``, the change in best-lineup points (:class:`~ontheclock.trades.lineup.
  Lineups`), which is what the page shows; ``sum``, the players' expected points added
  up, gets minus gives; and ``blend``, the number the page showed before 23 Dec 2026
  and the finder still chooses by (lineup + :data:`~ontheclock.trades.analysis.
  SUM_WEIGHT` x sum).
* **Real**: what the trade really did over the same weeks, by lineups a manager could
  have set (:func:`ontheclock.trades.payoff.payoff`: each week the rosters with and
  without the trade start the best lineup by that week's estimate, real points). The
  report card's figure (:func:`ontheclock.transactions.grade.grade_move`: lineups set
  in hindsight, rosters of different sizes) is kept as ``card``: it reads about 2 points
  a week too hard on the side giving more players, because managers' started lineups
  capture almost none of the hindsight points.

The measure is how well each forecast tracks the real result: the correlation across
trade sides, how often it names the side that really gained more (trades whose real
gap is under :data:`CLEAR_WINNER` points are left out of that rate), and for the side
giving more players how far the shown number is from real. Settings were chosen on the
tune part of the split; the test part is the reported number (docs/TRADES.md).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.sealed import in_tune_part, is_left_out
from ontheclock.trades.analysis import SUM_WEIGHT, confidence
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.payoff import payoff
from ontheclock.trades.points import PlayerPoints
from ontheclock.transactions.grade import Move, MoveKind, SeasonData, grade_move
from ontheclock.transactions.season import season_input
from ontheclock.waivers.form import FormWeights
from ontheclock.waivers.knowledge import Knowledge, News
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.replay import NOT_ROSTER, lineup_seats
from ontheclock.waivers.stats import SeasonStats

MIN_WEEKS_LEFT = 2
"""A trade made with fewer regular-season weeks left than this is left out: its result
is mostly one week's luck."""
FORECASTS = ("lineup", "sum", "blend")
CONFIDENCE_CHECKS = (0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.90)
"""Lower bounds of the groups of shown confidence that :func:`calibration` checks."""
CLEAR_WINNER = 5.0
"""Real point gaps under this count as no clear winner (left out of the winner rate)."""


@dataclass(frozen=True)
class SideCheck:
    league: str
    week: int
    weeks: int
    """Weeks the forecasts add up."""
    lineup: float
    sum: float
    real: float
    """Real points over ``weeks``, by lineups set from the estimate known at the time."""
    card: float = 0.0
    """The report card's figure for the same trade (hindsight lineups), kept to compare."""
    players: int = 2
    """Players who changed teams in the trade, both sides together."""
    best: str = ""
    """The player this side got who was expected to score most (``""``: got none)."""
    gave: int = 0
    """Players this side gave."""
    got: int = 0
    """Players this side got."""

    @property
    def blend(self) -> float:
        return self.lineup + SUM_WEIGHT * self.sum


@dataclass(frozen=True)
class TradeCheck:
    sides: tuple[SideCheck, SideCheck]
    picks: int = 0
    """Future draft picks traded along with the players."""

    @property
    def confidence(self) -> float:
        """The confidence the page would have shown for the side ahead."""
        a, b = self.sides
        return confidence(a.lineup - b.lineup, a.weeks, a.players)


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
        for name in FORECASTS:
            guess = [getattr(s, name) for s in sides]
            lines.append(
                f"{name:6s} correlation with real {pearson(guess, real):+.3f}, "
                f"winner right {winner_rate(self.trades, name):.1%}"
            )
        bands = ", ".join(
            f"{floor:.0%}+: {rate:.0%} of {n}" for floor, n, rate in calibration(self.trades)
        )
        lines.append(f"lineup favoured side right, by confidence shown: {bands}")
        card = [s.card for s in sides]
        lines.append(
            f"report card (hindsight lineups) correlation with lineup "
            f"{pearson([s.lineup for s in sides], card):+.3f}; "
            f"lineup winner right by it {winner_rate(self.trades, 'lineup', 'card'):.1%}"
        )
        for name in ("lineup", "blend"):
            for judge in ("real", "card"):
                lines.append(
                    f"uneven trades, side giving more players: mean of ({judge} - {name}) "
                    f"{_giver_gap(self.trades, name, judge)}"
                )
        return "\n".join(lines)


def _giver_gap(trades: Sequence[TradeCheck], name: str, judge: str) -> str:
    """Mean of (judge - forecast), points a week, for the side giving more players in
    trades where one side gave more; a negative number is a forecast that is too high."""
    gaps = []
    for trade in trades:
        a, b = trade.sides
        if a.gave == b.gave:
            continue
        side = a if a.gave > b.gave else b
        gaps.append((getattr(side, judge) - getattr(side, name)) / max(side.weeks, 1))
    if not gaps:
        return "n/a (no uneven trades)"
    return f"{sum(gaps) / len(gaps):+.2f} over {len(gaps)} trades"


def calibration(trades: Sequence[TradeCheck]) -> list[tuple[float, int, float]]:
    """The page's confidence, checked. For each :data:`CONFIDENCE_CHECKS` group of the
    confidence shown: its floor, the trades with a clear real winner in it, and the share
    whose real winner the lineup change favoured (close to the group's own rates when honest)."""
    right = dict.fromkeys(CONFIDENCE_CHECKS, 0)
    total = dict.fromkeys(CONFIDENCE_CHECKS, 0)
    for trade in trades:
        a, b = trade.sides
        gap = a.real - b.real
        if abs(gap) < CLEAR_WINNER:
            continue
        floor = max(f for f in CONFIDENCE_CHECKS if trade.confidence >= f)
        total[floor] += 1
        right[floor] += (a.lineup - b.lineup) * gap > 0
    return [(f, total[f], right[f] / total[f] if total[f] else 0.0) for f in CONFIDENCE_CHECKS]


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    return 0.0 if sxx == 0 or syy == 0 else sxy / math.sqrt(sxx * syy)


def winner_rate(trades: Sequence[TradeCheck], name: str = "lineup", judge: str = "real") -> float:
    """Share of trades with a clear winner by ``judge`` (``real`` or ``card``) whose
    winner the forecast named."""
    right = total = 0
    for trade in trades:
        a, b = trade.sides
        gap = getattr(a, judge) - getattr(b, judge)
        if abs(gap) < CLEAR_WINNER:
            continue
        total += 1
        right += (getattr(a, name) - getattr(b, name)) * gap > 0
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
        if is_left_out(season.season, season.league_hash):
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


def check_season(
    season: LeagueSeason,
    stats: SeasonStats,
    news: News,
    out: TradeBacktest,
    form_weights: Mapping[Position, FormWeights] | None = None,
) -> None:
    data, moves = season_input(season, stats.positions)
    regular = int(season.settings.get("playoff_week_start", 15)) - 1
    regular_data = SeasonData(
        data.seats,
        data.positions,
        {w: r for w, r in data.rosters.items() if w <= regular},
        data.points,
        data.replacement,
    )
    knowledge = Knowledge(stats, news=news, form_weights=form_weights)
    cap = sum(1 for p in season.roster_positions if p not in NOT_ROSTER)
    for move in moves:
        if move.kind is not MoveKind.TRADE:
            continue
        check = _check_trade(season, regular_data, regular, cap, knowledge, stats, move)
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
    stats: SeasonStats,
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
    before = {s.team: (rosters.get(s.team, frozenset()) - s.gets) | s.gives for s in move.sides}
    on_teams = frozenset(p for r in rosters.values() for p in r) | frozenset(
        p for r in before.values() for p in r
    )
    league = TradeLeague(
        week=week,
        regular_weeks=regular,
        playoff_teams=2,
        playoff_weeks=0,
        seats=lineup_seats(season.roster_positions),
        roster_cap=cap,
        players={},
        teams=tuple(
            TradeTeam(str(t), f"Team {t}", tuple(sorted(before.get(t, r))))
            for t, r in sorted(rosters.items())
        ),
        free=frozenset(stats.positions) - on_teams,
    )
    league = replace(league, players=_players(league, stats, knowledge))
    points = PlayerPoints(league, knowledge)
    lineups = Lineups(points, stats.positions)
    sides = []
    players = sum(len(s.gets) for s in move.sides)
    for side, graded in zip(move.sides, grade.sides, strict=True):
        start = before[side.team]
        after, _dropped = lineups.fit((start - side.gives) | side.gets, max(cap, len(start)))
        lineup = lineups.points(after) - lineups.points(start)
        kept = (start - side.gives) | side.gets
        real = payoff(league, stats, knowledge.per_game, start, kept - frozenset(_dropped))
        added = sum(points.of(p) for p in side.gets) - sum(points.of(p) for p in side.gives)
        best = max(sorted(side.gets), key=points.of, default="")
        sides.append(
            SideCheck(
                season.league_hash,
                week,
                points.window(),
                lineup,
                added,
                real * points.window(),
                graded.gain,
                players,
                best,
                len(side.gives),
                len(side.gets),
            )
        )
    return TradeCheck((sides[0], sides[1]), move.picks)


FREE_PER_POSITION = 30
"""Free agents kept at each position for the wire of :func:`payoff`: the best by the
estimate for the trade week (the wire is the best ten, week by week)."""


def _players(
    league: TradeLeague, stats: SeasonStats, knowledge: Knowledge
) -> dict[str, LivePlayer]:
    """Positions (all :func:`payoff` reads) of everyone on a team and the best free
    agents at each position, free as of the trade week."""
    best: dict[Position, list[tuple[float, str]]] = {}
    for player in league.free:
        best.setdefault(stats.positions[player], []).append(
            (knowledge.per_game(player, league.week), player)
        )
    keep = {
        p for found in best.values() for _, p in sorted(found, reverse=True)[:FREE_PER_POSITION]
    }
    rostered = {p for team in league.teams for p in team.players}
    return {
        p: LivePlayer(p, p, stats.positions[p], None, None, 0.0, stats.preseason.get(p, 0.0))
        for p in sorted((keep | rostered) & stats.positions.keys())
    }
