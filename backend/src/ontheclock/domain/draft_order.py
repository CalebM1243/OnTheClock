"""Pure pick-order arithmetic for snake and linear drafts.

Terminology (used everywhere in the codebase):

* ``pick_no``    overall pick number, 1-based.
* ``round``      1-based round number.
* ``round_pick`` 1-based position of the pick *within its round* (1 = first pick of the round).
* ``slot``       the draft-board column the pick sits in (1..teams). In a linear draft
  ``slot == round_pick``; in a snake draft even rounds run backwards.

Reversal round: with ``reversal_round = R`` (``R >= 2``), the direction flips one extra
time starting at round R. The common "third round reversal" (3RR) is ``R = 3``:
rounds 1..4 run forward, backward, backward, forward. ``0`` (Sleeper's default) means no
reversal. Sleeper's exact semantics for this field are unverified against a live draft;
see ``docs/ARCHITECTURE.md`` (open questions).
"""

from __future__ import annotations

from dataclasses import dataclass

from ontheclock.domain.enums import DraftType


@dataclass(frozen=True, slots=True)
class PickPosition:
    pick_no: int
    round: int
    round_pick: int
    slot: int


def _check_draft_type(draft_type: DraftType) -> None:
    if draft_type is DraftType.AUCTION:
        raise ValueError("auction drafts have no fixed pick order")


def round_is_forward(round_no: int, draft_type: DraftType, reversal_round: int = 0) -> bool:
    """True if slot 1 picks first in this round."""
    _check_draft_type(draft_type)
    if round_no < 1:
        raise ValueError(f"round must be >= 1, got {round_no}")
    if draft_type is DraftType.LINEAR:
        return True
    forward = round_no % 2 == 1
    if reversal_round >= 2 and round_no >= reversal_round:
        forward = not forward
    return forward


def position_of_pick(
    pick_no: int, *, teams: int, draft_type: DraftType, reversal_round: int = 0
) -> PickPosition:
    """Locate an overall pick on the draft board."""
    if teams < 1:
        raise ValueError(f"teams must be >= 1, got {teams}")
    if pick_no < 1:
        raise ValueError(f"pick_no must be >= 1, got {pick_no}")
    round_no = (pick_no - 1) // teams + 1
    round_pick = (pick_no - 1) % teams + 1
    if round_is_forward(round_no, draft_type, reversal_round):
        slot = round_pick
    else:
        slot = teams + 1 - round_pick
    return PickPosition(pick_no=pick_no, round=round_no, round_pick=round_pick, slot=slot)


def pick_no_for(
    round_no: int, slot: int, *, teams: int, draft_type: DraftType, reversal_round: int = 0
) -> int:
    """Inverse of :func:`position_of_pick`: the overall pick for a (round, slot) cell."""
    if not 1 <= slot <= teams:
        raise ValueError(f"slot must be in 1..{teams}, got {slot}")
    if round_is_forward(round_no, draft_type, reversal_round):
        round_pick = slot
    else:
        round_pick = teams + 1 - slot
    return (round_no - 1) * teams + round_pick
