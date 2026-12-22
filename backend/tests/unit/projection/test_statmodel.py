from __future__ import annotations

import datetime as dt
import math
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from ontheclock.cli import main
from ontheclock.projection.asof import (
    AsOfData,
    DraftPick,
    PlayerId,
    PlayerWeek,
    TeamAssignment,
    TeamMode,
)
from ontheclock.projection.baselines import (
    Candidate,
    LastYear,
    Shrunk,
    games_share,
    population,
    team_games,
)
from ontheclock.projection.harness import Backtest, Row, run_backtest
from ontheclock.projection.statmodel import (
    FULL_STATS,
    PositionMean,
    StatModel,
    _history_game_rows,
    expected_games,
    other_points,
    rookie_training,
    stat_points,
    veteran_stats,
)
from ontheclock.projection.usage import PlayerSeason, player_seasons

from .world import world


def test_stat_points_by_hand_under_each_scoring() -> None:
    stats = {
        "passing_yards": 250.0, "passing_tds": 2.0, "interceptions": 1.0,
        "rushing_yards": 30.0, "rushing_tds": 1.0, "receptions": 4.0,
        "receiving_yards": 50.0, "receiving_tds": 1.0, "targets": 99.0,
    }  # fmt: skip
    standard = 250 * 0.04 + 2 * 4 - 2 + 30 * 0.1 + 6 + 50 * 0.1 + 6  # 10 + 8 - 2 + 3 + 6 + 5 + 6
    assert standard == pytest.approx(36.0)
    assert stat_points(stats, "std") == pytest.approx(36.0)
    assert stat_points(stats, "half") == pytest.approx(38.0)
    assert stat_points(stats, "ppr") == pytest.approx(40.0)
    assert stat_points({}, "ppr") == 0.0  # an unmodelled stat pays nothing


def _season(
    pid: str, year: int, position: str = "WR", games: int = 10, **totals: float
) -> PlayerSeason:
    return PlayerSeason(pid, position, year, "AAA", games, dict(totals))


def test_other_points_is_what_the_modelled_stats_do_not_explain() -> None:
    # 10 games, 100 receiving yards (10) and 10 catches: modelled std 10, ppr 20; the real
    # totals are 30 / 45 (a two-point conversion and a rushing score the layers skip)
    lines = {
        ("a", 2022): _season(
            "a",
            2022,
            receiving_yards=100.0,
            receptions=10.0,
            rushing_yards=40.0,  # a receiver's jet sweeps: not modelled, so it is residual
            fantasy_points=30.0,
            fantasy_points_ppr=45.0,
        ),
        ("old", 2018): _season("old", 2018, fantasy_points=500.0, fantasy_points_ppr=500.0),
        ("short", 2022): _season("short", 2022, games=3, fantasy_points=90.0),
        ("now", 2023): _season("now", 2023, fantasy_points=900.0),
        ("k", 2022): _season("k", 2022, "K", fantasy_points=900.0),
    }
    got = other_points(lines, 2023)
    assert set(got) == {"WR"}  # a kicker is no skill position; too old, short and future rows skip
    assert got["WR"]["std"] == pytest.approx((30.0 - 10.0) / 10)
    assert got["WR"]["ppr"] == pytest.approx((45.0 - 20.0) / 10)
    assert got["WR"]["half"] == pytest.approx((37.5 - 15.0) / 10)


def _week(pid: str, season: int, week: int, pos: str, team: str, **stats: float) -> PlayerWeek:
    return PlayerWeek(pid, pid, pos, season, week, team, "X", dict(stats))


