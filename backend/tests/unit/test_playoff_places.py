"""Where each team may finish (issue #2306): counted from the same simulated seasons as the
playoff and title odds, which don't change."""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pytest

from ontheclock.backtest.season import SeasonFormat
from ontheclock.playoffodds.weekly import SeasonGames, odds_after

TEAMS = 8


def _games(
    divisions: tuple[int, ...] = (), *, median: bool = False, bad: bool = False
) -> SeasonGames:
    fmt = SeasonFormat(regular_weeks=8, playoff_teams=4, divisions=divisions, median_game=median)
    points = np.random.default_rng(1).normal(110, 18, size=(TEAMS, fmt.weeks))
    if bad:
        points[TEAMS - 1] = 0.0
    pairs = [[1, 0, 3, 2, 5, 4, 7, 6], [2, 3, 0, 1, 6, 7, 4, 5], [4, 5, 6, 7, 0, 1, 2, 3]]
    opponent = np.array([pairs[w % 3] for w in range(fmt.regular_weeks)])
    return SeasonGames(points, opponent, fmt)


DIVISIONS = (0, 0, 0, 0, 1, 1, 1, 1)

BEFORE = "b6c9b4312586ac4f98ae491203c4fe1c2f17fe46db8d26b8fffb1ac391e11011"


def test_playoff_and_title_odds_are_as_they_were() -> None:
    # The digest was made with the code from before places were counted.
    seen = [
        [(t.playoffs, t.title) for t in odds_after(_games(divisions), week, sims=60, seed=seed)]
        for divisions in ((), DIVISIONS)
        for week in (1, 4, 8)
        for seed in range(21)
    ]
    assert hashlib.sha256(json.dumps(seen).encode()).hexdigest() == BEFORE


@pytest.mark.parametrize("divisions", [(), DIVISIONS])
@pytest.mark.parametrize("median", [False, True])
def test_places_add_up(divisions: tuple[int, ...], median: bool) -> None:
    odds = odds_after(_games(divisions, median=median), 3)
    places = np.array([team.places for team in odds])
    assert places.shape == (TEAMS, TEAMS)
    near = 0.0005 * TEAMS
    assert places.sum(axis=1) == pytest.approx(np.ones(TEAMS), abs=near)
    assert places.sum(axis=0) == pytest.approx(np.ones(TEAMS), abs=near)
    assert places[:, :4].sum(axis=1) == pytest.approx([t.playoffs for t in odds], abs=near)


def test_a_team_that_cannot_leave_last_place() -> None:
    odds = odds_after(_games(bad=True), 8)
    assert odds[TEAMS - 1].places == (0.0,) * (TEAMS - 1) + (1.0,)
