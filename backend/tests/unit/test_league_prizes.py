"""Each prize worked by hand (issue #2207)."""

from __future__ import annotations

from ontheclock.league_prizes import (
    Prize,
    Row,
    Season,
    Standing,
    Week,
    offered,
    rows_of,
    totals_of,
)

# Two regular weeks and two playoff weeks, three teams.
WEEKS = [
    Week(1, False, {1: 100.0, 2: 90.0, 3: 100.0}),
    Week(2, False, {1: 80.0, 2: 120.0, 3: 70.0}),
    Week(3, True, {1: 130.0, 2: 60.0, 3: 50.0}),
]
STANDINGS = [
    Standing(1, wins=2, losses=0, points_for=180.0),
    Standing(2, wins=1, losses=1, points_for=210.0),
    Standing(3, wins=0, losses=2, points_for=170.0),
]


def season(weeks: int = 3, **more: object) -> Season:
    return Season(WEEKS[:weeks], STANDINGS, regular_weeks=2, **more)  # type: ignore[arg-type]


def row(kind: str, amount: int = 10, *, after: int = 3, **more: object) -> Row:
    (found,) = rows_of([Prize(kind, amount)], season(after, **more), playoff_weeks=False)
    return found


def test_a_tied_week_is_shared_and_playoff_weeks_count_only_when_asked() -> None:
    rows = rows_of([Prize("weekly", 10)], season(), playoff_weeks=False)
    assert [(r.week, r.winners, r.value) for r in rows] == [(1, (1, 3), 100.0), (2, (2,), 120.0)]
    assert totals_of(rows) == {1: 5.0, 2: 10.0, 3: 5.0}
    ticked = rows_of([Prize("weekly", 10)], season(), playoff_weeks=True)
    assert [(r.week, r.winners) for r in ticked][-1] == (3, (1,))


def test_a_week_that_may_still_be_corrected_is_marked() -> None:
    rows = rows_of([Prize("weekly", 10)], season(2, provisional_week=2), playoff_weeks=False)
    assert [r.provisional for r in rows] == [False, True]


def test_most_points_names_the_leader_and_the_margin_until_the_season_is_over() -> None:
    early = row("most_points", after=1)
    assert (early.open, early.winners, early.value, early.margin) == (True, (2,), 210.0, 30.0)
    done = row("most_points")
    assert (done.open, done.winners, done.margin) == (False, (2,), None)


def test_best_record_and_last_place() -> None:
    assert (row("best_record").winners, row("best_record").record) == ((1,), (2, 0, 0))
    assert row("last_place").winners == (3,)
    # Last place pays in: it is nobody's winnings.
    assert totals_of([row("last_place")]) == {}


def test_places_are_open_until_somebody_holds_them() -> None:
    assert row("champion").open
    won = rows_of(
        [Prize("champion", 100), Prize("second", 50), Prize("third", 25)],
        season(finish={"champion": 2, "second": 1}),
        playoff_weeks=False,
    )
    assert [(r.winners, r.open) for r in won] == [((2,), False), ((1,), False), ((), True)]
    assert totals_of(won) == {2: 100.0, 1: 50.0}


def test_nothing_is_decided_before_week_one() -> None:
    rows = rows_of(
        [Prize(k, 10) for k in ("most_points", "best_record", "weekly", "champion")],
        Season(),
        playoff_weeks=False,
    )
    assert [(r.kind, r.open, r.winners) for r in rows] == [
        ("most_points", True, ()),
        ("best_record", True, ()),
        ("champion", True, ()),
    ]


def test_what_the_prizes_add_up_to() -> None:
    prizes = [Prize("champion", 100), Prize("weekly", 10), Prize("last_place", 20)]
    assert offered(prizes, season(), playoff_weeks=False, playoffs=3) == 120
    assert offered(prizes, season(), playoff_weeks=True, playoffs=3) == 150
