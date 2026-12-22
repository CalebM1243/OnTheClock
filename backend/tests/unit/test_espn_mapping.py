"""ESPN's league JSON as the shared draft context."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.espn.mapping import (
    PRO_TEAMS,
    SCORING,
    build_context,
    defense_team,
    keeper_picks,
    map_scoring,
    nfl_team,
)
from ontheclock.adapters.espn.schemas import (
    MOCK_LOBBY,
    EspnDraftPick,
    EspnLeague,
    EspnRosterSettings,
    EspnScoringItem,
    EspnTeam,
)
from ontheclock.adapters.sleeper.projections import STANDARD
from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Platform, RosterSlot
from ontheclock.domain.models import DraftContext, SeasonSettings
from ontheclock.sanity.espn_scoring import standard_mock_items
from tests.espn_helpers import PICK_ORDER, espn_league


def context_of(**kwargs: object) -> tuple[DraftContext, tuple[int, ...]]:
    league = EspnLeague.model_validate(espn_league(**kwargs))  # type: ignore[arg-type]
    return build_context(league, draft_id="espn-x", league_id="424242", season="2027")


def test_a_snake_league() -> None:
    league = EspnLeague.model_validate(espn_league())
    context, unmapped = build_context(league, draft_id="espn-x", league_id="424242", season="2027")
    assert context.platform is Platform.ESPN
    assert context.draft_id == "espn-x"
    assert context.league_id == "424242"
    assert context.league_name == "Synthetic League"
    assert context.league_kind is LeagueKind.REDRAFT
    assert context.status is DraftStatus.PRE_DRAFT
    assert context.settings.draft_type is DraftType.SNAKE
    assert context.settings.teams == 10
    # 16 roster spots; the IR slot is not drafted.
    assert context.settings.rounds == 16
    assert context.roster.reserve_slots == 1
    assert context.roster.slots[RosterSlot.FLEX] == 1
    assert context.roster.slots[RosterSlot.BENCH] == 7
    assert context.roster.slots[RosterSlot.DEF] == 1
    assert context.settings.pick_timer_seconds == 90
    assert context.start_time is not None
    # Board columns follow ESPN's pick order (team ids, with a gap where 10 left).
    assert [context.slot_to_manager_id[s] for s in range(1, 11)] == [str(t) for t in PICK_ORDER]
    assert context.manager("11").draft_slot == 3
    assert context.manager("11").team_name == "Team Number 11"
    assert context.manager("11").user_id is None
    assert context.owner_of_pick(1) == "5"
    assert context.owner_of_pick(20) == "5"  # snake
    # A 1-point safety has no Sleeper key.
    assert unmapped == (209,)
    # Limits are left out until it is known that ESPN's room enforces them.
    assert context.roster.position_limits == {}


def accounts(**kwargs: object) -> dict[str, bool | None]:
    context, _ = context_of(**kwargs)
    return {manager.platform_id: manager.has_account for manager in context.managers}


def test_a_mock_lobby_room_says_which_teams_the_computer_drafts() -> None:
    """Only the person's team has an owner there; the rest are ESPN's computer."""
    seats = accounts(teams=[1, 2, 3, 4], pick_order=[1, 2, 3, 4], sub_type=MOCK_LOBBY, owned=[3])
    assert seats == {"1": False, "2": False, "3": True, "4": False}


def test_a_league_does_not_say_who_is_the_computer() -> None:
    """A league team without an owner is waiting for a manager, not a computer's; and
    a kind of room not seen yet is not taken for a mock."""
    for sub_type in (None, "", "NONE", "mockdraft_lobby", "MOCKDRAFT_LOBBY_2"):
        seats = accounts(sub_type=sub_type, owned=[1, 2])
        assert set(seats.values()) == {None}, sub_type


def test_a_mock_read_by_an_older_extension_says_nothing_about_its_seats() -> None:
    assert set(accounts(sub_type=MOCK_LOBBY).values()) == {None}  # no hasOwner sent
    assert set(accounts(owned=[1]).values()) == {None}  # no leagueSubType sent


def test_an_odd_owner_flag_says_nothing_about_that_seat() -> None:
    """Only a plain true or false counts: a seat is not called the computer's (or a
    person's) on a value that merely looks like one."""
    raw = espn_league(teams=[1, 2, 3, 4], pick_order=[1, 2, 3, 4], sub_type=MOCK_LOBBY, owned=[4])
    for team, odd in zip(raw["teams"], (0, "false", None), strict=False):
        team["hasOwner"] = odd
    league = EspnLeague.model_validate(raw)
    context, _ = build_context(league, draft_id="espn-x", league_id="1", season="2027")
    seats = {manager.platform_id: manager.has_account for manager in context.managers}
    assert seats == {"1": None, "2": None, "3": None, "4": True}


