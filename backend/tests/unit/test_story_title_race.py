"""The title race in the week recap (issue #2498): which games were for the title, and the
champion at the head of the recap and its copies."""

from __future__ import annotations

from dataclasses import replace

import pytest

from ontheclock.playoffodds.rounds import BracketGame, BracketRound, BracketSide
from ontheclock.story.builtin import recap_of
from ontheclock.story.facts import StoryBook, WeekFacts, story_of
from ontheclock.story.title_race import title_race, titled
from ontheclock.transactions.whatif import Game
from tests.unit.story_helpers import league


def _book(long_final: bool = False) -> StoryBook:
    """Eight made-up teams; playoffs from week 5, the pairs of the round robin."""
    made = league(3, regular_weeks=4)
    if long_final:  # the same two play both weeks
        fifth = {(g.home, g.away) for g in made.schedule.games if g.week == 5}
        kept = [g for g in made.schedule.games if g.week != 6]
        for a, b in sorted(fifth):
            points = {
                t: sum(made.data.points[6][p] for p in made.data.starters[6][t]) for t in (a, b)
            }
            kept.append(Game(6, a, b, round(points[a], 1), round(points[b], 1)))
        made.schedule = replace(made.schedule, games=tuple(kept))
    return story_of(
        made.data,
        made.schedule,
        made.names,
        made.team_names,
        season=2026,
        finished_through=6,
        long_matchups={5: (5, 6), 6: (5, 6)} if long_final else None,
    )


def _round(name: str, weeks: tuple[int, ...], *pairs: tuple[int, int]) -> BracketRound:
    games = tuple(BracketGame(BracketSide(a), BracketSide(b), None) for a, b in pairs)
    return BracketRound(name, weeks, games)


def _pair(facts: WeekFacts, i: int) -> tuple[int, int]:
    return facts.games[i].second.team, facts.games[i].first.team


@pytest.mark.parametrize(
    ("name", "mark"),
    [("quarterfinals", "quarterfinal"), ("semifinals", "semifinal"), ("round 1", "round")],
)
def test_an_earlier_round_marks_its_games_and_no_others(name: str, mark: str) -> None:
    facts = _book().weeks[5]
    race = title_race([_round(name, (5,), _pair(facts, 1))], facts)
    assert race is not None
    assert race.marks == ("out", mark, "out", "out")
    assert race.champion is None


def test_the_final_names_the_winner_of_the_recaps_scores() -> None:
    facts = _book().weeks[6]
    race = title_race([_round("final", (6,), _pair(facts, 2))], facts)
    assert race is not None
    assert race.champion is not None
    game = facts.games[2]
    assert (race.champion.team, race.champion.points) == (game.first.team, game.first.points)


def test_a_two_week_final_has_no_champion_after_its_first_week() -> None:
    book = _book(long_final=True)
    first, second = book.weeks[5], book.weeks[6]
    final = [_round("final", (5, 6), _pair(first, 0))]
    early, late = title_race(final, first), title_race(final, second)
    assert early is not None
    assert "final" in early.marks
    assert early.champion is None
    assert late is not None
    assert late.champion is not None


def test_nothing_is_said_without_a_sure_match() -> None:
    facts = _book().weeks[6]
    a, b = facts.games[0].first.team, facts.games[1].first.team
    assert title_race([], facts) is None
    assert title_race([_round("final", (7,), _pair(facts, 0))], facts) is None
    assert title_race([_round("final", (6,), (a, b))], facts) is None
    regular = _book().weeks[4]
    assert title_race([_round("final", (4,), _pair(regular, 0))], regular) is None


def test_the_champion_leads_the_recap_and_both_copies() -> None:
    facts = _book().weeks[6]
    race = title_race([_round("final", (6,), _pair(facts, 3))], facts)
    assert race is not None
    assert race.champion is not None
    recap = titled(recap_of(facts), facts, race)
    won = f"{race.champion.name} won the title"
    assert (recap.headline, recap.games[0].game, recap.games[0].headline) == (won, 3, won)
    lines = recap.chat.split("\n")
    assert lines[1] == won
    assert sum(line.startswith("Title game: ") for line in lines) == 1
    assert len(recap.chat) <= 700
    assert f"--- league facts ---\nFact: {won}\n" in recap.ai


def test_a_semifinals_winner_goes_to_the_final() -> None:
    facts = _book().weeks[5]
    race = title_race([_round("semifinals", (5,), _pair(facts, 0))], facts)
    assert race is not None
    before = recap_of(facts)
    recap = titled(before, facts, race)
    winner = facts.games[0].first.name
    said = next(t for t in recap.games if t.game == 0)
    assert said.text.endswith(f" {winner} goes to the final.")
    assert recap.headline == before.headline
    assert any(line.startswith("Semifinal: ") for line in recap.chat.split("\n"))
