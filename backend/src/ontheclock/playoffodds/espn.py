"""An ESPN league's games, as the extension reads them with the person's login
(``?view=mMatchupScore``: home and away team, each side's points, by matchup period),
as :class:`~ontheclock.playoffodds.weekly.SeasonGames`.

Only the weeks the extension's history counts as finished are used; a game listed with
points in a later (running) week is ignored, so the odds never see a half-played week.
Weeks not played yet use the league's published pairings (sent without scores). A week
whose pairings are missing, partial, repeated or name an unknown team gets a random
round-robin in the simulation, as do all of them for an older extension. Divisions, the
extra win for the week's top half, re-seeding and two-week playoff rounds are followed
when the history carries them.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from ontheclock.backtest.season import SeasonFormat
from ontheclock.playoffodds.convert import NotASeasonError
from ontheclock.playoffodds.weekly import SeasonGames

__all__ = ["EspnGame", "EspnPairing", "espn_games"]

DEFAULT_PLAYOFF_TEAMS = 4
"""ESPN's default playoff field, used when the league's settings were not sent."""


@dataclass(frozen=True)
class EspnPairing:
    week: int
    home: int
    away: int


@dataclass(frozen=True)
class EspnGame:
    week: int
    home: int
    away: int
    home_score: float
    away_score: float


def espn_games(
    games: Sequence[EspnGame],
    *,
    teams: Sequence[int],
    finished: int,
    regular_weeks: int,
    playoff_teams: int | None,
    pairings: Sequence[EspnPairing] = (),
    median_game: bool = False,
    divisions: Mapping[int, int] | None = None,
    reseed: bool = False,
    round_weeks: Sequence[int] = (),
) -> tuple[SeasonGames, int, list[int]]:
    """``teams``: every team id in the league; ``finished``: the last finished week;
    ``pairings``: the schedule of weeks not played yet; ``divisions``: team id -> division,
    used when the teams are in two or more; ``round_weeks``: the weeks of each playoff
    round, used when there is one per round and the regular season is still on.
    Returns the games, the weeks played, and the team ids in row order.

    Raises :class:`NotASeasonError` when there are too few teams or no finished game."""
    ids = sorted(set(teams) | {t for g in games for t in (g.home, g.away)})
    if len(ids) < 3:
        raise NotASeasonError("a league needs at least three teams")
    field = min(playoff_teams or DEFAULT_PLAYOFF_TEAMS, len(ids))
    if field < 2:
        raise NotASeasonError("the playoffs need at least two teams")
    divisions = divisions or {}
    split = len({divisions[t] for t in ids if t in divisions}) >= 2
    fmt = SeasonFormat(
        regular_weeks=regular_weeks,
        playoff_teams=field,
        median_game=median_game,
        reseed=reseed,
        divisions=tuple(divisions.get(t) for t in ids) if split else (),
    )
    # Once the playoffs are on, the bracket is worked out from ESPN's own, apart.
    if finished < regular_weeks and len(round_weeks) == fmt.rounds:
        fmt = replace(fmt, round_weeks=tuple(round_weeks))
    index = {t: i for i, t in enumerate(ids)}
    points = np.full((len(ids), fmt.weeks), np.nan)
    opponent = np.full((regular_weeks, len(ids)), -2, dtype=np.int64)
    played = sorted({g.week for g in games if 1 <= g.week <= min(finished, fmt.weeks)})
    for game in games:
        if game.week not in played:
            continue
        col, h, a = game.week - 1, index[game.home], index[game.away]
        points[h, col], points[a, col] = game.home_score, game.away_score
        if col < regular_weeks:
            row = opponent[col]
            row[row == -2] = -1  # a listed week: a team without a game has a bye
            row[h], row[a] = a, h
    if not played:
        raise NotASeasonError("no week has been played yet")
    done = played[-1]
    _schedule_ahead(opponent, pairings, index, done)
    # A team on a bye (or missing from a week) scores its own average there: the
    # simulation's model and the points tiebreak then treat the week as neutral.
    known = points[:, :done]
    seen = ~np.isnan(known)
    total = np.where(seen, known, 0.0).sum(axis=1)
    count = seen.sum(axis=1)
    league = float(total.sum() / max(int(count.sum()), 1))
    mean = np.where(count > 0, total / np.maximum(count, 1), league)
    filled = np.where(np.isnan(points), mean[:, None], points)
    return SeasonGames(filled, opponent, fmt), done, ids


def _schedule_ahead(
    opponent: NDArray[np.int64],
    pairings: Sequence[EspnPairing],
    index: dict[int, int],
    done: int,
) -> None:
    """Fill the regular weeks after ``done`` from ``pairings``. A week is used only when
    it pairs every team once (one sits out in an odd league); otherwise it stays unknown."""
    weeks: dict[int, list[tuple[int, int]]] = {}
    for p in pairings:
        if done < p.week <= len(opponent):
            weeks.setdefault(p.week, []).append((p.home, p.away))
    for week, pairs in weeks.items():
        named = {t for pair in pairs for t in pair}
        complete = len(pairs) == len(index) // 2 and len(named) == 2 * len(pairs)
        if not complete or not named <= index.keys():
            continue
        row = opponent[week - 1]
        row[:] = -1
        for home, away in pairs:
            row[index[home]], row[index[away]] = index[away], index[home]
