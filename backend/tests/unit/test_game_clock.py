"""The real score and game clock beside players whose game is on (issue #1501). Made-up
feeds only."""

from __future__ import annotations

import asyncio
import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.api.lineup import CLOCK_READ, shown_clocks
from ontheclock.api.security import Caller
from ontheclock.lineups import game_clock
from ontheclock.lineups.game_clock import KEEP, Clock, GameClock, parse_clocks
from ontheclock.waivers.matchup import WeekLines
from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _api, _matchups, league
from tests.unit.test_lineup_live import THURSDAY, _games, _Lines
from tests.unit.test_trades_api import LEAGUE, ROUTE

__all__ = ["league"]  # the Sleeper fixture, used by name

AT = datetime(2026, 11, 8, 19, 0, tzinfo=UTC)
ON = {
    "away_team": "PHI",
    "home_team": "TB",
    "away_score": 17,
    "home_score": 10,
    "is_over": False,
    "is_in_progress": True,
    "is_overtime": False,
    "quarter": "3",
    "quarter_num": 3,
    "time_remaining": "04:12",
}


def _feed(**changes: object) -> list[dict[str, Any]]:
    return [{"metadata": {**ON, **changes}}]


@pytest.mark.parametrize(
    ("changes", "time"),
    [
        ({"quarter_num": 1, "time_remaining": "15:00"}, "Q1 15:00"),
        ({"quarter_num": 2, "time_remaining": "00:31"}, "Q2 0:31"),
        ({}, "Q3 4:12"),
        ({"quarter_num": 4, "time_remaining": "00:00"}, "Q4 0:00"),
        ({"quarter": "Half", "quarter_num": 2, "time_remaining": ""}, "Half"),
        ({"quarter_num": 2, "time_remaining": "00:00"}, "Half"),
        ({"is_overtime": True, "quarter_num": 5, "time_remaining": "06:20"}, "OT 6:20"),
        ({"quarter_num": 5, "time_remaining": "06:20"}, "OT 6:20"),
    ],
)
def test_each_stage_of_a_game(changes: dict[str, object], time: str) -> None:
    clocks = parse_clocks(_feed(**changes), AT)
    assert clocks["PHI"] == Clock("TB", 17, 10, "on", time, AT)
    assert clocks["TB"] == Clock("PHI", 10, 17, "on", time, AT)


def test_a_finished_game_has_its_score_and_no_time() -> None:
    clocks = parse_clocks(_feed(is_over=True, is_in_progress=False, quarter="F"), AT)
    assert (clocks["PHI"].state, clocks["PHI"].time) == ("over", None)


@pytest.mark.parametrize(
    "changes",
    [
        {"is_in_progress": False},  # before kickoff, or postponed
        {"canceled": True},
        {"away_team": "XXX"},
        {"home_team": None},
        {"away_score": None},
        {"home_score": "10"},
        {"home_score": True},
        {"away_score": -1},
        {"quarter_num": None},
        {"quarter_num": 9},
        {"quarter": "OT", "quarter_num": 4},  # overtime said another way: no time, not Q4
        {"time_remaining": None},
        {"time_remaining": "soon"},
        {"time_remaining": "99:00"},
    ],
)
def test_a_game_that_cannot_be_read_is_left_out(changes: dict[str, object]) -> None:
    assert parse_clocks(_feed(**changes), AT) == {}


@pytest.mark.parametrize("raw", [None, {}, "oops", [None], [{}], [{"metadata": []}]])
def test_an_odd_feed_gives_nothing(raw: object) -> None:
    assert parse_clocks(raw, AT) == {}


class _Feed:
    def __init__(self) -> None:
        self.calls = 0
        self.fails = False
        self.now = AT

    async def __call__(self, season: int, week: int) -> object:
        self.calls += 1
        await asyncio.sleep(0)
        if self.fails:
            raise OSError("down")
        return _feed()


def test_one_read_per_thirty_seconds_however_many_ask() -> None:
    feed = _Feed()
    clock = GameClock(feed, lambda: feed.now)

    async def many() -> None:
        found = await asyncio.gather(*(clock.week(2026, 9) for _ in range(200)))
        assert all(f["PHI"].points == 17 for f in found)

    async def run() -> None:
        await many()
        feed.now += KEEP - timedelta(seconds=1)
        await many()
        assert feed.calls == 1
        feed.now += timedelta(seconds=1)
        await many()
        assert feed.calls == 2

    asyncio.run(run())