def test_ppr_scoring_in_sleeper_keys() -> None:
    context, _ = context_of()
    scoring = context.scoring
    assert scoring.points_per_reception == 1.0
    assert scoring.passing_td_points == 4.0
    assert scoring.raw["pass_yd"] == pytest.approx(0.04)
    assert scoring.raw["pass_int"] == -2.0
    assert scoring.raw["fgm_0_19"] == scoring.raw["fgm_30_39"] == 3.0
    assert scoring.raw["fgm_50p"] == 5.0
    assert scoring.raw["int"] == 2.0
    assert scoring.platform_label is None


def test_every_translated_key_is_a_sleeper_stat_key() -> None:
    known = set(STANDARD) | {
        "rec", "bonus_rec_te", "fum", "fgm_50_59", "fgm_60p", "fgmiss_0_19",
        "fgmiss_20_29", "fgmiss_30_39", "fgmiss_40_49", "fgmiss_50p",
        # All seen in Sleeper's 2025 results payload.
        "pass_att", "pass_cmp", "pass_inc", "pass_fd", "pass_sack", "pass_td_40p",
        "pass_td_50p", "bonus_pass_yd_300", "bonus_pass_yd_400", "rush_att", "rush_fd",
        "rush_td_40p", "rush_td_50p", "bonus_rush_yd_100", "bonus_rush_yd_200", "rec_tgt",
        "rec_fd", "rec_td_40p", "rec_td_50p", "bonus_rec_yd_100", "bonus_rec_yd_200",
        "kr_yd", "pr_yd", "def_kr_yd", "def_pr_yd", "fgm", "fga", "xpa", "def_pass_def",
        "def_2pt", "pts_allow", "yds_allow", "yds_allow_0_100", "yds_allow_100_199",
        "yds_allow_200_299", "yds_allow_300_349", "yds_allow_350_399",
        "yds_allow_400_449", "yds_allow_450_499", "yds_allow_500_549", "yds_allow_550p",
    }  # fmt: skip
    for keys in SCORING.values():
        for key, factor in keys:
            assert key in known
            assert 0 < factor <= 1


def test_per_n_yards_scoring_becomes_per_yard() -> None:
    scoring, unmapped = map_scoring(
        [
            EspnScoringItem.model_validate({"statId": 8, "points": 1}),  # every 25 passing
            EspnScoringItem.model_validate({"statId": 28, "points": 1}),  # every 10 rushing
            EspnScoringItem.model_validate({"statId": 48, "points": 1}),  # every 10 receiving
        ]
    )
    assert scoring.raw == {"pass_yd": 0.04, "rush_yd": 0.1, "rec_yd": 0.1}
    assert unmapped == ()


def test_te_premium_comes_from_the_te_slot_override() -> None:
    scoring, _ = map_scoring(
        [
            EspnScoringItem.model_validate(
                {"statId": 53, "points": 0.5, "pointsOverrides": {"6": 1.5}}
            )
        ]
    )
    assert scoring.points_per_reception == 0.5
    assert scoring.te_reception_bonus == 1.0
    assert scoring.raw["bonus_rec_te"] == 1.0


def test_unscored_stats_are_not_reported_as_missing() -> None:
    _, unmapped = map_scoring([EspnScoringItem.model_validate({"statId": 155, "points": 0})])
    assert unmapped == ()


