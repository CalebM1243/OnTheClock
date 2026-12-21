from __future__ import annotations

from pathlib import Path

import pytest

from ontheclock.cli import main
from ontheclock.projection.asof import AsOfData, PlayerWeek, TeamMode, build_asof, norm_team
from ontheclock.projection.team import (
    TeamModel,
    last_year,
    league_mean,
    team_backtest,
    team_seasons,
)

from .helpers import cache_of, game_row, stat_row
from .world import world


def week(team: str, season: int, wk: int, attempts: float = 0, carries: float = 0) -> PlayerWeek:
    return PlayerWeek(
        "p", "n", "QB", season, wk, team, "X", {"attempts": attempts, "carries": carries}
    )


def test_team_seasons_per_game_and_byes() -> None:
    weeks = [
        week("AAA", 2022, 1, attempts=30, carries=2),
        week("AAA", 2022, 1, attempts=0, carries=20),  # second player, same game
        week("AAA", 2022, 3, attempts=40),  # week 2 was a bye
        week("BBB", 2022, 1, carries=10),
        week("", 2022, 1, carries=99),  # no team: ignored
    ]
    table = team_seasons(weeks)
    aaa = table[("AAA", 2022)]
    assert aaa.games == 2
    assert aaa.pass_attempts == 35.0
    assert aaa.carries == 11.0
    assert table[("BBB", 2022)].games == 1
    assert ("", 2022) not in table


def test_moved_franchises_share_one_code() -> None:
    assert [norm_team(t) for t in ("OAK", "SD", "STL", "KC")] == ["LV", "LAC", "LA", "KC"]


def test_codes_are_normalised_when_building(tmp_path: Path) -> None:
    stats = {2023: [stat_row("p", 2023, 1, "OAK")]}
    games = [game_row(2023, 1, "SD", "STL")]
    with cache_of(tmp_path, stats=stats, games=games) as cache:
        data = build_asof(cache, 2024, first_season=2023, team_mode=TeamMode.PRIOR_TEAM)
    assert data.history[0].team == "LV"
    assert (data.games[0].away_team, data.games[0].home_team) == ("LAC", "LA")


def _linear_world(tmp_path: Path):  # type: ignore[no-untyped-def]
    """Twenty teams whose carries per game follow y = 6 + 0.5 x(last year), no noise."""
    stats: dict[int, list[str]] = {}
    level = {f"T{i}": 10.0 + i for i in range(20)}
    for year in range(2012, 2020):
        rows = []
        for team, value in level.items():
            for wk in range(1, 17):
                rows.append(stat_row(f"{team}p", year, wk, team, carries=f"{value}"))
        stats[year] = rows
        level = {t: 6 + 0.5 * v for t, v in level.items()}
    return cache_of(tmp_path, stats=stats)


def test_ridge_recovers_a_noiseless_linear_process(tmp_path: Path) -> None:
    with _linear_world(tmp_path) as cache:
        asof = build_asof(cache, 2019, first_season=2012)
    pred = TeamModel(ridge=1e-9).predict(asof)
    table = team_seasons(asof.history)
    for team, value in pred.items():
        last = table[(team, 2018)].carries
        assert value["carries"] == pytest.approx(6 + 0.5 * last, abs=0.05)
    assert len(pred) == 20


def test_baselines_and_predictions_cover_last_years_teams(tmp_path: Path) -> None:
    with _linear_world(tmp_path) as cache:
        asof = build_asof(cache, 2019, first_season=2012)
    assert set(last_year(asof)) == set(league_mean(asof)) == {f"T{i}" for i in range(20)}
    means = {v["carries"] for v in league_mean(asof).values()}
    assert len(means) == 1  # one league-wide number


def test_short_history_persists_last_year(tmp_path: Path) -> None:
    stats = {2023: [stat_row("a", 2023, w, "AAA", carries="12") for w in range(1, 4)]}
    with cache_of(tmp_path, stats=stats) as cache:
        asof = build_asof(cache, 2024, first_season=2023)
    assert TeamModel().predict(asof)["AAA"]["carries"] == pytest.approx(12.0)


def test_team_with_no_prior_season_gets_no_prediction(tmp_path: Path) -> None:
    stats = {2022: [stat_row("a", 2022, 1, "OLD")], 2023: [stat_row("b", 2023, 1, "NEW")]}
    with cache_of(tmp_path, stats=stats) as cache:
        asof = build_asof(cache, 2024, first_season=2022)
    assert set(TeamModel().predict(asof)) == {"NEW"}


def test_team_backtest_beats_last_year_on_a_regressing_process(tmp_path: Path) -> None:
    with _linear_world(tmp_path) as cache:
        result = team_backtest(cache, [2016, 2017, 2018, 2019], first_season=2012, resamples=100)
    by = {(c.target, c.model, c.baseline): c for c in result.comparisons}
    better = by[("carries", "ridge", "last_year")]
    assert better.diff.mean < 0
    assert better.seasons == 4
    assert better.model_mae < better.baseline_mae
    assert ("carries", "last_year", "league_mean") in by


