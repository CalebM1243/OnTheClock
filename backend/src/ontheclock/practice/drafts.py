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
import logging
import math
import random
import re
import secrets
import time
import unicodedata
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime

import numpy as np

from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.sleeper.client import SleeperClient, redacting_logs
from ontheclock.domain.enums import DraftType, Platform
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import DraftContext, DraftPick, Manager, PlayerRef
from ontheclock.engine import DraftEngine, UpcomingPick
from ontheclock.practice.auction import AuctionRoom, AuctionView
from ontheclock.practice.espn import EspnPracticeLeagues, espn_practice_context
from ontheclock.practice.league import (
    YOU,
    LeagueNotUsableError,
    PracticeSettings,
    context_for,
    manager_id,
    read_sleeper_league,
)
from ontheclock.practice.market import DEFAULT_SHIFT, shifted_universe
from ontheclock.practice.source import PracticeSource
from ontheclock.prediction.live import LivePredictor, LiveState
from ontheclock.prediction.priors import Starts
from ontheclock.prediction.simulate import simulate_availability
from ontheclock.prediction.state import BatchState
from ontheclock.prediction.universe import POSITION_GROUPS, Universe, universe_size_for
from ontheclock.sessions.predictions import PredictionService

log = logging.getLogger(__name__)

PRACTICE_PREFIX = "practice-"
PRACTICE_ID_PATTERN = r"^practice-[0-9a-f]{32}$"
AVAILABLE_MAX = 300


class PracticeError(Exception):
    """A request the practice draft can't take; the message says why."""


class NotYourTurnError(PracticeError):
    pass


class PlayerUnavailableError(PracticeError):
    pass


class TooManyPracticeDraftsError(PracticeError):
    pass


@dataclass(frozen=True)
class PracticeLimits:
    max_drafts: int = 60
    per_client: int = 2
    idle_seconds: float = 3 * 3600.0
    max_seconds: float = 12 * 3600.0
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
        for name in ("idle_seconds", "max_seconds", "cpu_seconds"):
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
    def complete(self) -> bool:
        return self.engine.is_complete()

    def expired(self) -> bool:
        now = self._monotonic()
        return (
            now - self.last_used >= self._limits.idle_seconds
            or now - self.created_at >= self._limits.max_seconds
        )

    def _set_pool(self, players: Sequence[PlayerRef], adp: Mapping[str, float]) -> None:
        pool = [(p, adp.get(p.platform_id, math.inf)) for p in players]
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
        )

    def _your_turn(self, clock: UpcomingPick | None) -> bool:
        return clock is not None and clock.manager_id == self.me.platform_id

    def _auction_view(self) -> AuctionView | None:
        return None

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

    async def pick(self, player_id: str) -> PracticeView:
        del player_id
        raise PracticeError("in an auction, put a player up or bid on the one up")

    async def nominate(self, player_id: str, most: int) -> PracticeView:
        del player_id, most
        raise PracticeError("players are put up only in an auction")

    async def bid(self, most: int) -> PracticeView:
        del most
        raise PracticeError("bids are made only in an auction")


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
    ) -> None:
        super().__init__(
            draft_id=draft_id, context=context, me=me, owner=owner, client=client,
            notes=notes, limits=limits, monotonic=monotonic, extra=extra,
        )  # fmt: skip
        self._predictor = predictor
        self._rng = rng
        live = predictor.rebuild(self.engine, priors, room_list)
        public = live.universe
        self._set_pool(
            [_player_of(public, j) for j in range(public.size)],
            dict(
                zip(public.player_ids, public.expected_pick(live.spec.teams).tolist(), strict=True)
            ),
        )
        self._live: LiveState = _with_room_taste(live, limits.room_shift, rng)

    # ------------------------------------------------------------------ drafting

    async def start(self) -> PracticeView:
        """Run the computer seats up to the person's first turn."""
        async with self._lock:
            await self._run_cpu()
            return self._view()

    async def pick(self, player_id: str) -> PracticeView:
        """The person takes ``player_id``; then the computer seats run to their next
        turn (or the end)."""
        async with self._lock:
            self.last_used = self._monotonic()
            clock = self.engine.on_the_clock()
            if clock is None or clock.manager_id != self.me.platform_id:
                raise NotYourTurnError("it is not your turn")
            live = self._live
            j = live.universe.index.get(player_id, -1)
            extra = self._extra.get(player_id)
            if (
                j < 0
                and extra is not None
                and extra.player_key not in self.engine.taken_player_keys()
            ):
                pick = self._apply(clock, extra)
            elif j < 0 or not bool(live.state.available[0, j]):
                raise PlayerUnavailableError("that player is not available")
            else:
                pick = self._apply(clock, self._player(j))
            self.source.add(pick, last=self.engine.is_complete())
            await self._run_cpu()
            return self._view()

    def _player(self, j: int) -> PlayerRef:
        return _player_of(self._live.universe, j)

    def _apply(self, clock: UpcomingPick, player: PlayerRef) -> DraftPick:
        """Put ``player`` on the board at the pick on the clock (on the loop thread or
        a worker: the caller holds the lock) and tell the draft's source."""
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
        self._live = self._predictor.advance(self._live, [pick])
        return pick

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
        try:
            result = simulate_availability(
                live.model,
                live.universe,
                live.state,
                [(team, clock.pick_no)],
                runs=1,
                rng=self._rng,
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
            players=[_player_of(room, j) for j in range(room.size)],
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


_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "v"})


