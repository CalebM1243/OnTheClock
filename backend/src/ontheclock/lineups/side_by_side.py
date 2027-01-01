"""Both lineups of a matchup, seat by seat (issue #1427). It shows what the lineup advice
already read: whom each team has set, and adds no number and no advice of its own.
Pure: no I/O."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

from ontheclock.lineups.advice import _best_set, _Roster, _set_lineup, scored_best
from ontheclock.lineups.league import EMPTY, MAX_PLAYERS_SHOWN, LineupTeam, LineupWeek

Shown = Literal["set", "best", "assumed"]
"""``set``: the lineup the team has set. ``best``: a best ball league, where the platform
counts the best one by itself. ``assumed``: the set one wasn't sent, so this is the best."""


@dataclass(frozen=True)
class Side:
    """One team of the matchup."""

    team: LineupTeam
    shown: Shown
    seats: tuple[str | None, ...]
    """Who sits in each of the league's seats; ``None``: nobody."""
    bench: tuple[str, ...]
    """Everyone else who could start, most points first (no injured reserve, no taxi)."""
    projected: float
    """The matchup card's projected total: final points, counting what is scored."""
    scored: float | None
    """Points so far; ``None`` before the first kickoff and without scores."""


@dataclass(frozen=True)
class SideBySide:
    slots: tuple[str, ...]
    mine: Side
    theirs: Side


def of_team(week: LineupWeek, team_id: str) -> LineupWeek | None:
    """``week`` as that team's game: it is ``mine``, and whom it plays is the opponent
    (``None`` there when it plays nobody). ``None`` for a team that isn't in the league.
    My own team gives the week as it is. Apply it before the games' news is put in."""
    if team_id == week.mine.team_id:
        return week
    teams = {t.team_id: t for t in (*week.teams, week.mine)}
    if team_id not in teams:
        return None
    games = [] if week.around is None else [(a.team_id, b.team_id) for a, b in week.around.games]
    if week.opponent is not None:  # my game is known even where the others aren't
        games.append((week.mine.team_id, week.opponent.team_id))
    rival = next((b if a == team_id else a for a, b in games if team_id in (a, b)), None)
    return replace(
        week,
        mine=teams[team_id],
        opponent=None if rival is None else teams.get(rival),
        knockout=None,
        out=False,
        over=None,
    )


def side_by_side(week: LineupWeek) -> SideBySide | None:
    """``None`` when no other team is played: no opponent, a guillotine league, or a team
    that is out."""
    if week.out or week.knockout is not None or week.opponent is None:
        return None
    best_ball, played = week.best_ball, week
    if best_ball:
        week = _best_set(week)
    if week.opponent is None:  # _best_set keeps the opponent
        return None
    roster = _Roster(week)
    return SideBySide(
        tuple(s.value for s in week.seats),
        _side(roster, week.mine, played if best_ball else None),
        _side(roster, week.opponent, played if best_ball else None),
    )


def _side(roster: _Roster, team: LineupTeam, best_ball: LineupWeek | None) -> Side:
    """``best_ball``: the week as read, in a best ball league."""
    active = sorted(dict.fromkeys(team.active))[:MAX_PLAYERS_SHOWN]
    by_seat: Sequence[str | None]
    if team.starters is None:
        current = roster.locked_best(active, ())
        by_seat = [p for _, p in roster.seating(current)]
    else:
        current, placed, _ = _set_lineup(roster, team, team.starters)
        # ESPN sends the other team's starters without their seats, and may let one play
        # where his listed position doesn't fit: he takes a seat left empty.
        unseated = iter([p for p in current if p not in placed])
        by_seat = [next(unseated, None) if p == EMPTY else p for p in placed]
    live = roster.week.live
    counted = live is not None and live.scores and bool(live.started or live.share)
    starting = {*current, *by_seat}
    return Side(
        team=team,
        shown="best" if best_ball is not None else "assumed" if team.starters is None else "set",
        seats=tuple(by_seat),
        bench=tuple(
            sorted((p for p in active if p not in starting), key=lambda p: (-_worth(roster, p), p))
        ),
        projected=roster.spread(current).mean,
        scored=None
        if not counted
        else sum(roster.banked(p) for p in current)
        if best_ball is None
        else scored_best(best_ball, team),
    )


def _worth(roster: _Roster, player_id: str) -> float:
    return roster.score(player_id).mean