def test_standard_league() -> None:
    scoring, _ = map_scoring([EspnScoringItem.model_validate({"statId": 4, "points": 6})])
    assert scoring.points_per_reception == 0.0
    assert scoring.passing_td_points == 6.0


def test_auction_league_has_no_order_and_a_budget() -> None:
    context, _ = context_of(draft_type="AUCTION")
    assert context.settings.draft_type is DraftType.AUCTION
    assert context.settings.auction_budget == 200
    # The columns follow ESPN's (nomination) order and carry no pick order: they say
    # which team is which, the way the clients name a team.
    assert [context.slot_to_manager_id[s] for s in range(1, 11)] == [str(t) for t in PICK_ORDER]
    assert context.manager("11").draft_slot == 3
    assert not context.has_pick_order


def test_an_auction_with_no_nomination_order_yet_names_its_teams_by_id() -> None:
    context, _ = context_of(draft_type="AUCTION", pick_order=[])
    ids = sorted(int(manager_id) for manager_id in context.slot_to_manager_id.values())
    assert [int(context.slot_to_manager_id[s]) for s in range(1, 11)] == ids
    assert not context.has_pick_order


def test_linear_and_lower_case_types() -> None:
    context, _ = context_of(draft_type="linear")
    assert context.settings.draft_type is DraftType.LINEAR
    assert context.owner_of_pick(11) == "5"


def test_offline_and_unknown_draft_types_are_refused_with_a_reason() -> None:
    with pytest.raises(UnexpectedPayloadError, match="offline"):
        context_of(draft_type="OFFLINE")
    with pytest.raises(UnexpectedPayloadError, match="unknown ESPN draft type"):
        context_of(draft_type="SOMETHING_NEW")


def test_order_not_set_yet() -> None:
    context, _ = context_of(pick_order=[])
    assert context.slot_to_manager_id == {}
    assert not context.has_pick_order


def test_an_order_that_does_not_match_the_teams_is_not_used() -> None:
    context, _ = context_of(pick_order=[5, 2, 11, 1, 9, 3, 7, 4, 8, 99])
    assert context.slot_to_manager_id == {}
    context, _ = context_of(pick_order=[5, 5, 11, 1, 9, 3, 7, 4, 8, 6])
    assert context.slot_to_manager_id == {}


def test_keeper_league_and_kept_players() -> None:
    picks = [
        {"overallPickNumber": 1, "roundId": 1, "teamId": 5, "playerId": -1},
        {"overallPickNumber": 25, "roundId": 3, "teamId": 1, "playerId": 4429795,
         "keeper": True},
        {"overallPickNumber": 30, "roundId": 3, "teamId": 6, "playerId": 4262921,
         "reservedForKeeper": True},
        {"overallPickNumber": 31, "roundId": 4, "teamId": 6, "playerId": 123,
         "keeper": False},
    ]  # fmt: skip
    league = EspnLeague.model_validate(espn_league(keeper_count=2, picks=picks))
    context, _ = build_context(league, draft_id="espn-x", league_id="1", season="2027")
    assert context.league_kind is LeagueKind.KEEPER
    assert keeper_picks(league) == [(25, 1, 4429795, 0), (30, 6, 4262921, 0)]


def test_a_kept_players_price_is_its_bid_amount() -> None:
    picks = [
        {"overallPickNumber": 1, "teamId": 1, "playerId": 4429795, "keeper": True,
         "bidAmount": 41},
        {"overallPickNumber": 2, "teamId": 2, "playerId": 4262921, "keeper": True,
         "bidAmount": -3},
    ]  # fmt: skip
    league = EspnLeague.model_validate(espn_league(draft_type="AUCTION", picks=picks))
    assert keeper_picks(league) == [(1, 1, 4429795, 41), (2, 2, 4262921, 0)]


