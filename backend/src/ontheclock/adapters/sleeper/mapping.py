"""Pure functions that turn raw Sleeper payloads into the shared domain model.

No I/O happens here, so every rule is unit-testable against recorded fixtures.

Manager identity: in a league draft a manager is keyed by Sleeper ``roster_id`` (stable
for the season, survives ownership changes, and present on picks even when
``picked_by`` is empty). A mock draft has no rosters, so managers are keyed by draft slot.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Iterable, Sequence
from contextlib import suppress
from datetime import datetime

from pydantic import ValidationError

from ontheclock.adapters.epoch import from_epoch_ms
from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper.schemas import (
    SleeperDraft,
    SleeperDraftSettings,
    SleeperLeague,
    SleeperPick,
    SleeperRoster,
    SleeperTradedPick,
    SleeperUser,
)
from ontheclock.domain.enums import (
    DraftStatus,
    DraftType,
    LeagueKind,
    Platform,
    PlayerPool,
    Position,
    RosterSlot,
)
from ontheclock.domain.events import AuctionBlock, AuctionBlockChanged
from ontheclock.domain.models import (
    MAX_DIVISION_ID,
    MAX_PLAYOFF_TEAMS,
    MAX_ROUNDS,
    MAX_TEAMS,
    DraftContext,
    DraftPick,
    DraftSettings,
    Keeper,
    Manager,
    PlayerRef,
    RosterRequirements,
    ScoringSettings,
    SeasonSettings,
    TradedPick,
)
from ontheclock.domain.nfl import normalize_position, normalize_team

log = logging.getLogger(__name__)

DEFAULT_AUCTION_BUDGET = 200

_DRAFT_TYPES = {"snake": DraftType.SNAKE, "linear": DraftType.LINEAR, "auction": DraftType.AUCTION}
_STATUSES = {
    "pre_draft": DraftStatus.PRE_DRAFT,
    "drafting": DraftStatus.DRAFTING,
    "paused": DraftStatus.PAUSED,
    "complete": DraftStatus.COMPLETE,
}
_PLAYER_POOLS = {1: PlayerPool.ROOKIES, 2: PlayerPool.VETERANS}
"""Sleeper's draft setting ``player_type``: 0 every player, 1 rookies only, 2 veterans
only. Read off 23,000 dynasty drafts crawled on 2026-12-14: of those with 1, 5,165 were
short boards (rookie drafts) and 38 full; of those with 2, 770 were full startups."""
_LEAGUE_KINDS = {
    0: LeagueKind.REDRAFT,
    1: LeagueKind.KEEPER,
    2: LeagueKind.DYNASTY,
    3: LeagueKind.GUILLOTINE,
}

# Sleeper roster_positions entries that are not draft slots (filled outside the draft).
_NON_DRAFT_SLOTS = frozenset({"IR", "TAXI"})

# Draft-settings key -> slot, used when there is no league (mock drafts).
_SETTINGS_SLOTS: tuple[tuple[str, RosterSlot], ...] = (
    ("slots_qb", RosterSlot.QB),
    ("slots_rb", RosterSlot.RB),
    ("slots_wr", RosterSlot.WR),
    ("slots_te", RosterSlot.TE),
    ("slots_flex", RosterSlot.FLEX),
    ("slots_wrrb_flex", RosterSlot.WRRB_FLEX),
    ("slots_rec_flex", RosterSlot.REC_FLEX),
    ("slots_super_flex", RosterSlot.SUPER_FLEX),
    ("slots_k", RosterSlot.K),
    ("slots_def", RosterSlot.DEF),
    ("slots_dl", RosterSlot.DL),
    ("slots_lb", RosterSlot.LB),
    ("slots_db", RosterSlot.DB),
    ("slots_idp_flex", RosterSlot.IDP_FLEX),
    ("slots_bn", RosterSlot.BENCH),
)

# Mock drafts only carry a scoring "type" label, not the full table. The labels are
# made of these words: std, half_ppr, ppr, 2qb, idp, idp_1qb, dynasty, dynasty_ppr,
# dynasty_half_ppr, dynasty_2qb, dynasty_std...
_LABEL_WORDS = frozenset({"std", "half", "ppr", "2qb", "1qb", "idp", "dynasty"})


# ------------------------------------------------------------------- scalar fields


def map_draft_type(raw: str) -> DraftType:
    try:
        return _DRAFT_TYPES[raw]
    except KeyError:
        raise UnexpectedPayloadError(f"unknown Sleeper draft type {raw!r}") from None


def map_status(raw: str) -> DraftStatus:
    try:
        return _STATUSES[raw]
    except KeyError:
        raise UnexpectedPayloadError(f"unknown Sleeper draft status {raw!r}") from None


_PLAYER_ID = re.compile(r"[A-Za-z0-9]{1,12}")
_MAX_BID = 100_000
_MAX_SLOT = 64


def map_block(draft: SleeperDraft) -> AuctionBlockChanged:
    """Who is up for bids in an auction, from the draft's ``metadata``: nobody unless
    the draft is running and the player and the bid read right. A slot or time that
    doesn't read right is left out rather than guessed."""
    meta = draft.metadata
    at = None if meta is None else from_epoch_ms(meta.last_action_at)
    if meta is None or draft.status != "drafting":
        return AuctionBlockChanged(block=None, at=at)
    nobody = AuctionBlockChanged(block=None, at=at, nominating_slot=_slot(meta.nominating_slot))
    player_id, bid = meta.nominated_player_id, meta.highest_offer
    if player_id is None or not _PLAYER_ID.fullmatch(player_id):
        return nobody
    if bid is None or not 0 <= bid <= _MAX_BID:
        return AuctionBlockChanged(block=None, at=at)
    block = AuctionBlock(
        platform_id=player_id,
        player_key=f"sleeper:{player_id}",
        bid=bid,
        bidder_slot=_slot(meta.offering_slot),
        nominator_slot=_slot(meta.nominating_slot),
        ends_at=_iso_time(meta.timer_end_at),
    )
    return AuctionBlockChanged(block=block, at=at)


