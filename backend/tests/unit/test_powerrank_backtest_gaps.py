"""The power-ranking backtest pinned down exactly: which weeks it scores, which weeks
feed the past and the future, how ties and byes count, and what the CLI prints."""

from __future__ import annotations

import random
import statistics
from pathlib import Path

import pytest

from ontheclock.inseason.seasons import (
    LeagueKindCode,
    LeagueSeason,
    TeamWeek,
    Week,
    write_seasons,
)
from ontheclock.powerrank.backtest import (
    SeasonScore,
    _ranks,
    bootstrap,
    main,
    real_wins,
    report,
    score_season,
    spearman,
    weekly_points,
)
from ontheclock.powerrank.rank import rank_through

Row = tuple[int, int | None, float | None]
"""roster id, matchup id, points."""


def _league(weeks: dict[int, list[Row]], playoff_start: float | None = None) -> LeagueSeason:
    settings = {} if playoff_start is None else {"playoff_week_start": playoff_start}
    teams = len({r for rows in weeks.values() for r, _, _ in rows})
    return LeagueSeason(
        league_hash="x", season="2025", kind=LeagueKindCode.REDRAFT, teams=max(teams, 2),
        roster_positions=("RB",), scoring={}, settings=settings, rosters=(),
        weeks=tuple(
            Week(week=w, teams=tuple(TeamWeek(roster_id=r, matchup_id=m, points=p)
                                     for r, m, p in rows))
            for w, rows in sorted(weeks.items())
        ),
    )  # fmt: skip


