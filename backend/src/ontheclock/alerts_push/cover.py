"""The free player who can fill a lineup spot nobody on the bench can (issue #943). Pure.

The Lineup tab says "No one on your bench" for such a spot while the Waivers tab lists a
player for it. Only a move the Waivers answer already lists is ever named: no new advice.
"""

from __future__ import annotations

from collections.abc import Callable, Collection

from ontheclock.api.waivers import WaiverAdvice, WaiverMove
from ontheclock.domain.enums import Position, RosterSlot


def fits(slot: str, position: str | None) -> bool:
    """Whether a player at ``position`` may start in ``slot`` (a flex takes a running
    back, receiver or tight end; a superflex also a quarterback)."""
    if position is None:
        return False
    try:
        return Position(position) in RosterSlot(slot).eligible
    except ValueError:
        return False


def scores_this_week(move: WaiverMove) -> bool:
    """Whether the pickup counts above 0 this week: the Waivers gain covers four weeks, so
    a listed player can be out or on a bye now."""
    counted = move.add.counted
    return (move.add.projected if counted is None else counted) > 0


def candidates(
    slot: str, advice: WaiverAdvice | None, taken: Collection[str] = ()
) -> list[WaiverMove]:
    """The listed moves, in the Waivers tab's order, whose player fits ``slot``, counts
    above 0 this week and isn't ``taken`` (named for another spot already)."""
    if advice is None:
        return []
    return [
        m
        for m in advice.moves
        if fits(slot, m.add.position)
        and scores_this_week(m)
        and m.add.player_id not in taken
        and not m.from_next_week
    ]


def cover_for(
    slot: str,
    advice: WaiverAdvice | None,
    taken: Collection[str] = (),
    usable: Callable[[WaiverMove], bool] = lambda _: True,
) -> WaiverMove | None:
    """The first listed move for ``slot`` (see :func:`candidates`) that can be added right
    now and passes ``usable`` (a phone message: his game is still ahead). One that is only a
    claim, not today or can't be told is passed over: a message names only who can be added
    now. The Lineup tab's twin, ``clients/src/league/cover.ts``, also says "Put in a claim
    for" for the first one."""
    return next(
        (m for m in candidates(slot, advice, taken) if m.addable == "now" and usable(m)), None
    )
