"""Every NFL game of the week (issue #2035). The fixture is a trimmed copy of the feed as
it was on a live day (2026-12-25), without its reactions and betting lines; the rest is
made up."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from ontheclock.api import nfl_games
from ontheclock.lineups.game_clock import GameClock, _time
from ontheclock.lineups.nfl_games import NflGame, parse_games
from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _api, league

__all__ = ["league"]  # the Sleeper fixture, used by name

AT = datetime(2026, 11, 8, 19, 0, tzinfo=UTC)
LIVE = json.loads((Path(__file__).parents[1] / "fixtures" / "nfl_games_live.json").read_text())
ON = {
    "away_team": "PHI",
    "home_team": "TB",
    "date_time": "2026-11-08T18:00:00+00:00",
    "channel": "FOX",
    "away_score": 17,
    "home_score": 10,
    "is_over": False,
    "is_in_progress": True,
    "quarter": "3",
    "quarter_num": 3,
    "time_remaining": "04:12",
    "possession": "PHI",
    "red_zone": "PHI",
    "away_record": "5-3-0",
    "home_record": "4-3-1",
}


def _one(status: str = "in_game", /, **changes: object) -> NflGame:
    (game,) = parse_games([{"status": status, "metadata": {**ON, **changes}}], _time)
    return game


def test_a_game_that_is_on() -> None:
    game = _one()
    assert (game.away, game.home, game.state, game.channel) == ("PHI", "TB", "on", "FOX")
    assert (game.away_score, game.home_score, game.time) == (17, 10, "Q3 4:12")
    assert (game.ball, game.red_zone) == ("PHI", True)
    assert (game.away_record, game.home_record) == ("5-3", "4-3-1")
    assert game.kickoff == datetime(2026, 11, 8, 18, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("changes", "time"),
    [
        ({"quarter": "HALF", "quarter_num": 2, "time_remaining": "00:00"}, "Half"),
        ({"is_overtime": True, "quarter_num": 5, "time_remaining": "06:20"}, "OT 6:20"),
    ],
)
def test_halftime_and_overtime(changes: dict[str, Any], time: str) -> None:
    assert _one(**changes).time == time


def test_nobody_has_the_ball_at_the_half() -> None:
    game = _one(quarter="HALF", quarter_num=2, time_remaining="00:00")
    assert (game.ball, game.red_zone) == (None, False)


@pytest.mark.parametrize(
    ("sent", "shown"),
    [
        ("AMZN", "Prime Video"),
        ("PEAK", "Peacock"),
        ("NFLN", "NFL Network"),
        ("NBC/Peacock", "NBC/Peacock"),
        ("Netflix", "Netflix"),
        (None, None),
    ],
)
def test_a_channel_is_named_as_people_know_it(sent: str | None, shown: str | None) -> None:
    assert _one(channel=sent).channel == shown


def test_before_it_starts_there_is_no_score_ball_or_time() -> None:
    game = _one("pre_game", is_in_progress=False, away_score=0, home_score=0)
    assert (game.state, game.away_score, game.home_score) == ("before", None, None)
    assert (game.time, game.ball, game.red_zone) == (None, None, False)


def test_a_finished_game_has_its_score_and_no_time() -> None:
    game = _one("complete", is_in_progress=False, is_over=True)
    assert (game.state, game.away_score, game.time, game.ball) == ("over", 17, None, None)


@pytest.mark.parametrize(
    ("status", "changes", "state"),
    [
        ("canceled", {}, "canceled"),
        ("pre_game", {"canceled": True}, "canceled"),
        ("postponed", {}, "postponed"),
    ],
)
def test_a_game_called_off(status: str, changes: dict[str, Any], state: str) -> None:
    game = _one(status, is_in_progress=False, **changes)
    assert (game.state, game.away_score) == (state, None)


def test_a_game_held_up_by_the_weather_is_not_called_off() -> None:
    begun = _one("delayed", is_in_progress=False, quarter_num=2)
    assert (begun.state, begun.away_score is None) == ("on", False)
    waiting = _one("delayed", is_in_progress=False, quarter="", quarter_num=None)
    assert (waiting.state, waiting.away_score) == ("before", None)


def test_a_missing_field_costs_only_itself() -> None:
    game = _one(channel=None, away_score=None, date_time="soon", away_record="", possession="")
    assert (game.channel, game.away_score, game.kickoff, game.away_record) == (None,) * 4
    assert (game.home_score, game.ball) == (10, None)


@pytest.mark.parametrize("changes", [{"away_team": "XYZ"}, {"home_team": None}])
def test_a_club_we_do_not_know_leaves_the_game_out(changes: dict[str, object]) -> None:
    assert parse_games([{"metadata": {**ON, **changes}}], _time) == []


@pytest.mark.parametrize("raw", [None, {}, "no", [1, {"metadata": "no"}]])
def test_an_odd_feed_gives_nothing(raw: object) -> None:
    assert parse_games(raw, _time) == []


def test_the_feed_as_it_looked_on_a_live_day() -> None:
    games = {game.home: game for game in parse_games(LIVE, _time)}
    on = games["CHI"]
    assert (on.away, on.state, on.ball, on.red_zone) == ("GB", "on", "GB", True)
    assert (on.away_score, on.home_score, on.time) == (7, 7, "Q2 0:51")
    assert games["ATL"].state == "before"


def test_games_and_clocks_together_read_the_feed_once() -> None:
    calls = 0

    async def feed(season: int, week: int) -> object:
        nonlocal calls
        calls += 1
        return LIVE

    async def run() -> None:
        clock = GameClock(feed, now=lambda: AT)
        assert "CHI" in await clock.week(2026, 16)
        read = await clock.games(2026, 16)
        assert read is not None
        assert len(read[1]) == len(LIVE)
        assert calls == 1

    asyncio.run(run())


class _Schedule:
    async def pairs(self, season: int, week: int) -> list[tuple[str, str, datetime]]:
        return [("GB", "CHI", AT)]


def _ask(clock: GameClock, **params: object) -> tuple[int, dict[str, Any]]:
    with _api() as api:
        api.app.state.game_clock = clock  # type: ignore[attr-defined]
        api.app.state.game_lines = _Schedule()  # type: ignore[attr-defined]
        response = api.get("/api/v1/nfl/games", params=params)  # type: ignore[arg-type]
    body: dict[str, Any] = response.json()
    return response.status_code, body


def _clock(answer: object) -> tuple[GameClock, list[int]]:
    weeks: list[int] = []

    async def feed(season: int, week: int) -> object:
        weeks.append(week)
        if isinstance(answer, Exception):
            raise answer
        return answer

    return GameClock(feed), weeks


def test_the_route_answers_the_week_being_played_or_the_one_asked(
    league: FakeSleeperAPI,
) -> None:
    clock, weeks = _clock(LIVE)
    status, body = _ask(clock)
    assert (status, body["week"], body["scores"]) == (200, 9, True)
    assert [g["home"] for g in body["games"] if g["redZone"]] == ["CHI"]
    assert _ask(clock, week=3)[1]["week"] == 3
    assert weeks == [9, 3]
    assert _ask(clock, week=19)[0] == 422


def test_a_feed_that_cannot_be_read_leaves_the_schedule(league: FakeSleeperAPI) -> None:
    status, body = _ask(_clock(OSError("down"))[0])
    assert (status, body["scores"], body["asOf"]) == (200, False, None)
    assert [(g["away"], g["home"], g["state"]) for g in body["games"]] == [("GB", "CHI", "before")]


def test_after_the_regular_season_there_is_no_week(league: FakeSleeperAPI) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "post", "week": 1}
    status, body = _ask(_clock(LIVE)[0])
    assert (status, body["week"], body["games"]) == (200, None, [])


def test_the_last_read_week_stands_in_when_sleeper_is_too_slow(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A busy server queues the read past the route's wait; the week hasn't changed."""
    now = [1000.0]
    monkeypatch.setattr(nfl_games, "_now", lambda: now[0])

    async def too_slow() -> object:
        raise TimeoutError

    with _api() as api:
        state = api.app.state  # type: ignore[attr-defined]
        state.game_clock = _clock(LIVE)[0]
        first = api.get("/api/v1/nfl/games")
        monkeypatch.setattr(state.sleeper_client, "get_raw_nfl_state", too_slow)
        now[0] += 3600
        kept = api.get("/api/v1/nfl/games")
        now[0] += 1
        old = api.get("/api/v1/nfl/games")
    assert (first.status_code, kept.status_code, old.status_code) == (200, 200, 503)
    assert kept.json()["week"] == first.json()["week"] == 9
