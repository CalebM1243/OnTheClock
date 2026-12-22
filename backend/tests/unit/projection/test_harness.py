from __future__ import annotations

import dataclasses
import math
import random
from collections.abc import Sequence
from pathlib import Path

import pytest

from ontheclock.nflverse.cache import Cache
from ontheclock.projection.actuals import SeasonLine, actuals, season_lines
from ontheclock.projection.asof import (
    AsOfData,
    DraftPick,
    PlayerWeek,
    SeasonStore,
    TeamMode,
    build_asof,
)
from ontheclock.projection.baselines import (
    Candidate,
    Projection,
    baselines,
    games_share,
    population,
)
from ontheclock.projection.harness import (
    Backtest,
    Bias,
    Comparison,
    Row,
    compare,
    passes,
    run_backtest,
    shuffled_history,
    summarize,
)
from ontheclock.projection.stats import Estimate

from .world import QUOTAS, world


def test_season_lines_sum_points_and_games() -> None:
    weeks = [
        PlayerWeek(
            "p", "n", "RB", 2023, 1, "A", "B", {"fantasy_points_ppr": 10.0, "fantasy_points": 8.0}
        ),
        PlayerWeek(
            "p", "n", "RB", 2023, 2, "C", "B", {"fantasy_points_ppr": 5.0, "fantasy_points": 3.0}
        ),
        PlayerWeek(
            "p", "n", "RB", 2022, 1, "A", "B", {"fantasy_points_ppr": 1.0, "fantasy_points": 1.0}
        ),
    ]
    lines = season_lines(weeks)
    line = lines[("p", 2023)]
    assert (line.games, line.ppr, line.std, line.half, line.team) == (2, 15.0, 11.0, 13.0, "C")
    assert line.points("half") == 13.0
    assert lines[("p", 2022)].games == 1
    with pytest.raises(ValueError, match="unknown scoring"):
        line.points("zzz")


def test_population_follows_the_rule(tmp_path: Path) -> None:
    with world(tmp_path, seasons=range(2012, 2018)) as cache:
        asof = build_asof(cache, 2017, first_season=2012)
        pop = population(asof, QUOTAS)
    by_pos = {p: [c for c in pop if c.position == p and not c.rookie] for p in QUOTAS}
    assert {p: len(v) for p, v in by_pos.items()} == QUOTAS
    rookies = [c for c in pop if c.rookie]
    assert len(rookies) == 12  # 4 positions x rounds 1-3 of the 2017 class
    assert all(c.player_id.startswith("R2017") for c in rookies)
    assert not {c.player_id for c in rookies} & {c.player_id for v in by_pos.values() for c in v}


def test_population_never_uses_the_season_being_projected(tmp_path: Path) -> None:
    with world(tmp_path, seasons=range(2012, 2018)) as cache:
        a = population(build_asof(cache, 2016, first_season=2012), QUOTAS)
    assert not any(c.player_id.startswith("R2016") and not c.rookie for c in a)
    assert not any(c.player_id.startswith("R2017") for c in a)  # a later class


def test_games_share_is_a_fraction(tmp_path: Path) -> None:
    with world(tmp_path, seasons=range(2012, 2017)) as cache:
        asof = build_asof(cache, 2016, first_season=2012)
        share = games_share(asof, "RB", QUOTAS)
    assert 0.7 < share < 0.95  # the world misses about 15% of weeks


def test_baselines_rank_as_expected_on_a_world_with_stable_talent(tmp_path: Path) -> None:
    with world(tmp_path, seasons=range(2012, 2021), per_position=16) as cache:
        bt = run_backtest(
            cache, [2016, 2017, 2018, 2019, 2020], baselines(), first_season=2012, quotas=QUOTAS
        )
    last, three = summarize(bt, "last_year"), summarize(bt, "three_year")
    assert three.mse < last.mse  # more years of the same talent, less noise
    cmp = compare(bt, "three_year", "last_year", resamples=300)
    assert cmp.diff.mean < 0
    assert cmp.seasons == 5
    assert cmp.seasons_better >= 4


