"""Which bench player to name as the auto-sub for a Questionable starter (Sleeper
leagues with auto-subs on; docs/LINEUP.md). A safety net for a manager who can't check
before kickoff: it names whom to set, it never changes anything.

The rule: a Questionable starter whose doubt is still open and whose game hasn't started
may be covered by a bench player who is in no seat of the lineup shown, can score, fits
that starter's slot and kicks off at the same time or later. At most ``max_subs`` pairs,
the set whose subs are worth the most (a small assignment: the choice of subs is a
matroid, so taking the best sub first that still fits everyone chosen is optimal).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from ontheclock.lineups.league import EMPTY, LineupWeek
from ontheclock.waivers.live import LivePlayer


@dataclass(frozen=True)
class AutoSub:
    starter: str
    sub: str
    before: datetime
    """The starter's kickoff: name the sub before it."""


def valid_max_subs(settings: object) -> int | None:
    """Sleeper's ``max_subs`` when it is a whole number of 1 or more, else ``None``
    (missing, 0, negative, a fraction, text, a flag: no advice)."""
    if not isinstance(settings, Mapping):
        return None
    number = settings.get("max_subs")
    if type(number) is int and number >= 1:
        return number
    return None


def _open_doubt(player: LivePlayer | None) -> bool:
    """Questionable, and still counted for less than his number (the inactive list isn't
    out, so he may yet be ruled out)."""
    return (
        player is not None
        and player.status == "questionable"
        and not player.doubt_settled
        and player.share < 1.0
    )


def _kickoff(player: LivePlayer | None, kickoffs: Mapping[str, datetime]) -> datetime | None:
    return None if player is None or player.team is None else kickoffs.get(player.team)


def auto_subs(
    week: LineupWeek,
    lineup_seats: Sequence[tuple[str, str | None]],
    kickoffs: Mapping[str, datetime],
) -> list[AutoSub]:
    """The pairs to name, earliest starter first. ``lineup_seats``: slot and player of the
    lineup the page tells the manager to have, seat by seat (:attr:`Advice.after`);
    ``kickoffs``: games still to start, by NFL team."""
    cap = week.max_subs
    if cap is None or week.out or week.knockout is not None or len(lineup_seats) != len(week.seats):
        return []
    started = frozenset() if week.live is None else week.live.started
    lineup = {p for _, p in lineup_seats if p is not None}
    seats = {p: week.seats[i].eligible for i, (_, p) in enumerate(lineup_seats) if p is not None}
    starters: dict[str, datetime] = {}
    for starter in lineup:
        known = week.players.get(starter)
        at = _kickoff(known, kickoffs)
        if _open_doubt(known) and starter not in started and at is not None:
            starters[starter] = at
    subs: dict[str, datetime] = {}
    for sub in week.mine.active:
        known = week.players.get(sub)
        at = _kickoff(known, kickoffs)
        if (
            sub in lineup
            or sub in week.mine.ir
            or sub in started
            or sub == EMPTY
            or known is None
            or known.position is None
            or known.chance == 0.0
            or known.counted <= 0.0
            or at is None
        ):
            continue
        subs[sub] = at
    if not starters or not subs:
        return []

    def fits(starter: str, sub: str) -> bool:
        known = week.players[sub]
        return known.position in seats[starter] and subs[sub] >= starters[starter]

    def worth(sub: str) -> tuple[float, str]:
        return (-week.players[sub].counted, sub)

    chosen = _match(sorted(subs, key=worth), sorted(starters), lambda sub, st: fits(st, sub), cap)
    order = sorted(starters, key=lambda s: (starters[s], s))
    paired = _match(order, sorted(chosen), fits, len(chosen))
    return [
        AutoSub(starter, paired[starter], starters[starter])
        for starter in order
        if starter in paired
    ]


def _match(
    left: Sequence[str],
    right: Sequence[str],
    fits: Callable[[str, str], bool],
    cap: int,
) -> dict[str, str]:
    """Take ``left`` in order, each when it can be matched (moving others around) with a
    ``right`` it fits, up to ``cap``: the earliest-listed set that can all be paired.
    Returns left -> right."""
    owner: dict[str, str] = {}  # right -> left

    def place(item: str, seen: set[str]) -> bool:
        # A free one first, so nobody already paired is moved when he needn't be.
        for other in right:
            if other not in owner and other not in seen and fits(item, other):
                owner[other] = item
                return True
        for other in right:
            if other in seen or not fits(item, other):
                continue
            seen.add(other)
            if other not in owner or place(owner[other], seen):
                owner[other] = item
                return True
        return False

    taken = 0
    for item in left:
        if taken >= cap:
            break
        if place(item, set()):
            taken += 1
    return {item: other for other, item in owner.items()}
