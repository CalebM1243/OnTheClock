"""The planner's near ties: among options within ``NEAR`` points of the best, a bench
player goes to the position with the least crowded bench."""

from __future__ import annotations

import numpy as np

from ontheclock.recommend.planner import NEAR, PlanInputs, _settled

RB, WR = 1, 2
SLOTS = (1 << RB, 1 << RB, 1 << WR, 1 << WR)


def test_a_near_tie_goes_to_the_position_with_nobody_on_its_bench() -> None:
    # We have three running backs (two start, one sits) and two receivers (both start).
    # The board offers a fourth back and a third receiver, neither of whom would start.
    inputs = PlanInputs(
        board_ids=("sleeper:back", "sleeper:receiver"),
        board_pos=np.array([RB, WR]),
        board_pts=np.array([150.0, 150.0]),
        own_pos=np.array([RB, RB, RB, WR, WR]),
        own_pts=np.array([200.0, 190.0, 180.0, 170.0, 160.0]),
        picks=np.array([50, 70]),
        slots=SLOTS,
        room=np.full(6, 99),
        waiver=np.zeros(6),
    )
    score = np.array([10.0, 10.0 - NEAR / 2])  # the back is ahead, by less than a tie's width

    ranking = _settled(
        inputs, np.array([0, 1]), score, np.array(SLOTS), np.array([0, 2, 2, 0, 0, 0])
    )

    # The backs' bench already holds one, the receivers' none: the receiver is taken.
    assert ranking.scores[1] > ranking.scores[0]
