"""Mapping raw Sleeper fixtures into the shared domain model (no HTTP involved)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper.mapping import (
    build_context,
    map_pick,
    map_picks,
    map_roster,
    map_traded_picks,
    starting_slots,
)
from ontheclock.adapters.sleeper.schemas import (
    SleeperDraft,
    SleeperDraftSettings,
    SleeperLeague,
    SleeperPick,
    SleeperRoster,
    SleeperTradedPick,
    SleeperUser,
)
from ontheclock.domain import (
    DraftContext,
    DraftStatus,
    DraftType,
    LeagueKind,
    Position,
    RosterRequirements,
    RosterSlot,
    SeasonSettings,
)
from ontheclock.domain.enums import PlayerPool
from tests.conftest import FIXED_NOW, load_sleeper

PICKS = TypeAdapter(list[SleeperPick])


def context_for(scenario: str, **draft_overrides: Any) -> DraftContext:
    draft_json = load_sleeper(scenario, "draft") | draft_overrides
    draft = SleeperDraft.model_validate(draft_json)
    if draft.league_id is None:
        return build_context(draft)
    return build_context(
        draft,
        league=SleeperLeague.model_validate(load_sleeper(scenario, "league")),
        users=TypeAdapter(list[SleeperUser]).validate_python(load_sleeper(scenario, "users")),
        rosters=TypeAdapter(list[SleeperRoster]).validate_python(load_sleeper(scenario, "rosters")),
        traded_picks=TypeAdapter(list[SleeperTradedPick]).validate_python(
            load_sleeper(scenario, "traded_picks")
        ),
    )


def picks_for(scenario: str, context: DraftContext) -> Any:
    return map_picks(PICKS.validate_python(load_sleeper(scenario, "picks")), context, FIXED_NOW)


# ------------------------------------------------------------ snake keeper league


class TestSnakeKeeperLeague:
    scenario = "league_snake_3rr"

    @pytest.fixture
    def ctx(self) -> DraftContext:
        return context_for(self.scenario)

    def test_settings(self, ctx: DraftContext) -> None:
        assert ctx.league_kind is LeagueKind.KEEPER
        assert ctx.status is DraftStatus.DRAFTING
        assert ctx.league_name == "Synthetic Keeper League"
        s = ctx.settings
        assert (s.draft_type, s.teams, s.rounds) == (DraftType.SNAKE, 12, 16)
        assert s.reversal_round == 3
        assert s.pick_timer_seconds == 90
        assert s.auction_budget is None
        assert ctx.start_time == datetime(2027, 8, 28, 23, 0, tzinfo=UTC)  # from epoch millis

    @pytest.mark.parametrize("start_time", [0, -5, 10**17, -(10**15)])
    def test_a_start_time_that_is_no_time_leaves_it_unknown(self, start_time: int) -> None:
        # 10**17 ms is the year 3170843: it used to raise, and the draft didn't load.
        assert context_for(self.scenario, start_time=start_time).start_time is None

    def test_roster_and_scoring(self, ctx: DraftContext) -> None:
        assert ctx.roster.count(RosterSlot.RB) == 2
        assert ctx.roster.count(RosterSlot.BENCH) == 6
        assert ctx.roster.is_superflex
        assert ctx.roster.reserve_slots == 1
        assert ctx.scoring.points_per_reception == 1.0
        assert ctx.scoring.te_reception_bonus == 0.5
        assert ctx.scoring.raw["rush_yd"] == 0.1

    def test_managers(self, ctx: DraftContext) -> None:
        assert len(ctx.managers) == 12
        first = ctx.manager("1")
        assert first.user_id == "800000000000000001"
        assert first.display_name == "Gridirongus"
        assert first.team_name is None  # no team name set -> falls back to display name
        assert first.name == "Gridirongus"
        assert ctx.manager("2").team_name == "Team Waiverwire"
        orphan = ctx.manager("12")
        assert orphan.user_id is None
        assert orphan.name == "Team 12"

    def test_slot_map_comes_from_slot_to_roster_id(self, ctx: DraftContext) -> None:
        draft = load_sleeper(self.scenario, "draft")
        expected = {int(slot): str(roster) for slot, roster in draft["slot_to_roster_id"].items()}
        assert ctx.slot_to_manager_id == expected
        for manager in ctx.managers:
            assert manager.draft_slot is not None
            assert ctx.slot_to_manager_id[manager.draft_slot] == manager.platform_id

    def test_traded_picks(self, ctx: DraftContext) -> None:
        # The 2028 pick and the pick traded back to its original owner are dropped.
        assert [(t.round, t.original_manager_id, t.owner_manager_id) for t in ctx.traded_picks] == [
            (2, "5", "9"),
            (3, "1", "2"),
        ]

    def test_keepers(self, ctx: DraftContext) -> None:
        assert [(k.manager_id, k.player_platform_id) for k in ctx.keepers] == [("4", "4984")]

    def test_picks(self, ctx: DraftContext) -> None:
        picks = picks_for(self.scenario, ctx)
        assert [p.pick_no for p in picks] == list(range(1, 31))
        first = picks[0]
        assert first.player.name == "Ja'Marr Chase"
        assert first.player.position is Position.WR
        assert first.player.player_key == "sleeper:5000"
        assert first.observed_at == FIXED_NOW

    def test_pick_owner_matches_context_after_trades(self, ctx: DraftContext) -> None:
        for pick in picks_for(self.scenario, ctx):
            assert pick.manager.platform_id == ctx.owner_of_pick(pick.pick_no)
            assert ctx.position_of(pick.pick_no).round_pick == pick.round_pick

    def test_traded_pick_goes_to_new_owner(self, ctx: DraftContext) -> None:
        pick16 = picks_for(self.scenario, ctx)[15]
        assert (pick16.round, pick16.draft_slot) == (2, 9)
        assert pick16.manager.platform_id == "9"  # roster 5 traded its 2nd to roster 9

    def test_keeper_pick(self, ctx: DraftContext) -> None:
        keepers = [p for p in picks_for(self.scenario, ctx) if p.is_keeper]
        assert len(keepers) == 1
        assert keepers[0].player.name == "Josh Allen"
        assert keepers[0].manager.platform_id == "4"

    def test_empty_picked_by_still_maps_owner(self, ctx: DraftContext) -> None:
        pick7 = picks_for(self.scenario, ctx)[6]
        assert pick7.picked_by_user_id is None
        assert pick7.manager.platform_id == "10"

    def test_a_pick_says_whether_sleeper_recorded_an_account(self, ctx: DraftContext) -> None:
        """Sleeper leaves ``picked_by`` empty on some autopicks; the pick prediction
        reads that as a sign of autopick, so it must reach the pick as told."""
        picks = picks_for(self.scenario, ctx)
        assert picks[6].account_recorded is False
        assert all(pick.account_recorded is (pick.picked_by_user_id is not None) for pick in picks)
        assert sum(pick.account_recorded is True for pick in picks) > len(picks) // 2

    def test_consistent_board_logs_nothing(
        self, ctx: DraftContext, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING):
            picks_for(self.scenario, ctx)
        assert caplog.records == []

    def test_board_mismatch_is_logged(
        self, ctx: DraftContext, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = load_sleeper(self.scenario, "picks")
        raw[24]["draft_slot"] = 1  # pick 25 really sits in slot 12 under 3RR
        with caplog.at_level(logging.WARNING):
            picks = map_picks(PICKS.validate_python(raw), ctx, FIXED_NOW)
        assert picks[24].draft_slot == 1  # Sleeper's board position wins
        assert "pick 25" in caplog.text

    def test_pre_draft_without_order(self) -> None:
        ctx = context_for(
            self.scenario, status="pre_draft", draft_order=None, slot_to_roster_id=None
        )
        assert ctx.status is DraftStatus.PRE_DRAFT
        assert not ctx.has_pick_order
        assert all(m.draft_slot is None for m in ctx.managers)


# --------------------------------------------------------------------- mock draft


class TestMockLinear:
    scenario = "mock_linear"

    @pytest.fixture
    def ctx(self) -> DraftContext:
        return context_for(self.scenario)

    def test_context(self, ctx: DraftContext) -> None:
        assert ctx.league_id is None
        assert ctx.league_kind is LeagueKind.MOCK
        assert ctx.league_name == "Mock Draft"
        assert ctx.status is DraftStatus.COMPLETE
        assert ctx.settings.draft_type is DraftType.LINEAR
        assert ctx.scoring.points_per_reception == 0.5
        assert ctx.roster.count(RosterSlot.BENCH) == 5
        assert ctx.roster.count(RosterSlot.FLEX) == 1
        assert not ctx.roster.is_superflex

    def test_managers_are_slots(self, ctx: DraftContext) -> None:
        assert [m.platform_id for m in ctx.managers] == [str(i) for i in range(1, 9)]
        assert ctx.manager("3").user_id == "800000000000009999"
        assert ctx.manager("1").user_id is None
        assert ctx.picks_owned_by("3") == [3, 11, 19]

    def test_picks(self, ctx: DraftContext) -> None:
        picks = picks_for(self.scenario, ctx)
        assert len(picks) == 24
        assert all(p.manager.platform_id == str(p.draft_slot) for p in picks)
        assert picks[2].picked_by_user_id == "800000000000009999"
        defense = picks[21]
        assert defense.player.position is Position.DEF
        assert defense.player.name == "Philadelphia Eagles"
        assert defense.player.platform_id == "PHI"
        assert picks[4].player.nfl_team is None  # free agent

    def test_unknown_scoring_type_defaults_to_ppr(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.WARNING):
            ctx = context_for(self.scenario, metadata={"scoring_type": "bespoke"})
        assert ctx.scoring.points_per_reception == 1.0
        assert "bespoke" in caplog.text
        assert ctx.scoring.platform_label == "bespoke"

    @pytest.mark.parametrize(
        ("label", "ppr"),
        [
            ("ppr", 1.0),
            ("half_ppr", 0.5),
            ("std", 0.0),
            ("2qb", 1.0),
            # Seen in the first real crawl, where each one logged a warning.
            ("dynasty_2qb", 1.0),
            ("dynasty_half_ppr", 0.5),
            ("dynasty_std", 0.0),
            ("dynasty", 1.0),
            ("idp", 1.0),
            ("idp_1qb", 1.0),
        ],
    )
    def test_known_scoring_labels_are_read_without_a_warning(
        self, label: str, ppr: float, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING):
            ctx = context_for(self.scenario, metadata={"scoring_type": label})
        assert ctx.scoring.points_per_reception == ppr
        assert ctx.scoring.platform_label == label
        assert "scoring_type" not in caplog.text

    def test_a_draft_without_a_label_has_none(self) -> None:
        assert context_for(self.scenario, metadata=None).scoring.platform_label is None


# ------------------------------------------------------------------------ auction


class TestAuction:
    scenario = "league_auction"

    @pytest.fixture
    def ctx(self) -> DraftContext:
        return context_for(self.scenario)

    def test_context(self, ctx: DraftContext) -> None:
        assert ctx.league_kind is LeagueKind.REDRAFT
        assert ctx.settings.draft_type is DraftType.AUCTION
        assert ctx.settings.auction_budget == 200
        assert ctx.settings.nomination_timer_seconds == 30
        # The columns carry no pick order, but they say which team is which.
        assert ctx.slot_to_manager_id == {slot: str(slot) for slot in range(1, 11)}
        assert ctx.manager("4").draft_slot == 4
        assert not ctx.has_pick_order
        assert not ctx.has_pick_order
        assert ctx.scoring.passing_td_points == 6.0

    def test_prices(self, ctx: DraftContext) -> None:
        picks = picks_for(self.scenario, ctx)
        assert [p.auction_amount for p in picks[:3]] == [62, 58, 55]
        assert picks[0].manager.platform_id == "3"
        assert picks[0].manager.team_name == "Auction Team 3"
        assert sum(p.auction_amount or 0 for p in picks if p.manager.platform_id == "3") == 71

    def test_missing_budget_defaults(self, caplog: pytest.LogCaptureFixture) -> None:
        draft = load_sleeper(self.scenario, "draft")
        settings = {k: v for k, v in draft["settings"].items() if k != "budget"}
        with caplog.at_level(logging.WARNING):
            ctx = context_for(self.scenario, settings=settings)
        assert ctx.settings.auction_budget == 200
        assert "no budget" in caplog.text


# ------------------------------------------------------------------------- errors


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"type": "slow_auction"}, "draft type"),
        ({"status": "exploded"}, "draft status"),
        ({"sport": "nba"}, "not NFL"),
    ],
)
def test_unexpected_values_raise(overrides: dict[str, str], message: str) -> None:
    with pytest.raises(UnexpectedPayloadError, match=message):
        context_for("mock_linear", **overrides)


def _limits(**settings: Any) -> dict[Position, int]:
    base = load_sleeper("league_snake_3rr", "draft")["settings"]
    return context_for("league_snake_3rr", settings=base | settings).roster.position_limits


def test_a_draft_that_enforces_no_limits_has_none() -> None:
    # Sleeper sends the switch with every draft; most leagues set no limits to enforce.
    assert load_sleeper("league_snake_3rr", "draft")["settings"]["enforce_position_limits"] == 1
    assert _limits() == {}
    assert context_for("mock_linear").roster.position_limits == {}


def test_position_limits_are_read_for_the_positions_that_have_one() -> None:
    limits = _limits(position_limit_qb=3, position_limit_k="1", position_limit_def=2)
    assert limits == {Position.QB: 3, Position.K: 1, Position.DEF: 2}
    assert _limits(position_limit_lb=4) == {Position.LB: 4}


@pytest.mark.parametrize("switch", [0, None, "0"])
def test_limits_the_draft_does_not_enforce_are_not_rules(switch: object) -> None:
    # The league still has them (for the season's rosters); the draft room lets a
    # team go past them, so they must not make any pick impossible.
    assert _limits(enforce_position_limits=switch, position_limit_qb=3) == {}


def test_a_limit_of_nothing_is_no_limit() -> None:
    assert _limits(position_limit_qb=0, position_limit_rb=None, position_limit_te=-1) == {}
    assert _limits(position_limit_qb=0, position_limit_wr=8) == {Position.WR: 8}


def test_dynasty_is_mapped() -> None:
    league = load_sleeper("league_snake_3rr", "league")
    league["settings"]["type"] = 2
    ctx = build_context(
        SleeperDraft.model_validate(load_sleeper("league_snake_3rr", "draft")),
        league=SleeperLeague.model_validate(league),
    )
    assert ctx.league_kind is LeagueKind.DYNASTY


@pytest.mark.parametrize(
    ("league_type", "kind"), [(None, LeagueKind.REDRAFT), (7, LeagueKind.REDRAFT)]
)
def test_missing_or_unknown_league_type_is_redraft(
    league_type: int | None, kind: LeagueKind
) -> None:
    league = load_sleeper("league_snake_3rr", "league")
    league["settings"]["type"] = league_type
    ctx = build_context(
        SleeperDraft.model_validate(load_sleeper("league_snake_3rr", "draft")),
        league=SleeperLeague.model_validate(league),
    )
    assert ctx.league_kind is kind


def test_pick_without_roster_id_uses_draft_order() -> None:
    ctx = context_for("league_snake_3rr")
    raw = load_sleeper("league_snake_3rr", "picks")
    for pick in raw:
        pick["roster_id"] = None
    picks = map_picks(PICKS.validate_python(raw), ctx, FIXED_NOW)
    assert [p.manager.platform_id for p in picks] == [ctx.owner_of_pick(p.pick_no) for p in picks]


def test_a_league_team_nobody_owns_is_a_seat_without_an_account() -> None:
    rosters = load_sleeper("league_snake_3rr", "rosters")
    assert [r["roster_id"] for r in rosters if r["owner_id"] is None] == [12]  # as recorded
    rosters[1]["owner_id"] = None
    ctx = build_context(
        SleeperDraft.model_validate(load_sleeper("league_snake_3rr", "draft")),
        league=SleeperLeague.model_validate(load_sleeper("league_snake_3rr", "league")),
        users=TypeAdapter(list[SleeperUser]).validate_python(
            load_sleeper("league_snake_3rr", "users")
        ),
        rosters=TypeAdapter(list[SleeperRoster]).validate_python(rosters),
    )
    empty = {"12", str(rosters[1]["roster_id"])}
    assert {m.platform_id for m in ctx.managers if m.has_account is False} == empty
    assert all(m.has_account for m in ctx.managers if m.platform_id not in empty)


def test_a_mocks_seats_outside_the_draft_order_have_no_account() -> None:
    """A real mock lists only the people in ``draft_order``; the other seats are the
    platform's own (the room shows them as CPU)."""
    ctx = context_for("mock_real_10x15")
    order = load_sleeper("mock_real_10x15", "draft")["draft_order"]
    held = {str(slot) for slot in order.values()}
    assert 0 < len(held) < len(ctx.managers)
    assert {m.platform_id for m in ctx.managers if m.has_account} == held
    assert all(m.has_account is False for m in ctx.managers if m.platform_id not in held)


