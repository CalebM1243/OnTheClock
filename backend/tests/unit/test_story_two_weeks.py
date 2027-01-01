"""A playoff matchup that lasts two weeks is told as one game (issue #1598)."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from ontheclock.domain.enums import Position
from ontheclock.story.builtin import HALF_LEVEL, TWO_WEEKS_OPEN, WORDINGS, recap_of
from ontheclock.story.facts import GameFacts, WeekFacts, week_facts
from ontheclock.transactions.grade import SeasonData
from ontheclock.transactions.whatif import Game, Schedule
from ontheclock.waivers.replay import lineup_seats

LONG = {15: (15, 16), 16: (15, 16)}
NAMES = {p: f"Player {p}" for p in ("a", "a2", "b", "b2")}
TEAMS = {1: "Aces", 2: "Bears"}


def _facts(
    week: int, first: tuple[float, float], second: tuple[float, float], bench: float = 0.0
) -> WeekFacts:
    """Teams 1 and 2 score ``first`` in week 15 and ``second`` in week 16; team 1's bench
    receiver scores ``bench`` more than its starter in week 16. The teams are listed the other
    way round in week 16."""
    scores = {15: first, 16: second}
    points = {
        w: {"a": a, "a2": a + bench if w == 16 else 0.0, "b": b, "b2": 0.0}
        for w, (a, b) in scores.items()
    }
    data = SeasonData(
        rosters={w: {1: frozenset({"a", "a2"}), 2: frozenset({"b", "b2"})} for w in scores},
        starters={w: {1: frozenset({"a"}), 2: frozenset({"b"})} for w in scores},
        points=points,
        positions={p: Position.WR for p in NAMES},
        seats=lineup_seats(["WR"]),
        replacement={},
    )
    games = (
        Game(15, 1, 2, first[0], first[1]),
        Game(16, 2, 1, second[1], second[0]),
    )
    schedule = Schedule(games, regular_weeks=14, playoff_teams=2)
    facts = week_facts(week, data, schedule, NAMES, TEAMS, season=2025, long_matchups=LONG)
    assert facts is not None
    return facts


def _awards(facts: WeekFacts) -> Mapping[str, list[int]]:
    return {a.kind: [e.team for e in a.entries] for a in facts.awards}


def _game(facts: WeekFacts) -> GameFacts:
    (game,) = facts.games
    return game


def test_the_first_week_has_no_winner_in_any_output() -> None:
    facts = _facts(15, (133.8, 127.8), (0, 0))
    game = _game(facts)
    assert (game.half, game.winner, game.first.team, game.margin) == (1, None, 1, 6.0)
    assert game.total_first is None
    assert not {"luckiest_win", "toughest_loss"} & set(_awards(facts))
    recap = recap_of(facts)
    assert recap.games[0].situation == "first_half"
    assert "(week 1 of 2)" in recap.chat
    assert "nobody has won yet" in recap.ai
    assert "beat" not in recap.ai.split("--- league facts ---")[1]


def test_a_swap_never_flips_a_first_week() -> None:
    facts = _facts(15, (100.0, 90.0), (0, 0))
    for side in (_game(facts).first, _game(facts).second):
        assert not side.best_lineup_wins
        assert side.swap is None or not side.swap.flips


def test_the_winner_is_by_both_weeks_even_after_losing_the_second() -> None:
    facts = _facts(16, (190.8, 144.0), (147.6, 148.9))
    game = _game(facts)
    assert (game.half, game.winner, game.first.team) == (2, 1, 1)
    assert (game.total_first, game.total_second) == (338.4, 292.9)
    assert game.margin == 45.5
    assert _awards(facts)["toughest_loss"] == [2]
    recap = recap_of(facts)
    assert recap.games[0].situation == "second_half"
    assert "338.4 to 292.9" in recap.games[0].text
    assert "(both weeks 338.4 to 292.9)" in recap.chat
    assert "Both weeks: 338.4 to 292.9" in recap.ai


@pytest.mark.parametrize(
    ("first", "bench", "flips"),
    [
        ((90.0, 100.0), 30.0, True),  # behind by 20 over both weeks: the swap wins it
        ((40.0, 100.0), 30.0, False),  # the swap wins the week only
    ],
)
def test_a_swap_flips_only_over_both_weeks(
    first: tuple[float, float], bench: float, flips: bool
) -> None:
    game = _game(_facts(16, first, (100.0, 110.0), bench))
    assert game.winner == 2
    loser = game.second
    assert loser.swap is not None
    assert loser.swap.flips is flips
    assert loser.best_lineup_wins is flips


def test_level_and_unread_weeks_name_no_winner() -> None:
    assert recap_of(_facts(15, (90.0, 90.0), (0, 0))).games[0].situation == "half_level"
    level = _facts(16, (90.0, 100.0), (100.0, 90.0))
    assert _game(level).winner is None
    assert recap_of(level).games[0].situation == "two_weeks_open"


def test_every_new_wording_fills_and_there_are_seven_of_each_main_one() -> None:
    fields = dict.fromkeys(("w", "l", "wp", "lp", "wt", "lt", "m"), "x")
    for table in (WORDINGS["first_half"], WORDINGS["second_half"], HALF_LEVEL, TWO_WEEKS_OPEN):
        for headline, text in table:
            assert "{" not in (headline + text).format_map(fields)
    assert len(WORDINGS["first_half"]) >= 7
    assert len(WORDINGS["second_half"]) >= 7


def test_a_team_with_nobody_on_it_wins_no_award_and_is_not_ranked() -> None:
    """A league can empty a losing team by hand (issue #1599): its zero is no score."""
    data = SeasonData(
        rosters={1: {1: frozenset({"a"}), 2: frozenset({"b"})}},
        starters={1: {1: frozenset({"a"}), 2: frozenset({"b"})}},
        points={1: {"a": 90.0, "b": 0.0}},
        positions={p: Position.WR for p in NAMES},
        seats=lineup_seats(["WR"]),
        replacement={},
    )
    games = (Game(1, 1, 2, 90.0, 0.0), Game(1, 3, 4, 0.0, 0.0))
    schedule = Schedule(games, regular_weeks=14, playoff_teams=2)
    facts = week_facts(1, data, schedule, NAMES, TEAMS, season=2025)
    assert facts is not None
    awards = _awards(facts)
    assert awards["low_score"] == [2]  # set a lineup and scored nothing: still counts
    points = {line.team: line.points for line in facts.table}
    assert (points[2], points[3], points[4]) == (0.0, None, None)
    ranked = {line.team for line in facts.table if line.rank is not None}
    assert ranked == {1, 2}
    assert [(g.first.team, g.second.team) for g in facts.games] == [(1, 2)]


def test_a_game_against_an_emptied_team_gives_no_win_awards() -> None:
    data = SeasonData(
        rosters={1: {1: frozenset({"a"})}},
        starters={1: {1: frozenset({"a"})}},
        points={1: {"a": 90.0}},
        positions={p: Position.WR for p in NAMES},
        seats=lineup_seats(["WR"]),
        replacement={},
    )
    schedule = Schedule((Game(1, 1, 2, 90.0, 0.0),), regular_weeks=14, playoff_teams=2)
    facts = week_facts(1, data, schedule, NAMES, TEAMS, season=2025)
    assert facts is not None
    assert not {"luckiest_win", "toughest_loss"} & set(_awards(facts))
    assert _awards(facts)["low_score"] == [1]
