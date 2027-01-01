"""Sleeper's kickoff times over the schedule file's (waivers/kickoff_times.py)."""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI

from ontheclock import sleeper_cli
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.api.waivers import game_lines_of
from ontheclock.inseason.capture import Kickoffs
from ontheclock.waivers import matchup
from ontheclock.waivers.kickoff_times import EASTERN, Matchup, parse_times, sleeper_kickoffs
from ontheclock.waivers.matchup import GameLines, near_weeks, retimed

SEASON, WEEK = 2026, 17
NOW = datetime(2027, 1, 1, 12, tzinfo=UTC)

# Week 17 as it was on 23 Dec 2026: the file behind the NFL's announcement.
MOVED = {
    ("WAS", "JAX"): datetime(2027, 1, 2, 16, 30, tzinfo=EASTERN),
    ("KC", "LAC"): datetime(2027, 1, 2, 20, 0, tzinfo=EASTERN),
    ("DEN", "NE"): datetime(2027, 1, 3, 20, 20, tzinfo=EASTERN),
    ("PHI", "SF"): datetime(2027, 1, 3, 16, 25, tzinfo=EASTERN),
}
FILE_TIMES = {
    ("WAS", "JAX"): ("2027-01-03", "13:00"),
    ("KC", "LAC"): ("2027-01-03", "13:00"),
    ("DEN", "NE"): ("2027-01-03", "13:00"),
    ("PHI", "SF"): ("2027-01-03", "20:20"),
}
OTHERS = [
    ("NO", "ATL"),
    ("SEA", "CAR"),
    ("IND", "CLE"),
    ("NYG", "DAL"),
    ("BUF", "MIA"),
    ("MIN", "NYJ"),
    ("LA", "TB"),
    ("PIT", "TEN"),
    ("LV", "ARI"),
    ("DET", "CHI"),
]


def rows() -> list[dict[str, str]]:
    games = {**FILE_TIMES, **{g: ("2027-01-03", "13:00") for g in OTHERS}}
    return [
        {
            "season": str(SEASON),
            "week": str(WEEK),
            "gameday": day,
            "gametime": time,
            "away_team": away,
            "home_team": home,
            "spread_line": "3",
            "total_line": "44",
            "game_type": "REG",
            "result": "",
        }
        for (away, home), (day, time) in games.items()
    ]


def scores(times: Mapping[Matchup, datetime]) -> list[dict[str, Any]]:
    return [
        {
            "week": WEEK,
            "status": "pre_game",
            "metadata": {
                "away_team": "LAR" if away == "LA" else away,
                "home_team": home,
                "date_time": kickoff.astimezone(UTC).isoformat(),
            },
        }
        for (away, home), kickoff in times.items()
    ]


def test_sleepers_list_is_read_with_its_team_codes() -> None:
    found = parse_times(scores({("LA", "TB"): MOVED[("WAS", "JAX")]}))
    assert found == {("LAR", "TB"): MOVED[("WAS", "JAX")]}
    assert found[("LAR", "TB")].utcoffset() == timedelta(hours=-5)


def test_games_without_a_usable_time_are_left_out() -> None:
    good = scores(MOVED)
    midnight = scores({("NO", "ATL"): datetime(2027, 1, 3, 0, 0, tzinfo=EASTERN)})
    odd: list[Any] = [None, {}, {"metadata": {}}, {"metadata": {"away_team": "NO"}}]
    bad = scores({("SEA", "CAR"): NOW})
    bad[0]["metadata"]["date_time"] = "soon"
    naive = scores({("IND", "CLE"): NOW})
    naive[0]["metadata"]["date_time"] = "2027-01-03T18:00:00"
    rest = [*midnight, odd[0], bad[0], naive[0]]
    assert parse_times([*good, *rest]) == MOVED


def test_a_feed_mostly_unreadable_is_a_failed_read() -> None:
    renamed = scores(MOVED)
    for game in renamed:
        game["metadata"]["starts_at"] = game["metadata"].pop("date_time")
    with pytest.raises(ValueError, match="0 of 4"):
        parse_times(renamed)
    with pytest.raises(ValueError, match="1 of 3"):
        parse_times([*scores(MOVED)[:1], {}, {}])
    assert len(parse_times([*scores(MOVED)[:2], {}, {}])) == 2  # half is enough


def test_a_london_morning_game_is_a_real_time() -> None:
    london = {("NO", "ATL"): datetime(2027, 1, 3, 9, 30, tzinfo=EASTERN)}
    assert parse_times(scores(london)) == london


@pytest.mark.parametrize("raw", [None, {}, [], "x", [{}] * 41])
def test_something_else_is_refused(raw: object) -> None:
    with pytest.raises(ValueError, match="week"):
        parse_times(raw)


def test_the_moved_games_take_sleepers_times() -> None:
    games = matchup.parse_week(retimed(rows(), {(SEASON, WEEK): MOVED}), SEASON, WEEK)
    assert {game: games[game[1]].kickoff for game in MOVED} == MOVED
    assert games["ATL"].kickoff == datetime(2027, 1, 3, 13, tzinfo=EASTERN)