def test_an_order_missing_a_column_still_places_picks_in_the_other_columns() -> None:
    """Such a draft has no pick order, but a pick whose team can't be read still has an
    owner when its column does: the board must not stop at it."""
    full = context_for("league_snake_3rr")
    partial = full.model_copy(update={"slot_to_manager_id": {1: full.slot_to_manager_id[1]}})
    assert not partial.has_pick_order
    raw = load_sleeper("league_snake_3rr", "picks")[:1]
    raw[0]["roster_id"] = None
    (pick,) = map_picks(PICKS.validate_python(raw), partial, FIXED_NOW)
    assert pick.manager.platform_id == full.owner_of_pick(pick.pick_no)


def test_pick_owner_unknowable_raises() -> None:
    ctx = context_for("league_snake_3rr", slot_to_roster_id=None)
    raw = load_sleeper("league_snake_3rr", "picks")[:1]
    raw[0]["roster_id"] = None
    with pytest.raises(UnexpectedPayloadError, match="which team"):
        map_picks(PICKS.validate_python(raw), ctx, FIXED_NOW)


def test_ids_and_numbers_are_coerced() -> None:
    pick = load_sleeper("league_auction", "picks")[0] | {
        "draft_id": 1180000000000000303,
        "roster_id": "3",
    }
    parsed = SleeperPick.model_validate(pick)
    assert parsed.draft_id == "1180000000000000303"
    assert parsed.roster_id == 3
    assert parsed.metadata.amount == 62


