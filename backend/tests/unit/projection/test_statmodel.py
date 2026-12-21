from __future__ import annotations

import datetime as dt
import math
from collections.abc import Sequence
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
from ontheclock.projection.baselines import Candidate, Shrunk, population
from ontheclock.projection.harness import run_backtest
from ontheclock.projection.statmodel import (
    FULL_STATS,
    StatModel,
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


def _steady_asof(season: int = 2023, draft: tuple[DraftPick, ...] = ()) -> AsOfData:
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
    weeks: list[PlayerWeek] = []
    for year in (2020, 2021, 2022):
        for wk in range(1, 15):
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
    assert model.provenance["wAAA"].source == "usage"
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
