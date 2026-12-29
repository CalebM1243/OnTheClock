"""The awards shelf counts what the week recaps gave, and nothing else (issue #2277)."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace

import pytest

from ontheclock.story.facts import StoryBook, story_of
from ontheclock.story.shelf import KINDS, shelves_of
from tests.unit.story_helpers import League, league
from tests.unit.test_api_transactions import LEAGUE, _api, _history
from tests.unit.test_api_transactions import league as sleeper_league  # noqa: F401


def _book(lg: League, through: int) -> StoryBook:
    return story_of(
        lg.data, lg.schedule, lg.names, lg.team_names, season=2026, finished_through=through
    )


@pytest.mark.parametrize(("median", "ties"), [(False, False), (False, True), (True, False)])
def test_the_shelf_is_each_weeks_awards_added_up(median: bool, ties: bool) -> None:
    lg = league(3, teams=4, weeks=5, median=median, ties=ties)
    book = _book(lg, 5)
    shelves = shelves_of(book)
    given = Counter(
        (team, award.kind, week)
        for week, facts in book.weeks.items()
        for award in facts.awards
        for team in {e.team for e in award.entries}
    )
    shown = Counter(
        (s.team, b.kind, week) for s in shelves.teams for b in s.badges for week in b.weeks
    )
    assert shown == given
    assert {s.team for s in shelves.teams} == {1, 2, 3, 4}
    assert [s.total for s in shelves.teams] == sorted(
        (s.total for s in shelves.teams), reverse=True
    )
    assert [x.kind for x in shelves.leaders] == [k for k in KINDS if any(g[1] == k for g in given)]
    for leader in shelves.leaders:
        counts = Counter(team for team, kind, _ in given if kind == leader.kind)
        assert leader.count == max(counts.values())
        assert list(leader.teams) == sorted(t for t, n in counts.items() if n == leader.count)


def test_a_week_without_a_recap_is_named() -> None:
    lg = league(5, teams=4, weeks=4)
    book = _book(lg, 4)
    gap = StoryBook(2026, {w: f for w, f in book.weeks.items() if w != 2})
    shelves = shelves_of(gap)
    assert shelves.finished_weeks == (1, 3, 4)
    assert shelves.missing_weeks == (2,)


@pytest.mark.usefixtures("sleeper_league")
def test_the_sleeper_route_matches_the_recaps() -> None:
    url = f"/api/v1/sleeper/leagues/{LEAGUE}"
    with _api() as api:
        shelves = api.get(f"{url}/awards").json()
        given: Counter[tuple[int, str, int]] = Counter()
        for week in shelves["finishedWeeks"]:
            for award in api.get(f"{url}/story", params={"week": week}).json()["awards"]:
                given.update(
                    (e, award["kind"], week) for e in {x["team"] for x in award["entries"]}
                )
        shown = Counter(
            (s["team"], b["kind"], week)
            for s in shelves["teams"]
            for b in s["badges"]
            for week in b["weeks"]
        )
        assert shown == given
        assert shelves["mine"] is None


def test_the_espn_route_needs_a_read() -> None:
    url = "/api/v1/espn/leagues/555/awards"
    with _api() as api:
        assert api.get(url).status_code == 404
        assert api.post("/api/v1/espn/leagues/555/transactions", json=_history()).status_code == 200
        assert api.get(url).json()["finishedWeeks"] == [1, 2]


def test_weeks_before_the_league_began_are_not_missing() -> None:
    lg = league(5, teams=4, weeks=4)
    late = replace(lg.data, first_week=3)
    for week in (1, 2):
        late = replace(late, rosters={w: r for w, r in late.rosters.items() if w != week})
    shelves = shelves_of(_book(replace(lg, data=late), 4))
    assert shelves.finished_weeks == (3, 4)
    assert shelves.missing_weeks == ()
