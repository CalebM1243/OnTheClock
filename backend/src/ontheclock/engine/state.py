"""Live state of one draft, built from the adapters' domain events.

:class:`DraftEngine` is the single place that answers "where is this draft right now":

* every pick made so far (with commissioner undos applied),
* each team's roster, its open lineup slots and, in auctions, its budget,
* who is on the clock and the order of every remaining pick (after traded picks and
  keeper-occupied picks),
* how many picks happen before each manager's next turn,
* which players are still available.

It is a plain synchronous object: adapters feed it events with :meth:`DraftEngine.apply`,
and it never does I/O, so it can't hang. :meth:`DraftEngine.snapshot` gives an
immutable, camelCase-serializable view for clients and for prediction.

Supported draft types: snake (including a reversal round such as 3RR), linear, auction
and keeper drafts. Pick order always comes from :class:`DraftContext`, which already
applies traded picks.
"""

from __future__ import annotations

import copy
import logging
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import assert_never

from pydantic import Field

from ontheclock.domain.enums import DraftStatus, DraftType, Position, RosterSlot
from ontheclock.domain.events import (
    AuctionBlockChanged,
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from ontheclock.domain.models import DomainModel, DraftContext, DraftPick, Keeper, PlayerRef
from ontheclock.engine.lineup import fill_lineup

log = logging.getLogger(__name__)

MIN_AUCTION_BID = 1

_STATUS_RANK = {
    DraftStatus.PRE_DRAFT: 0,
    DraftStatus.DRAFTING: 1,
    DraftStatus.PAUSED: 1,
    DraftStatus.COMPLETE: 2,
}


# ------------------------------------------------------------------ snapshot models


class RosterEntry(DomainModel):
    """One player on a team: a live pick, or a keeper placed before the draft."""

    player: PlayerRef
    pick_no: int | None = None
    """``None`` for a keeper that has no pick on the board."""
    is_keeper: bool = False
    auction_amount: int | None = None


class TeamState(DomainModel):
    manager_id: str
    entries: tuple[RosterEntry, ...]
    position_counts: dict[Position, int]
    open_slots: dict[RosterSlot, int]
    """Lineup and bench slots still unfilled (see :mod:`ontheclock.engine.lineup`)."""
    open_starters: int
    roster_spots_left: int
    """Total roster spots (starters + bench) still unfilled."""
    budget_spent: int | None = None
    budget_left: int | None = None
    max_bid: int | None = None
    """Auction only: the most this team can bid and still fill every spot at $1."""


class UpcomingPick(DomainModel):
    pick_no: int = Field(ge=1)
    round: int = Field(ge=1)
    round_pick: int = Field(ge=1)
    slot: int = Field(ge=1)
    manager_id: str
    """The team that owns the pick now, after trades."""
    original_manager_id: str
    """The team whose board column the pick sits in."""

    @property
    def is_traded(self) -> bool:
        return self.manager_id != self.original_manager_id


class ManagerTurn(DomainModel):
    manager_id: str
    next_pick_no: int | None
    """``None`` if the manager has no picks left (or the draft has no pick order)."""
    picks_before: int | None
    """Picks other teams make before this manager's next pick (0 = on the clock)."""


class DraftSnapshot(DomainModel):
    """Immutable view of a draft at one moment."""

    version: int
    """Increases every time the engine's state changes."""
    context: DraftContext
    status: DraftStatus
    stale: bool
    """True while the source reports it can't reach the platform."""
    picks: tuple[DraftPick, ...]
    teams: tuple[TeamState, ...]
    on_the_clock: UpcomingPick | None
    turns: tuple[ManagerTurn, ...]
    picks_made: int
    picks_left: int | None
    """``None`` for auctions, which have no fixed number of turns left."""
    anomalies: tuple[str, ...] = ()
    """Things the source sent that don't add up (e.g. one player drafted twice). An audit
    log: entries stay after a later undo resolves them."""


# ----------------------------------------------------------------------- engine


@dataclass(frozen=True, slots=True)
class PicksUntil:
    """The picks between now and a manager's next turn."""

    next_pick_no: int | None
    """The manager's next pick, or ``None`` if they have no picks left."""
    picks: tuple[UpcomingPick, ...]
    """Picks other teams make first, in order (empty if the manager is on the clock)."""


class DraftEngine:
    """Applies draft events and answers questions about the current state."""

    MAX_ANOMALIES = 100

    def __init__(
        self,
        context: DraftContext,
        *,
        player_pool: Iterable[PlayerRef] = (),
    ) -> None:
        """``player_pool`` is the draftable universe (e.g. every player with an ADP), in
        the order :meth:`available_players` should return them."""
        self._pool: dict[str, PlayerRef] = {}
        self._pool_by_platform_id: dict[str, PlayerRef] = {}
        for player in player_pool:
            self._pool.setdefault(player.player_key, player)
            self._pool_by_platform_id.setdefault(player.platform_id, player)
        self._picks: dict[int, DraftPick] = {}
        self._anomalies: list[str] = []
        self._stale = False
        self._version = 0
        self._context = context
        self._status = context.status
        self._reserved: dict[int, Keeper] = {}
        self._pre_draft_keepers: tuple[Keeper, ...] = ()
        self._set_context(context)

    # ------------------------------------------------------------------ events

    def apply(self, event: DraftEvent) -> bool:
        """Apply one event. Returns True if the state changed."""
        match event:
            case ContextLoaded(context=context):
                if context.draft_id != self._context.draft_id:
                    raise ValueError(
                        f"context for draft {context.draft_id} sent to engine for "
                        f"{self._context.draft_id}"
                    )
                status = self._status_from_context(context.status)
                if context == self._context and status is self._status:
                    return False
                self._set_context(context)
                self._status = status
            case PickMade(pick=pick):
                if not self._add_pick(pick):
                    return False
            case PicksInvalidated(from_pick_no=from_pick_no):
                dropped = [n for n in self._picks if n >= from_pick_no]
                if not dropped:
                    return False
                for n in dropped:
                    del self._picks[n]
            case StatusChanged(current=current):
                if current is self._status:
                    return False
                self._status = current
            case SourceDegraded() | SourceRecovered():
                stale = isinstance(event, SourceDegraded)
                if stale is self._stale:
                    return False
                self._stale = stale
            case AuctionBlockChanged():
                return False  # who is up for bids is not the board (the session keeps it)
            case _:  # pragma: no cover - mypy proves this is unreachable
                assert_never(event)
        self._version += 1
        return True

    def copy(self) -> DraftEngine:
        """An independent engine in the same state. Everything it holds is immutable
        (picks, keepers, the context), so only the containers are copied. Use it to read
        the state on another thread while this engine keeps applying events."""
        twin = copy.copy(self)
        twin._picks = dict(self._picks)
        twin._anomalies = list(self._anomalies)
        twin._reserved = dict(self._reserved)
        return twin

    def apply_all(self, events: Iterable[DraftEvent]) -> int:
        """Apply events in order; returns how many changed the state."""
        return sum(1 for event in events if self.apply(event))

    def _status_from_context(self, status: DraftStatus) -> DraftStatus:
        """A reloaded context may come from a fetch that raced a status change; never let
        it move the draft backwards (e.g. complete -> drafting). An explicit
        :class:`StatusChanged` event can still do that."""
        if _STATUS_RANK[status] < _STATUS_RANK[self._status]:
            log.info("ignoring stale status %s (now %s)", status, self._status)
            return self._status
        return status

    def _set_context(self, context: DraftContext) -> None:
        self._context = context
        if context.settings.draft_type is not DraftType.AUCTION:
            beyond = [n for n in self._picks if n > context.settings.total_picks]
            if beyond:
                self._note(
                    f"board shrank to {context.settings.total_picks} picks; "
                    f"dropped {len(beyond)} picks past it"
                )
                for n in beyond:
                    del self._picks[n]
        self._reserved = {}
        pre_draft: list[Keeper] = []
        for keeper in context.keepers:
            pick_no = self._keeper_pick_no(keeper, context)
            if pick_no is None or pick_no in self._reserved:
                pre_draft.append(keeper)
            else:
                self._reserved[pick_no] = keeper
        self._pre_draft_keepers = tuple(pre_draft)

    @staticmethod
    def _keeper_pick_no(keeper: Keeper, context: DraftContext) -> int | None:
        """The board pick a keeper occupies, if its round is known and the team owns a
        pick in that round. Otherwise the keeper just sits on the roster pre-draft."""
        if keeper.round is None or not context.has_pick_order:
            return None
        if keeper.round > context.settings.rounds:
            return None
        if keeper.manager_id not in {m.platform_id for m in context.managers}:
            return None
        for pick_no in context.picks_owned_by(keeper.manager_id):
            if context.position_of(pick_no).round == keeper.round:
                return pick_no
        return None

    def _add_pick(self, pick: DraftPick) -> bool:
        settings = self._context.settings
        if pick.draft_id != self._context.draft_id:
            self._note(f"pick {pick.pick_no} is for draft {pick.draft_id}; ignored")
            return False
        if settings.draft_type is not DraftType.AUCTION and pick.pick_no > settings.total_picks:
            self._note(f"pick {pick.pick_no} is past the last pick ({settings.total_picks})")
            return False
        existing = self._picks.get(pick.pick_no)
        if existing == pick:
            return False
        if existing is not None and existing.player.platform_id != pick.player.platform_id:
            self._note(
                f"pick {pick.pick_no} changed from {existing.player.name} to {pick.player.name}"
            )
        for other in self._picks.values():
            if other.pick_no != pick.pick_no and other.player.player_key == pick.player.player_key:
                self._note(
                    f"{pick.player.name} drafted twice (picks {other.pick_no} and {pick.pick_no})"
                )
                break
        if pick.manager.platform_id not in self._manager_ids:
            self._note(f"pick {pick.pick_no} is by unknown team {pick.manager.platform_id!r}")
        reserved = self._reserved.get(pick.pick_no)
        if reserved is not None and reserved.player_platform_id != pick.player.platform_id:
            self._note(
                f"pick {pick.pick_no} was expected to be keeper {reserved.player_platform_id} "
                f"but is {pick.player.name}; the keeper stays on team {reserved.manager_id}"
            )
        self._picks[pick.pick_no] = pick
        return True

    @property
    def _manager_ids(self) -> set[str]:
        return {m.platform_id for m in self._context.managers}

    def _note(self, message: str) -> None:
        log.warning("draft %s: %s", self._context.draft_id, message)
        if len(self._anomalies) < self.MAX_ANOMALIES:
            self._anomalies.append(message)

    # ----------------------------------------------------------------- queries

    @property
    def context(self) -> DraftContext:
        return self._context

    @property
    def status(self) -> DraftStatus:
        return self._status

    @property
    def version(self) -> int:
        return self._version

    @property
    def stale(self) -> bool:
        return self._stale

    @property
    def picks(self) -> list[DraftPick]:
        return [self._picks[n] for n in sorted(self._picks)]

    @property
    def has_pick_order(self) -> bool:
        return self._context.has_pick_order

    def _keeper_player(self, keeper: Keeper) -> PlayerRef:
        player = self._pool_by_platform_id.get(keeper.player_platform_id)
        if player is not None:
            return player
        return PlayerRef(
            platform_id=keeper.player_platform_id,
            player_key=f"{self._context.platform.value}:{keeper.player_platform_id}",
            name=keeper.player_platform_id,
            position=None,
            nfl_team=None,
        )

    def _picked_platform_ids(self) -> set[str]:
        return {p.player.platform_id for p in self._picks.values()}

    def _keepers_without_picks(self) -> list[Keeper]:
        """Keepers whose player is not on the board as a pick, so they sit on rosters.

        This includes a keeper whose reserved pick was filled by someone else: the
        player is still kept, we just guessed the wrong pick for it.
        """
        picked = self._picked_platform_ids()
        keepers = [*self._pre_draft_keepers, *(k for _, k in sorted(self._reserved.items()))]
        return [k for k in keepers if k.player_platform_id not in picked]

    def taken_player_keys(self) -> set[str]:
        """Every player that is no longer available: picked, or kept."""
        taken = {p.player.player_key for p in self._picks.values()}
        taken.update(self._keeper_player(k).player_key for k in self._keepers_without_picks())
        return taken

    def available_players(self) -> list[PlayerRef]:
        """Players in the pool that nobody has picked or kept, in pool order."""
        taken = self.taken_player_keys()
        return [p for key, p in self._pool.items() if key not in taken]

    def is_complete(self) -> bool:
        if self._status is DraftStatus.COMPLETE:
            return True
        if self._context.settings.draft_type is DraftType.AUCTION:
            return all(t.roster_spots_left == 0 for t in self._team_states())
        return self.has_pick_order and self.current_pick_no() is None

    def _occupied(self, pick_no: int, picked: set[str]) -> bool:
        """Made, or reserved for a keeper that hasn't shown up anywhere on the board.

        Once the keeper's player appears as a pick (at any pick number), its
        reservation is released: the platform's placement wins over our guess.
        """
        if pick_no in self._picks:
            return True
        keeper = self._reserved.get(pick_no)
        return keeper is not None and keeper.player_platform_id not in picked

    def current_pick_no(self) -> int | None:
        """The first pick on the board nobody has made yet (keeper-occupied picks count
        as made). ``None`` for auctions, before the order is set, or when the board is
        full."""
        if not self.has_pick_order:
            return None
        total = self._context.settings.total_picks
        picked = self._picked_platform_ids()
        return next((n for n in range(1, total + 1) if not self._occupied(n, picked)), None)

    def _upcoming(self, pick_no: int) -> UpcomingPick:
        ctx = self._context
        pos = ctx.position_of(pick_no)
        return UpcomingPick(
            pick_no=pick_no,
            round=pos.round,
            round_pick=pos.round_pick,
            slot=pos.slot,
            manager_id=ctx.owner_of_pick(pick_no),
            original_manager_id=ctx.slot_to_manager_id[pos.slot],
        )

    def remaining_picks(self) -> Iterator[UpcomingPick]:
        """Every pick not yet made, in order (keeper-occupied picks skipped)."""
        if not self.has_pick_order:
            return
        picked = self._picked_platform_ids()
        for n in range(1, self._context.settings.total_picks + 1):
            if not self._occupied(n, picked):
                yield self._upcoming(n)

    def on_the_clock(self) -> UpcomingPick | None:
        current = self.current_pick_no()
        return None if current is None else self._upcoming(current)

    def picks_until_next_turn(self, manager_id: str) -> PicksUntil:
        """Picks other teams make before ``manager_id`` picks again.

        If the manager has no picks left, ``next_pick_no`` is ``None`` and ``picks`` is
        every remaining pick.
        """
        self._context.manager(manager_id)  # raises KeyError for unknown managers
        before: list[UpcomingPick] = []
        for upcoming in self.remaining_picks():
            if upcoming.manager_id == manager_id:
                return PicksUntil(next_pick_no=upcoming.pick_no, picks=tuple(before))
            before.append(upcoming)
        return PicksUntil(next_pick_no=None, picks=tuple(before))

    def _turns(self) -> tuple[ManagerTurn, ...]:
        if not self.has_pick_order:
            return tuple(
                ManagerTurn(manager_id=m.platform_id, next_pick_no=None, picks_before=None)
                for m in self._context.managers
            )
        turns: dict[str, ManagerTurn] = {}
        for index, upcoming in enumerate(self.remaining_picks()):
            if upcoming.manager_id not in turns:
                turns[upcoming.manager_id] = ManagerTurn(
                    manager_id=upcoming.manager_id,
                    next_pick_no=upcoming.pick_no,
                    picks_before=index,
                )
        return tuple(
            turns.get(
                m.platform_id,
                ManagerTurn(manager_id=m.platform_id, next_pick_no=None, picks_before=None),
            )
            for m in self._context.managers
        )

    def team(self, manager_id: str) -> TeamState:
        for team in self._team_states():
            if team.manager_id == manager_id:
                return team
        raise KeyError(f"no team {manager_id!r} in draft {self._context.draft_id}")

    def _team_states(self) -> list[TeamState]:
        entries: dict[str, list[RosterEntry]] = {m.platform_id: [] for m in self._context.managers}
        for keeper in self._keepers_without_picks():
            entries.setdefault(keeper.manager_id, []).append(
                RosterEntry(player=self._keeper_player(keeper), is_keeper=True)
            )
        for pick in self.picks:
            entries.setdefault(pick.manager.platform_id, []).append(
                RosterEntry(
                    player=pick.player,
                    pick_no=pick.pick_no,
                    is_keeper=pick.is_keeper,
                    auction_amount=pick.auction_amount,
                )
            )
        return [self._team_state(manager_id, team) for manager_id, team in entries.items()]

    def _team_state(self, manager_id: str, entries: Sequence[RosterEntry]) -> TeamState:
        requirements = self._context.roster
        positions = [e.player.position for e in entries]
        fill = fill_lineup(requirements, positions)
        counts = Counter(p for p in positions if p is not None)
        spots_left = max(requirements.size - len(entries), 0)
        budget = self._context.settings.auction_budget
        spent = left = max_bid = None
        if self._context.settings.draft_type is DraftType.AUCTION and budget is not None:
            spent = sum(e.auction_amount or 0 for e in entries)
            left = budget - spent
            open_after_this = max(spots_left - 1, 0)
            max_bid = 0 if spots_left == 0 else max(left - MIN_AUCTION_BID * open_after_this, 0)
        return TeamState(
            manager_id=manager_id,
            entries=tuple(entries),
            position_counts=dict(sorted(counts.items())),
            open_slots=dict(fill.open_slots),
            open_starters=fill.open_starters,
            roster_spots_left=spots_left,
            budget_spent=spent,
            budget_left=left,
            max_bid=max_bid,
        )

    def snapshot(self) -> DraftSnapshot:
        made = len(self._picks)
        picks_left: int | None = None
        if self._context.settings.draft_type is not DraftType.AUCTION:
            picks_left = sum(1 for _ in self.remaining_picks()) if self.has_pick_order else None
        return DraftSnapshot(
            version=self._version,
            context=self._context,
            status=self._status,
            stale=self._stale,
            picks=tuple(self.picks),
            teams=tuple(self._team_states()),
            on_the_clock=self.on_the_clock(),
            turns=self._turns(),
            picks_made=made,
            picks_left=picks_left,
            anomalies=tuple(self._anomalies),
        )