def _steady_asof(
    season: int = 2023,
    draft: tuple[DraftPick, ...] = (),
    years: Sequence[int] = (2020, 2021, 2022),
    weeks_in: Mapping[int, int] | None = None,
    extra: Sequence[PlayerWeek] = (),
) -> AsOfData:
    """Two teams, three steady seasons: wide receiver 'w' catches 5 of 8 targets for 60
    yards and 0.5 touchdowns a game, runner 'r' carries 15 for 70 yards and 0.5 scores."""
    wr = {
        "targets": 8.0, "receptions": 5.0, "receiving_yards": 60.0, "receiving_tds": 0.5,
        "fantasy_points": 9.0, "fantasy_points_ppr": 14.0,
    }  # fmt: skip
    rb = {
        "carries": 15.0, "rushing_yards": 70.0, "rushing_tds": 0.5,
        "fantasy_points": 10.0, "fantasy_points_ppr": 10.0,
    }  # fmt: skip
    weeks: list[PlayerWeek] = list(extra)
    for year in years:
        for wk in range((weeks_in or {}).get(year, 14) + 1)[1:]:
            for team in ("AAA", "BBB"):
                weeks.append(_week(f"w{team}", year, wk, "WR", team, **wr))
                weeks.append(_week(f"r{team}", year, wk, "RB", team, **rb))
                weeks.append(_week(f"q{team}", year, wk, "QB", team, attempts=30.0))
    ids = {
        pid: PlayerId(pid, pid, pos, "1998-01-01", "", "")
        for pid, pos in [(f"{p}{t}", pos) for t in ("AAA", "BBB") for p, pos in
                         (("w", "WR"), ("r", "RB"), ("q", "QB"))]
    }  # fmt: skip
    teams = {pid: TeamAssignment(pid[-3:], "prior_season") for pid in ids}
    return AsOfData(
        season, dt.date(season, 8, 20), TeamMode.PRIOR_TEAM, tuple(weeks), (), (), draft, ids, teams
    )


def test_veterans_get_the_blend_except_where_the_usage_layer_won() -> None:
    asof = _steady_asof()
    lines = player_seasons(asof.history)
    got = veteran_stats(asof, lines, ["wAAA", "rAAA", "nobody"], first_season=2020)
    assert set(got) == {"wAAA", "rAAA"}  # no history: left out
    # the blend of last year's rate and the position mean, which are equal here
    assert got["wAAA"]["targets"] == pytest.approx(8.0)
    assert got["wAAA"]["receiving_yards"] == pytest.approx(60.0)
    assert got["rAAA"]["carries"] == pytest.approx(15.0)
    assert got["rAAA"]["rushing_yards"] == pytest.approx(70.0)
    assert ("RB", "rushing_tds") in FULL_STATS
    assert got["rAAA"]["rushing_tds"] == pytest.approx(0.5, rel=0.25)  # the usage layer's rate
    assert ("WR", "receiving_yards") not in FULL_STATS


def test_a_player_with_a_short_last_season_is_left_out() -> None:
    asof = _steady_asof()
    short = _week("s", 2022, 1, "WR", "AAA", targets=5.0)
    thin = AsOfData(
        asof.season, asof.cutoff, asof.team_mode, (*asof.history, short), (), (), (), asof.ids,
        {**asof.teams, "s": TeamAssignment("AAA", "prior_season")},
    )  # fmt: skip
    lines = player_seasons(thin.history)
    assert "s" not in veteran_stats(thin, lines, ["s"], first_season=2020)


def test_expected_games_is_a_share_of_the_teams_games() -> None:
    asof = _steady_asof()
    lines = player_seasons(asof.history)
    got = expected_games(asof, lines, first_season=2020)
    assert got
    assert all(0.0 <= g <= 17.0 for g in got.values())
    # 14 of 16 games last years: a healthy-ish veteran, not a full-season one
    assert all(g > 3.0 for g in got.values())


def test_rookie_training_uses_only_classes_inside_the_history() -> None:
    draft = (
        DraftPick(2021, 1, 5, "AAA", "wAAA", "WR", "a"),  # in the history, played 14
        DraftPick(2021, 3, 80, "BBB", "wBBB", "WR", "b"),
        DraftPick(2022, 2, 40, "AAA", "rAAA", "RB", "c"),
        DraftPick(2020, 2, 50, "BBB", "wBBB", "WR", "b2"),  # a 16-game season
        DraftPick(2015, 1, 3, "AAA", "old", "WR", "old"),  # before the history
        DraftPick(2023, 1, 1, "AAA", "newbie", "WR", "n"),  # the projected class
        DraftPick(2022, 4, 100, "BBB", "ghost", "TE", "g"),  # round 4: trained, no share
        DraftPick(2022, 6, 190, "BBB", "", "WR", "x"),  # no id
    )
    asof = _steady_asof(draft=draft)
    lines = player_seasons(asof.history)
    rows, share = rookie_training(asof, lines, first_season=2020)
    assert sorted(r.rookie.player_id for r in rows) == ["rAAA", "wAAA", "wBBB", "wBBB"]
    assert set(share) == {1, 2, 3}
    assert share[1] == pytest.approx(14 / 17)  # 2021 already has 17 team games
    assert share[2] == pytest.approx((14 / 16 + 14 / 17) / 2)  # 2020 had 16, 2022 has 17
    assert all(r.rookie.incumbent_share == 0.0 for r in rows)  # pick-only training rows


