"""Pure functions from ESPN's league JSON to the shared :class:`DraftContext`.

ESPN numbers everything: lineup slots, positions, NFL teams and scoring stats. The
tables below are the ones ESPN's own web app uses (cross-checked against the
open-source ``espn-api`` package). Scoring is translated into Sleeper's stat keys,
because the projections behind pick advice are Sleeper's.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping

from pydantic import ValidationError

from ontheclock.adapters.epoch import from_epoch_ms
from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.espn.schemas import EspnDraftPick, EspnLeague, EspnScoringItem
from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Platform, Position
from ontheclock.domain.enums import RosterSlot as Slot
from ontheclock.domain.models import (
    MAX_DIVISION_ID,
    MAX_PLAYOFF_TEAMS,
    MAX_ROUNDS,
    DraftContext,
    DraftSettings,
    Manager,
    RosterRequirements,
    ScoringSettings,
    SeasonSettings,
    TradedPick,
)
from ontheclock.domain.nfl import normalize_team

log = logging.getLogger(__name__)

# ------------------------------------------------------------------------- tables

LINEUP_SLOTS: Mapping[int, Slot | None] = {
    0: Slot.QB,
    1: Slot.QB,  # "TQB", a team's quarterbacks as one player: rare, drafted like a QB
    2: Slot.RB,
    3: Slot.WRRB_FLEX,  # RB/WR
    4: Slot.WR,
    5: Slot.REC_FLEX,  # WR/TE
    6: Slot.TE,
    7: Slot.SUPER_FLEX,  # "OP", offensive player
    8: Slot.DL,  # DT
    9: Slot.DL,  # DE
    10: Slot.LB,
    11: Slot.DL,
    12: Slot.DB,  # CB
    13: Slot.DB,  # S
    14: Slot.DB,
    15: Slot.IDP_FLEX,  # DP
    16: Slot.DEF,  # D/ST
    17: Slot.K,
    18: Slot.BENCH,  # P: a punter is drafted, but we have no slot for one
    19: Slot.BENCH,  # HC: likewise a head coach
    20: Slot.BENCH,
    23: Slot.FLEX,  # RB/WR/TE
}
"""ESPN lineup slot id -> our slot. Slots not listed (21 IR, 22 unused, 24 and 25)
are not filled in the draft."""

RESERVE_SLOTS = frozenset({21})
"""IR: on the roster, not drafted (a league with one IR slot drafts one round fewer)."""

POSITIONS: Mapping[int, Position] = {
    1: Position.QB,
    2: Position.RB,
    3: Position.WR,
    4: Position.TE,
    5: Position.K,
    9: Position.DL,  # DT
    10: Position.DL,  # DE
    11: Position.LB,
    12: Position.DB,  # CB
    13: Position.DB,  # S
    16: Position.DEF,  # D/ST
}
"""ESPN ``defaultPositionId`` -> our position (punters, 7, and head coaches, 14, have
none)."""

PRO_TEAMS: Mapping[int, str] = {
    1: "ATL", 2: "BUF", 3: "CHI", 4: "CIN", 5: "CLE", 6: "DAL", 7: "DEN", 8: "DET",
    9: "GB", 10: "TEN", 11: "IND", 12: "KC", 13: "LV", 14: "LAR", 15: "MIA", 16: "MIN",
    17: "NE", 18: "NO", 19: "NYG", 20: "NYJ", 21: "PHI", 22: "ARI", 23: "PIT", 24: "LAC",
    25: "SF", 26: "SEA", 27: "TB", 28: "WSH", 29: "CAR", 30: "JAX", 33: "BAL", 34: "HOU",
}  # fmt: skip
"""ESPN ``proTeamId`` -> abbreviation (0 is a free agent)."""

DEFENSE_ID_BASE = -16000
"""A team defense's player id is ``-16000 - proTeamId`` (``-16008`` is Detroit)."""


def nfl_team(pro_team_id: int | None) -> str | None:
    if pro_team_id is None:
        return None
    return normalize_team(PRO_TEAMS.get(pro_team_id))


def defense_team(player_id: int) -> str | None:
    """The team of a defense's player id, or ``None`` if it is not one."""
    if player_id >= 0:
        return None
    return nfl_team(DEFENSE_ID_BASE - player_id)


_PER_YARDS = {5: 5, 6: 10, 7: 20, 8: 25, 9: 50, 10: 100}

