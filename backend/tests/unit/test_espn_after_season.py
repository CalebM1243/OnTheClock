"""A finished ESPN league still has its scoring: the pages that only look something up in it
answer, as they do for a Sleeper league."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from ontheclock.api import steady
from ontheclock.waivers.espn_news import News
from ontheclock.waivers.service import WaiverService
from tests.conftest import FakeSleeperAPI
from tests.unit import test_api_player_view as view
from tests.unit.test_api_player_view import ESPN, STATS, _api, _espn_body, _Players
from tests.unit.test_splits import LISTED

league = view.league  # the fixture the test takes

#: Read the week after the league's last scoring period.
OVER = {"period": 11, "finalScoringPeriod": 10}


@pytest.mark.parametrize(
    "path",
    [
        "season-leaders?view=season&position=RB&per=total",
        "players/8/weeks/1/points",
        "players/8/splits",
        "players/8/seasons",
        "steady?position=RB",
    ],
)
def test_a_finished_league_still_answers_a_lookup(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    async def played(self: WaiverService, year: str, week: int) -> Any:
        return lambda: [], 1

    monkeypatch.setattr(WaiverService, "played_rows", played)
    league.router.get(url__regex=STATS).mock(return_value=httpx.Response(200, json=[]))
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        api.app.state.sleeper_players = SimpleNamespace(positions=lambda: LISTED)  # type: ignore[attr-defined]
        assert api.post(f"{ESPN}/waivers", json=_espn_body(**OVER)).status_code == 200
        # The league's week pages are over: the read is not "this week's" any more.
        assert api.get(f"{ESPN}/hurt").status_code == 409
        response = api.get(f"{ESPN}/{path}")
    assert response.status_code == 200, response.text


def test_a_finished_league_marks_nobody_when_the_season_cant_be_read(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def unread(*args: Any) -> None:
        return None

    async def never(*args: Any) -> None:
        raise AssertionError("a finished league is not worked out as one being played")

    monkeypatch.setattr(steady, "_season", unread)
    monkeypatch.setattr(steady, "_espn_read", never)
    with _api() as api:
        assert api.post(f"{ESPN}/waivers", json=_espn_body(**OVER)).status_code == 200
        response = api.get(f"{ESPN}/steady?position=RB")
    assert response.status_code == 200, response.text
    assert not any(row["mine"] for row in response.json()["players"])


class _MovedOn:
    """The NFL has passed the week the league was read in."""

    async def read(self, *args: Any) -> News:
        return News(True, {}, None, None)

    async def week_now(self, season: int) -> None:
        return None


def test_last_weeks_read_of_a_league_still_playing_is_asked_for_again(
    league: FakeSleeperAPI,
) -> None:
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        assert api.post(f"{ESPN}/waivers", json=_espn_body()).status_code == 200
        api.app.state.espn_news = _MovedOn()  # type: ignore[attr-defined]
        response = api.get(f"{ESPN}/steady?position=RB")
    assert response.status_code == 409, response.text
    assert "open it on ESPN again" in response.json()["detail"]
