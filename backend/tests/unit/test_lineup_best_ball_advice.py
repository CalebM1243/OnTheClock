"""Best ball: Sleeper counts each team's best lineup by itself (issue #1227)."""

from __future__ import annotations

from dataclasses import replace

from ontheclock.alerts_push.decide import saturday_lines
from ontheclock.domain.enums import RosterSlot
from ontheclock.lineups.advice import BEST_BALL_NOTE, advise, set_lineup_points
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.live import live_week
from ontheclock.waivers.replay import lineup_seats
from tests.unit.test_alerts_loop import both_sunday, player, week
from tests.unit.test_lineup_live import AFTER, GAMES, SUNDAY_1, _player, _week


def _set_wrong(best_ball: bool) -> LineupWeek:
    """Two WR seats; the team set the 2-point player and left a 20-point one on the bench."""
    players = [_player("lo", "EAR", 2.0), _player("hi", "EAR", 20.0), _player("a", "EAR", 5.0)]
    return _week(players, ("lo", "a"), ("lo", "a"), bench=("hi",), best_ball=best_ball)


def test_a_badly_set_best_ball_lineup_scores_its_best_and_has_nothing_to_fix() -> None:
    advice = advise(_set_wrong(True))
    assert advice.holes == ()
    assert advice.changes == ()
    assert advice.upside is None
    assert advice.close_calls == ()
    assert not advice.fine
    assert advice.points_set == advice.points_best == 25.0
    assert advice.odds_set == advice.odds_best
    assert BEST_BALL_NOTE in advice.notes


def test_any_other_league_is_told_to_fix_the_same_lineup() -> None:
    advice = advise(_set_wrong(False))
    assert advice.points_set == 7.0 < advice.points_best
    assert advice.changes
    assert BEST_BALL_NOTE not in advice.notes


def test_playoff_odds_use_the_best_lineup_in_best_ball() -> None:
    assert set_lineup_points(_set_wrong(True)).mean == 25.0
    assert set_lineup_points(_set_wrong(False)).mean == 7.0


def test_nobody_is_locked_after_kickoff_and_the_best_lineup_counts_scores() -> None:
    players = [_player("lo", "EAR", 2.0), _player("hi", "THU", 20.0), _player("a", "EAR", 5.0)]
    base = _week(
        players,
        ("lo", "a"),
        ("lo", "a"),
        bench=("hi",),
        scored={"lo": 1.0, "hi": 18.0, "a": 4.0},
        best_ball=True,
    )
    live = live_week(base, GAMES, SUNDAY_1.replace(hour=14))
    assert live.live is not None
    assert live.live.started == frozenset()
    advice = advise(live)
    assert dict(advice.best)["WR"] is not None
    assert {p for _, p in advice.best} == {"hi", "a"}
    assert live_week(replace(base, best_ball=False), GAMES, AFTER).live.started  # type: ignore[union-attr]


def test_a_best_ball_team_gets_no_saturday_alert_for_a_lineup_it_never_sets() -> None:
    squad = [player("A", "BUF", 10.0), player("B", "MIA", 13.0)]
    found = replace(week(squad, ["A"]), best_ball=True, seats=lineup_seats([RosterSlot.RB]))
    assert saturday_lines(found, advise(found), both_sunday().kickoffs) == []
