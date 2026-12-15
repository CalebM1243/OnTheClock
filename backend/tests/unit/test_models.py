from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from ontheclock.domain import (
    DraftContext,
    DraftPick,
    DraftSettings,
    DraftStatus,
    DraftType,
    LeagueKind,
    Manager,
    Platform,
    PlayerRef,
    Position,
    RosterRequirements,
    RosterSlot,
    ScoringSettings,
    SeasonSettings,
    TradedPick,
)
from tests.conftest import FIXED_NOW


def make_context(
    *,
    teams: int = 4,
    rounds: int = 3,
    draft_type: DraftType = DraftType.SNAKE,
    traded: tuple[TradedPick, ...] = (),
    **overrides: Any,
) -> DraftContext:
    managers = tuple(Manager(platform_id=f"m{i}", draft_slot=i) for i in range(1, teams + 1))
    fields: dict[str, Any] = {
        "platform": Platform.SLEEPER,
        "draft_id": "d1",
        "league_id": "l1",
        "season": "2027",
        "league_kind": LeagueKind.REDRAFT,
        "status": DraftStatus.DRAFTING,
        "settings": DraftSettings(
            draft_type=draft_type,
            teams=teams,
            rounds=rounds,
            auction_budget=200 if draft_type is DraftType.AUCTION else None,
        ),
        "managers": managers,
        "slot_to_manager_id": (
            {} if draft_type is DraftType.AUCTION else {i: f"m{i}" for i in range(1, teams + 1)}
        ),
        "traded_picks": traded,
        "roster": RosterRequirements.from_slot_list([RosterSlot.QB, RosterSlot.BENCH]),
        "scoring": ScoringSettings(),
    }
    fields.update(overrides)
    return DraftContext(**fields)


class TestPickOwnership:
    def test_snake_owner(self) -> None:
        ctx = make_context()
        assert [ctx.owner_of_pick(p) for p in range(1, 9)] == [
            "m1", "m2", "m3", "m4", "m4", "m3", "m2", "m1",
        ]  # fmt: skip

    def test_picks_owned_by(self) -> None:
        ctx = make_context()
        assert ctx.picks_owned_by("m1") == [1, 8, 9]
        assert ctx.picks_owned_by("m4") == [4, 5, 12]

    def test_traded_pick_changes_owner(self) -> None:
        # m1 gave its round-2 pick (overall #8) to m3.
        ctx = make_context(
            traded=(TradedPick(round=2, original_manager_id="m1", owner_manager_id="m3"),)
        )
        assert ctx.owner_of_pick(8) == "m3"
        assert ctx.picks_owned_by("m1") == [1, 9]
        assert ctx.picks_owned_by("m3") == [3, 6, 8, 11]

    def test_next_pick_for(self) -> None:
        ctx = make_context()
        assert ctx.next_pick_for("m1") == 1
        assert ctx.next_pick_for("m1", after_pick_no=1) == 8
        assert ctx.next_pick_for("m1", after_pick_no=9) is None

    def test_pick_no_at(self) -> None:
        assert make_context().pick_no_at(2, 1) == 8

    def test_unknown_manager(self) -> None:
        with pytest.raises(KeyError, match="nope"):
            make_context().picks_owned_by("nope")

    def test_past_last_pick(self) -> None:
        with pytest.raises(ValueError, match="past the last pick"):
            make_context().owner_of_pick(13)

    def test_order_not_set(self) -> None:
        ctx = make_context(slot_to_manager_id={})
        assert not ctx.has_pick_order
        with pytest.raises(ValueError, match="not been set"):
            ctx.owner_of_pick(1)

    def test_auction_has_no_order(self) -> None:
        ctx = make_context(draft_type=DraftType.AUCTION)
        assert not ctx.has_pick_order
        with pytest.raises(ValueError, match="auction"):
            ctx.owner_of_pick(1)
        with pytest.raises(ValueError, match="auction"):
            ctx.position_of(1)


