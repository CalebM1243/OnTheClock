"""The keeper fit's sampling, labels, bands and reports, exactly (``recommend/keeper_odds.py``),
on made-up drafts."""

from __future__ import annotations

import random

import numpy as np
import pytest

from ontheclock.domain.enums import DraftType, Position
from ontheclock.recommend import keeper_odds as ko
from ontheclock.recommend.keepers import KeeperSettings, Odds
from tests.prediction_helpers import make_draft

PLAIN = Odds(sd_base=1.0, sd_rate=0.0)


def _rbs(n: int) -> list[tuple[str, Position | None]]:
    return [(f"p{k}", Position.RB) for k in range(1, n + 1)]


# ---------------------------------------------------------------- 1. who lasts


def test_examples_are_the_players_listed_within_the_window_of_the_pick() -> None:
    assert ko.WINDOW == 60
    draft = make_draft(_rbs(2), teams=2, rounds=1)
    # Picks 1 and 2 are both sampled; each sees the places up to 60 past it.
    places = {"p1": 1.0, "p2": 2.0, "a": 61.0, "b": 62.0, "c": 63.0}
    data = ko.examples([draft], lambda _: places)
    at = {
        n: sorted(
            p for p, m in zip(data.place.tolist(), data.pick_no.tolist(), strict=True) if m == n
        )
        for n in (1.0, 2.0)
    }
    assert at == {1.0: [1.0, 2.0, 61.0], 2.0: [1.0, 2.0, 61.0, 62.0]}


