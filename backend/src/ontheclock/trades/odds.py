"""Playoff and title odds from now to the end of the season, by simulation.

Each simulated season plays the weeks left. A team's score in a week is its expected
best-lineup points (:class:`~ontheclock.trades.engine.Profile`) times a season-long
strength factor (projections are off by a few percent for a whole team, in the same
direction all year) plus the week's own spread. Regular-season games are played on a
random round-robin schedule of the weeks left (the real schedule isn't read), added to
the wins and points the teams already have; the top ``playoff_teams`` make the
playoffs and the same fixed bracket as the draft report's decides the title
(:func:`ontheclock.backtest.season.champion`).

Every random draw is made for all teams first and only then scaled by each team's
numbers, so "before" and "after" a trade see the very same weeks: the difference
between them is the trade, not luck. Division titles and a median game are not
modelled (the odds are a little off in leagues that use them).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ontheclock.backtest.season import SeasonFormat, champion, round_robin
from ontheclock.trades.engine import Profile
from ontheclock.trades.league import TradeLeague

SIMS = 2_000
SEASON_SPREAD = 0.07
"""Relative standard deviation of how good a team really is over the season."""
SCHEDULES = 200


@dataclass(frozen=True)
class Odds:
    playoffs: float
    title: float


def season_format(league: TradeLeague) -> SeasonFormat | None:
    """The league's season, or ``None`` when it has no playoffs a trade could change
    (fewer than two playoff teams, or fewer than two teams)."""
    teams = len(league.teams)
    playoff_teams = min(league.playoff_teams, teams)
    if playoff_teams < 2:
        return None
    return SeasonFormat(regular_weeks=league.regular_weeks, playoff_teams=playoff_teams)


def odds_available(league: TradeLeague) -> bool:
    return season_format(league) is not None and league.week <= league.last_week


def simulate_odds(
    league: TradeLeague,
    profiles: Mapping[str, Profile],
    *,
    sims: int = SIMS,
    seed: int = 0,
) -> dict[str, Odds]:
    """Playoff and title odds per team id. ``profiles`` has one entry per team of the
    league (the trade's two sides carrying their rosters after the trade)."""
    fmt = season_format(league)
    if fmt is None or league.week > league.last_week:
        raise ValueError("this league has no season left to simulate")
    teams = list(league.teams)
    ids = [t.team_id for t in teams]
    weeks = league.last_week - league.week + 1
    rng = np.random.default_rng(seed)
    # All draws first, in team order: the same for any set of profiles.
    strength = rng.standard_normal((sims, len(teams)))
    noise = rng.standard_normal((sims, len(teams), weeks))
    schedules = [
        round_robin(len(teams), max(0, fmt.regular_weeks - league.week + 1), rng)
        for _ in range(min(SCHEDULES, sims))
    ]
    mean = np.array([profiles[i].mean for i in ids])
    spread = np.array([profiles[i].spread for i in ids])
    factor = np.maximum(0.0, 1.0 + SEASON_SPREAD * strength)  # (sims, teams)
    weekly = np.maximum(
        0.0, mean[None, :, :] * factor[:, :, None] + spread[None, :, :] * noise
    )  # (sims, teams, weeks)
    wins0 = np.array([t.wins for t in teams])
    points0 = np.array([t.points_for for t in teams])
    regular_left = max(0, fmt.regular_weeks - league.week + 1)
    made = np.zeros(len(teams))
    won = np.zeros(len(teams))
    width = max(fmt.weeks, league.last_week)
    for s in range(sims):
        points = np.zeros((len(teams), width))
        points[:, league.week - 1 : league.week - 1 + weeks] = weekly[s]
        wins = wins0 + _wins(weekly[s][:, :regular_left], schedules[s % len(schedules)])
        scored = points0 + weekly[s][:, :regular_left].sum(axis=1)
        order = sorted(range(len(teams)), key=lambda t: (-wins[t], -scored[t], t))
        made[order[: fmt.playoff_teams]] += 1
        won[champion(points, order, fmt)] += 1
    return {i: Odds(float(made[k] / sims), float(won[k] / sims)) for k, i in enumerate(ids)}


def _wins(weekly: NDArray[np.float64], schedule: NDArray[np.int64]) -> NDArray[np.float64]:
    """Wins (a tie half) each team adds over the weeks of ``schedule``."""
    teams, left = weekly.shape
    wins = np.zeros(teams)
    for w in range(left):
        opponent = schedule[w]
        played = opponent >= 0
        theirs = weekly[np.maximum(opponent, 0), w]
        mine = weekly[:, w]
        wins += np.where(played, (mine > theirs) + 0.5 * (mine == theirs), 0.0)
    return wins
