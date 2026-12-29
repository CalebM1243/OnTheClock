"""A Yahoo league as the draft context: roster, scoring by Yahoo's names, the order."""

from __future__ import annotations

from typing import Any

import pytest

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.yahoo.mapping import (
    build_context,
    context_for_order,
    map_roster,
    map_scoring,
)
from ontheclock.adapters.yahoo.schemas import YahooLeague, YahooStatRule
from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Platform, RosterSlot
from tests.yahoo_helpers import (
    ORDER,
    ROUNDS,
    TEAM_IDS,
    rule,
    snake_owners,
    yahoo_league,
)


def league(**kwargs: Any) -> YahooLeague:
    return YahooLeague.model_validate(yahoo_league(**kwargs))


def scored(*rules: dict[str, Any]) -> tuple[dict[str, float], tuple[int, ...]]:
    scoring, unread = map_scoring([YahooStatRule.model_validate(r) for r in rules])
    return scoring.raw, unread


def test_the_context_of_a_league() -> None:
    context, unread = build_context(league(), draft_id="yahoo-x", league_id="55", season="2027")
    assert unread == ()
    assert context.platform is Platform.YAHOO
    assert context.settings.teams == 12
    assert context.settings.rounds == ROUNDS
    assert context.settings.draft_type is DraftType.SNAKE
    assert context.settings.pick_timer_seconds == 60
    assert context.league_kind is LeagueKind.REDRAFT
    assert context.status is DraftStatus.PRE_DRAFT
    assert context.roster.reserve_slots == 1
    assert context.roster.count(RosterSlot.FLEX) == 1
    assert context.roster.count(RosterSlot.BENCH) == 6
    assert context.slot_to_manager_id == {}  # Yahoo has not set the order yet
    assert context.start_time is not None
    assert context.start_time.year == 2027
    assert [m.platform_id for m in context.managers] == [str(t) for t in TEAM_IDS]


def test_the_order_yahoo_set_is_the_columns() -> None:
    positions = {team: place for place, team in enumerate(ORDER, start=1)}
    context, _ = build_context(
        league(draft_positions=positions), draft_id="d", league_id="1", season="2027"
    )
    assert context.slot_to_manager_id == {place: str(team) for place, team in enumerate(ORDER, 1)}
    assert context.has_pick_order
    assert context.owner_of_pick(1) == "7"
    assert context.owner_of_pick(13) == "6"  # round two runs backwards


def test_an_order_with_a_team_missing_is_not_taken() -> None:
    positions = {team: place for place, team in enumerate(ORDER, start=1)}
    positions[3] = 1  # two teams in column 1
    context, _ = build_context(
        league(draft_positions=positions), draft_id="d", league_id="1", season="2027"
    )
    assert context.slot_to_manager_id == {}


def test_status_and_keepers() -> None:
    drafting, _ = build_context(
        league(status="drafting"), draft_id="d", league_id="1", season="2027"
    )
    assert drafting.status is DraftStatus.DRAFTING
    done, _ = build_context(league(status="postdraft"), draft_id="d", league_id="1", season="2027")
    assert done.status is DraftStatus.COMPLETE
    keepers, _ = build_context(league(keeper_count=2), draft_id="d", league_id="1", season="2027")
    assert keepers.league_kind is LeagueKind.KEEPER


@pytest.mark.parametrize(
    ("kwargs", "words"),
    [
        ({"is_auction": True}, "auction"),
        ({"draft_type": "auction"}, "auction"),
        ({"draft_type": "offline"}, "no live draft room"),
        ({"draft_type": "autopick"}, "no live draft room"),
        ({"draft_type": "weird"}, "unknown Yahoo draft type"),
        ({"team_ids": []}, "no teams"),
        ({"roster": []}, "no roster slots"),
        ({"roster": [{"position": "BN", "count": 101}]}, "no roster slots"),
    ],
)
def test_a_league_that_cannot_be_followed_says_why(kwargs: dict[str, Any], words: str) -> None:
    with pytest.raises(UnexpectedPayloadError, match=words):
        build_context(league(**kwargs), draft_id="d", league_id="1", season="2027")


