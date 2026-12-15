import math

import pytest

from ontheclock.dynasty.aging import FLAT, AgeCurves, Curve, PlayerSeason
from ontheclock.dynasty.rank import (
    Candidate,
    DynastyModel,
    bars_for,
    market_points,
    rank_options,
    seasons_of,
)
from ontheclock.dynasty.rookies import Line, RookieMap
from ontheclock.dynasty.value import DynastySettings

FALL = Curve(peak=25.0, level=0.0, rise=0.0, fall=math.log(0.8))
CURVES = AgeCurves(curves={"RB": FALL, "WR": FLAT}, until=2024, pairs=0)
ROOKIE_MAP = RookieMap(
    lines={("RB", y): Line(level=150.0 + 50 * y, slope=-30.0, rookies=20) for y in range(3)},
    until=2024,
)
MODEL = DynastyModel(CURVES, ROOKIE_MAP, DynastySettings(horizon=3, weight=0.9))


def test_a_rookie_follows_the_rookie_map_and_a_veteran_the_curve() -> None:
    rookie = Candidate("r", "RB", 120.0, age=21.0, rookie_adp=1.0)
    assert seasons_of(rookie, MODEL) == pytest.approx((150.0, 200.0, 250.0))
    veteran = Candidate("v", "RB", 200.0, age=26.0)
    assert seasons_of(veteran, MODEL) == pytest.approx((200.0, 160.0, 200 * 0.8 * 0.64))
    # No line for the position: the rookie falls back to the curve.
    wr = Candidate("w", "WR", 90.0, age=21.0, rookie_adp=1.0)
    assert seasons_of(wr, MODEL) == (90.0, 90.0, 90.0)
    no_map = DynastyModel(CURVES, None, MODEL.settings)
    assert seasons_of(rookie, no_map) == (120.0, 120.0, 120.0)


def test_rank_puts_the_rising_rookie_over_the_fading_veteran() -> None:
    rookie = Candidate("r", "RB", 120.0, age=21.0, rookie_adp=1.0)
    veteran = Candidate("v", "RB", 200.0, age=29.0)
    assert rank_options([veteran, rookie], MODEL, {"RB": 100.0}, season=2025) == ["r", "v"]
    now_only = DynastyModel(CURVES, ROOKIE_MAP, DynastySettings(horizon=1, weight=0.9))
    assert rank_options([rookie, veteran], now_only, {"RB": 100.0}, season=2025) == ["v", "r"]


def test_rank_refuses_models_that_saw_the_season() -> None:
    late = DynastyModel(AgeCurves(curves={}, until=2025, pairs=0), None)
    with pytest.raises(ValueError, match="age curves"):
        rank_options([], late, {}, season=2025)
    late_map = DynastyModel(CURVES, RookieMap(lines={}, until=2025))
    with pytest.raises(ValueError, match="rookie map"):
        rank_options([], late_map, {}, season=2025)


def test_bars_are_the_best_player_past_the_starters() -> None:
    pool = [Candidate(str(n), "RB", float(100 - n)) for n in range(5)]
    assert bars_for(pool, {"RB": 2, "TE": 1}) == {"RB": 98.0, "TE": 0.0}
    assert bars_for(pool, {"RB": 5}) == {"RB": 0.0}


def test_market_points_read_the_adp_order_against_last_season() -> None:
    last = {
        "a": PlayerSeason("RB", 300.0),
        "b": PlayerSeason("RB", 200.0),
        "c": PlayerSeason("WR", 250.0),
    }
    order = [("x", "RB"), ("y", "WR"), ("z", "RB"), ("q", "RB"), ("t", "TE")]
    assert market_points(order, last) == {"x": 300.0, "y": 250.0, "z": 200.0, "q": 0.0, "t": 0.0}


def test_rank_refuses_a_position_with_no_bar() -> None:
    with pytest.raises(ValueError, match="no bar for WR"):
        rank_options([Candidate("w", "WR", 90.0)], MODEL, {"RB": 100.0}, season=2025)


def test_a_rookie_map_missing_later_seasons_carries_on_from_its_last_line() -> None:
    gap = RookieMap(
        lines={("RB", y): Line(level=150.0, slope=-30.0, rookies=20) for y in range(2)},
        until=2024,
    )
    model = DynastyModel(CURVES, gap, DynastySettings(horizon=3, weight=0.9))
    # Lines for career seasons 0 and 1; season 2 is season 1 a year older on the curve
    # (27 in season 2: the fall gives 0.8 x 0.8).
    old = Candidate("r", "RB", 120.0, age=26.0, rookie_adp=1.0)
    assert seasons_of(old, model) == pytest.approx((150.0, 150.0, 150.0 * 0.64))
    # No age: carried flat, still from the map and not from this season's 120.
    unknown = Candidate("u", "RB", 120.0, rookie_adp=1.0)
    assert seasons_of(unknown, model) == pytest.approx((150.0, 150.0, 150.0))
    # Distinct first two lines: season 2 carries on from season 1's, not season 0's.
    rising = RookieMap(
        lines={("RB", 0): Line(100.0, 0.0, 20), ("RB", 1): Line(180.0, 0.0, 20)},
        until=2024,
    )
    got = seasons_of(old, DynastyModel(CURVES, rising, model.settings))
    assert got == pytest.approx((100.0, 180.0, 180.0 * CURVES.ahead("RB", 27.0, 1)))
    # Only a first-season line: both later seasons carry it on.
    first_only = RookieMap(lines={("RB", 0): Line(150.0, -30.0, 20)}, until=2024)
    young = Candidate("y", "RB", 120.0, age=22.0, rookie_adp=1.0)
    assert seasons_of(young, DynastyModel(CURVES, first_only, model.settings)) == (
        pytest.approx((150.0, 150.0, 150.0))
    )
    # No first-season line for the position: this season's points on the curve.
    no_first = RookieMap(lines={("RB", 1): Line(150.0, -30.0, 20)}, until=2024)
    assert seasons_of(old, DynastyModel(CURVES, no_first, model.settings)) == pytest.approx(
        (120.0, 120.0 * 0.8, 120.0 * 0.8 * 0.64)
    )


def test_rank_counts_the_curves_spread() -> None:
    # Fading fast, the veteran is under the bar from next season on; the steady player
    # just under it now. Taken as sure, only this season counts and the veteran leads;
    # with the curves' spread the steady player's later chances pass him.
    veteran = Candidate("v", "RB", 130.0, age=29.0)
    steady = Candidate("s", "WR", 99.0, age=24.0)
    bars = {"RB": 100.0, "WR": 100.0}
    settings = DynastySettings(horizon=4, weight=1.0)
    sure = DynastyModel(CURVES, None, settings)
    assert rank_options([steady, veteran], sure, bars, season=2025) == ["v", "s"]
    spread = AgeCurves(CURVES.curves, until=2024, pairs=0, spread={"RB": 40.0, "WR": 40.0})
    unsure = DynastyModel(spread, None, settings)
    assert rank_options([veteran, steady], unsure, bars, season=2025) == ["s", "v"]