def test_traded_picks_from_the_board() -> None:
    # Pick 2 is column 2's (team 2) in round 1; ESPN lists team 9 for it.
    picks = [
        {"overallPickNumber": 1, "teamId": 5, "playerId": -1},
        {"overallPickNumber": 2, "teamId": 9, "playerId": -1},
        {"overallPickNumber": 19, "teamId": 2, "playerId": -1},
        {"overallPickNumber": 999, "teamId": 2, "playerId": -1},  # past the board
        {"overallPickNumber": 3, "teamId": 77, "playerId": -1},  # unknown team
    ]
    context, _ = context_of(picks=picks)
    assert context.owner_of_pick(2) == "9"
    assert context.owner_of_pick(19) == "2"
    assert context.owner_of_pick(3) == "11"
    assert len(context.traded_picks) == 1


def test_status() -> None:
    assert context_of(in_progress=True)[0].status is DraftStatus.DRAFTING
    assert context_of(drafted=True)[0].status is DraftStatus.COMPLETE


def test_a_league_without_teams_or_roster_is_refused() -> None:
    with pytest.raises(UnexpectedPayloadError, match="no teams"):
        context_of(teams=[])
    with pytest.raises(UnexpectedPayloadError, match="no roster"):
        context_of(lineup={"21": 2})


def test_odd_values_are_read_leniently() -> None:
    raw = espn_league()
    raw["settings"]["rosterSettings"]["lineupSlotCounts"] = {
        "0": "1", "2": 2.0, "4": "x", "x": 3, "20": -1, "23": 1,
    }  # fmt: skip
    raw["settings"]["draftSettings"]["timePerSelection"] = "60"
    raw["settings"]["draftSettings"]["date"] = "soon"
    league = EspnLeague.model_validate(raw)
    context, _ = build_context(league, draft_id="espn-x", league_id="1", season="2027")
    assert context.settings.rounds == 4
    assert context.settings.pick_timer_seconds == 60
    assert context.start_time is None


def test_teams_and_defenses() -> None:
    assert nfl_team(8) == "DET"
    assert nfl_team(28) == "WAS"
    assert nfl_team(0) is None
    assert nfl_team(None) is None
    assert defense_team(-16008) == "DET"
    assert defense_team(-16028) == "WAS"
    assert defense_team(4429795) is None


def real_mock_items() -> list[EspnScoringItem]:
    """ESPN's standard mock-league scoring, as a real mock room listed it (December
    2026); kept with the sanity checker's ESPN league, which scores with it."""
    return standard_mock_items()


def test_defense_scoring_comes_from_the_d_st_override() -> None:
    scoring, unmapped = map_scoring(real_mock_items())
    raw = scoring.raw
    assert (raw["sack"], raw["int"], raw["fum_rec"], raw["blk_kick"], raw["safe"]) == (
        1.0,
        2.0,
        2.0,
        2.0,
        2.0,
    )
    assert (raw["pts_allow_0"], raw["pts_allow_1_6"], raw["pts_allow_7_13"]) == (5.0, 4.0, 3.0)
    assert raw["pts_allow_28_34"] == -1.0
    # A quarterback's interception is the base points, not the D/ST's.
    assert raw["pass_int"] == -2.0
    # Return touchdowns pay the returner and the D/ST under their own keys, once each.
    assert (raw["st_td"], raw["def_st_td"], raw["def_td"]) == (6.0, 6.0, 6.0)
    assert raw["fum_rec_td"] == 6.0
    assert raw["def_2pt"] == 2.0
    # Points-allowed and yards-allowed bands.
    assert (raw["pts_allow_14_20"], raw["pts_allow_35p"]) == (1.0, -3.0)
    assert (raw["yds_allow_0_100"], raw["yds_allow_550p"]) == (5.0, -7.0)
    # Only the 1-point safety and the 46+ points band (ESPN pays more than 35-45,
    # which Sleeper has no band for) are left, reported rather than dropped.
    assert unmapped == (125, 209)
    assert raw["espn_stat_209"] == 1.0


def _items(*items: dict[str, object]) -> list[EspnScoringItem]:
    return [EspnScoringItem.model_validate(item) for item in items]


