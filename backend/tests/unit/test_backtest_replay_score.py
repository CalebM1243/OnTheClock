"""The season replay score (``--lineups replay``): known answers for lineups that follow
the season's results (:class:`ontheclock.backtest.scoring.ReplayLeague`)."""

from __future__ import annotations

import numpy as np
import pytest

from ontheclock import sealed
from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.backtest.run import (
    ACTUAL,
    ADP,
    ADVICE_NO_ODDS,
    BacktestConfig,
    run_backtest,
)
from ontheclock.backtest.scoring import (
    REPLAY_PICKUP_WEIGHT,
    ReplayLeague,
    ReplaySeason,
    chosen_lineup,
    replay_estimates,
)
from ontheclock.domain.enums import Position, RosterSlot
from tests import backtest_helpers as h
from tests.unit.test_backtest import LIGHT
from tests.unit.test_backtest_luck import drafts, weekly_season

RB, WR, QB, TE, K = Position.RB, Position.WR, Position.QB, Position.TE, Position.K
ONE_RB = {RosterSlot.RB: 1, RosterSlot.BENCH: 2}
OWN = 1 - REPLAY_PICKUP_WEIGHT


@pytest.fixture(autouse=True)
def _no_seal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sealed, "SEAL_SHARE", 0.0)


def a_season(
    weeks: list[dict[str, float]], projected: dict[str, float], positions: dict[str, Position]
) -> ReplaySeason:
    return ReplaySeason.build(weeks, positions, projected)


def scores(
    season: ReplaySeason,
    roster: list[str],
    slots: dict[RosterSlot, int] = ONE_RB,
    taken: frozenset[str] = frozenset(),
) -> list[float]:
    return ReplayLeague(season, slots, taken).team_weeks(roster)


def test_a_bench_player_who_breaks_out_starts_from_the_next_week() -> None:
    weeks = [{"star": 10.0, "bench": 1.0} for _ in range(5)]
    weeks[2] = {"star": 10.0, "bench": 100.0}
    weeks[3] = {"star": 3.0, "bench": 40.0}
    season = a_season(weeks, {"star": 170.0, "bench": 17.0}, {"star": RB, "bench": RB})
    got = scores(season, ["star", "bench"], taken=frozenset({"star", "bench"}))
    # Week 3's 100 is not known when week 3's lineup is set.
    assert got[:4] == pytest.approx([10.0, 10.0, 10.0, 40.0])


def test_the_estimate_counts_the_projection_as_a_positions_number_of_games() -> None:
    weeks = [{p: 20.0 for p in "qrwtk"} for _ in range(2)]
    positions = dict(zip("qrwtk", (QB, RB, WR, TE, K), strict=True))
    season = a_season(weeks, {p: 170.0 for p in "qrwtk"}, positions)
    second = dict(
        zip(season.ids, replay_estimates(season, season.points, season.played)[1], strict=True)
    )
    for p, games in zip("qrwtk", (10, 4, 6, 8, 8), strict=True):
        assert second[p] == pytest.approx((games * 10.0 + 20.0) / (games + 1))


def test_a_result_never_changes_what_was_expected_before_it() -> None:
    rng = np.random.default_rng(3)
    ids = [f"p{i}" for i in range(12)]
    weeks = [{p: float(rng.integers(0, 30)) for p in ids if rng.random() < 0.8} for _ in range(8)]
    projected = {p: 100.0 + i for i, p in enumerate(ids)}
    positions = dict.fromkeys(ids, RB)

    def expected(season: ReplaySeason) -> np.ndarray:
        return replay_estimates(season, season.points, season.played)

    before = expected(a_season(weeks, projected, positions))
    for changed in range(8):
        later = [
            {p: v * 7 + 1 for p, v in week.items()} if w >= changed else week
            for w, week in enumerate(weeks)
        ]
        after = expected(a_season(later, projected, positions))
        assert np.array_equal(before[: changed + 1], after[: changed + 1])


def test_a_bye_is_filled_from_the_wire_and_a_taken_player_never_is() -> None:
    weeks = [{"theirs": 30.0, "free": 8.0}, {"mine": 12.0, "theirs": 30.0, "free": 8.0}]
    season = a_season(
        weeks, {"mine": 170.0, "theirs": 340.0, "free": 85.0}, dict.fromkeys(
            ("mine", "theirs", "free"), RB
        )
    )  # fmt: skip
    # "theirs" is the real manager's: better than anyone, and never to be had.
    assert scores(season, ["mine"], taken=frozenset({"mine", "theirs"})) == pytest.approx(
        [8.0, 12.0]
    )


