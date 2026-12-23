"""News alerts vs the Lineup tab on an ESPN league (issue #810)."""

from __future__ import annotations

from datetime import timedelta

from ontheclock.api.waivers import _from_sleeper
from ontheclock.lineups.advice import advise
from ontheclock.lineups.espn import espn_week
from ontheclock.waivers.espn import espn_advice
from tests.unit.test_espn_sleeper_word import (
    ALERT,
    KICKOFF,
    VISIT,
    _app,
    _games,
    _news,
    _player,
    _snapshot,
)

ZERO = {
    "scoringItems": [{"statId": 42, "points": 0.1}],
    "players": [_player(1, 0.0, "QUESTIONABLE"), _player(2, 2.4), _player(3, 10.0)],
}


def test_news_alerts_and_the_lineup_tab_agree_on_who_is_in_the_lineup() -> None:
    """Nobody the Lineup tab lists under "Fix first" is a bench player to the alerts."""
    news = _news(16.7, read=KICKOFF - timedelta(minutes=91))
    news.rows["s1"].stats["rec_yd"] = 167.0
    snapshot = _snapshot(
        **ZERO,
        lineup=[
            {"playerId": 1, "slotId": 4, "locked": False},
            {"playerId": 2, "slotId": 20, "locked": False},
        ],
    )
    sleeper = _from_sleeper(_app(), snapshot, news, VISIT)
    games = _games()
    week = espn_week(snapshot, VISIT, sleeper.statuses, {}, games, sleeper.points)
    advice = espn_advice(
        snapshot, VISIT, games, ALERT, sleeper.statuses, None, None, sleeper.points
    )
    by_player = {a.player.player_id: a for a in advice.alerts}
    for hole in advise(week).holes:
        assert hole.player is not None
        assert by_player[hole.player].in_set_lineup is True
    assert by_player["1"].points_at_stake > 0.0
