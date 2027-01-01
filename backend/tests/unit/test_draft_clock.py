"""A slow draft's nightly pause and "no limit", and a feed let go in the middle (#1580)."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.api import draft_clock
from ontheclock.api.draft_clock import (
    NO_LIMIT,
    READ_EVERY_SECONDS,
    RETRY_SECONDS,
    DraftClocks,
    pause_of,
)
from ontheclock.config import Settings
from ontheclock.engine.state import DraftEngine
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI, load_sleeper
from tests.factories import make_context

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


class SlowSettings:
    """Sleeper's settings, answered only when ``go`` is set."""

    def __init__(self) -> None:
        self.answer: dict[str, Any] | PlatformUnavailableError = ON
        self.go = asyncio.Event()
        self.go.set()
        self.reads = 0

    async def get_draft_settings(self, draft_id: str) -> dict[str, Any]:
        self.reads += 1
        await self.go.wait()
        if isinstance(self.answer, PlatformUnavailableError):
            raise self.answer
        return self.answer


def slow_draft() -> DraftEngine:
    context = make_context()
    settings = context.settings.model_copy(update={"pick_timer_seconds": 28800})
    return DraftEngine(context.model_copy(update={"settings": settings}))


async def settled() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


async def test_the_hours_stay_while_they_are_read_again() -> None:
    sleeper, now, engine = SlowSettings(), [0.0], slow_draft()
    clocks = DraftClocks(sleeper, monotonic=lambda: now[0])  # type: ignore[arg-type]
    assert await clocks.pause(engine) == (180, 900)
    now[0] += READ_EVERY_SECONDS
    sleeper.go.clear()
    sleeper.answer = ON | {"autopause_end_time": 600}
    for _ in range(3):  # at once, for every page that looks during the read
        assert await asyncio.wait_for(clocks.pause(engine), 0.5) == (180, 900)
    sleeper.go.set()
    await settled()
    assert await clocks.pause(engine) == (180, 600)
    assert sleeper.reads == 2


async def test_the_hours_stay_when_reading_them_again_fails() -> None:
    sleeper, now, engine = SlowSettings(), [0.0], slow_draft()
    clocks = DraftClocks(sleeper, monotonic=lambda: now[0])  # type: ignore[arg-type]
    await clocks.pause(engine)
    now[0] += READ_EVERY_SECONDS
    sleeper.answer = PlatformUnavailableError("down")
    await clocks.pause(engine)
    await settled()
    assert await clocks.pause(engine) == (180, 900)
    assert sleeper.reads == 2
    now[0] += RETRY_SECONDS
    sleeper.answer = ON | {"autopause_enabled": 0}
    await clocks.pause(engine)
    await settled()
    assert await clocks.pause(engine) is None


async def test_a_slow_first_read_holds_the_board_back_only_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(draft_clock, "WAIT_SECONDS", 0.01)
    sleeper, engine = SlowSettings(), slow_draft()
    clocks = DraftClocks(sleeper)  # type: ignore[arg-type]
    sleeper.go.clear()
    assert await clocks.pause(engine) is None
    monkeypatch.setattr(draft_clock, "WAIT_SECONDS", 60.0)
    assert await asyncio.wait_for(clocks.pause(engine), 0.5) is None
    sleeper.go.set()
    await settled()
    assert await clocks.pause(engine) == (180, 900)
    assert sleeper.reads == 1
