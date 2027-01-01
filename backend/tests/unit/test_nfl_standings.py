"""The NFL's standings (issue #2210): final tables of 2024 and 2025 against the published
ones, ties, the feed's games of today, and the route."""

from __future__ import annotations

import csv
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.config import Settings
from ontheclock.domain.nfl import NFL_TEAMS, team_code
from ontheclock.lineups.nfl_games import NflGame
from ontheclock.lineups.nfl_standings import (
    DIVISIONS,
    Club,
    Game,
    Record,
    behind,
    games_of,
    overlay,
    standings,
    weeks_to_ask,
)
from ontheclock.main import create_app
from ontheclock.waivers.matchup import kickoff_of

FIXTURES = Path(__file__).parents[1] / "fixtures" / "nfl"
NOW = datetime(2026, 9, 14, 17, tzinfo=UTC)
"""The Monday after week 1 of 2026."""


def _csv(name: str) -> list[dict[str, str]]:
    with (FIXTURES / name).open(newline="") as f:
        return list(csv.DictReader(f))


def _table(games: list[Game], now: datetime = NOW) -> dict[str, Club]:
    return {c.team: c for c in standings(games, now)}


def _game(away: str, home: str, a: int, h: int, week: int = 1) -> Game:
    return Game(week, NOW - timedelta(days=1), away, home, a, h, "over")


def _order(clubs: dict[str, Club], *teams: str) -> list[tuple[str, int, bool]]:
    ours = sorted((clubs[t] for t in teams), key=lambda c: (c.place, c.team))
    return [(c.team, c.place, c.level) for c in ours]


def test_every_club_is_in_one_division() -> None:
    teams = [t for d in DIVISIONS.values() for t in d]
    assert sorted(teams) == sorted(NFL_TEAMS)


@pytest.mark.parametrize("season", [2024, 2025])
def test_the_final_table_is_the_published_one(season: int) -> None:
    clubs = _table(games_of(_csv("games-2024-2025.csv"), season))
    published = [r for r in _csv("standings-2024-2025.csv") if r["season"] == str(season)]
    assert len(published) == 32
    for row in published:
        club = clubs[team_code(row["team"]) or ""]
        record = club.record
        assert (record.wins, record.losses, record.ties) == (
            int(row["wins"]),
            int(row["losses"]),
            int(row["ties"]),
        ), club.team
        assert (club.points_for, club.points_against) == (int(row["scored"]), int(row["allowed"]))
        division = club.in_division
        assert (division.wins, division.losses) == (
            int(row["div_wins"]),
            int(row["div_losses"]),
        ), club.team
        assert club.next is None
        assert club.home.wins + club.away.wins == record.wins
    for teams in DIVISIONS.values():
        best = sorted((clubs[t] for t in teams), key=lambda c: c.place)
        assert [c.record.percent for c in best] == sorted(
            (c.record.percent for c in best), reverse=True
        )


def test_two_level_clubs_go_by_their_games_against_each_other() -> None:
    games = [
        _game("BUF", "MIA", 20, 10),
        _game("NE", "BUF", 20, 10, week=2),
        _game("MIA", "NYJ", 20, 10, week=2),
    ]
    clubs = _table(games)
    assert clubs["BUF"].record.percent == clubs["MIA"].record.percent == 0.5
    assert _order(clubs, "BUF", "MIA") == [("BUF", 2, False), ("MIA", 3, False)]


def test_two_level_clubs_that_have_not_met_go_by_the_division_record() -> None:
    games = [
        _game("NE", "BUF", 10, 20),  # BUF 1-0 in the division
        _game("MIA", "CHI", 20, 10),  # MIA 1-0, none of it in the division
    ]
    clubs = _table(games)
    assert _order(clubs, "BUF", "MIA") == [("BUF", 1, False), ("MIA", 2, False)]


