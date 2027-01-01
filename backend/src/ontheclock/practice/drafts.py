"""Practice drafts: the whole draft held on the server, the person against computer
leaguemates.

**The computer seats** draft the way the pick prediction expects people to: each pick is
one draw from the same simulation the availability odds come from
(:func:`~ontheclock.prediction.simulate.simulate_availability`, one run, one pick), with
the seat's style belief carried through the draft pick by pick. In a draft practiced
with a Sleeper league, each leaguemate starts from the style their own past drafts
show (the starting points the live predictions use), so the table drafts like the real
one. Without a league, every seat starts from the population.

The person's picks go through the same board, and the draft is also fed to a
:class:`~ontheclock.practice.source.PracticeSource`, which the draft hub follows like
any other draft: the panel's odds, advice and the draft report are the live ones.

Practicing against the pick model means the odds the panel shows are better matched to
the other seats here than they ever are live (the table drafts as the model believes it
does). The page says so.

Nothing waits or grows without an end: one draft's work runs one at a time under its
own lock, the computer seats' run is cut off after ``cpu_seconds`` (the rest of that run
take the best player left by ADP), a draft idle for ``idle_seconds`` or alive for
``max_seconds`` is ended, and the registry holds at most ``max_drafts`` drafts and
``per_client`` per client (a new one past that replaces the client's oldest).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import random
import re
import secrets
import time
import unicodedata
from collections.abc import Awaitable, Callable, Mapping, Sequence
from concurrent.futures import Executor
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

import numpy as np

from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.sleeper.client import SleeperClient, redacting_logs
from ontheclock.domain.enums import DraftStatus, DraftType, Platform
from ontheclock.domain.events import (
    AuctionBlock,
    AuctionBlockChanged,
    PickMade,
    PicksInvalidated,
)
from ontheclock.domain.models import DraftContext, DraftPick, Manager, PlayerRef
from ontheclock.engine import DraftEngine, UpcomingPick
from ontheclock.engine.state import MIN_AUCTION_BID
from ontheclock.practice.auction import AuctionRoom, AuctionView
from ontheclock.practice.espn import EspnPracticeLeagues, KeptLeague, espn_practice_context
from ontheclock.practice.kept import (
    KeeperEntryError,
    TypedKeeper,
    kept_picks,
    with_kept,
    with_typed,
)
from ontheclock.practice.league import (
    MAX_HAND_PICKS,
    TRADES_LEFT_OUT,
    YOU,
    HandSale,
    LeagueNotUsableError,
    LeftOut,
    Order,
    PracticeSettings,
    context_for,
    last_season_note,
    manager_id,
    read_sleeper_league,
    swap_spot,
)
from ontheclock.practice.luck import SteadyLuck
from ontheclock.practice.market import DEFAULT_SHIFT, shifted_universe
from ontheclock.practice.source import PracticeSource
from ontheclock.prediction.adp import RoomList
from ontheclock.prediction.dataset import IDP_SLOTS
from ontheclock.prediction.live import LivePredictor, LiveState, PredictionUnavailableError
from ontheclock.prediction.priors import Starts
from ontheclock.prediction.simulate import simulate_availability
from ontheclock.prediction.state import BatchState
from ontheclock.prediction.universe import POSITION_GROUPS, Universe, universe_size_for
from ontheclock.sanity.auction import sale_event
from ontheclock.scouting.styles import TeamStyles, model_mark
from ontheclock.sessions.predictions import PredictionService

log = logging.getLogger(__name__)

PRACTICE_PREFIX = "practice-"
PRACTICE_ID_PATTERN = r"^practice-[0-9a-f]{32}$"
AVAILABLE_MAX = 300


BUDGET_TOO_SMALL = (
    "This league's budget is less than $1 for each roster spot, so its auction can't be practiced."
)
NO_STYLES = "We found no past drafts to learn from, so the other teams pick like average managers."
ESPN_NO_STYLES = (
    "The computer teams pick like average managers. Open your league on ESPN with the "
    "extension on, and they will pick like themselves."
)
LAST_YEARS_TEAMS = "The other teams draft like last year's team in their place."
TOO_MANY_PICKS = (
    "There aren't enough players for a draft this long. Use fewer teams or bench spots."
)


class PracticeError(Exception):
    """A request the practice draft can't take; the message says why, and ``code`` names
    the reasons a page acts on."""

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code


class NotYourTurnError(PracticeError):
    pass


class PlayerUnavailableError(PracticeError):
    pass


class TooManyPracticeDraftsError(PracticeError):
    pass


class HandDraftsOpenError(PracticeError):
    """Drafts entered by hand fill the client's places; they are the person's own record
    of real drafts, so a practice draft never ends them by itself."""


class DraftFullError(PracticeError):
    """Every pick is already on the board."""


class NothingToUndoError(PracticeError):
    """There is no pick to take back."""


# A real draft takes back a few dozen picks; the board's log keeps every one.
MAX_UNDOS = 2000
MAX_OWN_UNDOS = 20


class StaleBoardError(PracticeError):
    """The page's idea of the board is not the server's (another tab, a lost answer)."""


KeptPick = tuple[int, str, PlayerRef]
"""A kept player's pick: its number, the team's id, the player."""

UNLISTED = "unlisted"
"""A by-hand pick of someone the player list doesn't have."""


@dataclass(frozen=True)
class PracticeLimits:
    max_drafts: int = 60
    per_client: int = 2
    idle_seconds: float = 3 * 3600.0
    max_seconds: float = 12 * 3600.0
    active_seconds: float = 600.0
    """How long after its last use a draft against the computer still counts as under
    way (``/healthz`` ``liveDrafts``, which an automatic deploy waits on)."""
    by_hand_active_seconds: float = 1800.0
    """The same for a by-hand board: people in a room can be slow."""
    cpu_seconds: float = 20.0
    """Longest one run of the computer seats may take before the rest take the best
    player left by ADP."""
    room_shift: float = DEFAULT_SHIFT
    """How far the room's taste strays from the ADP table (see
    :func:`~ontheclock.practice.market.shifted_universe`); 0: the seats draft exactly
    as the model believes, and the person's odds fit better than they will live."""

    def __post_init__(self) -> None:
        if self.max_drafts < 1 or self.per_client < 1:
            raise ValueError("max_drafts and per_client must be >= 1")
        for name in (
            "idle_seconds",
            "max_seconds",
            "active_seconds",
            "by_hand_active_seconds",
            "cpu_seconds",
        ):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be > 0")
        if self.room_shift < 0:
            raise ValueError("room_shift must be >= 0")


@dataclass(frozen=True)
class AvailablePlayer:
    player_id: str
    name: str
    position: str | None
    nfl_team: str | None
    adp: float


class HeldDraft:
    """What every practice draft has: its board, its source, its owner and its clock.
    Every method that reads or changes the board takes the draft's lock."""

    by_hand = False
    """The person enters every team's pick themselves (:class:`HandDraft`)."""
    start_round = 1
    """The first round the person picks in (:meth:`PracticeDraft.fill`)."""
    picked_for_you = 0
    """How many of the person's players were picked for them before it, kept ones aside."""

    def __init__(
        self,
        *,
        draft_id: str,
        context: DraftContext,
        me: Manager,
        owner: object | None,
        client: str,
        notes: Sequence[str],
        limits: PracticeLimits,
        monotonic: Callable[[], float],
        extra: Sequence[PlayerRef] = (),
    ) -> None:
        self.draft_id = draft_id
        self.me = me
        self.owner = owner
        self.client = client
        self.notes = tuple(notes)
        self._limits = limits
        self._monotonic = monotonic
        self.engine = DraftEngine(context)
        self.source = PracticeSource(context)
        self._extra: dict[str, PlayerRef] = {}
        """Players the advice can name that the pick models' table lacks (kickers, deep
        backups), by id: only the person drafts them, so the computer seats play as they
        would without them."""
        self._extra_given = tuple(extra)
        self._pool: list[tuple[PlayerRef, float]] = []
        """Everyone who can be drafted, with his public ADP (as the person's draft room
        shows it: not the room's own taste), best first."""
        self._lock = asyncio.Lock()
        self.created_at = self.last_used = monotonic()

    @property
    def context(self) -> DraftContext:
        return self.engine.context

    @property
    def for_everyone(self) -> int:
        """How many players the computer seats can draft too (never the extra ones)."""
        return len(self._pool) - len(self._extra)

    @property
    def complete(self) -> bool:
        return self.engine.is_complete()

    def expired(self) -> bool:
        now = self._monotonic()
        return (
            now - self.last_used >= self._limits.idle_seconds
            or now - self.created_at >= self._limits.max_seconds
        )

    def in_use(self) -> bool:
        """Someone is drafting: not finished, not expired, used within the limit."""
        if self.complete or self.expired():
            return False
        limit = self._limits.by_hand_active_seconds if self.by_hand else self._limits.active_seconds
        return self._monotonic() - self.last_used < limit

    def _set_pool(self, players: Sequence[PlayerRef], adp: Mapping[str, float]) -> None:
        pool = [(p, adp.get(p.platform_id, math.inf)) for p in self._positioned(players)]
        pool.sort(key=lambda entry: (entry[1], entry[0].platform_id))
        # The extra players follow, in the order they were given (best projected first),
        # at a position later than anyone's.
        known = {p.platform_id for p, _ in pool}
        late = max((a for _, a in pool if math.isfinite(a)), default=0.0) + 1.0
        self._extra = {}
        for p in self._extra_given:
            if p.platform_id in known:
                continue
            known.add(p.platform_id)
            self._extra[p.platform_id] = p
            pool.append((p, late + len(self._extra) / 1000))
        self._pool = pool

    def _positioned(self, players: Sequence[PlayerRef]) -> list[PlayerRef]:
        """``players`` as the advice has them, where the projections name the same player:
        its spelling ("James Cook III"), and a position where the pick models' table has
        none (a two-way player Sleeper lists as a defensive back, who is a receiver in
        fantasy)."""
        advised = {p.platform_id: p for p in self._extra_given}
        return [_as_advised(p, advised.get(p.platform_id)) for p in players]

    def _place(self, clock: UpcomingPick, player: PlayerRef) -> DraftPick:
        """Put ``player`` on the board at the pick on the clock (the caller holds the
        lock)."""
        pick = DraftPick(
            platform=Platform.SLEEPER,
            draft_id=self.draft_id,
            pick_no=clock.pick_no,
            round=clock.round,
            round_pick=clock.round_pick,
            draft_slot=clock.slot,
            manager=self.context.manager(clock.manager_id),
            player=player,
            observed_at=datetime.now(UTC),
        )
        self.engine.apply(PickMade(pick=pick))
        return pick

    def _keep(self) -> None:
        """Put the kept players on the board and their teams."""
        players = tuple(p for p, _ in self._pool)
        self.engine = DraftEngine(self.context, player_pool=players)
        self.source.players = players
        self._put_kept()

    def _kept_plan(self) -> list[KeptPick]:
        """The picks kept players cost, in board order."""
        by_id = {p.platform_id: p for p, _ in self._pool}
        return [
            (pick_no, keeper.manager_id, by_id[keeper.player_platform_id])
            for pick_no, keeper in kept_picks(self.context)
            if keeper.player_platform_id in by_id
        ]

    def _put_kept(self, after: int = 0) -> None:
        """The picks that kept players cost, past pick ``after``, made now: they are on
        the board from the start, as in a real keeper draft."""
        context = self.context
        for pick_no, manager, player in self._kept_plan():
            if pick_no <= after:
                continue
            at = context.position_of(pick_no)
            pick = DraftPick(
                platform=Platform.SLEEPER,
                draft_id=self.draft_id,
                pick_no=pick_no,
                round=at.round,
                round_pick=at.round_pick,
                draft_slot=at.slot,
                manager=context.manager(manager),
                player=player,
                is_keeper=True,
                observed_at=datetime.now(UTC),
            )
            self.engine.apply(PickMade(pick=pick))
            self.source.add(pick)

    # ------------------------------------------------------------------ reading

    async def view(self) -> PracticeView:
        async with self._lock:
            return self._view()

    def _view(self) -> PracticeView:
        clock = self.engine.on_the_clock()
        names = team_names(self.context)
        recent, mine = board_lists(self.engine, self.me, names)
        return PracticeView(
            draft_id=self.draft_id,
            slot=self.me.draft_slot or 0,
            manager_id=self.me.platform_id,
            teams=self.context.settings.teams,
            rounds=self.context.settings.rounds,
            picks_made=len(self.engine.picks),
            total_picks=self.context.settings.total_picks,
            complete=self.engine.is_complete(),
            your_turn=self._your_turn(clock),
            clock=clock,
            clock_team=None if clock is None else names.get(clock.manager_id),
            recent=recent,
            mine=mine,
            leaguemates=leaguemates(self.engine),
            notes=self.notes,
            auction=self._auction_view(),
            sales=self._sales(),
            by_hand=self.by_hand,
            entered=self._entered(),
            can_undo=not self.engine.is_complete() and self._can_undo(),
            start_round=self.start_round,
            picked_for_you=self.picked_for_you,
        )

    def _your_turn(self, clock: UpcomingPick | None) -> bool:
        return clock is not None and clock.manager_id == self.me.platform_id

    def _can_undo(self) -> bool:
        """There is a pick to take back (in a draft that isn't over)."""
        return False

    def _auction_view(self) -> AuctionView | None:
        return None

    def _sales(self) -> tuple[SaleMade, ...]:
        """An auction by hand: every sale, in order."""
        return ()

    def _entered(self) -> tuple[str, ...]:
        """By hand: the players on the board, in pick order (the page keeps a copy)."""
        return ()

    def everyone(self) -> list[PlayerRef]:
        """Every player this draft was made with, taken or not."""
        return [player for player, _ in self._pool]

    async def available(
        self, *, query: str = "", position: str | None = None, limit: int = 60
    ) -> list[AvailablePlayer]:
        """The players left, best by ADP first; ``query`` is part of a name."""
        limit = max(1, min(limit, AVAILABLE_MAX))
        needle = query.strip()
        async with self._lock:
            self.last_used = self._monotonic()
            taken = self.engine.taken_player_keys()
            out: list[AvailablePlayer] = []
            for player, adp in self._pool:
                pos = player.position.value if player.position else None
                if player.player_key in taken or (position is not None and pos != position):
                    continue
                if needle and not name_matches(needle, player.name):
                    continue
                out.append(
                    AvailablePlayer(
                        player_id=player.platform_id,
                        name=player.name,
                        position=pos,
                        nfl_team=player.nfl_team,
                        adp=round(adp, 1),
                    )
                )
                if len(out) >= limit:
                    break
            return out

    async def start(self) -> PracticeView:  # pragma: no cover - every kind has its own
        raise NotImplementedError

    async def pick(self, player_id: str, *, expected: int | None = None) -> PracticeView:
        del player_id, expected
        raise PracticeError("in an auction, put a player up or bid on the one up")

    async def undo(self, *, expected: int | None = None) -> PracticeView:
        del expected
        raise PracticeError("a sale in an auction can't be taken back")

    async def nominate(self, player_id: str, most: int) -> PracticeView:
        del player_id, most
        raise PracticeError("players are put up only in an auction")

    async def bid(self, most: int) -> PracticeView:
        del most
        raise PracticeError("bids are made only in an auction")


