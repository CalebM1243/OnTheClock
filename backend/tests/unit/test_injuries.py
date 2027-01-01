"""The week's injury report by game, with each day's practice (issue #2197)."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.errors import AdapterError
from ontheclock.api import injuries
from ontheclock.config import Settings
from ontheclock.domain.nfl import Match
from ontheclock.main import create_app
from ontheclock.waivers.matchup import Slate
from ontheclock.waivers.practice_days import (
    Kept,
    Player,
    Report,
    Week,
    practice_dates,
    practice_mark,
    spoken_for,
)

NONE = "Did Not Participate In Practice"
SOME = "Limited Participation in Practice"
ALL = "Full Participation in Practice"
# Published as the file is: early in the morning, UTC, after the day it tells of.
WED = "2026-12-31T07:01:00+00:00"  # tells of Wednesday the 30th
THU = "2027-01-01T07:01:00+00:00"
FRI = "2027-01-02T07:01:00+00:00"
SUNDAY = datetime(2027, 1, 3, 18, 0, tzinfo=UTC)
DAYS = (date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1))


@pytest.mark.parametrize(
    ("published", "day"),
    [
        (WED, date(2026, 12, 30)),  # 2 AM Thursday, Eastern
        ("2026-12-30T22:00:00+00:00", date(2026, 12, 30)),  # 5 PM Wednesday
        ("2026-12-30T20:00:00+00:00", date(2026, 12, 29)),  # 3 PM: not filed yet
    ],
)
def test_a_version_speaks_for_the_day_whose_reports_it_can_hold(published: str, day: date) -> None:
    assert spoken_for(published) == day


@pytest.mark.parametrize(
    ("kickoff", "first"),
    [
        (SUNDAY, date(2026, 12, 30)),  # Sunday: Wednesday to Friday
        (datetime(2027, 1, 5, 1, 15, tzinfo=UTC), date(2026, 12, 31)),  # Monday night
        (datetime(2027, 1, 1, 1, 15, tzinfo=UTC), date(2026, 12, 28)),  # Thursday night
        (datetime(2026, 12, 25, 18, 0, tzinfo=UTC), date(2026, 12, 22)),  # Friday
        (datetime(2027, 1, 2, 18, 0, tzinfo=UTC), date(2026, 12, 29)),  # Saturday
    ],
)
def test_each_games_three_days_come_from_its_kickoff(kickoff: datetime, first: date) -> None:
    days = practice_dates(kickoff)
    assert days[0] == first
    assert (days[2] - days[0]).days == 2


def _player(*reports: tuple[str, str, str], name: str = "Sam Jones", team: str = "KC") -> Player:
    return Player(name, team, "RB", tuple(Report(at, p, i, "") for at, p, i in reports))


def test_a_day_we_did_not_read_is_not_known_and_a_day_ahead_is_later() -> None:
    week = Week((WED, FRI), {})
    player = _player((WED, NONE, "Knee"), (FRI, ALL, "Knee"))
    marks = [practice_mark(week, player, day, date(2027, 1, 1)) for day in DAYS]
    assert marks == ["none", "later", "full"]  # yesterday's file may not be out yet
    assert [practice_mark(week, player, day, date(2027, 1, 3)) for day in DAYS][1] == "unknown"
    assert practice_mark(Week(), player, DAYS[2], DAYS[0]) == "later"


def test_a_value_stands_until_a_later_version_changes_it() -> None:
    week = Week((WED, THU, FRI), {})
    today = date(2027, 1, 3)
    player = _player((WED, SOME, "Knee"), (FRI, ALL, "Knee"))  # Thursday said the same
    assert [practice_mark(week, player, d, today) for d in DAYS] == ["limited", "limited", "full"]
    new = _player((THU, NONE, "Ankle"))  # joined the report on Thursday
    assert [practice_mark(week, new, d, today) for d in DAYS] == ["unknown", "none", "none"]
    odd = _player((WED, "", "Knee"))
    assert practice_mark(week, odd, DAYS[0], today) == "unknown"


def test_resting_is_its_own_word_unless_he_practiced_in_full() -> None:
    week = Week((WED,), {})
    rest = "Not injury related - resting player"
    today = date(2027, 1, 3)
    assert practice_mark(week, _player((WED, NONE, rest)), DAYS[0], today) == "resting"
    assert practice_mark(week, _player((WED, ALL, rest)), DAYS[0], today) == "full"


def test_games_in_order_of_kickoff_with_both_clubs_players() -> None:
    week = Week(
        (WED,),
        {
            "a": _player((WED, NONE, "Knee"), name="Zed Hurt"),
            "b": _player((WED, SOME, "Back"), name="Abe Sore", team="DEN"),
            # Two of one name, told apart by their numbers.
            "c": _player((WED, ALL, "Toe"), name="Zed Hurt"),
            "d": _player((WED, ALL, "Toe"), team="NYJ"),  # no game this week
        },
    )
    thursday = datetime(2027, 1, 1, 1, 15, tzinfo=UTC)
    pairs = [("DEN", "KC", SUNDAY), ("BUF", "MIA", thursday)]
    games = injuries.games_of(pairs, week, date(2027, 1, 3), {})
    assert [(g.away, g.home) for g in games] == [("BUF", "MIA"), ("DEN", "KC")]
    assert games[0].players == []
    assert [p.player_id for p in games[1].players] == ["b", "a", "c"]
    assert games[1].days == list(DAYS)
    assert {p.sleeper_id for p in games[1].players} == {None}


def test_sleepers_tag_shows_only_when_it_is_newer_and_says_something_else() -> None:
    week = Week((WED,), {"a": _player((WED, NONE, "Knee"))})
    later = datetime(2026, 12, 31, 20, 0, tzinfo=UTC)
    earlier = datetime(2026, 12, 30, 20, 0, tzinfo=UTC)

    def tag(tags: Mapping[tuple[str, str], tuple[str, datetime]]) -> object:
        games = injuries.games_of([("DEN", "KC", SUNDAY)], week, DAYS[2], tags)
        return games[0].players[0].tag

    assert tag({("sam jones", "KC"): ("Out", later)}) == "Out"
    assert tag({("sam jones", "KC"): ("Out", earlier)}) is None
    assert tag({("sam jones", "DEN"): ("Out", later)}) is None


class _Sleeper:
    """Sleeper's list: one tagged player with news, one without, or nothing at all."""

    def __init__(self, fails: bool = False) -> None:
        self.fails = fails

    async def directory(self, season: str, week: int) -> Mapping[str, SimpleNamespace]:
        if self.fails:
            raise AdapterError("down")
        man = SimpleNamespace(name="Sam Jones Jr.", team="KC", injury="Out", position="WR")
        return {
            "1": man,
            "2": SimpleNamespace(name="Al Poe", team="KC", injury=None, position="WR"),
            "3": man,
        }

    def news_at(self, player_id: str) -> datetime | None:
        return SUNDAY if player_id == "1" else None