def test_first_downs_game_bonuses_and_long_touchdowns_are_read() -> None:
    scoring, unmapped = map_scoring(
        _items(
            {"statId": 211, "points": 0.5},
            {"statId": 212, "points": 0.5},
            {"statId": 213, "points": 0.5},
            {"statId": 17, "points": 3},
            {"statId": 37, "points": 2},
            {"statId": 57, "points": 4},
            {"statId": 45, "points": 2},
            {"statId": 23, "points": 0.1},
            {"statId": 54, "points": 1},
            {"statId": 114, "points": 0.04},
        )
    )
    assert unmapped == ()
    assert scoring.raw == {
        "pass_fd": 0.5,
        "rush_fd": 0.5,
        "rec_fd": 0.5,
        "bonus_pass_yd_300": 3.0,
        "bonus_rush_yd_100": 2.0,
        "bonus_rec_yd_200": 4.0,
        "rec_td_40p": 2.0,
        "rush_att": 0.1,
        "rec": 0.2,
        "kr_yd": 0.04,
        "def_kr_yd": 0.04,
    }


def test_position_premiums_and_passer_overrides() -> None:
    scoring, _ = map_scoring(
        _items(
            {"statId": 53, "points": 0.5, "pointsOverrides": {"2": 0.25, "4": 1, "6": 1.5}},
            {"statId": 4, "points": 4, "pointsOverrides": {"0": 6}},
            {"statId": 25, "points": 6, "pointsOverrides": {"0": 9}},
        )
    )
    raw = scoring.raw
    assert (raw["bonus_rec_rb"], raw["bonus_rec_wr"], raw["bonus_rec_te"]) == (-0.25, 0.5, 1.0)
    assert scoring.te_reception_bonus == 1.0
    assert raw["pass_td"] == 6.0
    # A rushing touchdown is not only a passer's: its base value stands.
    assert raw["rush_td"] == 6.0


def test_a_defense_projects_its_standard_points_in_espn_scoring() -> None:
    # Once ESPN's D/ST points were read from the base (0 for every D/ST stat), so a
    # defense lost what its sacks, takeaways and blocked kicks are worth and was
    # never worth drafting.
    from ontheclock.adapters.sleeper.projections import (
        SleeperStatRow,
        league_points,
        league_table,
    )

    scoring, _ = map_scoring(real_mock_items())
    defense = SleeperStatRow.model_validate(
        {
            "player_id": "BAL",
            "stats": {"pts_std": 120.0, "sack": 45.0, "int": 14.0, "fum_rec": 9.0, "blk_kick": 1.0},
        }
    )
    points = league_points(defense, league_table(scoring))
    assert points == pytest.approx(120.0)


# ------------------------------------------------------------- the league's season


def _season(schedule: dict[str, Any] | None, **scoring: Any) -> SeasonSettings | None:
    raw = espn_league()
    if schedule is not None:
        raw["settings"]["scheduleSettings"] = schedule
    raw["settings"]["scoringSettings"].update(scoring)
    context, _ = build_context(
        EspnLeague.model_validate(raw), draft_id="espn-x", league_id="1", season="2027"
    )
    return context.season_settings


COMMON = {
    "matchupPeriodCount": 14,
    "matchupPeriodLength": 1,
    "playoffTeamCount": 6,
    "playoffMatchupPeriodLength": 1,
    "variablePlayoffMatchupPeriodLength": False,
    "playoffMatchupPeriodLengthByRound": {},
    "playoffReseed": False,
    "playoffSeedingRule": "TOTAL_POINTS_SCORED",
    "divisions": [{"id": 0, "name": "East", "size": 10}],
}