def test_a_team_listed_twice_is_refused() -> None:
    with pytest.raises(UnexpectedPayloadError, match="twice"):
        build_context(league(team_ids=[1, 1, 2]), draft_id="d", league_id="1", season="2027")


def test_a_draft_with_no_type_is_a_live_one() -> None:
    context, _ = build_context(league(draft_type=None), draft_id="d", league_id="1", season="2027")
    assert context.settings.draft_type is DraftType.SNAKE


# ------------------------------------------------------------------------- roster


def test_every_lineup_label_has_a_slot_and_an_unknown_one_is_a_bench_spot() -> None:
    labels = ["QB", "RB", "WR", "TE", "W/R/T", "W/T", "W/R", "Q/W/R/T", "K", "DEF", "DL", "LB"]
    roster = map_roster(
        YahooLeague.model_validate(
            {"roster_positions": [{"position": p, "count": 1} for p in labels]}
        )
    )
    assert roster.slots == {
        RosterSlot.QB: 1,
        RosterSlot.RB: 1,
        RosterSlot.WR: 1,
        RosterSlot.TE: 1,
        RosterSlot.FLEX: 1,
        RosterSlot.REC_FLEX: 1,
        RosterSlot.WRRB_FLEX: 1,
        RosterSlot.SUPER_FLEX: 1,
        RosterSlot.K: 1,
        RosterSlot.DEF: 1,
        RosterSlot.DL: 1,
        RosterSlot.LB: 1,
    }
    assert roster.is_superflex
    odd = map_roster(
        YahooLeague.model_validate(
            {"roster_positions": [{"position": "QB", "count": 1}, {"position": "P", "count": 2}]}
        )
    )
    assert odd.slots == {RosterSlot.QB: 1, RosterSlot.BENCH: 2}


def test_reserve_slots_are_not_drafted_and_labels_ignore_spacing_and_case() -> None:
    roster = map_roster(
        YahooLeague.model_validate(
            {
                "roster_positions": [
                    {"position": "w / r / t", "count": 2},
                    {"position": "IR+", "count": 1},
                    {"position": "IR", "count": 2},
                ]
            }
        )
    )
    assert roster.slots == {RosterSlot.FLEX: 2}
    assert roster.reserve_slots == 3


# ------------------------------------------------------------------------ scoring


def test_the_standard_scoring_is_read_by_name() -> None:
    raw, unread = scored(
        rule("Passing Yards", 0.04),
        rule("Passing Touchdowns", 4),
        rule("Interceptions Thrown", -2),
        rule("Rushing Yards", 0.1),
        rule("Receptions", 0.5),
        rule("Fumble Lost", -2),
    )
    assert unread == ()
    assert raw == {
        "pass_yd": 0.04,
        "pass_td": 4,
        "pass_int": -2,
        "rush_yd": 0.1,
        "rec": 0.5,
        "fum_lost": -2,
    }


def test_the_short_name_is_read_too() -> None:
    raw, unread = scored(
        {"display_name": "Pass Yds", "value": 0.05},
        {"display_name": "Rec TD", "value": 6, "position_type": "O"},
    )
    assert unread == ()
    assert raw == {"pass_yd": 0.05, "rec_td": 6}


def test_points_arrive_as_numbers_or_as_text() -> None:
    raw, _ = scored(rule("Passing Yards", "0.04"), rule("Receptions", " 1 "))
    assert raw == {"pass_yd": 0.04, "rec": 1.0}


def test_fractional_points_keep_their_value() -> None:
    raw, _ = scored(rule("Rushing Yards", 0.125), rule("Completions", 0.1))
    assert raw == {"rush_yd": 0.125, "pass_cmp": 0.1}


