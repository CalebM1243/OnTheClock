"""Week-18 rest odds, checked against real 2022-2024 results (nflverse, CC BY 4.0)."""

from __future__ import annotations

import csv
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from ontheclock.domain.enums import Position
from ontheclock.waivers import resting as rs
from ontheclock.waivers import survival as sv
from tests.unit.test_waiver_survival import league

RESULTS = Path(__file__).parents[1] / "fixtures" / "nflverse" / "results-2022-2024.csv"


def rows(season: int, unplayed_from: int = 19, line: str = "") -> list[dict[str, str]]:
    with RESULTS.open(newline="") as handle:
        kept = [r for r in csv.DictReader(handle) if r["season"] == str(season)]
    for row in kept:
        row["spread_line"] = line
        if int(row["week"]) >= unplayed_from:
            row["result"] = ""
    return kept


def seeding(season: int, conference: int) -> list[str]:
    games = rs.season_games(rows(season), season)
    assert games is not None
    wins = np.zeros((1, 32, 32))
    schedule = np.zeros((32, 32))
    for g in games:
        assert g.result is not None
        rs._add(wins, g, np.array([(np.sign(g.result) + 1) / 2]))
        schedule[g.home, g.away] += 1
        schedule[g.away, g.home] += 1
    seeded = rs.seeds(wins, schedule)[0]
    clubs = range(16 * conference, 16 * conference + 16)
    return [rs.CLUBS[c] for c in sorted(clubs, key=lambda c: seeded[c]) if seeded[c] <= 7]


@pytest.mark.parametrize(
    ("season", "afc", "nfc"),
    [
        (2023, "BAL BUF KC HOU CLE MIA PIT", "SF DAL DET TB PHI LAR GB"),
        (2024, "KC BUF BAL HOU LAC PIT DEN", "DET PHI TB LAR MIN WAS GB"),
    ],
)
def test_the_final_seeds_are_the_real_ones(season: int, afc: str, nfc: str) -> None:
    assert seeding(season, 0) == afc.split()
    assert seeding(season, 1) == nfc.split()


@pytest.mark.parametrize(
    ("season", "club", "state"),
    [
        (2023, "SF", rs.State.SETTLED),  # the 1 seed on a tie-breaker
        (2023, "CLE", rs.State.SETTLED),
        (2024, "HOU", rs.State.SETTLED),
        (2022, "NYG", rs.State.SETTLED),
        (2024, "DET", rs.State.HOME),  # played Minnesota for the 1 seed
    ],
)
def test_known_states_before_the_last_week(season: int, club: str, state: rs.State) -> None:
    odds = rs.rest_odds(rows(season), season)  # week 18's own results are not looked at
    assert odds is not None
    assert odds.states[club][state] == 1.0
    assert odds.chance[club] == pytest.approx(rs.REST_CHANCE[state])


def test_two_weeks_out_every_club_has_a_chance_within_seconds() -> None:
    started = time.monotonic()
    odds = rs.rest_odds(rows(2024, unplayed_from=16, line="3"), 2024)
    assert time.monotonic() - started < 30  # about 3 s; a shared CI runner is slower
    assert odds is not None
    assert set(odds.chance) == set(rs.CLUBS)
    assert all(0 <= c <= rs.REST_CHANCE[rs.State.SETTLED] for c in odds.chance.values())
    for by_state in odds.states.values():
        assert sum(by_state.values()) == pytest.approx(1.0)


def test_only_lines_up_to_the_first_open_week_are_used() -> None:
    games = rs.season_games(rows(2024, unplayed_from=17, line="3"), 2024)
    assert games is not None
    open_ = [g for g in games if g.result is None and g.week < 18]
    later = [replace(g, line=40.0) if g.week > 17 else g for g in games]
    first, second = rs._home_win(games, open_), rs._home_win(later, open_)
    assert first is not None
    assert second is not None
    assert np.array_equal(first, second)


