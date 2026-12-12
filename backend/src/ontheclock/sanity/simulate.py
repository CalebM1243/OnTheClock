"""Simulated whole drafts with the live advice in one seat (or every seat).

The advice seat drafts exactly as the live server advises: :func:`advise_draft` on the
projections, with the availability odds of a :class:`LivePredictor` (through the
backtest's :class:`AdviceDrafter`). The other seats draft the way the pick model
expects people to: each pick is one draw from the same simulation the odds come from.
With a trained model (``--models``) that is the archetype model the server uses; without
one it is the *autopick* style (the room's ranking, roster sense, kickers and defenses
late), which needs no training and is what CI uses.

Opponents can also be the backtest's :class:`AdpDrafter` (best by ADP with auto-draft
guard rails), for a world with no randomness in it.
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

import numpy as np

from ontheclock.adapters.sleeper.projections import SleeperStatRow, position_of, season_baselines
from ontheclock.backtest.adp_check import NO_ADP
from ontheclock.backtest.replay import Drafter, Ranking, player_key
from ontheclock.backtest.strategies import AdpDrafter, AdviceDrafter
from ontheclock.domain.enums import Platform, Position
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import DraftContext, DraftPick, Keeper, PlayerRef
from ontheclock.engine import DraftEngine, UpcomingPick
from ontheclock.prediction.adp import MIN_SD, REFERENCE_TEAMS, AdpEntry, AdpTable
from ontheclock.prediction.live import LivePredictor, LiveState, PredictionUnavailableError
from ontheclock.prediction.models import LogitMixture, PickModel, autopick_init
from ontheclock.prediction.simulate import simulate_availability
from ontheclock.prediction.universe import POSITION_GROUPS
from ontheclock.recommend.picks import AdviceSettings
from ontheclock.sanity.leagues import League, manager_id
from ontheclock.valuation.value import Baseline

Opponents = Literal["model", "adp"]
MAIN = frozenset({Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF})
ADP_SPREAD = 0.15
"""A payload's ADP has no spread; a player's is taken as this share of his ADP (plus
one pick). Roughly what the corpus shows; only used without ``--models``."""
_SEEN = datetime(2000, 1, 1, tzinfo=UTC)


def autopick_model() -> LogitMixture:
    """The untrained *autopick* style alone: the ranking, with roster sense."""
    return LogitMixture(components=[autopick_init()], log_prior=np.zeros(1), name="autopick")


@dataclass(frozen=True)
class Board:
    """One season projections payload, read once for every league."""

    rows: tuple[SleeperStatRow, ...]
    players: Mapping[str, PlayerRef]
    """Every player with a lineup position, by Sleeper id."""
    season: str

    @classmethod
    def from_rows(cls, rows: Sequence[SleeperStatRow]) -> Board:
        players: dict[str, PlayerRef] = {}
        seasons: dict[str, int] = {}
        for row in rows:
            position = position_of(row)
            if position not in MAIN:
                continue
            name = row.player_id
            if row.player is not None:
                name = " ".join(p for p in (row.player.first_name, row.player.last_name) if p)
            players[row.player_id] = PlayerRef(
                platform_id=row.player_id,
                player_key=player_key(row.player_id),
                name=name or row.player_id,
                position=position,
                nfl_team=None,
            )
            if row.season:
                seasons[row.season] = seasons.get(row.season, 0) + 1
        if not players:
            raise ValueError("the payload has no players")
        season = max(seasons, key=lambda s: seasons[s]) if seasons else "2025"
        return cls(rows=tuple(rows), players=players, season=season)

    def baselines(self, league: League) -> tuple[Baseline, ...]:
        board = season_baselines(self.rows, league.scoring_settings)
        return tuple(b for b in board.baselines if b.position in MAIN)

    def adp_table(self, league: League) -> AdpTable:
        """The payload's own ADP list for this league's format (see
        :attr:`League.adp_key`), as a pick model's ADP table."""
        entries = []
        for row in self.rows:
            value = row.stats.get(league.adp_key)
            player = self.players.get(row.player_id)
            if value is None or not 0 < value < NO_ADP or player is None:
                continue
            entries.append(
                AdpEntry(
                    player_id=row.player_id,
                    name=player.name,
                    position=player.position,
                    adp=value,
                    sd=max(MIN_SD, ADP_SPREAD * value + 1.0),
                    drafted_share=1.0,
                )
            )
        entries.sort(key=lambda e: (e.adp, e.player_id))
        if not entries:
            raise ValueError(f"the payload has no {league.adp_key} list")
        return AdpTable(key=f"{self.season}/{league.adp_key}", drafts=0, entries=tuple(entries))


