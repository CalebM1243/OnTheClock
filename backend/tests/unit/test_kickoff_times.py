"""Sleeper's kickoff times over the schedule file's (waivers/kickoff_times.py)."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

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
    assert parse_times([*good, *midnight, *odd, *bad, *naive]) == MOVED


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


def test_only_weeks_close_to_today_are_asked_about() -> None:
    assert near_weeks(rows(), NOW) == [(SEASON, WEEK)]
    assert near_weeks(rows(), NOW + timedelta(days=30)) == []
    assert near_weeks(rows(), NOW - timedelta(days=30)) == []


class Feed:
    def __init__(self) -> None:
        self.calls: list[tuple[int, int]] = []
        self.failing = False
        self.slow = False

    async def __call__(self, season: int, week: int) -> Mapping[Matchup, datetime]:
        self.calls.append((season, week))
        if self.slow:
            await asyncio.sleep(60)
        if self.failing:
            raise httpx.ConnectError("down")
        return MOVED


class Clock:
    def __init__(self) -> None:
        self.seconds = 0.0

    def __call__(self) -> float:
        return self.seconds


def lines(feed: Feed, clock: Clock) -> GameLines:
    header = list(rows()[0])
    body = "\n".join([",".join(header), *(",".join(r[c] for c in header) for r in rows())])
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text=body))
    )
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
