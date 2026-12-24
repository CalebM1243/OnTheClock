"""When the live helper reads waiver news more often (ontheclock.waivers.news)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from ontheclock.waivers.news import (
    CALM_SECONDS,
    EASTERN,
    QUICK_SECONDS,
    NewsWindow,
    news_window,
    refresh_seconds,
)

RUN = NewsWindow.WAIVER_RUN
GAME = NewsWindow.GAME_DAY


def _et(day: int, hour: int, minute: int = 0) -> datetime:
    """December 2026: the 14th is a Monday, so day 14..20 is Monday..Sunday."""
    return datetime(2026, 12, day, hour, minute, tzinfo=EASTERN)


@pytest.mark.parametrize(
    ("at", "expected"),
    [
        (_et(15, 2, 59), None),  # Tuesday, a minute over a day before the run
        (_et(15, 3, 0), RUN),  # Tuesday 3 AM: the day before Wednesday's run
        (_et(15, 20, 0), RUN),
        (_et(16, 3, 0), RUN),  # the run itself
        (_et(16, 3, 1), None),  # just after: next week's run is far off
        (_et(17, 10, 59), None),  # Thursday morning
        (_et(17, 11, 0), GAME),  # Thanksgiving's games start at 12:30
        (_et(17, 20, 59), GAME),
        (_et(17, 21, 0), None),
        (_et(18, 12, 0), GAME),  # Friday: Christmas and Thanksgiving Friday games
        (_et(18, 21, 0), None),
        (_et(19, 12, 0), GAME),  # Saturday, late in the season
        (_et(16, 12, 0), None),  # Wednesday
        (_et(20, 7, 59), None),  # Sunday morning, before the reports
        (_et(20, 8, 0), GAME),
        (_et(20, 20, 59), GAME),
        (_et(20, 21, 0), None),
        (_et(14, 16, 59), None),  # Monday before the evening game
        (_et(14, 18, 0), GAME),
    ],
)
def test_the_default_wednesday_league(at: datetime, expected: NewsWindow | None) -> None:
    assert news_window(at) is expected


def test_the_leagues_own_run_day() -> None:
    monday_noon = _et(14, 12, 0)
    assert news_window(monday_noon) is None
    assert news_window(monday_noon, run_day=1) is RUN  # Tuesday 3 AM run
    assert news_window(_et(15, 20, 0), run_day=1) is None  # after Tuesday's run
    assert news_window(_et(20, 12, 0), run_day=0) is RUN  # Monday's run beats game day
    for odd in (-1, 7):
        assert news_window(_et(15, 20, 0), run_day=odd) is RUN  # read as Wednesday


def test_daily_waivers_open_every_evening() -> None:
    friday = _et(18, 21, 0)  # six hours before Saturday's 3 AM run
    assert news_window(friday) is None
    assert news_window(friday, daily=True) is RUN
    assert news_window(_et(18, 20, 59), daily=True) is GAME
    assert news_window(_et(19, 3, 0), daily=True) is RUN
    assert news_window(_et(19, 3, 1), daily=True) is None  # before Saturday's span


def test_any_time_zone_and_daylight_saving() -> None:
    # Wednesday 3 AM is 08:00 UTC in winter and 07:00 UTC in summer.
    assert news_window(datetime(2026, 12, 16, 8, 0, tzinfo=UTC)) is RUN
    assert news_window(datetime(2026, 12, 16, 8, 1, tzinfo=UTC)) is None
    assert news_window(datetime(2027, 3, 17, 7, 0, tzinfo=UTC)) is RUN  # after DST began
    assert news_window(datetime(2027, 3, 17, 7, 1, tzinfo=UTC)) is None
    with pytest.raises(ValueError, match="time zone"):
        news_window(datetime(2026, 12, 15, 12, 0))  # noqa: DTZ001


def test_how_often_the_news_is_read() -> None:
    assert refresh_seconds(RUN) == refresh_seconds(GAME) == QUICK_SECONDS == 300
    assert refresh_seconds(None) == CALM_SECONDS == 1800


def _sep(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2027, 9, day, hour, minute, tzinfo=EASTERN)


# Week 1 of 2027: Thursday 9 Sep night, Sunday 12 Sep, Monday 13 Sep night.
WEEK_1 = [_sep(9, 20, 20), _sep(12, 13), _sep(12, 16, 25), _sep(13, 20, 15)]


def test_no_game_day_in_the_week_before_the_opener() -> None:
    for day in (1, 2, 3, 4, 5):  # Wed to Sun before: weekday and hour alone say game day
        noon = _sep(day, 12)
        assert news_window(noon, kickoffs=WEEK_1) is None
    assert news_window(_sep(2, 12)) is GAME  # no schedule: as before
    assert news_window(_sep(2, 12), kickoffs=None) is GAME


def test_game_days_of_the_opening_week() -> None:
    assert news_window(_sep(9, 11), kickoffs=WEEK_1) is GAME
    assert news_window(_sep(10, 12), kickoffs=WEEK_1) is GAME  # the day after the opener
    assert news_window(_sep(12, 9), kickoffs=WEEK_1) is GAME
    assert news_window(_sep(13, 18), kickoffs=WEEK_1) is GAME
    assert news_window(_sep(7, 12), kickoffs=WEEK_1) is RUN  # the day before the run still opens


def test_an_ordinary_week_keeps_every_game_day_window() -> None:
    # 17 to 21 Dec 2026 style week: Thursday night, Saturday, Sunday, Monday night.
    kicks = [_et(17, 20, 15), _et(19, 16, 30), _et(20, 13), _et(21, 20, 15)]
    for at, expected in [
        (_et(17, 11), GAME),
        (_et(18, 12), GAME),
        (_et(19, 12), GAME),
        (_et(20, 8), GAME),
        (_et(21, 17), GAME),
        (_et(21, 21), None),
    ]:
        assert news_window(at, kickoffs=kicks) is expected


def test_the_game_day_reach_is_thirty_six_hours_before_and_after() -> None:
    saturday_first_game = [_sep(11, 16, 30)]  # Sat 4:30 PM
    assert news_window(_sep(10, 12), kickoffs=saturday_first_game) is GAME  # 28.5 h ahead
    assert news_window(_sep(9, 12), kickoffs=saturday_first_game) is None  # 52.5 h ahead
    # Behind: a kickoff more than 36 hours back doesn't make a game day (no abs, no reach).
    monday_night = [_sep(6, 20, 15)]
    assert news_window(_sep(9, 12), kickoffs=monday_night) is None  # 63.75 h after
    assert news_window(_sep(7, 12), kickoffs=monday_night) is RUN  # the run window, not game
    assert news_window(_sep(9, 12), kickoffs=[_sep(8, 12)]) is GAME  # 24 h after
    assert news_window(_sep(9, 12), kickoffs=[]) is None  # a week with no games
