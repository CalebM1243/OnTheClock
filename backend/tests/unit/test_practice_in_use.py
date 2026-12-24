"""Practice drafts that someone is working in count as drafts under way (#1033): an
automatic deploy waits for them, as a restart would end them. Only ``/healthz`` counts
them; the in-season captures' ``busy`` test does not."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from ontheclock.config import Settings
from ontheclock.main import _drafts_under_way, _practice_in_use, create_app
from ontheclock.practice.drafts import PracticeLimits
from ontheclock.practice.league import PracticeSettings
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_practice import PRACTICE, practice_api, start
from tests.unit.test_practice_drafts import SETTINGS, drafts, take_best

HAND = PracticeSettings(teams=4, bench=6, slot=2, mode="byHand")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class OneLive:
    """A channel hub with one real draft under way."""

    def drafts_under_way(self) -> int:
        return 1


async def test_a_new_draft_counts_and_stops_after_ten_idle_minutes() -> None:
    clock = Clock()
    held = drafts(monotonic=clock)
    assert held.in_use() == 0
    await held.create(SETTINGS, owner=None, client="c")
    assert held.in_use() == 1
    clock.now += 599
    assert held.in_use() == 1
    clock.now += 2
    assert held.in_use() == 0


async def test_a_by_hand_board_counts_for_thirty_minutes() -> None:
    clock = Clock()
    held = drafts(monotonic=clock)
    await held.create(HAND, owner=None, client="c")
    clock.now += 29 * 60
    assert held.in_use() == 1
    clock.now += 2 * 60
    assert held.in_use() == 0


async def test_a_pick_starts_the_time_again() -> None:
    clock = Clock()
    held = drafts(monotonic=clock)
    draft = await held.create(SETTINGS, owner=None, client="c")
    clock.now += 500
    await take_best(draft)  # type: ignore[arg-type]
    clock.now += 500
    assert held.in_use() == 1
    clock.now += 200
    assert held.in_use() == 0


async def test_a_finished_ended_or_expired_draft_does_not_count() -> None:
    clock = Clock()
    held = drafts(monotonic=clock, limits=PracticeLimits(idle_seconds=700.0, active_seconds=900.0))
    ended = await held.create(SETTINGS, owner=None, client="a")
    done = await held.create(SETTINGS, owner=None, client="b")
    while not done.complete:
        await take_best(done)  # type: ignore[arg-type]
    assert held.in_use() == 1  # the finished one is out
    held.end(ended.draft_id)
    assert held.in_use() == 0
    fresh = await held.create(SETTINGS, owner=None, client="c")
    clock.now += 650
    assert fresh.in_use()
    clock.now += 100  # past idle_seconds: expired, though active_seconds is 900
    assert not fresh.in_use()
    assert held.in_use() == 0


@pytest.mark.parametrize("name", ["active_seconds", "by_hand_active_seconds"])
def test_the_limits_must_be_positive(name: str) -> None:
    with pytest.raises(ValueError, match=name):
        PracticeLimits(**{name: 0.0})  # type: ignore[arg-type]


def test_the_defaults() -> None:
    limits = PracticeLimits()
    assert (limits.active_seconds, limits.by_hand_active_seconds) == (600.0, 1800.0)


def test_before_the_service_exists_the_count_is_zero() -> None:
    app = create_app(Settings(environment="test"))
    assert _practice_in_use(app) == 0  # not started: no practice_drafts on the state


def test_healthz_counts_a_practice_draft_but_the_captures_do_not(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with practice_api(tmp_path) as api:
        app: Any = api.app
        assert api.get("/healthz").json()["liveDrafts"] == 0
        draft_id = start(api)["draftId"]
        assert api.get("/healthz").json()["liveDrafts"] == 1
        assert _drafts_under_way(app) == 0  # what the captures' busy test reads
        app.state.live_channels = OneLive()  # a real draft too
        assert api.get("/healthz").json()["liveDrafts"] == 2
        del app.state.live_channels
        assert api.delete(f"{PRACTICE}/{draft_id}").status_code == 204
        assert api.get("/healthz").json()["liveDrafts"] == 0