def test_unreadable_slot_map_entries_are_left_out_not_fatal() -> None:
    """A real crawl lost about 1 in 200 drafts to a ``slot_to_roster_id`` key that was
    not a slot number. Those entries are dropped; the rest of the map is kept."""
    raw = load_sleeper("league_auction", "draft") | {
        "slot_to_roster_id": {"1": 1, "2": "2", "3.0": 3, "null": 4, "": 5, "x": 6, "7": "x"}
    }
    parsed = SleeperDraft.model_validate(raw)
    assert parsed.slot_to_roster_id == {1: 1, 2: 2, 3: 3, 7: None}
    assert SleeperDraft.model_validate(raw | {"slot_to_roster_id": None}).slot_to_roster_id is None


def test_a_slot_map_that_is_not_a_map_still_fails() -> None:
    raw = load_sleeper("league_auction", "draft") | {"slot_to_roster_id": [1, 2]}
    with pytest.raises(ValueError, match="slot_to_roster_id"):
        SleeperDraft.model_validate(raw)


MOCK_SLOTS = {
    "slots_qb": 1, "slots_rb": 2, "slots_wr": 2, "slots_te": 1,
    "slots_flex": 2, "slots_k": 1, "slots_def": 1,
}  # fmt: skip
"""What a Sleeper mock draft lists: its starters, and no bench at all."""


