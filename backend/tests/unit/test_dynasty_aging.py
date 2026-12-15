"""Age curves (ontheclock.dynasty.aging) on made-up seasons with a known answer."""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

import pytest

from ontheclock.dynasty.aging import (
    FLAT,
    MIN_SPREAD_PAIRS,
    SPREAD_GAPS,
    Curve,
    PlayerSeason,
    age_on,
    fit_curves,
    fit_flat,
    fit_spread,
    follow,
    held_out,
    held_out_pairs,
    load_births,
    load_season,
    relevant,
)

TRUE = Curve(peak=26.0, level=0.0, rise=0.05, fall=-0.15)


def made_up(
    first: int = 2010, last: int = 2024, per_age: int = 6
) -> tuple[dict[int, dict[str, PlayerSeason]], dict[str, date]]:
    """Every season, ``per_age`` RBs of each age from 21 to 33 whose points follow
    ``TRUE`` exactly, so the fit must find it. Talent sets the level: a fixed share of
    each age is good enough to be relevant every year."""
    seasons: dict[int, dict[str, PlayerSeason]] = {y: {} for y in range(first, last + 1)}
    births: dict[str, date] = {}
    n = 0
    for start in range(first - 12, last + 1):
        for k in range(per_age):
            n += 1
            player = f"p{n}"
            births[player] = date(start - 21, 9, 1)  # 21 on September 1 of `start`
            points = 150.0 + 10 * k
            for season in range(max(start, first), last + 1):
                age = age_on(births[player], season)
                if age > 34:
                    break
                if season >= start:
                    seasons[season][player] = PlayerSeason("RB", points, 17)
                points *= TRUE.one_season(age)
    return seasons, births


def test_a_known_curve_is_found() -> None:
    seasons, births = made_up()
    fitted = fit_curves(seasons, births, until=2024, top={"RB": 10_000})
    rb = fitted.curves["RB"]
    assert rb.peak == pytest.approx(26.0, abs=0.5)
    assert rb.rise == pytest.approx(0.05, abs=0.02)
    assert rb.fall == pytest.approx(-0.15, abs=0.02)
    assert rb.one_season(26.5) == pytest.approx(TRUE.one_season(26.5), rel=0.05)
    # No data for the other positions: they stay flat.
    assert fitted.curves["QB"].rise == fitted.curves["QB"].fall == 0.0


def test_the_fit_never_looks_past_until() -> None:
    seasons, births = made_up()
    poisoned = {**seasons, 2025: {p: PlayerSeason("RB", 0.0) for p in seasons[2024]}}
    a = fit_curves(seasons, births, until=2024, top={"RB": 10_000})
    b = fit_curves(poisoned, births, until=2024, top={"RB": 10_000})
    assert a.curves == b.curves
    assert a.pairs == b.pairs
    with pytest.raises(ValueError, match="no season"):
        fit_curves(seasons, births, until=1999)


def test_several_seasons_ahead_chain_the_one_season_steps() -> None:
    assert TRUE.ahead(25.0, 0) == 1.0
    assert TRUE.ahead(25.0, 3) == pytest.approx(
        TRUE.one_season(25) * TRUE.one_season(26) * TRUE.one_season(27)
    )
    assert FLAT.ahead(30.0, 5) == 1.0
    with pytest.raises(ValueError, match="seasons"):
        TRUE.ahead(25.0, -1)


def test_players_are_chosen_on_the_season_before() -> None:
    """A player who was relevant in t-1 and then scored nothing in t+1 (retired) is
    followed and counts as 0; a player who only became good in t is not followed."""
    births = {"old": date(1990, 1, 1), "new": date(2000, 1, 1)}
    seasons = {
        2019: {"old": PlayerSeason("WR", 200), "new": PlayerSeason("WR", 1)},
        2020: {"old": PlayerSeason("WR", 180), "new": PlayerSeason("WR", 250)},
        2021: {"new": PlayerSeason("WR", 260)},
    }
    pairs = follow(seasons, births, first=2020, last=2020, top={"WR": 1})
    assert [(p.base, p.later) for p in pairs] == [(180, 0.0)]
    assert relevant(seasons[2020], {"WR": 1}) == {"new": "WR"}


