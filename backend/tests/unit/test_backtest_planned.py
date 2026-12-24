"""The ``advice-planned`` replay strategy (issue #1173): the advice put in the live
server's whole-draft planner order, on made-up drafts only."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from ontheclock.backtest import run as run_module
from ontheclock.backtest.pooled import format_pooled, most_helpful, pool
from ontheclock.backtest.replay import replay
from ontheclock.backtest.run import (
    ADP,
    ADVICE,
    ADVICE_NO_ODDS,
    ADVICE_PLANNED,
    BacktestConfig,
    BacktestReport,
    SeasonData,
    run_backtest,
)
from ontheclock.backtest.strategies import AdviceDrafter
from ontheclock.engine import DraftEngine
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.recommend.live import advise_draft
from ontheclock.sessions import planning as planning_module
from ontheclock.sessions.advice import ProjectionsUsed, ServedAdvice
from ontheclock.sessions.planning import PlanRequest, make_plan, reordered
from ontheclock.sessions.predictions import PlanningBasis
from tests import backtest_helpers as h
from tests.unit.test_backtest import LIGHT, by_adp, players, season

pytestmark = pytest.mark.timeout(300)


@pytest.fixture(autouse=True)
def _no_seal(monkeypatch: pytest.MonkeyPatch) -> None:
    from ontheclock import sealed

    monkeypatch.setattr(sealed, "SEAL_SHARE", 0.0)


def config(*strategies: str, seed: int = 2025) -> BacktestConfig:
    return BacktestConfig(
        weeks=("2025-W34", "2025-W36"),
        strategies=strategies,
        seats_per_draft=2,
        runs=40,
        bootstrap=50,
        advice=LIGHT,
        seed=seed,
    )


def drafts() -> list[CorpusDraft]:
    return [*h.adp_drafts(), h.draft(draft_hash="t1"), h.draft(draft_hash="t2")]


def one_draft_drafter(
    strategy: str = ADVICE_PLANNED,
) -> tuple[CorpusDraft, AdviceDrafter, SeasonData]:
    data = season(model=True)
    draft = h.draft(draft_hash="t1")
    table = data.book.table_for(draft)
    assert table is not None
    _, advice = run_module._drafter(strategy, draft, 1, data, config(strategy), by_adp(), table)
    assert advice is not None
    return draft, advice, data


def test_the_strategy_is_opt_in_and_the_default_set_is_unchanged() -> None:
    assert ADVICE_PLANNED not in run_module.STRATEGIES
    assert BacktestConfig().strategies == (ADVICE, ADVICE_NO_ODDS, ADP, run_module.ACTUAL)
    with pytest.raises(ValueError, match="unknown strategies"):
        BacktestConfig(strategies=("advice-plannd",))
    with pytest.raises(ValueError, match="auction"):
        BacktestConfig(strategies=(ADVICE_PLANNED,), auction="second")


def test_each_pick_is_what_the_served_plan_puts_first() -> None:
    """Every pick of the seat, recomputed from the board with the served code."""
    draft, advice, data = one_draft_drafter()
    assert advice.planned
    predictor = advice.predictor
    assert predictor is not None
    seen: list[tuple[str, str]] = []
    chose = advice.choose

    def checked(engine: DraftEngine, manager: str, gone: frozenset[str] = frozenset()):  # type: ignore[no-untyped-def]
        player = chose(engine, manager, gone)
        baselines = list(data.baselines(draft.ppr, draft.te_premium, draft.scoring_table))
        if gone:
            baselines = [b for b in baselines if b.player_id.removeprefix("sleeper:") not in gone]
        report = predictor.predict(engine, manager, rng=np.random.default_rng(0))
        todays = advise_draft(engine, manager, baselines, report=report, settings=LIGHT)
        served = ServedAdvice(
            advice=todays,
            projections=ProjectionsUsed(
                season=None,
                source=None,
                as_of=None,
                players=len(baselines),
                rules_not_applied={},
                standard_stats_unpaid=(),
            ),
        )
        plan = make_plan(
            PlanRequest(
                engine=engine.copy(),
                manager_id=manager,
                baselines=lambda: baselines,
                findings=(),
                report=report,
                settings=LIGHT,
                basis=PlanningBasis(lambda _context: predictor, {}, {}, None, advice._memo, 0),
                served=served,
            ),
            lambda: False,
        )
        first = reordered(served, plan).advice.advice.options[0]
        seen.append((player.platform_id, first.player_id.removeprefix("sleeper:")))
        return player

    advice.choose = checked  # type: ignore[method-assign]
    replay(draft, 1, advice, players=players(), ranking=by_adp())
    assert seen
    assert all(mine == served for mine, served in seen)
    assert advice.plans_made == len(seen)
    assert advice.plans_failed == 0


def test_a_draft_the_planner_skips_gives_the_same_roster_as_advice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(planning_module, "not_planned", lambda _context: "an auction")
    both = run_backtest(drafts(), season(model=True), config(ADVICE, ADVICE_PLANNED))
    assert both.planner_picks is not None
    assert both.planner_picks["planned"] == 0
    assert both.planner_picks["failed"] == 0
    assert both.planner_picks["not_planned"] > 0
    for row in both.seats:
        assert row.roster[ADVICE_PLANNED] == row.roster[ADVICE]
        assert row.points[ADVICE_PLANNED] == row.points[ADVICE]
        assert row.rank[ADVICE_PLANNED] == row.rank[ADVICE]


def test_a_plan_that_fails_leaves_todays_advice_and_is_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*args: object) -> object:
        raise RuntimeError("boom")

    monkeypatch.setattr(planning_module, "make_plan", broken)
    report = run_backtest(drafts(), season(model=True), config(ADVICE, ADVICE_PLANNED))
    assert report.planner_picks is not None
    assert report.planner_picks["failed"] > 0
    assert report.planner_picks["planned"] == 0
    for row in report.seats:
        assert row.points[ADVICE_PLANNED] == row.points[ADVICE]


def test_a_run_plans_picks_without_a_time_limit_and_counts_them() -> None:
    report = run_backtest(drafts(), season(model=True), config(ADVICE, ADVICE_PLANNED))
    counts = report.planner_picks
    assert counts is not None
    assert counts["planned"] > 0
    assert counts["failed"] == 0
    assert report.overall is not None
    names = {(c.first, c.second) for c in report.overall.comparisons}
    assert (ADVICE_PLANNED, ADVICE) in names
    assert "Planner:" in _format(report)


def _format(report: BacktestReport) -> str:
    from ontheclock.backtest.cli import format_report

    return format_report(report)


@pytest.mark.timeout(600)
def test_same_seed_same_rosters_with_one_worker_or_several() -> None:
    one = run_backtest(drafts(), season(model=True), config(ADVICE_PLANNED))
    many = run_backtest(drafts(), season(model=True), config(ADVICE_PLANNED), workers=2)
    again = run_backtest(drafts(), season(model=True), config(ADVICE_PLANNED))
    assert [r.roster for r in many.seats] == [r.roster for r in one.seats]
    assert [r.roster for r in again.seats] == [r.roster for r in one.seats]
    assert many.seats == one.seats


def test_advice_rows_are_byte_for_byte_the_same_with_the_planner_beside_them() -> None:
    alone = run_backtest(drafts(), season(model=True), config(ADVICE, ADVICE_NO_ODDS, ADP))
    beside = run_backtest(
        drafts(), season(model=True), config(ADVICE, ADVICE_NO_ODDS, ADP, ADVICE_PLANNED)
    )
    text = alone.model_dump_json()
    # Nothing new appears in a run that did not ask for the planner.
    assert '"plans"' not in text
    assert '"roster"' not in text
    assert '"planner_picks"' not in text

    def without_planned(seat: object) -> str:
        data = json.loads(seat.model_dump_json())  # type: ignore[attr-defined]
        for value in list(data.values()):
            if isinstance(value, dict):
                value.pop(ADVICE_PLANNED, None)
        data.pop("plans", None)
        data.pop("roster", None)
        for key in ("points", "rank", "win_rate", "playoffs", "titles"):
            data.get(key, {}).pop(ADVICE_PLANNED, None)
        return json.dumps(data, sort_keys=True)

    assert [without_planned(s) for s in beside.seats] == [without_planned(s) for s in alone.seats]


# ----------------------------------------------------------------------- pooling


def seat(
    draft: str,
    titles: dict[str, float],
    roster: list[str],
    rank: dict[str, float],
    manager: list[str] | None = None,
) -> run_module.SeatResult:
    return run_module.SeatResult(
        draft=draft,
        week=None,
        bucket="ppr",
        teams=10,
        seat=1,
        points={name: 1.0 for name in titles},
        rank=rank,
        titles=titles,
        playoffs={name: min(1.0, value * 2) for name, value in titles.items()},
        roster={ADVICE_PLANNED: roster, ADVICE: [], "actual": manager or []},
        plans={ADVICE_PLANNED: (1, 0, 0)},
    )


def report(season_name: str, seats: list[run_module.SeatResult]) -> BacktestReport:
    return BacktestReport(
        season=season_name,
        weeks=None,
        scoring="best",
        model_held_out=None,
        strategies=(ADVICE, ADVICE_PLANNED),
        drafts_seen=len(seats),
        drafts_used=len(seats),
        left_out={},
        stopped_early=False,
        seconds=0.0,
        overall=None,
        by_bucket={},
        by_seat_third={},
        seats=tuple(seats),
    )


def pair(planned: float, plain: float) -> dict[str, float]:
    return {ADVICE_PLANNED: planned, ADVICE: plain}


def test_pooled_rows_weigh_each_season_equally() -> None:
    big = report(
        "2025",
        [
            seat("a", pair(0.5, 0.1), ["star", "x"], pair(1, 4)),
            seat("b", pair(0.1, 0.1), ["y"], pair(2, 2)),
            seat("c", pair(0.1, 0.1), ["z"], pair(5, 3)),
            seat("d", pair(0.1, 0.1), ["w"], pair(3, 3)),
        ],
    )
    small = report("2026", [seat("e", pair(0.2, 0.2), ["q"], pair(1, 1))])
    result = pool([big, small])
    rows = {row.name: row for row in result.rows}
    # 2025: planned mean 0.2, advice 0.1; 2026: 0.2 vs 0.2. Equal weight, not by seats.
    assert rows["titles"].strategy == pytest.approx((0.2 + 0.2) / 2)
    assert rows["titles"].versus == pytest.approx((0.1 + 0.2) / 2)
    assert rows["titles"].rel == pytest.approx(0.2 / 0.15 - 1)
    assert rows["first place by points"].strategy == pytest.approx((0.25 + 1.0) / 2)
    assert rows["top three by points"].strategy == pytest.approx((0.75 + 1.0) / 2)
    assert rows["titles"].seats == {"2025": 4, "2026": 1}
    for row in result.rows:
        assert row.gain_low <= row.gain <= row.gain_high + 1e-9
        assert row.rel_low is not None
        assert row.rel_high is not None
    text = format_pooled(result)
    assert "titles" in text
    assert "seats: 2025 4, 2026 1" in text
    with pytest.raises(ValueError, match="two reports"):
        pool([big, big])
    with pytest.raises(ValueError, match="no report"):
        pool([big], "adp", ADVICE)


def test_a_player_on_most_teams_who_adds_nothing_is_not_the_one_taken_out() -> None:
    seats = [seat(f"d{n}", pair(0.1, 0.1), ["filler"], pair(2, 2)) for n in range(6)]
    seats.append(seat("star", pair(0.9, 0.1), ["breakout", "filler"], pair(1, 5)))
    seats.append(seat("flat", pair(0.1, 0.1), ["other"], pair(2, 2)))
    assert most_helpful(seats, ADVICE_PLANNED, ADVICE) == "breakout"
    result = pool([report("2025", seats)])
    rows = {row.name: row for row in result.rows}
    assert rows["titles"].gain > 0.05
    assert rows["titles without the most helpful player"].gain == pytest.approx(0.0)
    assert result.removed == {"2025": "breakout"}


def test_a_seat_only_the_real_manager_had_him_in_is_dropped_too() -> None:
    def vs_actual(planned: float, real: float) -> dict[str, float]:
        return {ADVICE_PLANNED: planned, "actual": real}

    seats = [
        seat("a", vs_actual(0.9, 0.1), ["star"], vs_actual(1, 5)),
        seat("b", vs_actual(0.1, 0.5), ["other"], vs_actual(4, 2), manager=["star"]),
        seat("c", vs_actual(0.1, 0.1), ["x"], vs_actual(2, 2)),
        seat("d", vs_actual(0.1, 0.1), ["y"], vs_actual(2, 2)),
    ]
    assert most_helpful(seats, ADVICE_PLANNED, "actual") == "star"
    rows = {row.name: row for row in pool([report("2025", seats)], ADVICE_PLANNED, "actual").rows}
    # a and b both leave (b only because the real manager had him): two flat seats stay.
    assert rows["titles without the most helpful player"].seats == {"2025": 2}
    assert rows["titles without the most helpful player"].gain == pytest.approx(0.0)


def test_nobody_is_taken_out_when_every_player_is_on_most_teams() -> None:
    seats = [seat(f"d{n}", pair(0.2, 0.1), ["everyone"], pair(1, 2)) for n in range(4)]
    assert most_helpful(seats, ADVICE_PLANNED, ADVICE) is None
    result = pool([report("2025", seats)])
    assert "titles without the most helpful player" not in {r.name for r in result.rows}


def test_the_pool_command_reads_reports(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from ontheclock import cli

    path = tmp_path / "r.json"
    path.write_text(
        report("2025", [seat("a", pair(0.3, 0.1), ["p"], pair(1, 2))]).model_dump_json()
    )
    assert cli.main(["backtest", "pool", "--reports", str(path)]) == 0
    assert "titles" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["backtest", "pool", "--reports", str(path), "--versus", "adp"])


def test_a_player_on_most_seats_is_not_taken_out_even_if_that_leaves_the_lowest_gain() -> None:
    # "big" is on three of four seats; without him one seat is left, at the lowest gain.
    seats = [seat(f"s{n}", pair(0.6, 0.1), ["big", f"u{n}"], pair(1, 2)) for n in range(1, 4)]
    seats.append(seat("s4", pair(0.1, 0.1), ["other"], pair(2, 2)))
    assert most_helpful(seats, ADVICE_PLANNED, ADVICE) not in (None, "big")


def test_a_player_only_the_other_side_had_can_be_the_one_taken_out() -> None:
    def vs_actual(planned: float, real: float) -> dict[str, float]:
        return {ADVICE_PLANNED: planned, "actual": real}

    seats = [seat("a", vs_actual(0.9, 0.1), [], vs_actual(1, 5), manager=["mgr"])]
    seats += [seat(f"f{n}", vs_actual(0.1, 0.1), [f"p{n}"], vs_actual(2, 2)) for n in range(4)]
    assert most_helpful(seats, ADVICE_PLANNED, "actual") == "mgr"


def test_the_range_is_a_95_percent_range_from_resampling_whole_drafts() -> None:
    wins = np.random.default_rng(7).integers(0, 2, 200)
    seats = [
        seat(f"d{n}", {ADVICE_PLANNED: float(w), ADVICE: 0.0}, [f"p{n}"], pair(1, 2))
        for n, w in enumerate(wins)
    ]
    row = next(r for r in pool([report("2025", seats)]).rows if r.name == "titles")
    sd = float(np.std(wins)) / np.sqrt(len(wins))
    half = (row.gain_high - row.gain_low) / 2
    assert half == pytest.approx(1.96 * sd, rel=0.15)
    assert row.gain_low < row.gain < row.gain_high


def test_the_relative_range_is_left_out_when_the_other_side_can_be_zero() -> None:
    seats = [
        seat(f"d{n}", {ADVICE_PLANNED: 0.5, ADVICE: 1.0 if n == 0 else 0.0}, ["p"], pair(1, 2))
        for n in range(20)
    ]
    row = next(r for r in pool([report("2025", seats)]).rows if r.name == "titles")
    assert row.rel is not None
    assert row.rel_low is None
    assert row.rel_high is None
    assert row.gain_low is not None


def test_a_run_without_a_pick_model_drops_the_planned_strategy_too() -> None:
    report_ = run_backtest(drafts(), season(model=False), config(ADVICE_PLANNED, ADP))
    assert report_.strategies == (ADP,)
    assert report_.planner_picks is None
