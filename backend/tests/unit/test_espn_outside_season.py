"""What an ESPN league's pages get after its season and before week 1: what outlives a
season is still given, and a season not begun is said as that, not as "not read"."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.waivers import WEEK_ONE
from ontheclock.waivers.service import WaiverService
from tests.unit.test_api_practice import espn_snapshot
from tests.unit.test_espn_season_over import TEXT, _post
from tests.unit.test_espn_sleeper_word import ROUTE, _app

OVER = {"period": 18, "finalScoringPeriod": 17}


@pytest.mark.parametrize("page", ["rules", "trade-league?rosters=true"])
def test_a_finished_league_still_has_its_rules_and_teams(page: str) -> None:
    with TestClient(_app()) as api:
        _post(api, **OVER)
        answer = api.get(f"{ROUTE}/{page}")
    assert answer.status_code == 200, answer.text


@pytest.mark.parametrize("page", ["allowed", "week-leaders"])
def test_a_finished_league_is_not_told_its_season_ended_on_a_look_back_page(page: str) -> None:
    with TestClient(_app()) as api:
        _post(api, **OVER)
        answer = api.get(f"{ROUTE}/{page}")
    assert answer.json().get("detail") != TEXT


@pytest.mark.parametrize("page", ["trade-league", "waivers", "lineup"])
def test_a_finished_league_has_nothing_to_trade_or_set(page: str) -> None:
    with TestClient(_app()) as api:
        _post(api, **OVER)
        answer = api.get(f"{ROUTE}/{page}")
    assert (answer.status_code, answer.json()["detail"]) == (409, TEXT)


def _league_page_only(api: TestClient, **draft: Any) -> None:
    snapshot = espn_snapshot()
    snapshot["league"]["draftDetail"] = draft
    sent = api.post(f"{ROUTE}/practice", content=json.dumps(snapshot))
    assert sent.status_code == 200, sent.text


PAGES = ["trade-league?rosters=true", "streamers", "week-leaders"]


@pytest.mark.parametrize("page", PAGES)
def test_before_the_draft_a_weekly_page_says_the_season_starts_with_week_1(page: str) -> None:
    with TestClient(_app()) as api:
        _league_page_only(api, drafted=False, inProgress=False)
        answer = api.get(f"{ROUTE}/{page}")
    assert (answer.status_code, answer.json()["detail"]) == (409, WEEK_ONE)


@pytest.mark.parametrize(
    ("state", "status"),
    [(None, 409), (("2025", 18), 409), (("2026", 3), 404)],
)
def test_a_drafted_league_waits_only_until_its_season_is_on(
    state: tuple[str, int] | None, status: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(WaiverService, "nfl_week", AsyncMock(return_value=state))
    with TestClient(_app()) as api:
        _league_page_only(api, drafted=True, inProgress=False)
        answer = api.get(f"{ROUTE}/trade-league")
    assert answer.status_code == status, answer.text


@pytest.mark.parametrize("page", PAGES)
def test_a_league_never_read_is_still_not_found(page: str) -> None:
    with TestClient(_app()) as api:
        assert api.get(f"{ROUTE}/{page}").status_code == 404


def test_the_league_list_has_every_teams_name() -> None:
    with TestClient(_app()) as api:
        _league_page_only(api, drafted=False, inProgress=False)
        (listed,) = api.get("/api/v1/practice/espn-leagues").json()
    assert len(listed["teamNames"]) == listed["teams"]
    assert all(listed["teamNames"])