@dataclass(frozen=True)
class Steady:
    """What makes a rehearsal the same each time it is played, but for the players' places
    (:mod:`ontheclock.practice.monday`)."""

    luck: SteadyLuck
    last_order: tuple[str, ...] = ()
    """The league's first-round order of the season before, by team."""
    places: RoomList | None = None
    """The room's list to draft from, instead of today's."""
    depth: int | None = None
    """Only this many players of the list are read."""


@dataclass(frozen=True)
class Rehearsals:
    """One room's practice drafts, as many as asked for."""

    context: DraftContext
    predictor: LivePredictor
    room_list: Mapping[str, float] | None
    new: Callable[[np.random.Generator], PracticeDraft]
    left_out: tuple[str, ...] = ()
    """What the league has that these drafts don't, in the sentences to show."""
    order: Order = "chosen"
    """Where the first-round order is from."""
    mark: str = ""
    """Changes when the league, the seats' styles or the pick model do: drafts with other
    marks can't be compared."""


class PracticeDraft(HeldDraft):
    """A practice snake draft; the computer seats' picks are made on a worker thread."""

    def __init__(
        self,
        *,
        draft_id: str,
        context: DraftContext,
        me: Manager,
        owner: object | None,
        client: str,
        predictor: LivePredictor,
        priors: Mapping[str, np.ndarray],
        room_list: Mapping[str, float] | None,
        notes: Sequence[str],
        rng: np.random.Generator,
        limits: PracticeLimits,
        monotonic: Callable[[], float],
        extra: Sequence[PlayerRef] = (),
        luck: SteadyLuck | None = None,
    ) -> None:
        super().__init__(
            draft_id=draft_id, context=context, me=me, owner=owner, client=client,
            notes=notes, limits=limits, monotonic=monotonic, extra=extra,
        )  # fmt: skip
        self._predictor = predictor
        self._luck = luck
        self.public_ids: tuple[str, ...] = ()
        """The players the person's odds are worked out over."""
        self._room_list = room_list
        self._rng = rng
        # The universe and the room's taste are worked out on an empty board; the kept
        # players go on after, so a league without any starts exactly as it always did.
        bare = DraftEngine(context.model_copy(update={"keepers": ()}))
        live = predictor.rebuild(bare, priors, room_list)
        public = live.universe
        self.public_ids = public.player_ids
        self._set_pool(
            [_player_of(public, j) for j in range(public.size)],
            dict(
                zip(public.player_ids, public.expected_pick(live.spec.teams).tolist(), strict=True)
            ),
        )
        self._live: LiveState = _with_room_taste(live, limits.room_shift, rng, luck)
        self._priors = priors
        if context.keepers:
            self._keep()
            self._live = with_kept(self._live, self.engine)
        self._turns: list[tuple[int, LiveState]] = []
        """The person's picks so far: the pick number, and the pick model's state just
        before it (a pick makes a new state, so keeping the old one costs little). Kept
        after the last pick too, to go back to one (:meth:`again`)."""
        self._undone = 0

    # ------------------------------------------------------------------ drafting

    async def start(self) -> PracticeView:
        """Run the computer seats up to the person's first turn."""
        async with self._lock:
            await self._run_cpu()
            return self._view()

    async def pick(self, player_id: str, *, expected: int | None = None) -> PracticeView:
        """The person takes ``player_id``; then the computer seats run to their next
        turn (or the end). ``expected``: the pick the page means; when that one is made
        already (the page's clock ran out as the person tapped), nothing changes."""
        async with self._lock:
            self.last_used = self._monotonic()
            clock = self.engine.on_the_clock()
            if expected is not None and (clock is None or clock.pick_no != expected):
                raise StaleBoardError(f"pick {expected} is made already")
            if clock is None or clock.manager_id != self.me.platform_id:
                raise NotYourTurnError("it is not your turn")
            pick = self._apply(clock, self._find(player_id))
            self.source.add(pick, last=self.engine.is_complete())
            await self._run_cpu()
            return self._view()

    @property
    def predictor(self) -> LivePredictor:
        return self._predictor

    @property
    def room_list(self) -> Mapping[str, float] | None:
        return self._room_list

    async def fill(
        self, start_round: int, choose: Callable[[DraftEngine], str], pool: Executor
    ) -> None:
        """Play the rounds before ``start_round`` on ``pool``, the person's seat taking
        whom ``choose`` names, before the draft is started. None of those picks can be
        taken back or gone back to."""
        async with self._lock:
            loop = asyncio.get_running_loop()
            mine = await loop.run_in_executor(
                pool, self.rehearse, start_round - 1, choose, lambda: False
            )
            for pick in self.engine.picks:
                if not pick.is_keeper:  # the source has the kept players already
                    self.source.add(pick, last=False)
            self.start_round = start_round
            self.picked_for_you = sum(1 for pick in mine or () if not pick.is_keeper)
            self._turns.clear()

    def to_turn(
        self, turn: int, choose: Callable[[DraftEngine], str], stopped: Callable[[], bool]
    ) -> bool:
        """Play to the person's turn number ``turn`` (0: their first) on the caller's
        thread, their seat taking whom ``choose`` names until then
        (:mod:`ontheclock.practice.starts`). ``False`` if ``stopped`` said so, or the
        draft ended first."""
        while (clock := self.engine.on_the_clock()) is not None and not stopped():
            if clock.manager_id != self.me.platform_id:
                self._apply(clock, self._player(self._draw(clock)))
            elif turn == 0:
                return True
            else:
                turn -= 1
                self._apply(clock, self._find(choose(self.engine)))
        return False

    def room_to_the_end(
        self, runs: int, rng: np.random.Generator, stopped: Callable[[], bool]
    ) -> tuple[tuple[str, ...], np.ndarray]:
        """When each player goes in ``runs`` ways the other seats could draft on from
        here, as :meth:`LivePredictor.room_to_the_end` says it."""
        return self._predictor.room_to_the_end(
            self.engine, self.me.platform_id, runs=runs, rng=rng,
            priors=self._priors, room_list=self._room_list, stop=stopped,
        )  # fmt: skip

    def takeable(self, player_id: str) -> bool:
        """Whether the person can still draft ``player_id``."""
        try:
            self._find(player_id)
        except PlayerUnavailableError:
            return False
        return True

    def best_left(self) -> str:
        """The id of the best player left by the draft room's order."""
        return self._player(self._best_left()).platform_id

    async def replay(self, player_ids: Sequence[str]) -> None:
        """Put these players on the board, one pick each, from where it stands: the
        picks of a try-a-draft pack, every seat's. Raises
        :class:`PlayerUnavailableError` if one can't be taken."""
        async with self._lock:
            for pick in await asyncio.to_thread(self._replayed, player_ids):
                self.source.add(pick)

    def _replayed(self, player_ids: Sequence[str]) -> list[DraftPick]:
        made: list[DraftPick] = []
        for player_id in player_ids:
            clock = self.engine.on_the_clock()
            if clock is None:
                raise PlayerUnavailableError("the board is full")
            made.append(self._apply(clock, self._find(player_id)))
        return made

    async def undo(self, *, expected: int | None = None) -> PracticeView:
        """Take the person's own last pick back, with every pick the computer seats made
        after it: it is their turn again, and the room keeps its taste. The seats draw
        afresh, so they may pick differently this time."""
        async with self._lock:
            self.last_used = self._monotonic()
            picks = len(self.engine.picks)
            if expected is not None and expected != picks:
                raise StaleBoardError(
                    f"the board has moved on: {picks} picks are on it, not {expected}"
                )
            if self.engine.is_complete():
                raise NothingToUndoError("the draft is over; start a new one to change a pick")
            if not self._turns:
                raise NothingToUndoError("You have no pick to take back yet.")
            if self._undone >= MAX_OWN_UNDOS:
                raise NothingToUndoError(
                    f"You can take back {MAX_OWN_UNDOS} picks in one practice draft."
                )
            self._undone += 1
            from_pick, self._live = self._turns.pop()
            self.engine.apply(PicksInvalidated(from_pick_no=from_pick))
            self.source.invalidate(from_pick)
            self._put_kept(after=from_pick)  # a later keeper's pick is still theirs
            return self._view()

    async def again(
        self,
        pick_no: int,
        *,
        draft_id: str,
        owner: object | None,
        client: str,
        rng: np.random.Generator,
    ) -> PracticeDraft:
        """A new draft that stands where this finished one stood just before the person's
        pick ``pick_no``: the same picks before it, the same room taste, and the person on
        the clock. This one stays as it is. The computer seats draw afresh from there."""
        async with self._lock:
            if not self.engine.is_complete():
                raise PracticeError("finish this draft before going back to a pick in it")
            turn = next((i for i, (at, _) in enumerate(self._turns) if at == pick_no), None)
            if turn is None:
                raise PracticeError("that was not one of your picks")
            self.last_used = self._monotonic()
            twin = PracticeDraft(
                draft_id=draft_id,
                context=self.context.model_copy(update={"draft_id": draft_id}),
                me=self.me,
                owner=owner,
                client=client,
                predictor=self._predictor,
                priors={},  # the kept state below carries what the seats started from
                room_list=self._room_list,
                notes=self.notes,
                rng=rng,
                limits=self._limits,
                monotonic=self._monotonic,
                extra=self._extra_given,
            )
            for made in self.engine.picks:
                if made.pick_no >= pick_no or made.is_keeper:  # the twin has its keepers
                    continue
                pick = made.model_copy(update={"draft_id": draft_id})
                twin.engine.apply(PickMade(pick=pick))
                twin.source.add(pick)
            twin._turns = self._turns[:turn]
            twin.start_round = self.start_round
            twin.picked_for_you = self.picked_for_you
            twin._live = self._turns[turn][1]
            return twin

    def _can_undo(self) -> bool:
        return bool(self._turns) and self._undone < MAX_OWN_UNDOS

    def _find(self, player_id: str) -> PlayerRef:
        """The player ``player_id`` can still be taken as."""
        live = self._live
        j = live.universe.index.get(player_id, -1)
        extra = self._extra.get(player_id)
        if j < 0 and extra is not None and extra.player_key not in self.engine.taken_player_keys():
            return extra
        if j < 0 or not bool(live.state.available[0, j]):
            raise PlayerUnavailableError("That player was just taken.")
        return self._player(j)

    def _player(self, j: int) -> PlayerRef:
        return self._positioned([_player_of(self._live.universe, j)])[0]

    def _apply(self, clock: UpcomingPick, player: PlayerRef) -> DraftPick:
        """Put ``player`` on the board at the pick on the clock (on the loop thread or
        a worker: the caller holds the lock) and tell the draft's source."""
        if clock.manager_id == self.me.platform_id:
            self._turns.append((clock.pick_no, self._live))
        pick = self._place(clock, player)
        self._live = self._predictor.advance(self._live, [pick])
        return pick

    def rehearse(
        self,
        rounds: int,
        choose: Callable[[DraftEngine], str],
        stopped: Callable[[], bool],
    ) -> list[DraftPick] | None:
        """Play the first ``rounds`` rounds on the caller's thread, the person's seat
        taking whom ``choose`` names (:mod:`ontheclock.practice.many`): the person's picks,
        a kept player's among them, or ``None`` if ``stopped`` said so. Nothing goes to
        the draft's source."""
        teams = self.context.settings.teams
        mine: list[DraftPick] = [
            pick
            for pick in self.engine.picks
            if pick.is_keeper
            and pick.pick_no <= rounds * teams
            and pick.manager.platform_id == self.me.platform_id
        ]
        while (clock := self.engine.on_the_clock()) is not None and clock.pick_no <= rounds * teams:
            if stopped():
                return None
            if clock.manager_id == self.me.platform_id:
                mine.append(self._apply(clock, self._find(choose(self.engine))))
            else:
                self._apply(clock, self._player(self._draw(clock)))
        return sorted(mine, key=lambda pick: pick.pick_no)

    async def _run_cpu(self) -> None:
        """The computer seats pick until it is the person's turn or the board is full.
        The picks are made on a worker thread and handed to the source after."""
        made = await asyncio.to_thread(self._cpu_picks)
        for index, pick in enumerate(made):
            self.source.add(pick, last=index == len(made) - 1 and self.engine.is_complete())
        if not made and self.engine.is_complete():
            self.source.close()

    def _cpu_picks(self) -> list[DraftPick]:
        made: list[DraftPick] = []
        deadline = self._monotonic() + self._limits.cpu_seconds
        while (clock := self.engine.on_the_clock()) is not None:
            if clock.manager_id == self.me.platform_id:
                break
            hurried = self._monotonic() > deadline
            j = self._best_left() if hurried else self._draw(clock)
            made.append(self._apply(clock, self._player(j)))
        return made

    def _best_left(self) -> int:
        """The best player left by the draft room's order: the answer when time is up
        or the model finds nobody."""
        live = self._live
        order = (
            live.universe.list_order
            if live.universe.list_order is not None
            else np.arange(live.universe.size)
        )
        for j in order:
            if live.state.available[0, int(j)]:
                return int(j)
        raise PracticeError("no players are left to draft")

    def _draw(self, clock: UpcomingPick) -> int:
        """One draw from the pick model for the team on the clock."""
        live = self._live
        team = live.teams[clock.manager_id]
        rng = self._rng
        if self._luck is not None:
            rng = self._luck.pick(team, clock.round, live.universe.player_ids)
        try:
            result = simulate_availability(
                live.model,
                live.universe,
                live.state,
                [(team, clock.pick_no)],
                runs=1,
                rng=rng,
                log_posteriors=live.beliefs(),
                count_picks=1,
            )
        except Exception:  # a seat that can't be drawn takes the best player left
            log.exception(
                "practice draft %s: pick %d could not be drawn", self.draft_id, clock.pick_no
            )
            return self._best_left()
        picked = result.picked
        chosen = np.flatnonzero(picked[0]) if picked is not None else np.empty(0, dtype=np.int64)
        if chosen.size == 0:
            return self._best_left()
        return int(chosen[0])


