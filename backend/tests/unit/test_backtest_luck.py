"""Season luck and whole-draft intervals: known answers for the worlds a backtest
rescores its rosters in (:mod:`ontheclock.backtest.luck`)."""

from __future__ import annotations

import numpy as np
import pytest

from ontheclock import sealed
from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.backtest import run as run_module
from ontheclock.backtest.cli import format_report
from ontheclock.backtest.dynasty import interval
from ontheclock.backtest.luck import DealtWeek, DealtWire, bootstrap_means, deal
from ontheclock.backtest.run import (
    ACTUAL,
    ADP,
    ADVICE_NO_ODDS,
    BacktestConfig,
    SeasonData,
    SeatResult,
    run_backtest,
)
from ontheclock.backtest.scoring import WireWeeks
from ontheclock.domain.enums import Position
from ontheclock.prediction.corpus import CorpusDraft
from tests import backtest_helpers as h
from tests.unit.test_backtest import LIGHT, season


@pytest.fixture(autouse=True)
def _no_seal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sealed, "SEAL_SHARE", 0.0)


def weekly_season(weeks: int = 3) -> SeasonData:
    """The made-up season with weekly stats: player ``p<n>`` sits out week ``n % 3``."""
    data = season()
    data.weekly = [
        STAT_ROWS.validate_python(
            [
                h._row(n, h.actual(n) / weeks, adp=False)
                for n in range(1, h.PLAYERS + 1)
                if n % weeks != w
            ]
        )
        for w in range(weeks)
    ]
    return data


def drafts() -> list[CorpusDraft]:
    return [*h.adp_drafts(), h.draft(draft_hash="t1"), h.draft(draft_hash="t2")]


def config(**changes: object) -> BacktestConfig:
    settings: dict[str, object] = {
        "strategies": (ADVICE_NO_ODDS, ADP, ACTUAL),
        "weeks": ("2025-W35", "2025-W35"),
        "lineups": "wire",
        "bootstrap": 200,
        "schedules": 0,
        "season_worlds": 20,
        "advice": LIGHT,
    }
    return BacktestConfig(**(settings | changes))  # type: ignore[arg-type]


def row(draft: str, **worlds: tuple[float, ...]) -> SeatResult:
    """A seat whose real points are the first world's."""
    points = {name: scores[0] for name, scores in worlds.items()}
    return SeatResult(
        draft=draft,
        week=None,
        bucket="ppr",
        teams=4,
        seat=1,
        points=points,
        rank=dict.fromkeys(points, 1.0),
        world_points=worlds,
    )


# ------------------------------------------------------------------- the deal


def test_a_deal_swaps_seasons_only_within_a_block_of_one_position() -> None:
    ranked = [[f"a{i}" for i in range(20)], [f"b{i}" for i in range(9)]]
    for seed in range(50):
        source = deal(ranked, np.random.default_rng(seed))
        assert sorted(source) == sorted(source.values())  # a permutation of who moved
        for mine, theirs in source.items():
            assert mine != theirs
            assert mine[0] == theirs[0]
            assert abs(int(mine[1:]) - int(theirs[1:])) < 6
    assert source == deal(ranked, np.random.default_rng(49))
    assert deal(ranked, np.random.default_rng(0), block=1) == {}


def test_a_player_takes_the_other_players_whole_season() -> None:
    weeks = ({"a": 1.0, "c": 3.0}, {"b": 2.0, "c": 4.0})
    source = {"a": "b", "b": "a"}
    one, two = (DealtWeek(week, source) for week in weeks)
    assert dict(one) == {"b": 1.0, "c": 3.0}  # a now sits out week 1, as b did
    assert dict(two) == {"a": 2.0, "c": 4.0}
    assert "a" not in one
    assert one.get("a", 0.0) == 0.0
    assert len(one) == 2
    wire = DealtWire({Position.RB: ["a", "b", "c"]}, one)
    assert {p: list(ids) for p, ids in wire.items()} == {Position.RB: ["b", "c"]}
    assert len(wire) == 1


