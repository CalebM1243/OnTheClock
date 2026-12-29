"""A platform-free :class:`~ontheclock.inseason.seasons.LeagueSeason` as
:class:`~ontheclock.playoffodds.weekly.SeasonGames`."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

from ontheclock.backtest.season import SeasonFormat
from ontheclock.inseason.seasons import LeagueSeason, TeamWeek
from ontheclock.playoffodds.weekly import SeasonGames

__all__ = ["MAX_TEAM_POINTS", "MAX_WEEK", "NotASeasonError", "games_of", "played_weeks"]

MAX_WEEK = 18
"""The last week of the NFL season: a league's weeks are all at or before it."""
MAX_TEAM_POINTS = 10_000.0
"""More than any team scores in a week: a score past it is bad data (and squared in the
odds' spread it would overflow)."""


class NotASeasonError(ValueError):
    """The league can't be shown week by week (no playoffs, no scored week, ...)."""


def _setting(season: LeagueSeason, name: str) -> int | None:
    value = season.settings.get(name)
    return None if value is None else int(value)


def _scored(team: TeamWeek) -> bool:
    return team.points is not None and team.points > 0


def played_weeks(season: LeagueSeason, first: int, last: int) -> int:
    """Weeks from ``first`` that have been played: every week up to the last one in
    which some team scored (a week still to play lists its pairings and zero points)."""
    done = 0
    for week in season.weeks:
        if first <= week.week <= last and any(_scored(t) for t in week.teams):
            done = week.week - first + 1
    return done


def sleeper_round_weeks(round_type: int, rounds: int) -> tuple[int, ...]:
    """The weeks each playoff round lasts (``settings.playoff_round_type``); empty: one
    week each."""
    return {1: (1,) * (rounds - 1) + (2,), 2: (2,) * rounds}.get(round_type, ())


def games_of(
    season: LeagueSeason, divisions: Mapping[int, int] | None = None
) -> tuple[SeasonGames, int, list[int]]:
    """The season's points and schedule, the weeks played so far (counted from the
    league's first scored week), and the team numbers in row order.

    Raises :class:`NotASeasonError` when the settings give no regular season with
    playoffs or no week has been played."""
    start = _setting(season, "start_week") or 1
    playoff_start = _setting(season, "playoff_week_start")
    playoff_teams = _setting(season, "playoff_teams")
    if playoff_start is None or playoff_teams is None or playoff_start <= start:
        raise NotASeasonError("the league's settings do not say when its playoffs start")
    if not 1 <= start <= MAX_WEEK:
        raise NotASeasonError("the league's weeks are outside the NFL season")
    # The season's arrays are sized by these weeks, and no week past the NFL season is read.
    playoff_start = min(playoff_start, MAX_WEEK + 1)
    ids = sorted(r.roster_id for r in season.rosters)
    if len(ids) < 3:
        raise NotASeasonError("a league needs at least three teams")
    regular = playoff_start - start
    playoff_teams = min(playoff_teams, len(ids))
    if playoff_teams < 2:
        raise NotASeasonError("the playoffs need at least two teams")
    round_type = _setting(season, "playoff_round_type") or 0
    rounds = int(np.ceil(np.log2(playoff_teams)))
    round_weeks = sleeper_round_weeks(round_type, rounds)
    index = {rid: i for i, rid in enumerate(ids)}
    fmt = SeasonFormat(
        regular_weeks=regular,
        playoff_teams=playoff_teams,
        round_weeks=round_weeks,
        reseed=_setting(season, "playoff_seed_type") == 1,
        median_game=_setting(season, "league_average_match") == 1,
        divisions=tuple(divisions.get(rid) for rid in ids) if divisions else (),
    )
    points = np.zeros((len(ids), fmt.weeks))
    opponent = np.full((regular, len(ids)), -2, dtype=np.int64)
    for week in season.weeks:
        col = week.week - start
        if not 0 <= col < fmt.weeks:
            continue
        pairs: dict[int, list[int]] = {}
        for team in week.teams:
            if team.roster_id not in index:
                continue
            if team.points is not None and not abs(team.points) <= MAX_TEAM_POINTS:
                raise NotASeasonError("a team's score is out of range")
            points[index[team.roster_id], col] = team.points or 0.0
            if team.matchup_id is not None:
                pairs.setdefault(team.matchup_id, []).append(index[team.roster_id])
        if col < regular and pairs:
            row = np.full(len(ids), -1, dtype=np.int64)
            for pair in pairs.values():
                if len(pair) == 2:
                    row[pair[0]], row[pair[1]] = pair[1], pair[0]
            opponent[col] = row
    done = played_weeks(season, start, start + fmt.weeks - 1)
    if done == 0:
        raise NotASeasonError("no week has been played yet")
    return SeasonGames(points, opponent, fmt), done, ids