def test_a_time_days_away_is_not_believed() -> None:
    far = {("NO", "ATL"): datetime(2027, 1, 10, 13, tzinfo=EASTERN)}
    assert retimed(rows(), {(SEASON, WEEK): far}) == rows()
    # Nor another week's, or another season's.
    assert retimed(rows(), {(SEASON, 16): MOVED, (2025, WEEK): MOVED}) == rows()


@pytest.mark.parametrize(("days", "believed"), [(2, True), (4, False)])
def test_how_far_a_game_may_move(days: int, believed: bool) -> None:
    new = datetime(2027, 1, 3, 13, tzinfo=EASTERN) + timedelta(days=days)  # Sunday on
    moved = retimed(rows(), {(SEASON, WEEK): {("NO", "ATL"): new}})
    assert (moved != rows()) is believed


@pytest.mark.parametrize(
    ("today", "asked"),
    [
        (datetime(2027, 1, 8, 12, tzinfo=UTC), True),  # Friday after: Sunday's still is
        (datetime(2026, 12, 24, 12, tzinfo=UTC), True),  # ten days ahead
    ],
)
def test_which_weeks_are_asked_about(today: datetime, asked: bool) -> None:
    assert bool(near_weeks(rows(), today)) is asked


def test_playoff_games_are_not_asked_about() -> None:
    assert near_weeks([{**row, "game_type": "WC"} for row in rows()], NOW) == []


def test_only_weeks_close_to_today_are_asked_about() -> None:
    assert near_weeks(rows(), NOW) == [(SEASON, WEEK)]
    assert near_weeks(rows(), NOW + timedelta(days=30)) == []
    assert near_weeks(rows(), NOW - timedelta(days=30)) == []


class Feed:
    def __init__(self) -> None:
        self.calls: list[tuple[int, int]] = []
        self.failing = False
        self.slow = False
        self.times: Mapping[Matchup, datetime] = MOVED

    async def __call__(self, season: int, week: int) -> Mapping[Matchup, datetime]:
        self.calls.append((season, week))
        if self.slow:
            await asyncio.sleep(60)
        if self.failing:
            raise httpx.ConnectError("down")
        return self.times


class Clock:
    def __init__(self) -> None:
        self.seconds = 0.0

    def __call__(self) -> float:
        return self.seconds


def csv_text(found: list[dict[str, str]]) -> str:
    header = list(found[0])
    return "\n".join([",".join(header), *(",".join(r[c] for c in header) for r in found)])


def lines(feed: Feed, clock: Clock, file: list[httpx.Response] | None = None) -> GameLines:
    """``file``: what the schedule file's reads get, in turn (the last one stays)."""
    answers = file or [httpx.Response(200, text=csv_text(rows()))]

    def answer(_: httpx.Request) -> httpx.Response:
        return answers.pop(0) if len(answers) > 1 else answers[0]

    client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    return GameLines(client=client, monotonic=clock, clock=lambda: NOW, times=feed)


async def kickoff(found: GameLines, team: str) -> datetime:
    week = await found.week(SEASON, WEEK)
    assert week is not None
    return week.games[team].kickoff


async def test_every_reader_of_the_schedule_sees_the_new_times() -> None:
    feed, clock = Feed(), Clock()
    found = lines(feed, clock)
    assert await kickoff(found, "JAX") == MOVED[("WAS", "JAX")]
    slate = await found.upcoming()
    assert slate is not None
    assert slate.kickoffs["JAX"] == MOVED[("WAS", "JAX")]
    assert slate.kickoffs["SF"] == MOVED[("PHI", "SF")]
    # Saturday evening: the file alone would leave both teams' players open.
    week = await found.week(SEASON, WEEK)
    assert week is not None
    assert week.started("KC", datetime(2027, 1, 3, 2, tzinfo=UTC))
    assert feed.calls == [(SEASON, WEEK)]  # kept, not asked again


async def test_a_failed_read_keeps_the_last_times_and_tries_again_soon() -> None:
    feed, clock = Feed(), Clock()
    found = lines(feed, clock)
    await found.week(SEASON, WEEK)
    feed.failing = True
    clock.seconds += matchup.TTL_SECONDS
    assert await kickoff(found, "LAC") == MOVED[("KC", "LAC")]
    clock.seconds += matchup.RETRY_SECONDS
    await found.week(SEASON, WEEK)
    assert len(feed.calls) == 3


