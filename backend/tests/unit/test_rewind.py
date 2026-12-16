"""The draft rewind (backtest/rewind.py): it must give the backtest's own numbers for a
seat, refuse drafts it can't replay fairly, and say pick by pick what differed."""

from __future__ import annotations

from dataclasses import replace

import pytest

from ontheclock import sealed
from ontheclock.backtest.rewind import (
    CLEAN_SEASONS,
    DraftRewind,
    RewindRefusedError,
    refusal,
    rewind_seat,
)
from ontheclock.backtest.run import (
    ACTUAL,
    ADVICE,
    ADVICE_NO_ODDS,
    LINEUPS,
    BacktestConfig,
    SeasonData,
    run_backtest,
)
from ontheclock.domain.enums import DraftType, LeagueKind
from ontheclock.prediction.pipeline import Split
from tests import backtest_helpers as h
from tests.unit.test_backtest import LIGHT, _weekly, season

WEEKS = ("2025-W34", "2025-W37")
SIX = 6
"""Teams on the boards compared with the backtest: leagues of 4 or fewer get no
head-to-head numbers."""


@pytest.fixture(autouse=True)
def _no_seal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sealed, "SEAL_SHARE", 0.0)


def weekly_season(model: bool = False, weeks: int = 6) -> SeasonData:
    data = season(model=model)
    data.weekly = _weekly(weeks)
    return data


def config(lineups: str = "wire", strategy: str = ADVICE_NO_ODDS) -> BacktestConfig:
    return BacktestConfig(
        weeks=WEEKS,
        strategies=(strategy, ACTUAL),
        seats_per_draft=SIX,
        runs=30,
        bootstrap=0,
        lineups=lineups,
        schedules=40,
        advice=LIGHT,
    )


# ------------------------------------------------------- the same as the backtest


@pytest.mark.parametrize("lineups", LINEUPS)
def test_every_seat_gains_what_the_backtest_says(lineups: str) -> None:
    """The rewind is not a second copy of the backtest: for every seat of a board and
    each way of setting lineups, its gain and head-to-head numbers are the harness's."""
    data = weekly_season()
    target = h.draft(draft_hash="eq1", teams=SIX)
    report = run_backtest([*h.adp_drafts(), target], data, config(lineups))
    assert report.drafts_used == 1
    assert len(report.seats) == SIX
    for row in report.seats:
        rewind = rewind_seat(target, row.seat, data, config())
        totals = rewind.totals[lineups]
        gain = row.points[ADVICE_NO_ODDS] - row.points[ACTUAL]
        assert totals.gain == pytest.approx(gain, abs=0.1)
        assert totals.advised_points == pytest.approx(row.points[ADVICE_NO_ODDS], abs=0.01)
        assert totals.real_points == pytest.approx(row.points[ACTUAL], abs=0.01)
        assert totals.advised_place == row.rank[ADVICE_NO_ODDS]
        assert totals.real_place == row.rank[ACTUAL]
        assert totals.advised_win_rate == row.win_rate[ADVICE_NO_ODDS]
        assert totals.real_playoffs == row.playoffs[ACTUAL]
        assert totals.advised_title == row.titles[ADVICE_NO_ODDS]
        assert rewind.strategy == ADVICE_NO_ODDS


def test_with_a_held_out_pick_model_the_odds_are_used_and_still_match() -> None:
    data = weekly_season(model=True)
    target = h.draft(draft_hash="eq2", teams=SIX)
    report = run_backtest([*h.adp_drafts(), target], data, config("wire", ADVICE))
    for row in report.seats:
        rewind = rewind_seat(target, row.seat, data, config())
        assert rewind.strategy == ADVICE
        assert rewind.odds_note is None
        gain = row.points[ADVICE] - row.points[ACTUAL]
        assert rewind.totals["wire"].gain == pytest.approx(gain, abs=0.1)


def test_a_known_result_is_pinned() -> None:
    """A regression pin on the made-up board: if this moves, the advice or the replay
    changed, and the change should say why."""
    rewind = rewind_seat(h.draft(draft_hash="pin"), 2, weekly_season(), config())
    assert rewind.strategy == ADVICE_NO_ODDS
    assert len(rewind.picks) == h.ROUNDS
    assert [p.real.player_id for p in rewind.picks] == [
        f"p{n}" for n in _seat_column(h.sensible_order(), 2)
    ]
    snapshot = {k: (t.real_points, t.advised_points, t.gain) for k, t in rewind.totals.items()}
    assert snapshot == PINNED


def _seat_column(order: list[int], seat: int) -> list[int]:
    draft = h.draft(order)
    return [int(p.player_id[1:]) for p in draft.picks if p.team == seat]


PINNED: dict[str, tuple[float, float, float]] = {
    "best": (337.94, 322.16, -15.78),
    "projected": (307.42, 288.57, -18.85),
    "wire": (355.88, 288.57, -67.31),
}


# --------------------------------------------------------------- pick by pick


def test_each_pick_shows_the_real_and_the_advised_player() -> None:
    data = weekly_season()
    target = h.draft(draft_hash="picks")
    rewind = rewind_seat(target, 1, data, config())
    real = [p for p in target.picks if p.team == 1]
    assert [p.pick_no for p in rewind.picks] == [p.pick_no for p in real]
    assert [p.round for p in rewind.picks] == list(range(1, h.ROUNDS + 1))
    for pick in rewind.picks:
        assert pick.agreed == (pick.real.player_id == pick.advised.player_id)
        # The advice always rates its own pick.
        assert pick.advised.advice_value is not None
        if pick.real.advice_value is None:
            assert pick.value_gap is None
        else:
            assert pick.value_gap == pytest.approx(
                pick.advised.advice_value - pick.real.advice_value, abs=0.011
            )
            # Its pick was its first option: never rated below the real one... unless
            # the look ahead preferred it (the score adds later picks); so only check
            # the arithmetic above.
        assert pick.real.name.startswith("Player")
        n = int(pick.real.player_id[1:])
        assert pick.real.season_points == pytest.approx(h.actual(n) * _week_share(6), rel=0.7)