def _random_league(seed: int, teams: int = 8, last: int = 12) -> LeagueSeason:
    """Random scores; each week a fresh random pairing (so records and points disagree)."""
    rng = random.Random(seed)  # noqa: S311 - made-up scores, not a secret
    strength = {t: rng.uniform(80, 120) for t in range(1, teams + 1)}
    weeks: dict[int, list[Row]] = {}
    for w in range(1, last + 1):
        order = list(strength)
        rng.shuffle(order)
        matchup = {t: i // 2 + 1 for i, t in enumerate(order)}
        weeks[w] = [(t, matchup[t], round(strength[t] + rng.gauss(0, 20), 2)) for t in strength]
    return _league(weeks, playoff_start=last + 1)


def _expected(season: LeagueSeason, last: int, half_life: float = 6.0) -> SeasonScore | None:
    """The backtest as its docstring describes it, written out longhand."""
    weekly = {
        w.week: {t.roster_id: t.points for t in w.teams if t.points is not None}
        for w in season.weeks
    }
    got: dict[str, list[float]] = {"record": [], "points": [], "rank": []}
    for n in range(2, last - 3 + 1):  # at least three weeks left after N
        future = real_wins(season, n + 1, last)
        ranking = rank_through(weekly, n, half_life)
        if ranking is None or len(future) < 3:
            continue
        past = real_wins(season, 1, n)
        total = {t: sum(weekly[w].get(t, 0.0) for w in range(1, n + 1)) for t in past}
        record = {t: past[t] * 1e6 + total[t] for t in past}
        rank = {t.team: -float(t.rank) for t in ranking.teams}
        trio = (spearman(record, future), spearman(total, future), spearman(rank, future))
        if any(v is None for v in trio):
            continue
        for name, value in zip(got, trio, strict=True):
            assert value is not None
            got[name].append(value)
    if not got["rank"]:
        return None
    return SeasonScore(
        statistics.fmean(got["record"]),
        statistics.fmean(got["points"]),
        statistics.fmean(got["rank"]),
        len(got["rank"]),
    )


# ---------------------------------------------------------------- helpers


def test_weekly_points_keep_weeks_through_upto_and_drop_missing_points() -> None:
    season = _league(
        {
            1: [(1, 1, 10.0), (2, 1, None)],
            2: [(1, 1, 20.0), (2, 1, 30.0)],
            3: [(1, 1, 40.0), (2, 1, 50.0)],
        }
    )
    assert weekly_points(season, 2) == {1: {1: 10.0}, 2: {1: 20.0, 2: 30.0}}
    assert sorted(weekly_points(season, 3)) == [1, 2, 3]


def test_real_wins_count_a_tie_as_half_and_include_both_end_weeks() -> None:
    season = _league(
        {
            1: [(1, 1, 100.0), (2, 1, 100.0)],
            2: [(1, 1, 90.0), (2, 1, 80.0)],
            3: [(1, 1, 70.0), (2, 1, 75.0)],
        }
    )
    assert real_wins(season, 1, 1) == {1: 0.5, 2: 0.5}
    assert real_wins(season, 2, 2) == {1: 1.0, 2: 0.0}
    assert real_wins(season, 3, 3) == {1: 0.0, 2: 1.0}
    assert real_wins(season, 1, 3) == {1: 1.5, 2: 1.5}
    assert real_wins(season, 4, 9) == {}


def test_real_wins_skip_byes_unscored_teams_and_odd_sized_games() -> None:
    season = _league(
        {
            1: [
                # two teams with no matchup are not a game between them
                (1, None, 100.0),
                (2, None, 90.0),
                # a matchup whose other side has no score is not a game
                (3, 5, 120.0),
                (4, 5, None),
                # three teams on one matchup id is not a head-to-head game
                (5, 6, 10.0),
                (6, 6, 20.0),
                (7, 6, 30.0),
                # a real game
                (8, 7, 50.0),
                (9, 7, 60.0),
            ]
        }
    )
    assert real_wins(season, 1, 1) == {8: 0.0, 9: 1.0}


def test_ranks_average_tied_places() -> None:
    assert _ranks({1: 5.0, 2: 5.0, 3: 1.0}) == {1: 1.5, 2: 1.5, 3: 3.0}
    assert _ranks({1: 1.0, 2: 3.0, 3: 3.0, 4: 3.0, 5: 0.0}) == {
        2: 2.0, 3: 2.0, 4: 2.0, 1: 4.0, 5: 5.0,
    }  # fmt: skip
    assert _ranks({7: 2.0}) == {7: 1.0}
    assert _ranks({}) == {}


def test_spearman_with_ties_and_a_partial_overlap() -> None:
    # Only keys in both count: here 1..3 (perfectly opposite).
    assert spearman({1: 1, 2: 2, 3: 3, 4: 99}, {1: 3, 2: 2, 3: 1, 5: 0}) == pytest.approx(-1.0)
    # Ranks of a = (2.5, 2.5, 1), b = (3, 2, 1): r = sqrt(3)/2.
    assert spearman({1: 1, 2: 1, 3: 2}, {1: 1, 2: 2, 3: 3}) == pytest.approx(3**0.5 / 2)


# ---------------------------------------------------------------- score_season


def test_score_season_uses_weeks_two_through_three_before_the_end() -> None:
    for seed in range(4):
        season = _random_league(seed)
        got = score_season(season)
        assert got is not None
        # last regular week 12: N runs 2..9 (three weeks always left).
        assert got.weeks == 8
        expected = _expected(season, 12)
        assert expected is not None
        assert got.record == pytest.approx(expected.record)
        assert got.points == pytest.approx(expected.points)
        assert got.rank == pytest.approx(expected.rank)


def test_score_season_with_another_half_life_matches_the_longhand() -> None:
    season = _random_league(11)
    got = score_season(season, half_life=1.5)
    expected = _expected(season, 12, half_life=1.5)
    assert got is not None
    assert expected is not None
    assert got == SeasonScore(
        pytest.approx(expected.record),  # type: ignore[arg-type]
        pytest.approx(expected.points),  # type: ignore[arg-type]
        pytest.approx(expected.rank),  # type: ignore[arg-type]
        expected.weeks,
    )


def test_score_season_stops_where_the_regular_season_ends() -> None:
    season = _random_league(3, last=14)
    # Playoffs from week 10: the last regular week is 9, so only N = 2..6 count and
    # weeks 10..14 never feed the future wins.
    shorter = _league(
        {w.week: [(t.roster_id, t.matchup_id, t.points) for t in w.teams] for w in season.weeks},
        playoff_start=10,
    )
    got = score_season(shorter)
    expected = _expected(shorter, 9)
    assert got is not None
    assert expected is not None
    assert got.weeks == 5
    assert got.rank == pytest.approx(expected.rank)
    assert got.record == pytest.approx(expected.record)


def test_score_season_skips_weeks_before_any_game_was_played() -> None:
    season = _random_league(5)
    rows = {w.week: [(t.roster_id, t.matchup_id, t.points) for t in w.teams] for w in season.weeks}
    # Weeks 1 and 2 come back as zeros (not played yet): no ranking at N = 2.
    for w in (1, 2):
        rows[w] = [(r, m, 0.0) for r, m, _ in rows[w]]
    unplayed = _league(rows, playoff_start=13)
    got = score_season(unplayed)
    assert got is not None
    assert got.weeks == 7  # N = 3..9


def test_a_future_of_exactly_three_teams_still_counts() -> None:
    # Teams 1..4 play weeks 1..2; weeks 3..5 only teams 1..3 play (4 is idle).
    rows: dict[int, list[Row]] = {
        1: [(1, 1, 130.0), (2, 1, 100.0), (3, 2, 90.0), (4, 2, 80.0)],
        2: [(1, 1, 120.0), (3, 1, 95.0), (2, 2, 110.0), (4, 2, 70.0)],
        3: [(1, 1, 125.0), (2, 1, 105.0), (3, None, 85.0), (4, None, 75.0)],
        4: [(1, 1, 128.0), (3, 1, 92.0), (2, None, 101.0), (4, None, 72.0)],
        5: [(2, 1, 108.0), (3, 1, 94.0), (1, None, 122.0), (4, None, 71.0)],
    }
    season = _league(rows, playoff_start=6)
    got = score_season(season)
    # N = 2 only (5 - 3 = 2); the future wins cover teams 1, 2 and 3.
    assert real_wins(season, 3, 5) == {1: 2.0, 2: 1.0, 3: 0.0}
    assert got is not None
    assert got.weeks == 1
    assert got.rank == pytest.approx(1.0)


def test_a_future_of_two_teams_is_skipped() -> None:
    rows: dict[int, list[Row]] = {
        1: [(1, 1, 130.0), (2, 1, 100.0), (3, 2, 90.0), (4, 2, 80.0)],
        2: [(1, 1, 120.0), (3, 1, 95.0), (2, 2, 110.0), (4, 2, 70.0)],
        3: [(1, 1, 125.0), (2, 1, 105.0)],
        4: [(1, 1, 128.0), (2, 1, 101.0)],
        5: [(1, 1, 122.0), (2, 1, 108.0)],
    }
    assert score_season(_league(rows, playoff_start=6)) is None


# ---------------------------------------------------------------- bootstrap and report


def test_bootstrap_drops_the_same_share_from_each_end() -> None:
    values = [2.0**i for i in range(8)]  # every draw's mean is distinct at the ends
    rng = random.Random(7)  # noqa: S311 - replays the bootstrap
    means = sorted(statistics.fmean(rng.choices(values, k=8)) for _ in range(40))
    # 2.5% of 40 draws is 1 from each end.
    assert bootstrap(values, seed=7, draws=40) == (means[1], means[38])
    lo, hi = bootstrap(values)
    assert lo < statistics.fmean(values) < hi


def test_report_prints_each_mean_and_each_difference() -> None:
    scores = [SeasonScore(0.1, 0.2, 0.4, 3), SeasonScore(0.3, 0.2, 0.6, 4)]
    lines = report(scores).splitlines()
    assert lines[0] == "2 seasons"
    assert lines[1] == "  record  mean Spearman with rest-of-season wins: 0.2000"
    assert lines[2] == "  points  mean Spearman with rest-of-season wins: 0.2000"
    assert lines[3] == "  rank    mean Spearman with rest-of-season wins: 0.5000"
    assert lines[4].startswith("  rank minus record: +0.3000 [")
    assert lines[5].startswith("  rank minus points: +0.3000 [")
    assert len(lines) == 6


# ---------------------------------------------------------------- CLI


def test_main_without_a_path_prints_usage_and_fails(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 2
    assert "usage" in capsys.readouterr().out


def test_main_reports_the_default_half_life(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_seasons(tmp_path, [_random_league(1), _random_league(2)])
    assert main([str(path)]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0] == "half_life=6.0"
    assert "2 seasons" in out
    assert out.count("half_life=") == 1


def test_main_reports_each_half_life_given(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_seasons(tmp_path, [_random_league(1), _random_league(2)])
    assert main([str(path), "2", "9.5"]) == 0
    out = capsys.readouterr().out
    assert "half_life=2.0" in out
    assert "half_life=9.5" in out
    assert "half_life=6.0" not in out
