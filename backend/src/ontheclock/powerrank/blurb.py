"""One plain sentence per team, built from its numbers (no model call, no cost)."""

from __future__ import annotations

from ontheclock.powerrank.rank import RECENT_WEEKS, Ranking, TeamRank

BIG_MOVE = 3
LONG_STREAK = 3
LEVEL_POINTS = 0.5
"""Within this many points of the league's average counts as "at the average"."""


def _spots(n: int) -> str:
    return f"{n} spot" if n == 1 else f"{n} spots"


def _form(team: TeamRank, ranking: Ranking) -> tuple[str, int]:
    """Recent scoring against the league, in words, and its sign (0: about level)."""
    gap = team.recent_points - ranking.league_recent_points
    span = min(len(team.history), RECENT_WEEKS)
    window = "last week" if span == 1 else f"the last {span} weeks"
    if abs(gap) < LEVEL_POINTS:
        return f"right at the league average over {window}", 0
    sign = 1 if gap > 0 else -1
    side = "above" if sign > 0 else "below"
    return f"{abs(gap):.1f} points a week {side} average over {window}", sign


def _join(lead: str, form: tuple[str, int], direction: int) -> str:
    """``lead`` and the form clause; "despite" when the form runs against the lead's
    direction (+1 good news, -1 bad news, 0 neither)."""
    text, sign = form
    if direction != 0 and sign == -direction:
        return f"{lead} despite {text}."
    return f"{lead}, {text}."


def _first_week(team: TeamRank, ranking: Ranking) -> str:
    """After one played week there is no "last week", no move and no streak yet: the
    team's own sentence, from its place and its points against the league's."""
    gap = team.recent_points - ranking.league_recent_points
    points = f"{team.average_points:.1f} points"
    if abs(gap) < LEVEL_POINTS:
        against = "right at the league average"
    else:
        against = f"{abs(gap):.1f} {'above' if gap > 0 else 'below'} the league average"
    if team.rank == 1:
        lead = "First"
    elif team.rank == len(ranking.teams) and len(ranking.teams) > 1:
        lead = "Last"
    else:
        return f"{points}, {against} in week {ranking.week}."
    return f"{lead} at {points}, {against} in week {ranking.week}."


def blurb(team: TeamRank, ranking: Ranking) -> str:
    """The sentence for ``team`` in ``ranking``. Never empty; every claim in it is read
    from the same numbers the page shows."""
    teams = len(ranking.teams)
    if len(team.history) == 1:
        return _first_week(team, ranking)
    form = _form(team, ranking)
    move = team.movement
    if team.rank == 1:
        if move > 0:
            return _join("Takes over first place", form, 1)
        return _join(f"Still on top at {team.average_points:.1f} points a game", form, 1)
    if move >= BIG_MOVE:
        return _join(f"Up {_spots(move)} in week {ranking.week}", form, 1)
    if -move >= BIG_MOVE:
        return _join(f"Down {_spots(-move)} in week {ranking.week}", form, -1)
    if team.streak >= LONG_STREAK:
        return _join(f"{team.streak} straight weeks above the league median", form, 1)
    if -team.streak >= LONG_STREAK:
        return _join(f"{-team.streak} straight weeks below the league median", form, -1)
    if team.rank == teams and teams > 1:
        return _join(f"Last place at {team.average_points:.1f} points a game", form, -1)
    if move > 0:
        return _join(f"Climbs {_spots(move)}", form, 1)
    if move < 0:
        return _join(f"Slips {_spots(-move)}", form, -1)
    return _join(f"Holds at {team.average_points:.1f} points a game", form, 0)