@dataclass(frozen=True)
class World:
    """What one league's drafts are drafted with."""

    league: League
    baselines: tuple[Baseline, ...]
    players: Mapping[str, PlayerRef]
    adp: AdpTable
    model: PickModel
    odds: bool = True
    """Whether the advice gets availability odds (it does live when a model is set)."""
    runs: int = 300
    """Simulated drafts behind each availability prediction."""
    max_rounds: int | None = None
    team_range: tuple[int, int] | None = None
    settings: AdviceSettings | None = None

    def predictor(self) -> LivePredictor:
        return LivePredictor(
            self.model,
            self.adp,
            runs=self.runs,
            max_rounds=self.max_rounds,
            team_range=self.team_range,
        )

    def ranking(self) -> Ranking:
        order = tuple(e.player_id for e in self.adp.entries if e.player_id in self.players)
        rest = tuple(
            b.player_id.removeprefix("sleeper:")
            for b in self.baselines
            if b.player_id.removeprefix("sleeper:") not in set(order)
        )
        ids = (*order, *rest)
        return Ranking(order=ids, positions={i: self.players[i].position for i in ids})


@dataclass
class SeatResult:
    seat: int
    picks: list[tuple[int, PlayerRef]] = field(default_factory=list)
    """(round, player) in pick order, keepers included."""
    ahead_of_market: dict[str, float] = field(default_factory=dict)
    """For each drafted (not kept) player the market lists, by platform id: how many
    picks before his ADP in this league he was taken (negative: after it)."""
    would_last: dict[str, float] = field(default_factory=dict)
    """For each player taken on the advice's word, by platform id: the chance the
    advice was told he would still be there at the team's next turn (nothing when the
    advice had no odds)."""
    keepers: int = 0
    fell_back: int = 0
    """Picks the advice gave no option for."""
    error: str | None = None
    paid: dict[str, int] = field(default_factory=dict)
    """In an auction, what each player bought cost, by platform id."""
    money_left: int | None = None
    """In an auction, the money left unspent at the end; ``None`` in a draft."""


@dataclass
class DraftResult:
    league: League
    seed: int
    seats: dict[int, SeatResult]
    """The advice seats."""
    seconds: float
    odds_used: bool


class ModelDrafter:
    """A seat drafted by the pick model: one draw from its simulation.

    It follows the draft pick by pick (:meth:`LivePredictor.advance`), so it must see
    one draft from its start; :meth:`choose` on another engine starts over."""

    def __init__(
        self, predictor: LivePredictor, players: Mapping[str, PlayerRef], rng: np.random.Generator
    ) -> None:
        self.predictor = predictor
        self.players = players
        self.rng = rng
        self._engine: DraftEngine | None = None
        self._live: LiveState | None = None
        self._seen = 0

    def _state(self, engine: DraftEngine) -> LiveState:
        picks = engine.picks
        if self._live is None or self._engine is not engine or len(picks) < self._seen:
            self._engine, self._live = engine, self.predictor.rebuild(engine)
        elif len(picks) > self._seen:
            self._live = self.predictor.advance(self._live, picks[self._seen :])
        self._seen = len(picks)
        return self._live

    def choose(
        self, engine: DraftEngine, manager: str, gone: frozenset[str] = frozenset()
    ) -> PlayerRef:
        del gone
        live = self._state(engine)
        clock = engine.on_the_clock()
        if clock is None:
            raise LookupError("nobody is on the clock")
        team = live.teams[manager]
        result = simulate_availability(
            self.predictor.model,
            live.universe,
            live.state,
            [(team, clock.pick_no)],
            runs=1,
            rng=self.rng,
            log_posteriors=live.log_posteriors,
            count_picks=1,
        )
        if result.picked is None:  # pragma: no cover - count_picks=1 always asks for it
            raise LookupError("the simulation recorded no pick")
        chosen = np.flatnonzero(result.picked[0])
        if chosen.size == 0:
            raise LookupError("the model found nobody left to take")
        player_id = live.universe.player_ids[int(chosen[0])]
        player = self.players.get(player_id)
        if player is None:  # on the model's ADP list but not in the payload
            index = int(chosen[0])
            group = int(live.universe.group[index])
            position = POSITION_GROUPS[group] if group < len(POSITION_GROUPS) else None
            player = PlayerRef(
                platform_id=player_id,
                player_key=player_key(player_id),
                name=live.universe.names[index] or player_id,
                position=position,
                nfl_team=None,
            )
        return player


