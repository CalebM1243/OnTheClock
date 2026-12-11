from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from ontheclock.prediction.calibration import (
    MAX_KNOTS,
    MIN_BIN,
    MIN_LATE_POINTS,
    MIN_POINTS,
    AvailabilityCalibration,
    fit_calibration,
    fit_map,
    late_bands,
)

Bins = list[tuple[float, float, int]]


def binned(p: np.ndarray, outcome: np.ndarray, bins: int = 50) -> Bins:
    """(mean odds, observed share, count) per equal-width bin, empty bins left out."""
    which = np.minimum((p * bins).astype(int), bins - 1)
    out: Bins = []
    for b in range(bins):
        mask = which == b
        if mask.any():
            out.append((float(p[mask].mean()), float(outcome[mask].mean()), int(mask.sum())))
    return out


def world(real: Any, n: int = 200_000, seed: int = 0) -> Bins:
    """Simulated odds spread over 0..1 and outcomes that follow ``real(odds)``."""
    rng = np.random.default_rng(seed)
    p = rng.random(n)
    outcome = (rng.random(n) < real(p)).astype(float)
    return binned(p, outcome)


# -------------------------------------------------------------------------- the map


def test_a_map_joins_its_knots_with_lines_and_is_flat_below_the_first() -> None:
    cal = AvailabilityCalibration((0.1, 0.5, 1.0), (0.2, 0.6, 1.0))
    got = cal.apply(np.array([0.0, 0.05, 0.1, 0.3, 0.5, 0.75, 1.0]))
    assert got == pytest.approx([0.2, 0.2, 0.2, 0.4, 0.6, 0.8, 1.0])


def test_a_map_keeps_the_shape_it_is_given_and_clips_what_is_not_a_chance() -> None:
    cal = AvailabilityCalibration((0.0, 1.0), (0.1, 0.9))
    got = cal.apply(np.array([[-0.5, 0.5], [1.5, 1.0]]))
    assert got.shape == (2, 2)
    assert got == pytest.approx(np.array([[0.1, 0.5], [0.9, 0.9]]))


@pytest.mark.parametrize(
    ("simulated", "observed", "message"),
    [
        ((0.5,), (0.5,), "2 to"),
        ((0.1, 0.2, 0.3), (0.1, 0.2), "matching"),
        (tuple(i / 100 for i in range(MAX_KNOTS + 1)), (0.5,) * (MAX_KNOTS + 1), "2 to"),
        ((0.1, 1.2), (0.1, 0.2), "0 to 1"),
        ((0.1, 0.2), (-0.1, 0.2), "0 to 1"),
        ((0.1, float("nan")), (0.1, 0.2), "0 to 1"),
        ((0.1, 0.2), (0.1, float("inf")), "0 to 1"),
        ((0.1, True), (0.1, 0.2), "0 to 1"),
        ((0.2, 0.2), (0.1, 0.2), "strictly increasing"),
        ((0.3, 0.2), (0.1, 0.2), "strictly increasing"),
        ((0.1, 0.2), (0.3, 0.2), "never decrease"),
    ],
)
def test_a_map_that_is_not_a_monotone_map_of_chances_is_refused(
    simulated: tuple[float, ...], observed: tuple[float, ...], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        AvailabilityCalibration(simulated, observed)


@pytest.mark.parametrize("field", ["points", "drafts"])
@pytest.mark.parametrize("value", [-1, 1.5, True, "3"])
def test_counts_must_be_whole_numbers(field: str, value: Any) -> None:
    with pytest.raises(ValueError, match="whole numbers"):
        AvailabilityCalibration((0.0, 1.0), (0.0, 1.0), **{field: value})


def test_a_map_is_saved_and_read_back_the_same() -> None:
    cal = AvailabilityCalibration((0.02, 0.5, 1.0), (0.07, 0.52, 1.0), points=5000, drafts=12)
    assert AvailabilityCalibration.from_dict(cal.to_dict()) == cal
    plain = AvailabilityCalibration.from_dict({"simulated": [0, 1], "observed": [0, 1]})
    assert (plain.points, plain.drafts) == (0, 0)
    assert plain.apply(np.array([0.25]))[0] == pytest.approx(0.25)


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        "a map",
        {},
        {"simulated": [0.0, 1.0]},
        {"simulated": (0.0, 1.0), "observed": [0.0, 1.0]},
        {"simulated": [0.0, 1.0], "observed": "0,1"},
        {"simulated": [0.0, "1"], "observed": [0.0, 1.0]},
        {"simulated": [0.0, 1.0], "observed": [0.0, None]},
        {"simulated": [0.0, 1.0], "observed": [0.0, 2.0]},
        {"simulated": [0.0, 1.0], "observed": [0.5, 0.2]},
        {"simulated": [1.0, 0.0], "observed": [0.0, 1.0]},
        {"simulated": [0.0], "observed": [0.0]},
        {"simulated": [0.0, 1.0], "observed": [0.0, 1.0], "points": -3},
        {"simulated": [0.0, 1.0], "observed": [0.0, 1.0], "drafts": 2.5},
        {"simulated": [0.0, 1.0], "observed": [0.0, 1.0], "points": None},
    ],
)
def test_a_damaged_map_does_not_load_as_no_correction(data: object) -> None:
    with pytest.raises(ValueError, match=r"calibration|knots|whole numbers"):
        AvailabilityCalibration.from_dict(data)