def test_a_feed_that_fails_is_not_answered_from_an_older_read() -> None:
    feed = _Feed()
    clock = GameClock(feed, lambda: feed.now)

    async def run() -> None:
        assert await clock.week(2026, 9)
        feed.fails, feed.now = True, feed.now + KEEP
        assert await clock.week(2026, 9) == {}
        assert await clock.week(2026, 9) == {}
        assert feed.calls == 2  # a failure is kept too

    asyncio.run(run())


IN_Q3 = THURSDAY + timedelta(minutes=130)
"""When a game that runs on time is where :data:`ON` has it."""


def _answer(league: FakeSleeperAPI, clock: GameClock) -> dict[str, Any]:
    teams = {t: THURSDAY for t in ("KC", "BUF", "SF", "DAL", "PHI", "MIA")}
    matchups = _matchups(["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"])
    matchups[0]["players_points"] = {"q1": 21.5, "r1": 3.0, "w1": 7.0}
    matchups[1]["players_points"] = {"q2": 10.0, "r2": 1.0}
    league.responses[f"/league/{LEAGUE}/matchups/9"] = matchups
    with _api() as api:
        api.app.state.game_lines = _Lines(_games(**teams), IN_Q3)  # type: ignore[attr-defined]
        api.app.state.game_clock = clock  # type: ignore[attr-defined]
        response = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    body.pop("projectionsAt")
    return body


def _players(body: object) -> list[dict[str, Any]]:
    if isinstance(body, dict):
        here = [body] if "playerId" in body else []
        return here + [p for v in body.values() for p in _players(v)]
    return [p for v in body for p in _players(v)] if isinstance(body, list) else []


def test_the_lineup_shows_the_score_and_no_other_number_changes(league: FakeSleeperAPI) -> None:
    async def all_games(season: int, week: int) -> object:
        clubs = ("KC", "BUF", "SF", "DAL", "PHI", "MIA")
        return [
            {"metadata": {**ON, "away_team": away, "home_team": home}}
            for away, home in zip(clubs[::2], clubs[1::2], strict=True)
        ]

    async def down(season: int, week: int) -> object:
        raise OSError("down")

    without = _answer(league, GameClock(down))
    with_scores = _answer(league, GameClock(all_games))
    assert not any("game" in p for p in _players(without))
    shown = [p["game"] for p in _players(with_scores) if "game" in p]
    assert shown
    assert {g["time"] for g in shown} == {"Q3 4:12"}
    stripped = copy.deepcopy(with_scores)
    for player in _players(stripped):
        player.pop("game", None)
    # The minutes left are the clock's own, and are said only with it.
    minutes = [stripped["live"].pop(k) for k in ("minutesLeft", "opponentMinutesLeft")]
    assert all(minutes)
    for k in ("minutesLeft", "opponentMinutesLeft"):
        assert k not in without["live"]
    assert stripped == without


def test_an_older_espn_read_shows_only_finished_games(league: FakeSleeperAPI) -> None:
    async def two(season: int, week: int) -> object:
        done = {**ON, "away_team": "KC", "home_team": "SF", "is_over": True}
        return [{"metadata": ON}, {"metadata": done}]

    now = AT + timedelta(days=1)
    with _api() as api:
        api.app.state.game_clock = GameClock(two)  # type: ignore[attr-defined]
        api.app.state.game_lines = _Lines(_games(KC=AT), now)  # type: ignore[attr-defined]
        request: Any = SimpleNamespace(app=api.app, state=SimpleNamespace(caller=Caller("test")))

        def clubs(read_at: datetime | None) -> set[str]:
            return set(asyncio.run(shown_clocks(request, 2026, 9, read_at, now)))

        assert clubs(None) == clubs(now - CLOCK_READ) == {"PHI", "TB", "KC", "SF"}
        assert clubs(now - CLOCK_READ - timedelta(seconds=1)) == {"KC", "SF"}