def test_a_category_that_covers_returns_pays_both_kinds() -> None:
    raw, _ = scored(rule("Return Yards", 0.05), rule("2-point Conversion", 2))
    assert raw == {
        "kr_yd": 0.05,
        "pr_yd": 0.05,
        "pass_2pt": 2,
        "rush_2pt": 2,
        "rec_2pt": 2,
    }


def test_yardage_bonuses_are_read_at_the_targets_sleeper_has() -> None:
    raw, unread = scored(
        rule(
            "Passing Yards",
            0.04,
            stat_id=4,
            bonuses=[{"target": 300, "points": 3}, {"target": 400, "points": 2}],
        ),
        rule("Rushing Yards", 0.1, stat_id=9, bonuses=[{"target": 100, "points": 2}]),
    )
    assert unread == ()
    assert raw["bonus_pass_yd_300"] == 3
    assert raw["bonus_pass_yd_400"] == 2
    assert raw["bonus_rush_yd_100"] == 2


def test_a_bonus_at_another_target_is_reported_not_guessed() -> None:
    raw, unread = scored(
        rule("Passing Yards", 0.04, stat_id=4, bonuses=[{"target": 350, "points": 3}])
    )
    assert unread == (4,)
    assert raw["yahoo_stat_4"] == 3
    assert "bonus_pass_yd_300" not in raw


def test_kicker_distances_are_matched_to_the_bands_they_cover() -> None:
    raw, unread = scored(
        rule("Field Goals 0-19 Yards", 3, "K"),
        rule("Field Goals 30-39 Yards", 3, "K"),
        rule("Field Goals 40-49 Yards", 4, "K"),
        rule("Field Goals 50+ Yards", 5, "K"),
        rule("Field Goals Missed 40-49 Yards", -1, "K", stat_id=77),
        rule("Point After Attempt Made", 1, "K"),
        rule("Point After Attempt Missed", -1, "K"),
    )
    assert unread == ()
    assert raw == {
        "fgm_0_19": 3,
        "fgm_30_39": 3,
        "fgm_40_49": 4,
        "fgm_50p": 5,
        "fgmiss_40_49": -1,
        "xpm": 1,
        "xpmiss": -1,
    }


def test_a_finer_band_past_fifty_yards_is_read_when_yahoo_names_exactly_it() -> None:
    raw, unread = scored(
        rule("Field Goals 50-59 Yards", 5, "K"), rule("Field Goals 60+ Yards", 6, "K")
    )
    assert unread == ()
    assert raw == {"fgm_50_59": 5, "fgm_60p": 6}


def test_a_plain_field_goal_pays_every_one() -> None:
    raw, _ = scored(rule("Field Goal", 3, "K"), rule("Field Goal Missed", -1, "K"))
    assert raw == {"fgm": 3, "fgmiss": -1}


def test_a_distance_band_of_a_different_shape_is_reported() -> None:
    raw, unread = scored(rule("Field Goals 0-24 Yards", 3, "K", stat_id=40))
    assert unread == (40,)
    assert raw == {"yahoo_stat_40": 3}


def test_the_defense_points_allowed_bands_are_matched() -> None:
    raw, unread = scored(
        rule("Points Allowed 0", 10, "DT"),
        rule("Points Allowed 1-6", 7, "DT"),
        rule("Points Allowed 7-13", 4, "DT"),
        rule("Points Allowed 14-20", 1, "DT"),
        rule("Points Allowed 21-27", 0, "DT"),
        rule("Points Allowed 28-34", -1, "DT"),
        rule("Points Allowed 35+", -4, "DT"),
    )
    assert unread == ()
    assert raw["pts_allow_0"] == 10
    assert raw["pts_allow_1_6"] == 7
    assert raw["pts_allow_35p"] == -4
    assert raw["pts_allow_21_27"] == 0


