"""The power-ranking backtest's helpers on a small made-up season."""

from __future__ import annotations

import pytest

from ontheclock.inseason.seasons import LeagueKindCode, LeagueSeason, TeamWeek, Week
from ontheclock.powerrank.backtest import (
    SeasonScore,
    bootstrap,
    last_regular_week,
    real_wins,
    report,
    run,
    score_season,
    spearman,
)


def _season(playoff_start: float | None = 8) -> LeagueSeason:
    weeks = []
    for w in range(1, 9):
        # Team strength 4 > 3 > 2 > 1; matchups 4v1, 3v2 every week.
        pts = {1: 80.0, 2: 90.0, 3: 100.0, 4: 110.0}
        teams = tuple(
            TeamWeek(roster_id=t, matchup_id=1 if t in (1, 4) else 2, points=pts[t] + (w % 2))
            for t in pts
        )
        weeks.append(Week(week=w, teams=teams))
    settings = {} if playoff_start is None else {"playoff_week_start": playoff_start}
    return LeagueSeason(
        league_hash="x", season="2025", kind=LeagueKindCode.REDRAFT, teams=4,
        roster_positions=("RB",), scoring={}, settings=settings, rosters=(), weeks=tuple(weeks),
    )  # fmt: skip


def test_real_wins_use_the_matchups() -> None:
    wins = real_wins(_season(), 1, 3)
    assert wins == {4: 3.0, 3: 3.0, 1: 0.0, 2: 0.0}


def test_the_last_regular_week_comes_from_the_settings_or_a_default() -> None:
    assert last_regular_week(_season(8)) == 7
    assert last_regular_week(_season(None)) == 14


def test_spearman() -> None:
    assert spearman({1: 1, 2: 2, 3: 3}, {1: 10, 2: 20, 3: 30}) == pytest.approx(1.0)
    assert spearman({1: 1, 2: 2, 3: 3}, {1: 3, 2: 2, 3: 1}) == pytest.approx(-1.0)
    assert spearman({1: 1, 2: 1, 3: 1}, {1: 1, 2: 2, 3: 3}) is None  # no spread
    assert spearman({1: 1, 2: 2}, {1: 1, 2: 2}) is None  # too few teams


def test_a_season_where_the_strong_team_keeps_winning_scores_high() -> None:
    score = score_season(_season())
    assert score is not None
    assert score.rank > 0.5
    assert score.weeks >= 1


def test_a_season_too_short_to_test_gives_nothing() -> None:
    assert score_season(_season(4)) is None
    assert run([_season(4)]) == []


def test_report_and_bootstrap() -> None:
    scores = [SeasonScore(0.2, 0.3, 0.3 + i / 100, 5) for i in range(10)]
    text = report(scores)
    assert "10 seasons" in text
    assert "rank minus record" in text
    low, high = bootstrap([0.1] * 5)
    assert low == high == pytest.approx(0.1)
