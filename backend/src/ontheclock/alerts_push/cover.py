"""The free player who can fill a lineup spot nobody on the bench can (issue #943). Pure.

The Lineup tab says "No one on your bench" for such a spot while the Waivers tab lists a
player for it. Only a move the Waivers answer already lists is ever named: no new advice.
"""

from __future__ import annotations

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


def cover_for(slot: str, advice: WaiverAdvice | None) -> WaiverMove | None:
    """The first move the Waivers tab lists whose player fits ``slot``, when he can be
    added right now (not one that is only a claim, not today, or can't be told) and his
    game hasn't started (his points would all come later). The Lineup tab picks the same
    move (``clients/src/league/cover.ts``)."""
    if advice is None:
        return None
    first = next((m for m in advice.moves if fits(slot, m.add.position)), None)
    return (
        first if first is not None and first.addable == "now" and not first.from_next_week else None
    )