def _mock_roster(rounds: int, **slots: int) -> RosterRequirements:
    settings = SleeperDraftSettings.model_validate(
        {"teams": 10, "rounds": rounds} | MOCK_SLOTS | slots
    )
    return map_roster(None, settings)


def test_a_mock_that_lists_no_bench_gets_one_for_the_rounds_past_its_starters() -> None:
    roster = _mock_roster(15)
    assert roster.starters == 10
    assert roster.count(RosterSlot.BENCH) == 5
    assert roster.size == 15


def test_a_bench_the_draft_does_list_is_kept_and_only_missing_spots_are_added() -> None:
    assert _mock_roster(15, slots_bn=5).count(RosterSlot.BENCH) == 5
    assert _mock_roster(16, slots_bn=5).count(RosterSlot.BENCH) == 6
    # Fewer rounds than slots (keepers fill the rest): nothing is taken away.
    short = _mock_roster(12, slots_bn=5)
    assert (short.count(RosterSlot.BENCH), short.size) == (5, 15)


def test_a_slot_count_no_draft_has_is_refused_before_the_roster_is_built() -> None:
    # A count like this once asked for a list of that many slots: gigabytes, or the
    # server's memory, before anything said no.
    with pytest.raises(UnexpectedPayloadError, match=r"lists 1000000000000000 WR slots"):
        _mock_roster(15, slots_wr=10**15)
    with pytest.raises(UnexpectedPayloadError, match=r"lists 101 BN slots"):
        _mock_roster(15, slots_bn=101)
    assert _mock_roster(15, slots_bn=90).size == 100  # the longest roster there can be


