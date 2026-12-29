"""Each team's playoff and title odds as they stood after each week of a season.

The odds after week ``w`` use only what was known then: the points scored in weeks
``1..w`` (so every result and every record so far) and the league's schedule, which a
platform publishes before the games. The weeks still to play are drawn from a model of
each team's scoring, many times over, and every draw is seeded and played out the way
the league does it (:mod:`ontheclock.backtest.season`: wins, then points, division
winners first, the median game, the bracket and its re-seeding).

**Scoring model.** A team's weekly points are normal around its own average so far,
pulled toward the league's average by :data:`PRIOR_WEEKS` weeks of pseudo-evidence (one
good week says little about a team), with a spread shared by the league: the spread of
the teams' weekly points around their own averages, blended with a prior of
:data:`PRIOR_SPREAD` of the league average until there are enough weeks to trust.
There are no rest-of-season projections here on purpose: only the points are known
time-safely for a past season, so the same code measures itself on real seasons
(:mod:`ontheclock.playoffodds.calibrate`).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ontheclock.backtest.season import (
    SeasonFormat,
    champion,
    division_winners_first,
    round_robin,
)

__all__ = [
    "PRIOR_SPREAD",
    "PRIOR_WEEKS",
    "SIMULATIONS",
    "GameChance",
    "SeasonGames",
    "TeamOdds",
    "chances_ahead",
    "odds_after",
    "odds_by_week",
    "play_out",
    "swing_weeks",
]

PRIOR_WEEKS = 8.0
"""Weeks of league-average scoring blended into every team's own average."""

PRIOR_SPREAD = 0.25
"""Prior weekly spread, as a share of the league's average team score."""

MEAN_SPREAD = 1.0
"""Scale of the uncertainty of each team's true level (1: the posterior spread of the
shrunk average; 0: the average is taken as known)."""

SIMULATIONS = 400
"""Seasons played out for each week's odds."""

SPREAD_SCALE = 1.15
"""Widens the spread (real weeks are less steady than a normal draw)."""

_SPREAD_WEIGHT = 20.0
"""Team-weeks of evidence the prior spread counts for."""


@dataclass(frozen=True)
class SeasonGames:
    """A season's games: points per team and week, and who played whom."""

    points: NDArray[np.float64]
    """Team (rows) by week (columns, the regular season then the playoffs). Weeks not
    played yet may hold anything, including NaN: they are never read."""
    opponent: NDArray[np.int64]
    """``opponent[w, t]``: team ``t``'s opponent in regular week ``w`` (columns of
    ``points``), -1 for a bye, -2 when the week's schedule is not known."""
    fmt: SeasonFormat

    def __post_init__(self) -> None:
        teams, weeks = self.points.shape
        if weeks < self.fmt.weeks:
            raise ValueError("not enough weeks of points for the playoffs")
        if self.opponent.shape != (self.fmt.regular_weeks, teams):
            raise ValueError("the schedule needs a row per regular week, a column per team")
        if self.fmt.divisions and len(self.fmt.divisions) != teams:
            raise ValueError("divisions must name one per team")

    @property
    def teams(self) -> int:
        return int(self.points.shape[0])


@dataclass(frozen=True)
class TeamOdds:
    playoffs: float
    """Share of simulated seasons in which the team made the playoffs."""
    title: float
    """Share in which it won the title."""
    places: tuple[float, ...] = ()
    """Share in which it ended the regular season 1st, 2nd and so on, by the playoff
    seeding (a division's winner first)."""


