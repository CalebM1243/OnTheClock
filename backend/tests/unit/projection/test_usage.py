from __future__ import annotations

import datetime as dt
import math
from collections import defaultdict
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


# ------------------------------------------------ known-answer worlds (PR 443 review)

from ontheclock.projection.stats import Estimate  # noqa: E402
from ontheclock.projection.usage import (  # noqa: E402
    CANDIDATE_GAMES,
    STATS_BY_POSITION,
    STRONGEST,
    UsageComparison,
    UsageResult,
    _candidates,
    _compare,
    _Obs,
    _ShareFit,
    blend_weight,
)


def _share_world(variant: Variant) -> tuple[AsOfData, _ShareFit]:
    """Twenty teams of two WRs; the first one's share follows s' = 0.4 + 0.2 s + noise."""
    weeks: list[PlayerWeek] = []
    for team in range(20):
        x = 0.05 + 0.045 * team
        for year in range(2014, 2021):
            for wk in range(1, 11):
                weeks.append(pw(f"a{team}", year, wk, f"T{team}", targets=30 * x))
                weeks.append(pw(f"b{team}", year, wk, f"T{team}", targets=30 * (1 - x)))
            x = 0.4 + 0.2 * x + 0.12 * math.sin(team * 1.7 + year)  # fresh spread each year
    asof = AsOfData(
        2021, dt.date(2021, 8, 20), TeamMode.PRIOR_TEAM, tuple(weeks), (), (), (),
        {}, {},
    )  # fmt: skip
    seasons = player_seasons(asof.history)
    return asof, _ShareFit(variant, asof, seasons, team_per_game(asof.history)).fit(2021)


def test_the_share_ridge_recovers_a_known_persistence() -> None:
    asof, fit = _share_world(Variant("v"))
    seasons = player_seasons(asof.history)
    volume = team_per_game(asof.history)
    ridge_err = persist_err = 0.0
    for team in range(20):
        pid = f"a{team}"
        s1 = seasons[(pid, 2020)].per_game("targets") / volume[(f"T{team}", 2020)]["targets"]
        got = fit.predict(asof, seasons, volume, pid, "WR", "targets")
        assert got is not None
        ridge_err += abs(got - (0.4 + 0.2 * s1)) / 20
        persist_err += abs(s1 - (0.4 + 0.2 * s1)) / 20
    assert ridge_err < 0.05  # the known process is recovered, up to noise and shrinkage
    assert ridge_err < 0.8 * persist_err
    # without the ridge the prediction is last season's share, far off for an extreme team
    _, plain = _share_world(Variant("v", share_ridge=False))
    shares = {
        f"a{t}": seasons[(f"a{t}", 2020)].per_game("targets") / volume[(f"T{t}", 2020)]["targets"]
        for t in range(20)
    }
    extreme = max(shares, key=lambda k: abs(shares[k] - 0.5))
    assert plain.predict(asof, seasons, volume, extreme, "WR", "targets") == pytest.approx(
        shares[extreme]
    )
    assert abs(0.8 * (shares[extreme] - 0.5)) > 0.05
    ridge = fit.predict(asof, seasons, volume, extreme, "WR", "targets")
    assert ridge is not None
    assert abs(ridge - (0.4 + 0.2 * shares[extreme])) < abs(
        shares[extreme] - (0.4 + 0.2 * shares[extreme])
    )


def test_the_share_fit_needs_enough_rows_and_ignores_the_projected_season() -> None:
    asof, fit = _share_world(Variant("v"))
    assert ("WR", "targets") in fit.coef
    seasons = player_seasons(asof.history)
    volume = team_per_game(asof.history)
    few = _ShareFit(Variant("v"), asof, {k: v for k, v in seasons.items() if k[0] < "a1"}, volume)
    assert few.fit(2021).coef == {}  # too few rows to fit: last season's share is used
    early = _ShareFit(Variant("v"), asof, seasons, volume).fit(2017)
    assert early.coef[("WR", "targets")] is not None
    # rows of the projected season and later must not enter the fit
    cut = {k: v for k, v in seasons.items() if k[1] < 2017}
    a = _ShareFit(Variant("v"), asof, cut, volume).fit(2017).coef[("WR", "targets")]
    assert early.coef[("WR", "targets")] == pytest.approx(a)