def test_three_level_clubs_stay_level_where_nothing_parts_them() -> None:
    games = [_game(t, "CHI", 20, 10) for t in ("BUF", "MIA", "NE")]
    clubs = _table(games)
    assert _order(clubs, "BUF", "MIA", "NE", "NYJ") == [
        ("BUF", 1, True),
        ("MIA", 1, True),
        ("NE", 1, True),
        ("NYJ", 4, False),
    ]


def test_three_level_clubs_are_parted_by_division_and_then_head_to_head() -> None:
    games = [
        _game("NYJ", "BUF", 10, 20),  # BUF 1-0 in the division
        _game("NYJ", "MIA", 10, 20),  # MIA 1-0 in the division
        _game("NE", "CHI", 20, 10),  # NE 1-0 outside it
    ]
    clubs = _table(games)
    assert _order(clubs, "BUF", "MIA", "NE") == [
        ("BUF", 1, True),
        ("MIA", 1, True),
        ("NE", 3, False),
    ]


def test_a_tie_counts_half() -> None:
    clubs = _table([_game("DAL", "GB", 30, 30)])
    assert clubs["DAL"].record == Record(0, 0, 1)
    assert clubs["DAL"].record.percent == 0.5
    assert (clubs["DAL"].run, clubs["DAL"].last) == ("T1", ["T"])
    assert clubs["DAL"].conference_place == 1
    assert clubs["DAL"].conference_level
    assert clubs["PHI"].conference_place == 3


def test_the_last_five_and_the_run() -> None:
    scores = [(1, 2), (2, 1), (3, 1), (1, 3), (1, 4), (1, 5)]
    games = [_game("CHI", "BUF", a, h, week=n + 1) for n, (a, h) in enumerate(scores)]
    club = _table(games)["BUF"]
    assert club.last == ["L", "L", "W", "W", "W"]
    assert club.run == "W3"
    assert _table([])["BUF"].run is None


def _rows(*games: tuple[int, str, str, str, str, str]) -> list[dict[str, str]]:
    return [
        {
            "season": "2026",
            "game_type": "REG",
            "week": str(week),
            "gameday": day,
            "gametime": "13:00",
            "away_team": away,
            "home_team": home,
            "away_score": a,
            "home_score": h,
        }
        for week, day, away, home, a, h in games
    ]


WEEKS = _rows(
    (1, "2026-09-13", "CHI", "GB", "", ""),
    (1, "2026-09-14", "DAL", "LA", "", ""),
    (2, "2026-09-20", "GB", "DAL", "", ""),
)


def _feed(away: str, home: str, state: str, a: int | None = None, h: int | None = None) -> NflGame:
    return NflGame(away, home, None, state, away_score=a, home_score=h)  # type: ignore[arg-type]


def test_a_game_that_just_ended_counts_and_one_that_is_on_does_not() -> None:
    games = games_of(WEEKS, 2026)
    now = datetime(2026, 9, 15, 0, tzinfo=UTC)
    assert weeks_to_ask(games, now) == [1]
    found = [_feed("CHI", "GB", "over", 10, 13), _feed("DAL", "LAR", "on", 7, 3)]
    games = overlay(games, {1: found})
    clubs = _table(games, now)
    assert clubs["GB"].record == Record(1, 0, 0)
    assert clubs["DAL"].record == Record(0, 0, 0)
    assert clubs["DAL"].playing
    assert clubs["LAR"].playing
    assert not clubs["GB"].playing
    assert not behind(games, now)
    assert clubs["GB"].next
    assert (clubs["GB"].next.week, clubs["GB"].next.opponent, clubs["GB"].next.home) == (
        2,
        "DAL",
        False,
    )


def test_the_files_score_stands_over_the_feeds() -> None:
    rows = _rows((1, "2026-09-13", "CHI", "GB", "3", "6"))
    games = overlay(games_of(rows, 2026), {1: [_feed("CHI", "GB", "over", 30, 0)]})
    assert (games[0].away_score, games[0].home_score) == (3, 6)


def test_a_canceled_game_counts_for_nobody() -> None:
    games = overlay(games_of(WEEKS, 2026), {1: [_feed("CHI", "GB", "canceled")]})
    clubs = _table(games)
    assert clubs["CHI"].record == clubs["GB"].record == Record()


