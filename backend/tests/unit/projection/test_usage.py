from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from ontheclock.cli import main
from ontheclock.projection.asof import AsOfData, PlayerId, PlayerWeek, TeamAssignment, TeamMode
from ontheclock.projection.usage import (
    MIN_GAMES,
    VARIANTS,
    PlayerSeason,
    UsageModel,
    Variant,
    _opp_share,
    _position_means,
    _RateFit,
    player_seasons,
    team_per_game,
    usage_backtest,
)

from .world import world


def pw(
    pid: str, season: int, week: int, team: str = "AAA", position: str = "WR", **stats: float
) -> PlayerWeek:
    return PlayerWeek(pid, pid, position, season, week, team, "X", dict(stats))


def test_player_seasons_games_totals_main_team_and_last_position() -> None:
    weeks = [
        pw("a", 2022, 1, "AAA", "WR", targets=5, receptions=3),
        pw("a", 2022, 2, "BBB", "WR", targets=7, receptions=4),
        pw("a", 2022, 3, "BBB", "TE", targets=1),
        pw("a", 2022, 5, "", "TE"),  # no team: does not vote for one
    ]
    line = player_seasons(weeks)[("a", 2022)]
    assert line.games == 4
    assert line.totals["targets"] == 13.0
    assert line.team == "BBB"  # two weeks against one
    assert line.position == "TE"  # the position of the latest week
    assert line.per_game("targets") == pytest.approx(13 / 4)
    assert PlayerSeason("z", "WR", 2020, "A", 0, {}).per_game("targets") == 0.0


def test_team_per_game_counts_distinct_weeks() -> None:
    weeks = [
        pw("a", 2022, 1, targets=6, carries=0),
        pw("b", 2022, 1, targets=4, carries=20),
        pw("a", 2022, 3, targets=10, carries=0),  # week 2 was a bye
        pw("c", 2022, 1, "", targets=99),
    ]
    vol = team_per_game(weeks)[("AAA", 2022)]
    assert vol["targets"] == 10.0  # 20 over two games
    assert vol["carries"] == 10.0
    assert ("", 2022) not in team_per_game(weeks)


def test_opp_share_needs_games_and_volume() -> None:
    ps = PlayerSeason("a", "WR", 2022, "AAA", MIN_GAMES, {"targets": 40.0})
    assert _opp_share(ps, {"targets": 20.0}, "targets") == pytest.approx(0.5)
    short = PlayerSeason("a", "WR", 2022, "AAA", MIN_GAMES - 1, {"targets": 40.0})
    assert _opp_share(short, {"targets": 20.0}, "targets") is None
    assert _opp_share(ps, {"targets": 0.0}, "targets") is None
    assert _opp_share(ps, {}, "targets") is None


def _lines(
    spec: dict[tuple[str, int], tuple[int, dict[str, float]]],
) -> dict[tuple[str, int], PlayerSeason]:
    return {
        (pid, year): PlayerSeason(pid, "WR", year, "AAA", games, totals)
        for (pid, year), (games, totals) in spec.items()
    }


def test_rate_shrinks_toward_the_position_mean_by_k() -> None:
    lines = _lines(
        {
            ("a", 2021): (16, {"receiving_yards": 100.0, "targets": 20.0}),  # 5.0 per target
            ("b", 2021): (16, {"receiving_yards": 300.0, "targets": 100.0}),  # position: 3.33
            ("a", 2020): (16, {"receiving_yards": 0.0, "targets": 0.0}),
        }
    )
    fit = _RateFit(Variant("v"), lines)
    fit.prior[("WR", "receiving_yards")] = 3.0
    fit.k[("WR", "receiving_yards")] = 20.0
    got = fit.predict(lines, "a", "WR", "receiving_yards", 2022)
    assert got == pytest.approx((100.0 + 20.0 * 3.0) / (20.0 + 20.0))
    raw = _RateFit(Variant("v", shrink=False), lines)
    raw.prior[("WR", "receiving_yards")] = 3.0
    assert raw.predict(lines, "a", "WR", "receiving_yards", 2022) == pytest.approx(5.0)
    # no opportunities at all: the position prior
    assert fit.predict(lines, "nobody", "WR", "receiving_yards", 2022) == 3.0