def test_the_age_feature_widens_the_share_features() -> None:
    _asof, plain = _share_world(Variant("v"))
    _, aged = _share_world(Variant("a", age=True))
    assert len(plain.coef[("WR", "targets")]) == 3
    assert len(aged.coef[("WR", "targets")]) == 5


def _rate_lines(rate_of: object, years: range) -> dict[tuple[str, int], PlayerSeason]:
    out: dict[tuple[str, int], PlayerSeason] = {}
    for p in range(60):
        for year in years:
            rate = rate_of(p, year)  # type: ignore[operator]
            out[(f"p{p}", year)] = PlayerSeason(
                f"p{p}", "WR", year, "AAA", 16, {"targets": 100.0, "receiving_yards": 100.0 * rate}
            )
    return out


def test_pick_k_is_large_for_pure_noise_and_zero_for_exact_rates() -> None:
    import random

    rng = random.Random(7)  # noqa: S311
    noise = {(p, y): rng.gauss(8.0, 2.0) for p in range(60) for y in range(2014, 2022)}
    noisy = _rate_lines(lambda p, y: noise[(p, y)], range(2014, 2022))
    exact = _rate_lines(lambda p, y: 4.0 + 0.1 * p, range(2014, 2022))
    assert _RateFit(Variant("v"), noisy)._pick_k("WR", 2022, "receiving_yards", "targets") == 1600.0
    assert _RateFit(Variant("v"), exact)._pick_k("WR", 2022, "receiving_yards", "targets") == 0.0


def test_pick_k_falls_back_without_enough_usable_cases() -> None:
    old = _rate_lines(lambda p, y: 4.0 + 0.1 * p, range(2010, 2013))  # beyond six seasons back
    assert _RateFit(Variant("v"), old)._pick_k("WR", 2022, "receiving_yards", "targets") == 100.0
    thin = {
        k: PlayerSeason(v.player_id, v.position, v.season, v.team, v.games,
                        {"targets": 10.0, "receiving_yards": 40.0})
        for k, v in _rate_lines(lambda p, y: 4.0, range(2018, 2022)).items()
    }  # fmt: skip
    assert _RateFit(Variant("v"), thin)._pick_k("WR", 2022, "receiving_yards", "targets") == 100.0
    short = {
        k: PlayerSeason(v.player_id, v.position, v.season, v.team, MIN_GAMES - 1, v.totals)
        for k, v in _rate_lines(lambda p, y: 4.0, range(2018, 2022)).items()
    }
    assert _RateFit(Variant("v"), short)._pick_k("WR", 2022, "receiving_yards", "targets") == 100.0


def test_a_row_of_the_projected_season_in_history_changes_no_prediction() -> None:
    clean = _tiny_asof()
    wild = [
        pw(p, 2023, wk, "AAA", "WR", targets=500, receiving_yards=9000, receptions=400,
           attempts=900, carries=700)
        for p in ("aAAA", "bAAA", "qAAA")
        for wk in range(1, 6)
    ]  # fmt: skip
    wild += [pw("aAAA", 2024, 1, "AAA", "WR", targets=900)]
    dirty = AsOfData(
        clean.season, clean.cutoff, clean.team_mode, (*clean.history, *wild), (), (), (),
        clean.ids, clean.teams,
    )  # fmt: skip
    for variant in VARIANTS:
        a = UsageModel(variant).predict(clean, ["aAAA", "bAAA", "qAAA"])
        b = UsageModel(variant).predict(dirty, ["aAAA", "bAAA", "qAAA"])
        assert a == b, variant.name


def _obs(team: str, error: float, mover: bool = False) -> _Obs:
    return _Obs(team, error, 5.0, mover)


