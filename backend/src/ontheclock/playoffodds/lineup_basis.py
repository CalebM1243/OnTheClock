"""The title odds on the Lineup tab's numbers (issue #949): the lineup as set for this
week, the best lineup from today's roster for the weeks after.

A man who is hurt now counts for a share of a healthy number in a later week, not fully
and not zero (:data:`HURT_SHARES`); a man on reserve counts for his own chance to play
(:meth:`LivePlayer.return_chance`); a bye is 0. Pure: the league's weeks come in as
:class:`LineupWeek` objects, and everything it needs to know of them goes out as
:class:`TeamLine`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

import numpy as np

from ontheclock.lineups.advice import lineup_worth, set_lineup_points
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.live import Side, side_chance
from ontheclock.playoffodds.bracket import SPREAD_SHARE, Field, PairForecast
from ontheclock.playoffodds.title import round_columns
from ontheclock.playoffodds.weekly import SeasonGames, _model
from ontheclock.waivers.live import RESERVE_STATUSES, STATUS_CHANCE, LivePlayer

__all__ = [
    "HORIZON",
    "HURT_SHARES",
    "TeamLine",
    "fill_all",
    "hurt_share",
    "lineup_forecast",
    "team_line",
]

HURT_SHARES: tuple[float, ...] = (0.33, 0.20, 0.12)
"""The share of a healthy number a man ruled out this week counts for 1, 2 and 3 or more
weeks later (144 cases: of those out this week, a third play the next, a fifth after
two weeks out, an eighth after three)."""
HORIZON = 3
"""Weeks after this one that a lineup is looked at (a two-week final and the round before
need no more); later weeks use the last."""


@dataclass(frozen=True)
class TeamLine:
    """What one team's roster is expected to score, week by week from this week."""

    this_week: float
    """The set lineup's expected points this week."""
    filled: float
    """The same with every hole filled from the bench."""
    later: tuple[float, ...]
    """The best lineup's expected points 1, 2, ... weeks later."""
    holes: tuple[str, ...] = ()
    """Each empty or ruled-out spot of the set lineup, in words."""
    side: Side | None = None
    """The set lineup this week: what it has scored and what each player has left. Without
    it this week counts one team's usual spread."""
    filled_side: Side | None = None
    """The same with every hole filled from the bench."""


def hurt_share(player: LivePlayer, ahead: int) -> float:
    """The share of his healthy number a player counts for ``ahead`` (1 or more) weeks
    later: 1 if he is fine (Questionable too: that doubt is about this week), the shares
    above if he is ruled out, his chance to play if he is on reserve."""
    if player.status in RESERVE_STATUSES:
        return float(player.return_chance(ahead) or 0.0)
    if STATUS_CHANCE.get(player.status, 1.0) == 0.0:
        return HURT_SHARES[min(max(ahead, 1), len(HURT_SHARES)) - 1]
    return 1.0


def _worth(week: LineupWeek, ahead: int) -> dict[str, float]:
    """What each player is worth ``ahead`` weeks later, on the site's own numbers: this
    week's number for anyone who can play this week (also when it is 0: a healthy man the
    site expects to score nothing is not counted at his season rate), the season rate only
    for a man ruled out or on reserve, whose number this week is 0 for that reason."""
    out: dict[str, float] = {}
    for pid, player in week.players.items():
        if player.no_game(week.week + ahead, week.week):
            out[pid] = 0.0
            continue
        share = hurt_share(player, ahead)
        # This week's number is 0 for a man ruled out, on reserve or on his bye this week:
        # his season rate stands in for the weeks he can play.
        off = STATUS_CHANCE.get(player.status, 1.0) == 0.0 or player.bye_week == week.week
        base = player.per_game if off else player.this_week
        out[pid] = max(base, 0.0) * share
    return out


def team_line(week: LineupWeek, horizon: int = HORIZON) -> TeamLine:
    """One team's :class:`TeamLine` from its Lineup week."""
    now = set_lineup_points(week)
    later = tuple(lineup_worth(week, _worth(week, k)) for k in range(1, horizon + 1))
    return TeamLine(now.mean, now.filled, later, now.holes, now.side, now.filled_side)


def lineup_forecast(
    games: SeasonGames,
    ids: Sequence[int],
    field: Field,
    done: int,
    lines: Mapping[int, TeamLine],
) -> PairForecast:
    """What each team is expected to score in each round: a week played counts its points,
    this week the set lineup, a later week the best lineup. A team without a line (no
    owner, a read that failed) is on its points so far. A round with only this week left
    is won with the Lineup tab's own chance (issue #1952)."""
    regular = games.fmt.regular_weeks
    known = np.nan_to_num(games.points[:, :regular])
    weekly, _ = _model(known)
    sigma2 = (SPREAD_SHARE * float(known.mean())) ** 2
    index = {team: i for i, team in enumerate(ids)}

    def week_mean(team: int, col: int) -> float:
        line = lines.get(team)
        if line is None:
            return float(weekly[index[team]])
        if col == done:
            return line.this_week
        return line.later[min(col - done, len(line.later)) - 1] if line.later else line.this_week

    def side_of(team: int) -> Side | None:
        line = lines.get(team)
        return None if line is None else line.side

    def spread_of(team: int, col: int) -> float:
        side = side_of(team) if col == done else None
        return sigma2 if side is None else side.total().variance

    def scored(team: int, col: int) -> float:
        return float(np.nansum(games.points[index[team], col : col + 1]))

    def forecast(team: int, r: int) -> tuple[float, float]:
        cols = round_columns(field, regular, r)
        total = 0.0
        variance = 0.0
        for col in cols:
            if col < done:
                total += scored(team, col)
            else:
                total += week_mean(team, col)
                variance += spread_of(team, col)
        return total, variance

    def beats(a: int, b: int, r: int) -> float | None:
        cols = round_columns(field, regular, r)
        first, second = side_of(a), side_of(b)
        if [c for c in cols if c >= done] != [done] or first is None or second is None:
            return None
        ahead = sum(scored(a, c) - scored(b, c) for c in cols if c < done)
        return side_chance(replace(first, points=first.points + ahead), second)

    return PairForecast(forecast, beats)


def fill_all(lines: Mapping[int, TeamLine]) -> Mapping[int, TeamLine]:
    """``lines`` with every team's holes filled this week."""
    return {
        t: replace(line, this_week=line.filled, side=line.filled_side) for t, line in lines.items()
    }
