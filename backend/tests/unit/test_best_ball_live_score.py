"""Best ball on game day: the score so far is on the card, as in any other league."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import pytest

from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import PushStore
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.lineups.advice import Scoreboard, advise
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.live import live_week
from ontheclock.lineups.side_by_side import side_by_side
from tests.unit.test_alerts_loop import SUNDAY, World, a_out, both_sunday, store
from tests.unit.test_alerts_loop import week as lineup
from tests.unit.test_lineup_live import AFTER, GAMES, SUNDAY_1, THURSDAY, _player, _week


def _best_ball(now: datetime, scored: dict[str, float], **extra: Any) -> LineupWeek:
    players = [_player("lo", "THU", 2.0), _player("hi", "THU", 20.0), _player("z", "THU", 9.0)]
    week = _week(players, ("lo",), ("z",), bench=("hi",), scored=scored, best_ball=True, **extra)
    return live_week(week, GAMES, now)


def _board(week: LineupWeek) -> Scoreboard:
    board = advise(week).scoreboard
    assert board is not None
    return board


__all__ = ["store"]  # the fixture, used by name


@pytest.mark.parametrize("now", [SUNDAY_1 + timedelta(hours=1), AFTER])
def test_a_best_ball_week_shows_the_score_so_far(now: datetime) -> None:
    week = _best_ball(now, {"lo": 1.0, "hi": 18.0, "z": 9.0})
    board = _board(week)
    assert (board.points, board.opponent_points, board.left) == (18.0, 9.0, 0)
    assert week.live is not None
    assert week.live.started == frozenset()  # the score shows, and still nobody is locked
    both = side_by_side(week)
    assert both is not None
    assert (both.mine.scored, both.theirs.scored) == (18.0, 9.0)


def test_the_points_so_far_are_of_the_best_scores_not_the_best_projection() -> None:
    players = [_player("done", "THU", 2.0), _player("later", "MNF", 20.0), _player("z", "THU", 9.0)]
    week = _week(
        players, ("later",), ("z",), bench=("done",),
        scored={"done": 7.0, "z": 9.0}, best_ball=True,
    )  # fmt: skip
    week = live_week(week, GAMES, SUNDAY_1)
    board = _board(week)
    # The man still to play is expected to count; so far the other one does.
    assert (board.points, board.opponent_points, board.left) == (7.0, 9.0, 1)
    both = side_by_side(week)
    assert both is not None
    assert both.mine.scored == 7.0


def test_a_bench_player_still_to_play_keeps_the_week_open() -> None:
    players = [_player("done", "THU", 9.0), _player("low", "MNF", 1.0), _player("z", "THU", 9.0)]
    week = _week(
        players, ("done",), ("z",), bench=("low",),
        scored={"done": 30.0, "z": 9.0}, best_ball=True,
    )  # fmt: skip
    board = _board(live_week(week, GAMES, SUNDAY_1))
    assert (board.points, board.left, board.opponent_left) == (30.0, 1, 0)
    assert _board(live_week(week, GAMES, AFTER)).left == 0


def test_a_score_below_zero_still_fills_its_seat() -> None:
    players = [_player("d", "THU", 6.0, Position.DEF), _player("z", "THU", 9.0, Position.DEF)]
    week = _week(
        players, ("d",), ("z",), seats=(RosterSlot.DEF,),
        scored={"d": -2.0, "z": 9.0}, best_ball=True,
    )  # fmt: skip
    assert _board(live_week(week, GAMES, AFTER)).points == -2.0


def test_nothing_shows_before_the_first_kickoff() -> None:
    week = _best_ball(THURSDAY - timedelta(hours=1), {"lo": 0.0, "hi": 0.0, "z": 0.0})
    assert advise(week).scoreboard is None
    both = side_by_side(week)
    assert both is not None
    assert both.mine.scored is None


def test_no_lineup_alert_for_best_ball_even_when_a_later_read_fails(
    store: PushStore,
) -> None:
    # An out starter and a better man on the bench: any other league is told.
    squad = replace(lineup(a_out(), ["A"]), best_ball=True)
    world = World(store, both_sunday(), SUNDAY - timedelta(hours=30))
    world.watch("1", Read(squad))
    world.run_to(SUNDAY - timedelta(minutes=90))  # Saturday's message has had its turn
    world.reads["1"] = Read(failed=True)
    world.run_to(SUNDAY)
    assert world.sent == []
