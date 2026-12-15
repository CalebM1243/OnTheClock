import math

import pytest

from ontheclock.dynasty.aging import FLAT, AgeCurves, Curve
from ontheclock.dynasty.value import (
    DynastySettings,
    Prospect,
    discounted,
    dynasty_board,
    dynasty_value,
    project,
    rank_agreement,
)
from ontheclock.valuation.replacement import expected_over

# RB: a season at 26 keeps 0.9 of the points, at 27 0.81 (the fall steepens); WR flat.
FALL = Curve(peak=25.0, level=0.0, rise=0.0, fall=math.log(0.9))
CURVES = AgeCurves(curves={"RB": FALL, "WR": FLAT}, until=2024, pairs=0)


def test_points_follow_the_age_curve() -> None:
    old = Prospect("a", "RB", 200.0, age=26.0)
    assert project(old, CURVES, 3) == pytest.approx((200.0, 180.0, 145.8))
    young = Prospect("b", "RB", 200.0, age=22.0)
    assert project(young, CURVES, 3) == pytest.approx((200.0, 200.0, 200.0))


def test_unknown_age_and_unknown_position_do_not_age() -> None:
    assert project(Prospect("a", "RB", 150.0, age=None), CURVES, 2) == (150.0, 150.0)
    assert project(Prospect("a", "TE", 150.0, age=30.0), CURVES, 2) == (150.0, 150.0)


def test_value_discounts_later_seasons_and_floors_at_the_bar() -> None:
    settings = DynastySettings(horizon=3, weight=0.5)
    one = dynasty_value(Prospect("a", "RB", 200.0, age=26.0), CURVES, {"RB": 170.0}, settings)
    # 30 now, 10 next season, 145.8 is under the bar: 0, not -24.2.
    assert one.over_bar == pytest.approx((30.0, 10.0, 0.0))
    assert one.value == pytest.approx(30.0 + 0.5 * 10.0)


def test_weight_one_and_horizon_one() -> None:
    prospect = Prospect("a", "WR", 120.0, age=24.0)
    assert dynasty_value(prospect, CURVES, {"WR": 100.0}, DynastySettings(1, 0.0)).value == 20.0
    assert dynasty_value(prospect, CURVES, {"WR": 100.0}, DynastySettings(4, 1.0)).value == 80.0


def test_a_younger_player_passes_an_older_one_over_more_seasons() -> None:
    old = Prospect("old", "RB", 210.0, age=29.0)
    young = Prospect("young", "RB", 200.0, age=23.0)
    bars = {"RB": 120.0}
    now = dynasty_board([old, young], CURVES, bars, DynastySettings(horizon=1, weight=0.8))
    assert [v.player_id for v in now] == ["old", "young"]
    later = dynasty_board([old, young], CURVES, bars, DynastySettings(horizon=4, weight=0.8))
    assert [v.player_id for v in later] == ["young", "old"]


def test_board_refuses_a_player_twice() -> None:
    one = Prospect("a", "WR", 100.0, age=24.0)
    with pytest.raises(ValueError, match="two prospects"):
        dynasty_board([one, one], CURVES, {})


@pytest.mark.parametrize(
    ("horizon", "weight"), [(0, 0.5), (11, 0.5), (3, -0.1), (3, 1.5), (3, math.nan)]
)
def test_settings_refuse_odd_values(horizon: int, weight: float) -> None:
    with pytest.raises(ValueError, match="must be"):
        DynastySettings(horizon=horizon, weight=weight)


def test_rank_agreement() -> None:
    assert rank_agreement(["a", "b", "c", "d"], ["a", "b", "c", "d"]) == pytest.approx(1.0)
    assert rank_agreement(["a", "b", "c", "d"], ["d", "c", "b", "a"]) == pytest.approx(-1.0)
    # Players only one side holds are left out.
    assert rank_agreement(["a", "x", "b", "c"], ["a", "b", "y", "c"]) == pytest.approx(1.0)
    assert rank_agreement(["a", "b", "c"], ["a", "c", "b"]) == pytest.approx(0.5)
    with pytest.raises(ValueError, match="fewer than 3"):
        rank_agreement(["a", "b"], ["a", "b"])


def test_a_position_with_no_bar_is_refused_not_valued_at_full_points() -> None:
    lone = Prospect("k", "K", 150.0, age=30.0)
    with pytest.raises(ValueError, match="no bar for K"):
        dynasty_board([lone], CURVES, {"WR": 100.0})


def test_ties_go_to_more_points_now_then_to_the_id() -> None:
    # All under the bar: every value is 0.
    players = [
        Prospect("b", "WR", 50.0, age=24.0),
        Prospect("a", "WR", 50.0, age=24.0),
        Prospect("c", "WR", 80.0, age=24.0),
    ]
    board = dynasty_board(players, CURVES, {"WR": 100.0})
    assert [v.player_id for v in board] == ["c", "a", "b"]


def test_later_seasons_count_their_chance_over_the_bar() -> None:
    # This season is taken as projected; a later one under the bar still has a chance.
    assert discounted([90.0, 90.0], 100.0, 1.0, spread=0.0) == 0.0
    with_spread = discounted([90.0, 90.0], 100.0, 1.0, spread=30.0)
    assert with_spread == pytest.approx(expected_over(90.0, 30.0, 100.0))
    assert with_spread > 0
    assert discounted([130.0], 100.0, 1.0, spread=30.0) == 30.0


def test_the_curves_spread_reaches_the_value() -> None:
    spread = AgeCurves(curves=CURVES.curves, until=2024, pairs=0, spread={"RB": 40.0})
    old = Prospect("a", "RB", 200.0, age=26.0)
    settings = DynastySettings(horizon=3, weight=0.5)
    sure = dynasty_value(old, CURVES, {"RB": 170.0}, settings)
    unsure = dynasty_value(old, spread, {"RB": 170.0}, settings)
    assert unsure.over_bar[0] == sure.over_bar[0] == pytest.approx(30.0)
    assert unsure.over_bar[2] == pytest.approx(expected_over(145.8, 40.0, 170.0))
    assert unsure.value == pytest.approx(
        30.0 + 0.5 * unsure.over_bar[1] + 0.25 * unsure.over_bar[2]
    )
    assert unsure.value > sure.value