SCORING: Mapping[int, tuple[tuple[str, float], ...]] = {
    # Passing.
    3: (("pass_yd", 1.0),),
    **{stat: (("pass_yd", 1.0 / yards),) for stat, yards in _PER_YARDS.items()},
    4: (("pass_td", 1.0),),
    19: (("pass_2pt", 1.0),),
    20: (("pass_int", 1.0),),
    # Rushing: "every N yards" are 27-32.
    24: (("rush_yd", 1.0),),
    **{stat + 22: (("rush_yd", 1.0 / yards),) for stat, yards in _PER_YARDS.items()},
    25: (("rush_td", 1.0),),
    26: (("rush_2pt", 1.0),),
    # Receiving: "every N yards" are 47-52.
    42: (("rec_yd", 1.0),),
    **{stat + 42: (("rec_yd", 1.0 / yards),) for stat, yards in _PER_YARDS.items()},
    43: (("rec_td", 1.0),),
    44: (("rec_2pt", 1.0),),
    53: (("rec", 1.0),),
    # Ball security.
    72: (("fum_lost", 1.0),),
    68: (("fum", 1.0),),
    # Kicking.
    74: (("fgm_50p", 1.0),),
    198: (("fgm_50_59", 1.0),),
    201: (("fgm_60p", 1.0),),
    77: (("fgm_40_49", 1.0),),
    80: (("fgm_0_19", 1.0), ("fgm_20_29", 1.0), ("fgm_30_39", 1.0)),
    85: (("fgmiss", 1.0),),
    76: (("fgmiss_50p", 1.0),),
    79: (("fgmiss_40_49", 1.0),),
    82: (("fgmiss_0_19", 1.0), ("fgmiss_20_29", 1.0), ("fgmiss_30_39", 1.0)),
    86: (("xpm", 1.0),),
    88: (("xpmiss", 1.0),),
    # Team defense: counting stats, and the points-allowed bands both platforms share.
    95: (("int", 1.0),),
    96: (("fum_rec", 1.0),),
    97: (("blk_kick", 1.0),),
    98: (("safe", 1.0),),
    99: (("sack", 1.0),),
    94: (("def_td", 1.0),),
    106: (("ff", 1.0),),
    89: (("pts_allow_0", 1.0),),
    90: (("pts_allow_1_6", 1.0),),
    91: (("pts_allow_7_13", 1.0),),
    123: (("pts_allow_28_34", 1.0),),
}
"""ESPN scoring stat id -> the Sleeper stat keys it pays and the factor per unit.
"Every 25 passing yards" (stat 8) pays per 25 yards, so per yard it is 1/25 of that.
Everything else ESPN can score (yardage bonuses, return yards, points-allowed bands
Sleeper splits differently, individual defensive players) has no Sleeper key here and
moves nobody's projected points, which is the same limit Sleeper leagues have."""

TE_SLOT = "6"
RECEPTIONS = 53
DEFENSE_SLOT = "16"
DEFENSE_STATS = frozenset({89, 90, 91, 94, 95, 96, 97, 98, 99, 106, 123})
"""The mapped stats that only a team defense (D/ST) scores. ESPN files what a D/ST
earns for them under ``pointsOverrides["16"]`` (lineup slot 16 is D/ST) with ``points``
0: seen in a real ESPN mock league, December 2026 (an interception ``{"statId": 95,
"points": 0, "pointsOverrides": {"16": 2}}``)."""


# ------------------------------------------------------------------------ scoring


def map_scoring(items: list[EspnScoringItem]) -> tuple[ScoringSettings, tuple[int, ...]]:
    """The league's scoring in Sleeper's stat keys, and the ESPN stat ids that could
    not be translated (they are listed so the UI can say what advice leaves out)."""
    raw: dict[str, float] = {}
    unmapped: list[int] = []
    te_bonus = 0.0
    for item in items:
        stat = item.stat_id
        if stat is None:
            continue
        keys = SCORING.get(stat)
        if keys is None:
            if item.points or any(item.points_overrides.values()):
                unmapped.append(stat)
            continue
        points = item.points
        if stat in DEFENSE_STATS:
            points = item.points_overrides.get(DEFENSE_SLOT, points)
        for key, factor in keys:
            raw[key] = raw.get(key, 0.0) + points * factor
        if stat == RECEPTIONS and TE_SLOT in item.points_overrides:
            te_bonus = item.points_overrides[TE_SLOT] - item.points
    if te_bonus:
        raw["bonus_rec_te"] = te_bonus
    raw = {key: round(value, 6) for key, value in raw.items()}
    scoring = ScoringSettings(
        raw=raw,
        points_per_reception=raw.get("rec", 0.0),
        passing_td_points=raw.get("pass_td", 4.0),
        te_reception_bonus=te_bonus,
        platform_label=None,
    )
    return scoring, tuple(sorted(set(unmapped)))


# ------------------------------------------------------------------------- roster