@dataclass(frozen=True)
class OpenPick:
    pick_no: int
    round: int
    round_pick: int
    team: str
    is_you: bool


@dataclass(frozen=True)
class HandEntry:
    players: tuple[tuple[PlayerRef, bool], ...]
    """Each player of the list, best first, and whether he is taken."""
    open: tuple[OpenPick, ...]


class HandDraft(HeldDraft):
    """A draft the person enters by hand, every team's pick (the backup for a draft
    room the page can't read): no computer seats, and the panel on the page is the live
    one, fed from the board this draft holds."""

    by_hand = True

    def __init__(
        self,
        *,
        draft_id: str,
        context: DraftContext,
        me: Manager,
        owner: object | None,
        client: str,
        predictor: LivePredictor,
        room_list: Mapping[str, float] | None,
        notes: Sequence[str],
        limits: PracticeLimits,
        monotonic: Callable[[], float],
        extra: Sequence[PlayerRef] = (),
        board_kept: Sequence[DraftPick] = (),
    ) -> None:
        """``board_kept``: the kept players' picks on a board carried over, which stay at
        the numbers they have there."""
        super().__init__(
            draft_id=draft_id, context=context, me=me, owner=owner, client=client,
            notes=notes, limits=limits, monotonic=monotonic, extra=extra,
        )  # fmt: skip
        bare = DraftEngine(context.model_copy(update={"keepers": ()}))
        public = predictor.rebuild(bare, {}, room_list).universe
        self._set_pool(
            [_player_of(public, j) for j in range(public.size)],
            dict(
                zip(
                    public.player_ids,
                    public.expected_pick(context.settings.teams).tolist(),
                    strict=True,
                )
            ),
        )
        self._by_id = {p.platform_id: p for p, _ in self._pool}
        self._board_kept = tuple(board_kept)
        self._undone = 0
        if context.keepers or board_kept:
            self._keep()

    def _kept_plan(self) -> list[KeptPick]:
        by_key = {p.player_key: p for p, _ in self._pool}
        plan = {
            p.pick_no: (
                p.manager.platform_id,
                by_key.get(p.player.player_key) or _unlisted(p.pick_no),
            )
            for p in self._board_kept
        }
        placed = {player.platform_id for _, player in plan.values()}
        for pick_no, manager, player in super()._kept_plan():
            if pick_no not in plan and player.platform_id not in placed:
                plan[pick_no] = (manager, player)
        return [(pick_no, *plan[pick_no]) for pick_no in sorted(plan)]

    def kept_ids(self) -> set[str]:
        """The players kept before the draft: never picks the person entered."""
        ids = {k.player_platform_id for k in self.context.keepers}
        return ids | {p.player.platform_id for p in self.engine.picks if p.is_keeper}

    def open_picks(self) -> list[int]:
        """The pick numbers the person has still to enter."""
        return [u.pick_no for u in self.engine.remaining_picks()]

    def _mine(self) -> list[DraftPick]:
        """The picks the person entered, in order."""
        return [p for p in self.engine.picks if not p.is_keeper]

    def _can_undo(self) -> bool:
        return bool(self._mine())

    def _entered(self) -> tuple[str, ...]:
        return tuple(
            UNLISTED if p.player.player_key.startswith("unlisted:") else p.player.platform_id
            for p in self._mine()
        )

    async def start(self) -> PracticeView:
        async with self._lock:
            return self._view()

    async def pick(self, player_id: str, *, expected: int | None = None) -> PracticeView:
        """``player_id`` goes to the team on the clock, whoever it is. ``expected``: the
        pick number the page believes is next; if the board has moved on, nothing changes."""
        return await self.enter([player_id], expected=expected)

    async def enter(
        self, player_ids: Sequence[str], *, expected: int | None = None
    ) -> PracticeView:
        """These players, in order, to the teams on the clock: all of them, or (if one
        can't be taken) none, and the message says which. ``unlisted`` fills a pick with
        someone the list doesn't have."""
        async with self._lock:
            self.last_used = self._monotonic()
            numbers = self.open_picks()
            upcoming = numbers[0] if numbers else self.context.settings.total_picks + 1
            if expected is not None and expected != upcoming:
                raise StaleBoardError(
                    f"the board has moved on: pick {upcoming} is next, not {expected}"
                )
            if not numbers:
                raise DraftFullError("every pick is already on the board")
            if len(player_ids) > len(numbers):
                raise DraftFullError(f"only {len(numbers)} picks are left, not {len(player_ids)}")
            taken = self.engine.taken_player_keys()
            chosen: list[PlayerRef] = []
            for n, player_id in zip(numbers, player_ids, strict=False):
                player = _unlisted(n) if player_id == UNLISTED else self._by_id.get(player_id)
                if player is None:
                    raise PlayerUnavailableError(f"pick {n}: that player is not on the list")
                if player.player_key in taken:
                    raise PlayerUnavailableError(f"pick {n}: {player.name} is already taken")
                taken.add(player.player_key)
                chosen.append(player)
            for index, player in enumerate(chosen):
                clock = self.engine.on_the_clock()
                if clock is None:  # pragma: no cover - counted above
                    raise DraftFullError("every pick is already on the board")
                pick = self._place(clock, player)
                self.source.add(pick, last=self.engine.is_complete() and index == len(chosen) - 1)
            return self._view()

    async def entry(self) -> HandEntry:
        """What checking a pasted list of picks needs: every player, taken ones marked, and
        the picks still to be entered."""
        async with self._lock:
            self.last_used = self._monotonic()
            taken = self.engine.taken_player_keys()
            names = team_names(self.context)
            return HandEntry(
                players=tuple((player, player.player_key in taken) for player, _ in self._pool),
                open=tuple(
                    OpenPick(
                        pick_no=u.pick_no,
                        round=u.round,
                        round_pick=u.round_pick,
                        team=names.get(u.manager_id, u.manager_id),
                        is_you=u.manager_id == self.me.platform_id,
                    )
                    for u in self.engine.remaining_picks()
                ),
            )

    async def undo(self, *, expected: int | None = None, count: int = 1) -> PracticeView:
        """Take the last ``count`` picks entered back (and, one press after another, the ones
        before); kept players stay. ``expected``: how many picks the page believes are on
        the board."""
        async with self._lock:
            self.last_used = self._monotonic()
            picks = self.engine.picks
            if expected is not None and expected != len(picks):
                raise StaleBoardError(
                    f"the board has moved on: {len(picks)} picks are on it, not {expected}"
                )
            mine = self._mine()
            if not mine:
                raise NothingToUndoError("there is no pick to take back")
            if self.engine.is_complete():
                raise NothingToUndoError(
                    "every pick is in and the draft is over; start a new draft to change one"
                )
            if count > len(mine):
                raise NothingToUndoError(f"only {len(mine)} picks can be taken back, not {count}")
            if self._undone + count > MAX_UNDOS:
                raise NothingToUndoError(
                    "this draft has taken back too many picks; start a new draft to go on"
                )
            self._undone += count
            from_pick = mine[-count].pick_no
            self.engine.apply(PicksInvalidated(from_pick_no=from_pick))
            self.source.invalidate(from_pick)
            self._put_kept(after=from_pick)
            return self._view()