def _slot(value: int | None) -> int | None:
    return value if value is not None and 1 <= value <= _MAX_SLOT else None


def _iso_time(value: str | None) -> datetime | None:
    if value is None or len(value) > 40:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def team_count(settings: SleeperDraftSettings) -> int:
    """The draft's number of teams, refused if no draft can have it: a team (or a slot)
    is made for each, so a count like 10^15 would ask for that many before anything
    else said no."""
    teams = settings.teams
    if not 1 <= teams <= MAX_TEAMS:
        raise UnexpectedPayloadError(f"draft lists {teams} teams")
    return teams


def map_league_kind(league: SleeperLeague | None) -> LeagueKind:
    if league is None:
        return LeagueKind.MOCK
    kind = league.settings.type
    if kind is None:
        return LeagueKind.REDRAFT
    if kind not in _LEAGUE_KINDS:
        log.warning("unknown Sleeper league type %s; treating as redraft", kind)
        return LeagueKind.REDRAFT
    return _LEAGUE_KINDS[kind]


def map_settings(draft: SleeperDraft) -> DraftSettings:
    draft_type = map_draft_type(draft.type)
    raw = draft.settings
    budget = raw.budget
    if draft_type is DraftType.AUCTION and budget is None:
        log.warning(
            "auction draft %s has no budget; assuming %d", draft.draft_id, DEFAULT_AUCTION_BUDGET
        )
        budget = DEFAULT_AUCTION_BUDGET
    return DraftSettings(
        draft_type=draft_type,
        teams=raw.teams,
        rounds=raw.rounds,
        pick_timer_seconds=raw.pick_timer,
        reversal_round=(raw.reversal_round or 0) if draft_type is DraftType.SNAKE else 0,
        auction_budget=budget if draft_type is DraftType.AUCTION else None,
        nomination_timer_seconds=raw.nomination_timer if draft_type is DraftType.AUCTION else None,
        player_pool=_PLAYER_POOLS.get(raw.player_type or 0, PlayerPool.ALL),
    )


