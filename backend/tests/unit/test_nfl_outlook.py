"""The week's weather and expected points (issue #2145). Offline: a made-up schedule and a
made-up NOAA."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from ontheclock.adapters.hrrr import kickoff_hour
from ontheclock.api import nfl_outlook
from ontheclock.domain.nfl import NFL_TEAMS
from ontheclock.lineups.outlook import CITIES, askable, expected, forecasts, row, rows
from ontheclock.lineups.rain import STADIUMS
from ontheclock.waivers.matchup import Game, Slate, Venue, WeekLines

KICK = datetime(2027, 10, 3, 17, 0, tzinfo=UTC)
NOW = KICK - timedelta(hours=20)
OPEN = Venue("BUF00", "Highmark Stadium", "outdoors", "Home")


def game(
    venue: Venue | None = OPEN, spread: float | None = 3.0, total: float | None = 44.0
) -> Game:
    return Game(spread, total, True, KICK, venue)


WET = {kickoff_hour(KICK): {"BUF00": (2.0, 50.0)}}


@pytest.mark.parametrize(
    ("spread", "total", "home", "away"),
    [(3.0, 44.0, 23.5, 20.5), (-7.0, 41.0, 17.0, 24.0), (0.0, 37.5, 18.8, 18.7)],
)
def test_expected_points_by_hand_for_a_home_favorite_and_an_away_one(
    spread: float, total: float, home: float, away: float
) -> None:
    out = row("MIA", "BUF", game(spread=spread, total=total), NOW, {})
    assert (out.home_points, out.away_points) == (home, away)


def test_no_line_leaves_the_figure_out() -> None:
    for spread, total in ((None, 44.0), (3.0, None)):
        out = row("MIA", "BUF", game(spread=spread, total=total), NOW, {})
        assert out.home_points is None
        assert out.away_points is None
        assert expected(game(spread=spread, total=total)) is None


def test_rain_is_marked_and_counted_within_a_day() -> None:
    out = row("MIA", "BUF", game(), NOW, WET)
    assert (out.sky, out.rain, out.counted, out.rain_mm, out.temp_f) == (
        "ready",
        True,
        True,
        2.0,
        50,
    )
    early = row("MIA", "BUF", game(), KICK - timedelta(hours=30), WET)
    assert early.rain
    assert not early.counted
    snow = row("MIA", "BUF", game(), NOW, {kickoff_hour(KICK): {"BUF00": (2.0, 20.0)}})
    assert not snow.rain


@pytest.mark.parametrize(
    ("venue", "roof", "sky"),
    [
        (Venue("DET00", "Ford Field", "dome", "Home"), "dome", "indoors"),
        (Venue("ATL97", "Mercedes-Benz Stadium", "", "Home"), "may_close", "none"),
        (Venue("ATL97", "Mercedes-Benz Stadium", "closed", "Home"), "closed", "indoors"),
        (Venue("LON02", "Tottenham Stadium", "outdoors", "Neutral"), "outdoors", "nowhere"),
        (Venue("BUF00", "Somewhere Else", "outdoors", "Neutral"), "outdoors", "nowhere"),
        (None, "unknown", "none"),
    ],
)
def test_domes_moving_roofs_and_games_abroad(venue: Venue | None, roof: str, sky: str) -> None:
    out = row("MIA", "BUF", game(venue), NOW, WET)
    assert (out.roof, out.sky, out.rain) == (roof, sky, False)


def test_a_neutral_game_has_no_city() -> None:
    abroad = Venue("LON02", "Tottenham Stadium", "outdoors", "Neutral")
    assert row("MIA", "JAX", game(abroad), NOW, {}).city is None
    assert row("MIA", "BUF", game(), NOW, {}).city == "Buffalo"


def test_every_club_has_a_city() -> None:
    assert set(CITIES) == set(NFL_TEAMS)
    assert STADIUMS  # the table the rain rule reads


def test_too_far_off_says_when_and_asks_nothing() -> None:
    far = KICK - timedelta(days=4)
    out = row("MIA", "BUF", game(), far, {})
    assert out.sky == "later"
    assert out.forecast_from == KICK - timedelta(hours=42)
    assert askable(game(), far) is None
    assert askable(game(), NOW) == "BUF00"


def test_noaa_down_says_unread() -> None:
    assert row("MIA", "BUF", game(), NOW, {kickoff_hour(KICK): None}).sky == "unread"


def test_a_started_game_uses_only_what_is_held() -> None:
    class Held:
        def held(self, _: datetime) -> None:
            return None

        def pending(self, _: datetime) -> bool:
            return False

        async def weather(self, _: datetime) -> None:
            raise AssertionError("asked about a game that has started")

    now = KICK + timedelta(hours=1)
    found, reading = asyncio.run(forecasts([game()], Held(), now))  # type: ignore[arg-type]
    assert not reading
    assert row("MIA", "BUF", game(), now, found).sky == "none"


def test_games_come_in_order_of_kickoff() -> None:
    later = Game(1.0, 40.0, True, KICK + timedelta(hours=3), OPEN)
    week = WeekLines({"BUF": game(), "NE": later}, NOW)
    found = rows([("NYJ", "NE", later.kickoff), ("MIA", "BUF", KICK)], week, NOW, {})
    assert [g.home for g in found] == ["BUF", "NE"]


class Lines:
    def __init__(self, over: bool = False) -> None:
        self.over = over
        self.reads = 0

    def now(self) -> datetime:
        return NOW

    async def upcoming(self) -> Slate | None:
        self.reads += 1
        return None if self.over else Slate(2027, 18, {"BUF": KICK})

    async def week(self, *_: int) -> WeekLines:
        return WeekLines({"BUF": game()}, NOW)

    async def pairs(self, *_: int) -> list[tuple[str, str, datetime]]:
        return [("MIA", "BUF", KICK)]


class Noaa:
    def __init__(self) -> None:
        self.asked: list[datetime] = []

    async def weather(self, hour: datetime) -> dict[str, tuple[float, float]]:
        self.asked.append(hour)
        await asyncio.sleep(0)
        return WET[hour]

    def held(self, _: datetime) -> None:
        return None

    def pending(self, _: datetime) -> bool:
        return False


def request_of(lines: Lines, noaa: Noaa) -> Any:
    state = SimpleNamespace(settings=SimpleNamespace(rain=True), hrrr=noaa, game_lines=lines)
    return SimpleNamespace(app=SimpleNamespace(state=state))


def test_fifty_visitors_make_one_outside_read(monkeypatch: pytest.MonkeyPatch) -> None:
    lines, noaa = Lines(), Noaa()
    monkeypatch.setattr(nfl_outlook, "get_game_lines", lambda _: lines)
    request = request_of(lines, noaa)

    async def all_at_once() -> list[nfl_outlook.OutlookOut]:
        return await asyncio.gather(*(nfl_outlook.nfl_outlook(request) for _ in range(50)))

    answers = asyncio.run(all_at_once())
    assert lines.reads == 1
    assert len(noaa.asked) == 1
    assert all(a.games[0].rain for a in answers)
    assert answers[0].week == 18


def test_after_the_season_there_is_no_week(monkeypatch: pytest.MonkeyPatch) -> None:
    lines, noaa = Lines(over=True), Noaa()
    monkeypatch.setattr(nfl_outlook, "get_game_lines", lambda _: lines)
    answer = asyncio.run(nfl_outlook.nfl_outlook(request_of(lines, noaa)))
    assert answer.week is None
    assert answer.games == []
    assert noaa.asked == []


def test_no_schedule_is_a_503(monkeypatch: pytest.MonkeyPatch) -> None:
    lines, noaa = Lines(), Noaa()

    async def nothing(*_: int) -> None:
        return None

    lines.week = nothing  # type: ignore[assignment,method-assign]
    monkeypatch.setattr(nfl_outlook, "get_game_lines", lambda _: lines)
    with pytest.raises(HTTPException) as raised:
        asyncio.run(nfl_outlook.nfl_outlook(request_of(lines, noaa)))
    assert raised.value.status_code == 503