def test_one_band_that_spans_two_of_sleepers_pays_both() -> None:
    raw, unread = scored(
        rule("Defensive Yards Allowed 300-399", 0.5, "DT"),
        rule("Defensive Yards Allowed Less than 100", 5, "DT"),
        rule("Defensive Yards Allowed 500+", -3, "DT"),
    )
    assert unread == ()
    assert raw == {
        "yds_allow_300_349": 0.5,
        "yds_allow_350_399": 0.5,
        "yds_allow_0_100": 5,
        "yds_allow_500_549": -3,
        "yds_allow_550p": -3,
    }


def test_team_defense_counting_stats() -> None:
    raw, unread = scored(
        rule("Sacks Recorded", 1, "DT"),
        rule("Interceptions Made", 2, "DT"),
        rule("Fumbles Recovered", 2, "DT"),
        rule("Safeties", 2, "DT"),
        rule("Touchdowns", 6, "DT"),
        rule("Blocked Kicks", 2, "DT"),
        rule("Return Touchdowns", 6, "DT"),
    )
    assert unread == ()
    assert raw == {
        "sack": 1,
        "int": 2,
        "fum_rec": 2,
        "safe": 2,
        "def_td": 6,
        "blk_kick": 2,
        "def_st_td": 6,
    }


def test_the_same_name_means_what_its_group_says() -> None:
    """``Sack`` costs a quarterback a point but earns a defense one."""
    offense, _ = scored(rule("Times Sacked", -1, "O"))
    defense, _ = scored(rule("Sacks Recorded", 1, "DT"))
    assert offense == {"pass_sack": -1}
    assert defense == {"sack": 1}
    mixed, _ = scored({"display_name": "Sack", "value": 1, "position_type": "DT"})
    assert mixed == {"sack": 1}


def test_what_no_key_can_say_is_reported_by_its_id_and_kept_in_raw() -> None:
    raw, unread = scored(
        rule("Passing Yards", 0.04, stat_id=4),
        rule("Tackles for Loss", 1, "DT", stat_id=71),
        rule("4th Down Stops", 2, "DT", stat_id=72),
        rule("40+ Yard Rushing Attempts", 1, stat_id=70),
        rule("Solo Tackles", 1, "D", stat_id=80),
        {"name": "A Brand New Stat", "value": 3},
    )
    assert unread == (-6, 70, 71, 72, 80)
    assert raw["yahoo_stat_71"] == 1
    assert raw["yahoo_stat_-6"] == 3
    assert raw["pass_yd"] == 0.04


def test_a_rule_that_pays_nothing_is_not_worth_reporting() -> None:
    raw, unread = scored(rule("Tackles for Loss", 0, "DT", stat_id=71), {"name": "Nothing"})
    assert unread == ()
    assert raw == {}


def test_the_named_fields_follow_the_raw_ones() -> None:
    scoring, _ = map_scoring(
        [
            YahooStatRule.model_validate(rule("Receptions", 1)),
            YahooStatRule.model_validate(rule("Passing Touchdowns", 6)),
        ]
    )
    assert scoring.points_per_reception == 1
    assert scoring.passing_td_points == 6
    without, _ = map_scoring([])
    assert without.passing_td_points == 4.0
    assert without.raw == {}


# ---------------------------------------------------------------------- the order


def context() -> Any:
    return build_context(league(), draft_id="d", league_id="1", season="2027")[0]


def test_the_order_settles_the_columns_and_there_are_no_traded_picks() -> None:
    updated = context_for_order(context(), snake_owners(ORDER))
    assert updated is not None
    assert updated.slot_to_manager_id == {n: str(t) for n, t in enumerate(ORDER, start=1)}
    assert updated.traded_picks == ()
    assert updated.has_pick_order
    assert [updated.owner_of_pick(n) for n in (1, 12, 13, 24)] == ["7", "6", "6", "7"]
    assert {m.platform_id: m.draft_slot for m in updated.managers}["11"] == 3


