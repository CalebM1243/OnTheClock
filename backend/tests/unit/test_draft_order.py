from __future__ import annotations

import pytest

from ontheclock.domain.draft_order import pick_no_for, position_of_pick, round_is_forward
from ontheclock.domain.enums import DraftType


def slots_for_round(round_no: int, teams: int, draft_type: DraftType, rr: int = 0) -> list[int]:
    start = (round_no - 1) * teams + 1
    return [
        position_of_pick(p, teams=teams, draft_type=draft_type, reversal_round=rr).slot
        for p in range(start, start + teams)
    ]


def test_snake_alternates_direction() -> None:
    assert slots_for_round(1, 4, DraftType.SNAKE) == [1, 2, 3, 4]
    assert slots_for_round(2, 4, DraftType.SNAKE) == [4, 3, 2, 1]
    assert slots_for_round(3, 4, DraftType.SNAKE) == [1, 2, 3, 4]


def test_linear_never_reverses() -> None:
    for round_no in range(1, 6):
        assert slots_for_round(round_no, 4, DraftType.LINEAR) == [1, 2, 3, 4]


def test_third_round_reversal() -> None:
    # 3RR: forward, backward, backward, forward, backward, ...
    directions = [round_is_forward(r, DraftType.SNAKE, reversal_round=3) for r in range(1, 7)]
    assert directions == [True, False, False, True, False, True]
    assert slots_for_round(3, 4, DraftType.SNAKE, rr=3) == [4, 3, 2, 1]


@pytest.mark.parametrize("reversal_round", [0, 1])
def test_reversal_round_below_two_means_plain_snake(reversal_round: int) -> None:
    directions = [round_is_forward(r, DraftType.SNAKE, reversal_round) for r in range(1, 5)]
    assert directions == [True, False, True, False]


def test_position_fields() -> None:
    pos = position_of_pick(14, teams=12, draft_type=DraftType.SNAKE)
    assert (pos.pick_no, pos.round, pos.round_pick, pos.slot) == (14, 2, 2, 11)


@pytest.mark.parametrize("draft_type", [DraftType.SNAKE, DraftType.LINEAR])
@pytest.mark.parametrize("reversal_round", [0, 3, 5])
def test_pick_no_for_is_inverse(draft_type: DraftType, reversal_round: int) -> None:
    teams = 10
    for pick_no in range(1, teams * 16 + 1):
        pos = position_of_pick(
            pick_no, teams=teams, draft_type=draft_type, reversal_round=reversal_round
        )
        assert (
            pick_no_for(
                pos.round,
                pos.slot,
                teams=teams,
                draft_type=draft_type,
                reversal_round=reversal_round,
            )
            == pick_no
        )


def test_every_slot_picks_once_per_round() -> None:
    for round_no in range(1, 10):
        assert sorted(slots_for_round(round_no, 12, DraftType.SNAKE, rr=3)) == list(range(1, 13))


def test_auction_has_no_order() -> None:
    with pytest.raises(ValueError, match="auction"):
        position_of_pick(1, teams=10, draft_type=DraftType.AUCTION)


@pytest.mark.parametrize(
    ("pick_no", "teams"),
    [(0, 12), (-1, 12), (1, 0)],
)
def test_rejects_bad_input(pick_no: int, teams: int) -> None:
    with pytest.raises(ValueError, match="must be"):
        position_of_pick(pick_no, teams=teams, draft_type=DraftType.SNAKE)


def test_pick_no_for_rejects_bad_slot() -> None:
    with pytest.raises(ValueError, match="slot"):
        pick_no_for(1, 13, teams=12, draft_type=DraftType.SNAKE)