# -------------------------------------------------------------------------- the fit


def test_the_fit_finds_a_room_that_sometimes_does_not_want_a_player() -> None:
    """6% of the time the player lasts whatever the simulation says: the shape seen on
    real drafts. Made-up data: this checks the fit, not how real drafts behave."""
    cal = fit_calibration(world(lambda p: 0.06 + 0.94 * p), drafts=40)
    assert cal is not None
    grid = np.linspace(0.0, 1.0, 101)
    assert np.max(np.abs(cal.apply(grid) - (0.06 + 0.94 * grid))) < 0.02
    assert (cal.points, cal.drafts) == (200_000, 40)


def test_odds_that_are_already_right_are_left_about_where_they_are() -> None:
    cal = fit_calibration(world(lambda p: p, seed=1))
    assert cal is not None
    grid = np.linspace(0.0, 1.0, 101)
    assert np.max(np.abs(cal.apply(grid) - grid)) < 0.02


def test_a_bent_curve_is_followed_too() -> None:
    cal = fit_calibration(world(lambda p: p**2, seed=2))
    assert cal is not None
    grid = np.linspace(0.02, 1.0, 50)
    assert np.max(np.abs(cal.apply(grid) - grid**2)) < 0.03


def test_the_fit_never_decreases_even_when_the_data_does() -> None:
    bins: Bins = [(0.1, 0.30, 500), (0.3, 0.20, 500), (0.5, 0.60, 500), (0.7, 0.55, 500)]
    cal = fit_calibration(bins, min_points=1, min_bin=1)
    assert cal is not None
    # Neighbours that disagree with the order are pooled at their weighted mean.
    assert cal.simulated == pytest.approx((0.1, 0.3, 0.5, 0.7, 1.0))
    assert cal.observed == pytest.approx((0.25, 0.25, 0.575, 0.575, 1.0))


def test_pooling_weighs_bins_by_their_size() -> None:
    cal = fit_calibration([(0.2, 0.5, 300), (0.4, 0.1, 100)], min_points=1, min_bin=1)
    assert cal is not None
    assert cal.observed[:2] == pytest.approx((0.4, 0.4))


def test_never_taken_in_any_run_stays_available() -> None:
    cal = fit_calibration(world(lambda p: 0.9 * p, seed=3))
    assert cal is not None
    assert cal.apply(np.array([1.0]))[0] == 1.0
    assert cal.apply(np.array([0.97]))[0] < 0.93
    # Even when every point of the top group was itself exactly 1.0.
    top = fit_calibration([(0.5, 0.5, 1000), (1.0, 0.98, 1000)], min_points=1, min_bin=1)
    assert top is not None
    assert top.simulated[-1] == 1.0
    assert top.observed[-1] == 1.0
    assert top.apply(np.array([1.0]))[0] == 1.0
    assert top.apply(np.array([0.999999]))[0] == pytest.approx(0.98, abs=1e-3)


def test_odds_of_zero_mean_as_rare_as_the_rarest_measured() -> None:
    cal = fit_calibration(world(lambda p: 0.06 + 0.94 * p, seed=4))
    assert cal is not None
    assert cal.apply(np.array([0.0]))[0] == pytest.approx(cal.observed[0])
    assert 0.05 < cal.observed[0] < 0.09


