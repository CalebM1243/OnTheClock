"""Both lineups of a matchup, seat by seat (issue #1427). It shows what the lineup advice
already read: whom each team has set, and adds no number and no advice of its own.
Pure: no I/O."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from ontheclock.lineups.advice import _Roster, _set_lineup
from ontheclock.lineups.league import EMPTY, MAX_PLAYERS_SHOWN, LineupTeam, LineupWeek

Shown = Literal["set", "assumed"]
"""``set``: the lineup the team has set. ``assumed``: the set one wasn't sent, so this is the
best."""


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


def side_by_side(week: LineupWeek) -> SideBySide | None:
    """``None`` when no other team is played: no opponent, a guillotine league, or a team
    that is out."""
    if week.out or week.knockout is not None or week.opponent is None:
        return None
    roster = _Roster(week)
    return SideBySide(
        tuple(s.value for s in week.seats),
        _side(roster, week.mine),
        _side(roster, week.opponent),
    )


def _side(roster: _Roster, team: LineupTeam) -> Side:
    active = sorted(dict.fromkeys(team.active))[:MAX_PLAYERS_SHOWN]
    by_seat: Sequence[str | None]
    if team.starters is None:
        current = roster.locked_best(active, ())
        by_seat = [p for _, p in roster.seating(current)]
    else:
        current, placed, _ = _set_lineup(roster, team, team.starters)
        by_seat = [None if p == EMPTY else p for p in placed]
    live = roster.week.live
    counted = live is not None and live.scores and bool(live.started)
    starting = {*current, *by_seat}
    return Side(
        team=team,
        shown="assumed" if team.starters is None else "set",
        seats=tuple(by_seat),
        bench=tuple(
            sorted((p for p in active if p not in starting), key=lambda p: (-_worth(roster, p), p))
        ),
        projected=roster.spread(current).mean,
        scored=sum(roster.banked(p) for p in current) if counted else None,
    )


def _worth(roster: _Roster, player_id: str) -> float:
    return roster.score(player_id).mean