def test_placebo_history_scores_worse_than_real_history(tmp_path: Path) -> None:
    with world(tmp_path, seasons=range(2012, 2021), per_position=16) as cache:
        three = {"t": baselines()["three_year"]}
        years = [2018, 2019, 2020]
        real = run_backtest(cache, years, three, first_season=2012, quotas=QUOTAS)
        fake = run_backtest(cache, years, three, first_season=2012, quotas=QUOTAS, placebo=True)
    assert fake.placebo
    assert not real.placebo
    assert summarize(fake, "t").mse > 1.5 * summarize(real, "t").mse
    # the players and the real results are the same in both runs
    assert [(r.player_id, r.actual) for r in real.rows["t"]] == [
        (r.player_id, r.actual) for r in fake.rows["t"]
    ]


class Oracle:
    """Cheats: reads the real results through a closure. The harness must score it as
    perfect, which proves the scoring path is wired to the real numbers."""

    name = "oracle"

    def __init__(self, truth: dict[tuple[int, str], SeasonLine]) -> None:
        self.truth = truth

    def project(self, asof: AsOfData, candidates: Sequence[Candidate]) -> dict[str, Projection]:
        out = {}
        for c in candidates:
            line = self.truth.get((asof.season, c.player_id))
            out[c.player_id] = Projection(
                {s: (line.points(s) if line else 0.0) for s in ("ppr", "half", "std")},
                float(line.games) if line else 0.0,
            )
        return out


def test_oracle_scores_perfectly_and_passes(tmp_path: Path) -> None:
    with world(tmp_path, seasons=range(2012, 2021)) as cache:
        store = SeasonStore(cache)
        truth = {
            (y, pid): line
            for y in range(2016, 2021)
            for (pid, yy), line in season_lines(store.weeks(y)).items()
            if yy == y
        }
        both = {"oracle": Oracle(truth), **baselines()}
        bt = run_backtest(
            cache, range(2016, 2021), both, first_season=2012, quotas=QUOTAS, store=store
        )
    assert summarize(bt, "oracle").mse == 0.0
    assert summarize(bt, "oracle").top_hit == 1.0
    cmp = compare(bt, "oracle", "three_year", resamples=200)
    assert cmp.diff.mean < 0
    assert passes(cmp)
    assert not passes(compare(bt, "three_year", "oracle", resamples=200))


def test_projectors_only_ever_see_past_seasons(tmp_path: Path) -> None:
    seen: list[tuple[int, int]] = []

    class Spy:
        name = "spy"

        def project(self, asof: AsOfData, candidates: Sequence[Candidate]) -> dict[str, Projection]:
            seen.append((asof.season, max(w.season for w in asof.history)))
            assert all(s.season == asof.season for s in asof.schedule)
            return baselines()["last_year"].project(asof, candidates)

    with world(tmp_path, seasons=range(2012, 2018)) as cache:
        run_backtest(cache, [2015, 2016, 2017], {"spy": Spy()}, first_season=2012, quotas=QUOTAS)
    assert seen == [(2015, 2014), (2016, 2015), (2017, 2016)]


def test_the_store_parses_each_season_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with world(tmp_path, seasons=range(2012, 2018)) as cache:
        calls: list[int | None] = []
        real = Cache.rows

        def counting(self: Cache, table: str, season: int | None = None):  # type: ignore[no-untyped-def]
            if table == "player_stats":
                calls.append(season)
            return real(self, table, season)

        monkeypatch.setattr(Cache, "rows", counting)
        run_backtest(
            cache,
            [2015, 2016, 2017],
            {"l": baselines()["last_year"]},
            first_season=2012,
            quotas=QUOTAS,
        )
    assert sorted(c for c in calls if c is not None) == [
        2012,
        2013,
        2014,
        2015,
        2016,
        2017,
    ]  # history once + 2017 answer key... each once


def test_a_projector_that_skips_players_is_refused(tmp_path: Path) -> None:
    class Lazy:
        name = "lazy"

        def project(self, asof: AsOfData, candidates: Sequence[Candidate]) -> dict[str, Projection]:
            return {}

    with (
        world(tmp_path, seasons=range(2012, 2016)) as cache,
        pytest.raises(ValueError, match="no projection for"),
    ):
        run_backtest(cache, [2015], {"lazy": Lazy()}, first_season=2012, quotas=QUOTAS)