def test_compare_pairs_only_the_players_both_cover() -> None:
    a = {(2020, "x"): _obs("A", 1.0), (2020, "y"): _obs("A", 2.0), (2021, "z"): _obs("B", 1.0)}
    b = {(2020, "x"): _obs("A", 2.0), (2020, "w"): _obs("A", 9.0), (2021, "z"): _obs("B", 1.0)}
    got = _compare("WR", "targets", "m", "b", a, b, 30)
    assert got is not None
    assert got.n == 2  # y (model only) and w (baseline only) are skipped
    assert got.diff.mean == pytest.approx(((1 - 4) + 0) / 2)
    assert got.seasons == 2
    assert got.seasons_better == 1  # 2021 ties: not better
    assert got.mean_actual == 5.0
    assert _compare("WR", "targets", "m", "b", {(2020, "x"): _obs("A", 1.0)}, {}, 30) is None


def test_compare_splits_stayers_and_movers() -> None:
    a = {(2020, "s"): _obs("A", 1.0), (2020, "m"): _obs("B", 3.0, mover=True)}
    b = {(2020, "s"): _obs("A", 2.0), (2020, "m"): _obs("B", 1.0, mover=True)}
    stay = _compare("WR", "targets", "m", "b", a, b, 30, "stayers")
    move = _compare("WR", "targets", "m", "b", a, b, 30, "movers")
    both = _compare("WR", "targets", "m", "b", a, b, 30, "all")
    assert stay is not None
    assert move is not None
    assert both is not None
    assert (stay.n, move.n, both.n) == (1, 1, 2)
    assert stay.diff.mean == pytest.approx(-3.0)
    assert move.diff.mean == pytest.approx(8.0)


def _comparison(high: float, better: int, seasons: int = 11, **kw: str) -> UsageComparison:
    return UsageComparison(
        kw.get("position", "WR"), kw.get("stat", "targets"), kw.get("model", "full"),
        kw.get("baseline", STRONGEST), Estimate(-1.0, -2.0, high, 50, 10), better, seasons, 50, 4.0,
        kw.get("subset", "all"),
    )  # fmt: skip


def test_the_acceptance_rule_needs_the_interval_and_eight_of_eleven() -> None:
    assert _comparison(-0.1, 8).wins
    assert not _comparison(-0.1, 7).wins  # like QB rushing TDs: the interval is not enough
    assert not _comparison(0.1, 11).wins
    assert _comparison(-0.1, 4, seasons=5).wins  # scaled for fewer seasons: ceil(8/11 * 5) = 4
    assert not _comparison(-0.1, 3, seasons=5).wins


def test_the_layer_uses_the_baseline_where_the_model_does_not_win() -> None:
    comparisons = [
        _comparison(-0.1, 10, stat="targets"),
        _comparison(0.5, 10, stat="receptions"),
        _comparison(-0.1, 2, stat="receiving_yards"),
        _comparison(-0.1, 10, stat="receiving_tds", baseline="last_year"),  # not the strongest
        _comparison(-0.1, 10, stat="receiving_tds", subset="movers"),  # not the pooled row
    ]
    choices = UsageResult(comparisons, (2020,), False).choices()
    assert choices == {
        ("WR", "targets"): "full",
        ("WR", "receptions"): STRONGEST,
        ("WR", "receiving_yards"): STRONGEST,
    }


