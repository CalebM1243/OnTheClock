"""A slow draft's nightly pause and "no limit", and a feed let go in the middle (#1580)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.draft_clock import NO_LIMIT, pause_of
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI, load_sleeper

SCENARIO = "league_snake_3rr"
DRAFT = load_sleeper(SCENARIO, "draft")
LIVE = f"/api/v1/sleeper/drafts/{DRAFT['draft_id']}/live"
PATH = f"/draft/{DRAFT['draft_id']}"
ON = {"autopause_enabled": 1, "autopause_start_time": 180, "autopause_end_time": 900}


@pytest.mark.parametrize(
    ("settings", "pause"),
    [
        (ON, (180, 900)),
        (ON | {"autopause_start_time": 1320, "autopause_end_time": 360}, (1320, 360)),
        (ON | {"autopause_enabled": "1"}, (180, 900)),
        (ON | {"autopause_enabled": 0}, None),  # the times may be left behind
        ({"autopause_start_time": 180, "autopause_end_time": 900}, None),
        ({"autopause_enabled": 1, "autopause_start_time": 180}, None),
        (ON | {"autopause_end_time": 180}, None),
        (ON | {"autopause_end_time": 1440}, None),
        (ON | {"autopause_start_time": -1}, None),
        (ON | {"autopause_start_time": "soon"}, None),
        (ON | {"autopause_start_time": True}, None),
        ({}, None),
    ],
)
def test_the_pause_in_a_drafts_settings(settings: dict[str, Any], pause: object) -> None:
    assert pause_of(settings) == pause


def answered(fake: FakeSleeperAPI, **settings: Any) -> None:
    fake.load_scenario(SCENARIO)
    fake.responses[PATH] = DRAFT | {
        "status": "drafting",
        "settings": DRAFT["settings"] | settings,
    }


@pytest.fixture
def app() -> Iterator[TestClient]:
    with TestClient(create_app(Settings(environment="test"))) as client:
        yield client


def test_the_live_board_says_when_the_clock_stops_at_night(
    fake_sleeper: FakeSleeperAPI, app: TestClient
) -> None:
    answered(fake_sleeper, pick_timer=28800, **ON)
    body = app.get(LIVE).json()
    assert body["snapshot"]["context"]["settings"]["pickTimerSeconds"] == 28800
    assert (body["pauseStartMinute"], body["pauseEndMinute"]) == (180, 900)


def test_sleepers_number_for_no_limit_is_no_timer(
    fake_sleeper: FakeSleeperAPI, app: TestClient
) -> None:
    answered(fake_sleeper, pick_timer=NO_LIMIT, **ON)
    body = app.get(LIVE).json()
    assert body["snapshot"]["context"]["settings"]["pickTimerSeconds"] is None
    assert body["pauseStartMinute"] is None


@pytest.mark.parametrize("timer", [0, None])
def test_a_draft_without_a_timer_has_no_pause_to_tell(
    fake_sleeper: FakeSleeperAPI, app: TestClient, timer: int | None
) -> None:
    answered(fake_sleeper, pick_timer=timer, **ON)
    body = app.get(LIVE).json()
    assert body["snapshot"]["context"]["settings"]["pickTimerSeconds"] == timer
    assert body["pauseStartMinute"] is None


def test_the_channel_says_the_same_as_the_board(
    fake_sleeper: FakeSleeperAPI, app: TestClient
) -> None:
    answered(fake_sleeper, pick_timer=28800, **ON)
    with app.websocket_connect(f"/api/v1/sleeper/drafts/{DRAFT['draft_id']}/channel") as socket:
        socket.send_json({})
        message = socket.receive_json()
    assert (message["type"], message["pauseStartMinute"]) == ("live", 180)
    assert message["pauseEndMinute"] == 900
