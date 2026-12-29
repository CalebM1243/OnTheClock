"""Whom each player plays, on the rows of the answers that name players (issue #2947)."""

from __future__ import annotations

from datetime import UTC, datetime

from ontheclock.api.meets import MeetsOut, meets_of, with_meets
from ontheclock.domain.models import DomainModel
from ontheclock.waivers.matchup import Game, Venue, WeekLines, parse_week

AT = datetime(2026, 10, 4, 17, tzinfo=UTC)


def _week(**games: Game) -> WeekLines:
    return WeekLines(games, AT)


def _game(opponent: str | None, home: bool) -> Game:
    return Game(None, None, home, AT, opponent=opponent)


def test_the_schedule_file_names_both_opponents() -> None:
    rows = [
        {"season": "2026", "week": "5", "home_team": h, "away_team": a, "gameday": "2026-10-11"}
        for h, a in [
            ("DAL", "SF"),
            ("NYG", "PHI"),
            ("GB", "CHI"),
            ("KC", "DEN"),
            ("BUF", "MIA"),
            ("BAL", "CIN"),
            ("SEA", "ARI"),
            ("DET", "MIN"),
            ("LA", "LV"),
            ("TB", "ATL"),
            ("NO", "CAR"),
            ("HOU", "IND"),
            ("TEN", "JAX"),
        ]
    ]
    games = parse_week(rows, 2026, 5)
    assert (games["DAL"].opponent, games["SF"].opponent) == ("SF", "DAL")


def test_home_and_away() -> None:
    found = meets_of(_week(DAL=_game("SF", True), SF=_game("DAL", False)))
    assert found["DAL"] == MeetsOut(opponent="SF", home=True)
    assert found["SF"] == MeetsOut(opponent="DAL", home=False)


def test_on_neutral_ground_both_are_versus() -> None:
    there = Venue(location="Neutral")
    game = Game(None, None, False, AT, there, opponent="JAX")
    assert meets_of(_week(MIA=game))["MIA"].home


def test_a_bye_or_no_schedule_names_nobody() -> None:
    assert meets_of(None) == {}
    assert meets_of(_week(DAL=_game(None, True))) == {}


class _Player(DomainModel):
    team: str | None


class _Row(DomainModel):
    player: _Player
    meets: MeetsOut | None = None


class _Seat(DomainModel):
    team: str | None
    meets: MeetsOut | None = None


class _Answer(DomainModel):
    rows: list[_Row]
    seats: list[_Seat]


def test_every_row_that_plays_is_told_and_the_rest_are_left() -> None:
    meets = {"DAL": MeetsOut(opponent="SF", home=True)}
    answer = _Answer(
        rows=[_Row(player=_Player(team="DAL")), _Row(player=_Player(team="NYG"))],
        seats=[_Seat(team="DAL"), _Seat(team=None)],
    )
    told = with_meets(answer, meets)
    assert [row.meets for row in told.rows] == [meets["DAL"], None]
    assert [seat.meets for seat in told.seats] == [meets["DAL"], None]
    assert with_meets(answer, {}) is answer