@pytest.mark.parametrize(("points", "fitted"), [(MIN_POINTS - 1, False), (MIN_POINTS, True)])
def test_too_few_points_fit_nothing(points: int, fitted: bool) -> None:
    half = points // 2
    bins: Bins = [(0.25, 0.3, half), (0.75, 0.8, points - half)]
    assert (fit_calibration(bins) is not None) == fitted


def test_no_points_fit_nothing() -> None:
    assert fit_calibration([]) is None
    assert fit_calibration([(0.5, 0.5, 0)], min_points=1) is None


def test_thin_bins_are_merged_until_each_knot_has_enough_behind_it() -> None:
    bins: Bins = [(0.10, 0.0, 50), (0.20, 0.4, 150), (0.60, 0.5, MIN_BIN), (0.90, 1.0, 10)]
    cal = fit_calibration(bins, min_points=1)
    assert cal is not None
    # The first two make one group (50 + 150); the short tail joins the group before.
    tail = MIN_BIN + 10
    assert cal.simulated == pytest.approx((0.175, (0.6 * MIN_BIN + 9) / tail, 1.0))
    assert cal.observed == pytest.approx((0.3, (0.5 * MIN_BIN + 10) / tail, 1.0))
    assert cal.points == 410


def test_a_single_group_still_makes_a_map() -> None:
    cal = fit_calibration([(0.3, 0.4, 5000)])
    assert cal is not None
    assert (cal.simulated, cal.observed) == ((0.3, 1.0), (0.4, 1.0))


def test_groups_with_the_same_odds_make_one_knot() -> None:
    cal = fit_calibration([(0.5, 0.4, 100), (0.5, 0.6, 100)], min_points=1, min_bin=1)
    assert cal is not None
    assert cal.simulated == (0.5, 1.0)


def test_more_bins_than_a_map_may_hold_are_merged() -> None:
    bins: Bins = [(i / 200, i / 200, 10 + i % 3) for i in range(200)]
    cal = fit_calibration(bins, min_points=1, min_bin=1)
    assert cal is not None
    assert len(cal.simulated) == MAX_KNOTS
    assert cal.points == sum(n for _, _, n in bins)
    grid = np.linspace(0.05, 0.95, 19)
    assert np.max(np.abs(cal.apply(grid) - grid)) < 0.02


