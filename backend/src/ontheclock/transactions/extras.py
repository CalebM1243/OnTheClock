"""What a Sleeper trade moved besides the players the report card counts (issue #1259):
waiver money, and the completed trades it can't grade at all (draft picks or money only,
or between three teams or more). Read beside :mod:`.season`, which the backtests use."""

from __future__ import annotations

from dataclasses import dataclass

from ontheclock.inseason.seasons import LeagueSeason, TransactionStatus, TransactionType
from ontheclock.transactions.grade import Move

MoveKey = tuple[int, frozenset[tuple[int, frozenset[str], frozenset[str]]]]


@dataclass(frozen=True)
class Extras:
    money: frozenset[MoveKey] = frozenset()
    """The graded trades in which waiver money also changed hands."""
    ungraded: int = 0
    """Completed trades with no grade."""


def move_key(move: Move) -> MoveKey:
    return move.week, frozenset((s.team, s.gets, s.gives) for s in move.sides)


def extras_of(season: LeagueSeason) -> Extras:
    money: set[MoveKey] = set()
    ungraded = 0
    for week in season.weeks:
        for t in week.transactions:
            if t.type is not TransactionType.TRADE or t.status is not TransactionStatus.COMPLETE:
                continue
            teams = {*t.adds.values(), *t.drops.values()}
            if len(teams) != 2:  # season_input leaves it out
                ungraded += 1
            elif t.budget_moves:
                sides = frozenset(
                    (
                        team,
                        frozenset(p for p, to in t.adds.items() if to == team),
                        frozenset(p for p, frm in t.drops.items() if frm == team),
                    )
                    for team in teams
                )
                money.add((t.week, sides))
    return Extras(frozenset(money), ungraded)
