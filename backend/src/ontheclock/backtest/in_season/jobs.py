"""One league's share of each stage of the in-season run, as plain rows that can be
saved and read back. Nothing here adds anything up."""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from ontheclock.backtest.in_season.inputs import PAGE, VERDICT, WEIGHTS, Season
from ontheclock.backtest.whole_attention import COMPETITIVE, WEEKS, behaviour, is_in
from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.trades.backtest import TradeBacktest, TradeCheck, check_season
from ontheclock.trades.finder import Idea, find_trades, random_lookalike
from ontheclock.trades.finder_backtest import (
    Past,
    decision_points,
    paid,
    regular_weeks,
    usable,
)
from ontheclock.trades.league import TradeLeague
from ontheclock.waivers.backtest import (
    REAL,
    SeatResult,
    WaiverBacktestConfig,
    run_waiver_backtest,
)
from ontheclock.waivers.cli import _StatsCache
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Knowledge, News
from ontheclock.waivers.replay import Claim, SeatView, Strategy
from ontheclock.waivers.strategies import DoNothing, SimpleRule
from ontheclock.waivers.stream_replay import StreamingHelper
from ontheclock.waivers.swapped import SwappedKnowledge

SEATS_PER_LEAGUE = 2
SEED = 0
OTHER_FLOOR = 10.0
"""The claim floor before issue #506; the code's own is compared with it."""
LOWER_FLOOR = 5.0
"""... and while the code's own is still that one, a lower one is."""


def seed_of(league: str, *more: object) -> int:
    """A league's own seed, so its draws don't depend on which leagues came before."""
    return zlib.crc32(":".join([str(SEED), league, *map(str, more)]).encode())


# ------------------------------------------------------------------ waivers


@dataclass
class DummyHelper:
    """The helper reading every player's numbers under another's name."""

    base: Helper
    name: str = "dummy"

    def claims(self, view: SeatView) -> Any:
        knowledge = view.knowledge
        if not isinstance(knowledge, Knowledge):
            raise TypeError("the dummy runs only in the backtest")
        swapped = SwappedKnowledge(knowledge, per_game_too=False)
        claims: list[Claim] = list(self.base.claims(replace(view, knowledge=swapped)))
        return claims


@dataclass
class Uncorrected:
    """The helper without the kicker and defense correction (issue #605) in its claims."""

    base: Helper
    name: str = "nofix"
    _read: dict[int, tuple[Knowledge, Knowledge]] = field(default_factory=dict)

    def claims(self, view: SeatView) -> Any:
        knowledge = view.knowledge
        if not isinstance(knowledge, Knowledge):
            raise TypeError("runs only in the backtest")
        if id(knowledge) not in self._read:
            plain = replace(knowledge, correct_kickers=False, _cache={})
            self._read[id(knowledge)] = (knowledge, plain)  # holds the first, so ids stay
        return self.base.claims(replace(view, knowledge=self._read[id(knowledge)][1]))


def floor_arm() -> tuple[float, Helper]:
    """The floor the code's own helper is compared with, and the helper using it."""
    other = LOWER_FLOOR if Helper().min_gain == OTHER_FLOOR else OTHER_FLOOR
    return other, Helper(name="floor", min_gain=other)


def _strategies(weights: str, season: Season) -> list[Strategy]:
    found: list[Strategy] = [Helper(), DoNothing(), SimpleRule()]
    if weights == VERDICT:  # the dummy and the reported-only arms
        found += [
            DummyHelper(Helper()),
            floor_arm()[1],
            StreamingHelper(season.lines),
            Helper(name="olddrop", hold_ties=False),
            Uncorrected(Helper()),
        ]
    return found


def waiver_rows(
    league: LeagueSeason, season: Season, stats: _StatsCache, leg_offset: int, *, sealed: bool
) -> dict[str, Any]:
    """Each chosen seat's points a week by player, for every arm and both weight sets."""
    out: dict[str, Any] = {}
    for weights, table in WEIGHTS.items():
        config = WaiverBacktestConfig(
            part="test" if sealed else "tune",
            news=News.REPORTS,
            seats_per_league=SEATS_PER_LEAGUE,
            leg_offset=leg_offset,
            seed=seed_of(league.league_hash),
            second_look=True,
            form_weights=table,
        )
        looked = run_waiver_backtest(
            [league], stats, _strategies(weights, season), config, season.reports
        )
        if not looked.results:
            return {"skipped": next(iter(looked.skipped), "no seats")}
        once = run_waiver_backtest(
            [league],
            stats,
            [Helper(name="nolook")],
            replace(config, second_look=False),
            season.reports,
        )
        out[weights] = [
            _seat(a, b, _competitive(league, a.seat, season, stats), regular_weeks(league) - WEEKS)
            for a, b in zip(looked.results, once.results, strict=True)
        ]
    return out


def _competitive(league: LeagueSeason, seat: int, season: Season, stats: _StatsCache) -> bool:
    """Is this team's manager in the headline group of
    :mod:`ontheclock.backtest.whole_attention`?"""
    positions = stats(league).positions
    signals = behaviour(league, seat, season.reports, positions, regular_weeks(league))
    return is_in(signals, COMPETITIVE)


