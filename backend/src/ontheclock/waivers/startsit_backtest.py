"""Start/sit advice against the lineups real managers set, on completed league seasons.

For every seat and regular-season week, the advice sees only what the waiver
backtest's :class:`~ontheclock.waivers.knowledge.Knowledge` knows going into that week
(the preseason projection, results of earlier weeks, and in ``inactives`` mode the
week's own inactive list) and the players the team really held that week, and picks a
lineup the way the live page does (:func:`~ontheclock.waivers.startsit.start_sit`,
with the real manager's lineup as the set one, so ties keep it). Both lineups are then
scored with the week's real points in the league's scoring, the same way
:func:`~ontheclock.waivers.replay.real_season` scores the real one.

Only lineup choice differs: same roster, same week, same rivals. Differences are
taken seat by seat with intervals from resampling whole leagues, as in
:mod:`ontheclock.waivers.backtest`.

Known limits (also in docs/WAIVERS.md): the roster is the team's players as Sleeper
listed them when the week was scored, so a player picked up mid-week is a candidate
even if he was added after the games started, a small bias in the advice's favour; and
real managers also set lineups before injury news that Knowledge learns from the
results, so ``results`` news mode (no news from the week itself) is the fair one.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

import numpy as np

from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.waivers.backtest import (
    REAL,
    SeatResult,
    WaiverBacktestConfig,
    WaiverReport,
    _left_out,
    _reason,
)
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.replay import (
    EMPTY_SLOT,
    ReplayError,
    ReplayLeague,
    SeatSeason,
    _season,
    real_season,
)
from ontheclock.waivers.startsit import CONFIDENT_GAIN, start_sit
from ontheclock.waivers.stats import SeasonStats

ADVICE = "startsit"


def advised_season(
    league: ReplayLeague, seat: int, knowledge: Knowledge, keep_within: float = CONFIDENT_GAIN
) -> SeatSeason:
    """The seat's season with each week's lineup chosen by the start/sit advice from
    the players the team held that week. ``keep_within``: the real lineup is kept unless
    the advice expects at least this many more points (the page's "confident" floor)."""
    points: list[float] = []
    positions = league.stats.positions
    for week in league.weeks:
        team = league.team_week(seat, week)
        scored = league.stats.week_points(week)
        if team is None:
            points.append(0.0)
            continue
        roster = [p for p in team.players if p != EMPTY_SLOT]
        worth = {p: knowledge.expected(p, week) for p in roster}
        plan = start_sit(league.seats, roster, positions, worth, team.starters, keep_within)
        points.append(sum(scored.get(p, 0.0) for p in plan.starters))
    return _season(league, seat, ADVICE, points, {}, 0, 0)


def run_startsit_backtest(
    seasons: Iterable[LeagueSeason],
    stats_for: Callable[[LeagueSeason], SeasonStats],
    config: WaiverBacktestConfig,
) -> WaiverReport:
    report = WaiverReport(config, (ADVICE,))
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
        except (ReplayError, ValueError) as exc:
            report.skipped[_reason(exc)] += 1
            continue
        knowledge = Knowledge(stats, news=config.news)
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
            played = {
                REAL: real_season(league, seat),
                ADVICE: advised_season(league, seat, knowledge),
            }
            report.results.append(SeatResult(season.league_hash, seat, played))
    return report
