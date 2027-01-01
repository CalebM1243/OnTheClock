"""The Lineup tab when a Sleeper matchup lasts two weeks."""

from __future__ import annotations

import pytest

from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _matchups, _read
from tests.unit.test_lineup_auto_subs import _with_settings
from tests.unit.test_trades_api import LEAGUE, _roster, league

__all__ = ["league"]  # the Sleeper fixture, used by name


# The fixture's week is 9. Four playoff teams: two rounds.
@pytest.mark.parametrize(
    ("settings", "long"),
    [
        ({"playoff_week_start": 9, "playoff_round_type": 2}, True),  # semifinal, 1st week
        ({"playoff_week_start": 8, "playoff_round_type": 2}, True),  # semifinal, 2nd week
        ({"playoff_week_start": 8, "playoff_round_type": 1}, True),  # final, 1st week
        ({"playoff_week_start": 7, "playoff_round_type": 1}, True),  # final, 2nd week
        ({"playoff_week_start": 9, "playoff_round_type": 1}, False),  # one-week semifinal
        ({"playoff_week_start": 10, "playoff_round_type": 2}, False),  # regular season
        ({"playoff_week_start": 8, "playoff_round_type": 0}, False),
        ({"playoff_week_start": 0, "playoff_round_type": 2}, False),  # no playoffs
    ],
)
def test_a_two_week_matchup_has_no_win_odds(
    league: FakeSleeperAPI, settings: dict[str, int], long: bool
) -> None:
    _with_settings(league, playoff_teams=4, **settings)
    league.responses[f"/league/{LEAGUE}/rosters"] += [
        _roster(3, "3", [], 4),
        _roster(4, "4", [], 3),
    ]
    body = _read(league, _matchups(["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"])).json()
    assert body["best"]
    assert (body["oddsSet"] is None) is long
    assert (body["noOdds"] is not None) is long
    if long:
        assert "more than one week" in body["noOdds"]
