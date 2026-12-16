"""Hypothesis strategies for draft-shaped data: leagues, rosters, picks and events.

Every strategy draws only what the domain validators accept, so a failure is a real
input an adapter could hand the engine, not a malformed object nobody can build.
"""

from __future__ import annotations

import os
from typing import Any

from hypothesis import strategies as st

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
from ontheclock.domain.events import (
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from tests.conftest import FIXED_NOW

EXPLORE = os.environ.get("HYPOTHESIS_PROFILE") == "explore"


def examples(count: int) -> int:
    """``count`` cases in CI; twenty times as many when exploring for new bugs."""
    return count * 20 if EXPLORE else count


POOL_SIZE = 60
"""Players drawn from: small enough that picks collide (the same player twice)."""

POSITIONS = (Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF)


def player(index: int, platform: Platform = Platform.SLEEPER) -> PlayerRef:
    pid = str(1000 + index)
    return PlayerRef(
        platform_id=pid,
        player_key=f"sleeper:{pid}",
        name=f"Player {pid}",
        position=None if index % 29 == 28 else POSITIONS[index % len(POSITIONS)],
        nfl_team=None if index % 13 == 0 else "KC",
    )


POOL: tuple[PlayerRef, ...] = tuple(player(i) for i in range(POOL_SIZE))

STARTER_SLOTS = [s for s in RosterSlot if s.is_starter]


@st.composite
def rosters(draw: st.DrawFn, rounds: int) -> RosterRequirements:
    """Odd lineups too: no bench, a bench longer than the draft, IDP, superflex."""
    slots = draw(st.lists(st.sampled_from(STARTER_SLOTS), min_size=0, max_size=10))
    bench = draw(st.integers(min_value=0, max_value=rounds + 3))
    if not slots and bench == 0:
        bench = 1
    return RosterRequirements.from_slot_list([*slots, *[RosterSlot.BENCH] * bench])


@st.composite
def contexts(
    draw: st.DrawFn,
    *,
    draft_type: DraftType | None = None,
    teams: int | None = None,
    rounds: int | None = None,
    platform: Platform = Platform.SLEEPER,
) -> DraftContext:
    kind = draft_type or draw(st.sampled_from(list(DraftType)))
    n_teams = teams or draw(st.integers(min_value=1, max_value=14))
    n_rounds = rounds or draw(st.integers(min_value=1, max_value=8))
    # Usually one team per slot; sometimes a league with more or fewer teams than the
    # draft's settings say (a roster added or removed after the draft was set up).
    n_managers = draw(st.sampled_from([n_teams] * 6 + [max(1, n_teams - 1), n_teams + 1]))
    managers = tuple(
        Manager(platform_id=f"m{i}", draft_slot=i if i <= n_teams else None, user_id=f"u{i}")
        for i in range(1, n_managers + 1)
    )
    ids = [m.platform_id for m in managers]
    order = draw(st.sampled_from(["none", "full", "full", "full", "partial"]))
    if kind is DraftType.AUCTION and order == "none":
        order = "full"
    slot_map: dict[int, str] = {}
    if order != "none":
        shuffled = draw(st.permutations(ids))[:n_teams]
        slot_map = {i + 1: mid for i, mid in enumerate(shuffled)}
        if order == "partial" and slot_map:
            for slot in draw(st.lists(st.sampled_from(sorted(slot_map)), max_size=n_teams)):
                slot_map.pop(slot, None)
    traded: list[TradedPick] = []
    if n_teams > 1 and kind is not DraftType.AUCTION:
        for rnd, original, owner in draw(
            st.lists(
                st.tuples(st.integers(1, n_rounds), st.sampled_from(ids), st.sampled_from(ids)),
                max_size=6,
                unique_by=lambda t: (t[0], t[1]),
            )
        ):
            if original != owner:
                traded.append(
                    TradedPick(round=rnd, original_manager_id=original, owner_manager_id=owner)
                )
    keepers = tuple(
        Keeper(manager_id=mid, player_platform_id=POOL[idx].platform_id, round=rnd)
        for mid, idx, rnd in draw(
            st.lists(
                st.tuples(
                    st.sampled_from(ids),
                    st.integers(0, POOL_SIZE - 1),
                    st.none() | st.integers(1, n_rounds + 2),
                ),
                max_size=4,
                unique_by=lambda t: t[1],
            )
        )
    )
    settings = DraftSettings(
        draft_type=kind,
        teams=n_teams,
        rounds=n_rounds,
        reversal_round=draw(st.sampled_from([0, 0, 2, 3])) if kind is DraftType.SNAKE else 0,
        auction_budget=draw(st.integers(0, 300)) if kind is DraftType.AUCTION else None,
    )
    fields: dict[str, Any] = {
        "platform": platform,
        "draft_id": "d1",
        "league_id": "l1",
        "season": "2027",
        "league_kind": LeagueKind.KEEPER if keepers else LeagueKind.REDRAFT,
        "status": draw(st.sampled_from(list(DraftStatus))),
        "settings": settings,
        "managers": managers,
        "slot_to_manager_id": slot_map,
        "traded_picks": tuple(traded),
        "keepers": keepers,
        "roster": draw(rosters(n_rounds)),
        "scoring": ScoringSettings(points_per_reception=draw(st.sampled_from([0.0, 0.5, 1.0]))),
    }
    return DraftContext(**fields)


def pick_for(
    context: DraftContext,
    pick_no: int,
    player_ref: PlayerRef,
    *,
    manager_id: str | None = None,
    amount: int | None = None,
    is_keeper: bool = False,
) -> DraftPick:
    teams = context.settings.teams
    if context.has_pick_order and pick_no <= context.settings.total_picks:
        pos = context.position_of(pick_no)
        rnd, rpick, slot = pos.round, pos.round_pick, pos.slot
        owner = manager_id or context.owner_of_pick(pick_no)
    else:
        rnd = (pick_no - 1) // teams + 1
        rpick = slot = (pick_no - 1) % teams + 1
        owner = manager_id or context.managers[(pick_no - 1) % len(context.managers)].platform_id
    manager = (
        context.manager(owner)
        if owner in {m.platform_id for m in context.managers}
        else Manager(platform_id=owner)
    )
    return DraftPick(
        platform=context.platform,
        draft_id=context.draft_id,
        pick_no=pick_no,
        round=rnd,
        round_pick=rpick,
        draft_slot=slot,
        manager=manager,
        player=player_ref,
        is_keeper=is_keeper,
        auction_amount=amount,
        observed_at=FIXED_NOW,
    )


@st.composite
def events_for(draw: st.DrawFn, context: DraftContext, *, max_size: int = 40) -> list[DraftEvent]:
    """A messy feed: picks in any order, repeats, changed picks, a stranger's team,
    undos, status flips, stale/recovered, and context reloads (new trades or keepers)."""
    total = context.settings.total_picks
    is_auction = context.settings.draft_type is DraftType.AUCTION
    ids = [m.platform_id for m in context.managers]
    events: list[DraftEvent] = []
    for _ in range(draw(st.integers(0, max_size))):
        kind = draw(
            st.sampled_from(
                ["pick"] * 8 + ["undo", "status", "stale", "recover", "reload", "wrong_team"]
            )
        )
        if kind in {"pick", "wrong_team"}:
            pick_no = draw(st.integers(1, total + 2))
            player_ref = POOL[draw(st.integers(0, POOL_SIZE - 1))]
            owner = (
                "stranger"
                if kind == "wrong_team"
                else (draw(st.sampled_from(ids)) if is_auction else None)
            )
            amount = draw(st.integers(0, 80)) if is_auction else None
            events.append(
                PickMade(
                    pick=pick_for(context, pick_no, player_ref, manager_id=owner, amount=amount)
                )
            )
        elif kind == "undo":
            events.append(PicksInvalidated(from_pick_no=draw(st.integers(1, total + 1))))
        elif kind == "status":
            events.append(
                StatusChanged(
                    previous=DraftStatus.DRAFTING, current=draw(st.sampled_from(list(DraftStatus)))
                )
            )
        elif kind == "stale":
            events.append(SourceDegraded(consecutive_failures=1, message="down"))
        elif kind == "recover":
            events.append(SourceRecovered())
        else:
            reloaded = draw(
                contexts(
                    draft_type=context.settings.draft_type,
                    teams=context.settings.teams,
                    rounds=draw(
                        st.sampled_from(
                            [context.settings.rounds, max(1, context.settings.rounds - 1)]
                        )
                    ),
                )
            )
            events.append(ContextLoaded(context=reloaded))
    return events