def test_run_backtest_input_checks(tmp_path: Path) -> None:
    with world(tmp_path, seasons=range(2012, 2015)) as cache:
        with pytest.raises(ValueError, match="unknown scoring"):
            run_backtest(cache, [2014], baselines(), first_season=2012, scoring="zzz")
        with pytest.raises(ValueError, match="no projectors"):
            run_backtest(cache, [2014], {}, first_season=2012)


def test_scorings_differ(tmp_path: Path) -> None:
    with world(tmp_path, seasons=range(2012, 2016)) as cache:
        ppr = run_backtest(
            cache, [2015], {"l": baselines()["last_year"]}, first_season=2012, quotas=QUOTAS
        )
        std = run_backtest(
            cache,
            [2015],
            {"l": baselines()["last_year"]},
            first_season=2012,
            quotas=QUOTAS,
            scoring="std",
        )
    assert sum(r.actual for r in std.rows["l"]) == pytest.approx(
        0.8 * sum(r.actual for r in ppr.rows["l"]), rel=1e-3
    )


def test_week1_mode_runs(tmp_path: Path) -> None:
    from ontheclock.nflverse.cache import NflverseError

    with world(tmp_path, seasons=range(2012, 2015)) as cache, pytest.raises(NflverseError):
        # no weekly_rosters table fetched in the made-up world: refused, not silently thin
        run_backtest(cache, [2014], baselines(), first_season=2012, team_mode=TeamMode.WEEK1_ROSTER)


def test_shuffle_keeps_positions_and_changes_owners() -> None:
    weeks = [
        PlayerWeek(f"p{i}", "n", "RB" if i < 5 else "WR", 2020, 1, "A", "B", {"x": float(i)})
        for i in range(10)
    ]
    asof = AsOfData(
        2021,
        __import__("datetime").date(2021, 8, 20),
        TeamMode.PRIOR_TEAM,
        tuple(weeks),
        (),
        (),
        (),
        {},
        {},
    )
    out = shuffled_history(asof, random.Random("x"))  # noqa: S311
    assert sorted(w.stats["x"] for w in out.history) == sorted(w.stats["x"] for w in weeks)
    moved = [
        (a.player_id, b.player_id)
        for a, b in zip(weeks, out.history, strict=True)
        if a.player_id != b.player_id
    ]
    assert moved
    for before, after in zip(weeks, out.history, strict=True):
        assert (int(before.player_id[1:]) < 5) == (
            int(after.player_id[1:]) < 5
        )  # same position pool


def _backtest(rows_by_model: dict[str, list[Row]], seasons: tuple[int, ...] = (2020,)) -> Backtest:
    return Backtest(
        "ppr", seasons, TeamMode.PRIOR_TEAM, False, {k: tuple(v) for k, v in rows_by_model.items()}
    )


def _row(
    pid: str, pred: float, actual: float, pos: str = "RB", season: int = 2020, team: str = "A"
) -> Row:
    return Row(season, pid, pos, team, False, pred, actual, 15.0, 15)


def test_summarize_by_hand() -> None:
    rows = [_row("a", 10, 12), _row("b", 20, 18), _row("c", 5, 5), _row("d", 1, 0)]
    s = summarize(_backtest({"m": rows}), "m")
    assert s.n == 4
    assert s.mse == pytest.approx((4 + 4 + 0 + 1) / 4)
    assert s.mae == pytest.approx((2 + 2 + 0 + 1) / 4)
    assert s.spearman == pytest.approx(1.0)
    assert s.top_hit == 1.0  # the RB top tier is 24, larger than the group: all of them
    only_wr = summarize(_backtest({"m": [*rows, _row("w", 3, 3, "WR")]}), "m", "WR")
    assert only_wr.n == 1
    with pytest.raises(ValueError, match="no rows"):
        summarize(_backtest({"m": rows}), "m", "QB")


