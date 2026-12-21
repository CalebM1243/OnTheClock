from __future__ import annotations

import math
import random
from collections.abc import Sequence
from pathlib import Path

import pytest

from ontheclock.nflverse.cache import Cache
from ontheclock.projection.actuals import SeasonLine, season_lines
from ontheclock.projection.asof import AsOfData, PlayerWeek, SeasonStore, TeamMode, build_asof
from ontheclock.projection.baselines import (
    Candidate,
    Projection,
    baselines,
    games_share,
    population,
)
from ontheclock.projection.harness import (
    Backtest,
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
