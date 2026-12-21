"""The practice room's own taste: each draft shifts the ADP board once."""

from __future__ import annotations

import numpy as np
import pytest

from ontheclock.practice.drafts import PracticeLimits
from ontheclock.practice.market import shifted_universe
from ontheclock.prediction.universe import Universe
from tests.prediction_helpers import make_table


def universe() -> Universe:
    return Universe.from_adp(make_table(200, key="2027/ppr"))


def test_no_shift_is_the_same_board() -> None:
    board = universe()
    assert shifted_universe(board, 0.0, np.random.default_rng(1)) is board


def test_a_negative_shift_is_refused() -> None:
    with pytest.raises(ValueError, match="shift"):
        shifted_universe(universe(), -0.1, np.random.default_rng(1))
    with pytest.raises(ValueError, match="room_shift"):
        PracticeLimits(room_shift=-1)


def test_a_shifted_board_holds_the_same_players_sorted_by_the_new_adp() -> None:
    board = universe()
    shifted = shifted_universe(board, 1.0, np.random.default_rng(3))
    assert sorted(shifted.player_ids) == sorted(board.player_ids)
    assert shifted.player_ids != board.player_ids, "a full sd shift reorders someone"
    assert np.all(np.diff(shifted.adp) >= 0)
    assert shifted.adp[0] >= board.adp.min()
    for j, pid in enumerate(shifted.player_ids):
        old = board.index[pid]
        assert shifted.index[pid] == j
        assert shifted.names[j] == board.names[old]
        assert shifted.group[j] == board.group[old]
        assert shifted.sd[j] == board.sd[old]
        assert shifted.nfl_team(j) == board.nfl_team(old)


def test_players_move_by_about_shift_times_their_spread() -> None:
    board = universe()
    moves = []
    for seed in range(40):
        shifted = shifted_universe(board, 0.5, np.random.default_rng(seed))
        j = shifted.index[board.player_ids[100]]
        moves.append((shifted.adp[j] - board.adp[100]) / board.sd[100])
    assert abs(np.mean(moves)) < 0.25
    assert 0.3 < np.std(moves) < 0.7


def test_the_rooms_list_keeps_its_order() -> None:
    board = universe()
    places = {pid: float(200 - i) for i, pid in enumerate(board.player_ids)}  # reversed
    listed = board.with_list(places)
    assert listed.list_order is not None
    shifted = shifted_universe(listed, 1.0, np.random.default_rng(5))
    assert shifted.list_order is not None
    before = [listed.player_ids[j] for j in listed.list_order]
    after = [shifted.player_ids[j] for j in shifted.list_order]
    assert after == before


def test_an_empty_board_is_given_back() -> None:
    empty = Universe.from_adp(make_table(0, key="2027/ppr"))
    assert empty.size == 0
    assert shifted_universe(empty, 1.0, np.random.default_rng(1)) is empty


def test_a_one_player_board_is_shifted_and_kept_whole() -> None:
    one = Universe.from_adp(make_table(1, key="2027/ppr"))
    shifted = shifted_universe(one, 1.0, np.random.default_rng(1))
    assert shifted.player_ids == one.player_ids
    assert shifted.adp[0] >= one.adp[0]  # never before the first pick there was
