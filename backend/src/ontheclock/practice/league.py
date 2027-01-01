"""The league a practice draft is held in: chosen settings, or a Sleeper league read.

Either way the result is a snake-draft :class:`~ontheclock.domain.models.DraftContext`
on Sleeper's player ids (the ids the pick models and the advice are built on), still
to be drafted: no keepers, no traded picks, and the draft id the practice draft was
given.
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal

from pydantic import Field, model_validator

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.mapping import build_context, map_traded_picks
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
    Keeper,
    Manager,
    RosterRequirements,
    ScoringSettings,
    TradedPick,
)
from ontheclock.practice.kept import TypedKeeper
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


class HandSale(DomainModel):
    """One sale of an auction entered by hand."""

    player: str = Field(min_length=1, max_length=40)
    """The Sleeper player id, or ``unlisted``."""
    slot: int = Field(ge=1, le=32)
    """The team that won him."""
    price: int = Field(ge=1, le=100_000)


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
    """The person's place in the first round; ``None``: drawn at random, or in a league
    the league's own. With a league's snake draft, the person swaps spots with the team
    that has this one."""
    sleeper_league: str | None = Field(default=None, pattern=r"^\d{1,25}$")
    """A Sleeper league to practice with: its settings and leaguemates replace the
    ones above, and their past drafts make the computer seats draft like them."""
    team: str | None = Field(default=None, max_length=40)
    """With ``sleeper_league``: which team is the person's (a roster id from the
    league's team list)."""
    without_kept: bool = False
    """With a league: leave its kept players in the draft."""
    kept: list[TypedKeeper] = Field(default_factory=list, max_length=120)
    """With a league's snake draft: kept players typed in, over the league's own."""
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
    start_round: Literal[1, 4, 7, 10] = 1
    """The first round the person picks in; the rounds before it are picked for them.
    Snake and linear drafts against computer teams only."""
    early: Literal["advice", "plan"] = "advice"
    """With ``start_round``: who picks for the person before it, the advice or "My plan"
    (the advice in a round the plan has nobody left for)."""
    sales: list[HandSale] = Field(default_factory=list, max_length=MAX_HAND_PICKS)
    """By hand, an auction: the sales to start again from."""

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
        if self.mode != "byHand" and self.sales:
            raise ValueError("sales go with byHand")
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
    """The Sleeper league can't be practiced with; the message says why. ``code`` names the
    reason for a page that acts on it, so the words can change (#1618)."""

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code


DYNASTY_CODE = "dynasty"


KEEPERS_LEFT_OUT = "This league has keepers: they are not used here, so kept players can be picked."
TRADES_LEFT_OUT = (
    "This league has traded picks: they are not used here, so every team has its own picks."
)


def last_season_note(read: date) -> str:
    """Said wherever a league's last-season copy is used."""
    return (
        f"Your league as it was on {read:%B} {read.day}. Open it on ESPN after it is renewed "
        "to bring it up to date."
    )


Order = Literal["set", "last", "chosen", "random"]


@dataclass
class LeftOut:
    """What a league has that practice does not use, and what was changed for this
    practice, noted while the league is read."""

    keepers: bool = False
    keeper_league: bool = False
    """The league is a keeper league, whether or not it lists anyone yet."""
    unread_keepers: int = 0
    """Kept players on the league's board that we couldn't match to a player."""
    traded_picks: bool = False
    swapped_with: str | None = None
    """The team the person swapped first-round spots with."""
    last_season: date | None = None
    """The day ESPN was read for last season's copy of the league, when that is used."""
    order: Order = "random"
    """Where the first-round order came from: the league's own, last season's draft, the
    spot the person chose (the others at random), or at random."""
    pick_seconds: int | None = None
    """The league's own time for a pick, as the site has it (0: no limit)."""

    def notes(self, *, auction: bool) -> tuple[str, ...]:
        """The sentences to show; an auction has no picks to trade."""
        return (
            *((last_season_note(self.last_season),) if self.last_season else ()),
            *((KEEPERS_LEFT_OUT,) if self.keepers else ()),
            *((TRADES_LEFT_OUT,) if self.traded_picks and not auction else ()),
            *(
                (f"You swapped spots with {self.swapped_with} for this practice.",)
                if self.swapped_with and not auction
                else ()
            ),
        )


def swap_spot(context: DraftContext, me: str, slot: int) -> tuple[DraftContext, str | None]:
    """``context`` with team ``me`` in first-round spot ``slot``, and the team that had
    that spot moved to ``me``'s old one (``None``: it was already ``me``'s). Every other
    team stays. Nothing about the league itself changes. Raises
    :class:`LeagueNotUsableError` for a spot the league doesn't have."""
    slot_map = dict(context.slot_to_manager_id)
    if slot not in slot_map:
        raise LeagueNotUsableError(f"this league's draft spots are 1 to {len(slot_map)}")
    other = slot_map[slot]
    if other == me:
        return context, None
    old = next(s for s, pid in slot_map.items() if pid == me)
    slot_map[slot], slot_map[old] = me, other
    slot_of = {me: slot, other: old}
    managers = tuple(
        m.model_copy(update={"draft_slot": slot_of[m.platform_id]})
        if m.platform_id in slot_of
        else m
        for m in context.managers
    )
    return context.model_copy(update={"slot_to_manager_id": slot_map, "managers": managers}), other


def order_of(
    slot_map: Mapping[int, str], ids: Sequence[str], last: Sequence[str], *, held: bool
) -> tuple[dict[int, str] | None, Order]:
    """A league's first-round order and where it is from. ``held``: the draft it is from is
    over. ``last``: the order of the season before, used while this one has none and the
    teams are the same. ``None``: there is none, so the caller draws one."""
    whole = list(range(1, len(ids) + 1))
    if sorted(slot_map) == whole and sorted(slot_map.values()) == sorted(ids):
        return dict(slot_map), "last" if held else "set"
    if sorted(last) == sorted(ids):
        return dict(enumerate(last, start=1)), "last"
    return None, "random"


