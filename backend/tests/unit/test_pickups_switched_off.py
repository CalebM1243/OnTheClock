"""Leagues whose commissioner has pickups switched off (issue #1565): the advice is
left out, not changed, and every other league's answer stays as it was."""

from __future__ import annotations

from typing import Any

import pytest

from ontheclock.api.waivers import WaiverAdvice, WaiverAlert
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import LEAGUE, ROUTE, TRENDING, _api, _league_with, league

__all__ = ["league"]  # the Sleeper fixture, used by name

GONE = {
    "addsOff": True,
    "moves": [],
    "streams": [],
    "linesAt": None,
    "trending": [],
    "trendingAt": None,
    "budgetLeft": None,
    "lockHold": "",
    "lookAgain": None,
}


def _read(league: FakeSleeperAPI, **settings: Any) -> dict[str, Any]:
    _league_with(league, settings=settings)
    with _api() as api:
        body: dict[str, Any] = api.get(ROUTE, params={"user": "me_user"}).json()
    return body


def test_no_pickup_is_suggested_and_nothing_else_changes(league: FakeSleeperAPI) -> None:
    before = league.responses[f"/league/{LEAGUE}"].get("settings") or {}
    league.responses[TRENDING] = [{"player_id": "fa", "count": 4321}]
    on = _read(league, **before)
    off = _read(league, **before, disable_adds=1)
    assert "addsOff" not in on
    assert on["moves"]
    assert on["trending"]
    news = [{**a, "replacement": None} for a in on["alerts"] if a["kind"] != "rising"]
    assert off == {**on, **GONE, "alerts": news, "projectionsAt": off["projectionsAt"]}


@pytest.mark.parametrize("value", [0, None, "1"])
def test_any_other_value_leaves_pickups_on(league: FakeSleeperAPI, value: Any) -> None:
    body = _read(league, disable_adds=value)
    assert "addsOff" not in body
    assert body["moves"]


def test_the_setting_is_read_each_time(league: FakeSleeperAPI) -> None:
    """A commissioner may switch pickups back on any day."""
    assert _read(league, disable_adds=1)["addsOff"] is True
    assert "addsOff" not in _read(league, disable_adds=0)


def test_news_keeps_the_teams_own_players_without_a_pickup(league: FakeSleeperAPI) -> None:
    with _api() as api:
        advice = WaiverAdvice.model_validate(api.get(ROUTE, params={"user": "me_user"}).json())
    move, player = advice.moves[0], advice.roster[0]
    hurt = WaiverAlert(
        kind="injury",
        player=player,
        in_lineup=True,
        points_at_stake=4.0,
        weeks=3,
        action="replace",
        replacement=move,
    )
    rising = hurt.model_copy(update={"kind": "rising", "action": "claim", "player": move.add})
    off = advice.model_copy(update={"alerts": [rising, hurt]}).without_adds()
    assert off.alerts == [hurt.model_copy(update={"replacement": None})]
    assert off.roster == advice.roster