def test_examples_window_reaches_back_as_far_as_forward(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Two teams, 35 rounds, every pick sampled: pick 70 sees place 10 (60 back), not 9.
    monkeypatch.setattr(ko, "PICKS_PER_DRAFT", 70)
    draft = make_draft([(f"x{k}", Position.RB) for k in range(1, 71)], teams=2, rounds=35)
    places = {"x9": 9.0, "x10": 10.0}
    data = ko._draft_examples(draft, places, random.Random(0))  # noqa: S311 - sampling
    at_70 = [p for p, n in zip(data[0], data[1], strict=True) if n == 70.0]
    assert at_70 == [10.0]


def test_examples_sample_six_picks_a_draft() -> None:
    assert ko.PICKS_PER_DRAFT == 6
    draft = make_draft(_rbs(12), teams=2, rounds=6)
    data = ko.examples([draft], lambda _: {f"p{k}": float(k) for k in range(1, 13)})
    assert len(set(data.pick_no.tolist())) == 6
    assert len(data) == 6 * 12


def test_only_complete_snake_drafts_are_examples() -> None:
    places = {f"p{k}": float(k) for k in range(1, 5)}
    complete = make_draft(_rbs(4), teams=2)
    unfinished = make_draft(_rbs(3), teams=2)
    linear = make_draft(_rbs(4), teams=2, draft_type=DraftType.LINEAR)
    assert ko.usable(complete)
    assert not ko.usable(unfinished)
    assert not ko.usable(linear)
    data = ko.examples([unfinished, linear, complete], lambda _: places)
    assert data.drafts == 1
    assert len(data) == 16


def test_fit_odds_rounds_to_four_decimals() -> None:
    rng = np.random.default_rng(3)
    true = Odds(sd_base=5.0, sd_rate=0.1, shift_base=1.0, shift_rate=0.02)
    place = rng.uniform(1, 100, 5_000)
    pick = np.clip(place + rng.uniform(-30, 30, place.size), 1, None).round()
    there = (rng.uniform(size=place.size) < ko.chances(true, place, pick)).astype(float)
    fitted = ko.fit_odds(ko.Examples(place, pick, there, drafts=1))
    numbers = (fitted.sd_base, fitted.sd_rate, fitted.shift_base, fitted.shift_rate)
    assert all(v == round(v, 4) for v in numbers)
    assert any(v != round(v, 3) for v in numbers)


def test_calibration_bands_hold_their_lower_edge_and_the_last_holds_one() -> None:
    # Chances exactly 0 (far past), 0.5 (pick - 0.5 at the mean) and 1 (far before).
    place = np.array([1.0, 10.5, 10.5, 500.0])
    pick = np.array([200.0, 11.0, 11.0, 2.0])
    there = np.array([0.0, 1.0, 0.0, 1.0])
    p = ko.chances(PLAIN, place, pick)
    assert p.tolist() == [0.0, 0.5, 0.5, 1.0]
    bands = ko.calibration(PLAIN, ko.Examples(place, pick, there, drafts=1))
    assert bands == [
        ("0.0-0.1", 1, 0.0, 0.0),
        ("0.5-0.7", 2, 0.5, 0.5),
        ("0.9-1.0", 1, 1.0, 1.0),
    ]


def test_odds_report_lines() -> None:
    place = np.array([1.0, 10.5, 10.5, 500.0])
    pick = np.array([200.0, 11.0, 11.0, 2.0])
    data = ko.Examples(place, pick, np.array([0.0, 1.0, 0.0, 1.0]), drafts=2)
    lines = ko.odds_report("Plain", PLAIN, data)
    assert lines[0].startswith("Plain: log loss ")
    assert lines[0].endswith("(4 examples, 2 drafts)")
    assert lines[2] == "  0.5-0.7:          2  predicted 0.500  seen 0.500"


# ------------------------------------------------------- 2. what a pick is worth


def test_worth_samples_take_every_pick_of_a_short_draft_with_the_best_left() -> None:
    draft = make_draft(_rbs(4), teams=2, keepers=frozenset({1}))
    values = {"sleeper:p1": 100.0, "sleeper:p2": 50.0, "sleeper:p3": 40.0, "sleeper:p4": 30.0}
    places = {f"p{k}": float(k) for k in range(1, 5)}
    samples = ko.worth_samples([draft], lambda _: places, lambda _: values, PLAIN)
    # Picks 1-4 of a two-team draft: rounds 1, 1, 2, 2. At pick n the player taken
    # there is still on the board; the kept p1 never is.
    got = sorted((s.round, s.actual) for s in samples)
    assert got == [(1, 50.0), (1, 50.0), (2, 30.0), (2, 40.0)]


def test_worth_samples_take_eight_picks_a_draft() -> None:
    assert ko.WORTH_PICKS_PER_DRAFT == 8
    draft = make_draft(_rbs(12), teams=2, rounds=6)
    values = {f"sleeper:p{k}": 100.0 - k for k in range(1, 13)}
    places = {f"p{k}": float(k) for k in range(1, 13)}
    samples = ko.worth_samples([draft], lambda _: places, lambda _: values, PLAIN)
    assert len(samples) == 8


def test_worth_samples_skip_drafts_without_values() -> None:
    draft = make_draft(_rbs(4), teams=2)
    places = {f"p{k}": float(k) for k in range(1, 5)}
    assert ko.worth_samples([draft], lambda _: places, lambda _: None, PLAIN) == []
    assert ko.worth_samples([draft], lambda _: None, lambda _: {"sleeper:p1": 1.0}, PLAIN) == []


def test_fit_worth_needs_two_picks_and_rounds() -> None:
    two = [ko.WorthSample(1, 10.0, 28.2507), ko.WorthSample(1, 20.0, 36.3677)]
    # Through both points: scale 0.8117, base 20.1337.
    assert ko.fit_worth(two) == (0.812, 20.13)


def test_worth_report_lines() -> None:
    samples = [
        ko.WorthSample(1, 100.0, 110.0),
        ko.WorthSample(2, 90.0, 100.0),
        ko.WorthSample(3, 60.0, 70.0),
        ko.WorthSample(5, 50.0, 60.0),
        ko.WorthSample(10, 10.0, 20.0),
    ]
    lines = ko.worth_report("Test", samples, 1.0, 10.0)
    assert lines == [
        "Test: 5 picks; mean error raw -10.0, calibrated +0.0; root mean square raw 10.0, "
        "calibrated 0.0",
        "  rounds 1-2:      2 picks, best left 105.0, raw 95.0, calibrated 105.0",
        "  rounds 3-5:      2 picks, best left 65.0, raw 55.0, calibrated 65.0",
        "  rounds 10-:      1 picks, best left 20.0, raw 10.0, calibrated 20.0",
    ]
    edges = [ko.WorthSample(r, 0.0, 0.0) for r in (2, 6, 9, 99)]
    lines = ko.worth_report("Edges", edges, 1.0, 0.0)
    counts = [line.split(":")[0].strip() + line.split(":")[1][:7] for line in lines[1:]]
    assert counts == ["rounds 1-2      1", "rounds 6-9      2", "rounds 10-      1"]


# ------------------------------------------------------ 3. does surplus predict


def test_the_best_left_is_never_a_player_projected_worth_nothing() -> None:
    # p1-p3 go at picks 1-3, p4 is kept at 4: only p5 (projected 0) is left there.
    draft = make_draft(_rbs(6), teams=2, rounds=3, keepers=frozenset({4}))
    projected = {"sleeper:p1": 90.0, "sleeper:p2": 80.0, "sleeper:p3": 70.0, "sleeper:p4": 60.0}
    projected |= {"sleeper:p5": 0.0, "sleeper:p6": 0.0}
    real = {"sleeper:p4": 100.0, "sleeper:p5": 30.0, "sleeper:p6": 30.0}
    places = {f"p{k}": float(k) for k in range(1, 7)}
    checks = ko.kept_checks(
        [draft], lambda _: places, lambda _: projected, lambda _: real, KeeperSettings()
    )
    assert len(checks) == 1
    assert checks[0].realized == 100.0
    assert checks[0].naive == 0.0


def test_the_best_left_counts_a_player_projected_under_a_point() -> None:
    draft = make_draft(_rbs(6), teams=2, rounds=3, keepers=frozenset({4}))
    projected = {"sleeper:p1": 90.0, "sleeper:p2": 80.0, "sleeper:p3": 70.0, "sleeper:p4": 60.0}
    projected |= {"sleeper:p5": 0.5, "sleeper:p6": 0.25}
    real = {"sleeper:p4": 100.0, "sleeper:p5": 30.0, "sleeper:p6": 10.0}
    places = {f"p{k}": float(k) for k in range(1, 7)}
    checks = ko.kept_checks(
        [draft], lambda _: places, lambda _: projected, lambda _: real, KeeperSettings()
    )
    assert checks[0].realized == 100.0 - 30.0


def test_kept_checks_skip_drafts_without_real_points() -> None:
    draft = make_draft(_rbs(4), teams=2, keepers=frozenset({3}))
    places = {f"p{k}": float(k) for k in range(1, 5)}
    projected = {f"sleeper:p{k}": 100.0 - k for k in range(1, 5)}
    none = ko.kept_checks(
        [draft], lambda _: places, lambda _: projected, lambda _: None, KeeperSettings()
    )
    assert none == []


def test_correlations_are_nan_only_when_a_side_does_not_vary() -> None:
    flat = np.array([3.0, 3.0, 3.0])
    rising = np.array([1.0, 2.0, 4.0])
    assert np.isnan(ko._corr(flat, rising))
    assert np.isnan(ko._corr(rising, flat))
    assert np.isnan(ko._rank_corr(flat, rising))
    assert np.isnan(ko._rank_corr(rising, flat))
    # A spread of exactly 1 is a spread.
    unit = np.array([-1.0, 1.0])
    assert unit.std() == 1.0
    assert ko._corr(unit, np.array([5.0, 9.0])) == pytest.approx(1.0)
    assert ko._rank_corr(unit, np.array([9.0, 5.0])) == pytest.approx(-1.0)
    assert ko._corr(rising, np.array([4.0, 2.0, 1.0])) == pytest.approx(-0.9285714)
    assert ko._rank_corr(rising, np.array([1.0, 3.0, 2.0])) == pytest.approx(0.5)


def _check(pred: float, real: float, naive: float, draft: str) -> ko.KeptCheck:
    return ko.KeptCheck(predicted=pred, realized=real, naive=naive, draft=draft)


def test_kept_report_needs_three_players() -> None:
    three = [_check(10.0, 5.0, 1.0, "a"), _check(20.0, 15.0, 3.0, "b"), _check(30.0, 9.0, 2.0, "c")]
    lines = ko.kept_report(three)
    assert lines[0].startswith("3 kept players. Predicted surplus vs realized: correlation ")


def test_kept_report_bands_and_shares() -> None:
    checks = [
        _check(-5.0, -10.0, 4.0, "a"),
        _check(0.0, 0.5, 1.0, "a"),
        _check(24.0, 8.0, 2.0, "b"),
        _check(25.0, 30.0, 0.0, "b"),
        _check(100.0, 90.0, 3.0, "c"),
        _check(150.0, -20.0, 5.0, "c"),
    ]
    lines = ko.kept_report(checks)
    assert lines[1:] == [
        "  predicted -1e+09 to 0:     1  mean predicted   -5.0  realized  -10.0  realized > 0: 0%",
        "  predicted 0 to 25:     2  mean predicted   12.0  realized    4.2  realized > 0: 100%",
        "  predicted 25 to 50:     1  mean predicted   25.0  realized   30.0  realized > 0: 100%",
        "  predicted 100 to 1e+09:     2  mean predicted  125.0  realized   35.0  "
        "realized > 0: 50%",
    ]
    head = lines[0]
    assert head.startswith("6 kept players. Predicted surplus vs realized: correlation ")
    assert "(3 drafts resampled)." in head


def test_kept_report_interval_is_pinned() -> None:
    rng = np.random.default_rng(5)
    checks = [
        _check(float(p), float(p + rng.normal(0, 20)), float(rng.normal(0, 5)), f"d{n % 7}")
        for n, p in enumerate(rng.uniform(-20, 120, 40))
    ]
    head = ko.kept_report(checks)[0]
    assert head == PINNED_HEAD, head


PINNED_HEAD = (
    "40 kept players. Predicted surplus vs realized: correlation 0.910 (rank 0.914); "
    "pick less ADP place: 0.275 (rank 0.280). Gain 0.634 [0.499, 0.760] (7 drafts resampled)."
)
