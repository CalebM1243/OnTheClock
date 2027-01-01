"""Reading a Sleeper league for an alert: fresh numbers on any day, and what counts as
not read."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import pytest

from ontheclock.adapters.errors import NotFoundError, PlatformUnavailableError
from ontheclock.alerts_push.loop import MAX_AGE_SECONDS, Read, SleeperReader, running
from ontheclock.alerts_push.store import League
from ontheclock.waivers.matchup import GameLines
from ontheclock.waivers.service import LeagueNotReadyError
from tests.unit.test_alerts_loop import SUNDAY, at, fine, slate, week

NOW = SUNDAY - timedelta(minutes=40)


class Waivers:
    def __init__(self, age: timedelta = timedelta()) -> None:
        self.age = age
        self.asked: list[tuple[str, int, float]] = []

    async def week_rows(
        self, season: str, number: int, *, max_age: float
    ) -> tuple[list[Any], datetime]:
        self.asked.append((season, number, max_age))
        return [], NOW - self.age


class Lineups:
    def __init__(self, answer: Callable[[], Any]) -> None:
        self.answer = answer

    async def week(
        self, league_id: str, username: str, *, drops: bool, game_day: bool = False, **_: Any
    ) -> Any:
        assert not drops  # a second read, for the pages only
        return self.answer()


def _read(waivers: Waivers, lineups: Lineups) -> Read:
    reader = SleeperReader(waivers, lineups, clock=lambda: NOW)  # type: ignore[arg-type]
    return asyncio.run(reader(1, League("sleeper", "777", "someone"), slate(BUF=SUNDAY)))


def test_the_numbers_are_at_most_five_minutes_old() -> None:
    waivers = Waivers()
    found = week(fine(), ["A"])
    assert _read(waivers, Lineups(lambda: found)) == Read(found)
    assert waivers.asked == [("2027", 4, MAX_AGE_SECONDS)]


def test_an_old_copy_kept_through_an_outage_is_not_a_read() -> None:
    read = _read(Waivers(timedelta(minutes=11)), Lineups(lambda: week(fine(), ["A"])))
    assert read == Read(failed=True)


def test_another_weeks_answer_is_not_a_read() -> None:
    assert _read(Waivers(), Lineups(lambda: week(fine(), ["A"], number=3))) == Read(failed=True)


def _raising(error: Exception) -> Lineups:
    def answer() -> Any:
        raise error

    return Lineups(answer)


@pytest.mark.parametrize("error", [LeagueNotReadyError("over"), NotFoundError("gone")])
def test_a_league_that_is_over_or_gone_is_left_alone(error: Exception) -> None:
    assert _read(Waivers(), _raising(error)) == Read()


def test_sleeper_being_down_is_a_failed_read_that_names_nobody(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="ontheclock.alerts_push"):
        read = _read(Waivers(), _raising(PlatformUnavailableError("league 777 failed")))
    assert read == Read(failed=True)
    assert "777" not in caplog.text


def test_the_schedule_gives_the_week_to_come(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = GameLines(clock=lambda: at("2027-10-01", "09:00"))

    async def none(_limit: float = 0.0) -> None:
        return None

    monkeypatch.setattr(lines, "_fresh", none)
    assert asyncio.run(lines.upcoming()) is None


def test_no_loop_when_alerts_are_off() -> None:
    async def go() -> None:
        async with running(None):
            assert len(asyncio.all_tasks()) == 1

    asyncio.run(go())