def test_a_league_still_filling_is_given_its_real_size_by_the_order() -> None:
    few = build_context(
        league(team_ids=[1, 2, 3, 4, 5, 6, 7, 8]), draft_id="d", league_id="1", season="2027"
    )[0]
    assert few.settings.teams == 8
    updated = context_for_order(few, snake_owners(ORDER))
    assert updated is not None
    assert updated.settings.teams == 12
    assert updated.settings.rounds == ROUNDS
    # The teams that had not joined are there now, named by number.
    assert {m.platform_id for m in updated.managers} == {str(t) for t in TEAM_IDS}
    assert updated.manager("12").team_name == "Team 12"


def test_a_traded_pick_is_found_by_comparing_the_owners_with_the_snake() -> None:
    owners = snake_owners(ORDER)
    owners[14] = 7  # pick 15 (round 2, column 10's) belongs to team 7 now
    updated = context_for_order(context(), owners)
    assert updated is not None
    assert [(t.round, t.original_manager_id, t.owner_manager_id) for t in updated.traded_picks] == [
        (2, "4", "7")
    ]
    assert updated.owner_of_pick(15) == "7"
    assert updated.owner_of_pick(16) == "10"


def test_a_traded_first_round_pick_leaves_the_columns_to_what_yahoo_set_before() -> None:
    positions = {team: place for place, team in enumerate(ORDER, start=1)}
    set_before = build_context(
        league(draft_positions=positions), draft_id="d", league_id="1", season="2027"
    )[0]
    owners = snake_owners(ORDER)
    owners[1] = 7  # team 7 holds picks 1 and 2
    updated = context_for_order(set_before, owners)
    assert updated is not None
    assert updated.slot_to_manager_id == set_before.slot_to_manager_id
    assert updated.owner_of_pick(2) == "7"
    # With no order set before, the columns are not guessed.
    unknown = context_for_order(context(), owners)
    assert unknown is not None
    assert unknown.slot_to_manager_id == {}
    assert not unknown.has_pick_order


def test_an_order_that_makes_no_draft_is_not_used() -> None:
    assert context_for_order(context(), []) is None
    assert context_for_order(context(), snake_owners(ORDER)[:-1]) is None  # 179 picks, 12 teams


def test_more_rounds_than_the_roster_gives_bench_spots() -> None:
    updated = context_for_order(context(), snake_owners(ORDER, rounds=ROUNDS + 2))
    assert updated is not None
    assert updated.settings.rounds == ROUNDS + 2
    assert updated.roster.count(RosterSlot.BENCH) == 8


@pytest.mark.parametrize(
    ("group", "name", "key"),
    [
        ("O", "Fumbles Lost", "fum_lost"),
        ("O", "Fum Lost", "fum_lost"),
        ("O", "Fumble Lost", "fum_lost"),
        ("DT", "Fum Rec", "fum_rec"),
        ("DT", "Fumbles Recovered", "fum_rec"),
        ("DT", "Points Allowed 0 points", "pts_allow_0"),
        ("DT", "Pts Allow 0", "pts_allow_0"),
        ("DT", "Points Allowed 0", "pts_allow_0"),
        ("DT", "Points Allowed 1-6", "pts_allow_1_6"),
        ("DT", "Pts Allow 35+", "pts_allow_35p"),
        ("DT", "Ret TD", "def_st_td"),
        ("DT", "Return Touchdowns", "def_st_td"),
        ("DT", "Return Touchdown", "def_st_td"),
        ("O", "Offensive Fumble Return TD", "fum_rec_td"),
        ("O", "Receiving Touchdown", "rec_td"),
        ("O", "Passing TDs", "pass_td"),
        ("O", "Pass Yds", "pass_yd"),
    ],
)
def test_names_are_read_however_a_league_words_them(group: str, name: str, key: str) -> None:
    raw, unread = scored(rule(name, 1.0, group))
    assert key in raw, (name, raw)
    assert unread == ()