def test_the_leagues_season_is_read_from_its_schedule_settings() -> None:
    assert _season(COMMON) == SeasonSettings(regular_weeks=14, playoff_teams=6)
    assert _season({**COMMON, "matchupPeriodCount": "13", "playoffTeamCount": 4.0}) == (
        SeasonSettings(regular_weeks=13, playoff_teams=4)
    )
    assert _season(
        {**COMMON, "playoffTeamCount": 4, "playoffMatchupPeriodLength": 2, "playoffReseed": True},
        scoringEnhancementType="WIN_BONUS_TOP_HALF",
    ) == SeasonSettings(
        regular_weeks=14, playoff_teams=4, round_weeks=(2, 2), reseed=True, median_game=True
    )


def test_rounds_of_different_lengths() -> None:
    by_round = {"1": 1, "3": 2, "2": 1}
    variable = {
        **COMMON,
        "variablePlayoffMatchupPeriodLength": True,
        "playoffMatchupPeriodLengthByRound": by_round,
    }
    season = _season(variable)
    assert season is not None
    assert season.round_weeks == (1, 1, 2)
    # A list that doesn't cover the rounds falls back to the common length.
    short = _season({**variable, "playoffMatchupPeriodLengthByRound": {"1": 2}})
    assert short is not None
    assert short.round_weeks == ()


def test_a_league_that_does_not_say_has_no_season() -> None:
    assert _season(None) is None
    assert _season({**COMMON, "matchupPeriodCount": None}) is None
    assert _season({**COMMON, "playoffTeamCount": "six"}) is None
    # Regular matchups longer than a week aren't played here: the common season instead.
    assert _season({**COMMON, "matchupPeriodLength": 2}) is None
    # Odd flags read as no.
    odd = _season({**COMMON, "playoffReseed": "yes"}, scoringEnhancementType=7)
    assert odd == SeasonSettings(regular_weeks=14, playoff_teams=6)