def map_roster(league: EspnLeague) -> RosterRequirements:
    slots: dict[Slot, int] = {}
    reserve = 0
    for slot_id, count in league.settings.roster_settings.lineup_slot_counts.items():
        if count <= 0:
            continue
        if slot_id in RESERVE_SLOTS:
            reserve += count
            continue
        slot = LINEUP_SLOTS.get(slot_id)
        if slot is None:
            continue
        slots[slot] = slots.get(slot, 0) + count
    if not slots:
        raise UnexpectedPayloadError("the ESPN league has no roster slots")
    # ESPN's position limits (rosterSettings.positionLimits) are left out on purpose:
    # whether its draft room refuses a pick past them is unverified, and treating a
    # limit as binding when it is not calls a possible pick impossible.
    return RosterRequirements(slots=slots, reserve_slots=reserve)


# -------------------------------------------------------------------------- draft


DRAFT_TYPES: Mapping[str, DraftType] = {
    "SNAKE": DraftType.SNAKE,
    "LINEAR": DraftType.LINEAR,
    "AUCTION": DraftType.AUCTION,
}


MEDIAN_WIN = "WIN_BONUS_TOP_HALF"


def map_divisions(league: EspnLeague) -> dict[int, int]:
    """Each team's division (by team id) when the teams are in two or more, or
    nothing. A team with no division, or a number no league has, is in none."""
    divisions = {
        team.id: team.division_id
        for team in league.teams
        if team.division_id is not None and 0 <= team.division_id <= MAX_DIVISION_ID
    }
    return divisions if len(set(divisions.values())) >= 2 else {}


def map_season(league: EspnLeague) -> SeasonSettings | None:
    """The league's regular season and playoffs, or ``None`` when ESPN doesn't say, or
    says something this can't play (regular matchups of more than a week; anything no
    season can be, logged): the report then assumes the common format."""
    schedule = league.settings.schedule_settings
    regular, teams = schedule.matchup_period_count, schedule.playoff_team_count
    if regular is None or teams is None or (schedule.matchup_period_length or 1) != 1:
        return None
    rounds = math.ceil(math.log2(teams)) if 2 <= teams <= MAX_PLAYOFF_TEAMS else 0
    by_round = [
        weeks for _round, weeks in sorted(schedule.playoff_matchup_period_length_by_round.items())
    ]
    length = schedule.playoff_matchup_period_length or 1  # missing or 0: a week
    if schedule.variable_playoff_matchup_period_length and rounds and len(by_round) == rounds:
        round_weeks = tuple(by_round)
    else:
        round_weeks = (length,) * rounds if length != 1 else ()
    try:
        return SeasonSettings(
            regular_weeks=regular,
            playoff_teams=teams,
            round_weeks=round_weeks,
            reseed=schedule.playoff_reseed,
            median_game=league.settings.scoring_settings.scoring_enhancement_type == MEDIAN_WIN,
        )
    except ValidationError:
        log.warning(
            "ESPN season settings make no season (%s regular weeks, %s playoff teams,"
            " rounds of %s weeks); assuming the common format",
            regular,
            teams,
            round_weeks or length,
        )
        return None


def map_draft_type(raw: str | None) -> DraftType:
    value = (raw or "SNAKE").upper()
    if value == "OFFLINE":
        raise UnexpectedPayloadError("this league drafts offline: there is no draft room to follow")
    draft_type = DRAFT_TYPES.get(value)
    if draft_type is None:
        raise UnexpectedPayloadError(f"unknown ESPN draft type {value[:20]!r}")
    return draft_type


def map_status(league: EspnLeague) -> DraftStatus:
    detail = league.draft_detail
    if detail.drafted:
        return DraftStatus.COMPLETE
    if detail.in_progress:
        return DraftStatus.DRAFTING
    return DraftStatus.PRE_DRAFT


def _board_picks(league: EspnLeague) -> list[EspnDraftPick]:
    return [
        pick
        for pick in league.draft_detail.picks
        if pick.overall_pick_number is not None and pick.overall_pick_number >= 1
    ]


def map_traded_picks(league: EspnLeague, context: DraftContext) -> tuple[TradedPick, ...]:
    """Picks whose listed team is not the team of their board column.

    Unverified: that ESPN lists every pick of the board before the draft, with the
    team that owns it after trades. If it does not, there is nothing to compare and
    no pick is traded."""
    if not context.has_pick_order:
        return ()
    known = {m.platform_id for m in context.managers}
    traded: dict[tuple[int, str], str] = {}
    for pick in _board_picks(league):
        pick_no = pick.overall_pick_number
        if pick_no is None or pick_no > context.settings.total_picks or pick.team_id is None:
            continue
        owner = str(pick.team_id)
        position = context.position_of(pick_no)
        original = context.slot_to_manager_id[position.slot]
        if owner != original and owner in known:
            traded[(position.round, original)] = owner
    return tuple(
        TradedPick(round=rnd, original_manager_id=original, owner_manager_id=owner)
        for (rnd, original), owner in sorted(traded.items())
    )