@pytest.mark.parametrize("teams", [10**15, 65, 0, -3])
def test_a_team_count_no_draft_has_is_refused_before_the_teams_are_made(teams: int) -> None:
    # A mock draft has a team for each of its slots: 10^15 of them once ran the
    # server out of memory before the settings check said no.
    raw = load_sleeper("mock_linear", "draft")
    raw["settings"]["teams"] = teams
    with pytest.raises(UnexpectedPayloadError, match=rf"draft lists {teams} teams"):
        build_context(SleeperDraft.model_validate(raw))


def test_the_most_teams_a_draft_can_have_still_reads() -> None:
    raw = load_sleeper("mock_linear", "draft")
    raw["settings"]["teams"] = 64
    assert len(build_context(SleeperDraft.model_validate(raw)).managers) == 64


def test_a_league_roster_longer_than_any_draft_is_refused() -> None:
    league = load_sleeper("league_snake_3rr", "league")
    draft = SleeperDraft.model_validate(load_sleeper("league_snake_3rr", "draft"))
    league["roster_positions"] = ["QB"] + ["BN"] * 100 + ["IR"] * 5  # IR is not drafted
    with pytest.raises(UnexpectedPayloadError, match="lists 101 roster spots"):
        map_roster(SleeperLeague.model_validate(league), draft.settings)
    league["roster_positions"] = ["QB"] + ["BN"] * 99 + ["IR"] * 5
    assert map_roster(SleeperLeague.model_validate(league), draft.settings).size == 100


def test_extra_rounds_become_bench_spots() -> None:
    lineup = RosterRequirements(slots={RosterSlot.QB: 1, RosterSlot.RB: 2})
    assert lineup.for_rounds(3) is lineup
    assert lineup.for_rounds(2) is lineup
    padded = lineup.for_rounds(5)
    assert padded.slots == {RosterSlot.QB: 1, RosterSlot.RB: 2, RosterSlot.BENCH: 2}
    assert lineup.slots == {RosterSlot.QB: 1, RosterSlot.RB: 2}  # (the original is untouched)


# ------------------------------------------------------------- the league's season


def _season(**settings: Any) -> SeasonSettings | None:
    league = load_sleeper("league_snake_3rr", "league")
    league["settings"].update(settings)
    return build_context(
        SleeperDraft.model_validate(load_sleeper("league_snake_3rr", "draft")),
        league=SleeperLeague.model_validate(league),
    ).season_settings