def _model(points: NDArray[np.float64]) -> tuple[NDArray[np.float64], float]:
    """Each team's expected weekly score and the league's spread, from ``points``
    (teams by played weeks)."""
    teams, weeks = points.shape
    league = float(points.mean())
    own = points.mean(axis=1)
    mean = (own * weeks + league * PRIOR_WEEKS) / (weeks + PRIOR_WEEKS)
    prior = (PRIOR_SPREAD * league) ** 2
    if weeks >= 2:
        residual = float(((points - own[:, None]) ** 2).sum()) / (teams * (weeks - 1))
        evidence = teams * (weeks - 1)
    else:
        residual, evidence = prior, 0
    variance = (residual * evidence + prior * _SPREAD_WEIGHT) / (evidence + _SPREAD_WEIGHT)
    return mean, SPREAD_SCALE * float(np.sqrt(variance))


def _wins(
    scored: NDArray[np.float64], opponent: NDArray[np.int64], median_game: bool
) -> NDArray[np.float64]:
    """Wins per sim and team over the weeks of ``scored`` (sims, teams, weeks) and
    ``opponent`` (sims or 1, weeks, teams): a tie is half a win; a negative opponent (a
    bye, or a past week whose pairing was never read) is no game and no win; with
    ``median_game`` a score above the league median is one more."""
    sims, teams, weeks = scored.shape
    wins = np.zeros((sims, teams))
    for w in range(weeks):
        opp = opponent[:, w, :]
        mine = scored[:, :, w]
        theirs = np.take_along_axis(mine, np.broadcast_to(np.maximum(opp, 0), mine.shape), axis=1)
        played = np.broadcast_to(opp >= 0, mine.shape)
        wins += np.where(played, (mine > theirs) + 0.5 * (mine == theirs), 0.0)
    if median_game and weeks:
        median = np.median(scored, axis=1, keepdims=True)
        wins += ((scored > median) + 0.5 * (scored == median)).sum(axis=2)
    return wins


def odds_after(
    games: SeasonGames,
    week: int,
    *,
    sims: int = SIMULATIONS,
    seed: int = 0,
) -> list[TeamOdds]:
    """Every team's odds once ``week`` weeks are played, from the first ``week``
    columns of ``games.points`` and ``games.opponent`` alone."""
    fmt = games.fmt
    if not 1 <= week <= fmt.weeks:
        raise ValueError(f"week must be 1 to {fmt.weeks}")
    teams = games.teams
    rng = np.random.default_rng([seed, week])
    known = games.points[:, :week]
    total = fmt.weeks
    mean, spread = _model(known)
    # A team's true level is itself uncertain after a few weeks: each season drawn gets
    # its own level per team (the posterior spread of the shrunk average), so a run of
    # luck carries through the season instead of averaging out week by week.
    level_spread = MEAN_SPREAD * spread / np.sqrt(week + PRIOR_WEEKS)
    level = rng.normal(mean[None, :], level_spread, size=(sims, teams))
    drawn = rng.normal(level[:, :, None], spread, size=(sims, teams, total - week))
    # A team's points can't go below zero in the odds (rare, and it keeps the draw sane).
    scored = np.concatenate(
        [np.broadcast_to(known, (sims, teams, week)), np.maximum(drawn, 0.0)], axis=2
    )
    regular = fmt.regular_weeks
    # Schedules: the real one where known, a random round-robin where not.
    opponent = np.broadcast_to(games.opponent, (sims, regular, teams)).copy()
    for w in range(week, regular):
        if (games.opponent[w] == -2).any():
            for s in range(sims):
                opponent[s, w] = round_robin(teams, 1, rng)[0]
    made, won, placed = play_out(scored, opponent, fmt)
    return [
        TeamOdds(
            round(float(made[t]) / sims, 4),
            round(float(won[t]) / sims, 4),
            tuple(round(float(count) / sims, 3) for count in placed[t]),
        )
        for t in range(teams)
    ]


@dataclass(frozen=True)
class GameChance:
    """One team's side of a regular-season game still to play."""

    week: int
    """The week (1-based column of ``SeasonGames.points``)."""
    team: int
    """Row of the team."""
    opponent: int
    """Row of its opponent."""
    chance: float
    """Chance that ``team`` outscores ``opponent``."""