@pytest.mark.parametrize(
    "schedule",
    [
        {**COMMON, "matchupPeriodCount": 0},
        {**COMMON, "matchupPeriodCount": 17},
        {**COMMON, "playoffTeamCount": 1},
        {**COMMON, "playoffMatchupPeriodLength": -1},
        {**COMMON, "playoffMatchupPeriodLength": 3},
    ],
)
def test_a_season_no_league_can_have_is_left_out_and_logged(
    schedule: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        assert _season(schedule) is None
    assert "assuming the common format" in caplog.text


# ------------------------------------------------------------------------ divisions


def _team_divisions(of_team: dict[int, Any]) -> dict[str, int | None]:
    raw = espn_league()
    for team in raw["teams"]:
        if team["id"] in of_team:
            team["divisionId"] = of_team[team["id"]]
    context, _ = build_context(
        EspnLeague.model_validate(raw), draft_id="espn-x", league_id="1", season="2027"
    )
    return {m.platform_id: m.division for m in context.managers}


def test_each_team_is_in_its_espn_division() -> None:
    ids = [team["id"] for team in espn_league()["teams"]]
    two = {team_id: int(i >= len(ids) // 2) for i, team_id in enumerate(ids)}
    assert _team_divisions(two) == {str(t): d for t, d in two.items()}
    # Read leniently: text numbers count, nonsense is in no division.
    first, second, third, fourth = ids[:4]
    odd = _team_divisions({**two, first: "1", second: "east", third: 99, fourth: -1})
    assert [odd[str(t)] for t in (first, second, third, fourth)] == [1, None, None, None]


def test_an_espn_league_without_two_divisions_has_none() -> None:
    ids = [team["id"] for team in espn_league()["teams"]]
    # A league without divisions lists every team in division 0.
    assert set(_team_divisions(dict.fromkeys(ids, 0)).values()) == {None}
    assert set(_team_divisions({}).values()) == {None}
    # One team in another division and the rest in none: still no two divisions.
    assert set(_team_divisions({ids[0]: 1}).values()) == {None}


# --------------------------------------- edges that mutation testing found unchecked


def test_every_nfl_team_has_one_espn_id() -> None:
    assert len(PRO_TEAMS) == 32
    assert len({nfl_team(pro_team_id) for pro_team_id in PRO_TEAMS}) == 32
    # ESPN skips 31 and 32: the last ids are read as they are.
    assert (nfl_team(30), nfl_team(33), nfl_team(34)) == ("JAX", "BAL", "HOU")


def test_a_schedule_that_leaves_out_its_matchup_lengths_plays_a_week_each() -> None:
    schedule = {
        key: value
        for key, value in COMMON.items()
        if key not in ("matchupPeriodLength", "playoffMatchupPeriodLength")
    }
    assert _season(schedule) == SeasonSettings(regular_weeks=14, playoff_teams=6)


def test_two_playoff_teams_play_one_round() -> None:
    season = _season({**COMMON, "playoffTeamCount": 2, "playoffMatchupPeriodLength": 2})
    assert season == SeasonSettings(regular_weeks=14, playoff_teams=2, round_weeks=(2,))


def test_sixteen_playoff_teams_play_four_rounds() -> None:
    schedule = {
        **COMMON,
        "matchupPeriodCount": 8,
        "playoffTeamCount": 16,
        "playoffMatchupPeriodLength": 2,
    }
    season = _season(schedule)
    assert season == SeasonSettings(regular_weeks=8, playoff_teams=16, round_weeks=(2, 2, 2, 2))


def test_a_league_that_lists_a_team_twice_is_refused() -> None:
    with pytest.raises(UnexpectedPayloadError, match="twice"):
        context_of(teams=[1, 2, 2], pick_order=[])


def test_a_one_player_roster_is_a_one_round_draft() -> None:
    context, _ = context_of(lineup={"0": 1})
    assert context.settings.rounds == 1


def test_a_roster_as_long_as_the_longest_draft_is_read() -> None:
    context, _ = context_of(lineup={"20": 99, "0": 1})
    assert context.settings.rounds == 100


def test_a_roster_longer_than_any_draft_is_refused() -> None:
    with pytest.raises(UnexpectedPayloadError, match="can't be drafted"):
        context_of(lineup={"20": 100, "0": 1})


def test_an_auction_uses_its_own_budget_and_200_when_it_names_none() -> None:
    raw = espn_league(draft_type="AUCTION")
    raw["settings"]["draftSettings"]["auctionBudget"] = 300
    context, _ = build_context(
        EspnLeague.model_validate(raw), draft_id="espn-x", league_id="1", season="2027"
    )
    assert context.settings.auction_budget == 300
    del raw["settings"]["draftSettings"]["auctionBudget"]
    context, _ = build_context(
        EspnLeague.model_validate(raw), draft_id="espn-x", league_id="1", season="2027"
    )
    assert context.settings.auction_budget == 200


def test_one_keeper_a_team_makes_a_keeper_league() -> None:
    context, _ = context_of(keeper_count=1)
    assert context.league_kind is LeagueKind.KEEPER


def test_kept_picks_skip_empty_player_ids_but_keep_a_defense() -> None:
    picks = [
        {"overallPickNumber": 1, "teamId": 5, "playerId": 0, "keeper": True},
        {"overallPickNumber": 2, "teamId": 2, "playerId": -1, "keeper": True},
        {"overallPickNumber": 3, "teamId": 11, "playerId": -16008, "keeper": True},
        {"overallPickNumber": 0, "teamId": 1, "playerId": 4429795, "keeper": True},
    ]
    league = EspnLeague.model_validate(espn_league(keeper_count=1, picks=picks))
    assert keeper_picks(league) == [(3, 11, -16008, 0)]


def test_a_trade_of_the_boards_last_pick_is_read() -> None:
    # 10 teams, 16 rounds: the snake's last pick, 160, is column 1's (team 5). ESPN
    # listing team 9 there is a trade. A pick numbered 0 is not on the board.
    picks = [
        {"overallPickNumber": 160, "teamId": 9, "playerId": -1},
        {"overallPickNumber": 0, "teamId": 9, "playerId": -1},
    ]
    context, _ = context_of(picks=picks)
    assert context.owner_of_pick(160) == "9"
    assert len(context.traded_picks) == 1


def test_numbers_are_read_from_text_of_up_to_18_characters() -> None:
    def pick_no(text: str) -> int | None:
        return EspnDraftPick.model_validate({"overallPickNumber": text}).overall_pick_number

    assert pick_no("9" * 18) == int("9" * 18)
    assert pick_no("-" + "9" * 17) == -int("9" * 17)
    assert pick_no("9" * 19) is None
    assert pick_no("-" + "9" * 18) is None


def test_slot_counts_from_0_to_100_are_kept() -> None:
    counts = {"0": 0, "2": 100, "4": 101, "6": -1}
    roster = EspnRosterSettings.model_validate({"lineupSlotCounts": counts})
    assert roster.lineup_slot_counts == {0: 0, 2: 100}


def test_a_team_name_is_cut_to_120_characters() -> None:
    team = EspnTeam.model_validate({"id": 1, "location": "x" * 130})
    assert team.location == "x" * 120


def test_flags_espn_leaves_out_read_as_no() -> None:
    raw = espn_league(picks=[{"overallPickNumber": 25, "teamId": 1, "playerId": 4429795}])
    del raw["draftDetail"]["drafted"], raw["draftDetail"]["inProgress"]
    raw["settings"]["scheduleSettings"] = {
        key: value
        for key, value in COMMON.items()
        if key not in ("variablePlayoffMatchupPeriodLength", "playoffReseed")
    }
    league = EspnLeague.model_validate(raw)
    detail, schedule = league.draft_detail, league.settings.schedule_settings
    assert (detail.drafted, detail.in_progress) == (False, False)
    assert (schedule.variable_playoff_matchup_period_length, schedule.playoff_reseed) == (
        False,
        False,
    )
    assert (detail.picks[0].keeper, detail.picks[0].reserved_for_keeper) == (False, False)
    assert keeper_picks(league) == []


@pytest.mark.parametrize(
    ("item", "paid"),
    [
        ({"statId": 25, "points": 6, "pointsOverrides": {"0": 9}}, 9.0),
        ({"statId": 42, "points": 0.1, "pointsOverrides": {"6": 0.2}}, 0.2),
        ({"statId": 25, "points": 0, "pointsOverrides": {"2": 6}}, 6.0),
        ({"statId": 24, "points": 0.1, "pointsOverrides": {"2": 0}}, 0.1),
        ({"statId": 3, "points": 0.04, "pointsOverrides": {"2": 0.1}}, 0.1),
        ({"statId": 101, "points": 6, "pointsOverrides": {"2": 8}}, 8.0),
    ],
)
def test_a_position_override_no_key_can_say_is_reported(
    item: dict[str, object], paid: float
) -> None:
    scoring, unmapped = map_scoring(_items(item))
    assert unmapped == (item["statId"],)
    assert scoring.raw[f"espn_stat_{item['statId']}"] == paid


@pytest.mark.parametrize(
    "item",
    [
        {"statId": 25, "points": 6, "pointsOverrides": {"16": 2}},
        {"statId": 25, "points": 6, "pointsOverrides": {"2": 6}},
        {"statId": 4, "points": 4, "pointsOverrides": {"0": 6}},
        {"statId": 86, "points": 1, "pointsOverrides": {"17": 2}},
        {"statId": 53, "points": 1, "pointsOverrides": {"2": 0.5, "4": 2, "6": 1.5}},
        {"statId": 99, "points": 0, "pointsOverrides": {"16": 1, "2": 3}},
    ],
)
def test_an_override_that_is_read_or_changes_nothing_is_not_reported(
    item: dict[str, object],
) -> None:
    assert map_scoring(_items(item))[1] == ()


def test_a_kickers_override_and_a_d_st_return_touchdown_are_what_is_paid() -> None:
    scoring, _ = map_scoring(
        _items(
            {"statId": 86, "points": 1, "pointsOverrides": {"17": 2}},
            {"statId": 101, "points": 6, "pointsOverrides": {"16": 3}},
        )
    )
    raw = scoring.raw
    assert (raw["xpm"], raw["st_td"], raw["def_st_td"]) == (2.0, 6.0, 3.0)