def build_context(
    league: EspnLeague,
    *,
    draft_id: str,
    league_id: str,
    season: str,
) -> tuple[DraftContext, tuple[int, ...]]:
    """The draft context for an ESPN league, and the scoring stat ids that could not
    be translated. ``draft_id`` is the server's id for this followed draft."""
    settings = league.settings
    draft = settings.draft_settings
    draft_type = map_draft_type(draft.type)
    teams = league.teams
    if not teams:
        raise UnexpectedPayloadError("the ESPN league has no teams")
    if len({t.id for t in teams}) != len(teams):
        raise UnexpectedPayloadError("the ESPN league lists a team twice")
    size = settings.size or len(teams)
    if size != len(teams):
        # A league can list fewer teams than its size before everyone has joined.
        log.info("ESPN league size %d but %d teams listed", size, len(teams))
    roster = map_roster(league)
    rounds = roster.size
    if not 1 <= rounds <= MAX_ROUNDS:
        raise UnexpectedPayloadError(f"an ESPN roster of {rounds} players can't be drafted")
    order = [team_id for team_id in draft.pick_order if any(t.id == team_id for t in teams)]
    slot_map: dict[int, str] = {}
    if len(order) == len(teams) == len(set(order)):
        slot_map = {slot: str(team_id) for slot, team_id in enumerate(order, start=1)}
    elif draft_type is DraftType.AUCTION:
        # An auction's columns carry no pick order, only who is who (the clients name
        # a team by its column): with no nomination order yet, by team id.
        ids = sorted(t.id for t in teams)
        slot_map = {slot: str(team_id) for slot, team_id in enumerate(ids, start=1)}
    slot_of = {manager_id: slot for slot, manager_id in slot_map.items()}
    divisions = map_divisions(league)
    managers = tuple(
        Manager(
            platform_id=str(team.id),
            # The owner key (never the ESPN account id): it matches this manager to
            # the same person in the league's past drafts.
            user_id=team.owner_key,
            display_name=None,
            team_name=team.display_name,
            draft_slot=slot_of.get(str(team.id)),
            # Only a mock lobby room says who is the computer: a team nobody joined
            # has no owner there. In a league an ownerless team is no such thing.
            has_account=team.has_owner if draft.is_mock_lobby else None,
            division=divisions.get(team.id),
        )
        for team in sorted(teams, key=lambda t: t.id)
    )
    scoring, unmapped = map_scoring(settings.scoring_settings.scoring_items)
    budget = draft.auction_budget if draft_type is DraftType.AUCTION else None
    if draft_type is DraftType.AUCTION and budget is None:
        budget = 200  # ESPN's default; unverified that the field is always sent
    context = DraftContext(
        platform=Platform.ESPN,
        draft_id=draft_id,
        league_id=league_id,
        league_name=settings.name,
        season=season,
        league_kind=LeagueKind.KEEPER if (draft.keeper_count or 0) > 0 else LeagueKind.REDRAFT,
        status=map_status(league),
        settings=DraftSettings(
            draft_type=draft_type,
            teams=len(teams),
            rounds=rounds,
            pick_timer_seconds=draft.time_per_selection,
            reversal_round=0,
            auction_budget=budget,
        ),
        managers=managers,
        slot_to_manager_id=slot_map,
        roster=roster,
        scoring=scoring,
        start_time=from_epoch_ms(draft.date),
        season_settings=map_season(league),
    )
    traded = map_traded_picks(league, context)
    if traded:
        context = context.model_copy(update={"traded_picks": traded})
    return context, unmapped


def keeper_picks(league: EspnLeague) -> list[tuple[int, int, int, int]]:
    """``(pick number, team id, player id, price)`` for board picks ESPN lists as kept
    (``keeper`` or ``reservedForKeeper``) with a player. ``price`` is the pick's
    ``bidAmount`` (a keeper's salary in an auction; 0 when none). A real private league
    (December 2026, after its draft) lists every pick with ``keeper: false``; how a
    keeper league lists its keepers before the draft is unverified, so the room's own
    board (INIT) is read for them too (see ``board.PickTracker``)."""
    out: list[tuple[int, int, int, int]] = []
    for pick in _board_picks(league):
        if (
            pick.overall_pick_number is not None
            and pick.team_id is not None
            and pick.player_id is not None
            and (pick.player_id > 0 or pick.player_id < -1)
            and (pick.keeper or pick.reserved_for_keeper)
        ):
            out.append(
                (
                    pick.overall_pick_number,
                    pick.team_id,
                    pick.player_id,
                    max(0, pick.bid_amount or 0),
                )
            )
    return sorted(out)