def map_season(league: SleeperLeague | None) -> SeasonSettings | None:
    """The league's regular season and playoffs, or ``None`` when it doesn't say or says
    something no season can be (logged): the report then assumes the common format."""
    if league is None:
        return None
    raw = league.settings
    if raw.playoff_week_start is None or raw.playoff_teams is None:
        return None
    start = raw.start_week if raw.start_week is not None and raw.start_week >= 1 else 1
    teams = raw.playoff_teams
    rounds = math.ceil(math.log2(teams)) if 2 <= teams <= MAX_PLAYOFF_TEAMS else 0
    # An unknown round type is read as one week a round, Sleeper's default.
    doubled = {1: (1,) * (rounds - 1) + (2,), 2: (2,) * rounds} if rounds else {}
    try:
        return SeasonSettings(
            regular_weeks=raw.playoff_week_start - start,
            playoff_teams=teams,
            round_weeks=doubled.get(raw.playoff_round_type or 0, ()),
            reseed=raw.playoff_seed_type == 1,
            median_game=raw.league_average_match == 1,
        )
    except ValidationError:
        log.warning(
            "league %s: season settings make no season (playoffs from week %s, %s teams,"
            " start week %s); assuming the common format",
            league.league_id,
            raw.playoff_week_start,
            raw.playoff_teams,
            raw.start_week,
        )
        return None


def map_divisions(league: SleeperLeague | None, rosters: Sequence[SleeperRoster]) -> dict[str, int]:
    """Each team's division (by manager id) in a league of two or more divisions, or
    nothing. A team with no division, or one past the league's count, is in none."""
    count = league.settings.divisions if league is not None else None
    if count is None or count < 2:
        return {}
    divisions = {
        str(roster.roster_id): roster.settings.division
        for roster in rosters
        if roster.settings is not None
        and roster.settings.division is not None
        and 1 <= roster.settings.division <= min(count, MAX_DIVISION_ID)
    }
    return divisions if len(set(divisions.values())) >= 2 else {}


def map_roster(
    league: SleeperLeague | None, settings: SleeperDraftSettings, *, auction: bool = False
) -> RosterRequirements:
    slots: list[RosterSlot] = []
    reserve = 0
    if league is not None and league.roster_positions:
        for entry in league.roster_positions:
            if entry in _NON_DRAFT_SLOTS:
                reserve += 1
                continue
            try:
                slots.append(RosterSlot(entry))
            except ValueError:
                log.warning("unknown Sleeper roster position %r; ignoring", entry)
        reserve += (league.settings.reserve_slots or 0) + (league.settings.taxi_slots or 0)
    else:
        for key, slot in _SETTINGS_SLOTS:
            count = getattr(settings, key) or 0
            if count > MAX_ROUNDS:  # checked before a list that long is made
                raise UnexpectedPayloadError(f"draft lists {count} {slot.value} slots")
            slots.extend([slot] * count)
    if not slots:
        raise UnexpectedPayloadError("draft has no roster positions")
    if len(slots) > MAX_ROUNDS:
        # Longer than the longest draft there can be, so not a real roster; and the
        # advice works through every starting spot of every team.
        raise UnexpectedPayloadError(f"draft lists {len(slots)} roster spots")
    # A draft with more rounds than the slots listed (a mock lists no bench): the rest
    # of the picks sit on the bench.
    roster = RosterRequirements.from_slot_list(
        slots, reserve_slots=reserve, position_limits=map_position_limits(settings)
    ).for_rounds(settings.rounds)
    return _trim_bench(roster, settings.rounds) if auction else roster