def _seat(looked: SeatResult, once: SeatResult, competitive: bool, late: int) -> dict[str, Any]:
    if looked.seat != once.seat:  # both runs draw with the same seed
        raise RuntimeError("the two waiver runs chose different seats")
    seasons = {**looked.seasons, "nolook": once.seasons["nolook"]}
    positions = {**looked.positions, **once.positions}
    return {
        "seat": looked.seat,
        "active": looked.active,
        "competitive": competitive,
        # points a week over the weeks no manager was judged on, the last ``late``
        "late": {
            name: sum(seasons[name].points[-late:]) / len(seasons[name].points[-late:])
            for name in ("real", "nothing", "helper")
            if late > 0
        },
        "arms": {
            name: {p: x / len(s.points) for p, x in sorted(s.started.items())}
            for name, s in seasons.items()
        },
        # what the ranges need: how often each player started, and where he plays
        "weeks": len(looked.seasons[REAL].points),
        "starts": {name: dict(sorted(s.starts.items())) for name, s in seasons.items()},
        "positions": {p: position.value for p, position in sorted(positions.items())},
    }


# -------------------------------------------------------------- trade ideas


def idea_rows(league: LeagueSeason, season: Season, stats: _StatsCache) -> dict[str, Any]:
    """Each decision week looked at: the first idea's real gain, and for the verdict
    weights the random look-alike trade's and the dummy finder's."""
    if not usable(league, season.year):
        return {"skipped": "not a redraft league of 8 to 14 teams"}
    scored = stats(league)
    out: dict[str, Any] = {}
    for weights, table in WEIGHTS.items():
        found = []
        for when, past, team in decision_points(league, scored, season.preseason, table):
            row: dict[str, Any] = {"week": when.week}
            ideas = find_trades(when, team)
            row["idea"] = _paid(when, past, ideas[0]) if ideas else None
            if weights == VERDICT:
                rng = np.random.default_rng(seed_of(league.league_hash, when.week, "random"))
                chosen = random_lookalike(when, team, rng)
                row["random"] = None if chosen is None else _paid(when, past, chosen)
                blind = replace(when, outlook=SwappedKnowledge(past.knowledge, per_game_too=True))
                swapped = find_trades(blind, team)
                row["dummy"] = _paid(blind, past, swapped[0]) if swapped else None
            found.append(row)
        out[weights] = found
    return out


def _paid(league: TradeLeague, past: Past, idea: Idea) -> dict[str, Any]:
    mine, theirs = paid(league, past, idea)
    weeks = range(league.week, league.regular_weeks + 1)

    def best(players: tuple[str, ...]) -> str:
        return max(
            sorted(players),
            key=lambda p: sum(past.knowledge.outlook(p, w, league.week) for w in weeks),
            default="",
        )

    return {"mine": mine, "theirs": theirs, "give": best(idea.gives), "get": best(idea.gets)}


# ------------------------------------------------------------- real trades


ODD_POINTS = 300.0
"""A real manager averaging more points a week than this plays in a league with odd
scoring, which would outweigh hundreds of others: its league is left out of every
question (the waiver questions by the real arm's points, the trade questions by the
team's weekly points)."""


def odd_scoring(league: LeagueSeason) -> bool:
    """Whether some team averaged over :data:`ODD_POINTS` a week before the playoffs."""
    regular = int(league.settings.get("playoff_week_start", 15)) - 1
    totals: dict[int, list[float]] = {}
    for week in league.weeks:
        if week.week <= regular:
            for team in week.teams:
                if team.points is not None:
                    totals.setdefault(team.roster_id, []).append(team.points)
    return any(sum(x) / len(x) > ODD_POINTS for x in totals.values())


def trade_rows(league: LeagueSeason, season: Season, stats: _StatsCache) -> dict[str, Any]:
    """Each completed trade: the gaps between its two sides, forecast and real."""
    scored = stats(league)
    out: dict[str, Any] = {"kind": str(league.kind), "odd": odd_scoring(league)}
    for weights, table in WEIGHTS.items():
        found = TradeBacktest()
        try:
            # Trades were always measured on results news: there are no reports for them.
            check_season(league, scored, News.RESULTS, found, table)
        except ValueError:
            return {"skipped": "season can't be read"}
        out[weights] = [_trade(t) for t in found.trades]
    return out


def _trade(trade: TradeCheck) -> dict[str, Any]:
    a, b = trade.sides
    return {
        "picks": trade.picks,
        "weeks": a.weeks,
        "players": a.players,
        "lineup": a.lineup - b.lineup,
        "sum": a.sum - b.sum,
        "blend": a.blend - b.blend,
        "real": a.real - b.real,
        "card": a.card - b.card,
        "a": a.best,
        "b": b.best,
    }


__all__ = ["ODD_POINTS", "PAGE", "REAL", "VERDICT", "idea_rows", "trade_rows", "waiver_rows"]
