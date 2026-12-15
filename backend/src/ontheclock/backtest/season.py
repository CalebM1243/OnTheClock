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
* **Title**: playoff rounds on the real points of the weeks after the regular season,
  in the fixed bracket Sleeper and ESPN use. Six teams: seeds 1 and 2 rest a week
  while 4 plays 5 and 3 plays 6; then 1 plays the winner of 4-5 and 2 the winner of
  3-6. Four teams: 1 plays 4 and 2 plays 3. Then the final. Any other number of teams
  fills the same kind of bracket (1 against the lowest seed, the top seeds resting
  while the bracket is short of teams). A tied game goes to the higher seed.

A :class:`SeasonFormat` can also carry a league's own rules (see
:meth:`SeasonFormat.for_settings`): playoff rounds of two weeks (a round's game is the
sum of its weeks), re-seeding after each round (the best seed left plays the worst),
a game against the league median every regular week (one more win or loss) and
divisions: each division's best team (by the same order) takes one of the top seeds,
ahead of every other team, as Sleeper and ESPN seed them.

The corpus keeps no playoff settings, so :meth:`SeasonFormat.for_league` uses the
common defaults: six playoff teams in leagues of ten or more, four otherwise, and the
last :data:`PLAYOFF_WEEKS` weeks of the data as playoff weeks. Every team, the
replayed seat and the real managers alike, plays by the same rules on the same
schedules, so the advice and the manager it replaces are compared on equal terms.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ontheclock.domain.models import MAX_PLAYOFF_TEAMS, SeasonSettings

