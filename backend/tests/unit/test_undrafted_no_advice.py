"""The season pages for a Sleeper league that has not drafted yet."""

from __future__ import annotations

import pytest

from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _api, _matchups, _read
from tests.unit.test_trades_api import LEAGUE, ROUTE, league

__all__ = ["league"]  # the Sleeper fixture, used by name


@pytest.mark.parametrize("status", ["pre_draft", "drafting"])
@pytest.mark.parametrize("tab", ["lineup", "waivers"])
def test_a_league_that_has_not_drafted_gets_no_advice(
    league: FakeSleeperAPI, status: str, tab: str
) -> None:
    league.responses[f"/league/{LEAGUE}"] = {
        **league.responses[f"/league/{LEAGUE}"],
        "status": status,
    }
    for roster in league.responses[f"/league/{LEAGUE}/rosters"]:
        roster.update(players=None, starters=None, reserve=None, taxi=None)
    league.responses[f"/league/{LEAGUE}/matchups/9"] = []
    with _api() as api:
        answer = api.get(f"{ROUTE}/{tab}", params={"user": "me_user"})
    assert answer.status_code == 409, answer.text
    assert "draft" in answer.json()["detail"]


def test_a_dynasty_league_before_its_rookie_draft_keeps_its_advice(
    league: FakeSleeperAPI,
) -> None:
    league.responses[f"/league/{LEAGUE}"] = {
        **league.responses[f"/league/{LEAGUE}"], "status": "pre_draft",
    }  # fmt: skip
    answer = _read(league, _matchups(["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"]))
    assert answer.status_code == 200, answer.text