def test_a_free_agent_replaces_a_weaker_starter_only_in_one_reading() -> None:
    weeks = [{"mine": 4.0, "free": 9.0}]
    season = a_season(weeks, {"mine": 85.0, "free": 170.0}, {"mine": RB, "free": RB})
    assert scores(season, ["mine"]) == pytest.approx([OWN * 4.0 + REPLAY_PICKUP_WEIGHT * 9.0])
    # On the roster already, he is not also picked up.
    assert scores(season, ["mine", "free"]) == pytest.approx([9.0])


def test_a_player_nobody_projected_can_be_picked_up_once_he_has_scored() -> None:
    weeks = [{"gem": 20.0}, {"gem": 25.0}]
    season = a_season(weeks, {}, {"gem": RB})
    assert scores(season, []) == pytest.approx([0.0, 25.0])


def test_a_league_without_a_kicker_slot_starts_no_kicker() -> None:
    weeks = [{"rb": 5.0, "k": 15.0, "freek": 12.0}]
    season = a_season(
        weeks, {"rb": 170.0, "k": 170.0, "freek": 170.0}, {"rb": RB, "k": K, "freek": K}
    )
    assert scores(season, ["rb", "k"]) == pytest.approx([5.0])
    both = {RosterSlot.RB: 1, RosterSlot.K: 1}
    assert scores(season, ["rb", "k"], both) == pytest.approx([20.0])


def test_a_player_of_unknown_position_is_left_out() -> None:
    season = ReplaySeason.build([{"who": 5.0, "rb": 1.0}], {"rb": RB, "who": None}, {"rb": 17.0})
    assert season.ids == ("rb",)
    assert scores(season, ["rb", "who"]) == pytest.approx([1.0])


@pytest.mark.parametrize(
    "slots",
    [
        {RosterSlot.QB: 1, RosterSlot.RB: 2, RosterSlot.WR: 2, RosterSlot.FLEX: 1},
        {RosterSlot.RB: 1, RosterSlot.FLEX: 2, RosterSlot.SUPER_FLEX: 1, RosterSlot.TE: 1},
        {RosterSlot.WRRB_FLEX: 1, RosterSlot.REC_FLEX: 1, RosterSlot.RB: 1},
    ],
)
def test_the_quick_seating_is_as_good_as_the_exact_one(slots: dict[RosterSlot, int]) -> None:
    rng = np.random.default_rng(5)
    kinds = (QB, RB, WR, TE)
    for _ in range(200):
        positions = {f"p{i}": kinds[int(rng.integers(0, 4))] for i in range(9)}
        season = a_season([dict.fromkeys(positions, 1.0)], {}, positions)
        league = ReplayLeague(season, slots, frozenset())
        pool = list(range(len(season.ids)))
        worth = [float(rng.random()) + 0.01 for _ in pool]
        exact = chosen_lineup(
            slots, [(season.positions[i], v) for i, v in zip(pool, worth, strict=True)]
        )
        quick = league._lineup(pool, worth)
        assert sum(worth[j] for j in quick) == pytest.approx(sum(worth[j] for j in exact))


def test_a_dealt_league_swaps_results_and_keeps_each_players_projection() -> None:
    weeks = [{"a": 1.0}, {"a": 2.0, "b": 30.0}]
    season = a_season(weeks, {"a": 340.0, "b": 17.0}, {"a": RB, "b": RB})
    assert season.columns({"a": "b", "b": "a", "gone": "a"}) == [1, 0]
    league = ReplayLeague(season, ONE_RB, frozenset({"a", "b"}))
    world = league.dealt({"a": "b", "b": "a"})
    # a now misses week 1 and has b's 30 in week 2; b has a's weeks.
    assert world.team_weeks(["a"]) == pytest.approx([0.0, 30.0])
    assert world.team_weeks(["b"]) == pytest.approx([1.0, 2.0])
    assert league.team_weeks(["a"]) == pytest.approx([1.0, 2.0])  # the real one stays


def test_weekly_stats_give_positions_to_players_nobody_projected() -> None:
    data = weekly_season()
    row = h._row(999, 7.0, adp=False)
    data.weekly = [[*data.weekly[0], *STAT_ROWS.validate_python([row])], *data.weekly[1:]]
    season = data.replay_season(1.0, 0.0)
    assert "p999" in season.ids
    assert data.replay_season(1.0, 0.0) is season


def test_a_run_scores_with_the_replay_and_gives_both_ranges() -> None:
    config = BacktestConfig(
        strategies=(ADVICE_NO_ODDS, ADP, ACTUAL),
        weeks=("2025-W35", "2025-W35"),
        lineups="replay",
        bootstrap=100,
        season_worlds=10,
        advice=LIGHT,
    )
    report = run_backtest(drafts(), weekly_season(), config)
    assert "lineups by estimates that follow the season" in report.scoring
    assert report.overall is not None
    assert all(c.season_low is not None for c in report.overall.comparisons)
    assert any(c.season_luck for c in report.overall.comparisons)
