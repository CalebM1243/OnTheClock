import math

import pytest

from ontheclock.domain.enums import Position
from ontheclock.dynasty.aging import PlayerSeason
from ontheclock.dynasty.rookies import (
    Line,
    RookieSeason,
    check_class,
    fit_rookie_map,
    rookie_seasons_played,
)
from ontheclock.prediction.adp import AdpEntry, AdpTable


def table(*entries: tuple[str, Position | None, float]) -> AdpTable:
    return AdpTable(
        key="rookie",
        drafts=10,
        entries=tuple(
            AdpEntry(player_id=p, position=pos, adp=adp, sd=1.0, drafted_share=1.0)
            for p, pos, adp in entries
        ),
    )


def test_seasons_played_follow_each_rookie_and_stop_at_until() -> None:
    tables = {
        2022: table(
            ("a", Position.RB, 2.0),
            ("b", Position.WR, 10.0),
            ("c", None, 3.0),
            ("d", Position.LB, 4.0),
        )
    }
    stats = {
        2022: {"a": PlayerSeason("RB", 150.0)},
        2023: {"a": PlayerSeason("RB", 200.0), "b": PlayerSeason("WR", 90.0)},
        2024: {"a": PlayerSeason("RB", 999.0)},
    }
    rows = rookie_seasons_played(tables, stats, until=2023)
    got = {(r.player_id, r.career_season): r.points for r in rows}
    # b missing from 2022 scored 0; 2024 is past `until`; c has no position; d is a
    # defender, whom the stats never hold.
    assert got == {("a", 0): 150.0, ("a", 1): 200.0, ("b", 0): 0.0, ("b", 1): 90.0}


def rows_on_a_line(drafted: int, level: float, slope: float) -> list[RookieSeason]:
    return [
        RookieSeason(f"{drafted}-{n}", "WR", drafted, float(adp), 0, level + slope * math.log(adp))
        for n, adp in enumerate((1, 2, 4, 8, 12, 16, 24, 36, 48))
    ]


def test_the_map_finds_the_line_and_floors_at_zero() -> None:
    fitted = fit_rookie_map(rows_on_a_line(2021, 200.0, -40.0), until=2021)
    line = fitted.lines[("WR", 0)]
    assert line.level == pytest.approx(200.0)
    assert line.slope == pytest.approx(-40.0)
    assert line.rookies == 9
    assert fitted.expected("WR", 1.0, 0) == pytest.approx(200.0)
    assert fitted.expected("WR", 1e6, 0) == 0.0
    assert fitted.expected("RB", 1.0, 0) is None
    assert fitted.expected("WR", 1.0, 1) is None


def test_the_map_never_sees_a_season_after_until() -> None:
    rows = rows_on_a_line(2021, 200.0, -40.0) + rows_on_a_line(2022, 900.0, -40.0)
    assert fit_rookie_map(rows, until=2021).lines[("WR", 0)].rookies == 9


def test_too_few_rookies_fit_nothing() -> None:
    assert fit_rookie_map(rows_on_a_line(2021, 1, 1)[:7], until=2030).lines == {}


def test_a_flat_line_when_every_adp_is_the_same() -> None:
    rows = [RookieSeason(str(n), "TE", 2021, 5.0, 0, float(n)) for n in range(10)]
    assert fit_rookie_map(rows, until=2021).lines[("TE", 0)] == Line(4.5, 0.0, 10, first=5.0)


def test_check_scores_a_class_on_what_was_known_before() -> None:
    rows = rows_on_a_line(2021, 200.0, -40.0) + rows_on_a_line(2022, 200.0, -40.0)
    check = check_class(rows, 2022, 0)
    assert check.rookies == 9
    assert check.map_error == pytest.approx(0.0, abs=1e-9)
    assert check.flat_error > 30
    with pytest.raises(ValueError, match="nothing to check"):
        check_class(rows, 2021, 0)


def test_the_flat_mean_never_includes_the_season_being_scored() -> None:
    # Class 2021 scored 100 each; class 2022 scored 300 each. Scoring 2022 may only
    # compare against 2021's mean (100), not a mean that already holds 2022's points.
    rows = [
        RookieSeason(f"{drafted}-{n}", "RB", drafted, float(n + 1), 0, points)
        for drafted, points in ((2021, 100.0), (2022, 300.0))
        for n in range(9)
    ]
    check = check_class(rows, 2022, 0)
    assert check.flat_error == pytest.approx(200.0)
    assert check.map_error == pytest.approx(200.0)


def test_a_line_is_not_carried_before_its_earliest_pick() -> None:
    line = Line(level=300.0, slope=-50.0, rookies=20, first=4.0)
    assert line.at(1.0) == line.at(4.0) == pytest.approx(300.0 - 50.0 * math.log(4.0))
    assert line.at(8.0) == pytest.approx(300.0 - 50.0 * math.log(8.0))
    rows = [
        RookieSeason(str(n), "QB", 2022, adp=float(4 + n), career_season=0, points=200.0 - n)
        for n in range(10)
    ]
    fitted = fit_rookie_map(rows, until=2022).lines[("QB", 0)]
    assert fitted.first == 4.0
    assert fitted.at(1.0) == fitted.at(4.0)