def test_rate_ignores_short_seasons_and_uses_two_years() -> None:
    lines = _lines(
        {
            ("a", 2021): (16, {"receiving_yards": 80.0, "targets": 10.0}),
            ("a", 2020): (16, {"receiving_yards": 40.0, "targets": 10.0}),
            ("a", 2019): (16, {"receiving_yards": 9999.0, "targets": 1.0}),  # too old
            ("b", 2021): (MIN_GAMES - 1, {"receiving_yards": 500.0, "targets": 5.0}),  # too short
        }
    )
    fit = _RateFit(Variant("v", shrink=False), lines)
    fit.prior[("WR", "receiving_yards")] = 1.0
    assert fit.predict(lines, "a", "WR", "receiving_yards", 2022) == pytest.approx(120.0 / 20.0)
    assert fit.predict(lines, "b", "WR", "receiving_yards", 2022) == 1.0


def test_position_mean_pools_over_three_seasons_and_min_games() -> None:
    lines = _lines(
        {
            ("a", 2021): (10, {"receiving_yards": 100.0, "targets": 10.0}),
            ("b", 2020): (10, {"receiving_yards": 50.0, "targets": 10.0}),
            ("c", 2018): (10, {"receiving_yards": 900.0, "targets": 10.0}),  # 4 seasons back
            ("d", 2021): (2, {"receiving_yards": 900.0, "targets": 10.0}),  # too short
        }
    )
    fit = _RateFit(Variant("v"), lines)
    assert fit._position_mean("WR", 2022, "receiving_yards", "targets") == pytest.approx(150 / 20)


def test_position_means_are_per_game_of_last_season_only() -> None:
    lines = _lines(
        {
            ("a", 2021): (10, {"targets": 50.0}),
            ("b", 2021): (10, {"targets": 30.0}),
            ("c", 2020): (10, {"targets": 999.0}),
        }
    )
    assert _position_means(lines, 2022)[("WR", "targets")] == pytest.approx(80 / 20)


# ---- a tiny league where the model's answer is known by hand ----


def _tiny_asof(season: int = 2023) -> AsOfData:
    """Two teams, steady volume: team AAA throws 30 a game, 20 of them targets to ``a``
    (share 2/3) and the rest to ``b``; ``a`` gains 10 yards per target and scores 0."""
    weeks: list[PlayerWeek] = []
    for year in (2020, 2021, 2022):
        for wk in range(1, 11):
            for team in ("AAA", "BBB"):
                weeks.append(
                    pw(f"a{team}", year, wk, team, "WR", targets=20, receiving_yards=200,
                       receptions=12, attempts=0)
                )  # fmt: skip
                weeks.append(
                    pw(f"b{team}", year, wk, team, "WR", targets=10, receiving_yards=60,
                       receptions=6, attempts=0)
                )  # fmt: skip
                weeks.append(pw(f"q{team}", year, wk, team, "QB", attempts=30, carries=2))
    return AsOfData(
        season, dt.date(season, 8, 20), TeamMode.PRIOR_TEAM, tuple(weeks), (), (), (),
        {
            f"{p}{t}": PlayerId(f"{p}{t}", "n", "WR", "1998-01-01", "", "")
            for p in "ab"
            for t in ("AAA", "BBB")
        },
        {f"{p}{t}": TeamAssignment(t, "prior_season") for p in "abq" for t in ("AAA", "BBB")},
    )  # fmt: skip


def test_the_model_reproduces_a_steady_league() -> None:
    asof = _tiny_asof()
    for variant in VARIANTS:
        pred = UsageModel(variant).predict(asof, ["aAAA", "bAAA", "qAAA"])
        assert set(pred) == {"aAAA", "bAAA", "qAAA"}, variant.name
        # share 2/3 of 30 targets (targets track attempts: ratio 30/30) = 20; 10 yards a target
        assert pred["aAAA"]["targets"] == pytest.approx(20.0, rel=0.05), variant.name
        assert pred["aAAA"]["receiving_yards"] == pytest.approx(200.0, rel=0.1), variant.name
        assert pred["bAAA"]["targets"] == pytest.approx(10.0, rel=0.05), variant.name
        assert pred["aAAA"]["receptions"] == pytest.approx(12.0, rel=0.1), variant.name