@dataclass(frozen=True)
class SaleMade:
    """A sale of an auction entered by hand, as the page lists and corrects it."""

    number: int
    player_id: str
    name: str
    position: str | None
    slot: int
    price: int


class HandAuction(HeldDraft):
    """An auction the person enters by hand: who is up, and who won him for how much. No
    computer bidders; the panel's advice is fed as a practice auction's is."""

    by_hand = True

    def __init__(
        self,
        *,
        draft_id: str,
        context: DraftContext,
        me: Manager,
        owner: object | None,
        client: str,
        public: Universe,
        notes: Sequence[str],
        limits: PracticeLimits,
        monotonic: Callable[[], float],
        extra: Sequence[PlayerRef] = (),
    ) -> None:
        super().__init__(
            draft_id=draft_id, context=context, me=me, owner=owner, client=client,
            notes=notes, limits=limits, monotonic=monotonic, extra=extra,
        )  # fmt: skip
        teams = context.settings.teams
        self._set_pool(
            [_player_of(public, j) for j in range(public.size)],
            dict(zip(public.player_ids, public.expected_pick(teams).tolist(), strict=True)),
        )
        self._by_id = {p.platform_id: p for p, _ in self._pool}
        self._block: PlayerRef | None = None
        self._changes = 0
        self._kept = 0  # kept players carried from a followed draft: they stay as they are

    async def start(self) -> PracticeView:
        async with self._lock:
            return self._view()

    def _auction_view(self) -> AuctionView:
        mine = self.engine.team(self.me.platform_id)
        return AuctionView(
            budget=self.context.settings.auction_budget or 0,
            budget_left=mine.budget_left or 0,
            max_bid=mine.max_bid or 0,
            spots_left=mine.roster_spots_left,
            phase=None,
            block=self._block,
            nominator=None,
            last_sale=None,
        )

    def _can_undo(self) -> bool:
        return len(self.engine.picks) > self._kept

    async def carry(self, picks: Sequence[DraftPick]) -> None:
        """The sales of a followed draft, as they are: the same teams, prices and players
        (one the list doesn't have keeps his name), kept players first."""
        listed = {p.player_key: p for p in self._by_id.values()}
        ordered = sorted(picks, key=lambda p: (not p.is_keeper, p.pick_no))
        async with self._lock:
            for number, pick in enumerate(ordered, start=1):
                made = pick.model_copy(
                    update={
                        "draft_id": self.context.draft_id,
                        "platform": Platform.SLEEPER,
                        "pick_no": number,
                        "manager": self.context.manager(pick.manager.platform_id),
                        "player": listed.get(pick.player.player_key, pick.player),
                    }
                )
                self.engine.apply(PickMade(pick=made))
                self.source.add(made, last=self.engine.is_complete() and number == len(ordered))
            self._kept = sum(1 for p in ordered if p.is_keeper)

    def _sales(self) -> tuple[SaleMade, ...]:
        return tuple(
            SaleMade(
                number=p.pick_no,
                player_id=UNLISTED
                if p.player.player_key.startswith("unlisted:")
                else p.player.platform_id,
                name=p.player.name,
                position=p.player.position.value if p.player.position else None,
                slot=p.draft_slot,
                price=p.auction_amount or 0,
            )
            for p in self.engine.picks
        )

    async def put_up(self, player_id: str | None) -> PracticeView:
        """``player_id`` is up for bids (``None``: nobody is), so the panel says what he is
        worth and the most to pay."""
        async with self._lock:
            self.last_used = self._monotonic()
            self._show(None if player_id is None else self._free(player_id, None))
            return self._view()

    async def sell(self, player_id: str, slot: int, price: int, number: int) -> PracticeView:
        """Sale ``number``: ``player_id`` to the team in ``slot`` for ``price``. The next
        number is a new sale; an earlier one is corrected where it stands."""
        async with self._lock:
            self.last_used = self._monotonic()
            self._record(player_id, slot, price, number)
            return self._view()

    async def restore(self, sales: Sequence[HandSale]) -> None:
        """All of these sales, in order, or (if one can't be) an error that names it."""
        async with self._lock:
            for number, sale in enumerate(sales, start=len(self.engine.picks) + 1):
                try:
                    self._record(sale.player, sale.slot, sale.price, number)
                except PracticeError as exc:
                    raise PracticeError(f"sale {number}: {exc}") from exc

    async def undo(self, *, expected: int | None = None, count: int = 1) -> PracticeView:
        """Take the last sale back. ``expected``: how many sales the page believes there are."""
        async with self._lock:
            self.last_used = self._monotonic()
            picks = self.engine.picks
            if expected is not None and expected != len(picks):
                raise StaleBoardError(
                    f"the board has moved on: {len(picks)} sales are on it, not {expected}"
                )
            if count > len(picks) - self._kept:
                raise NothingToUndoError("there is no sale to take back")
            self._may_change()
            from_pick = picks[-count].pick_no
            self.engine.apply(PicksInvalidated(from_pick_no=from_pick))
            self.source.invalidate(from_pick)
            return self._view()

    def _may_change(self) -> None:
        if self.engine.is_complete():
            raise NothingToUndoError(
                "every spot is sold and the auction is over; start a new one to change a sale"
            )
        if self._changes >= MAX_UNDOS:
            raise NothingToUndoError("this auction has been changed too often; start a new one")
        self._changes += 1

    def _free(self, player_id: str, number: int | None) -> PlayerRef:
        """The player, if nobody has him (but for sale ``number`` itself)."""
        if player_id == UNLISTED:
            return _unlisted(number or len(self.engine.picks) + 1)
        sold = (p.player for p in self.engine.picks if p.player.platform_id == player_id)
        player = self._by_id.get(player_id) or next(sold, None)  # a carried sale's own
        if player is None:
            raise PlayerUnavailableError("that player is not on the list")
        if any(
            p.player.player_key == player.player_key and p.pick_no != number
            for p in self.engine.picks
        ):
            raise PlayerUnavailableError(f"{player.name} is already sold")
        return player

    def _record(self, player_id: str, slot: int, price: int, number: int) -> None:
        picks = self.engine.picks
        upcoming = len(picks) + 1
        if number > upcoming:
            raise StaleBoardError(f"the board has moved on: sale {upcoming} is next, not {number}")
        if number <= self._kept:
            raise PracticeError("a kept player stays as the league has him")
        if number < upcoming:
            self._may_change()
        elif self.engine.is_complete():
            raise DraftFullError("every roster is full")
        winner = self.context.slot_to_manager_id.get(slot)
        if winner is None:
            raise PracticeError(f"there is no team {slot} in this auction")
        player = self._free(player_id, number)
        self._check_price(winner, price, picks[number - 1] if number < upcoming else None)
        made = sale_event(self.context, number, winner, player, price).pick
        made = made.model_copy(update={"observed_at": datetime.now(UTC)})
        later = picks[number:]
        if number < upcoming:  # the followers of the board start over from this sale
            self.engine.apply(PicksInvalidated(from_pick_no=number))
            self.source.invalidate(number)
        for pick in (made, *later):
            self.engine.apply(PickMade(pick=pick))
            self.source.add(pick, last=self.engine.is_complete() and pick is (later or [made])[-1])
        # A new sale empties the block; so does a correction that sells the player on it.
        on_block = self._block is not None and self._block.player_key == player.player_key
        if number == upcoming or on_block:
            self._show(None)

    def _check_price(self, winner: str, price: int, old: DraftPick | None) -> None:
        """Refuses a price ``winner`` can't pay while keeping $1 for each open spot."""
        team = self.engine.team(winner)
        theirs = old is not None and old.manager.platform_id == winner
        spots = team.roster_spots_left + (1 if theirs else 0)
        left = (team.budget_left or 0) + ((old.auction_amount or 0) if theirs and old else 0)
        name = team_names(self.context).get(winner, winner)
        who = "You" if winner == self.me.platform_id else name
        if spots <= 0:
            raise PracticeError(f"{who}: that roster is full.")
        most = left - MIN_AUCTION_BID * (spots - 1)
        if price > most:
            raise PracticeError(
                f"{who} can pay ${most} at most: ${MIN_AUCTION_BID} is kept for each other "
                "open spot."
            )

    def _show(self, player: PlayerRef | None) -> None:
        self._block = player
        at = datetime.now(UTC)
        block = (
            None
            if player is None
            else AuctionBlock(
                platform_id=player.platform_id,
                player_key=player.player_key,
                bid=MIN_AUCTION_BID,
            )
        )
        self.source.block(AuctionBlockChanged(block=block, at=at))