def test_a_started_game_nobody_knows_of_is_said() -> None:
    games = games_of(WEEKS, 2026)
    assert behind(games, datetime(2026, 9, 15, 0, tzinfo=UTC))
    assert not behind(games, datetime(2026, 9, 1, tzinfo=UTC))
    assert weeks_to_ask(games, datetime(2026, 12, 1, tzinfo=UTC)) == []


class Lines:
    def __init__(self, rows: list[dict[str, str]] | None, now: datetime = NOW) -> None:
        self.rows = rows
        self._now = now

    def now(self) -> datetime:
        return self._now

    async def results(self, season: int) -> list[dict[str, str]] | None:
        if self.rows is None:
            return None
        return [r for r in self.rows if r["season"] == str(season)]


class Scores:
    def __init__(self, found: list[NflGame] | None) -> None:
        self.found = found
        self.asked: list[tuple[int, int]] = []

    async def games(self, season: int, week: int) -> tuple[datetime, list[NflGame]] | None:
        self.asked.append((season, week))
        return None if self.found is None else (NOW, self.found)


STATE = {"season": "2026", "week": 1, "season_type": "regular"}


def _get(
    lines: Lines, scores: Scores, state: Mapping[str, Any] = STATE, *, key: bool = True
) -> Any:
    app = create_app(Settings(api_token=SecretStr("secret")))

    async def raw() -> Any:
        return state

    with TestClient(app) as client:
        app.state.sleeper_client = SimpleNamespace(get_raw_nfl_state=raw)
        app.state.game_lines = lines
        app.state.game_clock = scores
        headers = {"Authorization": "Bearer secret"} if key else {}
        return client.get("/api/v1/nfl/standings", headers=headers)


def test_the_answer_has_every_club_with_todays_games() -> None:
    scores = Scores([_feed("CHI", "GB", "over", 10, 13), _feed("DAL", "LAR", "over", 7, 3)])
    body = _get(Lines(WEEKS), scores).json()
    assert scores.asked == [(2026, 1)]
    assert (body["season"], body["final"], body["behind"]) == (2026, False, False)
    assert len(body["clubs"]) == 32
    gb = next(c for c in body["clubs"] if c["team"] == "GB")
    assert gb["record"] == {"wins": 1, "losses": 0, "ties": 0, "percent": 1.0}
    assert (gb["pointsFor"], gb["pointsAgainst"]) == (13, 10)
    assert gb["next"]["opponent"] == "DAL"
    assert kickoff_of("2026-09-20", "13:00") == datetime.fromisoformat(gb["next"]["kickoff"])


def test_before_the_first_game_last_years_final_table_is_shown() -> None:
    last = _csv("games-2024-2025.csv")
    lines = Lines([*last, *WEEKS], datetime(2026, 9, 1, tzinfo=UTC))
    body = _get(lines, Scores(None)).json()
    assert (body["season"], body["final"], body["behind"]) == (2025, True, False)


def test_without_the_feed_it_says_a_game_may_be_missing() -> None:
    lines = Lines([*_csv("games-2024-2025.csv"), *WEEKS])
    body = _get(lines, Scores(None)).json()
    assert (body["season"], body["behind"]) == (2025, False)
    played = _rows((1, "2026-09-10", "CHI", "GB", "3", "6"))
    body = _get(Lines([*played, *WEEKS[1:]]), Scores(None)).json()
    assert (body["season"], body["behind"]) == (2026, True)


@pytest.mark.parametrize("rows", [None, []])
def test_no_schedule_says_so(rows: list[dict[str, str]] | None) -> None:
    answer = _get(Lines(rows), Scores(None))
    assert answer.status_code == 503
    assert answer.json()["detail"] == "Couldn't read the standings. Try again."


def test_it_needs_the_key() -> None:
    assert _get(Lines(WEEKS), Scores(None), key=False).status_code == 401
