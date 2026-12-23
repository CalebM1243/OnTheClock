"""Pins found by mutation testing the waiver helper, news windows and season stats.

Each test fails if the named change is made to the code: a boundary moved by one, a
default drifted, or a guard dropped.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.backtest.scoring import league_scoring
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.news import NewsWindow, news_window
from ontheclock.waivers.replay import ReplayLeague, SeatView
from ontheclock.waivers.stats import SeasonStats
from tests.waiver_helpers import make_season, make_stats

EASTERN = ZoneInfo("America/New_York")
RUN = NewsWindow.WAIVER_RUN
GAME = NewsWindow.GAME_DAY


def _et(day: int, hour: int, minute: int = 0) -> datetime:
    """December 2026: the 14th is a Monday, so day 14..20 is Monday..Sunday."""
    return datetime(2026, 12, day, hour, minute, tzinfo=EASTERN)


# ------------------------------------------------------------------------- news


@pytest.mark.parametrize(
    ("at", "expected"),
    [
        (_et(14, 16, 59), None),  # Monday, a minute before the evening news
        (_et(14, 17, 0), GAME),
        (_et(14, 20, 59), GAME),
        (_et(14, 21, 0), None),  # the last kickoff has passed
        (_et(17, 17, 0), GAME),  # Thursday night keeps its own span
        (_et(18, 17, 0), GAME),  # Friday: Christmas and late-season games
        (_et(16, 17, 0), None),  # Wednesday has none
    ],
)
def test_monday_night_is_a_game_window(at: datetime, expected: NewsWindow | None) -> None:
    assert news_window(at, run_day=2) is expected


def test_a_sunday_waiver_day_is_a_valid_run_day() -> None:
    """Sunday (6) is the last valid ``waiver_day_of_week``; it must not read as Wednesday."""
    assert news_window(_et(19, 12, 0), run_day=6) is RUN  # Saturday, a day before
    assert news_window(_et(19, 12, 0)) is GAME  # the same hour with Wednesday's run
    assert news_window(_et(20, 2, 59), run_day=6) is RUN
    assert news_window(_et(20, 8, 0), run_day=6) is GAME  # run is over, Sunday games


def test_the_run_after_a_passed_one_is_a_week_later() -> None:
    """Just after Wednesday's run the next one is 7 days off, so Thursday's own news
    window starts well before it and Tuesday of the next week is inside 24 h of it."""
    assert news_window(_et(16, 3, 1)) is None
    assert news_window(_et(22, 3, 0)) is RUN  # Tuesday 3 AM, a week on
    assert news_window(_et(22, 2, 59)) is None


# ----------------------------------------------------------------------- helper


def _view(budget: int | None = 100) -> SeatView:
    """Week 3 of the made-up season, with two starters missing all year: a proven star
    and a second useful free agent are both worth claiming."""
    stats = make_stats(missing={w: {"w1", "w2"} for w in (1, 2, 3, 4)})
    league = ReplayLeague.build(make_season(stats), stats)
    free = frozenset(stats.positions) - frozenset().union(
        *(league.held_before(t, 1) for t in league.teams)
    )
    return SeatView(
        3, league.weeks, league.initial[1], free, budget, league.roster_cap, league.seats,
        league.stats.positions, Knowledge(league.stats),
    )  # fmt: skip


def test_the_helper_defaults_are_the_tuned_ones() -> None:
    helper = Helper()
    assert (helper.horizon, helper.discount, helper.min_gain) == (4, 0.85, 6.0)
    assert (helper.max_moves, helper.candidates_per_position) == (2, 4)
    assert (helper.dollars_per_point, helper.max_share) == (1.0, 0.5)
    with pytest.raises(FrozenInstanceError):
        helper.horizon = 9  # type: ignore[misc]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"horizon": 1},
        {"max_moves": 0},
        {"candidates_per_position": 1},
        {"discount": 1.0},
        {"max_share": 0.0},
        {"max_share": 1.0},
        {"dollars_per_point": 0.0},
    ],
)
def test_the_smallest_allowed_helper_settings_are_accepted(kwargs: dict[str, float]) -> None:
    Helper(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs",
    [{"discount": 1.01}, {"max_share": -0.01}, {"max_share": 1.01}, {"dollars_per_point": -0.01}],
)
def test_helper_settings_just_outside_the_range_are_refused(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError):  # noqa: PT011
        Helper(**kwargs)  # type: ignore[arg-type]


def test_two_moves_use_different_drops_and_the_budget_that_is_left() -> None:
    view = _view(budget=100)
    first, second = Helper(min_gain=0.0, dollars_per_point=1000.0).claims(view)
    assert first.add != second.add
    assert first.drop is not None
    assert first.drop != second.drop  # the first drop has left the roster
    assert first.bid == 50  # half of the 100
    assert second.bid == 25  # half of the 50 that is left, not of the 100


def test_a_dropped_player_is_not_dropped_again_by_a_later_move() -> None:
    claims = Helper(min_gain=0.0, max_moves=3).claims(_view())
    drops = [c.drop for c in claims]
    assert len(claims) == 3
    assert len(set(drops)) == 3


def test_season_stats_are_immutable() -> None:
    with pytest.raises(FrozenInstanceError):
        make_stats().preseason = {}  # type: ignore[misc]


def test_a_zero_price_per_point_bids_nothing() -> None:
    """The bid is floored at 0, not at a dollar."""
    helper = Helper(dollars_per_point=0.0)
    assert helper._bid(30.0, 100) == 0
    assert helper._bid(30.0, 1) == 0


def test_add_value_returns_the_gain_and_the_drop_for_one_player() -> None:
    view = _view()
    (best,) = Helper(min_gain=0.0, max_moves=1).claims(view)
    gain, drop = Helper().add_value(view, best.add)
    assert isinstance(gain, float)
    assert gain == pytest.approx(best.gain)
    assert drop == best.drop
    assert drop is not None


# ------------------------------------------------------------------------ stats


def _row(pid: str, team: str, pts: float, **stats: float) -> dict[str, object]:
    return {
        "player_id": pid,
        "stats": {"pts_std": pts, **stats},
        "player": {"position": "RB", "team": team},
    }


def test_a_players_preseason_team_counts_for_week_one_and_changes_are_recorded() -> None:
    preseason = STAT_ROWS.validate_python([_row("1", "KC", 170)])
    weekly = [
        STAT_ROWS.validate_python([_row("1", "KC", 8)]),
        STAT_ROWS.validate_python([_row("1", "KC", 8)]),  # same team again: not a change
        STAT_ROWS.validate_python([_row("1", "BUF", 8)]),
    ]
    stats = SeasonStats.build(weekly, preseason, league_scoring(0.0))
    assert stats.teams_seen["1"] == ((0, "KC"), (3, "BUF"))
    assert stats.team_before("1", 1) == "KC"  # the preseason projection's team


def test_has_game_outside_the_season_is_false() -> None:
    stats = make_stats()
    assert stats.has_game("r1", 1) is True
    assert stats.has_game("r1", 0) is False  # not the last week
    assert stats.has_game("r1", stats.weeks + 1) is False


def test_a_team_snap_count_of_one_still_gives_a_share() -> None:
    rows = STAT_ROWS.validate_python([_row("1", "KC", 5, off_snp=1, tm_off_snp=1)])
    assert SeasonStats.build([rows], [], league_scoring(0.0)).snap_share("1", 1) == 1.0
