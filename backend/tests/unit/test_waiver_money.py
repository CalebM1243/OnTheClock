"""Every team's waiver money and claim place (issue #2075): the two routes, what the
league's rules change, and the biggest winning bids. Made-up leagues."""

from __future__ import annotations

import json
from typing import Any

import pytest

from ontheclock.transactions.activity import Activity, ActivityKind, ActivitySide
from ontheclock.transactions.report import CardPlayer
from ontheclock.waivers import money
from tests.conftest import FakeSleeperAPI
from tests.unit import test_api_waivers as waivers
from tests.unit.test_api_waivers import LEAGUE, ME, _api
from tests.unit.test_waiver_espn import _snapshot

ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}/waiver-money"
ADVICE = f"/api/v1/sleeper/leagues/{LEAGUE}/waivers"
ESPN = "/api/v1/espn/leagues/555"
WHO = {"user": "me_user"}
league = waivers.league


def _claim(roster: int, player: str, bid: int, number: str, **rest: Any) -> dict[str, Any]:
    return {"type": "waiver", "status": "complete", "transaction_id": number,
            "adds": {player: roster}, "settings": {"waiver_bid": bid}} | rest  # fmt: skip


def _teams(league: FakeSleeperAPI, *settings: dict[str, Any], **of: Any) -> None:
    league.responses[f"/league/{LEAGUE}/rosters"] = [
        {"roster_id": n, "owner_id": ME if n == 1 else str(n), "players": ["q1"], "settings": s}
        for n, s in enumerate(settings, 1)
    ]
    if of:
        league.responses[f"/league/{LEAGUE}"] |= {"settings": of}
    league.responses[f"/league/{LEAGUE}/users"] = [
        {"user_id": ME, "display_name": "me", "metadata": {"team_name": "Red Kites"}}
    ]
    for week in range(1, 16):
        league.responses[f"/league/{LEAGUE}/transactions/{week}"] = []


def test_money_left_most_first_with_traded_money_and_an_empty_team(
    league: FakeSleeperAPI,
) -> None:
    _teams(
        league,
        {"waiver_budget_used": 30, "waiver_position": 2},
        {"waiver_budget_used": -15, "waiver_position": 3},  # money traded in
        {"waiver_budget_used": 130, "waiver_position": 1},  # nothing left
        {"waiver_budget_used": 5, "eliminated": 9},  # out of a guillotine league
        waiver_type=2,
        waiver_budget=100,
    )
    league.responses[f"/league/{LEAGUE}/transactions/2"] = [
        _claim(2, "w1", 40, "a"),
        _claim(1, "fa", 12, "b"),
        _claim(3, "r1", 90, "c", status="failed"),  # lost: not a winning bid
    ]
    league.responses[f"/league/{LEAGUE}/transactions/15"] = [_claim(1, "r2", 55, "d")]
    with _api() as api:
        response = api.get(ROUTE, params=WHO)
        tab = api.get(ADVICE, params=WHO).json()
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["mine"], body["budget"], body["order"]) == (1, 100, None)
    assert [(t["team"], t["left"], t["place"]) for t in body["teams"]] == [
        (2, 115, 3),
        (1, 70, 2),
        (3, 0, 1),
    ]
    assert [t["name"] for t in body["teams"]] == ["Team 2", "Red Kites", "Team 3"]
    assert [(b["amount"], b["week"], b["team"]) for b in body["biggest"]] == [
        (55, 15, 1),
        (40, 2, 2),
        (12, 2, 1),
    ]
    mine = next(t for t in body["teams"] if t["team"] == body["mine"])
    assert mine["left"] == tab["budgetLeft"]
    assert "claimPlace" not in tab


@pytest.mark.parametrize(("kind", "rule"), [(0, "rolling"), (1, "standings")])
def test_a_league_without_money_lists_the_claim_order(
    league: FakeSleeperAPI, kind: int, rule: str
) -> None:
    _teams(
        league,
        {"waiver_position": 4},
        {"waiver_position": 1},
        {},
        waiver_type=kind,
        waiver_budget=100,
    )
    with _api() as api:
        body = api.get(ROUTE, params=WHO).json()
        tab = api.get(ADVICE, params=WHO).json()
    assert (body["budget"], body["order"], body["biggest"]) == (None, rule, [])
    assert [(t["team"], t["place"]) for t in body["teams"]] == [(2, 1), (1, 4), (3, None)]
    assert all(t["left"] is None for t in body["teams"])
    assert tab["claimPlace"] == 4