def test_the_leagues_season_is_read_from_its_playoff_settings() -> None:
    assert _season(playoff_week_start=15, playoff_teams=6) == SeasonSettings(
        regular_weeks=14, playoff_teams=6
    )
    assert _season(playoff_week_start=15, start_week=1, playoff_teams="4") == SeasonSettings(
        regular_weeks=14, playoff_teams=4
    )
    # A league that starts in week 3 has two regular weeks fewer.
    assert _season(playoff_week_start=15, start_week=3, playoff_teams=6) == SeasonSettings(
        regular_weeks=12, playoff_teams=6
    )
    every = _season(
        playoff_week_start=14,
        playoff_teams=8,
        playoff_seed_type=1,
        league_average_match=1,
    )
    assert every == SeasonSettings(regular_weeks=13, playoff_teams=8, reseed=True, median_game=True)


@pytest.mark.parametrize(
    ("round_type", "weeks"), [(0, ()), (None, ()), (1, (1, 1, 2)), (2, (2, 2, 2)), (7, ())]
)
def test_two_week_rounds_and_finals(round_type: int | None, weeks: tuple[int, ...]) -> None:
    season = _season(playoff_week_start=13, playoff_teams=6, playoff_round_type=round_type)
    assert season is not None
    assert season.round_weeks == weeks


def test_a_league_that_does_not_say_or_a_mock_has_no_season() -> None:
    # The recorded league lists its playoff teams but not when the playoffs start.
    assert _season() is None
    assert _season(playoff_week_start=15, playoff_teams=None) is None
    assert context_for("mock_linear").season_settings is None