def test_the_model_projects_every_candidate_and_names_its_source(tmp_path: Path) -> None:
    with world(tmp_path, seasons=range(2012, 2019), per_position=14) as cache:
        result = run_backtest(
            cache, [2018], {"stat_model": StatModel(), "shrunk": Shrunk()}, first_season=2012
        )
    rows = result.rows["stat_model"]
    base = result.rows["shrunk"]
    assert [(r.season, r.player_id) for r in rows] == [(r.season, r.player_id) for r in base]
    assert all(math.isfinite(r.predicted) and r.predicted >= 0 for r in rows)
    assert all(0 <= r.predicted_games <= 17 for r in rows)


def test_a_rookie_the_layers_cannot_price_falls_back_to_the_strongest_baseline() -> None:
    asof = _steady_asof(draft=(DraftPick(2023, 1, 1, "AAA", "newbie", "WR", "n"),))
    cands = [
        Candidate("newbie", "n", "WR", True, 1),  # no training classes at all
        Candidate("wAAA", "wAAA", "WR", False, 0),
    ]
    model = StatModel()
    got = model.project(asof, cands)
    assert model.provenance["newbie"].source == "shrunk"
    assert got["newbie"] == Shrunk().project(asof, cands)["newbie"]
    assert model.provenance["wAAA"].source == "veteran"
    assert got["wAAA"].games > 0


def test_the_population_of_the_steady_league_is_scored_by_the_model() -> None:
    asof = _steady_asof()
    cands = population(asof, {"QB": 2, "RB": 2, "WR": 2})
    got = StatModel().project(asof, cands)
    assert set(got) == {c.player_id for c in cands}
    wr = got["wAAA"]
    assert wr.points["ppr"] > wr.points["half"] > wr.points["std"] > 0
    assert wr.points["ppr"] - wr.points["std"] == pytest.approx(wr.games * 5.0, rel=0.35)


