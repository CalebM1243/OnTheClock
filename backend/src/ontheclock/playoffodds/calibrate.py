"""How well the weekly odds predict who really made the playoffs.

For each past season, the odds after each week are compared with what happened: the
team finished in the playoff places of the league's own seeding rules, applied to the
season's final regular-season record (a rule-consistent definition: the corpus keeps
no seeding tiebreakers beyond wins and points). Reported per week: the Brier score
(mean squared error of the odds), the same for a naive guess (every team gets the
playoff share of the field, or its current place by wins), and a reliability table.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

import numpy as np

from ontheclock.backtest.season import seeds
from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.playoffodds.convert import NotASeasonError, games_of
from ontheclock.playoffodds.weekly import (
    SIMULATIONS,
    SeasonGames,
    chances_ahead,
    odds_after,
)

__all__ = ["Calibration", "calibrate", "calibrate_games", "made_playoffs"]

BINS = (0.0, 0.1, 0.3, 0.5, 0.7, 0.9, 1.0000001)


def made_playoffs(games: SeasonGames) -> list[bool]:
    """Who finished in the playoff places on the full regular-season record."""
    fmt = games.fmt
    opponent = np.where(games.opponent == -2, -1, games.opponent)
    seeded = seeds(
        games.points,
        opponent,
        fmt.regular_weeks,
        median_game=fmt.median_game,
        divisions=fmt.divisions,
    )
    made = set(seeded[: fmt.playoff_teams])
    return [t in made for t in range(games.teams)]


@dataclass
class Calibration:
    seasons: int = 0
    brier: dict[int, list[float]] = field(default_factory=dict)
    """Week -> squared error of each team-season's odds."""
    naive: dict[int, list[float]] = field(default_factory=dict)
    """Week -> squared error of the same guess for every team (the playoff share)."""
    bins: list[list[float]] = field(default_factory=lambda: [[] for _ in BINS[:-1]])
    """Reliability: for each odds bin, 1/0 outcomes of the team-weeks in it."""
    predicted: list[list[float]] = field(default_factory=lambda: [[] for _ in BINS[:-1]])

    def add(self, week: int, odds: float, made: bool, share: float) -> None:
        outcome = 1.0 if made else 0.0
        self.brier.setdefault(week, []).append((odds - outcome) ** 2)
        self.naive.setdefault(week, []).append((share - outcome) ** 2)
        for i in range(len(BINS) - 1):
            if BINS[i] <= odds < BINS[i + 1]:
                self.bins[i].append(outcome)
                self.predicted[i].append(odds)
                break

    def report(self) -> str:
        lines = [f"{self.seasons} seasons", "week  odds Brier  naive Brier  skill"]
        for week in sorted(self.brier):
            a, b = float(np.mean(self.brier[week])), float(np.mean(self.naive[week]))
            lines.append(f"{week:>4}  {a:10.4f}  {b:11.4f}  {1 - a / b:5.2f}")
        lines.append("odds bin        predicted  actual  team-weeks")
        for i in range(len(BINS) - 1):
            if self.bins[i]:
                label = f"{BINS[i]:.1f}-{min(BINS[i + 1], 1.0):.1f}"
                lines.append(
                    f"{label}     {np.mean(self.predicted[i]):9.3f}"
                    f"  {np.mean(self.bins[i]):6.3f}  {len(self.bins[i]):>10}"
                )
        return "\n".join(lines)


def calibrate(seasons: Iterable[LeagueSeason], *, sims: int = SIMULATIONS) -> Calibration:
    """Run the weekly odds over each completed season and score them against who made
    the playoffs. Seasons that are not complete or can't be read are skipped."""
    result = Calibration()
    for season in seasons:
        try:
            games, done, _ = games_of(season)
        except NotASeasonError:
            continue
        if done < games.fmt.regular_weeks:
            continue
        outcome = made_playoffs(games)
        share = games.fmt.playoff_teams / games.teams
        result.seasons += 1
        for week in range(1, games.fmt.regular_weeks):
            for team, odds in enumerate(odds_after(games, week, sims=sims)):
                result.add(week, odds.playoffs, outcome[team], share)
    return result


def calibrate_games(seasons: Iterable[LeagueSeason]) -> Calibration:
    """Score :func:`~ontheclock.playoffodds.weekly.chances_ahead` against who won: every
    later regular-season game, from both sides, after each week. The naive guess is a coin.
    Ties, and seasons that are not complete or can't be read, are skipped."""
    result = Calibration()
    for season in seasons:
        try:
            games, done, _ = games_of(season)
        except NotASeasonError:
            continue
        if done < games.fmt.regular_weeks:
            continue
        result.seasons += 1
        for week in range(1, games.fmt.regular_weeks):
            for game in chances_ahead(games, week):
                mine = games.points[game.team, game.week - 1]
                theirs = games.points[game.opponent, game.week - 1]
                if mine != theirs:
                    result.add(week, game.chance, bool(mine > theirs), 0.5)
    return result
