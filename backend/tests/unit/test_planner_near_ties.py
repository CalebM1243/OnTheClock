"""The planner's near ties: among options about level with the best, a bench
player goes to the position with the least crowded bench."""

from __future__ import annotations

import numpy as np

from ontheclock.recommend.planner import CLOSE, NEAR, PlanInputs, _settled

QB, RB, WR, K = 0, 1, 2, 4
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
    score = np.array([10.0, 10.0 - CLOSE / 2])  # the back is ahead, by less than a tie's width

    ranking = _settled(
        inputs, np.array([0, 1]), score, np.array(SLOTS), np.array([0, 2, 2, 0, 0, 0])
    )

    # The backs' bench already holds one, the receivers' none: the receiver is taken.
    assert ranking.scores[1] > ranking.scores[0]


def _winner(
    options: list[int], scores: list[float], own: list[int], slots: dict[int, int], picks: int
) -> int:
    """The position taken: ``options`` and ``own`` are positions, ``slots`` how many
    starting spots each position has."""
    inputs = PlanInputs(
        board_ids=tuple(f"sleeper:{n}" for n in range(len(options))),
        board_pos=np.array(options),
        board_pts=np.full(len(options), 100.0),
        own_pos=np.array(own, np.int64),
        own_pts=np.linspace(300.0, 200.0, len(own)),
        picks=np.arange(picks) * 12 + 100,
        slots=tuple(1 << p for p, count in slots.items() for _ in range(count)),
        room=np.full(6, 99),
        waiver=np.zeros(6),
    )
    own_slots = np.array([slots.get(p, 0) for p in range(6)])
    ranking = _settled(
        inputs, np.arange(len(options)), np.array(scores), np.array(inputs.slots), own_slots
    )
    return options[int(np.argmax(ranking.scores))]


LINEUP = {QB: 1, RB: 1, WR: 1, K: 1}


def test_a_kicker_two_points_behind_waits_until_his_slot_must_be_filled() -> None:
    options, scores, own = [RB, K], [10.0, 8.0], [QB, RB, RB, WR]
    assert _winner(options, scores, own, LINEUP, picks=4) == RB
    assert _winner(options, scores, own, LINEUP, picks=1) == K


def test_a_third_quarterback_must_lead_by_more_than_a_second_one() -> None:
    options, scores = [QB, WR], [10.0, 8.0]
    assert _winner(options, scores, [QB, RB, WR, K], LINEUP, picks=4) == QB
    assert _winner(options, scores, [QB, QB, RB, WR, K], LINEUP, picks=4) == WR
    assert _winner(options, [10.0, 10.0 - NEAR - 0.1], [QB, QB, RB, WR, K], LINEUP, picks=4) == QB


def test_the_last_picks_fill_an_open_quarterback_slot_whatever_it_costs_on_paper() -> None:
    options, scores, own = [RB, QB], [30.0, 10.0], [RB, RB, WR, K]
    assert _winner(options, scores, own, LINEUP, picks=2) == RB
    assert _winner(options, scores, own, LINEUP, picks=1) == QB
    unplayable = [30.0, -1e9]
    assert _winner(options, unplayable, own, LINEUP, picks=1) == RB