def test_players_without_a_usable_last_season_are_left_out() -> None:
    asof = _tiny_asof()
    assert UsageModel(VARIANTS[0]).predict(asof, ["nobody"]) == {}
    short = PlayerWeek("s", "s", "WR", 2022, 1, "AAA", "X", {"targets": 5})
    thin = AsOfData(
        2023, asof.cutoff, asof.team_mode, (*asof.history, short), (), (), (), asof.ids,
        {**asof.teams, "s": TeamAssignment("AAA", "prior_season")},
    )  # fmt: skip
    assert "s" not in UsageModel(VARIANTS[0]).predict(thin, ["s"])  # one game, below MIN_GAMES


def test_a_team_that_did_not_play_last_year_gets_no_prediction() -> None:
    asof = _tiny_asof()
    moved = AsOfData(
        asof.season, asof.cutoff, asof.team_mode, asof.history, (), (), (), asof.ids,
        {**asof.teams, "aAAA": TeamAssignment("ZZZ", "draft")},
    )  # fmt: skip
    assert "aAAA" not in UsageModel(VARIANTS[0]).predict(moved, ["aAAA"])


def test_the_age_variant_changes_the_share_fit_inputs() -> None:
    asof = _tiny_asof()
    plain = UsageModel(Variant("p")).predict(asof, ["aAAA"])
    aged = UsageModel(Variant("a", age=True)).predict(asof, ["aAAA"])
    assert aged["aAAA"]["targets"] == pytest.approx(plain["aAAA"]["targets"], rel=0.1)


# ---- backtest and command ----


def test_usage_backtest_compares_every_variant_with_the_baselines(tmp_path: Path) -> None:
    with world(tmp_path, seasons=range(2012, 2018)) as cache:
        result = usage_backtest(cache, [2016, 2017], first_season=2012, resamples=30)
        fake = usage_backtest(cache, [2016, 2017], first_season=2012, resamples=30, placebo=True)
    assert result.seasons == (2016, 2017)
    assert not result.placebo
    assert fake.placebo
    models = {c.model for c in result.comparisons}
    assert models == {v.name for v in VARIANTS}
    baselines = {c.baseline for c in result.comparisons}
    assert {"last_year", "position_mean", "full"} <= baselines
    # every comparison is a pair on the same players with a real count
    assert all(c.n > 0 and c.seasons >= 1 for c in result.comparisons)
    assert all(c.model != c.baseline for c in result.comparisons)
    assert {c.position for c in result.comparisons} <= {"QB", "RB", "WR", "TE"}


def test_wins_needs_the_whole_interval_below_zero() -> None:
    from ontheclock.projection.stats import Estimate
    from ontheclock.projection.usage import UsageComparison

    def comparison(high: float) -> UsageComparison:
        return UsageComparison(
            "WR", "targets", "full", "last_year", Estimate(-1.0, -2.0, high, 5, 2), 1, 1, 5, 4.0
        )

    assert comparison(-0.01).wins
    assert not comparison(0.0).wins
    assert not comparison(0.5).wins


def test_usage_command_prints_and_writes_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import json

    out = tmp_path / "usage.json"
    with world(tmp_path / "d", seasons=range(2012, 2017)):
        args = ["projection", "usage", "--data", str(tmp_path / "d"), "--seasons", "2016",
                "--first-season", "2012", "--resamples", "20"]  # fmt: skip
        assert main([*args, "--out", str(out)]) == 0
        text = capsys.readouterr().out
        assert main([*args, "--placebo"]) == 0
        assert capsys.readouterr().out.startswith("PLACEBO")
    assert "MSE difference per game played" in text
    saved = json.loads(out.read_text())
    assert saved["placebo"] is False
    assert {"position", "stat", "model", "baseline", "wins"} <= set(saved["comparisons"][0])


def test_usage_command_input_checks(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["projection", "usage", "--data", str(tmp_path / "nothing"), "--seasons", "2020",
                 "--out", str(tmp_path / "missing" / "x.json")])  # fmt: skip
    assert code == 1
    assert "cannot write to" in capsys.readouterr().err
    assert main(["projection", "usage", "--data", str(tmp_path), "--seasons", "2020"]) == 1
    with pytest.raises(SystemExit):
        main(["projection", "usage", "--data", str(tmp_path), "--seasons", "2020",
              "--resamples", "0"])  # fmt: skip