def test_top_hit_counts_the_overlap() -> None:
    # p0..p3 really scored the most; the model's top 24 are p24..p47
    rows = [_row(f"p{i}", float(i), 100.0 if i < 4 else float(i)) for i in range(48)]
    s = summarize(_backtest({"m": rows}), "m", "RB")
    # real top 24 = p0..p3 and p28..p47; predicted top 24 = p24..p47: 20 in common
    assert s.top_hit == pytest.approx(20 / 24)


def test_compare_pairs_and_counts_seasons() -> None:
    good = [_row("a", 10, 10, season=2019, team="X"), _row("b", 5, 5, season=2020, team="Y")]
    bad = [_row("a", 14, 10, season=2019, team="X"), _row("b", 2, 5, season=2020, team="Y")]
    bt = _backtest({"good": good, "bad": bad}, (2019, 2020))
    cmp = compare(bt, "good", "bad", resamples=50)
    assert cmp.diff.mean == pytest.approx(-(16 + 9) / 2)
    assert (cmp.seasons_better, cmp.seasons) == (2, 2)
    reverse = compare(bt, "bad", "good", resamples=50)
    assert reverse.seasons_better == 0
    mismatched = _backtest({"a": good, "b": bad[:1]}, (2019, 2020))
    with pytest.raises(ValueError, match="same players"):
        compare(mismatched, "a", "b")


def _comparison(high: float, better: int, seasons: int = 11) -> Comparison:
    return Comparison("m", "b", None, Estimate(-1.0, -2.0, high, 100, 20), better, seasons)


@pytest.mark.parametrize(
    ("high", "better", "expected"),
    [(-0.1, 8, True), (-0.1, 11, True), (-0.1, 7, False), (0.1, 11, False), (0.0, 11, False)],
)
def test_pass_rule(high: float, better: int, expected: bool) -> None:
    assert passes(_comparison(high, better)) is expected


def test_pass_rule_with_nan_interval_and_fewer_seasons() -> None:
    assert not passes(Comparison("m", "b", None, Estimate(-1, math.nan, math.nan, 5, 1), 11, 11))
    assert passes(_comparison(-0.1, 3, seasons=4))  # ceil(8/11 * 4) = 3
    assert not passes(_comparison(-0.1, 2, seasons=4))


# ------------------------------------------------------------ review fixes (PR 439)


def test_rookie_means_ignore_draft_classes_from_before_the_history(tmp_path: Path) -> None:
    from ontheclock.projection.baselines import _Rookies

    with world(tmp_path / "a", seasons=range(2012, 2017)) as cache:
        clean = _Rookies(build_asof(cache, 2016, first_season=2012)).mean
    with world(tmp_path / "b", seasons=range(2012, 2017), old_classes=True) as cache:
        asof = build_asof(cache, 2016, first_season=2012)
        old = _Rookies(asof).mean
        assert any(p.season < 2012 for p in asof.draft)
    assert old == clean
    assert all(p.points["ppr"] > 20 for p in old.values())  # not dragged toward zero


def test_a_draft_pick_of_the_projected_season_is_not_a_past_class(tmp_path: Path) -> None:
    from ontheclock.projection.baselines import _Rookies

    with world(tmp_path, seasons=range(2012, 2017)) as cache:
        asof = build_asof(cache, 2016, first_season=2012)
    assert any(p.season == 2016 for p in asof.draft)
    without = dataclasses.replace(asof, draft=tuple(p for p in asof.draft if p.season < 2016))
    assert _Rookies(asof).mean == _Rookies(without).mean  # the 2016 class has no line yet


def test_bias_report_and_gate() -> None:
    from ontheclock.projection.harness import MIN_BIAS_ROWS, bias_report, biased

    rows = [
        Row(2020, f"r{i}", "RB", "A", True, 20.0, 100.0, 15.0, 15) for i in range(MIN_BIAS_ROWS)
    ] + [Row(2020, f"v{i}", "RB", "A", False, 150.0, 100.0, 15.0, 15) for i in range(MIN_BIAS_ROWS)]
    bt = _backtest({"m": rows})
    report = {(b.position, b.rookie): b for b in bias_report(bt, "m")}
    assert report[("RB", True)].mean_error == pytest.approx(-80.0)
    assert report[("RB", False)].mean_error == pytest.approx(50.0)
    assert report[("RB", True)].relative == pytest.approx(-0.8)
    flagged = biased(list(report.values()))
    assert [(b.position, b.rookie) for b in flagged] == [("RB", True)]  # veterans not gated
    few = _backtest({"m": rows[: MIN_BIAS_ROWS - 1]})
    assert biased(bias_report(few, "m")) == []  # too few rows to judge


