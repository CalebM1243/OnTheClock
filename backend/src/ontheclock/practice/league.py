"""The league a practice draft is held in: chosen settings, or a Sleeper league read.

Either way the result is a snake-draft :class:`~ontheclock.domain.models.DraftContext`
on Sleeper's player ids (the ids the pick models and the advice are built on), still
to be drafted: no keepers, no traded picks, and the draft id the practice draft was
given.
"""

from __future__ import annotations

import random
from typing import Annotated, Literal

from pydantic import Field, model_validator

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.mapping import build_context
from ontheclock.domain.enums import (
    DraftStatus,
    DraftType,
    LeagueKind,
    Platform,
    RosterSlot,
)
from ontheclock.domain.models import (
    DomainModel,
    DraftContext,
    DraftSettings,
    Manager,
    RosterRequirements,
    ScoringSettings,
)
from ontheclock.sessions.sheet import MAX_PER_STARTING_SLOT, MAX_STARTERS, SHEET_SLOTS

MIN_TEAMS = 4
MAX_TEAMS = 16
MAX_BENCH = 20
MIN_BUDGET = 50
MAX_BUDGET = 1000
MAX_HAND_PICKS = 600
MAX_ROUNDS = 36
"""Starters and bench together: 16 teams of this many is inside ``MAX_HAND_PICKS``."""
PPR: dict[str, float] = {"ppr": 1.0, "half": 0.5, "std": 0.0}
LABEL: dict[str, str] = {"ppr": "ppr", "half": "half_ppr", "std": "std"}
YOU = "You"


class PracticeSettings(DomainModel):
    """What the person chooses for a practice draft."""

    teams: int = Field(default=12, ge=MIN_TEAMS, le=MAX_TEAMS)
    lineup: Literal["1qb", "sf", "2qb"] = "1qb"
    scoring: Literal["ppr", "half", "std"] = "ppr"
    bench: int = Field(default=6, ge=0, le=MAX_BENCH)
    flex: int = Field(default=1, ge=0, le=3)
    kicker: bool = True
    te_premium: float = Field(default=0.0, ge=0.0, le=2.0)
    pass_td: Literal[4, 6] = 4
    """Points for a passing touchdown."""
    slots: dict[RosterSlot, Annotated[int, Field(ge=0, le=MAX_BENCH)]] | None = Field(
        default=None, max_length=len(SHEET_SLOTS)
    )
    """The league's own lineup and bench, slot by slot, as the site's "Your league" names
    them. ``None``: the usual one built from ``lineup``, ``flex``, ``kicker`` and ``bench``.
    With ``slots`` those four say nothing (only the offensive slots, flexes, K, DEF and
    the bench may be set)."""
    slot: int | None = Field(default=None, ge=1, le=MAX_TEAMS)
    """The person's place in the first round; ``None``: drawn at random."""
    sleeper_league: str | None = Field(default=None, pattern=r"^\d{1,25}$")
    """A Sleeper league to practice with: its settings and leaguemates replace the
    ones above, and their past drafts make the computer seats draft like them."""
    team: str | None = Field(default=None, max_length=40)
    """With ``sleeper_league``: which team is the person's (a roster id from the
    league's team list)."""
    espn_league: str | None = Field(default=None, pattern=r"^\d{1,12}$")
    """An ESPN league the person's extension sent from a league page (see
    :mod:`ontheclock.practice.espn`): its settings and teams replace the ones above."""
    draft_type: Literal["snake", "auction"] = "snake"
    """Without ``sleeper_league`` (a league's own draft says which)."""
    budget: int = Field(default=200, ge=MIN_BUDGET, le=MAX_BUDGET)
    """In an auction: every team's money."""
    mode: Literal["practice", "byHand"] = "practice"
    """``byHand``: no computer seats; the person enters every team's pick (the backup
    for a draft room the page can't read). Snake drafts only."""
    picks: list[Annotated[str, Field(min_length=1, max_length=40)]] = Field(
        default_factory=list, max_length=MAX_HAND_PICKS
    )
    """With ``byHand``: players already picked, in order (the page's own copy, to start
    again after the server lost the draft)."""

    @model_validator(mode="after")
    def _slots_fit(self) -> PracticeSettings:
        if self.slots is None:
            return self
        if any(slot not in SHEET_SLOTS for slot in self.slots):
            raise ValueError("only offensive, flex, K, DEF and bench slots can be set")
        starting = {s: n for s, n in self.slots.items() if s is not RosterSlot.BENCH}
        if not 1 <= sum(starting.values()) <= MAX_STARTERS:
            raise ValueError(f"1 to {MAX_STARTERS} starting slots")
        if any(n > MAX_PER_STARTING_SLOT for n in starting.values()):
            raise ValueError(f"at most {MAX_PER_STARTING_SLOT} of one starting slot")
        if sum(self.slots.values()) > MAX_ROUNDS:
            raise ValueError(f"at most {MAX_ROUNDS} starting and bench slots together")
        return self

    @model_validator(mode="after")
    def _slot_fits(self) -> PracticeSettings:
        if self.sleeper_league is not None and self.espn_league is not None:
            raise ValueError("one league at a time")
        league = self.sleeper_league is not None or self.espn_league is not None
        if self.mode != "byHand" and self.picks:
            raise ValueError("picks go with byHand")
        if self.mode == "byHand" and self.draft_type != "snake":
            raise ValueError("only snake drafts can be entered by hand")
        if self.slot is not None and self.slot > self.teams and not league:
            raise ValueError("slot is past the last team")
        return self


