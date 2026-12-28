"""The Waivers, Lineup and Trades tabs must describe the same player the same way.

Each tab reads the league for itself, so nothing else keeps them in step (issue #586).

The last tests ask every route about one made-up league at three moments and hold what
they say against each other (issue #2176; the reading is in :mod:`tests.one_fact`).
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests import one_fact
from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _espn
from tests.unit.test_trades_api import ROUTE, _api, league
from tests.unit.test_waiver_espn import LEAGUE as ESPN_LEAGUE

__all__ = ["league"]  # the Sleeper fixture, used by name


def _compare(waivers: dict[str, Any], api: TestClient, route: str, params: dict[str, str]) -> None:
    lineup = api.get(f"{route}/lineup", params=params).json()
    trades = api.get(f"{route}/trade-league", params=params).json()
    assert waivers["week"] == lineup["week"] == trades["week"]

    roster = {p["playerId"]: p for p in waivers["roster"]}
    seats = [s["player"] for s in lineup["best"] if s["player"]]
    mine = next(t for t in trades["teams"] if t["mine"])
    assert seats
    for tab, players in (("lineup", seats), ("trades", mine["players"])):
        shared = [p for p in players if p["playerId"] in roster]
        assert shared, tab
        for player in shared:
            same = ["name", "position", "team", "injury"]
            if tab == "lineup":
                same.append("projected")  # this week's points; Trades counts the season
            expected = roster[player["playerId"]]
            assert {k: player[k] for k in same} == {k: expected[k] for k in same}, tab


def test_the_tabs_agree_on_a_sleeper_league(league: FakeSleeperAPI) -> None:
    league.responses["/league/{}/matchups/9".format(ROUTE.rsplit("/", 1)[-1])] = []
    params = {"user": "me_user"}
    with _api() as api:
        response = api.get(f"{ROUTE}/waivers", params=params)
        assert response.status_code == 200, response.text
        _compare(response.json(), api, ROUTE, params)


def test_the_tabs_agree_on_an_espn_league() -> None:
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    with _api() as api:
        response = api.post(f"{route}/waivers", content=json.dumps(_espn()))
        assert response.status_code == 200, response.text
        _compare(response.json(), api, route, {})


# -------------------------------------- one fact, every page (#2176; tests/one_fact.py)

PLATFORMS = ("espn", "sleeper")
MUST_BE_TOLD_TWICE = {
    "name",
    "position",
    "NFL team",
    "injury word",
    "projection",
    "chance to win",
    "record",
    "points for",
    "playoff chance",
    "who has him",
    "can be added",
    "bye week",
}
"""Facts at least two routes state at every moment: without this an emptied answer or a
renamed field would pass by saying nothing."""


@pytest.mark.timeout(90)  # a whole league on every route: up to 17 s unloaded
@pytest.mark.parametrize("moment", list(one_fact.MOMENTS))
@pytest.mark.parametrize("platform", PLATFORMS)
def test_every_page_tells_the_same_facts(
    monkeypatch: pytest.MonkeyPatch, fake_sleeper: FakeSleeperAPI, platform: str, moment: str
) -> None:
    found = one_fact.gather(monkeypatch, fake_sleeper, platform, moment)
    statements = one_fact.said(found)

    wrong = one_fact.disagreements(statements)
    assert not wrong, "\n".join(wrong[:20])

    routes: dict[tuple[str, str], set[str]] = {}
    for one in statements:
        routes.setdefault((one.fact, one.about), set()).add(one.route)
    compared = {fact for (fact, _), where in routes.items() if len(where) > 1}
    expected = MUST_BE_TOLD_TWICE | (
        set()
        if moment == "before kickoff"
        else {"points this week", "projected finish", "team points this week"}
    )
    assert expected <= compared, f"said by one route or none: {sorted(expected - compared)}"


def test_a_value_changed_on_one_page_is_caught(
    monkeypatch: pytest.MonkeyPatch, fake_sleeper: FakeSleeperAPI
) -> None:
    found = one_fact.gather(monkeypatch, fake_sleeper, "espn", "during games")
    mine = found["waivers"]["roster"][0]
    was = mine["projected"]
    mine["projected"] = was + 1

    wrong = one_fact.disagreements(one_fact.said(found))

    assert len(wrong) == 1, wrong
    assert wrong[0].startswith(f"projection of {mine['playerId']}: lineup says '{was:.1f}'")
    assert f"waivers says '{was + 1:.1f}'" in wrong[0]
