"""Sleeper leagues whose lineup sets itself (best ball)."""

from __future__ import annotations

from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _matchups, _read
from tests.unit.test_lineup_auto_subs import _with_settings
from tests.unit.test_trades_api import league

__all__ = ["league"]  # the Sleeper fixture, used by name


def test_a_best_ball_team_has_nothing_to_fix(league: FakeSleeperAPI) -> None:
    _with_settings(league, best_ball=1)
    body = _read(league, _matchups(["0", "0", "0", "0"], ["0", "0", "0", "0"])).json()
    assert body["holes"] == []
    assert body["changes"] == []
    assert body["closeCalls"] == []
    assert body["pointsSet"] == body["pointsBest"] > 0  # Sleeper counts the best lineup
    assert body["opponentPoints"] > 0  # theirs too
    assert body["oddsSet"] == body["oddsBest"]
    assert any("Best ball" in note for note in body["notes"])
    assert body["bestBall"] is True


def test_any_other_league_says_nothing_of_it(league: FakeSleeperAPI) -> None:
    body = _read(league, _matchups(["0", "0", "0", "0"], ["0", "0", "0", "0"])).json()
    assert "bestBall" not in body
