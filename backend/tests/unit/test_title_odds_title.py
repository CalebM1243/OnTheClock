"""The title report on made-up points: rounds of two weeks, the week in play (issue #949)."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pytest

from ontheclock.backtest.season import SeasonFormat
from ontheclock.playoffodds.bracket import SPREAD_SHARE, Field, Game
from ontheclock.playoffodds.title import (
    bracket_report,
    points_forecast,
    seed_order,
)
from ontheclock.playoffodds.weekly import SeasonGames

NOW = datetime(2026, 12, 23, tzinfo=UTC)
IDS = [1, 2, 3, 4]


def games(round_weeks: tuple[int, ...] = (1, 2), reseed: bool = False) -> SeasonGames:
    """Four teams, three regular weeks, a one-week semifinal and a two-week final; team 4
    scores most, then 3, 2, 1. Every cell of the playoff weeks holds its team's usual score."""
    fmt = SeasonFormat(regular_weeks=3, playoff_teams=4, round_weeks=round_weeks, reseed=reseed)
    base = np.array([90.0, 100.0, 110.0, 120.0])
    points = np.tile(base[:, None], (1, fmt.weeks))
    opponent = np.array([[1, 0, 3, 2], [2, 3, 0, 1], [3, 2, 1, 0]], dtype=np.int64)
    return SeasonGames(points, opponent, fmt)


def test_the_seeds_follow_wins_then_points() -> None:
    assert seed_order(games(), IDS) == [4, 3, 2, 1]


def test_the_expected_points_of_a_round_not_started_have_a_variance_per_week() -> None:
    g = games()
    field = Field((Game(4, 1), Game(3, 2)), 0, 2, {4: 0, 3: 1, 2: 2, 1: 3}, week_counts=(1, 2))
    forecast = points_forecast(g, IDS, field, done=3)
    mean, var = forecast(4, 0)
    sigma2 = (SPREAD_SHARE * 105.0) ** 2
    assert var == pytest.approx(sigma2)
    assert 100.0 < mean < 120.0  # the team's average, pulled toward the league's
    two_mean, two_var = forecast(4, 1)
    assert two_var == pytest.approx(2 * sigma2)
    assert two_mean == pytest.approx(2 * mean)


def test_a_week_already_played_in_a_two_week_round_counts_its_points_and_no_variance() -> None:
    g = games()
    g.points[4 - 1, 4] = 150.0  # team 4's first final week (column 4) scored 150
    field = Field((Game(4, 3),), 1, 2, {4: 0, 3: 1}, week_counts=(1, 2))
    forecast = points_forecast(g, IDS, field, done=5)  # weeks 1-5 played
    mean, var = forecast(4, 1)
    assert var == pytest.approx((SPREAD_SHARE * 105.0) ** 2)  # one week still to play
    assert mean > 150.0  # 150 banked plus the average of the last week
    assert mean < 150.0 + 125.0


def test_the_report_in_a_two_week_final_names_the_week_to_play_and_says_so() -> None:
    g = games()
    # semifinal (column 3) played: 4 and 3 won; final week 1 (column 4) played
    report = bracket_report(g, IDS, 5, start=1, now=NOW)
    assert report.round == "final"
    assert report.two_week is True
    assert report.week == 6  # start 1 + column 5, the last final week
    teams = {t.team: t for t in report.teams}
    assert teams[4].state == "in"
    assert teams[3].state == "in"
    assert teams[1].state == "out"
    assert teams[1].out_round == "semifinals"
    assert teams[4].title + teams[3].title == pytest.approx(1.0)
    assert teams[4].title > 0.5
    assert report.caveats == ("rebuilt from the seeds",)


def test_a_finished_two_week_final_names_the_champion() -> None:
    g = games()
    g.points[2, 4] = 200.0  # team 3 wins the final by a mile
    report = bracket_report(g, IDS, 6, start=1, now=NOW)
    assert report.round == "done"
    assert report.week is None
    assert report.final_week is None  # it had two
    teams = {t.team: t for t in report.teams}
    assert teams[3].state == "champion"
    assert teams[3].title == 1.0
    assert teams[4].out_round == "final"


def test_a_better_projection_function_can_replace_the_points_one() -> None:
    g = games()

    def forecast_of(_field: Field):  # type: ignore[no-untyped-def]
        return lambda team, _r: (200.0 if team == 1 else 100.0, 1.0)

    report = bracket_report(g, IDS, 3, start=1, now=NOW, forecast_of=forecast_of, basis="lineup")
    assert report.basis == "lineup"
    teams = {t.team: t for t in report.teams}
    assert teams[1].win_this == pytest.approx(1.0)
    assert teams[1].projected == 200.0


def _undecided_semis() -> list[dict[str, object]]:
    return [
        {"r": 1, "m": 1, "t1": 4, "t2": 1, "w": None, "l": None},
        {"r": 1, "m": 2, "t1": 3, "t2": 2, "w": None, "l": None},
        {"r": 2, "m": 3, "t1": None, "t2": None, "t1_from": {"w": 1}, "t2_from": {"w": 2},
         "w": None, "l": None, "p": 1},
    ]  # fmt: skip


def test_two_finished_rounds_sleeper_has_not_decided_are_both_settled() -> None:
    from ontheclock.playoffodds.title import parse_bracket

    g = games()
    parsed, rebuilt = parse_bracket(g, IDS, 6, raw=_undecided_semis(), reseed=False)
    assert rebuilt is False
    assert parsed.field is None
    assert parsed.champion == 4  # the best team of this league wins every round


def test_a_two_week_round_is_settled_only_once_both_weeks_are_played() -> None:
    from ontheclock.playoffodds.title import parse_bracket

    g = games()
    parsed, _ = parse_bracket(g, IDS, 5, raw=_undecided_semis(), reseed=False)
    assert parsed.field is not None  # the semifinal is over; the final's first week is not
    assert parsed.field.round_index == 1
    assert parsed.champion is None
    assert set(parsed.out) == {1, 2}