class PracticeAuction(HeldDraft):
    """A practice auction (see :mod:`ontheclock.practice.auction`); the room's sales
    are made on a worker thread."""

    def __init__(
        self,
        *,
        draft_id: str,
        context: DraftContext,
        me: Manager,
        owner: object | None,
        client: str,
        public: Universe,
        room: Universe,
        notes: Sequence[str],
        rng: np.random.Generator,
        limits: PracticeLimits,
        monotonic: Callable[[], float],
        extra: Sequence[PlayerRef] = (),
    ) -> None:
        """``public``: the players with the ADP the person's room shows; ``room``: the
        same players on this room's own board."""
        super().__init__(
            draft_id=draft_id, context=context, me=me, owner=owner, client=client,
            notes=notes, limits=limits, monotonic=monotonic, extra=extra,
        )  # fmt: skip
        teams = context.settings.teams
        self._set_pool(
            [_player_of(public, j) for j in range(public.size)],
            dict(zip(public.player_ids, public.expected_pick(teams).tolist(), strict=True)),
        )
        names = team_names(context)
        self.room = AuctionRoom(
            context=context,
            me=me,
            engine=self.engine,
            players=self._positioned([_player_of(room, j) for j in range(room.size)]),
            room_adp={
                f"sleeper:{pid}": float(a) for pid, a in zip(room.player_ids, room.adp, strict=True)
            },
            rng=rng,
            names=lambda manager: YOU if manager == me.platform_id else names.get(manager, manager),
            extra=list(self._extra.values()),
        )

    def _your_turn(self, clock: UpcomingPick | None) -> bool:
        del clock
        return self.room.phase is not None

    def _auction_view(self) -> AuctionView | None:
        return self.room.view()

    async def start(self) -> PracticeView:
        async with self._lock:
            await self._run(self.room.run)
            return self._view()

    async def nominate(self, player_id: str, most: int) -> PracticeView:
        """The person puts ``player_id`` up and will pay up to ``most``."""
        async with self._lock:
            self.last_used = self._monotonic()
            await self._run(lambda: self.room.nominate(player_id, most))
            return self._view()

    async def bid(self, most: int) -> PracticeView:
        """The person's most for the player up (0: pass)."""
        async with self._lock:
            self.last_used = self._monotonic()
            await self._run(lambda: self.room.bid(most))
            return self._view()

    async def _run(self, work: Callable[[], None]) -> None:
        try:
            await asyncio.to_thread(work)
        finally:
            self._flush()

    def _flush(self) -> None:
        """Tell the source what the room did, on the event loop."""
        out, self.room.out = self.room.out, []
        picks = [e for e in out if isinstance(e, PickMade)]
        for event in out:
            if isinstance(event, PickMade):
                last = event is picks[-1] and self.engine.is_complete()
                self.source.add(event.pick, last=last)
            else:
                self.source.block(event)


def _take_spot(context: DraftContext, me: str, slot: int | None) -> tuple[DraftContext, str | None]:
    """The person's asked first-round spot in a league's snake draft (``None``: the
    league's own). An auction has no spots."""
    if slot is None or context.settings.draft_type is DraftType.AUCTION:
        return context, None
    try:
        return swap_spot(context, me, slot)
    except LeagueNotUsableError as exc:
        raise PracticeError(str(exc), exc.code) from exc


def _asked_spot(slot: int | None, left_out: LeftOut) -> int | None:
    """The spot the person chose, once it is all there is to go by."""
    if slot is None or left_out.order != "random":
        return None
    left_out.order = "chosen"
    return slot


def _setup_mark(
    context: DraftContext, predictor: LivePredictor, priors: Mapping[str, np.ndarray]
) -> str:
    seen = hashlib.sha256(context.model_dump_json(exclude={"status", "league_name"}).encode())
    seen.update(model_mark(predictor.model).encode())
    seen.update(json.dumps([(e.player_id, e.adp, e.sd) for e in predictor.adp.entries]).encode())
    for team in sorted(priors):
        seen.update(team.encode() + np.asarray(priors[team], dtype=np.float64).round(6).tobytes())
    return seen.hexdigest()[:16]


def _from_past(seasons: int) -> str:
    said = "1 season" if seasons == 1 else f"{seasons} seasons"
    return f"The other teams start from their own past drafts ({said})."


def _order(by_hand: bool) -> dict[str, Any]:
    """What a league is read for: a draft entered by hand needs the league's real order; a
    practice draft keeps its kept players and traded picks."""
    return {"need_order": True} if by_hand else {"carry": True}


def _kept_note(count: int) -> str:
    if count == 1:
        return "1 kept player is already on his team."
    return f"{count} kept players are already on their teams."


def _hand_notes(left_out: LeftOut | None, kept: int, *, carried: bool) -> tuple[str, ...]:
    """What the page says about a board entered by hand: only what it can't do itself."""
    notes = ["You enter every team's pick; the panel follows the board you make."]
    if carried:
        notes.append(
            "This board was carried over from the draft being followed. The picks you enter "
            "here aren't kept in this browser: if we restart, press Go on by hand again from "
            "the live draft."
        )
    if kept:
        notes.append(f"{_kept_note(kept)} The clock skips the picks they cost: don't enter those.")
    if left_out is None:
        return tuple(notes)
    if left_out.last_season:
        notes.append(last_season_note(left_out.last_season))
    if left_out.unread_keepers:
        count = left_out.unread_keepers
        who = "1 of this league's kept players" if count == 1 else f"{count} kept players"
        notes.append(
            f"We couldn't read {who}. Type them in before you start, or enter them as picks."
        )
    elif left_out.keeper_league and not kept:
        notes.append(
            "This is a keeper league and we found no kept players. If there are some, type "
            "them in before you start, or enter them as picks."
        )
    if left_out.traded_picks:
        notes.append(TRADES_LEFT_OUT)
    if left_out.swapped_with:
        notes.append(f"You swapped first-round spots with {left_out.swapped_with}.")
    return tuple(notes)


def _unlisted(pick_no: int) -> PlayerRef:
    return PlayerRef(
        platform_id=f"{UNLISTED}-{pick_no}",
        player_key=f"{UNLISTED}:{pick_no}",
        name="Someone not on the list",
        position=None,
        nfl_team=None,
    )


def _created(draft: HeldDraft) -> float:
    return draft.created_at


_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "v"})


def search_form(text: str) -> str:
    """``text`` as a name search sees it: lower case, no accents, no periods or
    apostrophes, hyphens as spaces, and no Jr./Sr./II/III/IV after a first word (the
    panel's spelling of a name and the practice list's often differ in those)."""
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in plain if not unicodedata.combining(c)).casefold()
    plain = plain.replace("-", " ")
    plain = re.sub(r"[.'\u2019`]", "", plain)
    words = plain.split()
    # A suffix is dropped only after another word: "V" or "Jr" alone is what was typed.
    return " ".join(w for i, w in enumerate(words) if i == 0 or w not in _SUFFIXES)


def name_matches(needle: str, name: str) -> bool:
    """Whether the search text ``needle`` is part of ``name`` (see :func:`search_form`)."""
    wanted = search_form(needle)
    return wanted != "" and wanted in search_form(name)


def _as_advised(player: PlayerRef, advised: PlayerRef | None) -> PlayerRef:
    """``player`` with the advice's name for him, and its position where he has none."""
    if advised is None:
        return player
    changes: dict[str, object] = {}
    if advised.name and advised.name != advised.platform_id:
        changes["name"] = advised.name
    if player.position is None and advised.position is not None:
        changes["position"] = advised.position
    return player.model_copy(update=changes) if changes else player


def _player_of(universe: Universe, j: int) -> PlayerRef:
    group = int(universe.group[j])
    player_id = universe.player_ids[j]
    return PlayerRef(
        platform_id=player_id,
        player_key=f"sleeper:{player_id}",
        name=universe.names[j] or player_id,
        position=POSITION_GROUPS[group] if group < len(POSITION_GROUPS) else None,
        nfl_team=universe.nfl_team(j),
    )


def _with_room_taste(
    live: LiveState, shift: float, rng: np.random.Generator, luck: SteadyLuck | None = None
) -> LiveState:
    """``live`` (a draft with nothing on the board yet) drafted from this room's own
    shifted board (:func:`shifted_universe`)."""
    if shift == 0 or np.any(~live.state.available):
        return live  # a board with players gone keeps the table it was rebuilt with
    draws = None if luck is None else luck.taste(live.universe.player_ids)
    universe = shifted_universe(live.universe, shift, rng, draws)
    return replace(live, universe=universe, state=BatchState(live.spec, universe.size))


@dataclass(frozen=True)
class RecentPick:
    pick_no: int
    round: int
    team: str
    is_you: bool
    name: str
    position: str | None
    price: int | None = None
    """Auction only: what the team paid."""
    player_id: str | None = None
    """The platform's player id, for his picture."""
    kept: bool = False
    """A kept player on the pick he cost: nobody chose him in this draft."""
    nfl_team: str | None = None


@dataclass(frozen=True)
class Leaguemate:
    slot: int
    name: str
    budget_left: int | None = None
    """Auction only: the team's money left."""
    spots_left: int | None = None


def shown_name(manager: Manager) -> str:
    """The team's name as the advice and the report beside the page say it, or "You"."""
    return YOU if manager.display_name == YOU else manager.name


def team_names(context: DraftContext) -> dict[str, str]:
    return {m.platform_id: shown_name(m) for m in context.managers}


def _recent_pick(pick: DraftPick, me: Manager, names: Mapping[str, str]) -> RecentPick:
    mine = pick.manager.platform_id == me.platform_id
    return RecentPick(
        pick_no=pick.pick_no,
        round=pick.round,
        team=YOU if mine else names.get(pick.manager.platform_id, pick.manager.platform_id),
        is_you=mine,
        name=pick.player.name,
        position=pick.player.position.value if pick.player.position else None,
        price=pick.auction_amount,
        player_id=pick.player.platform_id,
        nfl_team=pick.player.nfl_team,
        kept=pick.is_keeper,
    )


