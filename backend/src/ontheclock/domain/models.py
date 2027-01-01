"""The shared draft data model every platform adapter produces.

Two objects matter to everything downstream:

* :class:`DraftContext`, loaded once when a draft is attached (and refreshed when the
  platform reports a change): draft type, teams, rounds, managers, who owns which pick
  after trades, roster requirements, scoring, keepers.
* :class:`DraftPick`, one per pick, streamed live.

Pick prediction, research and the UI depend only on these, never on a platform's raw
API. Models are immutable and serialize to camelCase JSON so the TypeScript extension
and dashboard can share the same shape (see ``docs/ARCHITECTURE.md``).
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping
from datetime import datetime
from functools import cached_property
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from ontheclock.domain.draft_order import PickPosition, pick_no_for, position_of_pick
from ontheclock.domain.enums import (
    DraftStatus,
    DraftType,
    DynastyDraftKind,
    LeagueKind,
    Platform,
    PlayerPool,
    Position,
    RosterSlot,
)

__all__ = [
    "DraftContext",
    "DraftPick",
    "DraftSettings",
    "Keeper",
    "Manager",
    "PickPosition",
    "PlayerRef",
    "RosterRequirements",
    "ScoringSettings",
    "SeasonSettings",
    "TradedPick",
]


class DomainModel(BaseModel):
    """Immutable, camelCase-on-the-wire base for every domain object."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        alias_generator=to_camel,
        validate_by_name=True,
        validate_by_alias=True,
        serialize_by_alias=True,
    )


class ExtensionModel(DomainModel):
    """A request body the browser extension sends. The extension and the server are
    updated apart (the extension needs a rebuild and reload), so a newer extension can
    send fields this server doesn't know yet: they are ignored, not refused with a 422
    that would leave the page empty. Missing or wrong fields are still refused."""

    model_config = ConfigDict(extra="ignore")


# --------------------------------------------------------------------------- people

MAX_DIVISION_ID = 63
"""Far above any platform's division numbers (Sleeper counts from 1, ESPN from 0)."""


class Manager(DomainModel):
    """A team in the draft.

    ``platform_id`` is the stable key for the team *within this draft*: the Sleeper
    ``roster_id`` (or the draft slot for a mock draft with no rosters), or the ESPN team
    id. ``user_id`` is the person's platform account id, used to match the same manager
    across seasons and leagues; it can be missing (empty team, mock CPU drafter).
    """

    platform_id: str
    user_id: str | None = None
    display_name: str | None = None
    team_name: str | None = None
    draft_slot: int | None = Field(default=None, ge=1)
    """The draft-board column this team was given, if the order is set."""
    has_account: bool | None = None
    """Whether a person's account holds this seat, where the platform says: on Sleeper
    an empty team in a league and a CPU seat in a mock have none; on ESPN only a mock
    lobby room says, where a team nobody joined is the computer's. ``None`` when the
    platform doesn't say (an ESPN league). The pick prediction starts a seat without
    one much nearer to "on autopick"."""
    division: int | None = Field(default=None, ge=0, le=MAX_DIVISION_ID)
    """The league division the team plays in, where the league has two or more (the
    platform's own number); ``None`` otherwise. Division winners take the top playoff
    seeds."""

    @property
    def name(self) -> str:
        return self.team_name or self.display_name or f"Team {self.platform_id}"


class PlayerRef(DomainModel):
    """Just enough about a player to identify them in a pick."""

    platform_id: str
    """The platform's player id (Sleeper ``player_id``; for DEF this is the team code)."""
    player_key: str
    """Our cross-platform id. Currently ``sleeper:<sleeper_player_id>``."""
    name: str
    position: Position | None
    """``None`` if the platform reported a position we don't recognize."""
    nfl_team: str | None
    """Normalized abbreviation (``LAR``), or ``None`` for free agents."""


# ---------------------------------------------------------------------------- picks