@pytest.mark.parametrize(
    "settings",
    [
        {"playoff_week_start": 1, "playoff_teams": 6},  # no regular week
        {"playoff_week_start": 17, "playoff_teams": 6},  # runs to week 19
        {"playoff_week_start": 16, "playoff_teams": 6, "playoff_round_type": 2},
        {"playoff_week_start": 15, "playoff_teams": 1},
        {"playoff_week_start": 15, "playoff_teams": 10**12},
    ],
)
def test_a_season_no_league_can_have_is_left_out_and_logged(
    settings: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        assert _season(**settings) is None
    assert "assuming the common format" in caplog.text


# ------------------------------------------------------------------------ divisions


def _divisions(count: Any, of_roster: dict[int, Any]) -> dict[str, int | None]:
    league = load_sleeper("league_snake_3rr", "league")
    league["settings"]["divisions"] = count
    rosters = load_sleeper("league_snake_3rr", "rosters")
    for roster in rosters:
        if roster["roster_id"] in of_roster:
            roster["settings"] = {
                **(roster["settings"] or {}),
                "division": of_roster[roster["roster_id"]],
            }
    context = build_context(
        SleeperDraft.model_validate(load_sleeper("league_snake_3rr", "draft")),
        league=SleeperLeague.model_validate(league),
        users=TypeAdapter(list[SleeperUser]).validate_python(
            load_sleeper("league_snake_3rr", "users")
        ),
        rosters=TypeAdapter(list[SleeperRoster]).validate_python(rosters),
    )
    return {m.platform_id: m.division for m in context.managers}


def test_each_team_is_in_its_rosters_division() -> None:
    two = {r: 1 + (r > 6) for r in range(1, 13)}
    divisions = _divisions(2, two)
    assert divisions == {str(r): d for r, d in two.items()}
    # Read leniently: a number as text counts, nonsense is in no division.
    odd = _divisions("2", {**two, 3: "x", 4: 3, 5: 0})
    assert (odd["1"], odd["3"], odd["4"], odd["5"], odd["12"]) == (1, None, None, None, 2)


def test_a_league_without_two_divisions_has_none() -> None:
    two = {r: 1 + (r > 6) for r in range(1, 13)}
    for count in (None, 0, 1):
        assert set(_divisions(count, two).values()) == {None}
    # Two divisions said, but every team in the same one.
    assert set(_divisions(2, dict.fromkeys(range(1, 13), 1)).values()) == {None}
    # A roster without settings at all is in none.
    rosters = load_sleeper("league_snake_3rr", "rosters")
    rosters[0]["settings"] = None
    assert TypeAdapter(list[SleeperRoster]).validate_python(rosters)[0].settings is None
    assert set(_divisions(2, {}).values()) == {None}
    assert context_for("mock_linear").managers[0].division is None


def test_odd_season_values_never_stop_a_draft_from_being_read() -> None:
    # Fields read only for the report's season: nonsense reads as "not said".
    assert _season(playoff_week_start="soon", playoff_teams=6, divisions=[2], start_week={}) is None
    weird = _season(playoff_week_start=15, playoff_teams=6.0, playoff_round_type="x")
    assert weird == SeasonSettings(regular_weeks=14, playoff_teams=6)
    rosters = load_sleeper("league_snake_3rr", "rosters")
    rosters[0]["settings"] = ["not", "settings"]
    rosters[1]["settings"] = {"division": {"id": 1}}
    read = TypeAdapter(list[SleeperRoster]).validate_python(rosters)
    assert read[0].settings is None
    assert read[1].settings is not None
    assert read[1].settings.division is None


# --------------------------------------- edges that mutation testing found unchecked


def _with_league(scenario: str = "league_snake_3rr", **league_settings: Any) -> DraftContext:
    league = load_sleeper(scenario, "league")
    league["settings"].update(league_settings)
    return build_context(
        SleeperDraft.model_validate(load_sleeper(scenario, "draft")),
        league=SleeperLeague.model_validate(league),
    )


def test_a_redraft_league_type_is_read_without_a_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        assert _with_league(type=0).league_kind is LeagueKind.REDRAFT
    assert "league type" not in caplog.text


@pytest.mark.parametrize("player_type", [None, 0])
def test_a_draft_that_names_no_player_pool_takes_every_player(player_type: int | None) -> None:
    settings = load_sleeper("league_snake_3rr", "draft")["settings"] | {"player_type": player_type}
    assert context_for("league_snake_3rr", settings=settings).settings.player_pool is PlayerPool.ALL


def test_a_snake_without_a_reversal_round_or_a_linear_draft_has_none() -> None:
    settings = load_sleeper("mock_linear", "draft")["settings"] | {"reversal_round": 2}
    assert context_for("mock_linear", settings=settings).settings.reversal_round == 0
    settings = load_sleeper("league_snake_3rr", "draft")["settings"] | {"reversal_round": None}
    assert context_for("league_snake_3rr", settings=settings).settings.reversal_round == 0


def test_an_auction_keeps_its_own_budget() -> None:
    settings = load_sleeper("league_auction", "draft")["settings"] | {"budget": 300}
    assert context_for("league_auction", settings=settings).settings.auction_budget == 300


def test_a_one_team_draft_still_reads() -> None:
    raw = load_sleeper("mock_linear", "draft")
    settings = raw["settings"] | {"teams": 1}
    context = context_for(
        "mock_linear", settings=settings, draft_order=None, slot_to_roster_id=None
    )
    assert context.settings.teams == 1


def test_a_league_that_names_no_start_week_starts_in_week_1() -> None:
    assert _with_league(playoff_week_start=15, playoff_teams=6, start_week=None) == _with_league(
        playoff_week_start=15, playoff_teams=6, start_week=1
    )
    season = _season(playoff_week_start=15, playoff_teams=6, start_week=None)
    assert season == SeasonSettings(regular_weeks=14, playoff_teams=6)


@pytest.mark.parametrize(("teams", "weeks"), [(2, (2,)), (16, (2, 2, 2, 2))])
def test_two_and_sixteen_playoff_teams_play_one_and_four_rounds(
    teams: int, weeks: tuple[int, ...]
) -> None:
    season = _season(playoff_week_start=9, playoff_teams=teams, playoff_round_type=2)
    assert season == SeasonSettings(regular_weeks=8, playoff_teams=teams, round_weeks=weeks)


def test_injured_reserve_reserve_and_taxi_spots_are_all_kept_out_of_the_draft() -> None:
    league = load_sleeper("league_snake_3rr", "league")
    league["roster_positions"] = [*league["roster_positions"], "IR", "TAXI"]
    league["settings"] |= {"reserve_slots": 2, "taxi_slots": 3}
    settings = SleeperDraftSettings.model_validate(
        load_sleeper("league_snake_3rr", "draft")["settings"]
    )
    roster = map_roster(SleeperLeague.model_validate(league), settings)
    assert roster.reserve_slots == 2 + 2 + 3
    assert roster.size == 16
    league["settings"] |= {"reserve_slots": None, "taxi_slots": None}
    assert map_roster(SleeperLeague.model_validate(league), settings).reserve_slots == 2


def test_a_draft_with_no_roster_positions_is_refused() -> None:
    raw = load_sleeper("mock_linear", "draft")["settings"]
    empty = {key: 0 if key.startswith("slots_") else value for key, value in raw.items()}
    with pytest.raises(UnexpectedPayloadError, match="no roster positions"):
        map_roster(None, SleeperDraftSettings.model_validate(empty))


def test_starting_slots_counts_only_starters_and_none_when_there_are_none() -> None:
    raw = load_sleeper("league_snake_3rr", "draft")["settings"]
    assert starting_slots(SleeperDraftSettings.model_validate(raw)) == 10
    bench_only = {key: 0 if key.startswith("slots_") else value for key, value in raw.items()}
    bench_only["slots_bn"] = 6
    assert starting_slots(SleeperDraftSettings.model_validate(bench_only)) is None


@pytest.mark.parametrize(("original", "owner"), [(5, 99), (99, 5)])
def test_a_traded_pick_with_either_team_unknown_is_left_out(original: int, owner: int) -> None:
    draft = SleeperDraft.model_validate(load_sleeper("league_snake_3rr", "draft"))
    traded = SleeperTradedPick.model_validate(
        {"owner_id": owner, "roster_id": original, "round": 2, "season": draft.season}
    )
    assert map_traded_picks(draft, [traded], {str(n) for n in range(1, 13)}) == ()


def test_a_league_pick_by_a_team_sleeper_never_listed_goes_to_the_boards_owner() -> None:
    ctx = context_for("league_snake_3rr")
    raw = load_sleeper("league_snake_3rr", "picks")[:3]
    for pick in raw:
        pick["roster_id"] = 99
    picks = map_picks(PICKS.validate_python(raw), ctx, FIXED_NOW)
    assert [p.manager.platform_id for p in picks] == [ctx.owner_of_pick(n) for n in (1, 2, 3)]


def test_an_auctions_sales_count_through_each_round() -> None:
    ctx = context_for("league_auction")
    picks = picks_for("league_auction", ctx)
    teams = ctx.settings.teams
    assert [p.round_pick for p in picks] == [(p.pick_no - 1) % teams + 1 for p in picks]
    assert any(p.pick_no > teams for p in picks)


def test_a_number_too_big_for_an_int_is_a_parse_error() -> None:
    """Found by the fuzz tests: ``"1e400"`` reads as infinity, and int() of that raised
    OverflowError, which got past every handler (the poll loop, the fed-picks route)
    that expects a ValidationError."""
    raw = {
        "draft_id": "d", "pick_no": 1, "round": 1, "draft_slot": 1, "player_id": "4046",
        "roster_id": "1e400", "metadata": {"amount": "-1e999"},
    }  # fmt: skip
    with pytest.raises(ValidationError):
        SleeperPick.model_validate(raw)


@pytest.mark.parametrize(("flag", "expected"), [(None, False), (0, False), (1, True)])
def test_a_best_ball_league_is_known_as_one(flag: int | None, expected: bool) -> None:
    league = load_sleeper("league_snake_3rr", "league")
    league["settings"]["best_ball"] = flag
    ctx = build_context(
        SleeperDraft.model_validate(load_sleeper("league_snake_3rr", "draft")),
        league=SleeperLeague.model_validate(league),
    )
    assert ctx.best_ball is expected


# ------------------------------------------------------- two-way players (#1217)


def with_db_defender(scenario: str) -> tuple[DraftContext, SleeperPick]:
    """The scenario's context, and its first pick as Sleeper sends Travis Hunter's:
    a DB by its own word."""
    context = context_for(scenario)
    raw = load_sleeper(scenario, "picks")[0]
    raw["metadata"]["position"] = "DB"
    return context, SleeperPick.model_validate(raw)


def test_a_two_way_player_is_read_as_the_position_that_fills_a_spot() -> None:
    context, pick = with_db_defender("league_snake_3rr")
    mapped = map_pick(pick, context, FIXED_NOW, listed=Position.WR)
    assert mapped.player.position is Position.WR


def test_a_league_with_db_spots_keeps_him_a_db() -> None:
    context, pick = with_db_defender("league_snake_3rr")
    slots = context.roster.slots | {RosterSlot.DB: 1}
    context = context.model_copy(
        update={"roster": context.roster.model_copy(update={"slots": slots})}
    )
    assert map_pick(pick, context, FIXED_NOW, listed=Position.WR).player.position is Position.DB


@pytest.mark.parametrize("listed", [None, Position.DB, Position.LB])
def test_without_a_listing_that_fills_a_spot_the_pick_says(listed: Position | None) -> None:
    context, pick = with_db_defender("league_snake_3rr")
    assert map_pick(pick, context, FIXED_NOW, listed=listed).player.position is Position.DB


# ----------------------------------------- an auction shorter than the roster (#1278)

FIFTEEN = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF", *["BN"] * 6]


@pytest.mark.parametrize(
    ("kind", "rounds", "size", "bench"),
    [
        ("auction", 13, 13, 4),  # the rest are filled from waivers
        ("auction", 9, 9, 0),
        ("auction", 17, 17, 8),
        ("auction", 4, 15, 6),  # fewer rounds than starting spots: as it was
        ("snake", 13, 15, 6),  # a snake draft counts picks, not spots
    ],
)
def test_an_auction_buys_only_as_many_players_as_it_has_rounds(
    kind: str, rounds: int, size: int, bench: int
) -> None:
    draft = load_sleeper("league_auction", "draft")
    draft = draft | {"type": kind, "settings": draft["settings"] | {"rounds": rounds}}
    league = load_sleeper("league_auction", "league") | {"roster_positions": FIFTEEN}
    context = build_context(
        SleeperDraft.model_validate(draft), league=SleeperLeague.model_validate(league)
    )
    assert context.roster.size == size
    assert context.roster.starters == 9
    assert context.roster.slots.get(RosterSlot.BENCH, 0) == bench