def board_lists(
    engine: DraftEngine, me: Manager, names: Mapping[str, str]
) -> tuple[tuple[RecentPick, ...], tuple[RecentPick, ...]]:
    """The last 12 picks (or sales) and the person's own."""
    picks = engine.picks
    # A kept player was there before the draft: never one of the latest picks.
    recent = tuple(_recent_pick(p, me, names) for p in [p for p in picks if not p.is_keeper][-12:])
    mine = tuple(
        _recent_pick(p, me, names) for p in picks if p.manager.platform_id == me.platform_id
    )
    return recent, mine


def leaguemates(engine: DraftEngine) -> tuple[Leaguemate, ...]:
    auction = engine.context.settings.draft_type is DraftType.AUCTION
    teams = {t.manager_id: t for t in engine.snapshot().teams} if auction else {}
    out = []
    for m in sorted(engine.context.managers, key=lambda m: m.draft_slot or 0):
        team = teams.get(m.platform_id)
        out.append(
            Leaguemate(
                slot=m.draft_slot or 0,
                name=shown_name(m),
                budget_left=None if team is None else team.budget_left,
                spots_left=None if team is None else team.roster_spots_left,
            )
        )
    return tuple(out)


@dataclass(frozen=True)
class PracticeView:
    draft_id: str
    slot: int
    manager_id: str
    teams: int
    rounds: int
    picks_made: int
    total_picks: int
    complete: bool
    your_turn: bool
    clock: UpcomingPick | None
    clock_team: str | None
    recent: tuple[RecentPick, ...]
    mine: tuple[RecentPick, ...]
    leaguemates: tuple[Leaguemate, ...]
    notes: tuple[str, ...]
    auction: AuctionView | None = None
    by_hand: bool = False
    entered: tuple[str, ...] = ()
    sales: tuple[SaleMade, ...] = ()
    can_undo: bool = False
    start_round: int = 1
    picked_for_you: int = 0


@dataclass(frozen=True)
class SetupKept:
    """A league's kept players, as the setup needs them."""

    players: list[tuple[str, PlayerRef, int | None]] = field(default_factory=list)
    """``(team id, player, round)``, round by round."""
    rounds: int = 0
    """How many rounds the draft has: a typed kept player's can be any of them."""
    keeper_league: bool = False


@dataclass(frozen=True)
class LeagueLineup:
    teams: list[tuple[str, str]]
    defenders: int
    """Starting spots that take individual defenders (0 in a league that starts none)."""
    kept: SetupKept
    pick_seconds: int | None = None
    """The league's own time for a pick; ``None``: not known, or no limit."""


