from __future__ import annotations

from datetime import date

from ontheclock.news.coverage import coverage
from ontheclock.news.sources import SOURCES

TRADES = SOURCES["nflverse.trades"]
PICKS = SOURCES["nflverse.draft_picks"]
ROSTERS = SOURCES["nflverse.rosters"]


def row(**kw: str) -> dict[str, str]:
    return kw


def test_trades_count_both_teams_inside_the_window_edges_included() -> None:
    rows = [
        row(trade_date="2025-03-01", gave="KC", received="DEN"),  # the first day
        row(trade_date="2025-08-20", gave="GB", received="CHI"),  # the last day
        row(trade_date="2025-02-28", gave="BUF", received="MIA"),  # one day early
        row(trade_date="2025-08-21", gave="NE", received="NYJ"),  # one day late
        row(trade_date="", gave="DAL", received="PHI"),  # no date: skipped
        row(trade_date="soon", gave="SEA", received="SF"),
    ]
    got = coverage(TRADES, rows, date(2025, 3, 1), date(2025, 8, 20))
    assert got.items == 2
    assert got.teams == {"KC", "DEN", "GB", "CHI"}
    assert len(got.missing) == 28
    assert "KC" not in got.missing


def test_old_codes_count_for_the_team_and_unknown_codes_are_dropped() -> None:
    rows = [
        row(trade_date="2019-04-01", gave="OAK", received="XYZ"),
        row(trade_date="2019-04-02", gave="", received="  "),  # nothing usable: not an item
    ]
    got = coverage(TRADES, rows, date(2019, 1, 1), date(2019, 12, 31))
    assert got.teams == {"LV"}
    assert got.items == 1


def test_a_table_with_a_season_column_counts_only_that_season() -> None:
    rows = [
        row(season="2025", team="KC"),
        row(season="2024", team="DEN"),
        row(season="2025", team="GB"),
    ]
    got = coverage(PICKS, rows, date(2025, 3, 1), date(2025, 8, 20), 2025)
    assert got.items == 2
    assert got.teams == {"KC", "GB"}
    both = coverage(PICKS, rows, date(2025, 3, 1), date(2025, 8, 20))  # no season given
    assert both.items == 3


def test_an_undated_table_ignores_the_window() -> None:
    rows = [row(season="2025", team="KC")]
    got = coverage(ROSTERS, rows, date(1990, 1, 1), date(1990, 1, 2))
    assert got.items == 1


def test_a_date_with_a_time_after_it_still_counts() -> None:
    rows = [row(trade_date="2025-03-01T10:30:00Z", gave="KC", received="DEN")]
    got = coverage(TRADES, rows, date(2025, 3, 1), date(2025, 3, 1))
    assert got.items == 1
    cut = coverage(
        TRADES,
        [row(trade_date="2025-03-0", gave="KC", received="DEN")],
        date(2025, 3, 1),
        date(2025, 3, 31),
    )
    assert cut.items == 0  # too short to be a date: skipped