def test_held_out_compares_with_the_flat_baseline() -> None:
    seasons, births = made_up()
    curves = fit_curves(seasons, births, until=2020, top={"RB": 10_000})
    flat = fit_flat(seasons, births, until=2020, top={"RB": 10_000})
    check = held_out(curves, flat, seasons, births, gap=2, top={"RB": 10_000})
    assert check.players > 0
    assert check.curve_error < 0.2 * check.flat_error  # age explains these seasons
    assert check.gain > 3 * check.gain_se > 0
    assert 0 < check.distinct_players < check.players  # players followed from several seasons
    assert all(c.rise == c.fall == 0.0 for c in flat.curves.values())
    assert math.isfinite(check.curve_error)


def test_loading_sleeper_files(tmp_path: Path) -> None:
    stats = tmp_path / "stats-2020.json"
    stats.write_text(
        json.dumps(
            [
                {
                    "player_id": "1",
                    "stats": {"pts_ppr": 100, "gp": 10},
                    "player": {"position": "RB"},
                },
                {"player_id": "2", "stats": {"pts_ppr": 50}, "player": {"position": "K"}},
                {"player_id": "3", "stats": {}, "player": None},
            ]
        )
    )
    season = load_season(stats, scale=1.5)
    assert season == {"1": PlayerSeason("RB", 150.0, 10.0)}
    players = tmp_path / "players.json"
    players.write_text(
        json.dumps({"1": {"birth_date": "1999-05-02"}, "2": {"birth_date": "bad"}, "3": {}})
    )
    assert load_births(players) == {"1": date(1999, 5, 2)}
    players.write_text("[]")
    with pytest.raises(ValueError, match="player list"):
        load_births(players)


def test_the_curves_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from ontheclock import cli

    seasons, births = made_up(first=2014, last=2024, per_age=3)
    stats = tmp_path / "stats"
    stats.mkdir()
    for season, rows in seasons.items():
        # Seasons before 2021 had 16 games: the command stretches them back to 17.
        games = 16 if season < 2021 else 17
        payload = [
            {
                "player_id": pid,
                "stats": {"pts_ppr": row.points * games / 17, "gp": games},
                "player": {"position": "RB"},
            }
            for pid, row in rows.items()
        ]
        (stats / f"stats-{season}.json").write_text(json.dumps(payload))
    (stats / "notes.txt").write_text("ignored")
    players = tmp_path / "players.json"
    players.write_text(
        json.dumps({pid: {"birth_date": b.isoformat()} for pid, b in births.items()})
    )
    base = ["dynasty", "curves", "--stats", str(stats), "--players", str(players)]
    assert cli.main([*base, "--until", "2020", "--gap", "2"]) == 0
    out = capsys.readouterr().out
    assert "seasons 2014-2024, fitted up to 2020" in out
    assert "RB: peak 26" in out
    assert "2 season(s) ahead" in out
    with pytest.raises(SystemExit, match="--games"):
        cli.main([*base, "--until", "2020", "--games", "2024=40"])
    with pytest.raises(SystemExit, match="not a folder"):
        cli.main(
            [
                "dynasty",
                "curves",
                "--stats",
                str(players),
                "--players",
                str(players),
                "--until",
                "2020",
            ]
        )
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(SystemExit, match="stats-<season>"):
        cli.main(
            [
                "dynasty",
                "curves",
                "--stats",
                str(empty),
                "--players",
                str(players),
                "--until",
                "2020",
            ]
        )


def test_season_scale() -> None:
    from ontheclock.dynasty.cli import season_scale

    assert season_scale(2019, {}) == 17 / 16
    assert season_scale(2021, {}) == 1.0
    assert season_scale(2026, {2026: 13}) == 17 / 13


def test_the_check_never_scores_a_season_the_fit_saw() -> None:
    seasons, births = made_up()
    for until in (2016, 2020):
        curves = fit_curves(seasons, births, until=until, top={"RB": 10_000})
        for gap in (1, 2, 3):
            pairs = held_out_pairs(curves, seasons, births, gap=gap, top={"RB": 10_000})
            assert pairs
            assert min(p.season + gap for p in pairs) == until + 1
            assert max(p.season + gap for p in pairs) == max(seasons)


