"""Settled seeds before week 18, checked against real 2022-2024 results (nflverse)."""

from __future__ import annotations

import csv
from collections.abc import Callable
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from ontheclock.waivers import resting as rs

RESULTS = Path(__file__).parents[1] / "fixtures" / "nflverse" / "results-2022-2024.csv"


def rows(season: int, unplayed_from: int = 19) -> list[dict[str, str]]:
    with RESULTS.open(newline="") as handle:
        kept = [r for r in csv.DictReader(handle) if r["season"] == str(season)]
    for row in kept:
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
    ("season", "settled", "open_"),
    [
        (2023, ["SF", "CLE"], ["DAL", "DET"]),  # SF holds the 1 seed on a tie-breaker
        (2024, ["HOU"], ["DET", "MIN"]),  # who played each other for the 1 seed
        (2022, ["NYG"], ["SEA"]),
    ],
)
def test_known_settled_seeds_before_the_last_week(
    season: int, settled: list[str], open_: list[str]
) -> None:
    found = rs.settled_clubs(rows(season), season)  # week 18's results are not looked at
    assert found is not None
    assert set(settled) <= found
    assert not set(open_) & found


def test_clubs_out_of_it_or_still_fighting_for_a_place_are_not_settled() -> None:
    found = rs.settled_clubs(rows(2023), 2023)
    assert found is not None
    eliminated = {"ARI", "CAR", "NE", "NYG", "WAS"}
    on_the_bubble = {"GB", "HOU", "IND", "JAX"}  # each played for a playoff place
    assert not (eliminated | on_the_bubble) & found


def test_a_club_that_needs_other_results_to_get_in_is_not_settled() -> None:
    # Made-up results on the 2023 schedule (random seed 20), where Dallas gets in half
    # the time whatever it does itself, and always at the same seed when it does.
    games = rs.season_games(rows(2023), 2023)
    assert games is not None
    rng = np.random.default_rng(20)
    strength = rng.normal(0, 1, 32)
    wins = np.zeros((1, 32, 32))
    schedule = np.zeros((32, 32))
    for g in games:
        schedule[g.home, g.away] += 1
        schedule[g.away, g.home] += 1
        if g.week < 18:
            home = rng.random() < 1 / (1 + np.exp(strength[g.away] - strength[g.home]))
            rs._add(wins, g, np.array([float(home)]))
    last = [g for g in games if g.week == 18]
    home_won = np.random.default_rng(1).random((rs.ENDINGS, len(last))) < 0.5
    found = rs.settled(wins, schedule, last, home_won)
    assert not found[rs.CLUBS.index("DAL")]


def test_nothing_is_said_without_a_whole_schedule_and_every_earlier_result() -> None:
    assert rs.settled_clubs([], 2024) is None
    assert rs.settled_clubs(rows(2024)[:100], 2024) is None
    assert rs.settled_clubs(rows(2024, unplayed_from=17), 2024) is None
    assert rs.settled_clubs(rows(2024), 2020) is None
    unknown = rows(2024)
    unknown[0]["home_team"] = ""
    assert rs.settled_clubs(unknown, 2024) is None


def test_a_settled_club_gets_a_line_only_when_one_of_its_players_is_shown() -> None:
    assert rs.settled_notes({"SF"}, {"SF", "DAL", None}) == [
        "The 49ers' seed is settled: their starters may sit."
    ]
    assert rs.settled_notes({"SF"}, {"DAL"}) == []


class Later:
    """Background work held until the test runs it."""

    def __init__(self) -> None:
        self.held: list[Callable[[], None]] = []

    def __call__(self, work: Callable[[], None]) -> None:
        self.held.append(work)


def test_the_answer_is_made_off_the_request_and_kept_for_the_day() -> None:
    later, made, day = Later(), [], [date(2027, 1, 5)]

    def compute(_: object, season: int) -> frozenset[str]:
        made.append(season)
        return frozenset({"SF"})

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


def test_a_failure_says_nothing() -> None:
    def broken(_: object, season: int) -> frozenset[str]:
        raise ValueError("bad file")

    later = Later()
    watch = rs.RestWatch(compute=broken, start=later)
    assert watch.latest(2024, []) is None
    later.held.pop()()
    assert watch.latest(2024, []) is None
    assert not later.held  # not retried until something changes
