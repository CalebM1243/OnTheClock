"""A league that hasn't drafted (issue #954): the server says whether an ESPN league has
drafted, an empty team gets no claims, and only ESPN is told to update the extension."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.lineups.advice import advise
from ontheclock.main import create_app
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.live import Trending
from ontheclock.waivers.service import SEASON_IS_OVER, not_in_season
from tests.unit.test_lineup_api import _week
from tests.unit.test_waiver_alerts import AT, _advise, _player, _team
from tests.unit.test_waiver_espn import LEAGUE as ESPN_LEAGUE
from tests.unit.test_waiver_espn import _snapshot as _espn_snapshot

EXTENSION_NOTE = "Update the extension to compare them."
NOW = datetime(2026, 12, 15, tzinfo=UTC)


def test_a_team_with_no_players_is_never_told_to_claim_anyone() -> None:
    players = _team() | {"hot": _player("hot", Position.RB, 25.0, 25.0)}
    trending = Trending({"hot": 900}, AT)
    assert _advise(players, ["q1", "r1", "r2", "w1", "w2", "r3"], trending=trending).alerts
    assert _advise(players, [], trending=trending).alerts == ()


def _espn() -> dict[str, Any]:
    snapshot = _espn_snapshot()
    snapshot["teams"][0].pop("starters", None)
    return snapshot


def test_espn_without_a_set_lineup_is_told_to_update_the_extension() -> None:
    week = _week(_espn())
    assert week.mine.starters is None
    assert EXTENSION_NOTE in " ".join(advise(week).notes)


def test_a_sleeper_team_without_starters_is_not() -> None:
    week = _week(_espn())
    sleeper = replace(week, mine=replace(week.mine, in_slot_order=True, starters=None))
    assert EXTENSION_NOTE not in " ".join(advise(sleeper).notes)


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def _drafted_after_post(*, empty: str, period: int) -> bool | None:
    """The kept ``drafted`` after a read where ``empty`` says whose rosters are empty:
    ``all``, ``some`` (the first team only) or ``none``."""
    raw = EspnWaiverSnapshot.model_validate(_espn_snapshot()).model_dump(by_alias=True)
    raw["period"] = period
    for i, team in enumerate(raw["teams"]):
        if empty == "all" or (empty == "some" and i == 0):
            team["players"], team["reserve"], team["starters"] = [], [], None
    with _api() as api:
        sent = api.post(f"/api/v1/espn/leagues/{ESPN_LEAGUE}/waivers", content=json.dumps(raw))
        assert sent.status_code == 200, sent.text
        listed = api.get("/api/v1/espn/leagues").json()
    assert [k["leagueId"] for k in listed] == [ESPN_LEAGUE]
    drafted: bool | None = listed[0]["drafted"]
    return drafted


@pytest.mark.parametrize(
    ("empty", "period", "drafted"),
    [
        ("none", 1, True),
        ("none", 16, True),
        ("some", 16, True),  # some teams full: drafted, whatever else is empty
        ("some", 1, True),
        ("all", 1, False),  # before week 2: not drafted
        ("all", 2, None),  # an empty read in season says nothing
        ("all", 16, None),
    ],
)
def test_an_espn_league_is_called_undrafted_only_before_the_season(
    empty: str, period: int, drafted: bool | None
) -> None:
    assert _drafted_after_post(empty=empty, period=period) is drafted


@pytest.mark.parametrize(
    ("state", "season", "week", "said"),
    [
        ({"season": "2026", "season_type": "regular"}, "2026", 9, None),
        ({"season": "2026", "season_type": "pre"}, "2026", 0, "before"),
        ({"season": "2026", "season_type": "off"}, "2026", 0, "before"),
        ({"season": "2026", "season_type": "post"}, "2026", 1, "over"),  # the NFL playoffs
        ({"season": "2027", "season_type": "pre"}, "2026", 0, "over"),  # a later season
        ({"season": "2027", "season_type": "regular"}, "2026", 3, "over"),
        ({"season": "2026", "season_type": "pre"}, "2027", 0, "before"),  # not begun
        ({"season": "2026", "season_type": "regular"}, "2027", 3, "not playing"),
        ({"season": "2026", "season_type": "regular"}, "2026", 19, "not playing"),
        ({"season": "2026", "season_type": "regular"}, "2026", None, "before"),
        ({"season": "x", "season_type": "post"}, "2026", 1, "before"),
    ],
)
def test_a_league_past_its_season_is_not_one_that_hasnt_started(
    state: dict[str, str], season: str, week: int | None, said: str | None
) -> None:
    why = not_in_season(state, season, week, "advice is for the regular season")
    expected = {
        None: None,
        "before": "advice is for the regular season",
        "over": SEASON_IS_OVER,
        "not playing": "this league is not playing this season",
    }[said]
    assert why == expected