def test_the_money_still_shows_when_the_weeks_cant_be_read(league: FakeSleeperAPI) -> None:
    _teams(league, {}, waiver_type=2, waiver_budget=100)
    league.responses[f"/league/{LEAGUE}/transactions/3"] = {"not": "a list"}
    with _api() as api:
        body = api.get(ROUTE, params=WHO).json()
    assert (body["teams"][0]["left"], body["biggest"]) == (100, [])


def test_what_the_sleeper_route_refuses(league: FakeSleeperAPI) -> None:
    _teams(league, {}, waiver_type=7)
    league.responses["/user/stranger"] = {"user_id": "999", "username": "stranger"}
    with _api() as api:
        assert api.get(ROUTE, params=WHO).status_code == 404  # no money, no order
        assert api.get(ROUTE, params={"user": "stranger"}).status_code == 404
        assert api.get(ROUTE).status_code == 422
    league.responses[f"/league/{LEAGUE}/rosters"] = {"not": "a list"}
    with _api() as api:
        assert api.get(ROUTE, params=WHO).status_code == 502


def _espn(**changes: Any) -> str:
    teams = [
        {"id": 3, "players": [1, 2, 3, 4, 5, 6, 7], "reserve": [6], "waiverRank": 2,
         "faabSpent": 99, "name": "Red Kites"},
        {"id": 5, "players": [11], "waiverRank": 1, "faabSpent": -10},
        {"id": 6, "players": [], "waiverRank": 3},
        {"id": 7, "players": [], "eliminatedInWeek": 4},
    ]  # fmt: skip
    return json.dumps(_snapshot(teams=teams, **changes))


def test_an_espn_league_with_money_shows_your_figure_as_the_tab_does() -> None:
    with _api() as api:
        assert api.get(f"{ESPN}/waiver-money").status_code == 404  # nothing read yet
        tab = api.post(f"{ESPN}/waivers", content=_espn()).json()
        response = api.get(f"{ESPN}/waiver-money")
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["mine"], body["budget"], body["order"], body["biggest"]) == (3, 100, None, [])
    assert body["readAt"] is not None
    assert [(t["team"], t["name"], t["left"]) for t in body["teams"]] == [
        (5, "Team 5", 110),
        (3, "Red Kites", 70),
        (6, "Team 6", None),
    ]
    assert tab["budgetLeft"] == 70
    assert "claimPlace" not in tab


def test_an_espn_league_without_money_shows_the_order() -> None:
    with _api() as api:
        tab = api.post(f"{ESPN}/waivers", content=_espn(faabBudget=None)).json()
        body = api.get(f"{ESPN}/waiver-money").json()
    assert tab["claimPlace"] == 2
    assert (body["budget"], [t["team"] for t in body["teams"]]) == (None, [5, 3, 6])


def test_an_espn_league_with_neither_has_no_list() -> None:
    bare = json.dumps(_snapshot(faabBudget=None))
    with _api() as api:
        assert api.post(f"{ESPN}/waivers", content=bare).status_code == 200
        assert api.get(f"{ESPN}/waiver-money").status_code == 404


def test_only_the_five_highest_winning_bids_are_listed() -> None:
    def move(paid: int | None, week: int, *gets: str) -> Activity:
        players = tuple(CardPlayer(p, f"P {p}") for p in gets)
        return Activity(ActivityKind.CLAIM, week, (ActivitySide(1, players),), paid=paid)

    moves = [move(p, w, "x") for p, w in [(3, 9), (8, 2), (8, 1), (0, 1), (5, 1), (4, 1), (2, 1)]]
    found = money.biggest_bids([*moves, move(None, 1, "y"), move(50, 1)])
    assert [(b.amount, b.week) for b in found] == [(8, 1), (8, 2), (5, 1), (4, 1), (3, 9)]