@pytest.mark.parametrize(
    ("bins", "kwargs", "message"),
    [
        ([(0.5, 0.5, 10), (0.4, 0.5, 10)], {}, "in order"),
        ([(1.5, 0.5, 10)], {}, "0 to 1"),
        ([(0.5, -0.1, 10)], {}, "0 to 1"),
        ([(float("nan"), 0.5, 10)], {}, "0 to 1"),
        ([(0.5, 0.5, 10)], {"min_points": 0}, ">= 1"),
        ([(0.5, 0.5, 10)], {"min_bin": 0}, ">= 1"),
    ],
)
def test_bins_that_make_no_sense_are_refused(
    bins: Bins, kwargs: dict[str, int], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        fit_map(bins, **kwargs)


def test_any_bins_give_nothing_or_a_valid_monotone_map() -> None:
    rng = np.random.default_rng(7)
    grid = np.linspace(0.0, 1.0, 201)
    fitted = 0
    for _ in range(300):
        count = int(rng.integers(1, 80))
        xs = np.sort(rng.random(count))
        if rng.random() < 0.3:
            xs = np.round(xs, 1)  # ties, and exact 0.0 and 1.0
        bins = [(float(x), float(rng.random()), int(rng.integers(0, 400))) for x in xs]
        cal = fit_calibration(
            bins, min_points=int(rng.integers(1, 3000)), min_bin=int(rng.integers(1, 300))
        )
        if cal is None:
            continue
        fitted += 1
        out = cal.apply(grid)  # the constructor has already checked the knots
        assert np.all(np.diff(out) >= -1e-12)
        assert out.min() >= 0.0
        assert out.max() <= 1.0
        assert out[-1] == 1.0
        assert cal.points == sum(n for _, _, n in bins)
        assert AvailabilityCalibration.from_dict(cal.to_dict()) == cal
    assert fitted > 100


def test_the_fit_keeps_the_overall_share_right() -> None:
    """The least-squares monotone fit moves shares between neighbours, never the
    total: over the points it was fitted on, the mean corrected chance is the real
    share."""
    bins = world(lambda p: 0.1 + 0.5 * p + 0.3 * np.sin(6 * p) ** 2, n=50_000, seed=9)
    cal = fit_calibration(bins)
    assert cal is not None
    xs = np.array([x for x, _, _ in bins])
    ns = np.array([n for _, _, n in bins])
    real = np.array([y for _, y, _ in bins])
    at_knots = cal.apply(xs)
    assert float(at_knots @ ns) / ns.sum() == pytest.approx(float(real @ ns) / ns.sum(), abs=2e-3)


# ------------------------------------------------------------ players already late

GENERAL = AvailabilityCalibration((0.0, 1.0), (0.0, 1.0))
FROM_18 = AvailabilityCalibration((0.0, 1.0), (0.2, 1.0))
FROM_36 = AvailabilityCalibration((0.0, 1.0), (0.4, 1.0))
BANDED = AvailabilityCalibration((0.0, 1.0), (0.0, 1.0), late=((18.0, FROM_18), (36.0, FROM_36)))


def test_a_late_player_gets_the_map_of_the_latest_band_he_has_reached() -> None:
    p = np.array([0.5, 0.5, 0.5, 0.5, 0.5, 0.5])
    late = np.array([-40.0, 17.9, 18.0, 35.9, 36.0, 400.0])
    assert BANDED.apply(p, late).tolist() == pytest.approx([0.5, 0.5, 0.6, 0.6, 0.7, 0.7])
    # Without the delays every player gets the general map, as before.
    assert BANDED.apply(p).tolist() == pytest.approx([0.5] * 6)
    # A delay nobody knows is not a delay.
    assert BANDED.apply(np.array([0.5]), np.array([float("nan")]))[0] == pytest.approx(0.5)
    # Any shape, and the caller's arrays are left alone.
    grid, delays = np.full((2, 3), 0.5), late.reshape(2, 3)
    assert BANDED.apply(grid, delays).shape == (2, 3)
    assert grid.tolist() == [[0.5] * 3] * 2
    with pytest.raises(ValueError, match="shape of the odds"):
        BANDED.apply(p, late[:3])


def test_a_band_without_a_map_falls_to_the_one_below() -> None:
    only_18 = AvailabilityCalibration((0.0, 1.0), (0.0, 1.0), late=((18.0, FROM_18),))
    got = only_18.apply(np.array([0.5, 0.5]), np.array([20.0, 90.0]))
    assert got.tolist() == pytest.approx([0.6, 0.6])
    only_36 = AvailabilityCalibration((0.0, 1.0), (0.0, 1.0), late=((36.0, FROM_36),))
    got = only_36.apply(np.array([0.5, 0.5]), np.array([20.0, 90.0]))
    assert got.tolist() == pytest.approx([0.5, 0.7])


def test_late_maps_are_saved_and_read_back_and_old_files_still_load() -> None:
    data = BANDED.to_dict()
    assert [one["from"] for one in data["late"]] == [18.0, 36.0]
    assert AvailabilityCalibration.from_dict(data) == BANDED
    assert "late" not in GENERAL.to_dict()  # a file without late maps is what it was
    assert AvailabilityCalibration.from_dict(GENERAL.to_dict()).late == ()


@pytest.mark.parametrize(
    "late",
    [
        "18",
        [18.0],
        [{"simulated": [0.0, 1.0], "observed": [0.0, 1.0]}],
        [{"from": -1.0, "simulated": [0.0, 1.0], "observed": [0.0, 1.0]}],
        [{"from": float("inf"), "simulated": [0.0, 1.0], "observed": [0.0, 1.0]}],
        [{"from": True, "simulated": [0.0, 1.0], "observed": [0.0, 1.0]}],
        [{"from": 18.0, "simulated": [0.0, 1.0], "observed": [0.9, 0.1]}],
        [{"from": 18.0, "simulated": [0.0, 1.0], "observed": [0.0, 1.0], "late": []}],
        [
            {"from": 36.0, "simulated": [0.0, 1.0], "observed": [0.0, 1.0]},
            {"from": 18.0, "simulated": [0.0, 1.0], "observed": [0.0, 1.0]},
        ],
        [{"from": float(n), "simulated": [0.0, 1.0], "observed": [0.0, 1.0]} for n in range(9)],
    ],
)
def test_damaged_late_maps_do_not_load(late: object) -> None:
    data = {"simulated": [0.0, 1.0], "observed": [0.0, 1.0], "late": late}
    with pytest.raises(ValueError, match=r"late|calibration|knots|decrease"):
        AvailabilityCalibration.from_dict(data)
    with pytest.raises(ValueError, match="late maps of its own"):
        AvailabilityCalibration((0.0, 1.0), (0.0, 1.0), late=((18.0, BANDED),))


def test_the_fit_gives_late_players_their_own_map_when_there_are_enough_of_them() -> None:
    """A made-up world: most players' odds are right, but players already late are
    still there more often than their odds say. This checks the machinery; what real
    rooms do is for a retrain on real drafts to show."""
    everyone = world(lambda p: p, n=200_000, seed=1)
    slid = world(lambda p: np.minimum(p + 0.08, 1.0), n=100_000, seed=2)
    few = world(lambda p: p, n=500, seed=3)
    fitted = fit_calibration(everyone, drafts=40, late_bins={18.0: slid, 36.0: few})
    assert fitted is not None
    assert [start for start, _ in fitted.late] == [18.0]  # 500 points fit nothing
    inner = fitted.late[0][1]
    assert (inner.points, inner.drafts, inner.late) == (100_000, 40, ())
    odds = np.array([0.3, 0.5, 0.7])
    assert fitted.apply(odds, np.array([0.0, 0.0, 0.0])).tolist() == pytest.approx(odds, abs=0.02)
    late = fitted.apply(odds, np.array([20.0, 50.0, 18.0]))
    assert late.tolist() == pytest.approx(odds + 0.08, abs=0.03)
    # No late bins, or none that can be fitted: the general map alone, as before.
    assert fit_calibration(everyone, drafts=40) == fit_map(everyone, drafts=40)
    assert fit_calibration(everyone, drafts=40, late_bins={18.0: few}) == fit_map(
        everyone, drafts=40
    )
    # Late maps do not stand without the general one.
    assert fit_calibration(few, late_bins={18.0: slid}) is None


def test_a_band_of_late_players_needs_fewer_points_than_the_general_map() -> None:
    """Late players are rare: 150 real drafts gave the band from 36 picks late just
    under 2,000 points, and at the general minimum the band with the largest miss
    got no map. A band is fitted from 1,200 points, and the report names each band
    with its points and whether it got a map."""
    # Low enough for that band (about 1,990 points), and no lower than a map is worth.
    assert 1_000 <= MIN_LATE_POINTS <= 1_990 < MIN_POINTS
    everyone = world(lambda p: p, n=200_000, seed=1)
    slid = world(lambda p: np.minimum(p + 0.08, 1.0), n=100_000, seed=2)
    rare = world(lambda p: np.minimum(p + 0.15, 1.0), n=1_990, seed=4)
    handful = world(lambda p: p, n=MIN_LATE_POINTS - 1, seed=5)
    bins = {18.0: slid, 36.0: rare, 54.0: handful}
    fitted = fit_calibration(everyone, drafts=150, late_bins=bins)
    assert fitted is not None
    assert [start for start, _ in fitted.late] == [18.0, 36.0]
    odds = np.array([0.4, 0.6])
    far = fitted.apply(odds, np.array([40.0, 60.0]))  # 60 falls back to the 36 band
    assert far.tolist() == pytest.approx(odds + 0.15, abs=0.06)
    assert late_bands(bins, fitted) == [
        {"from": 18.0, "points": 100_000, "fitted": True},
        {"from": 36.0, "points": 1_990, "fitted": True},
        {"from": 54.0, "points": MIN_LATE_POINTS - 1, "fitted": False},
    ]
    assert late_bands(bins, None) == [
        {"from": start, "points": points, "fitted": False}
        for start, points in ((18.0, 100_000), (36.0, 1_990), (54.0, MIN_LATE_POINTS - 1))
    ]
    # The old threshold is still there to ask for.
    strict = fit_calibration(everyone, drafts=150, late_bins=bins, min_late_points=MIN_POINTS)
    assert strict is not None
    assert [start for start, _ in strict.late] == [18.0]
