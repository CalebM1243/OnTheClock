"""The injury fit, on made-up players with known answers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from ontheclock.cli import main
from ontheclock.news import fit as ft
from ontheclock.news.effects import parse_effects
from ontheclock.news.fit import (
    FitError,
    Sample,
    effect_map_text,
    fit,
    load_samples,
    samples,
    season_lines,
    shrink,
)
from ontheclock.nflverse.cache import Cache


def stat(player: str, week: int, points: float = 10.0, **changes: Any) -> dict[str, str]:
    row = {
        "player_id": player,
        "season": "2020",
        "week": str(week),
        "season_type": "REG",
        "position": "RB",
        "fantasy_points_ppr": str(points),
    }
    return row | {k: str(v) for k, v in changes.items()}


def full(season: int, *extra: dict[str, str]) -> list[dict[str, str]]:
    """A finished season: a filler player in the last week, and ``extra``."""
    return [stat("filler", ft.season_games(season) + 1, 0.0), *extra]


def roster(player: str, status: str = "ACT", abbr: str = "A01", **changes: str) -> dict[str, str]:
    row = {
        "gsis_id": player,
        "week": "1",
        "position": "RB",
        "status": status,
        "status_description_abbr": abbr,
    }
    return row | changes


def test_a_season_is_16_games_before_2021_and_17_from_then() -> None:
    assert ft.season_games(2020) == 16
    assert ft.season_games(2021) == 17


def test_points_and_games_count_regular_season_skill_weeks_only() -> None:
    rows = full(
        2020,
        stat("a", 1, 7.5),
        stat("a", 2, 2.5),
        stat("a", 19, 99.0, season_type="POST"),
        stat("k", 1, 5.0, position="K"),
    )
    lines = season_lines(rows, 2020)
    assert lines["a"] == ft.SeasonLine(10.0, 2)
    assert "k" not in lines


@pytest.mark.parametrize(("season", "last"), [(2020, 16), (2021, 17)])
def test_an_unfinished_season_is_refused(season: int, last: int) -> None:
    with pytest.raises(FitError, match="not a full season"):
        season_lines([stat("a", last)], season)


@pytest.mark.parametrize("value", ["x", "nan"])
def test_bad_points_are_refused(value: str) -> None:
    with pytest.raises(FitError):
        season_lines(full(2020, stat("a", 1, fantasy_points_ppr=value)), 2020)


def test_missing_columns_are_refused() -> None:
    bare = {"season_type": "REG", "week": "1"}
    with pytest.raises(FitError, match="no usable week or PPR points"):
        season_lines([bare], 2020)
    with pytest.raises(FitError, match="lacks column"):
        samples([{"gsis_id": "a"}], {}, {}, 2020)


def test_the_population_and_each_players_share_of_games() -> None:
    previous = {
        "star": ft.SeasonLine(80.0, 10),  # exactly 8 a game
        "bench": ft.SeasonLine(79.0, 10),
        "gone": ft.SeasonLine(200.0, 10),
        "late": ft.SeasonLine(200.0, 10),
        "kicker": ft.SeasonLine(200.0, 10),
    }
    current = {"star": ft.SeasonLine(32.0, 8)}
    rows = [
        roster("star", "INA"),
        roster("star", "ACT"),  # listed twice: the first counts
        roster("bench"),
        roster("gone", "RES", "R48"),
        roster("late", week="2"),
        roster("kicker", position="K"),
        roster("rookie"),
        roster(""),
    ]
    found = {s.player_id: s for s in samples(rows, previous, current, 2020)}
    assert set(found) == {"star", "gone"}
    assert found["star"].games == 0.5  # 8 of 16
    assert found["star"].points == 0.25  # 32 of the 128 that 8 a game would give
    assert found["star"].classes == ("injury:out_short",)
    assert (found["gone"].games, found["gone"].points) == (0.0, 0.0)  # no stat line
    assert found["gone"].classes == ("injury:out_long",)
    later = samples(rows, previous, current, 2021)
    star = next(s for s in later if s.player_id == "star")
    assert (star.games, star.points) == pytest.approx((8 / 17, 32 / 136))


@pytest.mark.parametrize(
    ("status", "abbr", "expected"),
    [
        ("INA", "I01", ("injury:out_short",)),
        ("PUP", "", ("injury:out_long",)),
        ("RES", "R04", ("injury:out_long",)),
        ("RES", "R48", ("injury:out_long",)),
        ("RES", "P04", ("injury:out_long",)),
        ("RES", "R01", ()),
        ("ACT", "A01", ()),
    ],
)
def test_which_statuses_fall_in_which_class(
    status: str, abbr: str, expected: tuple[str, ...]
) -> None:
    previous = {"a": ft.SeasonLine(100.0, 10)}
    assert samples([roster("a", status, abbr)], previous, {}, 2020)[0].classes == expected


def people(count: int, share: float, status: str, key: str | None, tag: str) -> list[Sample]:
    classes = () if key is None else (key,)
    return [Sample(f"{tag}{i}", 2020, share, share, status, classes) for i in range(count)]


def test_a_known_share_relative_to_active_players_shrunk_toward_one() -> None:
    population = [
        *people(20, 0.8, "ACT", None, "a"),
        *people(20, 0.4, "PUP", "injury:out_long", "p"),
        *people(14, 0.4, "INA", "injury:out_short", "i"),
    ]
    short, long = fit(population)
    assert long.n == 20
    assert long.mean == pytest.approx(0.5)
    assert (long.low, long.high) == pytest.approx((0.5, 0.5))
    assert long.share == pytest.approx((20 * 0.5 + 10) / 30)
    assert short.n == 14
    assert short.share is None
    assert short.refused == "fewer than 15 players"
    assert shrink(0.5, 20) == pytest.approx(2 / 3)


def test_fifteen_players_are_enough() -> None:
    population = [
        *people(5, 0.8, "ACT", None, "a"),
        *people(15, 0.4, "INA", "injury:out_short", "i"),
    ]
    short, long = fit(population)
    assert short.share == pytest.approx((15 * 0.5 + 10) / 25)
    assert long.n == 0
    assert long.refused == "no players"
    assert long.mean is None


def test_an_interval_that_includes_one_is_not_priced() -> None:
    population = [
        *people(10, 0.5, "ACT", None, "a"),
        *people(8, 0.1, "INA", "injury:out_short", "low"),
        *people(8, 0.9, "INA", "injury:out_short", "high"),
    ]
    short = fit(population)[0]
    assert short.mean == pytest.approx(1.0)
    assert short.low is not None
    assert short.high is not None
    assert short.low < 1 < short.high
    assert short.refused == "the interval reaches 1"
    assert short.share is None


def test_a_players_seasons_are_resampled_together() -> None:
    one = [Sample("p", y, 0.2, 0.2, "INA", ("injury:out_short",)) for y in range(10)]
    two = [Sample("q", y, 0.6, 0.6, "INA", ("injury:out_short",)) for y in range(10)]
    short = fit([*people(5, 1.0, "ACT", None, "a"), *one, *two])[0]
    assert (short.low, short.high) == pytest.approx((0.2, 0.6))


def test_games_are_priced_and_points_only_reported() -> None:
    hurt = [
        Sample(f"h{i}", 2020 + i % 2, 0.6, 0.3, "INA", ("injury:out_short",)) for i in range(20)
    ]
    healthy = [Sample(f"a{i}", 2020, 0.8, 1.0, "ACT", ()) for i in range(5)]
    short = fit([*healthy, *hurt])[0]
    assert short.mean == pytest.approx(0.75)
    assert (short.low, short.high) == pytest.approx((0.75, 0.75))
    assert short.points_mean == pytest.approx(0.3)
    assert short.share == pytest.approx((20 * 0.75 + 10) / 30)
    assert short.seasons == "2020-2021"
    assert short.eras == "to 2020: 0.75 (n=10), from 2021: 0.75 (n=10)"


def test_the_eras_are_split_at_2021() -> None:
    old = [Sample(f"o{i}", 2020, 0.2, 0.9, "INA", ("injury:out_short",)) for i in range(2)]
    new = [Sample(f"n{i}", 2021, 0.6, 0.9, "INA", ("injury:out_short",)) for i in range(3)]
    healthy = people(5, 1.0, "ACT", None, "a")
    assert fit([*healthy, *old, *new])[0].eras == "to 2020: 0.20 (n=2), from 2021: 0.60 (n=3)"
    assert fit([*healthy, *new])[0].eras == "from 2021: 0.60 (n=3)"


def test_an_interval_ending_exactly_at_one_is_not_priced() -> None:
    population = [
        *people(5, 1.0, "ACT", None, "a"),
        *people(20, 1.0, "INA", "injury:out_short", "i"),
    ]
    short = fit(population)[0]
    assert short.high == 1.0
    assert short.refused == "the interval reaches 1"


def test_no_active_players_is_refused() -> None:
    with pytest.raises(FitError, match="no active"):
        fit(people(20, 0.5, "INA", "injury:out_short", "i"))


def test_only_priced_classes_reach_the_map() -> None:
    population = [
        *people(20, 0.8, "ACT", None, "a"),
        *people(20, 0.4, "PUP", "injury:out_long", "p"),
    ]
    mapped = parse_effects(effect_map_text(fit(population), 2016, 2025))
    assert list(mapped.effects) == ["injury:out_long"]
    assert mapped.effects["injury:out_long"].games_share == 0.667
    assert "injury:out_long 2020-2020 n=20 0.50 [0.50,0.50]" in mapped.fitted_on
    assert "2016-2025" in mapped.fitted_on
    assert "do not score these on 2025 as unseen" in mapped.fitted_on
    assert "out_long is probably priced too mildly" in mapped.fitted_on
    short_only = [
        *people(20, 0.8, "ACT", None, "a"),
        *people(20, 0.4, "INA", "injury:out_short", "i"),
    ]
    assert "too mildly" not in effect_map_text(fit(short_only), 2016, 2025)
    empty = parse_effects(effect_map_text(fit(people(3, 0.8, "ACT", None, "a")), 2016, 2025))
    assert empty.effects == {}
    assert "none priced" in empty.fitted_on


class FakeCache(Cache):
    def __init__(self, tables: dict[tuple[str, int], list[dict[str, str]]]) -> None:
        self.tables = tables

    def rows(self, table: str, season: int | None = None) -> Any:
        assert season is not None
        return iter(self.tables[(table, season)])


def test_each_season_is_judged_by_the_one_before_it() -> None:
    cache = FakeCache(
        {
            ("player_stats", 2015): full(2015, stat("a", 1)),
            ("player_stats", 2016): full(2016, stat("a", 1, 1.0), stat("a", 2, 1.0)),
            ("player_stats", 2017): full(2017, stat("a", 1)),
            ("weekly_rosters", 2016): [roster("a")],
            ("weekly_rosters", 2017): [roster("a")],
        }
    )
    found = load_samples(cache, 2016, 2017)
    # 1 point a game in 2016, so 2017 has no player
    assert [(s.season, s.games, s.points) for s in found] == [(2016, 2 / 16, 2 / 160)]


def test_seasons_the_status_cannot_be_trusted_for_are_refused() -> None:
    cache = FakeCache({})
    with pytest.raises(FitError, match="not usable before 2016"):
        load_samples(cache, 2015, 2020)
    with pytest.raises(FitError, match="before the first"):
        load_samples(cache, 2020, 2019)


def test_the_command_writes_a_map_the_loader_accepts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    population = [
        *people(20, 0.8, "ACT", None, "a"),
        *people(20, 0.4, "PUP", "injury:out_long", "p"),
    ]
    seen: list[tuple[int, int]] = []

    def fake(cache: Cache, first: int, last: int) -> list[Sample]:
        seen.append((first, last))
        return population

    monkeypatch.setattr("ontheclock.news.cli.load_samples", fake)
    out = tmp_path / "effects.json"
    assert main(["news", "fit-effects", "--data", str(tmp_path), "--out", str(out)]) == 0
    assert seen == [(2016, 2025)]
    text = capsys.readouterr().out
    assert (
        "injury:out_long: n=20 (2020-2020) games 0.50 [0.50, 0.50], points kept 0.50; share 0.667"
        in text
    )
    assert "by era, to 2020: 0.50 (n=20)" in text
    assert "injury:out_short: n=0; not priced: no players" in text
    assert list(parse_effects(out.read_text()).effects) == ["injury:out_long"]


def test_the_command_fails_cleanly_on_an_empty_cache(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "effects.json"
    assert main(["news", "fit-effects", "--data", str(tmp_path), "--out", str(out)]) == 1
    assert "failed: player_stats/2015 is not in the cache" in capsys.readouterr().err
    assert not out.exists()
