"""How the person's own last week ended (issue #1475, ontheclock/story/last_week.py)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.story.last_week import GotThrough, LastWeek, last_week_of
from ontheclock.waivers.matchup import Game, WeekLines
from ontheclock.waivers.season_end import sleeper_long_matchups

MONDAY = datetime(2026, 10, 13, 0, 15, tzinfo=UTC)
THURSDAY = datetime(2026, 10, 16, 0, 15, tzinfo=UTC)


def _lines(*kickoffs: datetime) -> WeekLines:
    games = {f"T{i}": Game(None, None, True, k) for i, k in enumerate(kickoffs)}
    return WeekLines(games, MONDAY)


def _book(*weeks: tuple[int, float, float], guillotine: bool = False) -> Any:
    """Team 1 against team 2, listed winner first as the facts do."""

    def facts(mine: float, theirs: float) -> Any:
        sides = [SimpleNamespace(team=1, points=mine), SimpleNamespace(team=2, points=theirs)]
        sides.sort(key=lambda s: -s.points)
        game = SimpleNamespace(first=sides[0], second=sides[1], unsure=False)
        return SimpleNamespace(games=(game,), guillotine=guillotine)

    return SimpleNamespace(weeks={week: facts(a, b) for week, a, b in weeks})


def _ask(
    book: Any, week: int = 5, team: int | None = 1, **changed: Any
) -> LastWeek | GotThrough | None:
    asked: dict[str, Any] = {
        "long_matchups": {},
        "played": _lines(MONDAY - timedelta(days=1), MONDAY),
        "coming": _lines(THURSDAY + timedelta(days=3), THURSDAY),
        "read_at": None,
        **changed,
    }
    return last_week_of(book, week, team, **asked)


@pytest.mark.parametrize(
    ("mine", "theirs", "won"), [(107.1, 105.4, True), (99.0, 105.4, False), (90.0, 90.0, None)]
)
def test_a_win_a_loss_and_a_tie(mine: float, theirs: float, won: bool | None) -> None:
    assert _ask(_book((5, mine, theirs))) == LastWeek(mine, theirs, won, THURSDAY)


def test_nothing_without_a_team_a_game_or_the_newest_week() -> None:
    book = _book((4, 1.0, 2.0), (5, 3.0, 2.0))
    assert _ask(book, team=None) is None
    assert _ask(book, team=9) is None  # a bye
    assert _ask(book, week=4) is None
    assert _ask(_book()) is None


def test_no_next_week_in_the_schedule_says_nothing() -> None:
    book = _book((5, 3.0, 2.0))
    assert _ask(book, coming=None) is None
    assert _ask(book, coming=_lines()) is None


def test_an_espn_read_must_be_from_after_the_last_game() -> None:
    book = _book((5, 3.0, 2.0))
    assert _ask(book, read_at=MONDAY + timedelta(hours=1)) is None
    assert _ask(book, read_at=MONDAY + timedelta(hours=5)) is not None
    assert _ask(book, read_at=MONDAY + timedelta(hours=5), played=None) is None


def test_a_two_week_matchup_is_told_after_its_second_week() -> None:
    long = {15: (15, 16), 16: (15, 16)}
    first_only = _book((15, 120.0, 90.0))
    assert _ask(first_only, week=15, long_matchups=long) is None
    both = _book((15, 120.0, 90.0), (16, 80.0, 115.0))
    told = _ask(both, week=16, long_matchups=long)
    assert isinstance(told, LastWeek)
    assert (told.points, told.opponent_points, told.won) == (200.0, 205.0, False)


@pytest.mark.parametrize(
    ("round_type", "expected"),
    [
        (0, {}),
        (1, {17: (17, 18), 18: (17, 18)}),
        (2, {15: (15, 16), 16: (15, 16), 17: (17, 18), 18: (17, 18)}),
    ],
)
def test_the_two_week_matchups_of_a_sleeper_league(
    round_type: int, expected: dict[int, tuple[int, int]]
) -> None:
    teams = 4 if round_type == 2 else 6
    settings = {"playoff_week_start": 15, "playoff_teams": teams, "playoff_round_type": round_type}
    assert sleeper_long_matchups(settings, 10) == expected


def _chopped(
    out: tuple[tuple[int, float | None], ...] = ((3, 61.0),),
    *,
    champion: object = None,
    finishes: tuple[object, ...] = (),
) -> Any:
    """A guillotine week 5: team 1 scored 94.9, team 2 70; ``out`` are those marked."""
    scores = {1: 94.9, 2: 70.0, **dict(out), 9: None}
    facts = SimpleNamespace(
        guillotine=True,
        games=(),
        table=tuple(SimpleNamespace(team=t, points=p) for t, p in scores.items()),
        knocked_out=tuple(SimpleNamespace(team=t, name=f"Team {t}", points=p) for t, p in out),
        champion=champion,
        finishes=finishes,
    )
    return SimpleNamespace(weeks={5: facts})


def test_a_guillotine_team_still_in_is_told_it_got_through() -> None:
    assert _ask(_chopped()) == GotThrough(94.9, "Team 3", 61.0, THURSDAY)


def test_when_two_went_out_the_lower_one_is_named() -> None:
    found = _ask(_chopped(((3, 61.0), (4, 55.5))))
    assert found == GotThrough(94.9, "Team 4", 55.5, THURSDAY)


@pytest.mark.parametrize(
    ("book", "team"),
    [
        (_chopped(()), 1),  # nobody marked: the lowest score is not yet the one out
        (_chopped(), 3),  # you went out
        (_chopped(), 9),  # out in an earlier week: no score
        (_chopped(), 8),  # not in the week at all
        (_chopped(((3, None),)), 1),  # nothing to say about the one out
        (_chopped(champion=object()), 1),  # decided: the season's end says it
        (_chopped(finishes=(object(),)), 1),
    ],
)
def test_a_guillotine_week_with_nothing_to_say(book: Any, team: int) -> None:
    assert _ask(book, team=team) is None


def test_a_guillotine_week_waits_for_an_espn_read_after_the_last_game() -> None:
    assert _ask(_chopped(), read_at=MONDAY + timedelta(hours=3)) is None
    assert _ask(_chopped(), read_at=MONDAY + timedelta(hours=5)) is not None
    assert _ask(_chopped(), coming=None) is None