def test_the_feed_is_asked_only_for_a_week_being_played() -> None:
    feed = _Feed()
    with _api() as api:
        api.app.state.game_clock = GameClock(feed)  # type: ignore[attr-defined]
        request: Any = SimpleNamespace(app=api.app, state=SimpleNamespace(caller=Caller("test")))

        def asked(games: WeekLines | None) -> dict[str, Clock]:
            api.app.state.game_lines = _Lines(games, AT)  # type: ignore[attr-defined,arg-type]
            return asyncio.run(shown_clocks(request, 2026, 9, None, AT))

        assert asked(None) == {}  # no schedule for it
        assert asked(_games(KC=AT + timedelta(minutes=1))) == {}  # nothing has kicked off
        assert asked(_games(KC=AT - timedelta(days=8))) == {}  # a week gone by
        assert feed.calls == 0
        assert asked(_games(KC=AT))
        assert feed.calls == 1


@pytest.mark.parametrize(
    ("stage", "away", "said"),
    [
        ("before", "GB", None),
        ("first_quarter", "GB", ("on", "Q1 12:06", 0, 0)),
        ("end_of_first", "GB", ("on", "Q1 0:00", 0, 7)),
        ("second_quarter", "GB", ("on", "Q2 0:51", 7, 7)),
        ("half", "GB", ("on", "Half", 10, 7)),
        ("final", "HOU", ("over", None, 17, 13)),
    ],
)
def test_the_feed_as_it_looked_on_a_live_day(
    stage: str, away: str, said: tuple[str, str | None, int, int] | None
) -> None:
    """Sleeper's public scores feed on 2026-12-25, cut to the fields read."""
    path = Path(__file__).parents[1] / "fixtures" / "sleeper_scores" / "live-2026-12-25.json"
    clock = parse_clocks(json.loads(path.read_text())[stage], AT).get(away)
    found = None if clock is None else (clock.state, clock.time, clock.points, clock.against)
    assert found == said


def _noted(clock: GameClock, *, raw: object = None, fails: bool = False) -> str:
    async def feed(season: int, week: int) -> object:
        if fails:
            raise OSError("down")
        return raw

    clock._feed = feed

    async def run() -> None:
        await clock.week(2026, 9)

    asyncio.run(run())
    return clock.status.state


def test_the_owner_hears_of_a_feed_that_fails_or_names_no_game() -> None:
    now = [AT]

    async def unused(season: int, week: int) -> object:
        return None

    clock = GameClock(unused, lambda: now[0])
    assert clock.status.state == "not tried yet"
    answers: list[tuple[dict[str, Any], str]] = [
        ({"raw": _feed()}, "ok"),
        ({"fails": True}, "failed"),
        ({"raw": []}, "failed"),
        ({"raw": {"error": "nope"}}, "failed"),
        # One game in a state never seen is not a bad read.
        ({"raw": _feed(quarter="OTX", quarter_num=9)}, "ok"),
    ]
    for answer, state in answers:
        now[0] += KEEP
        assert _noted(clock, **answer) == state, answer


@pytest.mark.parametrize(("lost", "state"), [(False, "ok"), (True, "failed")])
def test_a_slow_answer_counts_as_what_it_turns_out_to_be(
    monkeypatch: pytest.MonkeyPatch, lost: bool, state: str
) -> None:
    monkeypatch.setattr(game_clock, "WAIT_SECONDS", 0.01)

    async def feed(season: int, week: int) -> object:
        await asyncio.sleep(0.05)
        if lost:
            raise OSError("lost")
        return _feed()

    clock = GameClock(feed, lambda: AT)

    async def run() -> None:
        assert await clock.week(2026, 9) == {}  # the page gave up
        assert clock.status.state == "not tried yet"
        await asyncio.sleep(0.1)

    asyncio.run(run())
    assert clock.status.state == state


def test_a_read_that_never_ends_is_a_bad_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(game_clock, "WAIT_SECONDS", 0.01)
    monkeypatch.setattr(game_clock, "SLOWEST_SECONDS", 0.02)

    async def feed(season: int, week: int) -> object:
        await asyncio.sleep(60)
        return _feed()

    clock = GameClock(feed, lambda: AT)

    async def run() -> None:
        await clock.week(2026, 9)
        await asyncio.sleep(0.1)

    asyncio.run(run())
    assert clock.status.state == "failed"