class PracticeDrafts:
    """Every practice draft of this process."""

    def __init__(
        self,
        predictions: PredictionService,
        sleeper: SleeperClient | None,
        *,
        season: Callable[[], str],
        limits: PracticeLimits | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        on_end: Callable[[HeldDraft], None] | None = None,
        seed: int | None = None,
        extra_players: Callable[[str], Awaitable[Sequence[PlayerRef]]] | None = None,
        espn_players: Callable[[], SleeperIndex | None] = lambda: None,
    ) -> None:
        """``extra_players``: given a season, every player the advice projects (best
        first), so the person can draft whoever the panel names. ``espn_players``:
        Sleeper's player list as held now, to know ESPN's kept players by."""
        self._espn_players = espn_players
        self._extra_players = extra_players
        self._predictions = predictions
        self._sleeper = sleeper
        self._season = season
        self.limits = limits or PracticeLimits()
        self._monotonic = monotonic
        self._on_end = on_end
        self._seed = seed
        self._replaying = asyncio.Lock()
        self._drafts: dict[str, HeldDraft] = {}
        self.espn_leagues = EspnPracticeLeagues(monotonic)
        """The ESPN leagues people's extensions sent (memory only)."""

    def __len__(self) -> int:
        self._prune()
        return len(self._drafts)

    def _prune(self) -> None:
        for draft_id in [i for i, d in self._drafts.items() if d.expired()]:
            self.end(draft_id)

    def in_use(self) -> int:
        """Drafts someone is working in right now (see :meth:`HeldDraft.in_use`). A
        count only: a deploy waits for these, as a restart ends every practice draft."""
        return sum(1 for d in list(self._drafts.values()) if d.in_use())

    def get(self, draft_id: str) -> HeldDraft | None:
        draft = self._drafts.get(draft_id)
        if draft is not None and draft.expired():
            self.end(draft_id)
            return None
        return draft

    def source_for(self, draft_id: str) -> PracticeSource:
        """The hub's source factory."""
        draft = self.get(draft_id)
        if draft is None:
            raise NotFoundError("no such practice draft (it may have ended)")
        return draft.source

    def end(self, draft_id: str) -> None:
        draft = self._drafts.pop(draft_id, None)
        if draft is None:
            return
        draft.source.close()
        if self._on_end is not None:
            try:
                self._on_end(draft)
            except Exception:
                log.exception("practice draft %s: on_end failed", draft_id)

    def of_client(self, client: str) -> list[HeldDraft]:
        self._prune()
        return [d for d in self._drafts.values() if d.client == client]

    def end_client(self, client: str) -> int:
        mine = [d.draft_id for d in self.of_client(client)]
        for draft_id in mine:
            self.end(draft_id)
        return len(mine)

    def end_by_hand(self, client: str) -> int:
        """Ends the client's drafts entered by hand (the person asked); returns how many."""
        mine = [d.draft_id for d in self.of_client(client) if d.by_hand]
        for draft_id in mine:
            self.end(draft_id)
        return len(mine)

    def close(self) -> None:
        for draft_id in list(self._drafts):
            self.end(draft_id)

    # ------------------------------------------------------------------- create

    async def create(
        self,
        settings: PracticeSettings,
        *,
        owner: object | None,
        client: str,
        styles: TeamStyles | None = None,
        league: KeptLeague | None = None,
        fill: Callable[[PracticeDraft], Awaitable[None]] | None = None,
    ) -> HeldDraft:
        """A new practice draft, with the computer seats run up to the person's first
        turn. Raises :class:`PracticeError` (the person's settings can't be used),
        :class:`TooManyPracticeDraftsError`, :class:`PredictionUnavailableError`
        (no pick models for it) or an adapter error (Sleeper can't be read). ``league``: an
        ESPN league to use when the extension's own read of it has run out. ``fill``: plays
        the rounds before ``settings.start_round``."""
        self._prune()
        by_hand = settings.mode == "byHand"
        self._check_room(client, by_hand=by_hand)
        in_league = settings.sleeper_league is not None or settings.espn_league is not None
        if by_hand and in_league and settings.slot is not None:
            raise PracticeError("when you enter every pick, the league's own draft order is used")
        if (
            by_hand
            and settings.slot is None
            and settings.sleeper_league is None
            and (settings.espn_league is None)
        ):
            raise PracticeError("Choose your draft spot first.")
        rng = random.Random(self._seed)  # noqa: S311 - not security
        left_out = LeftOut()
        draft_id = PRACTICE_PREFIX + secrets.token_hex(16)
        season = self._season()
        if settings.sleeper_league is not None:
            context, me = await self._league_context(
                settings, draft_id, season, rng, left_out, **_order(by_hand) | {"carry": True}
            )
        elif settings.espn_league is not None:
            context, me = self._espn_context(
                settings.espn_league,
                client,
                draft_id,
                season,
                rng,
                left_out,
                slot=settings.slot,
                last=league,
                without_kept=settings.without_kept,
                **_order(by_hand) | {"carry": True},
            )
        else:
            slot = settings.slot or rng.randint(1, settings.teams)
            context = context_for(settings, draft_id=draft_id, season=season, slot=slot)
            me = context.manager(manager_id(slot))
        if settings.kept and in_league:
            context = await self._with_typed(context, settings.kept, left_out)
        np_rng = np.random.default_rng(None if self._seed is None else self._seed + 1)
        # The draft holds a league's names in memory only; nothing is stored.
        draft: HeldDraft
        if by_hand:
            draft = await self._start_by_hand(settings, context, me, owner, client, left_out)
        elif context.settings.draft_type is DraftType.AUCTION:
            budget = context.settings.auction_budget
            if budget is not None and budget < context.roster.size:
                raise PracticeError(BUDGET_TOO_SMALL)
            draft = await self._auction(
                context, me, owner, client, np_rng, left_out.notes(auction=True)
            )
        else:
            draft = await self._snake(
                context, me, owner, client, np_rng, left_out.notes(auction=False),
                espn=settings.espn_league is not None, styles=styles,
            )  # fmt: skip
        if not by_hand and draft.for_everyone < context.settings.total_picks:
            raise PracticeError(TOO_MANY_PICKS)
        if settings.start_round > 1:
            if not isinstance(draft, PracticeDraft) or fill is None:
                raise PracticeError("Only a snake draft against computer teams starts later.")
            if settings.start_round > context.settings.rounds:
                raise PracticeError(f"This draft has only {context.settings.rounds} rounds.")
            await fill(draft)
        await self._hold(draft, client, by_hand=by_hand)
        log.info(
            "practice draft %s started: %d teams, %d rounds",
            draft_id, context.settings.teams, context.settings.rounds,
        )  # fmt: skip
        return draft

    async def _start_by_hand(
        self,
        settings: PracticeSettings,
        context: DraftContext,
        me: Manager,
        owner: object | None,
        client: str,
        left_out: LeftOut,
    ) -> HeldDraft:
        """A new draft entered by hand, with what was kept of an earlier one put back: all
        or nothing, and before anything else of this client's is ended."""
        if context.settings.draft_type is DraftType.AUCTION:
            auction = await self._hand_auction(context, me, owner, client, left_out)
            await auction.restore(settings.sales)
            return auction
        draft = await self._by_hand(context, me, owner, client, left_out=left_out)
        if settings.picks:
            # A list kept from before kept players were placed here may name them.
            kept_ids = draft.kept_ids()
            await draft.enter([i for i in settings.picks if i not in kept_ids])
        return draft

    def _check_room(self, client: str, *, by_hand: bool, keep: str | None = None) -> None:
        """A client at its own limit gives up its oldest draft for the new one (never a
        by-hand draft for a practice draft), so a full registry still has room for it."""
        replaces = len(self._victims(client, by_hand=by_hand, keep=keep))
        if len(self._drafts) - replaces >= self.limits.max_drafts:
            raise TooManyPracticeDraftsError(
                "Practice is full right now. Try again in a few minutes."
            )

    async def from_board(
        self,
        live: DraftContext,
        picks: Sequence[DraftPick],
        manager_id: str,
        *,
        owner: object | None,
        client: str,
    ) -> HeldDraft:
        """A draft entered by hand that starts from the board of a draft being followed:
        its settings, teams and order (traded picks too), and every pick so far. A pick
        whose player the list doesn't have goes in as someone not on the list, so the count
        stays right. Kept players on the board stay where they are; ones the league lists for
        later picks fill them. Raises :class:`PracticeError` for a draft that can't be entered
        by hand (a board with gaps) and :class:`TooManyPracticeDraftsError`.
        An auction carries its sales as they are."""
        self._prune()
        self._check_room(client, by_hand=True)
        auction = live.settings.draft_type is DraftType.AUCTION
        if not auction and live.settings.draft_type is not DraftType.SNAKE:
            raise PracticeError("only snake and auction drafts can be entered by hand")
        if not live.slot_to_manager_id:
            raise PracticeError("this draft's order isn't set yet")
        if not any(m.platform_id == manager_id for m in live.managers):
            raise PracticeError("that team is not in this draft")
        ordered = sorted((p for p in picks if not p.is_keeper), key=lambda p: p.pick_no)
        kept = [p for p in picks if p.is_keeper]
        if len(ordered) > MAX_HAND_PICKS:
            raise PracticeError("too many picks to carry over")
        entered = {p.player.platform_id for p in ordered}
        draft_id = PRACTICE_PREFIX + secrets.token_hex(16)
        espn = live.platform is not Platform.SLEEPER
        context = live.model_copy(
            update={
                "draft_id": draft_id,
                "platform": Platform.SLEEPER,
                "league_id": None if espn else live.league_id,
                "status": DraftStatus.DRAFTING,
                "start_time": None,
                "keepers": tuple(k for k in live.keepers if k.player_platform_id not in entered),
                "managers": tuple(
                    m.model_copy(update={"display_name": YOU}) if m.platform_id == manager_id else m
                    for m in live.managers
                ),
            }
        )
        me = context.manager(manager_id)
        if auction:
            return await self._carry_auction(context, me, picks, owner, client)
        draft = await self._by_hand(context, me, owner, client, carried=True, board_kept=kept)
        # The picks must be the open ones from the start, with none missing between.
        open_picks = draft.open_picks()
        if len(ordered) >= len(open_picks):
            raise PracticeError("every pick is already in; there is nothing left to enter")
        if [p.pick_no for p in ordered] != open_picks[: len(ordered)]:
            raise PracticeError("the board has gaps (a pick is missing); try again in a moment")
        # The players of the list by key; anyone else is "someone not on this list".
        known = {p.player_key: p.platform_id for p, _ in draft._pool}
        await draft.enter([known.get(p.player.player_key, UNLISTED) for p in ordered])
        await self._hold(draft, client, by_hand=True)
        log.info("practice draft %s carried over %d picks", draft_id, len(ordered))
        return draft

    async def _carry_auction(
        self,
        context: DraftContext,
        me: Manager,
        picks: Sequence[DraftPick],
        owner: object | None,
        client: str,
    ) -> HandAuction:
        draft = await self._hand_auction(context, me, owner, client, LeftOut(), carried=len(picks))
        await draft.carry(picks)
        if draft.engine.is_complete():
            raise PracticeError("every spot is sold; there is nothing left to enter")
        await self._hold(draft, client, by_hand=True)
        log.info("practice draft %s carried over %d sales", context.draft_id, len(picks))
        return draft

    async def from_picks(
        self,
        settings: PracticeSettings,
        picks: Sequence[str],
        *,
        seed: int,
        owner: object | None,
        client: str,
    ) -> PracticeDraft:
        """A practice draft that goes on from ``picks``, made in order from an empty board
        with the computer seats' room seeded by ``seed`` (a try-a-draft pack's picks).
        A pick that can't be made raises :class:`PlayerUnavailableError` before anything
        of this client's is ended."""
        self._prune()
        self._check_room(client, by_hand=False)
        draft_id = PRACTICE_PREFIX + secrets.token_hex(16)
        slot = settings.slot or 1
        context = context_for(settings, draft_id=draft_id, season=self._season(), slot=slot)
        me = context.manager(manager_id(slot))
        rng = np.random.default_rng(seed)
        draft = await self._snake(context, me, owner, client, rng)
        async with self._replaying:  # one at a time: each is a quarter second of work
            await draft.replay(picks)
        await self._hold(draft, client, by_hand=False)
        log.info("practice draft %s went on from %d picks", draft_id, len(picks))
        return draft

    async def again(
        self, draft: HeldDraft, pick_no: int, *, owner: object | None, client: str
    ) -> PracticeDraft:
        """A new draft from just before one of the person's picks in a finished draft
        against computer teams (see :meth:`PracticeDraft.again`). The draft it came from
        is never the one that makes room for it."""
        self._prune()
        if not isinstance(draft, PracticeDraft):
            raise PracticeError("only a snake draft against computer teams can be gone back to")
        self._check_room(client, by_hand=False, keep=draft.draft_id)
        twin = await draft.again(
            pick_no,
            draft_id=PRACTICE_PREFIX + secrets.token_hex(16),
            owner=owner,
            client=client,
            rng=np.random.default_rng(None if self._seed is None else self._seed + 1),
        )
        await self._hold(twin, client, by_hand=False, keep=draft.draft_id)
        log.info("practice draft %s went back to pick %d", twin.draft_id, pick_no)
        return twin

    async def _hold(
        self, draft: HeldDraft, client: str, *, by_hand: bool, keep: str | None = None
    ) -> None:
        """Keep a new draft (the client's oldest makes room, but never ``keep``) and run it
        to the person's turn."""
        draft_id = draft.context.draft_id
        self._replace_oldest(client, by_hand=by_hand, keep=keep)
        self._drafts[draft_id] = draft
        try:
            await draft.start()
        except BaseException:
            self.end(draft_id)
            raise

    async def _snake(
        self,
        context: DraftContext,
        me: Manager,
        owner: object | None,
        client: str,
        rng: np.random.Generator,
        left_out: Sequence[str] = (),
        *,
        espn: bool = False,
        styles: TeamStyles | None = None,
    ) -> PracticeDraft:
        seats = await self._seats(context, me, owner, client, left_out, espn=espn, styles=styles)
        return seats.new(rng)

    async def _seats(
        self,
        context: DraftContext,
        me: Manager,
        owner: object | None,
        client: str,
        left_out: Sequence[str] = (),
        *,
        espn: bool = False,
        styles: TeamStyles | None = None,
        steady: Steady | None = None,
    ) -> Rehearsals:
        """Everything a practice snake draft of ``context`` is made from, read once."""
        notes: list[str] = list(left_out)
        if context.keepers:
            notes.append(_kept_note(len(context.keepers)))
        predictor = self._predictions.predictor(context)
        room_list: Mapping[str, float] | None = None if steady is None else steady.places
        if room_list is None:
            room_list = await self._predictions.room_places(context)
        if steady is not None and isinstance(room_list, RoomList):
            best = sorted(room_list.players, key=lambda p: (p.place, p.player_id))
            room_list = RoomList(best[: steady.depth])
        priors: Mapping[str, np.ndarray] = {}
        if context.league_id is not None:
            priors, note = await self._predictions.starting_styles(context)
            if not priors:
                log.info("practice draft %s: %s", context.draft_id, note)
            notes.append(note if priors else NO_STYLES)
        elif espn:
            kept = None if styles is None else styles.starts(predictor.model)
            if kept and styles is not None:
                priors = kept
                notes.append(LAST_YEARS_TEAMS if styles.last_year else _from_past(styles.seasons))
            else:
                notes.append(ESPN_NO_STYLES)
        else:
            notes.append("The computer teams pick like average managers.")
        # The person's own seat is not a computer seat. A ``Starts`` stays one, so that
        # the room plays from the beliefs the live report would show.
        if isinstance(priors, Starts):
            priors = priors.without(me.platform_id)
        else:
            priors = {k: v for k, v in priors.items() if k != me.platform_id}
        extra = await self._extras(context.season)

        def new(rng: np.random.Generator) -> PracticeDraft:
            return PracticeDraft(
                draft_id=context.draft_id,
                context=context,
                me=me,
                owner=owner,
                client=client,
                predictor=predictor,
                priors=priors,
                room_list=room_list,
                notes=notes,
                rng=rng,
                limits=self.limits,
                monotonic=self._monotonic,
                extra=extra,
                luck=None if steady is None else steady.luck,
            )

        mark = "" if steady is None else _setup_mark(context, predictor, priors)
        return Rehearsals(context, predictor, room_list, new, left_out=tuple(left_out), mark=mark)

    async def rehearsals(
        self,
        settings: PracticeSettings,
        client: str,
        draft_id: str,
        seed: int,
        *,
        styles: TeamStyles | None = None,
        league: KeptLeague | None = None,
        steady: Steady | None = None,
    ) -> Rehearsals:
        """A practice snake draft's room, to play over and over without holding a draft
        (:mod:`ontheclock.practice.many`). ``seed`` draws what a new draft would draw.
        ``steady``: the same luck each time; a league with no order yet then takes last
        season's, and the person's spot counts only when there is neither. Raises
        :class:`PracticeError` for an auction, a dynasty draft, a draft entered by hand or
        a league with no order and no spot named."""
        if settings.mode == "byHand":
            raise PracticeError("Only a practice draft can be played out.")
        rng = random.Random(seed)  # noqa: S311 - not security
        left_out = LeftOut()
        season = self._season()
        order = _order(settings.slot is None and steady is None)
        last_order = () if steady is None else steady.last_order
        if settings.sleeper_league is not None:
            context, me = await self._league_context(
                settings,
                draft_id,
                season,
                rng,
                left_out,
                steady=steady is not None,
                last_order=last_order,
                **order,
            )
        elif settings.espn_league is not None:
            context, me = self._espn_context(
                settings.espn_league,
                client,
                draft_id,
                season,
                rng,
                left_out,
                slot=settings.slot,
                last=league,
                steady=steady is not None,
                last_order=last_order,
                **order,
            )
        elif settings.slot is None:
            raise PracticeError("Choose your draft spot first.")
        else:
            context = context_for(settings, draft_id=draft_id, season=season, slot=settings.slot)
            me = context.manager(manager_id(settings.slot))
        if context.settings.draft_type is DraftType.AUCTION or context.dynasty_kind is not None:
            raise PracticeError("Only a redraft snake draft can be played out.")
        seats = await self._seats(
            context,
            me,
            None,
            client,
            left_out.notes(auction=False),
            espn=settings.espn_league is not None,
            styles=styles,
            steady=steady,
        )
        return replace(seats, order=left_out.order)

    async def _extras(self, season: str) -> Sequence[PlayerRef]:
        """Every projected player the advice can name (none if they can't be read now:
        the draft then has only the pick models' players)."""
        if self._extra_players is None:
            return ()
        try:
            return await self._extra_players(season)
        except Exception:  # the advice's players are a convenience, never a reason to refuse
            log.exception("practice: the projected players of %s could not be read", season)
            return ()

    async def _auction(
        self,
        context: DraftContext,
        me: Manager,
        owner: object | None,
        client: str,
        rng: np.random.Generator,
        left_out: Sequence[str] = (),
    ) -> PracticeAuction:
        public = await self._auction_table(context)
        room = shifted_universe(public, self.limits.room_shift, rng)
        return PracticeAuction(
            draft_id=context.draft_id,
            context=context,
            me=me,
            owner=owner,
            client=client,
            public=public,
            room=room,
            notes=(
                "The computer teams bid from their own values; their bids are never shown.",
                *left_out,
            ),
            rng=rng,
            limits=self.limits,
            monotonic=self._monotonic,
            extra=await self._extras(context.season),
        )

    def _victims(self, client: str, *, by_hand: bool, keep: str | None = None) -> list[HeldDraft]:
        """The client's drafts that end to make room for a new one: the oldest practice
        drafts first; a by-hand draft only for another by-hand draft. ``keep``: a draft
        that stays (the one a new draft is being made from)."""
        mine = sorted((d for d in self._drafts.values() if d.client == client), key=_created)
        excess = len(mine) - self.limits.per_client + 1
        if excess <= 0:
            return []
        order = [d for d in mine if not d.by_hand and d.draft_id != keep]
        order += [d for d in mine if d.by_hand and d.complete]  # finished: nothing to lose
        if by_hand:
            order += [d for d in mine if d.by_hand and not d.complete]
        if len(order) < excess:
            raise HandDraftsOpenError(
                "You're still entering another draft by hand. Finish it or end it, "
                "then start a practice draft."
            )
        return order[:excess]

    def _replace_oldest(
        self, client: str, *, by_hand: bool = False, keep: str | None = None
    ) -> None:
        for victim in self._victims(client, by_hand=by_hand, keep=keep):
            self.end(victim.draft_id)

    async def _by_hand(
        self,
        context: DraftContext,
        me: Manager,
        owner: object | None,
        client: str,
        *,
        left_out: LeftOut | None = None,
        carried: bool = False,
        board_kept: Sequence[DraftPick] = (),
    ) -> HandDraft:
        predictor = self._predictions.predictor(context)
        kept = {k.player_platform_id for k in context.keepers}
        kept |= {p.player.platform_id for p in board_kept}
        return HandDraft(
            draft_id=context.draft_id,
            context=context,
            me=me,
            owner=owner,
            client=client,
            predictor=predictor,
            room_list=await self._predictions.room_places(context),
            notes=_hand_notes(left_out, len(kept), carried=carried),
            limits=self.limits,
            monotonic=self._monotonic,
            extra=await self._extras(context.season),
            board_kept=board_kept,
        )

    async def _hand_auction(
        self,
        context: DraftContext,
        me: Manager,
        owner: object | None,
        client: str,
        left_out: LeftOut,
        *,
        carried: int | None = None,
    ) -> HandAuction:
        budget = context.settings.auction_budget
        if budget is not None and budget < context.roster.size:
            raise PracticeError(BUDGET_TOO_SMALL)
        notes = ["You enter each sale; the panel says what the player up is worth to you."]
        if left_out.keeper_league or left_out.keepers:
            notes.append("Kept players aren't read for an auction: enter each as a sale.")
        if left_out.last_season:
            notes.append(last_season_note(left_out.last_season))
        if carried is not None:
            notes.append(
                "Carried over from the draft you were following, with every sale so far. "
                "These aren't kept in this browser."
            )
        public = await self._auction_table(context)
        return HandAuction(
            draft_id=context.draft_id,
            context=context,
            me=me,
            owner=owner,
            client=client,
            public=public,
            notes=notes,
            limits=self.limits,
            monotonic=self._monotonic,
            extra=await self._extras(context.season),
        )

    async def _auction_table(self, context: DraftContext) -> Universe:
        """The players of an auction with their draft positions: the pick models' ADP
        table for the same league as a snake draft (the pick model itself is not used: it
        does not predict auctions)."""
        twin = context.model_copy(
            update={
                "settings": context.settings.model_copy(
                    update={"draft_type": DraftType.SNAKE, "auction_budget": None}
                )
            }
        )
        predictor = self._predictions.predictor(twin)
        table = predictor.table_for(await self._predictions.room_places(twin), context.season)
        size = universe_size_for(context.settings.total_picks, len(table.entries))
        return Universe.from_adp(table, size=size)

    async def _league_context(
        self,
        settings: PracticeSettings,
        draft_id: str,
        season: str,
        rng: random.Random,
        left_out: LeftOut,
        *,
        need_order: bool = False,
        carry: bool = False,
        steady: bool = False,
        last_order: Sequence[str] = (),
    ) -> tuple[DraftContext, Manager]:
        if self._sleeper is None or settings.sleeper_league is None:
            raise PracticeError("Sleeper leagues can't be read here")
        if settings.team is None:
            raise PracticeError("say which team is yours")
        with redacting_logs():
            try:
                context = await read_sleeper_league(
                    self._sleeper,
                    settings.sleeper_league,
                    draft_id=draft_id,
                    season=season,
                    rng=rng,
                    need_order=need_order,
                    left_out=left_out,
                    carry=carry,
                    last_order=last_order,
                )
            except LeagueNotUsableError as exc:
                raise PracticeError(str(exc), exc.code) from exc
        if all(m.platform_id != settings.team for m in context.managers):
            raise PracticeError("That team isn't in this league. Choose your team again.")
        if settings.without_kept and context.keepers:
            context = context.model_copy(update={"keepers": ()})
            left_out.keepers = True
        slot = _asked_spot(settings.slot, left_out) if steady else settings.slot
        context, other = _take_spot(context, settings.team, slot)
        me = context.manager(settings.team)
        names = {m.platform_id: (YOU if m is me else m.name) for m in context.managers}
        managers = tuple(
            m.model_copy(update={"display_name": names[m.platform_id]}) for m in context.managers
        )
        context = context.model_copy(update={"managers": managers})
        left_out.swapped_with = names[other] if other is not None else None
        return context, context.manager(me.platform_id)

    def _espn_context(
        self,
        league_id: str,
        client: str,
        draft_id: str,
        season: str,
        rng: random.Random,
        left_out: LeftOut,
        *,
        slot: int | None = None,
        need_order: bool = False,
        carry: bool = False,
        without_kept: bool = False,
        last: KeptLeague | None = None,
        steady: bool = False,
        last_order: Sequence[str] = (),
    ) -> tuple[DraftContext, Manager]:
        kept = self.espn_leagues.get(client, league_id) or last
        left_out.last_season = None if kept is None else kept.last_season
        if kept is None:
            raise PracticeError(
                "Open this league on ESPN with the Handcuff extension on, then try again."
            )
        try:
            context = espn_practice_context(
                kept,
                draft_id=draft_id,
                season=season,
                rng=rng,
                need_order=need_order,
                left_out=left_out,
                carry=carry,
                players=self._espn_players(),
                last_order=last_order,
            )
        except LeagueNotUsableError as exc:
            raise PracticeError(str(exc), exc.code) from exc
        if without_kept and context.keepers:
            context = context.model_copy(update={"keepers": ()})
            left_out.keepers = True
        slot = _asked_spot(slot, left_out) if steady else slot
        context, other = _take_spot(context, str(kept.team_id), slot)
        if other is not None:
            left_out.swapped_with = context.manager(other).name
        return context, context.manager(str(kept.team_id))

    async def peek_league(self, league_id: str) -> list[tuple[str, str]]:
        """The league's teams as ``(team id, name)``, for choosing which is yours."""
        return (await self.peek_league_lineup(league_id)).teams

    async def peek_league_lineup(self, league_id: str) -> LeagueLineup:
        """The league as the setup asks about it, before a draft of it is started."""
        if self._sleeper is None:
            raise PracticeError("Sleeper leagues can't be read here")
        left_out = LeftOut()
        with redacting_logs():
            try:
                context = await read_sleeper_league(
                    self._sleeper, league_id, draft_id="peek", season=self._season(),
                    rng=random.Random(0), left_out=left_out, carry=True,  # noqa: S311
                )  # fmt: skip
            except LeagueNotUsableError as exc:
                raise PracticeError(str(exc), exc.code) from exc
        teams = [
            # By username first: the page finds the person's own team by theirs.
            (m.platform_id, m.display_name or m.name)
            # "Team 2" before "Team 10".
            for m in sorted(context.managers, key=lambda m: (len(m.platform_id), m.platform_id))
        ]
        defenders = sum(context.roster.slots.get(slot, 0) for slot in IDP_SLOTS)
        kept = await self._setup_kept(context, left_out)
        return LeagueLineup(teams, defenders, kept, left_out.pick_seconds or None)

    async def espn_kept(self, kept: KeptLeague) -> SetupKept:
        """The kept players a practice draft of this ESPN league would have, as in
        :meth:`peek_league_lineup`."""
        left_out = LeftOut()
        try:
            context = espn_practice_context(
                kept, draft_id="peek", season=self._season(),
                rng=random.Random(0),  # noqa: S311 - not security
                carry=True, players=self._espn_players(), left_out=left_out,
            )  # fmt: skip
        except LeagueNotUsableError:
            return SetupKept()  # Start says why there is no draft
        return await self._setup_kept(context, left_out)

    async def _setup_kept(self, context: DraftContext, left_out: LeftOut) -> SetupKept:
        """What the setup says of kept players. A keeper auction has none to show or type."""
        if context.settings.draft_type is not DraftType.SNAKE:
            return SetupKept()
        return SetupKept(
            players=await self._kept_players(context),
            rounds=context.settings.rounds,
            keeper_league=left_out.keeper_league,
        )

    async def _with_typed(
        self, context: DraftContext, typed: Sequence[TypedKeeper], left_out: LeftOut
    ) -> DraftContext:
        """``context`` with the kept players the person typed. An auction takes money for a
        kept player, which isn't done here: its draft says so instead."""
        if context.settings.draft_type is not DraftType.SNAKE:
            left_out.keepers = True
            return context
        public = await self._public(context)
        if public is None:
            return context  # the draft itself says why there is none
        try:
            return with_typed(
                context,
                typed,
                lambda i: public.names[public.index[i]] or i if i in public.index else None,
            )
        except KeeperEntryError as exc:
            raise PracticeError(str(exc)) from exc

    async def _public(self, context: DraftContext) -> Universe | None:
        """The players a practice draft of ``context`` would know."""
        try:
            predictor = self._predictions.predictor(context)
        except PredictionUnavailableError:
            return None
        # As the draft itself reads them: the room's list can name players the table lacks.
        room_list = await self._predictions.room_places(context)
        table = predictor.table_for(room_list, context.season)
        return Universe.from_adp(table, size=len(table.entries))

    async def _kept_players(self, context: DraftContext) -> list[tuple[str, PlayerRef, int | None]]:
        """The context's kept players that a practice draft knows, the earliest round
        first and those that cost no pick last."""
        public = await self._public(context) if context.keepers else None
        if public is None:
            return []  # none, or Start says why there is no draft
        found = [
            (k.manager_id, _player_of(public, public.index[k.player_platform_id]), k.round)
            for k in context.keepers
            if k.player_platform_id in public.index
        ]
        return sorted(found, key=lambda kept: (kept[2] is None, kept[2] or 0, kept[1].name))


__all__ = [
    "PRACTICE_ID_PATTERN",
    "PRACTICE_PREFIX",
    "DraftFullError",
    "HandAuction",
    "HandDraft",
    "HandEntry",
    "HeldDraft",
    "LeagueLineup",
    "NotYourTurnError",
    "NothingToUndoError",
    "OpenPick",
    "PlayerUnavailableError",
    "PracticeAuction",
    "PracticeDraft",
    "PracticeDrafts",
    "PracticeError",
    "PracticeLimits",
    "PracticeView",
    "SaleMade",
    "SetupKept",
    "TooManyPracticeDraftsError",
]