def chances_ahead(games: SeasonGames, week: int) -> list[GameChance]:
    """Each team's chance in every regular-season game after ``week`` weeks, from the first
    ``week`` columns of ``games.points`` and the schedule alone.

    The model of :func:`odds_after` in closed form (no draws): the difference of two teams'
    scores is normal, with each side's uncertain level and its weekly spread. A bye has no
    entry, and a week whose pairings aren't all known is left out."""
    fmt = games.fmt
    if not 1 <= week <= fmt.weeks:
        raise ValueError(f"week must be 1 to {fmt.weeks}")
    mean, spread = _model(games.points[:, :week])
    level_spread = MEAN_SPREAD * spread / np.sqrt(week + PRIOR_WEEKS)
    # The standard deviation of the difference of two scores.
    scale = math.sqrt(2 * float(level_spread**2 + spread**2))
    found: list[GameChance] = []
    for w in range(week, fmt.regular_weeks):
        row = games.opponent[w]
        if (row == -2).any():
            continue
        for team, other in enumerate(row):
            if other < 0:
                continue
            gap = float(mean[team] - mean[other])
            # A league that has scored nothing but equal numbers has no spread at all.
            z = gap / scale if scale else math.copysign(math.inf, gap) if gap else 0.0
            chance = 0.5 * (1 + math.erf(z / math.sqrt(2)))
            found.append(GameChance(w + 1, team, int(other), chance))
    return found


def play_out(
    scored: NDArray[np.float64], opponent: NDArray[np.int64], fmt: SeasonFormat
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """Play out simulated seasons: per team, in how many of them it made the playoffs
    and won the title, and (teams by places) in how many it was seeded at each place.

    ``scored``: points by sim, team and week (``fmt.weeks`` weeks, the regular season
    then the playoffs). ``opponent``: by sim, regular week and team, the opponent's
    index or -1 for no game (a bye). Seeded by wins, then points, then team index, each
    division's winner first; the bracket as :func:`~ontheclock.backtest.season.champion`
    plays it."""
    sims, teams, _ = scored.shape
    regular = fmt.regular_weeks
    wins = _wins(scored[:, :, :regular], opponent, fmt.median_game)
    made = np.zeros(teams)
    won = np.zeros(teams)
    placed = np.zeros((teams, teams))
    points_in = scored[:, :, :regular].sum(axis=2)
    key = wins * 1e5 + points_in - np.arange(teams)[None, :] * 1e-6
    order = np.argsort(-key, axis=1)
    for s in range(sims):
        seeded = [int(t) for t in order[s]]
        if fmt.divisions:
            seeded = division_winners_first(seeded, fmt.divisions)
        made[seeded[: fmt.playoff_teams]] += 1
        won[champion(scored[s], seeded, fmt)] += 1
        placed[seeded, np.arange(teams)] += 1
    return made, won, placed


def odds_by_week(
    games: SeasonGames, weeks: Sequence[int], *, sims: int = SIMULATIONS, seed: int = 0
) -> dict[int, list[TeamOdds]]:
    """:func:`odds_after` for each of ``weeks``."""
    return {w: odds_after(games, w, sims=sims, seed=seed) for w in weeks}


def swing_weeks(
    playoffs: Sequence[Sequence[float]], *, count: int = 3
) -> list[tuple[int, int, float]]:
    """The biggest one-week changes of playoff odds, one per team: ``(team, week,
    change)`` for the ``count`` largest by size, where ``playoffs[team][i]`` is the odds
    after week ``i + 1`` and the change is into that week (the first week has none)."""
    best: dict[int, tuple[int, int, float]] = {}
    for team, odds in enumerate(playoffs):
        for i in range(1, len(odds)):
            change = round(float(odds[i]) - float(odds[i - 1]), 4)
            if change and (team not in best or abs(change) > abs(best[team][2])):
                best[team] = (team, i + 1, change)
    found = sorted(best.values(), key=lambda item: (-abs(item[2]), item[1], item[0]))
    return found[:count]