def test_sleepers_tags_are_by_name_and_club_and_none_when_it_is_down() -> None:
    tags, match = asyncio.run(injuries._sleeper(_Sleeper(), 2026, 17))  # type: ignore[arg-type]
    assert tags == {("sam jones", "KC"): ("Out", SUNDAY)}
    assert match("Al Poe", "KC", "WR") == "2"
    assert match("Sam Jones", "KC", "WR") is None  # two of the name at the club
    down, none = asyncio.run(injuries._sleeper(_Sleeper(fails=True), 2026, 17))  # type: ignore[arg-type]
    assert down == {}
    assert none("Al Poe", "KC", "WR") is None


class _Lines:
    def __init__(self, slate: Slate | None) -> None:
        self.slate = slate

    async def upcoming(self) -> Slate | None:
        return self.slate

    async def pairs(self, season: int, week: int) -> Sequence[tuple[str, str, datetime]]:
        return [("DEN", "KC", SUNDAY)]


def _ask(slate: Slate | None, kept: Kept) -> Any:
    app = create_app(Settings(environment="test"))
    with TestClient(app) as client:
        app.state.game_lines = _Lines(slate)
        app.state.practice_days.kept = kept
        answer = client.get("/api/v1/injuries")
        assert answer.status_code == 200, answer.text
        assert client.get("/api/v1/injuries").json() == answer.json()  # held a minute
        return answer.json()


def test_the_route_answers_with_the_weeks_games(monkeypatch: pytest.MonkeyPatch) -> None:
    async def listed(*_: object) -> tuple[injuries.Tags, Match]:
        return {}, lambda name, team, position: "77" if team == "KC" else None

    monkeypatch.setattr(injuries, "_sleeper", listed)
    week = Week((WED,), {"a": _player((WED, NONE, "Knee"))})
    body = _ask(Slate(2026, 17, {}), Kept(2026, "x", {2026: {17: week}}))
    assert (body["season"], body["week"], body["published"]) == (2026, 17, "2026-12-31T07:01:00Z")
    (game,) = body["games"]
    assert game["days"] == ["2026-12-30", "2026-12-31", "2027-01-01"]
    assert game["players"][0]["practice"][0] == "none"
    assert game["players"][0]["sleeperId"] == "77"


def test_before_the_weeks_first_report_and_after_the_season() -> None:
    body = _ask(Slate(2026, 17, {}), Kept())
    assert body["published"] is None
    assert body["games"][0]["players"] == []
    assert _ask(None, Kept()) == {"season": None, "week": None, "published": None, "games": []}