def test_blend_weight_is_the_least_squares_persistence() -> None:
    # next season = mean + 0.5 (last - mean) exactly, across two transitions
    def lines(year: int, rates: dict[str, float]) -> dict[tuple[str, int], PlayerSeason]:
        return {
            (pid, year): PlayerSeason(pid, "WR", year, "A", 16, {"targets": 100.0 * r})
            for pid, r in rates.items()
        }

    base = {"a": 2.0, "b": 4.0, "c": 6.0, "d": 8.0}  # mean 5
    nxt = {k: 5.0 + 0.5 * (v - 5.0) for k, v in base.items()}
    third = {k: 5.0 + 0.5 * (v - 5.0) for k, v in nxt.items()}
    by_year = {2012: lines(2012, base), 2013: lines(2013, nxt), 2014: lines(2014, third)}
    # games 16 each: per_game = 100 r / 16, the same scale for last and next
    assert blend_weight(by_year, "WR", "targets", 2015, 2012) == pytest.approx(0.5)
    assert blend_weight(by_year, "WR", "targets", 2014, 2011) == pytest.approx(0.5)
    # nothing to fit before the first transition year (first + 2)
    assert blend_weight(by_year, "WR", "targets", 2014, 2012) == 1.0
    assert blend_weight(by_year, "WR", "targets", 2014, 2013) == 1.0
    # a future transition changes nothing: a wild 2015 season is ignored for season 2015
    by_year[2015] = lines(2015, {k: 100.0 * (i + 1) for i, k in enumerate(base)})
    assert blend_weight(by_year, "WR", "targets", 2015, 2012) == pytest.approx(0.5)
    # clipped to 0..1: next season moves away from the mean, or past last season's value
    flipped = {2012: lines(2012, base), 2013: lines(2013, {k: 10.0 - v for k, v in base.items()})}
    assert blend_weight(flipped, "WR", "targets", 2014, 2011) == 0.0
    amplified = {
        2012: lines(2012, base),
        2013: lines(2013, {k: 5 + 3 * (v - 5) for k, v in base.items()}),
    }
    assert blend_weight(amplified, "WR", "targets", 2014, 2011) == 1.0


def test_candidates_apply_the_game_floors_and_the_position_rule() -> None:
    def line(pid: str, year: int, games: int, position: str = "WR") -> PlayerSeason:
        return PlayerSeason(pid, position, year, "A", games, {})

    last = {
        ("ok", 2020): line("ok", 2020, CANDIDATE_GAMES),
        ("short", 2020): line("short", 2020, CANDIDATE_GAMES - 1),
        ("kicker", 2020): line("kicker", 2020, 16, "K"),
        ("old", 2019): line("old", 2019, 16),
        ("rested", 2020): line("rested", 2020, 16),
        ("gone", 2020): line("gone", 2020, 16),
    }
    cur = {
        ("ok", 2021): line("ok", 2021, MIN_GAMES),
        ("short", 2021): line("short", 2021, 16),
        ("kicker", 2021): line("kicker", 2021, 16, "K"),
        ("old", 2021): line("old", 2021, 16),
        ("rested", 2021): line("rested", 2021, MIN_GAMES - 1),
    }
    assert [(a.player_id, b.games) for a, b in _candidates(last, cur, 2021)] == [("ok", MIN_GAMES)]


@pytest.mark.parametrize(("players", "want"), [(29, 100.0), (30, 0.0)])
def test_pick_k_needs_thirty_cases(players: int, want: float) -> None:
    lines = {
        (f"p{i}", year): PlayerSeason(
            f"p{i}",
            "WR",
            year,
            "A",
            16,
            {"targets": 100.0, "receiving_yards": 100.0 * (4 + 0.1 * i)},
        )
        for i in range(players)
        for year in (2020, 2021)
    }  # only the 2021 rows have an earlier season to pool, so each player is one case
    assert _RateFit(Variant("v"), lines)._pick_k("WR", 2022, "receiving_yards", "targets") == want