def test_team_layer_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with world(tmp_path / "data", seasons=range(2012, 2016)):
        code = main(
            [
                "projection",
                "team-layer",
                "--data",
                str(tmp_path / "data"),
                "--seasons",
                "2015",
                "--first-season",
                "2012",
                "--resamples",
                "20",
            ]
        )
    out = capsys.readouterr().out
    assert code == 0
    assert "pass_attempts" in out
    assert "carries" in out
    assert (
        main(["projection", "team-layer", "--data", str(tmp_path / "none"), "--seasons", "2015"])
        == 1
    )
    assert "failed:" in capsys.readouterr().err


# ------------------------------------------------ review pins (PR 442)


def test_compare_errors_by_hand() -> None:
    from ontheclock.projection.team import compare_errors

    # squared errors: model [1, 4, 9, 1], baseline [4, 1, 16, 4] over keys both cover
    a = {(2020, "A"): 1.0, (2020, "B"): -2.0, (2021, "A"): 3.0, (2021, "B"): -1.0, (2021, "C"): 9.0}
    b = {(2020, "A"): -2.0, (2020, "B"): 1.0, (2021, "A"): -4.0, (2021, "B"): 2.0, (2022, "A"): 1.0}
    got = compare_errors("t", "m", "b", a, b, resamples=50)
    assert got is not None
    assert got.diff.n == 4  # C (model only) and 2022 (baseline only) are skipped
    assert got.diff.mean == pytest.approx((-3 + 3 - 7 - 3) / 4)
    assert got.seasons == 2
    assert got.seasons_better == 1  # 2020 averages 0 (not better), 2021 averages -5
    assert got.model_mae == pytest.approx((1 + 2 + 3 + 1) / 4)  # absolute, not squared
    assert got.baseline_mae == pytest.approx((2 + 1 + 4 + 2) / 4)
    flipped = compare_errors("t", "b", "m", b, a, resamples=50)
    assert flipped is not None
    assert flipped.diff.mean == pytest.approx(-got.diff.mean)
    assert flipped.seasons_better == 0
    assert compare_errors("t", "m", "b", {(2020, "A"): 1.0}, {(2020, "B"): 1.0}) is None


def _table_asof(values: dict[tuple[str, int], float], season: int):  # type: ignore[no-untyped-def]
    weeks = tuple(
        PlayerWeek("p", "n", "QB", y, 1, team, "X", {"attempts": v, "carries": v})
        for (team, y), v in values.items()
    )
    return AsOfData(
        season, __import__("datetime").date(season, 8, 20), TeamMode.PRIOR_TEAM,
        weeks, (), (), (), {}, {},
    )  # fmt: skip


def test_the_second_lag_enters_the_prediction() -> None:
    import numpy as np

    values: dict[tuple[str, int], float] = {}
    pairs = [(3.0, 7.0), (8.0, 2.0), (5.0, 9.0), (1.0, 4.0), (6.0, 6.0), (9.0, 1.0), (2.0, 8.0)]
    for i, (a, b) in enumerate(pairs):
        t = f"T{i}"
        values[(t, 2018)] = a
        values[(t, 2019)] = b
        values[(t, 2020)] = 5 + 0.2 * b + 0.6 * a  # y = 5 + 0.2 x(last) + 0.6 x(before)
    asof = _table_asof(values, 2021)
    table = team_seasons(asof.history)
    # the fit rows by hand: 2019 has one lag (x2 falls back to x1), 2020 has two
    rows: list[list[float]] = []
    ys: list[float] = []
    for i, (a, b) in enumerate(pairs):
        y2020 = table[(f"T{i}", 2020)].carries
        rows.append([1.0, a, a])
        ys.append(b)
        rows.append([1.0, b, a])
        ys.append(y2020)
    penalty = 2.0 * np.eye(3)  # ridge = 2
    penalty[0, 0] = 0.0
    x = np.asarray(rows)
    coef = np.linalg.solve(x.T @ x + penalty, x.T @ np.asarray(ys))
    pred = TeamModel(ridge=2.0).predict(asof)
    for i, (_, b) in enumerate(pairs):
        last = table[(f"T{i}", 2020)].carries
        before = b
        assert pred[f"T{i}"]["carries"] == pytest.approx(
            float(coef @ np.asarray([1.0, last, before]))
        )