def _week_share(weeks: int) -> float:
    return weeks / 17


def test_without_weekly_stats_only_season_totals_are_scored() -> None:
    rewind = rewind_seat(h.draft(draft_hash="tot"), 3, season(), config())
    assert set(rewind.totals) == {"best"}
    best = rewind.totals["best"]
    assert best.weeks == 1
    assert best.real_win_rate is None


def test_a_league_of_four_has_no_head_to_head() -> None:
    wire = rewind_seat(h.draft(draft_hash="four"), 1, weekly_season(), config()).totals["wire"]
    assert wire.real_win_rate is None
    assert wire.advised_title is None


def test_the_same_input_gives_the_same_rewind() -> None:
    data = weekly_season(model=True)
    first = rewind_seat(h.draft(draft_hash="same"), 2, data, config())
    again = rewind_seat(h.draft(draft_hash="same"), 2, weekly_season(model=True), config())
    assert first == again
    assert DraftRewind.model_validate_json(first.model_dump_json()) == first


# ------------------------------------------------------------- pick odds, fairly


def test_a_model_that_trained_on_the_season_gives_no_odds_and_says_why() -> None:
    data = weekly_season(model=True)
    # Split by draft id with nothing held out: every 2025 draft was fitted.
    data.split = Split(test_season="2025", by_hash=True, test_share=0.0)
    rewind = rewind_seat(h.draft(draft_hash="trained"), 1, data, config())
    assert rewind.strategy == ADVICE_NO_ODDS
    assert rewind.odds_note == "the pick model was trained on this draft"


def test_a_model_fitted_on_the_latest_season_gives_no_odds() -> None:
    data = weekly_season(model=True)
    data.split = Split(test_season="2025", by_hash=True, test_share=0.2, earlier_train=True)
    rewind = rewind_seat(h.draft(draft_hash="fit"), 1, data, config())
    assert rewind.strategy == ADVICE_NO_ODDS
    assert rewind.odds_note == "the pick model was fitted on this season's drafts"


def test_without_a_model_the_note_says_so() -> None:
    rewind = rewind_seat(h.draft(draft_hash="nomodel"), 1, weekly_season(), config())
    assert rewind.odds_note == "no pick model held out this season on the server"


def test_a_board_the_model_was_not_fitted_on_gives_no_odds() -> None:
    data = weekly_season(model=True)
    data.team_range = (8, 14)
    rewind = rewind_seat(h.draft(draft_hash="small"), 1, data, config())
    assert rewind.odds_note == "this board is outside what the pick model was fitted on"


# ------------------------------------------------------------------- refusals


def test_only_seasons_with_preseason_projections_are_rewound() -> None:
    assert set(CLEAN_SEASONS) == {"2025", "2026"}
    old = h.draft(draft_hash="old", season="2024", week="2024-W35")
    reason = refusal(old, 1)
    assert reason is not None
    assert "2025 and 2026 drafts only" in reason
    with pytest.raises(RewindRefusedError, match="2025 and 2026"):
        rewind_seat(old, 1, weekly_season())


@pytest.mark.parametrize(
    ("week", "words"),
    [
        (None, "no start date"),
        ("2025-W30", "held before them"),
        ("2025-W33", "held before them"),
        ("2025-W38", "after the 2025 season began"),
    ],
)
def test_a_draft_outside_the_projections_weeks_is_refused(week: str | None, words: str) -> None:
    with pytest.raises(RewindRefusedError, match=words):
        rewind_seat(h.draft(draft_hash="w", week=week), 1, weekly_season())


@pytest.mark.parametrize("week", ["2025-W34", "2025-W37"])
def test_the_window_includes_both_ends(week: str) -> None:
    assert refusal(h.draft(draft_hash="edge", week=week), 1) is None


def test_boards_that_cannot_be_replayed_are_refused_with_the_reason() -> None:
    auction = h.draft(draft_hash="a", draft_type=DraftType.AUCTION)
    assert refusal(auction, 1) == (
        "This draft can't be replayed faithfully (not a snake or linear draft)."
    )
    keeper = h.draft(draft_hash="k", keepers=frozenset({1}))
    assert "kept players" in (refusal(keeper, 1) or "")
    dynasty = h.draft(draft_hash="dy", league_kind=LeagueKind.DYNASTY)
    assert "keeper or dynasty" in (refusal(dynasty, 1) or "")


def test_mock_drafts_can_be_rewound() -> None:
    mock = h.draft(draft_hash="mock", league_kind=LeagueKind.MOCK)
    assert refusal(mock, 1) is None


@pytest.mark.parametrize("seat", [0, h.TEAMS + 1])
def test_a_seat_off_the_board_is_refused(seat: int) -> None:
    with pytest.raises(RewindRefusedError, match="no team"):
        rewind_seat(h.draft(draft_hash="seat"), seat, weekly_season())


def test_no_earlier_adp_or_another_seasons_data_is_refused() -> None:
    late_book = replace(weekly_season(), book=type(season().book)())
    with pytest.raises(RewindRefusedError, match="no draft positions"):
        rewind_seat(h.draft(draft_hash="noadp"), 1, late_book)
    other = h.draft(draft_hash="2026", season="2026", week="2026-W35")
    with pytest.raises(RewindRefusedError, match="can't score a 2026 draft"):
        rewind_seat(other, 1, weekly_season())
