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
import random
import secrets
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime

import numpy as np

from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.sleeper.client import SleeperClient, redacting_logs
from ontheclock.domain.enums import Platform
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import DraftContext, DraftPick, Manager, PlayerRef
from ontheclock.engine import DraftEngine, UpcomingPick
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
from ontheclock.prediction.simulate import simulate_availability
from ontheclock.prediction.state import BatchState
from ontheclock.prediction.universe import POSITION_GROUPS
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


class PracticeDraft:
    """One practice draft. Every method that reads or changes the board takes the
    draft's lock; the computer seats' picks are made on a worker thread."""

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
    ) -> None:
        self.draft_id = draft_id
        self.me = me
        self.owner = owner
        self.client = client
        self.notes = tuple(notes)
        self._predictor = predictor
        self._rng = rng
        self._limits = limits
        self._monotonic = monotonic
        self.engine = DraftEngine(context)
        self.source = PracticeSource(context)
        live = predictor.rebuild(self.engine, priors, room_list)
        self._public_adp = dict(
            zip(
                live.universe.player_ids,
                live.universe.expected_pick(live.spec.teams).tolist(),
                strict=True,
            )
        )
        """What the person sees: the public ADP, not the room's own taste."""
        self._live: LiveState = _with_room_taste(live, limits.room_shift, rng)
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

    # ------------------------------------------------------------------ reading

    async def view(self) -> PracticeView:
        async with self._lock:
            return self._view()

    def _view(self) -> PracticeView:
        clock = self.engine.on_the_clock()
        names = {m.platform_id: m.display_name or m.platform_id for m in self.context.managers}
        recent = [
            RecentPick(
                pick_no=p.pick_no,
                round=p.round,
                team=names.get(p.manager.platform_id, p.manager.platform_id),
                is_you=p.manager.platform_id == self.me.platform_id,
                name=p.player.name,
                position=p.player.position.value if p.player.position else None,
            )
            for p in self.engine.picks[-12:]
        ]
        mine = [
            RecentPick(
                pick_no=p.pick_no,
                round=p.round,
                team=YOU,
                is_you=True,
                name=p.player.name,
                position=p.player.position.value if p.player.position else None,
            )
            for p in self.engine.picks
            if p.manager.platform_id == self.me.platform_id
        ]
        return PracticeView(
            draft_id=self.draft_id,
            slot=self.me.draft_slot or 0,
            manager_id=self.me.platform_id,
            teams=self.context.settings.teams,
            rounds=self.context.settings.rounds,
            picks_made=len(self.engine.picks),
            total_picks=self.context.settings.total_picks,
            complete=self.engine.is_complete(),
            your_turn=clock is not None and clock.manager_id == self.me.platform_id,
            clock=clock,
            clock_team=None if clock is None else names.get(clock.manager_id),
            recent=tuple(recent),
            mine=tuple(mine),
            leaguemates=tuple(
                Leaguemate(slot=m.draft_slot or 0, name=m.display_name or f"Team {m.draft_slot}")
                for m in sorted(self.context.managers, key=lambda m: m.draft_slot or 0)
            ),
            notes=self.notes,
        )

    async def available(
        self, *, query: str = "", position: str | None = None, limit: int = 60
    ) -> list[AvailablePlayer]:
        """The players left, best by ADP first; ``query`` is part of a name."""
        limit = max(1, min(limit, AVAILABLE_MAX))
        needle = query.strip().casefold()
        async with self._lock:
            self.last_used = self._monotonic()
            live = self._live
            universe = live.universe
            out: list[AvailablePlayer] = []
            for j in np.flatnonzero(live.state.available[0]):
                group = int(universe.group[j])
                pos = POSITION_GROUPS[group] if group < len(POSITION_GROUPS) else None
                name = universe.names[j]
                if position is not None and (pos is None or pos.value != position):
                    continue
                if needle and needle not in name.casefold():
                    continue
                out.append(
                    AvailablePlayer(
                        player_id=universe.player_ids[j],
                        name=name,
                        position=None if pos is None else pos.value,
                        nfl_team=universe.nfl_team(int(j)),
                        adp=round(self._public_adp[universe.player_ids[j]], 1),
                    )
                )
            out.sort(key=lambda p: (p.adp, p.player_id))
            return out[:limit]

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
            if j < 0 or not bool(live.state.available[0, j]):
                raise PlayerUnavailableError("that player is not available")
            pick = self._apply(clock, self._player(j))
            self.source.add(pick, last=self.engine.is_complete())
            await self._run_cpu()
            return self._view()

    def _player(self, j: int) -> PlayerRef:
        universe = self._live.universe
        group = int(universe.group[j])
        player_id = universe.player_ids[j]
        return PlayerRef(
            platform_id=player_id,
            player_key=f"sleeper:{player_id}",
            name=universe.names[j] or player_id,
            position=POSITION_GROUPS[group] if group < len(POSITION_GROUPS) else None,
            nfl_team=universe.nfl_team(j),
        )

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
                log_posteriors=live.log_posteriors,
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


