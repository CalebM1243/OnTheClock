"""How a player was used in each game (:func:`ontheclock.waivers.usage_line.usage_weeks`)."""

from __future__ import annotations

import math

from ontheclock.domain.enums import Position
from ontheclock.waivers.usage_line import WeekUsage, usage_weeks

FULL = {
    "off_snp": 45.0,
    "tm_off_snp": 63.0,
    "rec_tgt": 8.0,
    "rush_att": 2.0,
    "rec_rz_tgt": 2.0,
    "rush_rz_att": 1.0,
    "rec_air_yd": 77.0,
}


def test_a_normal_week() -> None:
    assert usage_weeks({3: FULL}, Position.WR) == (
        WeekUsage(3, snaps=71, targets=8, carries=2, near_goal=3),
    )


def test_a_field_the_row_lacks_is_left_out_and_never_a_zero() -> None:
    (week,) = usage_weeks({1: {"off_snp": 30.0, "rush_att": 4.0}}, Position.RB)
    assert week == WeekUsage(1, carries=4)
    (week,) = usage_weeks({1: {"rec_tgt": 3.0, "rec_rz_tgt": 1.0}}, Position.TE)
    assert week == WeekUsage(1, targets=3, near_goal=1)


def test_weeks_come_in_order_and_a_bye_or_a_game_he_never_got_into_has_none() -> None:
    rows = {
        4: FULL,
        2: FULL,
        3: {"gms_active": 1.0, "tm_off_snp": 60.0},  # dressed, never in
    }
    assert [week.week for week in usage_weeks(rows, Position.WR)] == [2, 4]  # 5: a bye


def test_hurt_early_still_shows_his_low_share() -> None:
    (week,) = usage_weeks({1: {"off_snp": 6.0, "tm_off_snp": 60.0}}, Position.RB)
    assert week == WeekUsage(1, snaps=10)


def test_a_traded_player_has_the_share_of_the_team_he_played_for() -> None:
    rows = {1: {"off_snp": 30.0, "tm_off_snp": 60.0}, 2: {"off_snp": 30.0, "tm_off_snp": 75.0}}
    assert [week.snaps for week in usage_weeks(rows, Position.WR)] == [50, 40]


def test_a_quarterback_has_his_passes_and_carries_only() -> None:
    rows = {1: {**FULL, "pass_att": 34.0}}
    assert usage_weeks(rows, Position.QB) == (WeekUsage(1, carries=2, passes=34),)


def test_kickers_defenses_and_unrated_players_have_no_list() -> None:
    for position in (Position.K, Position.DEF, None):
        assert usage_weeks({1: FULL}, position) == ()


def test_a_two_way_player_is_counted_on_offense_only() -> None:
    (week,) = usage_weeks({1: {**FULL, "def_snp": 50.0, "tm_def_snp": 60.0}}, Position.WR)
    assert week.snaps == 71


def test_numbers_that_cannot_be_right_are_left_out() -> None:
    assert usage_weeks({1: {"off_snp": 70.0, "tm_off_snp": 60.0}}, Position.WR) == ()
    (week,) = usage_weeks(
        {1: {"off_snp": math.nan, "rush_att": 2.0, "rec_tgt": -1.0, "tm_off_snp": math.inf}},
        Position.RB,
    )
    assert week == WeekUsage(1, carries=2)