def keepers_for(world: World, rng: np.random.Generator) -> tuple[Keeper, ...]:
    """``league.keepers`` players per team, drawn from the top of the ADP list (no
    kickers or defenses), each kept at a round a little after where he goes."""
    league = world.league
    if not league.keepers:
        return ()
    pool = [
        e
        for e in world.adp.entries
        if e.position not in (Position.K, Position.DEF) and e.player_id in world.players
    ][: league.teams * league.keepers * 3]
    chosen = rng.choice(len(pool), size=league.teams * league.keepers, replace=False)
    out: list[Keeper] = []
    for team in range(league.teams):
        used: set[int] = set()
        for k in range(league.keepers):
            entry = pool[int(chosen[team * league.keepers + k])]
            # ADP is in 12-team picks (see ``AdpEntry``): this league expects him at
            # pick adp * teams / 12, which is round ceil(adp / 12) in any league size.
            expected = entry.adp * league.teams / REFERENCE_TEAMS
            goes = max(1, math.ceil(expected / league.teams))
            wanted = min(league.rounds, goes + int(rng.integers(1, 4)))
            round_no = _free_round(wanted, used, league.rounds)
            used.add(round_no)
            out.append(
                Keeper(
                    manager_id=manager_id(team + 1),
                    player_platform_id=entry.player_id,
                    round=round_no,
                )
            )
    return tuple(out)


def _free_round(wanted: int, used: set[int], rounds: int) -> int:
    """``wanted`` if the team has not kept anyone there yet, else the nearest free
    round after it, else the nearest before it."""
    later = range(wanted, rounds + 1)
    earlier = range(wanted - 1, 0, -1)
    for candidates in (later, earlier):
        for round_no in candidates:
            if round_no not in used:
                return int(round_no)
    raise ValueError("more keepers than rounds")


