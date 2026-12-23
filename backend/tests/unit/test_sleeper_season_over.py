"""A Sleeper league past its last week gets the same plain answer (issue #813)."""

from __future__ import annotations

import pytest

from ontheclock.waivers.season_end import season_over_text, sleeper_over
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import LEAGUE, ROUTE, _api, league

__all__ = ["league"]  # the Sleeper fixture, used by name

PLAYOFFS = {"playoff_week_start": 15, "playoff_teams": 6}
TWO = {"playoff_week_start": 15, "playoff_teams": 2}  # the fixture has two rosters: one round


@pytest.mark.parametrize(
    ("settings", "week", "text"),
    [
        (PLAYOFFS, 17, None),
        (PLAYOFFS, 18, season_over_text(17)),
        ({"playoff_week_start": 15, "playoff_teams": 6, "playoff_round_type": 1}, 18, None),
        ({"playoff_week_start": 14, "playoff_teams": 4}, 16, season_over_text(15)),
        ({}, 18, None),  # a league that doesn't say: never judged over
        ({"waiver_budget": 100}, 18, None),
    ],
)
def test_the_last_week_of_a_sleeper_league(
    settings: dict[str, float], week: int, text: str | None
) -> None:
    assert sleeper_over(settings, week, 12) == text


def test_the_waiver_route_says_so_in_week_16(league: FakeSleeperAPI) -> None:
    body = league.responses[f"/league/{LEAGUE}"]
    body["settings"] = {**body["settings"], **TWO}
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 16}
    with _api() as api:
        answer = api.get(ROUTE, params={"user": "me_user"})
    assert answer.status_code == 409
    assert season_over_text(15) in answer.text


def test_a_league_whose_last_week_is_this_one_is_advised(league: FakeSleeperAPI) -> None:
    body = league.responses[f"/league/{LEAGUE}"]
    body["settings"] = {**body["settings"], **TWO}
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 15}
    with _api() as api:
        assert api.get(ROUTE, params={"user": "me_user"}).status_code == 200


@pytest.mark.parametrize("change", [{"type": 3}, {"playoff_week_start": 0}])
def test_guillotine_and_playoff_less_leagues_are_never_called_over(
    league: FakeSleeperAPI,
    change: dict[str, int],
) -> None:
    """A guillotine league has no schedule of playoffs, and Sleeper's start 0 means none:
    both play on in week 18."""
    body = league.responses[f"/league/{LEAGUE}"]
    body["settings"] = {**body["settings"], **TWO, **change}
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 18}
    with _api() as api:
        answer = api.get(ROUTE, params={"user": "me_user"})
    assert "season ended" not in answer.text
