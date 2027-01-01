"""My lineup as it is set, in the answer when it isn't the best one (issue #1680)."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from ontheclock.api.lineup import LineupOut, lineup_out
from ontheclock.domain.enums import RosterSlot
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.live import live_week
from tests.unit.test_lineup_live import GAMES, SUNDAY_1, _player, _week


def _names(out: LineupOut) -> list[str | None]:
    return [None if s.player is None else s.player.name for s in out.set_seats]


def _close(better: float) -> LineupWeek:
    players = [_player("set", "MNF", 19.6), _player("bench", "EAR", better)]
    players += [_player("other", "MNF", 25.0), _player("z", "MNF", 9.0)]
    return _week(players, ("other", "set"), ("z", "z"), bench=("bench",))


def test_a_swap_too_small_to_advise_still_shows_whom_i_set() -> None:
    out = lineup_out(_close(20.0))
    assert out.fine
    assert out.changes == []
    assert {s.player.name for s in out.best if s.player} == {"bench", "other"}
    assert _names(out) == ["other", "set"]


def test_so_does_one_that_is_advised() -> None:
    out = lineup_out(_close(28.0))
    assert [c.sit.name for c in out.changes if c.sit] == ["set"]
    assert _names(out) == ["other", "set"]


def test_a_started_player_stays_in_his_seat() -> None:
    week = _close(20.0)
    week = replace(week, scored={"bench": 3.0})
    out = lineup_out(live_week(week, GAMES, SUNDAY_1 + timedelta(hours=1)))
    # The bench player can't come in any more, so the set lineup is the best one left.
    assert out.set_seats == []


def test_an_empty_seat_is_empty() -> None:
    week = _week([_player("a", "MNF", 9.0)], ("0", "a"), ("a", "0"), bench=("b",))
    week = replace(week, players={**week.players, "b": _player("b", "MNF", 8.0)})
    assert _names(lineup_out(week)) == ["a", None]


def test_left_out_when_the_set_lineup_is_the_best_one() -> None:
    out = lineup_out(_close(5.0))
    assert out.set_seats == []
    assert "setSeats" not in out.model_dump(by_alias=True)


@pytest.mark.parametrize("change", [{"best_ball": True}, {"out": True}])
def test_left_out_where_no_lineup_is_set(change: dict[str, bool]) -> None:
    assert lineup_out(replace(_close(28.0), **change)).set_seats == []  # type: ignore[arg-type]


def test_left_out_when_the_set_lineup_was_not_sent() -> None:
    week = _close(28.0)
    out = lineup_out(replace(week, mine=replace(week.mine, starters=None)))
    assert not out.starters_known
    assert out.set_seats == []


def test_a_defender_keeps_his_seat() -> None:
    week = _week(
        [_player("a", "MNF", 9.0), _player("b", "MNF", 9.3)], ("a", "d1"), ("a", "d2"),
        bench=("b",), seats=(RosterSlot.WR, RosterSlot.LB),
    )  # fmt: skip
    assert _names(lineup_out(week)) == ["a", "Defender"]


def test_seats_of_one_name_go_by_projection_and_the_empty_one_last() -> None:
    players = [_player("low", "MNF", 5.0), _player("high", "MNF", 15.0), _player("z", "MNF", 9.0)]
    three = (RosterSlot.WR, RosterSlot.WR, RosterSlot.WR)
    set_so = _week(players, ("low", "0", "high"), ("z", "z", "z"), bench=("b",), seats=three)
    week = replace(set_so, players={**set_so.players, "b": _player("b", "MNF", 8.0)})
    assert _names(lineup_out(week)) == ["high", "low", None]
