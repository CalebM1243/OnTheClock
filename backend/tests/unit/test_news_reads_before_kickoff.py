"""The routes read injury news again within minutes before any kickoff (issue #1284)."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.api.waivers import _news_seconds, get_waivers_of
from ontheclock.waivers.matchup import Game, GameLines, WeekLines
from ontheclock.waivers.news import CALM_SECONDS, QUICK_SECONDS
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import _api
from tests.unit.test_trades_api import LEAGUE, PROJECTED, ROUTE, _row, league

__all__ = ["league"]  # the Sleeper fixture, used by name

EASTERN = ZoneInfo("America/New_York")
KICKOFF = datetime(2026, 12, 16, 20, 0, tzinfo=EASTERN)  # a Wednesday night


class _Lines(GameLines):
    def __init__(self, kickoff: datetime | None) -> None:
        super().__init__(clock=lambda: KICKOFF - timedelta(minutes=95))
        self._kickoff = kickoff

    async def week(self, season: int, week: int) -> WeekLines | None:
        if self._kickoff is None:
            return None
        game = Game(None, None, True, self._kickoff)
        return WeekLines({"KC": game}, self.now())


class _Time:
    def __init__(self) -> None:
        self.seconds = 1000.0
        self.now = KICKOFF - timedelta(minutes=95)

    def pass_time(self, minutes: float) -> None:
        self.seconds += minutes * 60
        self.now += timedelta(minutes=minutes)


def _timed(api: TestClient, time: _Time, kickoff: datetime | None) -> None:
    service = get_waivers_of(api.app)  # type: ignore[arg-type]
    service._monotonic = lambda: time.seconds
    service._clock = lambda: time.now
    service._lines = _Lines(kickoff)


@pytest.mark.parametrize(("kickoff", "told"), [(KICKOFF, True), (None, False)])
def test_the_lineup_tab_shows_a_scratch_before_a_wednesday_game(
    league: FakeSleeperAPI, kickoff: datetime | None, told: bool
) -> None:
    out: list[str] = []
    reads: list[str] = []

    def rows(request: httpx.Request) -> httpx.Response:
        reads.append(str(request.url))
        ruled = [_row(p, "QB", 20, "Out") for p in out]
        return httpx.Response(200, json=[r for r in PROJECTED if r["player_id"] not in out] + ruled)

    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        league.router.get(url__startswith=f"{base}/projections/").mock(side_effect=rows)
    league.router.get(url__regex=r".*/stats/nfl/.*").mock(return_value=httpx.Response(200, json=[]))
    league.responses[f"/league/{LEAGUE}/matchups/9"] = [
        {"roster_id": 1, "matchup_id": 1, "starters": ["q1", "r1", "w1"]},
        {"roster_id": 2, "matchup_id": 1, "starters": ["q2", "r2", "w2"]},
    ]
    time = _Time()
    with _api() as api:
        _timed(api, time, kickoff)

        def shows_him_out() -> bool:
            answer = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
            assert answer.status_code == 200, answer.text
            return "'injury': 'Out'" in str(answer.json())

        assert not shows_him_out()
        before = len(reads)
        out.append("q1")
        time.pass_time(6)
        assert shows_him_out() is told
        # Without a game to read for, nothing is read again inside half an hour.
        assert (len(reads) > before) is told


@pytest.mark.parametrize(
    ("kickoff", "seconds"),
    [
        (KICKOFF, QUICK_SECONDS),
        (KICKOFF + timedelta(days=1), CALM_SECONDS),
        (None, CALM_SECONDS),
    ],
)
async def test_espn_leagues_read_as_often(kickoff: datetime | None, seconds: int) -> None:
    assert await _news_seconds(_Lines(kickoff), 2026, 15) == seconds
