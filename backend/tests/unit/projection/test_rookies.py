from __future__ import annotations

import datetime as dt
import math
import random
from pathlib import Path

import numpy as np
import pytest

import ontheclock.projection.rookies as rk
from ontheclock.cli import main
from ontheclock.projection.asof import (
    AsOfData,
    DraftPick,
    PlayerWeek,
    TeamMode,
    build_asof,
)
from ontheclock.projection.rookies import (
    FEATURES,
    MIN_TRAIN,
    PAIRS,
    Rookie,
    RookieComparison,
    RookieModel,
    RookieRow,
    class_of,
    column_of,
    features,
    models_fitted_on,
    position_mean_model,
    predict_class,
    rookie_backtest,
    round_mean_model,
    score_class,
    seasons_better,
    shuffled_class,
    train_seasons,
    truth_of,
)
from ontheclock.projection.stats import Estimate
from ontheclock.projection.usage import STATS_BY_POSITION

from .world import world


def rookie(
    pid: str = "r",
    position: str = "WR",
    *,
    pick: int = 10,
    rnd: int = 1,
    season: int = 2020,
    team: str = "AAA",
    share: float = 0.0,
    volume: float = 0.0,
    ahead: int = 0,
) -> Rookie:
    return Rookie(season, pid, position, team, rnd, pick, share, volume, ahead)


def test_column_of_and_features_by_hand() -> None:
    assert column_of("interceptions") == "passing_interceptions"
    assert column_of("targets") == "targets"
    f = features(rookie(pick=1, rnd=1, share=0.4, volume=25.0, ahead=2))
    assert f["log_pick"] == 0.0
    assert f["incumbent_share"] == 0.4
    assert (f["round1"], f["round2"], f["round3"]) == (1.0, 0.0, 0.0)
    g = features(rookie(pick=7, rnd=4))
    assert g["log_pick"] == pytest.approx(math.log(7))
    assert g["log_pick_sq"] == pytest.approx(math.log(7) ** 2)
    assert (g["round1"], g["round2"], g["round3"]) == (0.0, 0.0, 0.0)


# ---- the class and its as-of team features ----


def _week(pid: str, season: int, week: int, team: str, position: str, **stats: float) -> PlayerWeek:
    return PlayerWeek(pid, pid, position, season, week, team, "X", dict(stats))


def _asof(draft: list[DraftPick], history: list[PlayerWeek], season: int = 2022) -> AsOfData:
    return AsOfData(
        season, dt.date(season, 8, 20), TeamMode.PRIOR_TEAM, tuple(history), (), (),
        tuple(draft), {}, {},
    )  # fmt: skip


def test_class_of_builds_team_features_from_last_season_only() -> None:
    history = [
        # AAA last year: two WRs, a RB; WR 'w1' holds 60 of 100 targets in 10 weeks
        *[_week("w1", 2021, k, "AAA", "WR", targets=6.0) for k in range(1, 11)],
        *[_week("w2", 2021, k, "AAA", "WR", targets=3.0) for k in range(1, 11)],
        *[_week("b1", 2021, k, "AAA", "RB", targets=1.0, carries=15.0) for k in range(1, 11)],
        # a TE with more targets than any WR: not an incumbent at the rookie's position
        *[_week("t1", 2021, k, "AAA", "TE", targets=9.0) for k in range(1, 11)],
        # an older season must not count
        *[_week("w1", 2020, k, "AAA", "WR", targets=99.0) for k in range(1, 11)],
    ]
    draft = [
        DraftPick(2022, 1, 12, "AAA", "n1", "WR", "n1"),
        DraftPick(2022, 2, 40, "AAA", "n2", "WR", "n2"),
        DraftPick(2022, 3, 70, "BBB", "n3", "WR", "n3"),
        DraftPick(2022, 4, 100, "AAA", "n4", "K", "n4"),  # not a skill position
        DraftPick(2022, 5, 130, "AAA", "", "WR", "x"),  # no player id
        DraftPick(2021, 1, 5, "AAA", "old", "WR", "old"),  # another class
    ]
    out = {r.player_id: r for r in class_of(_asof(draft, history))}
    assert set(out) == {"n1", "n2", "n3"}
    assert out["n1"].incumbent_share == pytest.approx(60 / (60 + 30 + 10 + 90))
    assert out["n1"].group_volume == pytest.approx(19.0)  # 6 + 3 + 1 + 9 targets a game
    assert (out["n1"].ahead, out["n2"].ahead) == (0, 1)  # n2 is the second WR AAA took
    assert out["n3"].incumbent_share == 0.0  # BBB has no data
    assert out["n3"].group_volume == 0.0
    assert out["n3"].ahead == 0


