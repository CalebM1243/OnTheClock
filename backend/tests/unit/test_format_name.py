"""The word a league's settings line carries (#1569)."""

from __future__ import annotations

import pytest

from ontheclock.recommend.keeper_league import format_name


@pytest.mark.parametrize(
    ("kind", "best_ball", "words"),
    [
        (0, 0, ""),
        (None, None, ""),
        (1, 0, "keeper"),
        (2, 0, "dynasty"),
        (3, 0, "guillotine"),
        (0, 1, "best ball"),
        (1, 1, "best ball"),
        (2, 1, "best ball dynasty"),
    ],
)
def test_the_word_for_a_league(kind: int | None, best_ball: int | None, words: str) -> None:
    assert format_name(kind, best_ball) == words