class DraftPick(DomainModel):
    """One pick, in the format every adapter emits.

    For auctions ``pick_no`` is the order players were won, and ``round`` /
    ``round_pick`` / ``draft_slot`` are whatever the platform reports (they carry no
    meaning for pick order).
    """

    platform: Platform
    draft_id: str
    pick_no: int = Field(ge=1)
    round: int = Field(ge=1)
    round_pick: int = Field(ge=1)
    draft_slot: int = Field(ge=1)
    manager: Manager
    """The team that now owns the player (after any traded picks)."""
    player: PlayerRef
    is_keeper: bool = False
    auction_amount: int | None = Field(default=None, ge=0)
    picked_by_user_id: str | None = None
    """Account that actually made the selection, if known. Differs from the owner on
    commissioner picks; empty on Sleeper for some offline and auto picks."""
    account_recorded: bool | None = None
    """Whether the platform recorded an account for the selection, where it says:
    Sleeper names one on most picks and none on some autopicks. ``None`` when the
    platform doesn't say, and on picks no platform made (simulated drafts). The pick
    prediction reads it as a sign of autopick, with odds fitted on past drafts."""
    observed_at: datetime
    """When *our* adapter first saw the pick."""
    picked_at: datetime | None = None
    """When the platform says the pick was made, if it says. Platforms don't timestamp
    every pick: Sleeper gives the time of the latest one only, so this is set on the
    pick that was the latest when the adapter read it (see the Sleeper source)."""


# ------------------------------------------------------------------------- settings


MAX_TEAMS = 64
MAX_ROUNDS = 100
"""Far above any real league. They bound every loop over the board, whatever a platform
(or, for ESPN, a user's browser extension) sends."""


class DraftSettings(DomainModel):
    draft_type: DraftType
    teams: int = Field(ge=1, le=MAX_TEAMS)
    rounds: int = Field(ge=1, le=MAX_ROUNDS)
    pick_timer_seconds: int | None = Field(default=None, ge=0)
    """``None`` or ``0`` means no timer (offline/slow drafts)."""
    reversal_round: int = Field(default=0, ge=0)
    """Snake only. ``0`` = none; ``3`` = third-round reversal."""
    auction_budget: int | None = Field(default=None, ge=0)
    nomination_timer_seconds: int | None = Field(default=None, ge=0)
    player_pool: PlayerPool = PlayerPool.ALL
    """Which players the room offers (Sleeper's draft setting ``player_type``)."""

    @model_validator(mode="after")
    def _auction_needs_budget(self) -> DraftSettings:
        if self.draft_type is DraftType.AUCTION and self.auction_budget is None:
            raise ValueError("auction drafts must specify auction_budget")
        return self

    @property
    def total_picks(self) -> int:
        return self.teams * self.rounds


class RosterRequirements(DomainModel):
    """How many of each slot a team must fill, e.g. ``{QB: 1, RB: 2, ..., BN: 6}``."""

    slots: dict[RosterSlot, int]
    reserve_slots: int = Field(default=0, ge=0)
    """IR/taxi slots: not filled in the draft, informational only."""
    position_limits: dict[Position, int] = Field(default_factory=dict)
    """The most players of a position one team may hold, where the platform's draft
    room refuses a pick past it. Empty when the league sets none, or sets them but does
    not enforce them during the draft. A position without an entry has no limit."""

    @model_validator(mode="after")
    def _check_limits(self) -> Self:
        for position, limit in self.position_limits.items():
            if limit < 1:
                raise ValueError(f"position limit for {position} must be at least 1")
        return self

    @classmethod
    def from_slot_list(
        cls,
        slots: list[RosterSlot],
        reserve_slots: int = 0,
        position_limits: Mapping[Position, int] | None = None,
    ) -> RosterRequirements:
        return cls(
            slots=dict(Counter(slots)),
            reserve_slots=reserve_slots,
            position_limits=dict(position_limits or {}),
        )

    @property
    def starters(self) -> int:
        return sum(n for slot, n in self.slots.items() if slot.is_starter)

    @property
    def size(self) -> int:
        return sum(self.slots.values())

    @property
    def is_superflex(self) -> bool:
        return self.slots.get(RosterSlot.SUPER_FLEX, 0) > 0 or self.slots.get(RosterSlot.QB, 0) > 1

    def count(self, slot: RosterSlot) -> int:
        return self.slots.get(slot, 0)

    def for_rounds(self, rounds: int) -> RosterRequirements:
        """These slots for a draft of ``rounds`` rounds: when the draft has more rounds
        than the slots listed, the rest are bench spots. A Sleeper mock draft lists its
        starting slots and no bench at all; read as it stands, the team has nowhere to
        put its last picks and every one of them looks like a spare."""
        extra = rounds - self.size
        if extra <= 0:
            return self
        slots = dict(self.slots)
        slots[RosterSlot.BENCH] = slots.get(RosterSlot.BENCH, 0) + extra
        return self.model_copy(update={"slots": slots})


