"""Builders for domain objects in tests (contexts, players, picks)."""

from __future__ import annotations

from typing import Any

from ontheclock.domain import (
    DraftContext,
    DraftPick,
    DraftSettings,
    DraftStatus,
    DraftType,
    Keeper,
    LeagueKind,
    Manager,
    Platform,
    PlayerRef,
    Position,
    RosterRequirements,
    RosterSlot,
    ScoringSettings,
    TradedPick,
)
from tests.conftest import FIXED_NOW

STANDARD_LINEUP = [
    RosterSlot.QB,
    RosterSlot.RB,
    RosterSlot.RB,
    RosterSlot.WR,
    RosterSlot.WR,
    RosterSlot.TE,
    RosterSlot.FLEX,
    RosterSlot.K,
    RosterSlot.DEF,
    *[RosterSlot.BENCH] * 6,
]


def make_context(
    *,
    teams: int = 4,
    rounds: int = 3,
    draft_type: DraftType = DraftType.SNAKE,
    reversal_round: int = 0,
    traded: tuple[TradedPick, ...] = (),
    keepers: tuple[Keeper, ...] = (),
    lineup: list[RosterSlot] | None = None,
    budget: int = 200,
    **overrides: Any,
) -> DraftContext:
    managers = tuple(Manager(platform_id=f"m{i}", draft_slot=i) for i in range(1, teams + 1))
    fields: dict[str, Any] = {
        "platform": Platform.SLEEPER,
        "draft_id": "d1",
        "league_id": "l1",
        "season": "2027",
        "league_kind": LeagueKind.KEEPER if keepers else LeagueKind.REDRAFT,
        "status": DraftStatus.DRAFTING,
        "settings": DraftSettings(
            draft_type=draft_type,
            teams=teams,
            rounds=rounds,
            reversal_round=reversal_round,
            auction_budget=budget if draft_type is DraftType.AUCTION else None,
        ),
        "managers": managers,
        # An auction's columns carry no pick order, but they name the teams.
        "slot_to_manager_id": {i: f"m{i}" for i in range(1, teams + 1)},
        "traded_picks": traded,
        "keepers": keepers,
        "roster": RosterRequirements.from_slot_list(
            lineup if lineup is not None else [RosterSlot.QB, *[RosterSlot.BENCH] * (rounds - 1)]
        ),
        "scoring": ScoringSettings(),
    }
    fields.update(overrides)
    return DraftContext(**fields)


def make_player(
    player_id: str, position: Position | None = Position.RB, team: str | None = "KC"
) -> PlayerRef:
    return PlayerRef(
        platform_id=player_id,
        player_key=f"sleeper:{player_id}",
        name=f"Player {player_id}",
        position=position,
        nfl_team=team,
    )


def make_pick(
    context: DraftContext,
    pick_no: int,
    player: PlayerRef | str,
    *,
    manager_id: str | None = None,
    is_keeper: bool = False,
    amount: int | None = None,
) -> DraftPick:
    """A pick on ``context``'s board; the owner comes from the pick order unless given."""
    if isinstance(player, str):
        player = make_player(player)
    teams = context.settings.teams
    if context.has_pick_order:
        pos = context.position_of(pick_no)
        round_no, round_pick, slot = pos.round, pos.round_pick, pos.slot
        owner = manager_id or context.owner_of_pick(pick_no)
    else:
        round_no = (pick_no - 1) // teams + 1
        round_pick = slot = (pick_no - 1) % teams + 1
        owner = manager_id or "m1"
    return DraftPick(
        platform=context.platform,
        draft_id=context.draft_id,
        pick_no=pick_no,
        round=round_no,
        round_pick=round_pick,
        draft_slot=slot,
        manager=context.manager(owner),
        player=player,
        is_keeper=is_keeper,
        auction_amount=amount,
        observed_at=FIXED_NOW,
    )