def test_the_real_season_is_read_after_every_projector(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ontheclock.projection import harness

    order: list[str] = []
    real = actuals

    def spy(store: SeasonStore, season: int) -> dict[str, SeasonLine]:
        order.append("truth")
        return real(store, season)

    monkeypatch.setattr(harness, "actuals", spy)

    class Spy:
        name = "spy"

        def project(self, asof: AsOfData, candidates: Sequence[Candidate]) -> dict[str, Projection]:
            order.append("project")
            return baselines()["last_year"].project(asof, candidates)

    with world(tmp_path, seasons=range(2012, 2016)) as cache:
        run_backtest(cache, [2015], {"a": Spy(), "b": Spy()}, first_season=2012, quotas=QUOTAS)
    assert order == ["project", "project", "truth"]


def test_one_projector_cannot_change_what_the_next_sees(tmp_path: Path) -> None:
    seen: list[int] = []

    class Vandal:
        name = "vandal"

        def project(self, asof: AsOfData, candidates: Sequence[Candidate]) -> dict[str, Projection]:
            seen.append(len(asof.teams))
            asof.teams.clear()  # type: ignore[attr-defined]
            asof.ids.clear()  # type: ignore[attr-defined]
            return baselines()["last_year"].project(asof, candidates)

    with world(tmp_path, seasons=range(2012, 2016)) as cache:
        run_backtest(
            cache, [2015], {"a": Vandal(), "b": Vandal()}, first_season=2012, quotas=QUOTAS
        )
    assert seen[0] == seen[1] > 0


@pytest.mark.parametrize(
    ("points", "games", "message"),
    [
        ({"ppr": 1.0}, 10.0, "no half points"),
        ({"ppr": math.nan, "half": 1.0, "std": 1.0}, 10.0, "non-finite"),
        ({"ppr": math.inf, "half": 1.0, "std": 1.0}, 10.0, "non-finite"),
        ({"ppr": 1.0, "half": 1.0, "std": 1.0}, -1.0, "invalid games"),
        ({"ppr": 1.0, "half": 1.0, "std": 1.0}, math.nan, "invalid games"),
    ],
)
def test_bad_projector_output_names_the_model_and_player(
    tmp_path: Path, points: dict[str, float], games: float, message: str
) -> None:
    from ontheclock.projection.actuals import SCORINGS

    assert set(SCORINGS) == {"ppr", "half", "std"}

    class Bad:
        name = "bad"

        def project(self, asof: AsOfData, candidates: Sequence[Candidate]) -> dict[str, Projection]:
            return {c.player_id: Projection(dict(points), games) for c in candidates}

    with (
        world(tmp_path, seasons=range(2012, 2016)) as cache,
        pytest.raises(ValueError, match=f"bad gave .*{message}"),
    ):
        run_backtest(cache, [2015], {"bad": Bad()}, first_season=2012, quotas=QUOTAS)


def test_shuffle_is_a_derangement_over_recent_players_and_leaves_retired_alone() -> None:
    def week(pid: str, season: int, pos: str = "RB") -> PlayerWeek:
        return PlayerWeek(pid, "n", pos, season, 1, "A", "B", {"x": 1.0})

    weeks = [week(f"r{i}", 2020) for i in range(6)] + [week("old", 2015), week("w0", 2020, "WR")]
    asof = AsOfData(
        2021, __import__("datetime").date(2021, 8, 20), TeamMode.PRIOR_TEAM,
        tuple(weeks), (), (), (), {}, {},
    )  # fmt: skip
    for seed in range(20):
        out = shuffled_history(asof, random.Random(seed))  # noqa: S311
        mapping = {a.player_id: b.player_id for a, b in zip(weeks, out.history, strict=True)}
        assert all(mapping[f"r{i}"] != f"r{i}" for i in range(6))  # nobody keeps their own
        assert {mapping[f"r{i}"] for i in range(6)} == {f"r{i}" for i in range(6)}
        assert mapping["old"] == "old"  # retired: outside the pool
        assert mapping["w0"] == "w0"  # a pool of one cannot be deranged; it is left alone


def test_a_tied_season_does_not_count_as_won(tmp_path: Path) -> None:
    rows = [_row(f"p{i}", 10.0, 10.0, season=2020) for i in range(4)]
    rows += [_row(f"q{i}", 10.0, 10.0, season=2021) for i in range(4)]
    bt = _backtest({"a": rows, "b": rows}, seasons=(2020, 2021))
    c = compare(bt, "a", "b", resamples=50)
    assert c.seasons_better == 0


def test_pass_prints_on_the_pooled_row_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from ontheclock.cli import main
    from ontheclock.projection import cli as projection_cli

    monkeypatch.setattr(projection_cli, "passes", lambda _c: True)
    with world(tmp_path / "d", seasons=range(2012, 2016)):
        code = main(
            ["projection", "backtest", "--data", str(tmp_path / "d"), "--seasons", "2015",
             "--first-season", "2012", "--resamples", "20"]
        )  # fmt: skip
    text = capsys.readouterr().out
    assert code in (0, 1)
    lines = [ln for ln in text.splitlines() if ln.endswith("PASS")]
    assert lines
    assert all(" all " in ln for ln in lines)


def test_shrunk_factor_uses_only_earlier_seasons(tmp_path: Path) -> None:
    from ontheclock.projection.baselines import Shrunk

    with world(tmp_path, seasons=range(2012, 2019), noise=9.0) as cache:
        asof = build_asof(cache, 2016, first_season=2012)
    factors = Shrunk().factors(asof)
    assert set(factors) == {"QB", "RB", "WR", "TE"}
    assert all(0.5 < f < 1.5 for f in factors.values())
    # a season at or after S must not matter, even if it were somehow present
    wild = tuple(
        dataclasses.replace(w, season=2016, stats={k: v * 50 for k, v in w.stats.items()})
        for w in asof.history
        if w.season == 2015
    )
    tainted = dataclasses.replace(asof, history=asof.history + wild)
    assert Shrunk().factors(tainted) == factors
    # and it needs history: with one season there is nothing to fit, so the factor is 1
    one = dataclasses.replace(asof, history=tuple(w for w in asof.history if w.season == 2015))
    assert Shrunk().factors(one) == {}


def test_shrunk_is_last_year_times_the_position_factor_and_leaves_rookies_alone(
    tmp_path: Path,
) -> None:
    from ontheclock.projection.baselines import Shrunk

    with world(tmp_path, seasons=range(2012, 2018), noise=9.0) as cache:
        asof = build_asof(cache, 2017, first_season=2012)
    people = population(asof, QUOTAS)
    last = baselines()["last_year"].project(asof, people)
    shrunk = Shrunk().project(asof, people)
    factors = Shrunk().factors(asof)
    assert factors
    for c in people:
        want = 1.0 if c.rookie else factors[c.position]
        assert shrunk[c.player_id].points["ppr"] == pytest.approx(
            last[c.player_id].points["ppr"] * want
        )
        assert shrunk[c.player_id].games == last[c.player_id].games


def test_strongest_uses_the_first_half_of_the_test_seasons_only() -> None:
    from ontheclock.projection.harness import strongest

    def rows(first: float, second: float) -> list[Row]:
        return [
            _row("p", 10.0 + first, 10.0, season=2020),
            _row("p", 10.0 + second, 10.0, season=2021),
        ]

    bt = _backtest({"a": rows(1, 9), "b": rows(2, 0)}, seasons=(2020, 2021))
    assert strongest(bt) == "a"  # b is better in the second half, which is not looked at
    assert strongest(bt, ["b"]) == "b"
    with pytest.raises(ValueError, match="no models"):
        strongest(_backtest({}), [])


def test_the_age_factor_skips_a_bucket_whose_earlier_rate_is_zero() -> None:
    from ontheclock.projection.baselines import AgeCurve

    def weeks(pid: str, year: int, pts: float) -> list[PlayerWeek]:
        return [
            PlayerWeek(
                pid,
                "n",
                "RB",
                year,
                w,
                "A",
                "B",
                {"fantasy_points_ppr": pts, "fantasy_points": pts},
            )
            for w in range(1, 9)
        ]

    history = tuple(weeks("z", 2019, 0.0) + weeks("z", 2020, 5.0))
    from ontheclock.projection.asof import PlayerId

    asof = AsOfData(
        2021, __import__("datetime").date(2021, 8, 20), TeamMode.PRIOR_TEAM, history, (), (), (),
        {"z": PlayerId("z", "z", "RB", "1995-01-01", "", "")}, {},
    )  # fmt: skip
    assert AgeCurve()._fit(asof) == {}  # nothing to divide by


# ------------------------------------------------ round 3 pins (PR 439)


def _hand_asof(
    weeks: dict[tuple[str, int], float], draft: tuple[DraftPick, ...] = (), season: int = 2021
) -> AsOfData:
    """RB players with eight games a season at the given points per game."""
    history = tuple(
        PlayerWeek(
            pid, pid, "RB", year, week, "A", "B", {"fantasy_points_ppr": ppg, "fantasy_points": ppg}
        )
        for (pid, year), ppg in weeks.items()
        for week in range(1, 9)
    )
    return AsOfData(
        season, __import__("datetime").date(season, 8, 20), TeamMode.PRIOR_TEAM,
        history, (), (), draft, {}, {},
    )  # fmt: skip


def test_the_fit_leaves_out_the_rookie_class_of_the_year_it_projects() -> None:
    from ontheclock.projection.baselines import Shrunk

    weeks: dict[tuple[str, int], float] = {}
    for pid in ("v0", "v1", "v2", "v3"):
        weeks[(pid, 2018)] = 10.0
        weeks[(pid, 2019)] = 20.0 if pid == "v0" else 10.0
        weeks[(pid, 2020)] = 10.0
    plain = Shrunk().factors(_hand_asof(weeks))
    # v0 is drafted in 2019: a rookie that year, so not one of that year's veterans
    pick = DraftPick(2019, 1, 1, "A", "v0", "RB", "v0")
    flagged = Shrunk().factors(_hand_asof(weeks, (pick,)))
    assert flagged["RB"] < plain["RB"]  # v0's 2x jump no longer inflates the factor


def test_the_population_looks_back_two_seasons_only() -> None:
    weeks = {("old", 2018): 40.0, ("a", 2019): 10.0, ("b", 2020): 10.0}  # old: only S-3
    ids = {c.player_id for c in population(_hand_asof(weeks))}
    assert ids == {"a", "b"}


@pytest.mark.parametrize(("n_seasons", "looked_at"), [(2, 1), (3, 1), (4, 2), (5, 2)])
def test_strongest_looks_at_exactly_the_first_half(n_seasons: int, looked_at: int) -> None:
    from ontheclock.projection.harness import strongest

    seasons = tuple(range(2020, 2020 + n_seasons))

    def rows(errors: list[float]) -> list[Row]:
        return [_row("p", 10.0 + e, 10.0, season=y) for y, e in zip(seasons, errors, strict=True)]

    # a is better exactly on the first ``looked_at`` seasons, b on the rest
    a = rows([1.0] * looked_at + [9.0] * (n_seasons - looked_at))
    b = rows([2.0] * looked_at + [0.0] * (n_seasons - looked_at))
    assert strongest(_backtest({"a": a, "b": b}, seasons=seasons)) == "a"
    a2 = rows([1.0] * (looked_at + 1) + [9.0] * (n_seasons - looked_at - 1))
    b2 = rows([2.0] * (looked_at + 1) + [0.0] * (n_seasons - looked_at - 1))
    if looked_at + 1 < n_seasons:  # the next season is already in the second half
        assert strongest(_backtest({"a": a2, "b": b2}, seasons=seasons)) == "a"


def test_the_bias_gate_lets_exactly_a_quarter_through() -> None:
    from ontheclock.projection.harness import MIN_BIAS_ROWS, biased

    def groups(error: float) -> list[Bias]:
        return [Bias("RB", True, MIN_BIAS_ROWS, 100.0, error)]

    assert biased(groups(25.0)) == []
    assert biased(groups(-25.0)) == []
    assert biased(groups(25.01)) != []
    assert biased(groups(-25.01)) != []
    assert biased([Bias("RB", True, MIN_BIAS_ROWS - 1, 100.0, 90.0)]) == []
    assert biased([Bias("RB", True, MIN_BIAS_ROWS, 0.0, 1.0)]) != []  # no level to judge by


def test_the_placebo_pool_is_the_last_three_seasons() -> None:
    def week(pid: str, season: int) -> PlayerWeek:
        return PlayerWeek(pid, "n", "RB", season, 1, "A", "B", {"x": 1.0})

    ids = ["r0", "r1", "t0", "t1"]
    weeks = [week(p, 2020) for p in ids[:2]] + [week(p, 2018) for p in ids[2:]] + [week("u0", 2017)]
    asof = AsOfData(
        2021, __import__("datetime").date(2021, 8, 20), TeamMode.PRIOR_TEAM,
        tuple(weeks), (), (), (), {}, {},
    )  # fmt: skip
    for seed in range(10):
        out = shuffled_history(asof, random.Random(seed))  # noqa: S311
        mapping = {a.player_id: b.player_id for a, b in zip(weeks, out.history, strict=True)}
        assert all(mapping[p] != p for p in ids)  # S-1 and S-3 players are shuffled
        assert mapping["u0"] == "u0"  # last played S-4: outside the pool


def test_json_passes_flag_is_true_on_the_pooled_row_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    from ontheclock.cli import main
    from ontheclock.projection import cli as projection_cli

    monkeypatch.setattr(projection_cli, "passes", lambda _c: True)
    out = tmp_path / "r.json"
    with world(tmp_path / "d", seasons=range(2012, 2016)):
        main(
            ["projection", "backtest", "--data", str(tmp_path / "d"), "--seasons", "2015",
             "--first-season", "2012", "--resamples", "20", "--out", str(out)]
        )  # fmt: skip
    flags = {(c["position"], c["passes"]) for c in json.loads(out.read_text())["comparisons"]}
    assert ("all", True) in flags
    assert ("RB", False) in flags
    assert ("all", False) not in flags
    assert ("RB", True) not in flags


def test_passes_against_strongest_uses_the_pooled_row_and_the_other_models() -> None:
    from ontheclock.projection.harness import passes_against_strongest

    seasons = tuple(range(2010, 2021))

    def rows(error: float) -> list[Row]:
        return [
            _row(f"p{i}", 10.0 + error, 10.0, season=y, team=f"T{i % 5}")
            for y in seasons
            for i in range(20)
        ]

    bt = _backtest({"good": rows(0.0), "ok": rows(3.0), "bad": rows(6.0)}, seasons=seasons)
    assert passes_against_strongest(bt, "good", resamples=50)
    assert not passes_against_strongest(bt, "bad", resamples=50)
    with pytest.raises(ValueError, match="at least one baseline"):
        passes_against_strongest(_backtest({"only": rows(0.0)}, seasons=seasons), "only")
    with pytest.raises(ValueError, match="at least one baseline"):
        passes_against_strongest(bt, "missing")


def test_compare_can_keep_rookies_or_veterans_only() -> None:
    def rows(error: float) -> list[Row]:
        return [
            Row(2020, "vet", "RB", "A", False, 10.0 + error, 10.0, 15.0, 15),
            Row(2020, "rook", "RB", "B", True, 10.0 + 2 * error, 10.0, 15.0, 15),
        ]

    bt = _backtest({"m": rows(1.0), "b": rows(0.0)})
    assert compare(bt, "m", "b", resamples=20).diff.mean == pytest.approx((1 + 4) / 2)
    vets = compare(bt, "m", "b", rookie=False, resamples=20)
    rooks = compare(bt, "m", "b", rookie=True, resamples=20)
    assert vets.diff.mean == pytest.approx(1.0)
    assert vets.rookie is False
    assert rooks.diff.mean == pytest.approx(4.0)
    assert rooks.rookie is True