class TestValidation:
    def test_slot_must_reference_known_manager(self) -> None:
        with pytest.raises(ValidationError, match="unknown manager"):
            make_context(slot_to_manager_id={1: "ghost"})

    def test_slot_out_of_range(self) -> None:
        with pytest.raises(ValidationError, match="outside"):
            make_context(slot_to_manager_id={9: "m1"})

    def test_traded_pick_must_reference_known_manager(self) -> None:
        with pytest.raises(ValidationError, match="traded pick"):
            make_context(
                traded=(TradedPick(round=1, original_manager_id="m1", owner_manager_id="x"),)
            )

    @pytest.mark.parametrize(
        ("teams", "rounds", "ok"),
        [(64, 100, True), (65, 10, False), (10, 101, False), (10**6, 10**6, False)],
    )
    def test_board_size_is_capped(self, teams: int, rounds: int, ok: bool) -> None:
        """Loops over the board run ``teams * rounds`` times; no input may make that
        unbounded."""
        if ok:
            settings = DraftSettings(draft_type=DraftType.SNAKE, teams=teams, rounds=rounds)
            assert settings.total_picks == teams * rounds
        else:
            with pytest.raises(ValidationError, match="less than or equal to"):
                DraftSettings(draft_type=DraftType.SNAKE, teams=teams, rounds=rounds)

    def test_duplicate_manager_ids(self) -> None:
        dupes = (Manager(platform_id="m1"), Manager(platform_id="m1"))
        with pytest.raises(ValidationError, match="duplicate"):
            make_context(managers=dupes, slot_to_manager_id={})

    def test_auction_needs_budget(self) -> None:
        with pytest.raises(ValidationError, match="auction_budget"):
            DraftSettings(draft_type=DraftType.AUCTION, teams=10, rounds=15)

    def test_models_are_immutable(self) -> None:
        ctx = make_context()
        with pytest.raises(ValidationError):
            ctx.status = DraftStatus.COMPLETE  # type: ignore[misc]


class TestSerialization:
    def test_camel_case_round_trip(self) -> None:
        ctx = make_context(
            traded=(TradedPick(round=2, original_manager_id="m1", owner_manager_id="m3"),)
        )
        ctx.owner_of_pick(1)  # populate cached lookups; they must not leak into JSON
        data = ctx.model_dump(mode="json")
        assert "draftId" in data
        assert "slotToManagerId" in data
        assert data["tradedPicks"][0]["originalManagerId"] == "m1"
        assert not any(key.startswith("_") for key in data)
        assert DraftContext.model_validate(data) == ctx

    def test_pick_matches_shared_format(self) -> None:
        pick = DraftPick(
            platform=Platform.SLEEPER,
            draft_id="d1",
            pick_no=14,
            round=2,
            round_pick=2,
            draft_slot=11,
            manager=Manager(platform_id="3", display_name="gus", team_name="Gus Bus"),
            player=PlayerRef(
                platform_id="2391",
                player_key="sleeper:2391",
                name="Brandin Cooks",
                position=Position.WR,
                nfl_team="LAR",
            ),
            observed_at=FIXED_NOW,
        )
        data = pick.model_dump(mode="json")
        assert set(data) >= {
            "platform", "draftId", "pickNo", "round", "roundPick", "draftSlot",
            "manager", "player", "isKeeper", "auctionAmount", "observedAt",
        }  # fmt: skip
        assert data["player"]["playerKey"] == "sleeper:2391"
        assert data["player"]["nflTeam"] == "LAR"
        assert data["observedAt"] == "2027-08-28T19:00:00Z"
        assert DraftPick.model_validate_json(pick.model_dump_json()) == pick