def test_a_team_with_players_but_no_volume_has_no_incumbent_share() -> None:
    history = [_week("w1", 2021, k, "AAA", "WR", receiving_yards=40.0) for k in range(1, 6)]
    draft = [DraftPick(2022, 1, 12, "AAA", "n1", "WR", "n1")]
    got = class_of(_asof(draft, history))
    assert got[0].incumbent_share == 0.0  # yards but no targets: nothing to divide by
    assert got[0].group_volume == 0.0


def test_the_class_ignores_rows_of_its_own_season() -> None:
    history = [_week("w1", 2021, k, "AAA", "WR", targets=5.0) for k in range(1, 6)]
    draft = [DraftPick(2022, 1, 12, "AAA", "n1", "WR", "n1")]
    base = class_of(_asof(draft, history))
    leaky = class_of(_asof(draft, [*history, _week("w1", 2022, 1, "AAA", "WR", targets=50.0)]))
    assert base[0].incumbent_share == 1.0
    assert base[0].group_volume == 5.0
    assert leaky == base  # a row of the class's own season changes nothing


def test_truth_requires_four_games_and_averages_per_game(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Store:
        def weeks(self, season: int) -> list[PlayerWeek]:
            assert season == 2022
            return [
                *[_week("a", 2022, k, "AAA", "WR", targets=8.0) for k in range(1, 5)],
                *[_week("b", 2022, k, "AAA", "WR", targets=8.0) for k in range(1, 4)],  # 3 games
            ]

    rows = truth_of(_Store(), 2022, [rookie("a", season=2022), rookie("b", season=2022)])  # type: ignore[arg-type]
    assert [r.rookie.player_id for r in rows] == ["a"]
    assert rows[0].games == 4
    assert rows[0].per_game["targets"] == 8.0
    assert set(rows[0].per_game) == set(STATS_BY_POSITION["WR"])


# ---- the model ----


def _rows(n: int, slope: float, *, noise: float = 0.0, seed: int = 1) -> list[RookieRow]:
    rng = random.Random(seed)  # noqa: S311
    out = []
    for i in range(n):
        pick = 1 + (i * 7) % 200
        target = 12.0 + slope * math.log(pick) + rng.gauss(0, noise)
        out.append(
            RookieRow(
                rookie(f"p{i}", pick=pick, rnd=1 + pick // 64, team=f"T{i % 9}"),
                10,
                dict.fromkeys(STATS_BY_POSITION["WR"], target),
            )
        )
    return out


def test_the_pick_curve_recovers_a_known_line() -> None:
    model = RookieModel(ridge=1e-6).fit(_rows(120, -2.0))
    early = model.predict(rookie(pick=3))
    late = model.predict(rookie(pick=150))
    assert early is not None
    assert late is not None
    assert early["targets"] == pytest.approx(12.0 - 2.0 * math.log(3), abs=0.05)
    assert late["targets"] == pytest.approx(12.0 - 2.0 * math.log(150), abs=0.05)
    assert early["targets"] > late["targets"]
    shrunk = RookieModel().fit(_rows(120, -2.0)).predict(rookie(pick=3))  # default ridge
    assert shrunk is not None
    assert abs(shrunk["targets"] - early["targets"]) < 1.0  # close, pulled toward the mean


def test_a_position_with_few_rookies_falls_back_to_the_mean_and_unseen_ones_to_none() -> None:
    few = _rows(MIN_TRAIN - 1, -2.0)
    model = RookieModel().fit(few)
    expected = float(np.mean([r.per_game["targets"] for r in few]))
    got = model.predict(rookie(pick=1))
    assert got is not None
    assert got["targets"] == pytest.approx(expected)
    assert model.predict(rookie(pick=1, position="RB")) is None
    exactly = RookieModel(ridge=1e-6).fit(_rows(MIN_TRAIN, -2.0))
    on_line = exactly.predict(rookie(pick=1))
    assert on_line is not None
    assert on_line["targets"] == pytest.approx(12.0, abs=0.05)  # fitted, not the mean


def test_the_baselines_are_the_position_mean_and_the_round_means() -> None:
    rows = []
    for i in range(60):
        rnd = 1 + i % 4
        rows.append(
            RookieRow(
                rookie(f"p{i}", pick=10 * rnd + i % 3, rnd=rnd),
                10,
                dict.fromkeys(STATS_BY_POSITION["WR"], 10.0 * rnd),
            )
        )
    mean = float(np.mean([10.0 * (1 + i % 4) for i in range(60)]))
    flat = position_mean_model().fit(rows).predict(rookie(rnd=2))
    by_round = round_mean_model().fit(rows)
    assert flat is not None
    assert flat["targets"] == pytest.approx(mean)
    for rnd, want in ((1, 10.0), (2, 20.0), (3, 30.0), (4, 40.0), (6, 40.0)):
        got = by_round.predict(rookie(rnd=rnd))
        assert got is not None
        assert got["targets"] == pytest.approx(want, abs=0.01), rnd


def test_team_features_matter_only_when_the_world_uses_them() -> None:
    rng = random.Random(4)  # noqa: S311
    rows = []
    for i in range(160):
        share = rng.random()
        rows.append(
            RookieRow(
                rookie(f"p{i}", pick=1 + i % 90, share=share, team=f"T{i % 11}"),
                10,
                dict.fromkeys(STATS_BY_POSITION["WR"], 20.0 * share),
            )
        )
    models = models_fitted_on(rows)
    low = rookie(pick=30, share=0.1)
    high = rookie(pick=30, share=0.9)
    full_low = models["team_features"].predict(low)
    full_high = models["team_features"].predict(high)
    pick_low = models["model"].predict(low)
    pick_high = models["model"].predict(high)
    assert full_low is not None
    assert full_high is not None
    assert pick_low is not None
    assert pick_high is not None
    assert full_high["targets"] - full_low["targets"] == pytest.approx(16.0, abs=1.0)
    assert pick_high["targets"] == pytest.approx(pick_low["targets"])  # the pick curve ignores it
    assert set(FEATURES) >= {"incumbent_share", "group_volume", "ahead"}


# ---- placebo, folds, scoring ----


def test_the_class_shuffle_is_a_derangement_within_position() -> None:
    cls = [rookie(f"w{i}", "WR", pick=i + 1, share=i / 10) for i in range(6)]
    cls += [
        rookie("q", "QB", pick=3, share=0.77),
        rookie("t1", "TE", pick=5),
        rookie("t2", "TE", pick=9),
    ]
    for seed in range(8):
        out = shuffled_class(cls, random.Random(seed))  # noqa: S311
        assert [r.player_id for r in out] == [r.player_id for r in cls]
        wr = list(zip(cls[:6], out[:6], strict=True))
        assert all(a.pick != b.pick for a, b in wr)  # nobody keeps their own slot
        assert sorted(b.pick for _, b in wr) == [1, 2, 3, 4, 5, 6]
        assert out[6] == cls[6]  # a position of one stays
        assert {out[7].pick, out[8].pick} == {5, 9}


def test_train_seasons_are_strictly_earlier_or_strictly_later() -> None:
    every = [2014, 2015, 2016, 2017]
    assert train_seasons(2016, every, "forward") == [2014, 2015]
    assert train_seasons(2014, every, "forward") == []
    assert train_seasons(2016, every, "reverse") == [2017]
    with pytest.raises(ValueError, match="direction"):
        train_seasons(2016, every, "sideways")


def test_seasons_better_counts_negative_means() -> None:
    per_season = {2020: [-1.0, 0.5], 2021: [1.0], 2022: [-0.2], 2023: [0.0]}
    assert seasons_better(per_season) == 2  # a mean of exactly zero is not better


def _comparison(high: float, better: int, seasons: int = 11) -> RookieComparison:
    est = Estimate(-1.0, -2.0, high, 50, 20)
    return RookieComparison("WR", "targets", "model", "round_mean", "all", est, better, seasons, 50)


def test_the_acceptance_rule_needs_the_interval_and_eight_of_eleven() -> None:
    assert _comparison(-0.1, 8).wins
    assert not _comparison(-0.1, 7).wins
    assert not _comparison(0.1, 11).wins
    assert not _comparison(-0.1, 0, seasons=0).wins
    assert not _comparison(0.0, 11).wins  # an interval that touches zero is not a win


def test_predict_class_scores_rounds_one_to_three_and_needs_every_model() -> None:
    train = _rows(80, -1.0)
    models = models_fitted_on(train)
    cls = [rookie("a", rnd=1), rookie("b", rnd=3), rookie("c", rnd=4), rookie("d", "RB", rnd=2)]
    got = predict_class(models, cls)
    assert set(got) == {"a", "b"}  # c is round 4, d has no RB training rookies
    assert set(got["a"]) == {"model", "position_mean", "round_mean", "team_features"}


def test_score_class_squares_the_error_per_stat() -> None:
    row = RookieRow(rookie("a", rnd=2), 8, {"targets": 5.0, "receptions": 3.0})
    preds = {
        "a": {
            "model": {"targets": 7.0, "receptions": 3.0},
            "x": {"targets": 4.0, "receptions": 5.0},
        }
    }
    obs = score_class(preds, [row, RookieRow(rookie("zz"), 9, {"targets": 1.0})])
    by_stat = {o.stat: o for o in obs}
    assert set(by_stat) == {"targets", "receptions"}  # zz had no prediction
    assert by_stat["targets"].errors == {"model": 4.0, "x": 1.0}
    assert by_stat["receptions"].errors == {"model": 0.0, "x": 4.0}
    assert by_stat["targets"].round == 2


def test_compare_is_challenger_minus_baseline_per_season() -> None:
    def ob(season: int, team: str, model: float, base: float) -> rk._Obs:
        return rk._Obs(season, team, "WR", 1, "targets", {"model": model, "round_mean": base})

    obs = [ob(2020, "A", 1.0, 3.0), ob(2020, "B", 2.0, 3.0), ob(2021, "A", 5.0, 4.0)]
    got = rk._compare(obs, "WR", "targets", ("model", "round_mean"), "all", 20)
    assert got is not None
    assert got.diff.mean == pytest.approx((-2.0 - 1.0 + 1.0) / 3)  # negative: model better
    assert (got.seasons_better, got.seasons, got.n) == (1, 2, 3)
    assert rk._compare(obs, "WR", "targets", ("model", "round_mean"), "2", 20) is None
    assert rk._compare(obs, "RB", "targets", ("model", "round_mean"), "all", 20) is None


def test_pairs_name_known_models() -> None:
    names = {"model", "position_mean", "round_mean", "team_features"}
    assert all(a in names and b in names and a != b for a, b in PAIRS)


# ---- the backtest on a small league ----


def test_backtest_reads_the_test_season_only_after_predicting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[str] = []
    real_truth, real_predict = rk.truth_of, rk.predict_class

    def truth(store: object, season: int, rookies: object) -> list[RookieRow]:
        events.append(f"truth{season}")
        return real_truth(store, season, rookies)  # type: ignore[arg-type]

    def predict(models: object, rookies: object) -> object:
        events.append(f"predict{rookies[0].season}")  # type: ignore[index]
        return real_predict(models, rookies)  # type: ignore[arg-type]

    monkeypatch.setattr(rk, "truth_of", truth)
    monkeypatch.setattr(rk, "predict_class", predict)
    with world(tmp_path, seasons=range(2012, 2019), per_position=10) as cache:
        result = rookie_backtest(cache, [2016, 2017], first_season=2012, resamples=20)
    assert result.seasons == (2016, 2017)
    assert result.direction == "forward"
    for season in (2016, 2017):
        assert events.index(f"predict{season}") < events.index(f"truth{season}")
    assert "truth2018" not in events
    assert {(c.challenger, c.baseline) for c in result.comparisons} <= set(PAIRS)
    assert {c.round for c in result.comparisons} <= {"all", "1", "2", "3"}


def test_backtest_builds_classes_from_the_second_history_season(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[int] = []
    real = build_asof

    def spy(cache: object, season: int, **kw: object) -> AsOfData:
        seen.append(season)
        return real(cache, season, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr("ontheclock.projection.rookies.build_asof", spy)
    with world(tmp_path, seasons=range(2012, 2018), per_position=10) as cache:
        rookie_backtest(cache, [2016, 2017], first_season=2012, resamples=20)
    # the first history season has no earlier season to read team features from
    assert sorted(seen) == [2013, 2014, 2015, 2016, 2017]


def test_backtest_placebo_and_reverse_run(tmp_path: Path) -> None:
    with world(tmp_path, seasons=range(2012, 2018), per_position=10) as cache:
        fake = rookie_backtest(cache, [2016], first_season=2012, resamples=20, placebo=True)
        back = rookie_backtest(cache, [2014, 2015], first_season=2012, resamples=20,
                               direction="reverse")  # fmt: skip
    assert fake.placebo
    assert back.direction == "reverse"


def test_rookies_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with world(tmp_path / "d", seasons=range(2012, 2018), per_position=10):
        args = ["projection", "rookies", "--data", str(tmp_path / "d"), "--seasons", "2016",
                "--first-season", "2012", "--resamples", "20"]  # fmt: skip
        assert main(args) == 0
        text = capsys.readouterr().out
        assert main([*args, "--placebo"]) == 0
        assert capsys.readouterr().out.startswith("PLACEBO")
        assert main([*args, "--reverse"]) == 0
        assert "REVERSE" in capsys.readouterr().out
    assert "squared error per game" in text
    assert (
        main(["projection", "rookies", "--data", str(tmp_path / "none"), "--seasons", "2020"]) == 1
    )
    with pytest.raises(SystemExit):
        main(["projection", "rookies", "--data", str(tmp_path), "--seasons", "2020",
              "--resamples", "0"])  # fmt: skip
