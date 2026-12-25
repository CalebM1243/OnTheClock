"""How many weeks a move's gain counts, and the empty spot it fills (issue #1473)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import cast

import pytest

from ontheclock.api.waivers import _move
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers.counted import CountedMove, counted
from ontheclock.waivers.live import LiveAdvice, LivePlayer, advise
from ontheclock.waivers.replay import SeatView

QB, RB, WR, TE = Position.QB, Position.RB, Position.WR, Position.TE


def _player(name: str, position: Position | None, points: float) -> LivePlayer:
    return LivePlayer(name, name, position, "KC", None, points, points)


def _advice(
    roster: Sequence[LivePlayer], free: Sequence[LivePlayer], *, week: int = 4, end: int = 17
) -> LiveAdvice:
    players = {p.player_id: p for p in (*roster, *free)}
    mine = [p.player_id for p in roster]
    return advise(
        week=week,
        roster_positions=["QB", "RB", "WR", "TE", "FLEX", "BN"],
        roster=mine,
        rostered=frozenset(mine),
        players=players,
        budget_left=None,
        projections_at=datetime(2027, 9, 29, tzinfo=UTC),
        season_end=end,
    )


NO_TE = [
    _player("Q", QB, 20.0),
    _player("R1", RB, 15.0),
    _player("R2", RB, 12.0),
    _player("W1", WR, 14.0),
    _player("W2", WR, 7.0),
    _player("W3", WR, 6.0),
]
WITH_TE = [*NO_TE[:5], _player("T", TE, 1.0)]
FREE_TE = _player("New", TE, 9.0)


def _first(advice: LiveAdvice) -> CountedMove:
    move = advice.moves[0]
    assert isinstance(move, CountedMove)
    return move


@pytest.mark.parametrize(
    ("week", "end", "weeks"), [(4, 17, 4), (15, 17, 3), (17, 17, 1), (14, 17, 4)]
)
def test_a_gain_counts_four_weeks_or_those_the_season_has_left(
    week: int, end: int, weeks: int
) -> None:
    assert _first(_advice(NO_TE, [FREE_TE], week=week, end=end)).weeks == weeks


def test_an_empty_spot_is_named_only_when_nobody_on_the_team_plays_there() -> None:
    assert _first(_advice(NO_TE, [FREE_TE])).fills is TE
    assert _first(_advice(WITH_TE, [FREE_TE])).fills is None


def test_someone_of_an_unknown_position_may_already_fill_it() -> None:
    unsure = [*NO_TE[:5], _player("Who", None, 0.0)]
    assert _first(_advice(unsure, [FREE_TE])).fills is None


def test_only_the_first_of_two_fills_the_spot() -> None:
    first = _first(_advice(NO_TE, [FREE_TE]))
    view = SimpleNamespace(  # what `counted` reads of it
        seats=(RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.TE),
        roster=frozenset(p.player_id for p in NO_TE),
        positions={p.player_id: p.position for p in [*NO_TE, FREE_TE]},
        remaining=tuple(range(4, 18)),
    )
    assert [m.fills for m in counted([first, first], cast(SeatView, view), 4)] == [TE, None]


def test_the_answer_carries_both_and_leaves_out_what_is_not_there() -> None:
    sent = _move(_first(_advice(NO_TE, [FREE_TE])), {}).model_dump(by_alias=True)
    assert (sent["weeks"], sent["fills"]) == (4, "TE")
    sent = _move(_first(_advice(WITH_TE, [FREE_TE])), {}).model_dump(by_alias=True)
    assert "fills" not in sent