ORDER_NOT_SET = (
    "This league's draft order isn't set yet. "
    'Use "Your league\'s settings" and choose your draft spot.'
)


async def _keepers(
    client: SleeperClient, draft_id: str, listed: tuple[Keeper, ...]
) -> tuple[Keeper, ...]:
    """The kept players Sleeper has for a draft still to be held: each team's list, with
    the round from the pick the draft's board already holds for him (and any the board
    holds that no list names)."""
    held = {
        pick.player_id: (str(pick.roster_id), pick.round)
        for pick in await client.get_draft_picks(draft_id)
        if pick.is_keeper and pick.player_id and pick.roster_id is not None
    }
    out: dict[str, Keeper] = {k.player_platform_id: k for k in listed}
    for player_id, (team, round_no) in held.items():
        out[player_id] = Keeper(manager_id=team, player_platform_id=player_id, round=round_no)
    return tuple(out.values())


async def read_sleeper_league(
    client: SleeperClient,
    league_id: str,
    *,
    draft_id: str,
    season: str,
    rng: random.Random,
    need_order: bool = False,
    left_out: LeftOut | None = None,
    carry: bool = False,
    last_order: Sequence[str] = (),
) -> DraftContext:
    """A Sleeper league's draft settings and leaguemates, as a draft still to be held.

    The settings come from the league's latest draft (every league has one, last
    season's or the coming one). The board order is the one that draft had; a league
    whose order isn't set yet gets a random one (in an auction: the order teams put
    players up in). Raises :class:`LeagueNotUsableError` for a league that is not a
    redraft snake or auction, and the client's own errors when
    Sleeper can't be read. ``need_order``: a league whose order isn't set is refused, not
    given a random one (a draft entered by hand needs the real order). ``carry``: a snake
    draft still to be held keeps the league's kept players and traded picks. ``left_out``
    is told which of the two the league has and are not used. ``last_order``: as in
    :func:`order_of`."""
    league = await client.get_league(league_id)
    drafts = await client.get_league_drafts(league_id)
    if not drafts:
        raise LeagueNotUsableError(
            "This league has no draft yet, so we can't read its settings. "
            'Use "Your league\'s settings".'
        )
    draft = max(drafts, key=lambda d: (d.start_time or 0, d.season))
    # A linear draft keeps the same order every round; the draft order knows that.
    if draft.type not in ("snake", "linear", "auction"):
        raise LeagueNotUsableError("You can practice snake drafts and auctions only.")
    users = await client.get_league_users(league_id)
    rosters = await client.get_league_rosters(league_id)
    try:
        read = build_context(draft, league=league, users=users, rosters=rosters)
    except (ValueError, KeyError, UnexpectedPayloadError) as exc:
        raise LeagueNotUsableError(
            "We couldn't read this league's settings. Try again in a minute."
        ) from exc
    if read.league_kind is LeagueKind.DYNASTY:
        raise LeagueNotUsableError("You can't practice a dynasty draft yet.", DYNASTY_CODE)
    # A finished draft's keepers and trades were for that draft, not the one to come.
    ahead = draft.status != "complete"
    carry = carry and ahead and draft.type != "auction"
    trades: tuple[TradedPick, ...] = ()
    if ahead and (left_out is not None or carry):
        ids = {m.platform_id for m in read.managers}
        sent = await client.get_traded_picks(draft.draft_id)
        trades = map_traded_picks(draft, sent, ids)
    keepers = await _keepers(client, draft.draft_id, read.keepers) if carry else ()
    if left_out is not None:
        left_out.pick_seconds = read.settings.pick_timer_seconds
        left_out.keeper_league = read.league_kind is LeagueKind.KEEPER or bool(read.keepers)
        left_out.keepers = not carry and (
            read.league_kind is LeagueKind.KEEPER or bool(read.keepers)
        )
        left_out.traded_picks = bool(trades) and not carry
    managers = [m for m in read.managers if m.platform_id]
    if len(managers) < MIN_TEAMS or len(managers) != read.settings.teams:
        raise LeagueNotUsableError("this league's teams can't be read")
    order = [m.platform_id for m in managers]
    slot_map, where = order_of(read.slot_to_manager_id, order, last_order, held=not ahead)
    if left_out is not None:
        left_out.order = where
    if slot_map is None:
        if need_order and draft.type != "auction":  # nobody's turn matters by hand
            raise LeagueNotUsableError(ORDER_NOT_SET)
        rng.shuffle(order)
        slot_map = dict(enumerate(order, start=1))
    slot_of = {pid: slot for slot, pid in slot_map.items()}
    return read.model_copy(
        update={
            "draft_id": draft_id,
            "season": season,
            "status": DraftStatus.DRAFTING,
            # Nobody is timed here: the league's own clock would run out with nothing behind it.
            "settings": read.settings.model_copy(update={"pick_timer_seconds": None}),
            # A guillotine league has no playoffs: its report must not show any odds.
            "league_kind": LeagueKind.GUILLOTINE
            if read.league_kind is LeagueKind.GUILLOTINE
            else LeagueKind.REDRAFT,
            "keepers": keepers,
            "traded_picks": trades if carry else (),
            "start_time": None,
            "slot_to_manager_id": slot_map,
            "managers": tuple(
                m.model_copy(update={"draft_slot": slot_of[m.platform_id]}) for m in managers
            ),
        }
    )