def test_no_odds_without_a_whole_schedule_a_line_or_being_close_enough() -> None:
    assert rs.rest_odds([], 2024) is None
    assert rs.rest_odds(rows(2024)[:100], 2024) is None
    assert rs.rest_odds(rows(2024, unplayed_from=15, line="3"), 2024) is None
    assert rs.rest_odds(rows(2024, unplayed_from=17), 2024) is None  # open games, no line
    assert rs.rest_odds(rows(2024), 2020) is None
    unknown = rows(2024)
    unknown[0]["home_team"] = ""
    assert rs.rest_odds(unknown, 2024) is None


def test_a_settled_club_gets_a_line_only_when_one_of_its_players_is_shown() -> None:
    odds = rs.rest_odds(rows(2023), 2023)
    assert odds is not None
    assert rs.settled_notes(odds, {"SF", "DAL", None}) == [
        "The 49ers' seed is settled: their starters may sit."
    ]
    assert rs.settled_notes(odds, {"DAL"}) == []


class Later:
    """Background work held until the test runs it."""

    def __init__(self) -> None:
        self.held: list[Callable[[], None]] = []

    def __call__(self, work: Callable[[], None]) -> None:
        self.held.append(work)


def test_the_odds_are_made_off_the_request_and_kept_for_the_day() -> None:
    later, made, day = Later(), [], [date(2027, 1, 5)]

    def compute(_: object, season: int) -> rs.RestOdds:
        made.append(season)
        return rs.RestOdds(season, {}, {})

    watch = rs.RestWatch(compute=compute, start=later, today=lambda: day[0])
    schedule = rows(2024, unplayed_from=18)
    assert watch.latest(2024, schedule) is None
    assert watch.latest(2024, schedule) is None  # not started twice
    assert len(later.held) == 1
    later.held.pop()()
    assert watch.latest(2024, schedule) is not None
    assert not later.held
    assert made == [2024]
    assert watch.latest(2025, schedule) is None  # never another season's
    later.held.pop()()
    day[0] = date(2027, 1, 6)
    assert watch.latest(2025, schedule) is not None  # the old one while the new is made
    assert len(later.held) == 1


def test_a_failure_leaves_the_flat_number() -> None:
    def broken(_: object, season: int) -> rs.RestOdds:
        raise ValueError("bad file")

    later = Later()
    watch = rs.RestWatch(compute=broken, start=later)
    assert watch.latest(2024, []) is None
    later.held.pop()()
    assert watch.latest(2024, []) is None
    assert not later.held  # not retried until something changes


# ------------------------------------------------------- in the bid engine

QUIET = sv.Assumptions(free_pickup_me=0.0, free_pickup_rival=0.0)


def worlds(state_week: int, final: int, rest: Mapping[str, float] | None) -> sv._Worlds:
    state, knowledge = league(week=state_week, final=final, free={"star": (Position.RB, 25.0)})
    clubs = {p: "AAA" if p.startswith("t0") else "BBB" for p in state.positions}
    state = replace(state, clubs=clubs, rest=rest)
    return sv._draw(sv._board(state, knowledge), 2, 2000, QUIET, final, 1)


def test_only_week_18_changes_with_the_club_odds() -> None:
    for final in (17, 18):
        flat = worlds(16, final, None)
        by_club = worlds(16, final, {"AAA": 0.9, "BBB": 0.0})
        same = 2 if final == 18 else len(flat.active)
        assert np.array_equal(flat.active[:same], by_club.active[:same])
        assert np.array_equal(flat.points, by_club.points)


def test_each_club_rests_its_players_together_at_its_own_chance() -> None:
    drawn = worlds(18, 18, {"AAA": 1.0})
    state, knowledge = league(week=18, final=18, free={"star": (Position.RB, 25.0)})
    ids = sv._board(replace(state, clubs={}), knowledge).ids
    first = [i for i, p in enumerate(ids) if p.startswith("t0")]
    second = [i for i, p in enumerate(ids) if p.startswith("t1")]
    assert not drawn.active[0][:, first].any()
    playing = drawn.active[0][:, second].mean(axis=1)
    # the club it isn't told about rests at the flat 11%, all its players at once
    assert (playing == 0).mean() == pytest.approx(QUIET.final_week_rest, abs=0.03)