class TestSmallModels:
    def test_manager_name_fallbacks(self) -> None:
        assert Manager(platform_id="1", display_name="gus", team_name="Gus Bus").name == "Gus Bus"
        assert Manager(platform_id="1", display_name="gus").name == "gus"
        assert Manager(platform_id="1").name == "Team 1"

    def test_roster_requirements(self) -> None:
        roster = RosterRequirements.from_slot_list(
            [RosterSlot.QB, RosterSlot.RB, RosterSlot.RB, RosterSlot.SUPER_FLEX, RosterSlot.BENCH]
        )
        assert roster.count(RosterSlot.RB) == 2
        assert roster.starters == 4
        assert roster.size == 5
        assert roster.is_superflex

    def test_position_limits(self) -> None:
        roster = RosterRequirements.from_slot_list(
            [RosterSlot.QB, RosterSlot.BENCH], position_limits={Position.QB: 3, Position.K: 1}
        )
        assert roster.position_limits == {Position.QB: 3, Position.K: 1}
        data = roster.model_dump(mode="json")
        assert data["positionLimits"] == {"QB": 3, "K": 1}
        assert RosterRequirements.model_validate(data) == roster
        assert RosterRequirements.from_slot_list([RosterSlot.QB]).position_limits == {}
        with pytest.raises(ValueError, match="position limit for QB must be at least 1"):
            RosterRequirements.from_slot_list([RosterSlot.QB], position_limits={Position.QB: 0})

    def test_two_qb_counts_as_superflex(self) -> None:
        assert RosterRequirements.from_slot_list([RosterSlot.QB, RosterSlot.QB]).is_superflex
        assert not RosterRequirements.from_slot_list([RosterSlot.QB]).is_superflex

    def test_slot_eligibility(self) -> None:
        assert RosterSlot.FLEX.eligible == {Position.RB, Position.WR, Position.TE}
        assert Position.QB in RosterSlot.SUPER_FLEX.eligible
        assert Position.QB not in RosterSlot.FLEX.eligible
        assert RosterSlot.BENCH.eligible == set(Position)


class TestContextCopy:
    def test_copy_with_new_trades_answers_with_new_owners(self) -> None:
        ctx = make_context()
        assert ctx.owner_of_pick(8) == "m1"  # warms the cached trade index
        traded = (TradedPick(round=2, original_manager_id="m1", owner_manager_id="m3"),)
        copy = ctx.model_copy(update={"traded_picks": traded})
        assert copy.owner_of_pick(8) == "m3"
        assert ctx.owner_of_pick(8) == "m1"

    def test_copy_is_validated(self) -> None:
        with pytest.raises(ValidationError):
            make_context().model_copy(update={"slot_to_manager_id": {1: "ghost"}})

    def test_deep_copy(self) -> None:
        ctx = make_context()
        assert ctx.model_copy(deep=True) == ctx


# ------------------------------------------------------------- the league's season


def test_a_seasons_playoff_rounds_follow_its_field() -> None:
    season = SeasonSettings(regular_weeks=14, playoff_teams=6)
    assert (season.rounds, season.weeks) == (3, 17)
    two_week_final = SeasonSettings(regular_weeks=14, playoff_teams=6, round_weeks=(1, 1, 2))
    assert two_week_final.weeks == 18
    assert SeasonSettings(regular_weeks=15, playoff_teams=7).rounds == 3
    assert SeasonSettings(regular_weeks=14, playoff_teams=2).weeks == 15
    wire = season.model_dump(mode="json")
    assert wire == {
        "regularWeeks": 14,
        "playoffTeams": 6,
        "roundWeeks": [],
        "reseed": False,
        "medianGame": False,
    }
    assert SeasonSettings.model_validate(wire) == season


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"regular_weeks": 0, "playoff_teams": 6}, "greater than or equal to 1"),
        ({"regular_weeks": 14, "playoff_teams": 1}, "greater than or equal to 2"),
        ({"regular_weeks": 14, "playoff_teams": 17}, "less than or equal to 16"),
        ({"regular_weeks": 14, "playoff_teams": 6, "round_weeks": (2, 2)}, "play 3 rounds"),
        ({"regular_weeks": 14, "playoff_teams": 4, "round_weeks": (1, 0)}, "1 to 4 weeks"),
        ({"regular_weeks": 13, "playoff_teams": 4, "round_weeks": (1, 5)}, "1 to 4 weeks"),
        ({"regular_weeks": 16, "playoff_teams": 6}, "past NFL week 18"),
        ({"regular_weeks": 15, "playoff_teams": 6, "round_weeks": (1, 1, 2)}, "past NFL week 18"),
    ],
)
def test_a_season_no_league_can_have_is_refused(fields: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        SeasonSettings(**fields)


def test_a_teams_division_is_a_small_number_or_none() -> None:
    assert Manager(platform_id="1").division is None
    assert Manager(platform_id="1", division=0).division == 0
    assert Manager(platform_id="1", division=3).model_dump(mode="json")["division"] == 3
    for bad in (-1, 64):
        with pytest.raises(ValidationError, match="division"):
            Manager(platform_id="1", division=bad)
