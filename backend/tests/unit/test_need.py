"""What the one player left has to score, and how often he has (issue #2873)."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from ontheclock.api import need as route
from ontheclock.api.lineup import LineupLiveOut, LineupNameOut, LineupOut
from ontheclock.lineups.need import at_least, reached, step


def test_the_step_follows_the_scores() -> None:
    assert step([88.4, 101.9, 0.0]) == 0.1
    assert step([88.4, 101.92]) == 0.01


def test_what_he_needs() -> None:
    assert at_least(80.0, 93.5, 6.1, 0.1, ours=True) == 19.7
    # A tie takes one step more; so does theirs from behind.
    assert at_least(90.0, 90.0, 0.0, 0.1, ours=True) == 0.1
    assert at_least(99.3, 90.0, 2.0, 0.01, ours=False) == 11.31
    assert at_least(99.0, 90.0, 0.0, 0.1, ours=True) is None
    assert at_least(80.0, 90.0, 0.0, 0.1, ours=False) is None


def test_games_reaching_it() -> None:
    assert reached([13.6, 13.5, 20.0, -1.0], 13.6) == 2


def _out(left: int, theirs: int | None, **live: object) -> LineupOut:
    one = LineupNameOut(name="A. Quarles", position="WR", player_id="7", team="BUF")
    board = LineupLiveOut.model_construct(
        points=80.0,
        opponent_points=93.5,
        left=left,
        opponent_left=theirs,
        left_names=[one] * left,
        opponent_left_names=[one] * (theirs or 0),
        known=True,
        **live,
    )
    return LineupOut.model_construct(live=board, survive=None)


def _season(*points: float) -> route.Games:
    async def games(player_id: str) -> Sequence[float]:
        assert player_id == "7"
        return points

    return games


def test_the_one_player_left_is_counted() -> None:
    out = asyncio.run(route.needed(_out(1, 0), _season(14.0, 13.5, 21.0)))
    assert out.live is not None
    assert out.live.left_names is not None
    assert (out.live.left_names[0].reached, out.live.left_names[0].games) == (2, 3)


def test_nobody_is_counted_with_two_left_or_no_games() -> None:
    for out, games in ((_out(1, 1), _season(1.0)), (_out(1, None), _season(1.0))):
        assert asyncio.run(route.needed(out, games)) is out
    out = _out(1, 0)
    assert asyncio.run(route.needed(out, _season())) is out


def test_games_that_cannot_be_read_change_nothing() -> None:
    async def broken(player_id: str) -> Sequence[float]:
        raise ValueError(player_id)

    out = _out(1, 0)
    assert asyncio.run(route.needed(out, broken)) is out