def run_draft(
    world: World,
    *,
    seed: int,
    advice_seats: Sequence[int],
    opponents: Opponents = "model",
    deadline: float | None = None,
) -> DraftResult:
    """One whole draft. ``advice_seats``: the board columns the advice drafts (1-based).
    ``deadline``: a ``time.monotonic()`` past which the draft stops with an error
    (nothing in here should ever take that long)."""
    league = world.league
    if not advice_seats or any(not 1 <= s <= league.teams for s in advice_seats):
        raise ValueError("advice seats must be board columns")
    started = time.monotonic()
    rng = np.random.default_rng(seed)
    keepers = keepers_for(world, rng)
    context = league.context(f"sanity-{league.name}-{seed}", keepers)
    engine = DraftEngine(context, player_pool=world.players.values())
    predictor, odds_used = _predictor_for(world, engine)
    fallback = AdpDrafter(world.ranking(), world.players)
    advisers = {
        seat: AdviceDrafter(
            world.baselines,
            world.players,
            fallback,
            predictor=predictor if odds_used else None,
            rng=rng,
            settings=world.settings,
        )
        for seat in advice_seats
    }
    opponent = _opponent(world, opponents, fallback, rng)
    seats = _seats_with_keepers(world, advice_seats, keepers)
    taken = {k.player_platform_id for k in keepers}
    market = {
        entry.player_id: entry.adp * league.teams / REFERENCE_TEAMS for entry in world.adp.entries
    }
    while (clock := engine.on_the_clock()) is not None:
        if deadline is not None and time.monotonic() > deadline:
            for result in seats.values():
                result.error = result.error or "timed out"
            break
        seat = int(clock.manager_id.removeprefix("m"))
        drafter: Drafter = advisers.get(seat, opponent)
        player = _choose(drafter, fallback, engine, clock, seats.get(seat), taken)
        taken.add(player.platform_id)
        if seat in seats:
            seats[seat].picks.append((clock.round, player))
            if player.platform_id in market:
                ahead = market[player.platform_id] - clock.pick_no
                seats[seat].ahead_of_market[player.platform_id] = ahead
        engine.apply(_pick_made(context, clock, player))
    for seat, adviser in advisers.items():
        seats[seat].fell_back = adviser.fell_back
        seats[seat].would_last = dict(adviser.would_last)
    return DraftResult(
        league=league,
        seed=seed,
        seats=seats,
        seconds=time.monotonic() - started,
        odds_used=odds_used,
    )


def _predictor_for(world: World, engine: DraftEngine) -> tuple[LivePredictor, bool]:
    """The pick model's predictor for this draft, and whether the advice gets its odds:
    as live, a draft the model can't predict gets none, and the advice ranks by today's
    value."""
    predictor = world.predictor()
    if not world.odds:
        return predictor, False
    try:
        predictor.rebuild(engine)
    except PredictionUnavailableError:
        return predictor, False
    return predictor, True


def _opponent(
    world: World, opponents: Opponents, fallback: AdpDrafter, rng: np.random.Generator
) -> Drafter:
    """Who drafts for the other seats: the pick model, or best by ADP."""
    if opponents == "model":
        return ModelDrafter(
            LivePredictor(world.model, world.adp, runs=1, max_rounds=None, team_range=None),
            world.players,
            rng,
        )
    return fallback


def _seats_with_keepers(
    world: World, advice_seats: Sequence[int], keepers: Sequence[Keeper]
) -> dict[int, SeatResult]:
    """A result for each advice seat, holding its keepers already."""
    seats = {seat: SeatResult(seat=seat) for seat in advice_seats}
    for keeper in keepers:
        seat = int(keeper.manager_id.removeprefix("m"))
        if seat in seats:
            seats[seat].picks.append((keeper.round or 0, world.players[keeper.player_platform_id]))
            seats[seat].keepers += 1
    return seats


def _choose(
    drafter: Drafter,
    fallback: AdpDrafter,
    engine: DraftEngine,
    clock: UpcomingPick,
    result: SeatResult | None,
    taken: set[str],
) -> PlayerRef:
    """The drafter's player, or the fallback's when the drafter fails or names a player
    already taken. ``result``: the advice seat's, which records why."""
    try:
        player = drafter.choose(engine, clock.manager_id)
    except Exception as error:
        if result is not None:
            result.error = f"pick {clock.pick_no}: {type(error).__name__}: {error}"
        player = fallback.choose(engine, clock.manager_id)
    if player.platform_id in taken:
        if result is not None:
            result.error = f"pick {clock.pick_no}: {player.name} was already taken"
        player = fallback.choose(engine, clock.manager_id)
    return player


def _pick_made(context: DraftContext, clock: UpcomingPick, player: PlayerRef) -> PickMade:
    """The event of ``player`` taken at the pick on the clock."""
    return PickMade(
        pick=DraftPick(
            platform=Platform.SLEEPER,
            draft_id=context.draft_id,
            pick_no=clock.pick_no,
            round=clock.round,
            round_pick=clock.round_pick,
            draft_slot=clock.slot,
            manager=context.manager(clock.manager_id),
            player=player,
            observed_at=_SEEN,
        )
    )