async def test_with_no_read_the_files_times_stand(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(matchup, "TIMES_SECONDS", 0.01)
    feed, clock = Feed(), Clock()
    feed.slow = True
    assert await kickoff(lines(feed, clock), "JAX") == datetime(2027, 1, 3, 13, tzinfo=EASTERN)


async def test_the_reader_asks_the_client_for_that_week() -> None:
    class Client:
        async def get_raw_scores(self, season: int, week: int) -> object:
            assert (season, week) == (SEASON, WEEK)
            return scores(MOVED)

    assert await sleeper_kickoffs(Client())(SEASON, WEEK) == MOVED


LATER = {("WAS", "JAX"): datetime(2027, 1, 2, 13, tzinfo=EASTERN)}


async def test_a_new_read_of_the_feed_is_laid_over_again() -> None:
    feed, clock = Feed(), Clock()
    found = lines(feed, clock)
    await found.week(SEASON, WEEK)
    feed.times = LATER
    clock.seconds = matchup.TTL_SECONDS - 1
    assert await kickoff(found, "JAX") == MOVED[("WAS", "JAX")]
    clock.seconds = matchup.TTL_SECONDS
    assert await kickoff(found, "JAX") == LATER[("WAS", "JAX")]


async def test_a_new_copy_of_the_file_is_laid_over_again() -> None:
    changed = [{**r, "spread_line": "7"} for r in rows()]
    file = [
        httpx.Response(200, text=csv_text(rows())),
        httpx.Response(500),
        httpx.Response(200, text=csv_text(changed)),
    ]
    feed, clock = Feed(), Clock()
    found = lines(feed, clock, file)
    await found.week(SEASON, WEEK)
    clock.seconds = matchup.TTL_SECONDS  # the file fails, the feed is read
    await found.week(SEASON, WEEK)
    clock.seconds += matchup.RETRY_SECONDS  # the file is new, the feed isn't due
    week = await found.week(SEASON, WEEK)
    assert week is not None
    assert week.games["JAX"].spread == 7
    assert week.games["JAX"].kickoff == MOVED[("WAS", "JAX")]
    assert len(feed.calls) == 2


async def test_old_times_give_way_to_the_file() -> None:
    feed, clock = Feed(), Clock()
    found = lines(feed, clock)
    await found.week(SEASON, WEEK)
    feed.failing = True
    clock.seconds = matchup.TIMES_STALE_SECONDS - 1
    assert await kickoff(found, "JAX") == MOVED[("WAS", "JAX")]
    clock.seconds += matchup.RETRY_SECONDS
    assert await kickoff(found, "JAX") == datetime(2027, 1, 3, 13, tzinfo=EASTERN)


def mock_week(router: respx.MockRouter, week: int = WEEK) -> respx.Route:
    router.get(matchup.SOURCE_URL).respond(200, text=csv_text(rows()))
    url = f"https://api.sleeper.com/scores/nfl/regular/{SEASON}/{week}"
    return router.get(url__startswith=url).respond(200, json=scores(MOVED))


@pytest.mark.parametrize("week", [1, 18])
async def test_the_client_asks_sleepers_app_host(week: int) -> None:
    async with respx.mock as router, SleeperClient() as client:
        route = mock_week(router, week)
        assert parse_times(await client.get_raw_scores(SEASON, week)) == MOVED
        assert route.call_count == 1


async def test_the_servers_schedule_uses_sleepers_times() -> None:
    app = FastAPI()
    async with respx.mock as router, SleeperClient() as client, httpx.AsyncClient() as http:
        mock_week(router)
        found = game_lines_of(app)  # made before there is a client, as at start-up
        app.state.sleeper_client = client
        # Tests download no schedule unless it has a client of its own (conftest).
        found._client, found._clock = http, lambda: NOW
        assert await kickoff(found, "JAX") == MOVED[("WAS", "JAX")]


async def test_the_capture_command_uses_sleepers_times(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[datetime] = []

    async def capture(*_: object, kickoffs: Kickoffs, **__: object) -> list[object]:
        seen.extend(await kickoffs(SEASON, WEEK))
        return []

    monkeypatch.setattr(sleeper_cli, "capture_once", capture)
    async with respx.mock as router, httpx.AsyncClient() as http:
        mock_week(router)
        made = partial(GameLines, client=http, clock=lambda: NOW)
        monkeypatch.setattr(sleeper_cli, "GameLines", made)
        await sleeper_cli._capture(argparse.Namespace(out=tmp_path, any_date=True))
    assert MOVED[("WAS", "JAX")] in seen


def test_a_postponed_game_is_marked_and_keeps_its_time() -> None:
    feed = scores(MOVED)
    first, second = list(MOVED)[:2]
    feed[0]["status"] = "postponed"
    feed[1]["metadata"].update(status="postponed", canceled=True)
    found = parse_times(feed)
    assert found == MOVED
    assert found.postponed == {first}
    games = matchup.parse_week(retimed(rows(), {(SEASON, WEEK): found}), SEASON, WEEK)
    assert games[first[0]].postponed
    assert games[first[1]].postponed
    assert not games[second[1]].postponed

    later = MOVED[first] + timedelta(days=2)
    week = matchup.WeekLines(games, later)
    assert week.started(first[1], later)
    assert not week.as_played(later).started(first[1], later)
    assert week.as_played(later).games[second[1]] == games[second[1]]
