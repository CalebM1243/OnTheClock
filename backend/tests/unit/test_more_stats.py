"""The stats table's "More" numbers (issue #3122), by hand."""

from __future__ import annotations

from ontheclock.waivers.more_stats import club_totals, more_numbers, shares, too_few
from ontheclock.waivers.stat_table import Line, per_game

CATCHER = {
    "gp": 1.0,
    "rec_tgt": 10.0,
    "rec": 6.0,
    "rec_yd": 90.0,
    "rec_air_yd": 60.0,
    "rec_yar": 30.0,
    "rec_fd": 3.0,
    "rec_td": 1.0,
    "rec_drop": 2.0,
}
PRESENT = set(CATCHER) | {"rush_fd", "rush_btkl", "rush_yac", "pass_sack"}


def test_each_number_of_a_catcher() -> None:
    found = more_numbers([CATCHER, CATCHER], PRESENT)
    # The touchdowns are first downs too.
    assert found["rec_first_downs"] == 8.0
    assert found["drops"] == 4.0
    assert (found["catch_depth"], found["yac_catch"], found["yards_target"]) == (10.0, 5.0, 9.0)
    # He never ran or passed: nothing, not 0.
    assert (found["broken_tackles"], found["yards_carry"], found["sacks"]) == (None, None, None)


def test_each_number_of_a_runner_and_a_passer() -> None:
    games = [
        {"rush_att": 20.0, "rush_yd": 85.0, "rush_yac": 41.0, "rush_fd": 4.0, "rush_td": 2.0},
        {"pass_att": 40.0, "pass_cmp": 25.0, "pass_yd": 300.0, "pass_td": 3.0, "pass_int": 1.0},
    ]
    found = more_numbers(games, PRESENT)
    assert (found["yards_carry"], found["rush_first_downs"], found["after_contact"]) == (4.2, 6, 41)
    assert (found["yards_attempt"], found["completion_rate"]) == (7.5, 62.5)
    assert (found["td_rate"], found["int_rate"]) == (7.5, 2.5)
    # He carried and others broke tackles, so he broke none; the same for sacks.
    assert (found["broken_tackles"], found["sacks"]) == (0.0, 0.0)


def test_a_stat_nobody_has_is_a_dash_not_a_zero() -> None:
    found = more_numbers([{"rush_att": 5.0, "rec_tgt": 0.0}], {"rush_att", "rec_tgt"})
    assert (found["broken_tackles"], found["drops"], found["after_contact"]) == (None, None, None)
    assert found["yards_target"] is None


def test_air_yards_can_be_below_zero() -> None:
    assert more_numbers([{"rec": 2.0, "rec_air_yd": -3.0}], PRESENT)["catch_depth"] == -1.5


def test_the_fewest_tries_a_rate_needs() -> None:
    season = [{"rec_tgt": 20.0, "rush_att": 29.0, "pass_att": 50.0}]
    assert too_few(season, 18) == ("carries",)
    assert too_few([{"rec_tgt": 2.0, "rush_att": 2.0, "pass_att": 2.0}], 1) == ("passes",)


def test_a_traded_player_has_a_share_of_both_clubs_weeks_only() -> None:
    mine = [
        ((1, "NYJ"), {"gp": 1.0, "rec_tgt": 5.0}),
        ((3, "BUF"), {"gp": 1.0, "rec_tgt": 9.0}),
    ]
    others = [
        ((1, "NYJ"), {"rec_tgt": 15.0, "rush_att": 20.0}),
        ((2, "NYJ"), {"rec_tgt": 30.0}),  # He didn't play: not counted.
        ((3, "BUF"), {"rec_tgt": 41.0, "rush_att": 30.0}),
    ]
    totals = club_totals([*mine, *others])
    assert shares(mine, totals) == {"target_share": 20.0, "carry_share": None}


def test_a_clubs_shares_add_up_to_all_of_it() -> None:
    club = [
        [((1, "KC"), {"gp": 1.0, "rec_tgt": targets}), ((2, "KC"), {"gp": 1.0, "rush_att": 4.0})]
        for targets in (11.0, 7.0, 3.0)
    ]
    totals = club_totals([game for games in club for game in games])
    for name in ("target_share", "carry_share"):
        assert abs(sum(shares(games, totals)[name] or 0.0 for games in club) - 100.0) < 0.2


def test_a_games_average_divides_counts_not_rates_or_shares() -> None:
    more = {"drops": 4.0, "yards_carry": 4.0, "target_share": 20.0, "sacks": None}
    line = Line("1", "A", "WR", "KC", (), 4, 40.0, {"snaps": 50.0}, more)
    assert per_game(line).more == {
        "drops": 1.0,
        "yards_carry": 4.0,
        "target_share": 20.0,
        "sacks": None,
    }