__all__ = [
    "PLAYOFF_WEEKS",
    "SCHEDULES",
    "SeasonFormat",
    "SeasonOdds",
    "all_play",
    "bracket_order",
    "champion",
    "division_winners_first",
    "median_wins",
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
    round_weeks: tuple[int, ...] = ()
    """Weeks each playoff round lasts, first round first (a game is the sum of its
    weeks). Empty: one week each."""
    reseed: bool = False
    """After each round the best seed left plays the worst, instead of a fixed bracket."""
    median_game: bool = False
    """Every regular week each team also plays the league's median score."""
    divisions: tuple[int | None, ...] = ()
    """Each team's division, by team index (``None``: in none). Empty: no divisions."""

    def __post_init__(self) -> None:
        if self.regular_weeks < 1:
            raise ValueError("a season needs at least one regular week")
        if not 2 <= self.playoff_teams <= MAX_PLAYOFF_TEAMS:
            raise ValueError(f"playoffs take 2 to {MAX_PLAYOFF_TEAMS} teams")
        if self.round_weeks and len(self.round_weeks) != self.rounds:
            raise ValueError(f"{self.playoff_teams} playoff teams play {self.rounds} rounds")
        if any(weeks < 1 for weeks in self.round_weeks):
            raise ValueError("a playoff round lasts at least one week")

    @property
    def rounds(self) -> int:
        """Playoff rounds, the final included."""
        return math.ceil(math.log2(self.playoff_teams))

    @property
    def weeks_per_round(self) -> tuple[int, ...]:
        return self.round_weeks or (1,) * self.rounds

    @property
    def playoff_weeks(self) -> int:
        return sum(self.weeks_per_round)

    @property
    def weeks(self) -> int:
        """The whole season: regular weeks, then the playoffs."""
        return self.regular_weeks + self.playoff_weeks

    @classmethod
    def for_settings(cls, settings: SeasonSettings, teams: int) -> SeasonFormat | None:
        """The league's own format for ``teams`` teams, or ``None`` when its playoffs
        don't fit them (fewer than two teams; more playoff teams than teams is all of
        them)."""
        playoff_teams = min(settings.playoff_teams, teams)
        if playoff_teams < 2:
            return None
        rounds = math.ceil(math.log2(playoff_teams))
        # A league short of the teams it planned for plays fewer rounds: the last ones.
        round_weeks = tuple(settings.round_weeks[-rounds:]) if settings.round_weeks else ()
        return cls(
            regular_weeks=settings.regular_weeks,
            playoff_teams=playoff_teams,
            round_weeks=round_weeks if len(round_weeks) == rounds else (),
            reseed=settings.reseed,
            median_game=settings.median_game,
        )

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


def median_wins(points: Points, weeks: int) -> NDArray[np.float64]:
    """Per team, wins against the league's median score over the first ``weeks``
    weeks (a tie is half)."""
    regular = points[:, :weeks]
    median = np.median(regular, axis=0)
    won: NDArray[np.float64] = ((regular > median) + 0.5 * (regular == median)).sum(axis=1)
    return won


def division_winners_first(order: Sequence[int], divisions: Sequence[int | None]) -> list[int]:
    """``order`` (best first) with each division's best team moved ahead of every other
    team, the winners in their own order. No divisions: ``order`` as it is."""
    if not divisions:
        return list(order)
    won: set[int] = set()
    winners: list[int] = []
    rest: list[int] = []
    for team in order:
        division = divisions[team]
        if division is not None and division not in won:
            won.add(division)
            winners.append(team)
        else:
            rest.append(team)
    return winners + rest


def seeds(
    points: Points,
    schedule: NDArray[np.int64],
    weeks: int,
    *,
    median_game: bool = False,
    divisions: Sequence[int | None] = (),
) -> list[int]:
    """Teams in seed order after ``weeks`` regular weeks of ``schedule``: most wins
    first (a tie is half a win, a bye none; with ``median_game`` a week's score above
    the league median is one more), then most points, then lower index; with
    ``divisions`` (one per team) each division's best team first."""
    teams = points.shape[0]
    wins = np.zeros(teams)
    for w in range(weeks):
        opponent = schedule[w]
        played = opponent >= 0
        mine = points[:, w]
        theirs = np.where(played, points[np.maximum(opponent, 0), w], np.nan)
        wins += np.where(played, (mine > theirs) + 0.5 * (mine == theirs), 0.0)
    if median_game:
        wins += median_wins(points, weeks)
    scored = points[:, :weeks].sum(axis=1)
    order = sorted(range(teams), key=lambda t: (-wins[t], -scored[t], t))
    return division_winners_first(order, divisions)


def bracket_order(size: int) -> list[int]:
    """Seed places (0 = first seed) down a fixed bracket of ``size`` (a power of two),
    neighbours meeting in the first round: 1 plays the last seed and meets 2 only in
    the final. Eight: ``[0, 7, 3, 4, 1, 6, 2, 5]``."""
    order = [0]
    while len(order) < size:
        last = 2 * len(order) - 1
        order = [x for seed in order for x in (seed, last - seed)]
    return order


def champion(points: Points, seeded: list[int], fmt: SeasonFormat) -> int:
    """The winner of the playoffs among ``seeded`` (seed order), on the points of the
    weeks after the regular season. A short field leaves the top seeds a first-round
    rest; a tied game goes to the higher seed."""
    field = seeded[: fmt.playoff_teams]
    rank = {team: i for i, team in enumerate(seeded)}
    size = 1 << fmt.rounds
    slots: list[int | None] = [field[s] if s < len(field) else None for s in bracket_order(size)]
    week = fmt.regular_weeks
    for round_no, length in enumerate(fmt.weeks_per_round):
        if fmt.reseed and round_no:
            left = sorted((t for t in slots if t is not None), key=rank.__getitem__)
            slots = [left[s] for s in bracket_order(len(left))]
        winners: list[int | None] = []
        for a, b in zip(slots[::2], slots[1::2], strict=True):
            if a is None or b is None:
                winners.append(b if a is None else a)
                continue
            high, low = sorted((a, b), key=rank.__getitem__)
            scored = points[[high, low], week : week + length].sum(axis=1)
            winners.append(high if scored[0] >= scored[1] else low)
        slots = winners
        week += length
    (winner,) = slots
    if winner is None:  # a field of two or more always has a winner
        raise ValueError("the playoffs need at least two teams")
    return winner


def season_odds(
    points: Points,
    team: int,
    fmt: SeasonFormat,
    schedules: list[NDArray[np.int64]],
) -> SeasonOdds:
    """``team``'s weekly win rate, and its playoff and title shares over
    ``schedules`` (each from :func:`round_robin`)."""
    if points.shape[1] < fmt.weeks:
        raise ValueError("not enough weeks of points for the playoffs")
    if fmt.divisions and len(fmt.divisions) != points.shape[0]:
        raise ValueError("divisions must name one per team")
    made = won = 0
    for schedule in schedules:
        seeded = seeds(
            points,
            schedule,
            fmt.regular_weeks,
            median_game=fmt.median_game,
            divisions=fmt.divisions,
        )
        if team in seeded[: fmt.playoff_teams]:
            made += 1
            won += champion(points, seeded, fmt) == team
    n = max(len(schedules), 1)
    return SeasonOdds(
        win_rate=round(all_play(points, team, fmt.regular_weeks), 4),
        playoffs=round(made / n, 4),
        title=round(won / n, 4),
    )
