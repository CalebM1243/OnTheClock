"""Head-to-head seasons from weekly points: weekly wins, playoffs and titles.

A team's season points say how good its roster was; a fantasy season is won head to
head. Given every team's points in every week (the same wire lineups the backtest
scores), this module plays the league's season many times over random schedules,
because the corpus does not keep the real one:

* **Weekly win rate**: over the regular season, the share of the league's other teams
  the team outscored each week (all-play). It needs no schedule.
* **Playoffs**: for each of :data:`SCHEDULES` random round-robin schedules, teams are
  seeded by wins (a tied week is half a win), then by points scored; the top
  :attr:`SeasonFormat.playoff_teams` make it.
* **Title**: single-game playoff rounds on the real points of the weeks after the
  regular season, in Sleeper's fixed bracket. Six teams: seeds 1 and 2 rest a week
  while 4 plays 5 and 3 plays 6; then 1 plays the winner of 4-5 and 2 the winner of
  3-6. Four teams: 1 plays 4 and 2 plays 3. Then the final. A tied game goes to the
  higher seed.

The corpus keeps no playoff settings, so :meth:`SeasonFormat.for_league` uses the
common defaults: six playoff teams in leagues of ten or more, four otherwise, and the
last :data:`PLAYOFF_WEEKS` weeks of the data as playoff weeks. Every team, the
replayed seat and the real managers alike, plays by the same rules on the same
schedules, so the advice and the manager it replaces are compared on equal terms.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

__all__ = [
    "PLAYOFF_WEEKS",
    "SCHEDULES",
    "SeasonFormat",
    "SeasonOdds",
    "all_play",
    "champion",
    "round_robin",
    "season_odds",
    "seeds",
]

SCHEDULES = 400
"""Random schedules a league's season is played over (the title rate of one seat moves
by about a point between runs at this count)."""

PLAYOFF_WEEKS = 3
"""Weeks at the end of the data kept for the playoffs (six teams need three rounds;
four teams use the first two)."""

Points = NDArray[np.float64]
"""Points per team (rows) and week (columns)."""


@dataclass(frozen=True)
class SeasonFormat:
    regular_weeks: int
    playoff_teams: int

    def __post_init__(self) -> None:
        if self.regular_weeks < 1:
            raise ValueError("a season needs at least one regular week")
        if self.playoff_teams not in (4, 6):
            raise ValueError("playoffs take 4 or 6 teams")

    @classmethod
    def for_league(cls, teams: int, weeks: int) -> SeasonFormat | None:
        """The defaults for a league of ``teams`` with ``weeks`` weeks of points, or
        ``None`` when there are too few of either for a season with playoffs."""
        playoff_teams = 6 if teams >= 10 else 4
        if teams <= playoff_teams or weeks <= PLAYOFF_WEEKS:
            return None
        return cls(regular_weeks=weeks - PLAYOFF_WEEKS, playoff_teams=playoff_teams)


@dataclass(frozen=True)
class SeasonOdds:
    win_rate: float
    """All-play share of weekly games won in the regular season (a tie is half)."""
    playoffs: float
    """Share of schedules in which the team made the playoffs."""
    title: float
    """Share of schedules in which the team won the title."""


def round_robin(teams: int, weeks: int, rng: np.random.Generator) -> NDArray[np.int64]:
    """A random schedule: ``out[w, t]`` is team ``t``'s opponent in week ``w``, or -1
    for a bye (an odd number of teams). Every team meets every other once before any
    pairing repeats (the circle method on a random order, from a random week)."""
    n = teams + teams % 2
    order = rng.permutation(n)
    shift = int(rng.integers(0, n - 1))
    out = np.full((weeks, teams), -1, dtype=np.int64)
    for w in range(weeks):
        k = (shift + w) % (n - 1)
        ring = np.concatenate(([order[0]], np.roll(order[1:], k)))
        for a in range(n // 2):
            x, y = int(ring[a]), int(ring[n - 1 - a])
            if x < teams and y < teams:
                out[w, x] = y
                out[w, y] = x
    return out


def all_play(points: Points, team: int, weeks: int) -> float:
    """Share of the other teams ``team`` outscored, averaged over the first ``weeks``
    weeks (a tie counts half)."""
    mine = points[team, :weeks]
    others = np.delete(points[:, :weeks], team, axis=0)
    if others.size == 0:
        return 0.0
    wins = (mine > others) + 0.5 * (mine == others)
    return float(wins.mean())


def seeds(points: Points, schedule: NDArray[np.int64], weeks: int) -> list[int]:
    """Teams in seed order after ``weeks`` regular weeks of ``schedule``: most wins
    first (a tie is half a win, a bye none), then most points, then lower index."""
    teams = points.shape[0]
    wins = np.zeros(teams)
    for w in range(weeks):
        opponent = schedule[w]
        played = opponent >= 0
        mine = points[:, w]
        theirs = np.where(played, points[np.maximum(opponent, 0), w], np.nan)
        wins += np.where(played, (mine > theirs) + 0.5 * (mine == theirs), 0.0)
    scored = points[:, :weeks].sum(axis=1)
    return sorted(range(teams), key=lambda t: (-wins[t], -scored[t], t))


def _game(points: Points, week: int, high: int, low: int) -> int:
    """The winner of a playoff game; a tie goes to the higher seed ``high``."""
    return high if points[high, week] >= points[low, week] else low


def champion(points: Points, seeded: list[int], fmt: SeasonFormat) -> int:
    """The winner of the playoffs among ``seeded`` (seed order), on the points of the
    weeks after the regular season."""
    week = fmt.regular_weeks
    s = seeded[: fmt.playoff_teams]
    if fmt.playoff_teams == 6:
        top, second = s[0], s[1]
        low_top = _game(points, week, s[3], s[4])
        low_second = _game(points, week, s[2], s[5])
        week += 1
    else:
        top, low_top, second, low_second = s[0], s[3], s[1], s[2]
    rank = {team: i for i, team in enumerate(seeded)}

    def game(w: int, a: int, b: int) -> int:
        high, low = sorted((a, b), key=rank.__getitem__)
        return _game(points, w, high, low)

    finalist = game(week, top, low_top)
    other = game(week, second, low_second)
    return game(week + 1, finalist, other)


def season_odds(
    points: Points,
    team: int,
    fmt: SeasonFormat,
    schedules: list[NDArray[np.int64]],
) -> SeasonOdds:
    """``team``'s weekly win rate, and its playoff and title shares over
    ``schedules`` (each from :func:`round_robin`)."""
    if points.shape[1] < fmt.regular_weeks + PLAYOFF_WEEKS - (fmt.playoff_teams == 4):
        raise ValueError("not enough weeks of points for the playoffs")
    made = won = 0
    for schedule in schedules:
        seeded = seeds(points, schedule, fmt.regular_weeks)
        if team in seeded[: fmt.playoff_teams]:
            made += 1
            won += champion(points, seeded, fmt) == team
    n = max(len(schedules), 1)
    return SeasonOdds(
        win_rate=round(all_play(points, team, fmt.regular_weeks), 4),
        playoffs=round(made / n, 4),
        title=round(won / n, 4),
    )