def search_form(text: str) -> str:
    """``text`` as a name search sees it: lower case, no accents, no periods or
    apostrophes, hyphens as spaces, and no Jr./Sr./II/III/IV after a first word (the panel's spelling of a
    name and the practice list's often differ in those)."""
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


def _with_room_taste(live: LiveState, shift: float, rng: np.random.Generator) -> LiveState:
    """``live`` (a draft with nothing on the board yet) drafted from this room's own
    shifted board (:func:`shifted_universe`)."""
    if shift == 0 or np.any(~live.state.available):
        return live  # a board with players gone keeps the table it was rebuilt with
    universe = shifted_universe(live.universe, shift, rng)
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


@dataclass(frozen=True)
class Leaguemate:
    slot: int
    name: str
    budget_left: int | None = None
    """Auction only: the team's money left."""
    spots_left: int | None = None


def team_names(context: DraftContext) -> dict[str, str]:
    return {m.platform_id: m.display_name or m.platform_id for m in context.managers}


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
    )


def board_lists(
    engine: DraftEngine, me: Manager, names: Mapping[str, str]
) -> tuple[tuple[RecentPick, ...], tuple[RecentPick, ...]]:
    """The last 12 picks (or sales) and the person's own."""
    picks = engine.picks
    recent = tuple(_recent_pick(p, me, names) for p in picks[-12:])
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
                name=m.display_name or f"Team {m.draft_slot}",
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
    ) -> None:
        """``extra_players``: given a season, every player the advice projects (best
        first), so the person can draft whoever the panel names."""
        self._extra_players = extra_players
        self._predictions = predictions
        self._sleeper = sleeper
        self._season = season
        self.limits = limits or PracticeLimits()
        self._monotonic = monotonic
        self._on_end = on_end
        self._seed = seed
        self._drafts: dict[str, HeldDraft] = {}
        self.espn_leagues = EspnPracticeLeagues(monotonic)
        """The ESPN leagues people's extensions sent (memory only)."""

    def __len__(self) -> int:
        self._prune()
        return len(self._drafts)

    def _prune(self) -> None:
        for draft_id in [i for i, d in self._drafts.items() if d.expired()]:
            self.end(draft_id)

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

    def close(self) -> None:
        for draft_id in list(self._drafts):
            self.end(draft_id)

    # ------------------------------------------------------------------- create

    async def create(
        self, settings: PracticeSettings, *, owner: object | None, client: str
    ) -> HeldDraft:
        """A new practice draft, with the computer seats run up to the person's first
        turn. Raises :class:`PracticeError` (the person's settings can't be used),
        :class:`TooManyPracticeDraftsError`, :class:`PredictionUnavailableError`
        (no pick models for it) or an adapter error (Sleeper can't be read)."""
        self._prune()
        # A client at its own limit gives up its oldest draft for the new one, so a full
        # registry still has room for it.
        replaces = sum(1 for d in self._drafts.values() if d.client == client)
        replaces = max(0, replaces - self.limits.per_client + 1)
        if len(self._drafts) - replaces >= self.limits.max_drafts:
            raise TooManyPracticeDraftsError(
                "the server is holding as many practice drafts as it allows; try again later"
            )
        rng = random.Random(self._seed)  # noqa: S311 - not security
        draft_id = PRACTICE_PREFIX + secrets.token_hex(16)
        season = self._season()
        if settings.sleeper_league is not None:
            context, me = await self._league_context(settings, draft_id, season, rng)
        elif settings.espn_league is not None:
            context, me = self._espn_context(settings.espn_league, client, draft_id, season, rng)
        else:
            slot = settings.slot or rng.randint(1, settings.teams)
            context = context_for(settings, draft_id=draft_id, season=season, slot=slot)
            me = context.manager(manager_id(slot))
        np_rng = np.random.default_rng(None if self._seed is None else self._seed + 1)
        # The draft holds a league's names in memory only; nothing is stored.
        if context.settings.draft_type is DraftType.AUCTION:
            draft: HeldDraft = await self._auction(context, me, owner, client, np_rng)
        else:
            draft = await self._snake(context, me, owner, client, np_rng)
        self._replace_oldest(client)
        self._drafts[draft_id] = draft
        try:
            await draft.start()
        except BaseException:
            self.end(draft_id)
            raise
        log.info(
            "practice draft %s started: %d teams, %d rounds",
            draft_id, context.settings.teams, context.settings.rounds,
        )  # fmt: skip
        return draft

    async def _snake(
        self,
        context: DraftContext,
        me: Manager,
        owner: object | None,
        client: str,
        rng: np.random.Generator,
    ) -> PracticeDraft:
        notes: list[str] = []
        predictor = self._predictions.predictor(context)
        room_list = await self._predictions.room_places(context)
        priors: Mapping[str, np.ndarray] = {}
        if context.league_id is not None:
            priors, note = await self._predictions.starting_styles(context)
            notes.append(note)
        else:
            notes.append("Every computer seat starts from the average drafter.")
        # The person's own seat is not a computer seat. A ``Starts`` stays one, so that
        # the room plays from the beliefs the live report would show.
        if isinstance(priors, Starts):
            priors = priors.without(me.platform_id)
        else:
            priors = {k: v for k, v in priors.items() if k != me.platform_id}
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
            extra=await self._extras(context.season),
        )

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
    ) -> PracticeAuction:
        """The players and their draft positions come from the pick models' ADP table
        for the same league as a snake draft (the pick model itself is not used: it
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
        public = Universe.from_adp(table, size=size)
        room = shifted_universe(public, self.limits.room_shift, rng)
        return PracticeAuction(
            draft_id=context.draft_id,
            context=context,
            me=me,
            owner=owner,
            client=client,
            public=public,
            room=room,
            notes=("The computer teams bid from their own values; their bids are never shown.",),
            rng=rng,
            limits=self.limits,
            monotonic=self._monotonic,
            extra=await self._extras(context.season),
        )

    def _replace_oldest(self, client: str) -> None:
        mine = [d for d in self._drafts.values() if d.client == client]
        while len(mine) >= self.limits.per_client:
            oldest = min(mine, key=lambda d: d.created_at)
            mine.remove(oldest)
            self.end(oldest.draft_id)

    async def _league_context(
        self, settings: PracticeSettings, draft_id: str, season: str, rng: random.Random
    ) -> tuple[DraftContext, Manager]:
        if self._sleeper is None or settings.sleeper_league is None:
            raise PracticeError("Sleeper leagues can't be read on this server")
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
                )
            except LeagueNotUsableError as exc:
                raise PracticeError(str(exc)) from exc
        by_id = {m.platform_id: m for m in context.managers}
        me = by_id.get(settings.team)
        if me is None:
            raise PracticeError("that team is not in this league")
        names = {
            m.platform_id: (YOU if m is me else m.display_name or f"Team {m.draft_slot}")
            for m in context.managers
        }
        managers = tuple(
            m.model_copy(update={"display_name": names[m.platform_id]}) for m in context.managers
        )
        context = context.model_copy(update={"managers": managers})
        return context, context.manager(me.platform_id)

    def _espn_context(
        self, league_id: str, client: str, draft_id: str, season: str, rng: random.Random
    ) -> tuple[DraftContext, Manager]:
        kept = self.espn_leagues.get(client, league_id)
        if kept is None:
            raise PracticeError("open this league on ESPN with the extension on, then try again")
        try:
            context = espn_practice_context(kept, draft_id=draft_id, season=season, rng=rng)
        except LeagueNotUsableError as exc:
            raise PracticeError(str(exc)) from exc
        return context, context.manager(str(kept.team_id))

    async def peek_league(self, league_id: str) -> list[tuple[str, str]]:
        """The league's teams as ``(team id, name)``, for choosing which is yours."""
        if self._sleeper is None:
            raise PracticeError("Sleeper leagues can't be read on this server")
        with redacting_logs():
            try:
                context = await read_sleeper_league(
                    self._sleeper, league_id, draft_id="peek", season=self._season(),
                    rng=random.Random(0),  # noqa: S311 - not security
                )  # fmt: skip
            except LeagueNotUsableError as exc:
                raise PracticeError(str(exc)) from exc
        return [
            (m.platform_id, m.display_name or m.team_name or f"Team {m.platform_id}")
            for m in sorted(context.managers, key=lambda m: m.platform_id)
        ]


__all__ = [
    "PRACTICE_ID_PATTERN",
    "PRACTICE_PREFIX",
    "HeldDraft",
    "NotYourTurnError",
    "PlayerUnavailableError",
    "PracticeAuction",
    "PracticeDraft",
    "PracticeDrafts",
    "PracticeError",
    "PracticeLimits",
    "PracticeView",
    "TooManyPracticeDraftsError",
]