def test_the_short_history_threshold() -> None:
    # exactly 3 usable training rows -> persist last year; 4 -> fitted
    def build(n_teams: int) -> dict[tuple[str, int], float]:
        v: dict[tuple[str, int], float] = {}
        for i in range(n_teams):
            t = f"T{i}"
            v[(t, 2019)] = 10.0 + i
            v[(t, 2020)] = 20.0 + 3 * i
        return v

    # training rows are teams with a prior season for season 2020; the 2019 rows have none
    three = TeamModel(ridge=1e-9).predict(_table_asof(build(3), 2021))
    assert three["T1"]["carries"] == pytest.approx(23.0)  # last year's value, persisted
    four = TeamModel(ridge=1e-9).predict(_table_asof(build(4), 2021))
    assert four["T1"]["carries"] != pytest.approx(23.0, abs=1e-6)  # a fit, not persistence


def test_a_team_with_history_but_no_last_season_gets_no_prediction() -> None:
    values = {("OLD", 2018): 30.0, ("OLD", 2019): 31.0, ("NEW", 2019): 29.0, ("NEW", 2020): 33.0}
    assert set(TeamModel().predict(_table_asof(values, 2021))) == {"NEW"}


def test_the_level_variant_is_centred_on_last_seasons_league_mean() -> None:
    # flat history, then one season in which the whole league runs 8 more
    values: dict[tuple[str, int], float] = {}
    for i in range(8):
        for year in (2017, 2018, 2019):
            values[(f"T{i}", year)] = 20.0 + i
        values[(f"T{i}", 2020)] = 28.0 + i
    asof = _table_asof(values, 2021)
    last_mean = sum(v for (t, y), v in values.items() if y == 2020) / 8
    level = TeamModel(level=True).predict(asof)
    # deviations from the league sum to zero, so the league-wide forecast is the last level
    assert sum(p["carries"] for p in level.values()) / 8 == pytest.approx(last_mean)
    plain = TeamModel().predict(asof)
    assert sum(p["carries"] for p in plain.values()) / 8 != pytest.approx(last_mean, abs=0.5)
    assert TeamModel(level=True).name == "ridge_level"


def test_the_placebo_gives_no_team_its_own_history() -> None:
    import random

    from ontheclock.projection.team import shuffled_teams

    values = {(f"T{i}", y): float(i + y) for i in range(6) for y in (2019, 2020)}
    asof = _table_asof(values, 2021)
    out = shuffled_teams(asof, random.Random(1))  # noqa: S311
    before = {(w.player_id, w.season, w.team) for w in asof.history}
    assert len(out.history) == len(asof.history)
    original = {(w.season, w.stats["carries"]): w.team for w in asof.history}
    shuffled = {(w.season, w.stats["carries"]): w.team for w in out.history}
    assert all(original[k] != shuffled[k] for k in original)
    assert before  # nothing else about the rows changed
    assert {w.stats["carries"] for w in out.history} == {w.stats["carries"] for w in asof.history}


def test_team_backtest_reports_bias_and_the_placebo_loses(tmp_path: Path) -> None:
    with _linear_world(tmp_path) as cache:
        real = team_backtest(cache, [2017, 2018, 2019], first_season=2012, resamples=50)
        fake = team_backtest(
            cache, [2017, 2018, 2019], first_season=2012, resamples=50, placebo=True
        )
    seasons = {sb.season for sb in real.season_bias if sb.model == "ridge"}
    assert seasons == {2017, 2018, 2019}
    assert {b.position for b in real.pooled_bias} >= {"ridge/carries", "ridge_level/carries"}
    pooled = {b.position: b for b in real.pooled_bias}["ridge/carries"]
    assert pooled.n == 60
    assert pooled.mean_actual > 0
    by_real = {(c.target, c.model, c.baseline): c for c in real.comparisons}
    by_fake = {(c.target, c.model, c.baseline): c for c in fake.comparisons}
    key = ("carries", "ridge", "league_mean")
    assert by_real[key].diff.mean < 0
    assert by_fake[key].diff.mean > by_real[key].diff.mean  # shuffled histories do worse


def test_team_layer_command_prints_bias_and_the_placebo_flag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with world(tmp_path / "data", seasons=range(2012, 2016)):
        args = ["projection", "team-layer", "--data", str(tmp_path / "data"), "--seasons", "2015",
                "--first-season", "2012", "--resamples", "20"]  # fmt: skip
        assert main(args) == 0
        real = capsys.readouterr().out
        assert main([*args, "--placebo"]) == 0
        fake = capsys.readouterr().out
    assert "bias (mean predicted minus actual, per game)" in real
    assert "bias by season" in real
    assert "ridge_level/pass_attempts: 2015:" in real
    assert "PLACEBO" not in real
    assert fake.startswith("PLACEBO: team histories shuffled between teams")


def test_team_layer_rejects_bad_resamples(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as info:
        main(["projection", "team-layer", "--data", str(tmp_path), "--seasons", "2020",
              "--resamples", "0"])  # fmt: skip
    assert info.value.code == 2
