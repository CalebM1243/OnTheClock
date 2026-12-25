"""A Sleeper league without playoffs (``playoff_week_start`` 0) plays to week 18."""

from __future__ import annotations

import pytest

from ontheclock.trades.finder import blocked
from ontheclock.trades.sleeper import sleeper_league
from ontheclock.waivers.season_end import sleeper_season
from ontheclock.waivers.service import last_regular_week, season_weeks
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import LEAGUE, ROUTE, _api, _league_with, league  # noqa: F401


@pytest.mark.parametrize("week", [14, 17, 18])
def test_pickups_go_on_to_the_last_week(league: FakeSleeperAPI, week: int) -> None:  # noqa: F811
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": week}
    # Ten teams: today's rule adds three playoff weeks to 14 and stops after week 17.
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters += [
        {"roster_id": n, "owner_id": str(n), "players": [], "settings": {}} for n in range(3, 11)
    ]
    _league_with(
        league,
        settings={"waiver_type": 2, "waiver_budget": 100, "playoff_week_start": 0,
                  "playoff_teams": 6},
    )  # fmt: skip
    with _api() as api:
        body = api.get(ROUTE, params={"user": "me_user"}).json()
    assert [m["add"]["playerId"] for m in body["moves"]] == ["fa"]
    [hurt] = [a for a in body["alerts"] if a["player"]["playerId"] == "r2"]
    assert hurt["weeks"] == 18 - week + 1


def test_a_league_without_playoffs_still_trades_late_in_the_season() -> None:
    info = {
        "roster_positions": ["QB", "RB", "WR", "FLEX", "BN"],
        "settings": {"playoff_week_start": 0, "playoff_teams": 6},
    }
    rosters: list[dict[str, object]] = [
        {"roster_id": n, "owner_id": str(n), "players": [], "settings": {}} for n in (1, 2)
    ]
    read = sleeper_league(
        league=info, rosters=rosters, users=[], week=15, players={},
        projections_at=None, user_id=None,
    )  # fmt: skip
    assert (read.regular_weeks, read.playoff_weeks) == (18, 0)
    assert blocked(read) is None


def test_a_league_that_says_nothing_about_playoffs_is_read_as_before() -> None:
    assert season_weeks({}, 10) == sleeper_season({}, 10)
    assert last_regular_week({}) is None
    assert last_regular_week({"playoff_week_start": 0}) == 18