def manager_id(slot: int) -> str:
    return f"m{slot}"


def roster_for(settings: PracticeSettings) -> RosterRequirements:
    if settings.slots is not None:
        return RosterRequirements(slots={slot: n for slot, n in settings.slots.items() if n})
    slots = {
        RosterSlot.QB: 2 if settings.lineup == "2qb" else 1,
        RosterSlot.RB: 2,
        RosterSlot.WR: 2,
        RosterSlot.TE: 1,
        RosterSlot.FLEX: settings.flex,
        RosterSlot.DEF: 1,
        RosterSlot.BENCH: settings.bench,
    }
    if settings.lineup == "sf":
        slots[RosterSlot.SUPER_FLEX] = 1
    if settings.kicker:
        slots[RosterSlot.K] = 1
    return RosterRequirements(slots={slot: n for slot, n in slots.items() if n})


def context_for(
    settings: PracticeSettings, *, draft_id: str, season: str, slot: int
) -> DraftContext:
    """The league ``settings`` describe, with the person in board column ``slot``."""
    roster = roster_for(settings)
    two_qbs = roster.slots.get(RosterSlot.QB, 0) >= 2 or RosterSlot.SUPER_FLEX in roster.slots
    label = "2qb" if two_qbs else LABEL[settings.scoring]
    scoring = ScoringSettings(
        points_per_reception=PPR[settings.scoring],
        passing_td_points=float(settings.pass_td),
        te_reception_bonus=settings.te_premium,
        platform_label=label,
    )
    teams = settings.teams
    auction = DraftType.AUCTION
    return DraftContext(
        platform=Platform.SLEEPER,
        draft_id=draft_id,
        league_id=None,
        league_name="Practice draft",
        season=season,
        league_kind=LeagueKind.REDRAFT,
        status=DraftStatus.DRAFTING,
        settings=DraftSettings(
            draft_type=auction if settings.draft_type == "auction" else DraftType.SNAKE,
            teams=teams,
            rounds=roster.size,
            auction_budget=settings.budget if settings.draft_type == "auction" else None,
        ),
        managers=tuple(
            Manager(
                platform_id=manager_id(s),
                draft_slot=s,
                display_name=YOU if s == slot else f"Team {s}",
            )
            for s in range(1, teams + 1)
        ),
        slot_to_manager_id={s: manager_id(s) for s in range(1, teams + 1)},
        roster=roster,
        scoring=scoring,
    )


class LeagueNotUsableError(Exception):
    """The Sleeper league can't be practiced with; the message says why."""


ORDER_NOT_SET = "this league's draft order isn't set yet: use Settings and your draft spot"


async def read_sleeper_league(
    client: SleeperClient,
    league_id: str,
    *,
    draft_id: str,
    season: str,
    rng: random.Random,
    need_order: bool = False,
) -> DraftContext:
    """A Sleeper league's draft settings and leaguemates, as a draft still to be held.

    The settings come from the league's latest draft (every league has one, last
    season's or the coming one). The board order is the one that draft had; a league
    whose order isn't set yet gets a random one (in an auction: the order teams put
    players up in). Raises :class:`LeagueNotUsableError` for a league that is not a
    redraft snake, linear or auction, and the client's own errors when
    Sleeper can't be read. ``need_order``: a league whose order isn't set is refused, not
    given a random one (a draft entered by hand needs the real order)."""
    league = await client.get_league(league_id)
    drafts = await client.get_league_drafts(league_id)
    if not drafts:
        raise LeagueNotUsableError("this league has no draft to read its settings from")
    draft = max(drafts, key=lambda d: (d.start_time or 0, d.season))
    # A linear draft keeps the same order every round; the draft order knows that.
    if draft.type not in ("snake", "linear", "auction"):
        raise LeagueNotUsableError("only snake drafts and auctions can be practiced")
    users = await client.get_league_users(league_id)
    rosters = await client.get_league_rosters(league_id)
    try:
        read = build_context(draft, league=league, users=users, rosters=rosters)
    except (ValueError, KeyError, UnexpectedPayloadError) as exc:
        raise LeagueNotUsableError("this league's settings can't be read") from exc
    if read.league_kind is LeagueKind.DYNASTY:
        raise LeagueNotUsableError("dynasty leagues can't be practiced yet")
    managers = [m for m in read.managers if m.platform_id]
    if len(managers) < MIN_TEAMS or len(managers) != read.settings.teams:
        raise LeagueNotUsableError("this league's teams can't be read")
    slot_map = dict(read.slot_to_manager_id)
    if sorted(slot_map) != list(range(1, len(managers) + 1)) or len(set(slot_map.values())) != len(
        managers
    ):
        if need_order:
            raise LeagueNotUsableError(ORDER_NOT_SET)
        order = [m.platform_id for m in managers]
        rng.shuffle(order)
        slot_map = {slot: pid for slot, pid in enumerate(order, start=1)}
    slot_of = {pid: slot for slot, pid in slot_map.items()}
    return read.model_copy(
        update={
            "draft_id": draft_id,
            "season": season,
            "status": DraftStatus.DRAFTING,
            "league_kind": LeagueKind.REDRAFT,
            "keepers": (),
            "traded_picks": (),
            "start_time": None,
            "slot_to_manager_id": slot_map,
            "managers": tuple(
                m.model_copy(update={"draft_slot": slot_of[m.platform_id]}) for m in managers
            ),
        }
    )
