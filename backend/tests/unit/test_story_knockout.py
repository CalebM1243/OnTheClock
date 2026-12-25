"""The week recap of a guillotine league: who went out and who won (#1464)."""

from __future__ import annotations

from ontheclock.inseason.seasons import LeagueKindCode
from ontheclock.story.builtin import recap_of
from ontheclock.story.facts import Knockout, WeekFacts, story_of
from ontheclock.transactions.season import sleeper_knockout
from ontheclock.transactions.whatif import Schedule
from tests.unit.story_helpers import League, league
from tests.version_helpers import league as sleeper_league

TEAMS = frozenset(range(1, 9))


def chopped(seed: int = 1, **kw: object) -> League:
    return league(seed, games=False, **kw)  # type: ignore[arg-type]


def told(lg: League, knockout: Knockout | None, week: int) -> WeekFacts:
    book = story_of(
        lg.data,
        Schedule((), lg.schedule.regular_weeks, None),
        lg.names,
        lg.team_names,
        season=2026,
        finished_through=week,
        knockout=knockout,
    )
    return book.weeks[week]


def lowest_first(lg: League, week: int) -> list[int]:
    """The teams of a week, lowest score first."""
    facts = told(lg, None, week)
    return [t.team for t in sorted(facts.table, key=lambda t: t.points or 0.0)]


def marks(out: dict[int, int], final_week: int | None = None) -> Knockout:
    return Knockout(True, out, TEAMS, final_week)


def test_a_normal_week_names_who_the_site_marked_and_how_many_are_left() -> None:
    lg = chopped()
    first = lowest_first(lg, 1)[0]
    # The site's mark wins over the scores: not this week's lowest.
    second_lowest = [t for t in lowest_first(lg, 2) if t != first][1]
    facts = told(lg, marks({first: 1, second_lowest: 2}), 2)
    assert [t.team for t in facts.knocked_out] == [second_lowest]
    assert facts.teams_left == 6
    assert facts.champion is None
    assert facts.guillotine
    assert not facts.playoff
    lead = recap_of(facts).lead
    assert lead is not None
    assert lead.startswith(f"Knocked out: Team {second_lowest}, ")
    assert lead.endswith("points. 6 teams left.")
    assert recap_of(facts).chat.splitlines()[:2] == ["WEEK 2", lead]
    assert f"Fact: {lead}" in recap_of(facts).ai
    # A team long out neither scores nor wins an award.
    assert first not in {t.team for t in facts.table if t.points is not None}
    assert all(e.team != first for a in facts.awards for e in a.entries)


def test_two_out_in_one_week_are_both_named() -> None:
    lg = chopped()
    a, b = sorted(lowest_first(lg, 1)[:2])
    facts = told(lg, marks({a: 1, b: 1}), 1)
    assert [t.team for t in facts.knocked_out] == [a, b]
    lead = recap_of(facts).lead
    assert lead is not None
    assert f"Team {a}, " in lead
    assert f", and Team {b}, " in lead
    assert lead.endswith("6 teams left.")


def test_a_week_the_site_has_not_marked_says_only_who_scored_lowest() -> None:
    lg = chopped()
    low = lowest_first(lg, 1)[0]
    facts = told(lg, marks({}), 1)
    assert (facts.knocked_out, facts.teams_left, facts.champion) == ((), None, None)
    recap = recap_of(facts)
    assert recap.lead is not None
    assert recap.lead.startswith(f"Lowest score: Team {low}, ")
    assert "left" not in recap.lead
    assert "Knocked out" not in recap.chat
    assert "Low score:" not in recap.chat  # the first line already says it


def final_marks(lg: League, *, last_marked: bool) -> tuple[Knockout, int, int]:
    """Six teams out in weeks 1 to 6, the last two play week 7: ``(marks, winner, loser)``."""
    out: dict[int, int] = {}
    for week in range(1, 7):
        low = next(t for t in lowest_first(lg, week) if t not in out)
        out[low] = week
    a, b = (t for t in lowest_first(lg, 7) if t not in out)
    if last_marked:
        out[a] = 7
    return marks(out, 7), b, a


def test_the_last_week_names_the_last_one_standing() -> None:
    lg = chopped(weeks=7)
    for last_marked in (True, False):
        knockout, winner, loser = final_marks(lg, last_marked=last_marked)
        facts = told(lg, knockout, 7)
        assert facts.champion is not None
        assert facts.champion.team == winner
        assert [t.team for t in facts.knocked_out] == ([loser] if last_marked else [])
        assert recap_of(facts).lead == f"Last one standing: Team {winner}"
        places = {f.team: (f.place, f.of, f.out_week) for f in facts.finishes}
        assert places[winner] == (1, 8, None)
        assert places[loser] == (2, 8, 7)
        assert len(places) == 8
        first_out = next(t for t, w in knockout.out.items() if w == 1)
        assert places[first_out] == (8, 8, 1)


def test_the_last_two_are_the_final_even_without_a_named_last_week() -> None:
    lg = chopped(weeks=7)
    knockout, winner, _ = final_marks(lg, last_marked=False)
    facts = told(lg, marks(dict(knockout.out)), 7)
    assert facts.champion is not None
    assert facts.champion.team == winner
    assert told(lg, marks(dict(knockout.out)), 5).champion is None


def test_equal_scores_in_an_unmarked_final_name_nobody() -> None:
    lg = chopped(weeks=7)
    knockout, a, b = final_marks(lg, last_marked=False)
    points = {w: dict(p) for w, p in lg.data.points.items()}
    for x, y in zip(sorted(lg.data.starters[7][a]), sorted(lg.data.starters[7][b]), strict=True):
        points[7][x] = points[7][y] = 10.0
    lg.data = type(lg.data)(
        lg.data.seats,
        lg.data.positions,
        lg.data.rosters,
        points,
        lg.data.replacement,
        lg.data.starters,
    )
    facts = told(lg, knockout, 7)
    assert facts.champion is None
    assert {f.team for f in facts.finishes}.isdisjoint({a, b})
    assert len(facts.finishes) == 6
    assert recap_of(facts).lead is not None
    assert str(recap_of(facts).lead).startswith("Lowest score: ")


def test_an_all_play_league_without_head_to_head_is_not_a_guillotine() -> None:
    facts = told(chopped(), Knockout(False, {}, TEAMS), 1)
    assert not facts.guillotine
    assert (facts.knocked_out, facts.champion) == ((), None)
    assert recap_of(facts).lead is None


def test_only_a_platform_that_says_so_makes_it_a_guillotine() -> None:
    facts = told(chopped(), None, 1)
    assert not facts.guillotine
    assert recap_of(facts).lead is None
    assert (facts.knocked_out, facts.teams_left, facts.champion) == ((), None, None)


def test_sleeper_goes_by_the_leagues_own_type() -> None:
    for kind, guillotine in ((LeagueKindCode.GUILLOTINE, True), (LeagueKindCode.REDRAFT, False)):
        found = sleeper_knockout(sleeper_league(kind=kind))
        assert found.guillotine is guillotine
        assert found.teams
        assert not found.out