def _trim_bench(roster: RosterRequirements, rounds: int) -> RosterRequirements:
    """An auction with fewer rounds than roster spots buys ``rounds`` players a team
    (the rest come from waivers), so the bench shrinks: every open spot holds back a
    dollar. With more starting spots than rounds the roster is left as it is."""
    extra = roster.size - rounds
    if extra <= 0 or roster.starters > rounds:
        return roster
    slots = dict(roster.slots)
    bench = slots.pop(RosterSlot.BENCH, 0) - extra
    if bench > 0:
        slots[RosterSlot.BENCH] = bench
    return roster.model_copy(update={"slots": slots})


def starting_slots(settings: SleeperDraftSettings) -> int | None:
    """How many starting (non-bench) slots a draft's own settings list, or ``None`` if
    they list none (the slots are then only known from the league)."""
    starters = sum(getattr(settings, key) or 0 for key, slot in _SETTINGS_SLOTS if slot.is_starter)
    return starters or None


def map_position_limits(settings: SleeperDraftSettings) -> dict[Position, int]:
    """The position limits this draft enforces.

    Sleeper sends ``position_limit_<position>`` for the positions a league limits, and
    ``enforce_position_limits`` for whether its draft room holds teams to them. Only
    limits the draft is known to enforce are returned: treating a limit as binding when
    it is not would call a pick impossible that can happen, which is the worse mistake.
    """
    if not settings.enforce_position_limits:
        return {}
    limits: dict[Position, int] = {}
    for position in Position:
        limit = getattr(settings, f"position_limit_{position.value.lower()}")
        if limit is not None and limit >= 1:
            limits[position] = limit
    return limits


def _label_ppr(label: str) -> float | None:
    """Points per reception a scoring label stands for; ``None`` for a label we have
    never seen. Sleeper builds them from a few words (``dynasty_half_ppr``, ``idp_1qb``)."""
    words = set(label.lower().split("_"))
    if not words <= _LABEL_WORDS:
        return None
    if "half" in words:
        return 0.5
    return 0.0 if "std" in words else 1.0


def map_scoring(league: SleeperLeague | None, draft: SleeperDraft) -> ScoringSettings:
    label = draft.metadata.scoring_type if draft.metadata else None
    if league is not None and league.scoring_settings:
        raw = league.scoring_settings
        return ScoringSettings(
            raw=dict(raw),
            points_per_reception=raw.get("rec", 0.0),
            passing_td_points=raw.get("pass_td", 4.0),
            te_reception_bonus=raw.get("bonus_rec_te", 0.0),
            platform_label=label,
        )
    ppr = _label_ppr(label or "ppr")
    if ppr is None:
        log.warning("unknown Sleeper scoring_type %r; assuming PPR", label)
        ppr = 1.0
    return ScoringSettings(points_per_reception=ppr, platform_label=label)


# ------------------------------------------------------------------------ managers


def map_managers(
    draft: SleeperDraft,
    users: Sequence[SleeperUser],
    rosters: Sequence[SleeperRoster],
) -> tuple[tuple[Manager, ...], dict[int, str]]:
    """Build managers and the slot -> manager map."""
    users_by_id = {u.user_id: u for u in users}
    order = draft.draft_order or {}

    if rosters:
        roster_slot = {
            roster_id: slot
            for slot, roster_id in (draft.slot_to_roster_id or {}).items()
            if roster_id is not None
        }
        managers: list[Manager] = []
        for roster in sorted(rosters, key=lambda r: r.roster_id):
            user = users_by_id.get(roster.owner_id) if roster.owner_id else None
            managers.append(
                Manager(
                    platform_id=str(roster.roster_id),
                    user_id=roster.owner_id,
                    has_account=bool(roster.owner_id),
                    display_name=user.display_name if user else None,
                    team_name=user.metadata.team_name if user and user.metadata else None,
                    draft_slot=roster_slot.get(roster.roster_id),
                )
            )
        known = {m.platform_id for m in managers}
        slot_map: dict[int, str] = {}
        for slot, roster_id in roster_slot_items(draft):
            if str(roster_id) in known:
                slot_map[slot] = str(roster_id)
            else:
                log.warning("slot %d points at unknown roster %s", slot, roster_id)
        return tuple(managers), slot_map

    # Mock draft: no rosters, so the draft slot is the manager.
    teams = team_count(draft.settings)
    user_by_slot = {slot: user_id for user_id, slot in order.items()}
    managers = [
        Manager(
            platform_id=str(slot),
            user_id=user_by_slot.get(slot),
            has_account=user_by_slot.get(slot) is not None,
            display_name=(
                users_by_id[user_by_slot[slot]].display_name
                if user_by_slot.get(slot) in users_by_id
                else None
            ),
            draft_slot=slot,
        )
        for slot in range(1, teams + 1)
    ]
    # Mock order is "set" once Sleeper has assigned at least one user a slot.
    slot_map = {slot: str(slot) for slot in range(1, teams + 1)} if order else {}
    return tuple(managers), slot_map