def test_the_standard_error_counts_a_player_once() -> None:
    """Each player's values move together: counted once per player, the standard
    error is wider than one that takes every value as independent."""
    from ontheclock.dynasty.aging import clustered_se

    values = [10.0] * 5 + [-10.0] * 5 + [4.0] * 5 + [-4.0] * 5
    players = ["a"] * 5 + ["b"] * 5 + ["c"] * 5 + ["d"] * 5
    n = len(values)
    naive = math.sqrt(sum(v * v for v in values) / (n - 1) / n)
    clustered = clustered_se(values, players)
    expected = math.sqrt((50**2 + 50**2 + 20**2 + 20**2) * 4 / 3) / n
    assert clustered == pytest.approx(expected)
    assert clustered > 2 * naive
    # One value per player: the same as the usual standard error, up to C / (C - 1).
    assert clustered_se([1.0, 3.0], ["a", "b"]) == pytest.approx(1.0)
    assert clustered_se([1.0, 3.0], ["a", "a"]) == math.inf
    with pytest.raises(ValueError, match="one cluster per value"):
        clustered_se([1.0], [])


def test_a_slope_is_never_carried_past_the_ages_measured() -> None:
    curve = Curve(peak=26.0, level=0.0, rise=0.1, fall=-0.1)
    assert curve.one_season(50.0) == curve.one_season(36.0) < curve.one_season(35.0)
    assert curve.one_season(15.0) == curve.one_season(21.0) < curve.one_season(22.0)


def test_no_side_of_the_peak_rests_on_fewer_than_three_ages() -> None:
    """The youngest age sits far below the rest, every older age falls: the best line
    would put the peak right after that one age, with a huge rising slope (1.7 a year)
    resting on it alone. The peak must have three or more ages, or none, before it."""
    from ontheclock.dynasty.aging import MIN_SIDE, _fit_position

    ages: dict[int, tuple[float, float, float]] = {}
    shape = [(22, -0.6)] + [(a, 0.2 - 0.1 * (a - 23)) for a in range(23, 34)]
    for age, log_ratio in shape:
        ages[age] = (1000.0, 1000.0 * math.exp(log_ratio), age + 0.5)
    curve = _fit_position(ages)
    assert curve.rise < 0.5
    before = sum(1 for _, _, mean_age in ages.values() if mean_age < curve.peak)
    after = len(ages) - before
    assert before == 0 or before >= MIN_SIDE
    assert after == 0 or after >= MIN_SIDE


def test_a_curve_that_is_right_has_no_spread() -> None:
    seasons, births = made_up()
    fitted = fit_curves(seasons, births, until=2024, top={"RB": 10_000})
    # The made-up backs follow the curve exactly: what is left is the fit's own error.
    assert 0 <= fitted.spread["RB"] < 3.0
    assert "QB" not in fitted.spread  # no quarterbacks followed: no spread


def test_the_spread_is_how_far_the_forecasts_miss() -> None:
    seasons, births = made_up()
    curves = fit_curves(seasons, births, until=2024, top={"RB": 10_000})
    # Each season ends 30 points off the true path, up and down in turn. A forecast an
    # odd number of seasons ahead misses by up to 60 (51 at one season, less as the
    # curve shrinks the base's 30), an even number by little (14 to 17).
    shaken = {
        season: {
            pid: PlayerSeason(row.position, row.points + (30.0 if season % 2 else -30.0))
            for pid, row in rows.items()
        }
        for season, rows in seasons.items()
    }
    spread = fit_spread(curves, shaken, births, top={"RB": 10_000})
    # Pooled over gaps 1-5: about 35. One season ahead alone would be 51.
    assert spread["RB"] == pytest.approx(35.4, abs=4)
    assert spread["RB"] > curves.spread["RB"] + 20


def test_the_spread_never_looks_past_until() -> None:
    seasons, births = made_up()
    curves = fit_curves(seasons, births, until=2020, top={"RB": 10_000})
    poisoned = {**seasons, 2023: {p: PlayerSeason("RB", 0.0) for p in seasons[2023]}}
    again = fit_spread(curves, poisoned, births, top={"RB": 10_000})
    assert again == curves.spread
    assert fit_spread(curves, {2030: seasons[2024]}, births) == {}


def test_a_position_followed_too_little_has_no_spread() -> None:
    seasons, births = made_up(first=2018, last=2024, per_age=1)
    few = {season: dict(list(rows.items())[:2]) for season, rows in seasons.items()}
    curves = fit_curves(few, births, until=2024, top={"RB": 10_000})
    pairs = sum(
        len(follow(few, births, first=2019, last=2024 - gap, gap=gap, top={"RB": 10_000}))
        for gap in range(1, SPREAD_GAPS + 1)
    )
    assert pairs < MIN_SPREAD_PAIRS
    assert curves.spread == {}