def test_a_worlds_free_agents_are_the_ones_a_full_list_would_give() -> None:
    data = weekly_season()
    for world in data.worlds(5, 1, 1.0, 0.0):
        projected = {
            one.player_id.removeprefix("sleeper:"): one.points for one in data.baselines(1.0, 0.0)
        }
        positions = {p: one.position for p, one in data.players().items()}
        full = WireWeeks.build([dict(week) for week in world.weeks], positions, projected)
        for lazy, listed in zip(world.wire.by_week, full.by_week, strict=True):
            assert {p: list(ids) for p, ids in lazy.items() if list(lazy[p])} == listed


# ------------------------------------------------------------------ the ranges


def test_two_identical_strategies_have_no_season_luck() -> None:
    rows = [row(f"d{i}", a=(10.0, 20.0, 5.0), b=(10.0, 20.0, 5.0)) for i in range(3)]
    one = run_module._comparison("a", "b", rows, config(), np.random.default_rng(0))
    assert one is not None
    assert (one.season_luck, one.season_low, one.season_high) == (0.0, 0.0, 0.0)


def test_season_luck_and_the_range_in_any_season_are_as_worked_out_by_hand() -> None:
    # In 3 of 4 worlds first's player scores 8 more; the other draft never moves.
    rows = [
        row("d1", a=(8.0, 8.0, 8.0, 0.0), b=(0.0, 0.0, 0.0, 0.0)),
        row("d2", a=(0.0, 0.0, 0.0, 0.0), b=(0.0, 0.0, 0.0, 0.0)),
    ]
    one = run_module._comparison("a", "b", rows, config(), np.random.default_rng(0))
    assert one is not None
    assert one.season_luck == pytest.approx(np.std([4, 4, 4, 0], ddof=1))
    means = bootstrap_means([8.0, 0.0], ["d1", "d2"], samples=200, rng=np.random.default_rng(0))
    assert means is not None
    half = 1.96 * np.sqrt(4.0 + means.var())
    assert one.season_low == pytest.approx(4.0 - half, abs=0.01)
    assert one.season_high == pytest.approx(4.0 + half, abs=0.01)


def test_without_a_bootstrap_there_is_luck_but_no_range() -> None:
    rows = [row("d1", a=(1.0, 2.0), b=(0.0, 0.0))]
    one = run_module._comparison("a", "b", rows, config(), np.random.default_rng(0))
    assert one is not None
    assert one.season_luck is not None
    assert (one.low, one.season_low, one.season_high) == (None, None, None)


def test_extra_seats_of_a_draft_do_not_narrow_the_interval() -> None:
    once = [row(f"d{i}", a=(float(i * i),), b=(0.0,)) for i in range(6)]
    twice = [seat for one in once for seat in (one, one)]
    results = [
        run_module._comparison("a", "b", rows, config(), np.random.default_rng(0))
        for rows in (once, twice)
    ]
    assert results[0] is not None
    assert results[1] is not None
    assert (results[0].low, results[0].high) == (results[1].low, results[1].high)
    assert results[0].low != results[0].high


def test_the_dynasty_interval_still_resamples_whole_drafts() -> None:
    assert interval([], [], samples=10, seed=1) is None
    assert interval([1.0, 3.0], ["d", "d"], samples=10, seed=1) == (2.0, 2.0, 2.0)
    assert interval([1.0, 3.0], ["d", "e"], samples=0, seed=1) == (2.0, 2.0, 2.0)
    assert interval([1.0, 3.0], ["d", "e"], samples=500, seed=1) == (2.0, 1.0, 3.0)


# ------------------------------------------------------------------- in a run