class ScoringSettings(DomainModel):
    """League scoring. ``raw`` keeps every platform key; the named fields are the ones
    that move player value the most and that every platform can provide."""

    raw: dict[str, float] = Field(default_factory=dict)
    points_per_reception: float = 0.0
    passing_td_points: float = 4.0
    te_reception_bonus: float = 0.0
    """Extra points per TE reception on top of PPR ("TE premium")."""
    platform_label: str | None = None
    """The platform's own name for the draft's format, if it has one (Sleeper:
    ``ppr``, ``2qb``, ``dynasty_2qb``, ``idp``...). It names the ranking list the draft
    room shows, which is what autopick and many managers follow."""


MAX_SEASON_WEEKS = 18
"""NFL weeks in a season: no fantasy season, playoffs included, runs past them."""
MAX_PLAYOFF_TEAMS = 16
"""Far above any real playoff field."""
MAX_ROUND_WEEKS = 4


class SeasonSettings(DomainModel):
    """How the league's season runs after the draft, as the platform states it."""

    regular_weeks: int = Field(ge=1, le=MAX_SEASON_WEEKS)
    """Weeks of regular-season games (head to head)."""
    playoff_teams: int = Field(ge=2, le=MAX_PLAYOFF_TEAMS)
    round_weeks: tuple[int, ...] = ()
    """Weeks each playoff round lasts, first round first (a two-week round adds up both
    weeks). Empty: one week each."""
    reseed: bool = False
    """After each playoff round the best seed left plays the worst (else a fixed
    bracket)."""
    median_game: bool = False
    """Every regular week each team also plays the league's median score: one more win
    or loss a week."""

    @property
    def rounds(self) -> int:
        """Playoff rounds, the final included (the top seeds rest while the bracket is
        short of teams)."""
        return math.ceil(math.log2(self.playoff_teams))

    @property
    def weeks(self) -> int:
        """The whole season, playoffs included."""
        return self.regular_weeks + (sum(self.round_weeks) if self.round_weeks else self.rounds)

    @model_validator(mode="after")
    def _check_rounds(self) -> Self:
        if self.round_weeks and len(self.round_weeks) != self.rounds:
            raise ValueError(f"{self.playoff_teams} playoff teams play {self.rounds} rounds")
        if any(not 1 <= weeks <= MAX_ROUND_WEEKS for weeks in self.round_weeks):
            raise ValueError(f"a playoff round lasts 1 to {MAX_ROUND_WEEKS} weeks")
        if self.weeks > MAX_SEASON_WEEKS:
            raise ValueError(f"the season runs past NFL week {MAX_SEASON_WEEKS}")
        return self


# ------------------------------------------------------------------------- ownership


class TradedPick(DomainModel):
    """A pick that now belongs to a different team than its draft slot's original team."""

    round: int = Field(ge=1)
    original_manager_id: str
    """The ``Manager.platform_id`` whose slot the pick sits in."""
    owner_manager_id: str
    """The ``Manager.platform_id`` that owns it now."""


class Keeper(DomainModel):
    """A player a team kept before the draft (removed from the available pool)."""

    manager_id: str
    player_platform_id: str
    round: int | None = Field(default=None, ge=1)
    """Round the keeper costs, if the platform tells us."""