def roster_slot_items(draft: SleeperDraft) -> Iterable[tuple[int, int]]:
    """The draft's board columns and the rosters in them. An auction has columns too
    (its nomination order): they carry no pick order, but they are how a team is
    named, in the draft room and by the clients."""
    return (
        (slot, roster_id)
        for slot, roster_id in sorted((draft.slot_to_roster_id or {}).items())
        if roster_id is not None
    )


def map_traded_picks(
    draft: SleeperDraft, traded: Sequence[SleeperTradedPick], manager_ids: set[str]
) -> tuple[TradedPick, ...]:
    result: list[TradedPick] = []
    for tp in traded:
        if tp.season != draft.season:
            continue
        original, owner = str(tp.roster_id), str(tp.owner_id)
        if original == owner:
            continue  # traded away and back
        if original not in manager_ids or owner not in manager_ids:
            log.warning("ignoring traded pick with unknown roster: %s", tp)
            continue
        result.append(
            TradedPick(round=tp.round, original_manager_id=original, owner_manager_id=owner)
        )
    return tuple(sorted(result, key=lambda t: (t.round, int(t.original_manager_id))))


def map_keepers(rosters: Sequence[SleeperRoster]) -> tuple[Keeper, ...]:
    return tuple(
        Keeper(manager_id=str(r.roster_id), player_platform_id=player_id)
        for r in rosters
        for player_id in (r.keepers or [])
    )


# ------------------------------------------------------------------------- context


def build_context(
    draft: SleeperDraft,
    *,
    league: SleeperLeague | None = None,
    users: Sequence[SleeperUser] = (),
    rosters: Sequence[SleeperRoster] = (),
    traded_picks: Sequence[SleeperTradedPick] = (),
) -> DraftContext:
    """Assemble a :class:`DraftContext` from everything Sleeper tells us at draft start."""
    if draft.sport not in (None, "nfl"):
        raise UnexpectedPayloadError(f"draft {draft.draft_id} is for {draft.sport}, not NFL")
    managers, slot_map = map_managers(draft, users, rosters)
    divisions = map_divisions(league, rosters)
    if divisions:
        managers = tuple(
            m.model_copy(update={"division": divisions.get(m.platform_id)}) for m in managers
        )
    manager_ids = {m.platform_id for m in managers}
    return DraftContext(
        platform=Platform.SLEEPER,
        draft_id=draft.draft_id,
        league_id=draft.league_id,
        league_name=league.name if league else (draft.metadata.name if draft.metadata else None),
        season=draft.season,
        league_kind=map_league_kind(league),
        best_ball=bool(league is not None and league.settings.best_ball),
        status=map_status(draft.status),
        settings=map_settings(draft),
        managers=managers,
        slot_to_manager_id=slot_map,
        traded_picks=map_traded_picks(draft, traded_picks, manager_ids),
        roster=map_roster(
            league, draft.settings, auction=map_draft_type(draft.type) is DraftType.AUCTION
        ),
        scoring=map_scoring(league, draft),
        keepers=map_keepers(rosters),
        start_time=from_epoch_ms(draft.start_time),
        season_settings=map_season(league),
    )