def test_worlds_leave_the_real_results_and_picks_alone() -> None:
    plain = run_backtest(drafts(), weekly_season(), config(season_worlds=0))
    worlds = run_backtest(drafts(), weekly_season(), config())
    assert plain.overall is not None
    assert worlds.overall is not None
    for seat, again in zip(plain.seats, worlds.seats, strict=True):
        assert seat.world_points == {}
        assert {len(scores) for scores in again.world_points.values()} == {20}
        assert again.model_copy(update={"world_points": {}}) == seat
    for before, after in zip(plain.overall.comparisons, worlds.overall.comparisons, strict=True):
        assert (before.season_luck, before.season_low, before.season_high) == (None, None, None)
        assert (after.mean_points_gain, after.low) == (before.mean_points_gain, before.low)
        assert after.season_low is not None
        assert after.season_high is not None
        assert after.season_low <= after.mean_points_gain <= after.season_high
    assert any(c.season_luck for c in worlds.overall.comparisons)
    assert "world_points" not in worlds.model_dump_json()
    text = format_report(worlds)
    assert "[these drafts " in text
    assert "[any season " in text
    assert "any season" not in format_report(plain)


@pytest.mark.parametrize("lineups", ["projected", "wire", "replay"])
def test_a_world_that_deals_nothing_scores_as_the_real_season(
    monkeypatch: pytest.MonkeyPatch, lineups: str
) -> None:
    monkeypatch.setattr(run_module, "deal", lambda ranked, rng: {})
    report = run_backtest(drafts(), weekly_season(), config(season_worlds=2, lineups=lineups))
    for seat in report.seats:
        for name, scores in seat.world_points.items():
            assert scores == pytest.approx((seat.points[name],) * 2, abs=0.01)


def test_one_deal_per_world_serves_every_scoring_and_follows_the_seed() -> None:
    data = weekly_season()
    deals = data.deals(4, 7)
    assert data.deals(4, 7) is deals
    assert deals == weekly_season().deals(4, 7)
    assert deals != weekly_season().deals(4, 8)
    assert len(data.deals(2, 7)) == 2  # another count makes new ones
    for ppr, table in ((1.0, None), (0.0, None), (1.0, {"pts_std": 2.0})):
        real = data.actual(ppr, 0.0, table)
        for world, source in zip(data.worlds(4, 7, ppr, 0.0, table), data.deals(4, 7), strict=True):
            assert [dict(w) for w in world.weeks] == [dict(DealtWeek(w, source)) for w in real]


@pytest.mark.parametrize("changes", [{"lineups": "best"}, {"season_worlds": 0}])
def test_best_ball_or_no_worlds_give_no_season_range(changes: dict[str, object]) -> None:
    report = run_backtest(drafts(), weekly_season(), config(**changes))
    assert report.overall is not None
    assert all(c.season_luck is None for c in report.overall.comparisons)


def test_season_totals_give_no_season_range() -> None:
    report = run_backtest(drafts(), season(), config())
    assert report.overall is not None
    assert all(c.season_luck is None for c in report.overall.comparisons)


def test_the_number_of_worlds_is_bounded() -> None:
    assert BacktestConfig(season_worlds=500).season_worlds == 500
    for bad in (-1, 501):
        with pytest.raises(ValueError, match="season_worlds"):
            BacktestConfig(season_worlds=bad)


def test_swapping_two_players_gives_the_sd_of_how_often_it_happened() -> None:
    """``x`` scores 50 and ``y`` 0; a team holding only ``x`` loses 50 in every world
    that swaps them."""
    scores = []
    for u in range(400):
        source = deal([["x", "y"]], np.random.default_rng(u))
        scores.append(DealtWeek({"x": 50.0, "y": 0.0}, source)["x"])
    swapped = scores.count(0.0)
    assert 0.3 < swapped / 400 < 0.55  # 5 in 6 offsets keep them together, half swap
    rows = [row("d1", a=tuple(scores), b=(50.0,) * 400)]
    one = run_module._comparison("a", "b", rows, config(), np.random.default_rng(0))
    assert one is not None
    expected = 50.0 * np.sqrt(swapped * (400 - swapped) / (400 * 399))
    assert one.season_luck == pytest.approx(expected, abs=0.01)


def test_holding_a_whole_position_leaves_no_luck_from_it() -> None:
    week = {f"p{i}": float(i * i) for i in range(10)}
    ranked = [list(week)]
    for u in range(50):
        world = DealtWeek(week, deal(ranked, np.random.default_rng(u)))
        assert sum(world[p] for p in week) == sum(week.values())
