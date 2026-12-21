from __future__ import annotations

from pathlib import Path

import pytest

from ontheclock.cli import main
from ontheclock.projection.asof import PlayerWeek, TeamMode, build_asof, norm_team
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
        rows = team_backtest(cache, [2016, 2017, 2018, 2019], first_season=2012, resamples=100)
    by = {(c.target, c.model, c.baseline): c for c in rows}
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