def test_the_team_layer_moves_volume_and_its_ablation_keeps_last_years(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pins the ``team_layer`` switch: the full model follows the team forecast, the
    ablation keeps last year's volume (a ``False`` switch would make them identical)."""

    class _Forecast:
        def __init__(self, level: bool = False) -> None:
            self.level = level

        def predict(self, asof: AsOfData) -> dict[str, dict[str, float]]:
            return {"AAA": {"pass_attempts": 60.0, "carries": 10.0}}

    monkeypatch.setattr("ontheclock.projection.usage.TeamModel", _Forecast)
    asof = _tiny_asof()
    by_name = {v.name: v for v in VARIANTS}
    full = UsageModel(by_name["full"]).predict(asof, ["aAAA"])["aAAA"]
    ablated = UsageModel(by_name["no_team_layer"]).predict(asof, ["aAAA"])["aAAA"]
    # share 2/3 of the forecast 60 attempts (targets track attempts) = 40; last year's was 20
    assert full["targets"] == pytest.approx(40.0, rel=0.05)
    assert ablated["targets"] == pytest.approx(20.0, rel=0.05)


# ---- movers and the team-assignment mode (#419) ----


def _season(pid: str, season: int, team: str, **totals: float) -> PlayerSeason:
    return PlayerSeason(pid, "WR", season, team, 10, dict(totals))


def test_a_mover_is_a_player_whose_team_changed_since_last_season() -> None:
    from ontheclock.projection.usage import _score_season

    real_last = {(p, 2022): _season(p, 2022, "AAA", targets=50.0) for p in ("stay", "move")}
    truth = {
        ("stay", 2023): _season("stay", 2023, "AAA", targets=80.0),
        ("move", 2023): _season("move", 2023, "BBB", targets=80.0),
    }
    predictions = {
        "full": {p: dict.fromkeys(STATS_BY_POSITION["WR"], 6.0) for p in ("stay", "move")}
    }
    errors: dict[tuple[str, str, str], dict[tuple[int, str], _Obs]] = defaultdict(dict)
    _score_season(
        errors, 2023, ["stay", "move"], real_last, real_last, predictions, truth, {}, 2012
    )
    seen = errors[("WR", "targets", "full")]
    assert seen[(2023, "stay")].mover is False
    assert seen[(2023, "move")].mover is True
    assert seen[(2023, "move")].team == "BBB"


def test_the_backtest_passes_the_team_mode_to_the_as_of_builder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import ontheclock.projection.usage as usage_module
    from ontheclock.projection.asof import TeamMode, build_asof

    modes: list[TeamMode] = []

    def spy(cache: object, season: int, **kw: object) -> AsOfData:
        modes.append(kw["team_mode"])  # type: ignore[arg-type]
        kw["team_mode"] = TeamMode.PRIOR_TEAM  # the made-up league has no weekly rosters
        return build_asof(cache, season, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(usage_module, "build_asof", spy)
    with world(tmp_path, seasons=range(2012, 2017)) as cache:
        usage_backtest(cache, [2016], first_season=2012, resamples=10)
        usage_backtest(
            cache, [2016], first_season=2012, resamples=10, team_mode=TeamMode.WEEK1_ROSTER
        )
    assert modes == [TeamMode.PRIOR_TEAM, TeamMode.WEEK1_ROSTER]


def test_usage_command_takes_a_team_mode_and_prints_the_subset(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with world(tmp_path / "d", seasons=range(2012, 2017)):
        args = ["projection", "usage", "--data", str(tmp_path / "d"), "--seasons", "2016",
                "--first-season", "2012", "--resamples", "20"]  # fmt: skip
        assert main(args) == 0
        out = capsys.readouterr().out
        assert main([*args, "--team-mode", "week1_roster"]) == 1  # no weekly rosters cached
        assert "failed" in capsys.readouterr().err
    assert "subset" in out
    assert " stayers " in out
    with pytest.raises(SystemExit):
        main([*args, "--team-mode", "nonsense"])


def test_the_mover_label_follows_the_real_last_team_under_the_placebo() -> None:
    """The placebo shows the models someone else's history, but a row is a mover by the
    player's real last team and the test season's team, never by the shuffled one."""
    from ontheclock.projection.usage import _score_season

    real = {("p", 2022): _season("p", 2022, "AAA", targets=50.0)}
    shown = {("p", 2022): _season("p", 2022, "ZZZ", targets=10.0)}  # another player's history
    truth = {("p", 2023): _season("p", 2023, "AAA", targets=80.0)}
    predictions = {"full": {"p": dict.fromkeys(STATS_BY_POSITION["WR"], 6.0)}}
    errors: dict[tuple[str, str, str], dict[tuple[int, str], _Obs]] = defaultdict(dict)
    _score_season(errors, 2023, ["p"], real, shown, predictions, truth, {}, 2012)
    assert errors[("WR", "targets", "full")][(2023, "p")].mover is False  # AAA to AAA