def test_backtest_command_takes_the_stat_model(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with world(tmp_path / "d", seasons=range(2012, 2018), per_position=12):
        args = ["projection", "backtest", "--data", str(tmp_path / "d"), "--seasons", "2017",
                "--first-season", "2012", "--resamples", "20"]  # fmt: skip
        assert main([*args, "--stat-model"]) == 0
        text = capsys.readouterr().out
    assert "stat_model vs last_year" in text
    assert "stat_model vs position_mean" in text
    assert "stat_model   all" in text
    assert "strongest baseline" in text


def test_the_usage_layer_prices_only_the_stats_where_it_won(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The model's own rate for a stat is used only for the (position, stat) pairs in
    ``FULL_STATS``; every other stat is the blend, whatever the layer says."""
    import ontheclock.projection.statmodel as sm

    class _Loud:
        def __init__(self, variant: object) -> None:
            pass

        def predict(self, asof: object, pids: Sequence[str]) -> dict[str, dict[str, float]]:
            return {
                pid: {"rushing_tds": 9.99, "carries": 99.0, "receiving_tds": 7.77, "targets": 88.0}
                for pid in pids
            }

    monkeypatch.setattr(sm, "UsageModel", _Loud)
    asof = _steady_asof()
    got = veteran_stats(asof, player_seasons(asof.history), ["rAAA", "wAAA"], first_season=2020)
    assert got["rAAA"]["rushing_tds"] == 9.99  # RB rushing TDs: the layer won
    assert got["rAAA"]["carries"] == pytest.approx(15.0)  # carries: the blend
    assert got["wAAA"]["receiving_tds"] == 7.77
    assert got["wAAA"]["targets"] == pytest.approx(8.0)


def test_a_position_with_no_history_falls_back_to_the_baseline() -> None:
    asof = _steady_asof()
    # a tight end exists only as a candidate: no TE line anywhere, so no "other points"
    cand = Candidate("te1", "te1", "TE", False, 0)
    ids = {**asof.ids, "te1": PlayerId("te1", "te1", "TE", "1998-01-01", "", "")}
    teams = {**asof.teams, "te1": TeamAssignment("AAA", "prior_season")}
    with_te = AsOfData(
        asof.season, asof.cutoff, asof.team_mode, asof.history, (), (), (), ids, teams
    )
    model = StatModel()
    got = model.project(with_te, [cand])
    assert model.provenance["te1"].source == "shrunk"
    assert got["te1"] == Shrunk().project(with_te, [cand])["te1"]


def test_a_position_with_no_other_points_constant_falls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import ontheclock.projection.statmodel as sm

    monkeypatch.setattr(sm, "other_points", lambda lines, season: {})
    asof = _steady_asof()
    cand = Candidate("wAAA", "wAAA", "WR", False, 0)
    model = StatModel()
    got = model.project(asof, [cand])
    assert model.provenance["wAAA"].source == "shrunk"
    assert got["wAAA"] == Shrunk().project(asof, [cand])["wAAA"]


# ---------------------------------------------------------------- pins (review of PR 447)


def test_other_points_window_and_games_floor_are_exact() -> None:
    lines = {
        ("edge", 2020): _season("edge", 2020, games=4, fantasy_points=8.0),  # season - 3, 4 games
        ("gone", 2019): _season("gone", 2019, games=10, fantasy_points=1000.0),  # season - 4
    }
    got = other_points(lines, 2023)
    # the oldest season in the window and exactly the games floor both count
    assert got["WR"]["std"] == pytest.approx(8.0 / 4)


def test_veterans_read_last_season_only_and_need_the_games_floor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import ontheclock.projection.statmodel as sm

    monkeypatch.setattr(sm, "blend_weight", lambda *a, **k: 1.0)  # last season's rate, as is
    extra = [
        *(_week("x", 2021, wk, "WR", "AAA", targets=8.0) for wk in range(1, 15)),
        *(_week("x", 2022, wk, "WR", "AAA", targets=4.0) for wk in range(1, 7)),
        *(_week("old", 2021, wk, "WR", "AAA", targets=9.0) for wk in range(1, 15)),  # no 2022
        *(_week("four", 2022, wk, "WR", "AAA", targets=3.0) for wk in range(1, 5)),  # the floor
        *(_week("three", 2022, wk, "WR", "AAA", targets=3.0) for wk in range(1, 4)),
        *(_week("kick", 2022, wk, "K", "AAA", targets=1.0) for wk in range(1, 8)),
    ]
    asof = _steady_asof(extra=extra)
    pids = ["x", "old", "four", "three", "kick"]
    got = veteran_stats(asof, player_seasons(asof.history), pids, first_season=2020)
    assert set(got) == {"x", "four"}
    assert got["x"]["targets"] == pytest.approx(4.0)  # 2022, not 2021's 8
    assert got["four"]["targets"] == pytest.approx(3.0)


def test_training_rookies_need_the_games_floor_and_a_missing_line_is_a_zero_share() -> None:
    extra = [
        *(_week("four", 2021, wk, "WR", "AAA", targets=3.0) for wk in range(1, 5)),
        *(_week("three", 2021, wk, "WR", "AAA", targets=3.0) for wk in range(1, 4)),
    ]
    draft = (
        DraftPick(2021, 1, 5, "AAA", "wAAA", "WR", "a"),  # 14 games of 17
        DraftPick(2021, 1, 9, "BBB", "nobody", "WR", "z"),  # never played: counts as zero games
        DraftPick(2021, 2, 40, "AAA", "four", "WR", "f"),
        DraftPick(2021, 2, 41, "BBB", "three", "WR", "t"),
    )
    asof = _steady_asof(draft=draft, extra=extra)
    rows, share = rookie_training(asof, player_seasons(asof.history), first_season=2020)
    # exactly the games floor trains; one game fewer does not, though it still sets the share
    assert sorted(r.rookie.player_id for r in rows) == ["four", "wAAA"]
    assert share[1] == pytest.approx((14 / 17 + 0.0) / 2)
    assert share[2] == pytest.approx((4 / 17 + 3 / 17) / 2)


def test_game_rows_use_the_games_of_their_own_year_and_that_years_schedule() -> None:
    # last year the players played 10 games, the years before 14: bin 2, not bin 3
    asof = _steady_asof(weeks_in={2022: 10})
    rows, share = _history_game_rows(asof, player_seasons(asof.history), 2020)
    assert {r.actual for r in rows} == {2}
    assert share == {2: pytest.approx(10 / 17)}
    # 2019 and 2020 had 16 games, though the season being projected has 17
    old = _steady_asof(season=2021, years=(2017, 2018, 2019, 2020))
    rows, share = _history_game_rows(old, player_seasons(old.history), 2017)
    assert share == {3: pytest.approx(14 / 16)}
    assert {r.season for r in rows} == {2019, 2020}  # the first two years only feed history
    by_season = {r.season: len(r.bins) for r in rows}
    assert by_season == {2019: 2, 2020: 3}  # three seasons of history are visible to a row


def test_position_mean_is_last_seasons_regulars_times_the_usual_share() -> None:
    extra = [
        *(_week("old", 2021, wk, "WR", "AAA", fantasy_points=30.0, fantasy_points_ppr=40.0)
          for wk in range(1, 15)),  # a season too early
        *(_week("few", 2022, wk, "WR", "AAA", fantasy_points=40.0, fantasy_points_ppr=50.0)
          for wk in range(1, 4)),  # three games: under the floor
        *(_week("edge", 2022, wk, "WR", "AAA", fantasy_points=19.0, fantasy_points_ppr=24.0)
          for wk in range(1, 5)),  # exactly the floor: counts
    ]  # fmt: skip
    asof = _steady_asof(extra=extra)
    cands = [
        Candidate("wAAA", "w", "WR", False, 0),
        Candidate("te", "te", "TE", False, 0),  # no tight end played: a rate of zero
        Candidate("newbie", "n", "WR", True, 1),
    ]
    got = PositionMean().project(asof, cands)
    total = games_share(asof, "WR") * team_games(asof, 2023)
    # two steady receivers score 9 / 14 a game (std / ppr) over 14 games, one more 19 / 24
    # over 4: the points of 32 games, per game
    assert got["wAAA"].games == pytest.approx(total)
    assert got["wAAA"].points["std"] == pytest.approx((28 * 9.0 + 4 * 19.0) / 32 * total)
    assert got["wAAA"].points["ppr"] == pytest.approx((28 * 14.0 + 4 * 24.0) / 32 * total)
    assert got["wAAA"].points["half"] == pytest.approx((28 * 11.5 + 4 * 21.5) / 32 * total)
    assert got["te"].points == {"std": 0.0, "half": 0.0, "ppr": 0.0}
    assert got["newbie"] == LastYear().project(asof, [cands[2]])["newbie"]
    # (a skill position check on the lines is not pinned: only candidates read the totals,
    # and they are skill positions, so dropping it changes nothing)


# the gate: the models' own bias is reported, a yardstick's bias fails the run


def _fake_backtest(biased: set[str], perfect: str | None = None) -> object:
    """A ``run_backtest`` stand-in: two seasons, each position with 30 rookies and 10
    veterans, every model right to within one point (``perfect`` exactly) except the ones in
    ``biased``, which are 10 points high on rookie running backs."""

    def run(cache: object, seasons: object, models: Mapping[str, object], **kw: object) -> Backtest:
        rows: dict[str, tuple[Row, ...]] = {}
        for name in models:
            made: list[Row] = []
            for season in (2019, 2020):
                for pos in ("QB", "RB", "WR", "TE"):
                    for i in range(40):
                        rookie = i < 30
                        actual = 5.0 + i % 7 + (3 if rookie else 0)
                        wiggle = 0.0 if name == perfect else (1.0 if i % 2 else -1.0)
                        high = 10.0 if name in biased and pos == "RB" and rookie else 0.0
                        made.append(
                            Row(season, f"{pos}{i}", pos, f"T{i % 5}", rookie,
                                actual + wiggle + high, actual, 15.0, 15)
                        )  # fmt: skip
            rows[name] = tuple(made)
        return Backtest("ppr", (2019, 2020), TeamMode.PRIOR_TEAM, False, rows)

    return run


def _run_backtest_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fake: object, *flags: str
) -> int:
    from ontheclock.projection import cli as projection_cli

    monkeypatch.setattr(projection_cli, "run_backtest", fake)
    return main(
        ["projection", "backtest", "--data", str(tmp_path), "--seasons", "2020",
         "--resamples", "20", *flags]
    )  # fmt: skip


def test_a_biased_stat_model_is_reported_but_does_not_fail_the_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = _fake_backtest({"stat_model", "position_mean"})
    assert _run_backtest_command(monkeypatch, tmp_path, fake, "--stat-model") == 0
    out = capsys.readouterr()
    assert "stat_model" in out.out
    assert "<-- BIASED" in out.out
    assert "note: 2 biased group(s) in the models themselves" in out.out
    assert "failed" not in out.err


def test_a_biased_baseline_still_fails_the_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = _fake_backtest({"last_year"})
    assert _run_backtest_command(monkeypatch, tmp_path, fake, "--stat-model") == 1
    assert "1 biased group(s); the yardstick is off" in capsys.readouterr().err
    # the placebo scrambles histories on purpose: no gate, no marks
    assert _run_backtest_command(monkeypatch, tmp_path, fake, "--stat-model", "--placebo") == 0
    assert "<-- BIASED" not in capsys.readouterr().out


def test_the_stat_model_is_never_its_own_strongest_baseline(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = _fake_backtest(set(), perfect="stat_model")  # the lowest error of all, exactly zero
    assert _run_backtest_command(monkeypatch, tmp_path, fake, "--stat-model") == 0
    text = capsys.readouterr().out
    best = next(ln for ln in text.splitlines() if ln.startswith("strongest baseline"))
    assert "stat_model" not in best
    assert "position_mean" not in best
    assert "stat_model vs stat_model" not in text
    assert f"stat_model vs {best.rsplit(' ', 1)[1]} all" in text


def test_a_pair_is_listed_once_when_the_strongest_is_age_curve() -> None:
    from ontheclock.projection.cli import _pairs

    pairs = _pairs("age_curve", True)
    assert len(pairs) == len(set(pairs))
    assert pairs.count(("stat_model", "age_curve")) == 1
    assert _pairs("shrunk", True).count(("stat_model", "shrunk")) == 1
    assert ("stat_model", "position_mean") in pairs
    assert ("shrunk", "position_mean") in pairs
    assert ("stat_model", "last_year") not in _pairs("age_curve", False)  # only with the model
    assert len(_pairs("shrunk", False)) == 6


def test_the_report_splits_veterans_and_rookies_and_writes_them(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import json

    fake = _fake_backtest({"stat_model"})  # 10 points high on rookie running backs only
    out = tmp_path / "r.json"
    assert (
        _run_backtest_command(monkeypatch, tmp_path, fake, "--stat-model", "--out", str(out)) == 0
    )
    text = capsys.readouterr().out
    assert "veterans and rookies apart" in text
    rows = json.loads(out.read_text())["comparisons"]
    best = json.loads(out.read_text())["strongest_baseline"]
    split = {
        (r["rookie"], r["position"]): r
        for r in rows
        if r["model"] == "stat_model" and r["baseline"] == best and r["rookie"] is not None
    }
    assert len(split) == 10  # veterans and rookies, pooled and for four positions
    assert "stat_model vs shrunk, veterans and rookies apart" in text
    assert abs(split[(False, "RB")]["mean"]) < 5  # veterans are fine
    assert split[(True, "RB")]["mean"] > 50  # about 100 more squared error per biased row
    assert split[(True, "WR")]["mean"] < 5
    assert not any(r["passes"] for r in rows if r["rookie"] is not None)