# -------------------------------------------------------------------------- context


def dynasty_draft_kind(
    league_kind: LeagueKind,
    platform_label: str | None,
    player_pool: PlayerPool,
    rounds: int,
    starters: int,
) -> DynastyDraftKind | None:
    """:attr:`DraftContext.dynasty_kind` from its parts, for a league read before there
    is a draft context."""
    dynasty = league_kind is LeagueKind.DYNASTY or (platform_label or "").lower().startswith(
        "dynasty"
    )
    if player_pool is PlayerPool.ROOKIES:
        return DynastyDraftKind.ROOKIE
    if not dynasty:
        return None
    if rounds < starters and league_kind is LeagueKind.DYNASTY:
        return DynastyDraftKind.ROOKIE
    return DynastyDraftKind.STARTUP


class DraftContext(DomainModel):
    """Everything about a draft that isn't a pick."""

    platform: Platform
    draft_id: str
    league_id: str | None
    """``None`` for mock drafts."""
    league_name: str | None = None
    season: str
    league_kind: LeagueKind
    best_ball: bool = False
    """A best ball league (no weekly lineups). Sleeper says; ``False`` elsewhere."""
    status: DraftStatus
    settings: DraftSettings
    managers: tuple[Manager, ...]
    slot_to_manager_id: dict[int, str] = Field(default_factory=dict)
    """Board column -> original ``Manager.platform_id``. Empty until the order is set
    (Sleeper randomizes it shortly before the draft). An auction has columns too, which
    carry no pick order (see :attr:`has_pick_order`) but say which team is which."""
    traded_picks: tuple[TradedPick, ...] = ()
    roster: RosterRequirements
    position_limits: dict[Position, int] = Field(
        default_factory=dict,
        exclude_if=lambda limits: not limits,
        json_schema_extra={"x-omitted": True},
    )
    """The most players of a position one team may have, where the league says (ESPN).
    Information only, shown beside a player: not :attr:`RosterRequirements.position_limits`,
    which is a hard rule, and whether ESPN's draft room refuses such a pick is unverified."""
    scoring: ScoringSettings
    keepers: tuple[Keeper, ...] = ()
    start_time: datetime | None = None
    season_settings: SeasonSettings | None = None
    """The league's regular season and playoffs. ``None`` for a mock draft, or when the
    platform doesn't say: the draft report then assumes the common format."""

    # ---------------------------------------------------------------- validation

    @model_validator(mode="after")
    def _check_references(self) -> DraftContext:
        ids = {m.platform_id for m in self.managers}
        if len(ids) != len(self.managers):
            raise ValueError("duplicate manager platform_id")
        for slot, manager_id in self.slot_to_manager_id.items():
            if not 1 <= slot <= self.settings.teams:
                raise ValueError(f"slot {slot} outside 1..{self.settings.teams}")
            if manager_id not in ids:
                raise ValueError(f"slot {slot} references unknown manager {manager_id!r}")
        for tp in self.traded_picks:
            if tp.original_manager_id not in ids or tp.owner_manager_id not in ids:
                raise ValueError(f"traded pick references unknown manager: {tp}")
        return self

    def model_copy(self, *, update: Mapping[str, Any] | None = None, deep: bool = False) -> Self:
        """Copy with changes, re-validated.

        Pydantic's ``model_copy`` copies cached lookups (the trade index) and skips
        validation, so a copy with new ``traded_picks`` would answer with the old owners.
        This version builds a fresh, validated context instead.
        """
        data = {name: getattr(self, name) for name in type(self).model_fields}
        data.update(update or {})
        copy = type(self).model_validate(data)
        # A fresh copy has no cached lookups yet, so the stock deep copy is safe on it.
        return super(DraftContext, copy).model_copy(deep=True) if deep else copy

    # ------------------------------------------------------------------- lookups

    @cached_property
    def _managers_by_id(self) -> Mapping[str, Manager]:
        return {m.platform_id: m for m in self.managers}

    @cached_property
    def _trade_index(self) -> Mapping[tuple[int, str], str]:
        return {(tp.round, tp.original_manager_id): tp.owner_manager_id for tp in self.traded_picks}

    def manager(self, platform_id: str) -> Manager:
        try:
            return self._managers_by_id[platform_id]
        except KeyError:
            raise KeyError(f"no manager {platform_id!r} in draft {self.draft_id}") from None

    @property
    def dynasty_kind(self) -> DynastyDraftKind | None:
        """Which dynasty draft this is, or ``None`` for any other draft.

        A draft is dynasty if its league is a dynasty league, or its room ranks players
        for dynasty (the platform's label names it, e.g. Sleeper's ``dynasty_ppr``: a
        startup set up as a mock or a redraft league). It is a rookie draft if the room
        offers only rookies, or if a dynasty league's board is too short to fill one
        lineup (the yearly rookie draft is a few rounds)."""
        return dynasty_draft_kind(
            self.league_kind,
            self.scoring.platform_label,
            self.settings.player_pool,
            self.settings.rounds,
            self.roster.starters,
        )

    @property
    def has_pick_order(self) -> bool:
        """True once slot order is known and the draft type has one (not auction).

        Every board column must have a team: a platform can name only some of them
        (Sleeper sends ``null`` for a column whose roster is gone), and a pick in a
        column nobody owns has no owner to put on the clock."""
        return self.settings.draft_type is not DraftType.AUCTION and self._order_complete

    @property
    def _order_complete(self) -> bool:
        # The validator keeps every key in 1..teams, so a full map has one per column.
        return len(self.slot_to_manager_id) == self.settings.teams

    def _require_order(self) -> None:
        self._require_some_order()
        if not self._order_complete:
            raise ValueError("draft order is missing a team for some board columns")

    def _require_some_order(self) -> None:
        if self.settings.draft_type is DraftType.AUCTION:
            raise ValueError("auction drafts have no pick order")
        if not self.slot_to_manager_id:
            raise ValueError("draft order has not been set yet")

    def position_of(self, pick_no: int) -> PickPosition:
        if self.settings.draft_type is DraftType.AUCTION:
            raise ValueError("auction drafts have no pick order")
        if pick_no > self.settings.total_picks:
            raise ValueError(f"pick {pick_no} is past the last pick ({self.settings.total_picks})")
        return position_of_pick(
            pick_no,
            teams=self.settings.teams,
            draft_type=self.settings.draft_type,
            reversal_round=self.settings.reversal_round,
        )

    def owner_of_pick(self, pick_no: int) -> str:
        """``Manager.platform_id`` that owns this overall pick, after traded picks.

        Answers for a column that has a team even while others have none (see
        :attr:`has_pick_order`); raises :class:`ValueError` for a column without one."""
        self._require_some_order()
        pos = self.position_of(pick_no)
        original = self.slot_to_manager_id.get(pos.slot)
        if original is None:
            raise ValueError("draft order is missing a team for this pick's column")
        return self._trade_index.get((pos.round, original), original)

    def picks_owned_by(self, manager_id: str) -> list[int]:
        """Every overall pick this manager owns, in order."""
        self._require_order()
        self.manager(manager_id)  # raises for unknown ids
        return [
            pick_no
            for pick_no in range(1, self.settings.total_picks + 1)
            if self.owner_of_pick(pick_no) == manager_id
        ]

    def next_pick_for(self, manager_id: str, after_pick_no: int = 0) -> int | None:
        """The manager's first pick strictly after ``after_pick_no``, or ``None``."""
        return next((p for p in self.picks_owned_by(manager_id) if p > after_pick_no), None)

    def pick_no_at(self, round_no: int, slot: int) -> int:
        self._require_order()
        return pick_no_for(
            round_no,
            slot,
            teams=self.settings.teams,
            draft_type=self.settings.draft_type,
            reversal_round=self.settings.reversal_round,
        )