@dataclass(frozen=True)
class Leaguemate:
    slot: int
    name: str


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
        on_end: Callable[[PracticeDraft], None] | None = None,
        seed: int | None = None,
    ) -> None:
        self._predictions = predictions
        self._sleeper = sleeper
        self._season = season
        self.limits = limits or PracticeLimits()
        self._monotonic = monotonic
        self._on_end = on_end
        self._seed = seed
        self._drafts: dict[str, PracticeDraft] = {}

    def __len__(self) -> int:
        self._prune()
        return len(self._drafts)

    def _prune(self) -> None:
        for draft_id in [i for i, d in self._drafts.items() if d.expired()]:
            self.end(draft_id)

    def get(self, draft_id: str) -> PracticeDraft | None:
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

    def of_client(self, client: str) -> list[PracticeDraft]:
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
    ) -> PracticeDraft:
        """A new practice draft, with the computer seats run up to the person's first
        turn. Raises :class:`PracticeError` (the person's settings can't be used),
        :class:`TooManyPracticeDraftsError`, :class:`PredictionUnavailableError`
        (no pick models for it) or an adapter error (Sleeper can't be read)."""
        self._prune()
        if len(self._drafts) >= self.limits.max_drafts:
            raise TooManyPracticeDraftsError(
                "the server is holding as many practice drafts as it allows; try again later"
            )
        rng = random.Random(self._seed)  # noqa: S311 - not security
        draft_id = PRACTICE_PREFIX + secrets.token_hex(16)
        season = self._season()
        notes: list[str] = []
        if settings.sleeper_league is not None:
            context, me = await self._league_context(settings, draft_id, season, rng)
        else:
            slot = settings.slot or rng.randint(1, settings.teams)
            context = context_for(settings, draft_id=draft_id, season=season, slot=slot)
            me = context.manager(manager_id(slot))
            notes.append("Every computer seat starts from the average drafter.")
        predictor = self._predictions.predictor(context)
        room_list = await self._predictions.room_places(context)
        priors: Mapping[str, np.ndarray] = {}
        if context.league_id is not None:
            priors, note = await self._predictions.starting_styles(context)
            notes.append(note)
        priors = {k: v for k, v in priors.items() if k != me.platform_id}
        # The draft holds a league's names in memory only; nothing is stored.
        draft = PracticeDraft(
            draft_id=draft_id,
            context=context,
            me=me,
            owner=owner,
            client=client,
            predictor=predictor,
            priors=priors,
            room_list=room_list,
            notes=notes,
            rng=np.random.default_rng(None if self._seed is None else self._seed + 1),
            limits=self.limits,
            monotonic=self._monotonic,
        )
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
    "NotYourTurnError",
    "PlayerUnavailableError",
    "PracticeDraft",
    "PracticeDrafts",
    "PracticeError",
    "PracticeLimits",
    "PracticeView",
    "TooManyPracticeDraftsError",
]