# --------------------------------------------------------------------------- picks


def map_player(pick: SleeperPick) -> PlayerRef:
    meta = pick.metadata
    name = " ".join(part for part in (meta.first_name, meta.last_name) if part).strip()
    return PlayerRef(
        platform_id=pick.player_id,
        player_key=f"sleeper:{pick.player_id}",
        name=name or pick.player_id,
        position=normalize_position(meta.position),
        nfl_team=normalize_team(meta.team),
    )


def _drafted(pick: SleeperPick, listed: Position | None, roster: RosterRequirements) -> PlayerRef:
    player = map_player(pick)
    position = fitting_position(player.position, listed, roster)
    return player.model_copy(update={"position": position})


def _manager_for_pick(pick: SleeperPick, context: DraftContext) -> str:
    known = {m.platform_id for m in context.managers}
    if pick.roster_id is not None and str(pick.roster_id) in known:
        return str(pick.roster_id)
    if context.league_kind is LeagueKind.MOCK and str(pick.draft_slot) in known:
        return str(pick.draft_slot)
    if context.settings.draft_type is not DraftType.AUCTION:
        # Sleeper named a team we don't know. The pick number already says whose turn
        # it was, so the board's own owner of that pick is the best answer.
        with suppress(ValueError):  # no order, or no team in that column
            return context.owner_of_pick(pick.pick_no)
    raise UnexpectedPayloadError(
        f"cannot tell which team made pick {pick.pick_no} (roster_id={pick.roster_id})"
    )


def fitting_position(
    position: Position | None, listed: Position | None, roster: RosterRequirements
) -> Position | None:
    """The position a drafted player fills in this league. A pick carries one position;
    Sleeper's player list may know another (a two-way player: a cornerback who also
    plays receiver is a receiver where there is no spot for a cornerback). The pick's
    own stands while a starting spot takes it."""
    if listed is None or listed is position:
        return position
    starts = {
        fills
        for slot, count in roster.slots.items()
        if count and slot.is_starter
        for fills in slot.eligible
    }
    return listed if position not in starts and listed in starts else position


def map_pick(
    pick: SleeperPick,
    context: DraftContext,
    observed_at: datetime,
    *,
    listed: Position | None = None,
) -> DraftPick:
    """``listed``: the player's position in Sleeper's player list, when it is held (see
    :func:`fitting_position`)."""
    teams = context.settings.teams
    round_pick = (pick.pick_no - 1) % teams + 1
    if context.settings.draft_type is not DraftType.AUCTION:
        pos = context.position_of(pick.pick_no)
        round_pick = pos.round_pick
        if (pos.round, pos.slot) != (pick.round, pick.draft_slot):
            # Means our pick-order math (e.g. reversal_round semantics) disagrees with
            # Sleeper. We trust Sleeper's board position, but want to hear about it.
            log.warning(
                "pick %d: Sleeper says round %d slot %d, we computed round %d slot %d",
                pick.pick_no, pick.round, pick.draft_slot, pos.round, pos.slot,
            )  # fmt: skip
    manager = context.manager(_manager_for_pick(pick, context))
    return DraftPick(
        platform=Platform.SLEEPER,
        draft_id=pick.draft_id,
        pick_no=pick.pick_no,
        round=pick.round,
        round_pick=round_pick,
        draft_slot=pick.draft_slot,
        manager=manager,
        player=_drafted(pick, listed, context.roster),
        is_keeper=bool(pick.is_keeper),
        auction_amount=(
            pick.metadata.amount if context.settings.draft_type is DraftType.AUCTION else None
        ),
        picked_by_user_id=pick.picked_by,
        account_recorded=pick.picked_by is not None,
        observed_at=observed_at,
    )


def map_picks(
    picks: Iterable[SleeperPick], context: DraftContext, observed_at: datetime
) -> list[DraftPick]:
    return [map_pick(p, context, observed_at) for p in sorted(picks, key=lambda p: p.pick_no)]
