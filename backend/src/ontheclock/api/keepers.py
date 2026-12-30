"""The keeper calculator (docs/KEEPERS.md). Read-only; it keeps nothing.

* ``POST /api/v1/keepers``: a league's format and the players it may keep, with what
  each costs; answers each one's surplus against the pick or price it costs and the
  best set to keep together.
* ``GET /api/v1/keepers/players?q=``: finds players by name for the page's list.
* ``GET /api/v1/keepers/sleeper/{league_id}?user=&roundsEarlier=``: reads a Sleeper
  keeper league: its format, the user's players and what each costs by the league's
  draft last season (``recommend/keeper_league.py``).
* ``GET /api/v1/keepers/sleeper/{league_id}/everyone?user=&roundsEarlier=&maxKeepers=``:
  whom each team will probably keep, and the best players back in the draft
  (``recommend/keepers_everyone.py``).

The league is described by its format alone (teams, lineup, scoring, bench): the
numbers come from the same projections and ADP lists as the draft advice.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Annotated, Literal, Self
from weakref import WeakValueDictionary

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import Field, model_validator

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.projections import listed_places
from ontheclock.api.league_names import team_names_of_league
from ontheclock.api.powerrank import get_store_of
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.shown_picks import Source, picks_source, rows_to_show
from ontheclock.api.transactions import EspnLeagueId, get_card_store_of
from ontheclock.api.turns import TooManyWaiting, Turns
from ontheclock.api.waivers import _caller_key, get_espn_news, get_espn_store_of, league_place
from ontheclock.domain.enums import DraftType, RosterSlot
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.recommend.keeper_league import (
    OMITTED,
    LeagueFormat,
    NotYourLeagueError,
    ReadCandidate,
    read_league,
)
from ontheclock.recommend.keepers import (
    MAX_BUDGET,
    MAX_CANDIDATES,
    MAX_KEEPERS,
    MAX_ROUNDS,
    MAX_TEAMS,
    KeeperCandidate,
    KeeperError,
    KeeperOption,
    KeeperPlan,
    KeeperSettings,
    KeepSet,
    plan_auction,
    plan_snake,
)
from ontheclock.recommend.keepers_espn import NoRulesError, espn_everyone
from ontheclock.recommend.keepers_everyone import (
    Ask,
    DynastyLeagueError,
    EveryoneRead,
    TeamRead,
    ask_of,
    back_in_the_draft,
    held_picks,
    likely,
    read_everyone,
)
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sanity.leagues import MAX_BENCH, League
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceNotSetUpError,
    AdviceService,
    Inputs,
    ProjectionsUnavailableError,
)
from ontheclock.sessions.sheet import SHEET_SLOTS, check_slots, quarterbacks_of
from ontheclock.usage.features import Feature, counts_as
from ontheclock.valuation.findings import Finding
from ontheclock.valuation.value import Baseline
from ontheclock.waivers.espn import EspnWaiverSnapshot

router = APIRouter(
    prefix="/api/v1",
    tags=["keepers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
MAX_FOUND = 12
MIN_SEARCH = 2
MAX_READ = MAX_CANDIDATES * 2
"""The most of a league roster's players the league read sends back."""
SleeperIdPath = Annotated[str, Path(pattern=r"^[0-9]{1,24}$")]


class KeeperLeague(DomainModel):
    """The league's format: enough to read its lineup, scoring and ADP list."""

    teams: int = Field(default=12, ge=2, le=MAX_TEAMS)
    lineup: Literal["1qb", "sf", "2qb"] = "1qb"
    scoring: Literal["ppr", "half", "std"] = "ppr"
    bench: int = Field(default=6, ge=0, le=30)
    flex: int = Field(default=1, ge=0, le=3)
    te_premium: float = Field(default=0.0, ge=0, le=2)
    kicker: bool = True
    draft_type: Literal["snake", "linear", "auction"] = "snake"
    reversal_round: int = Field(default=0, ge=0, le=MAX_ROUNDS)
    """A snake draft's third-round reversal round (0: none), as Sleeper sets it."""
    slot: int | None = Field(default=None, ge=1, le=MAX_TEAMS)
    """Your place in the first round of a snake draft (unknown: the middle)."""
    budget: int = Field(default=200, ge=1, le=MAX_BUDGET)
    """Each team's money in an auction."""
    max_keepers: int = Field(default=3, ge=1, le=MAX_KEEPERS)
    slots: dict[RosterSlot, Annotated[int, Field(ge=0, le=MAX_BENCH)]] | None = Field(
        default=None, max_length=len(SHEET_SLOTS)
    )
    """The league's own lineup and bench; ``lineup``, ``flex``, ``kicker`` and ``bench``
    are then ignored (``None``: the usual lineup built from them)."""
    pass_td: Literal[4, 6] = 4
    """Points for a passing touchdown."""

    @model_validator(mode="after")
    def _check_slots(self) -> Self:
        if self.slots is not None:
            check_slots(self.slots)
        return self


class KeeperRequest(DomainModel):
    league: KeeperLeague = Field(default_factory=KeeperLeague)
    candidates: list[KeeperCandidate] = Field(min_length=1, max_length=MAX_CANDIDATES * 2)


class KeeperPlanOut(DomainModel):
    unit: str
    options: list[KeeperOption]
    best: KeepSet
    others: list[KeepSet]
    left_out: list[str]
    season: str
    source: str | None = None
    """Whose projections the numbers come from."""
    stands_in_for: str | None = None
    unread: bool = False
    """With ``stands_in_for``: the newer season could not be read."""
    research: bool = False
    """Whether researched findings were applied on top of the projections."""
    rounds: int | None = None


class FoundPlayer(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None


def _league_of(league: KeeperLeague) -> League:
    try:
        return League(
            teams=league.teams,
            lineup=league.lineup if league.slots is None else quarterbacks_of(league.slots),
            scoring=league.scoring,
            bench=league.bench,
            te_premium=league.te_premium,
            kicker=league.kicker,
            flex=league.flex,
            slots=None
            if league.slots is None
            else tuple(sorted((s, n) for s, n in league.slots.items() if n)),
            pass_td=league.pass_td,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def get_advice(request: Request) -> AdviceService:
    service: AdviceService = request.app.state.advice
    return service


KEEPER_WAITING = 3
"""Calculations one account may have running or waiting."""


def _turns(request: Request) -> Turns:
    turns: Turns | None = getattr(request.app.state, "keeper_turns", None)
    if turns is None:
        turns = request.app.state.keeper_turns = Turns(at_once=2, per_account=KEEPER_WAITING)
    return turns


async def _inputs(advice: AdviceService) -> Inputs:
    try:
        return await advice.season_inputs()
    except AdviceNotSetUpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AdviceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ProjectionsUnavailableError as exc:
        raise HTTPException(
            status_code=503, detail=str(exc), headers={"Retry-After": "60"}
        ) from exc
    except AdviceBusyError as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "2"}) from exc


@router.post("/keepers", response_model=KeeperPlanOut)
@counts_as(Feature.KEEPERS)
async def keeper_plan(
    request: Request, body: KeeperRequest, advice: Annotated[AdviceService, Depends(get_advice)]
) -> KeeperPlanOut:
    """Which of these players to keep: each one's surplus (what he brings over the pick
    or the money he costs) and the best set together. Snake players cost a round,
    auction players a price."""
    inputs = await _inputs(advice)
    format_ = body.league
    league = _league_of(format_)
    board = inputs.store.board(inputs.payload, league.scoring_settings)
    if not board.baselines:
        raise HTTPException(status_code=409, detail="there are no projections to compare on yet")
    places = {
        f"sleeper:{pid}": place
        for pid, place in listed_places(inputs.payload.rows, league.adp_key).items()
    }
    findings = inputs.researched.findings if inputs.researched is not None else ()
    settings = KeeperSettings(max_keepers=format_.max_keepers)
    # Candidates arrive as Sleeper ids; baselines are keyed by player key.
    candidates = [c.model_copy(update={"player_id": _key(c.player_id)}) for c in body.candidates]
    try:
        plan = await _turns(request).run(
            _caller_key(request),
            _run,
            format_,
            league,
            candidates,
            board.baselines,
            places,
            findings,
            settings,
        )
    except TooManyWaiting:
        raise HTTPException(
            status_code=429,
            detail="You have several keeper calculations going already. Try again in a moment.",
            headers={"Retry-After": "5"},
        ) from None
    except KeeperError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return KeeperPlanOut(
        unit=plan.unit,
        options=[_plain(o) for o in plan.options],
        best=_plain_set(plan.best),
        others=[_plain_set(s) for s in plan.others],
        left_out=[_plain_text(t) for t in plan.left_out],
        season=inputs.payload.season,
        source=board.source,
        stands_in_for=(
            inputs.payload.season if inputs.payload.season != advice.upcoming_season() else None
        ),
        unread=inputs.payload.unread,
        research=inputs.researched is not None and bool(inputs.researched.findings),
        rounds=league.rounds if format_.draft_type != "auction" else None,
    )


def _key(player_id: str) -> str:
    return player_id if player_id.startswith("sleeper:") else f"sleeper:{player_id}"


def _plain(option: KeeperOption) -> KeeperOption:
    return option.model_copy(update={"player_id": option.player_id.removeprefix("sleeper:")})


def _plain_set(keep: KeepSet) -> KeepSet:
    return KeepSet(players=tuple(p.removeprefix("sleeper:") for p in keep.players), gain=keep.gain)


def _plain_text(text: str) -> str:
    return text.removeprefix("sleeper:")


def _run(
    format_: KeeperLeague,
    league: League,
    candidates: list[KeeperCandidate],
    baselines: Sequence[Baseline],
    places: dict[str, float],
    findings: Sequence[Finding],
    settings: KeeperSettings,
    picks: Mapping[int, int] | None = None,
    kept: Sequence[str] = (),
) -> KeeperPlan:
    if format_.draft_type == "auction":
        return plan_auction(
            candidates,
            baselines,
            league.roster,
            teams=format_.teams,
            budget=format_.budget,
            places=places,
            findings=findings,
            settings=settings,
            kept=kept,
        )
    return plan_snake(
        candidates,
        baselines,
        league.roster,
        teams=format_.teams,
        rounds=min(league.rounds, MAX_ROUNDS),
        slot=format_.slot,
        places=places,
        findings=findings,
        settings=settings,
        draft_type=DraftType.LINEAR if format_.draft_type == "linear" else DraftType.SNAKE,
        reversal_round=format_.reversal_round,
        picks=picks,
        kept=kept,
    )


@router.get("/keepers/players", response_model=list[FoundPlayer])
@counts_as(Feature.KEEPERS)
async def find_players(
    q: Annotated[str, Query(min_length=MIN_SEARCH, max_length=40)],
    advice: Annotated[AdviceService, Depends(get_advice)],
) -> list[FoundPlayer]:
    """Players whose name has ``q`` in it, the most projected first."""
    inputs = await _inputs(advice)
    board = inputs.store.board(inputs.payload, League().scoring_settings)
    needle = q.strip().lower()
    found = [b for b in board.baselines if needle in b.name.lower()]
    found.sort(key=lambda b: (-b.points, b.name))
    return [
        FoundPlayer(
            player_id=b.player_id.removeprefix("sleeper:"),
            name=b.name,
            position=b.position.value if b.position else None,
            team=b.nfl_team,
        )
        for b in found[:MAX_FOUND]
    ]


class ReadPlayer(DomainModel):
    """One of your players as read from the league, with what he would cost."""

    player_id: str
    name: str | None
    position: str | None
    team: str | None
    points: float | None
    """This season's projected points in the league's scoring (``None``: not projected)."""
    round: int | None = None
    price: int | None = None
    drafted: bool
    """Whether he was drafted last season; a player who wasn't has no cost filled in."""


class LeagueReadOut(DomainModel):
    league: LeagueFormat
    league_name: str | None = None
    """The league's name on Sleeper (``None``: it has none)."""
    players: list[ReadPlayer]
    """Your players, the most projected first (at most :data:`MAX_READ`)."""
    cost_season: str | None
    """The season of the draft the costs come from (``None``: no finished draft found)."""
    rounds_earlier: int


def get_sleeper_client(request: Request) -> SleeperClient:
    client: SleeperClient = request.app.state.sleeper_client
    return client


@contextmanager
def _sleeper_problems() -> Iterator[None]:
    """A Sleeper league read's failures, as the page is told them."""
    try:
        yield
    except NotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail="That Sleeper league or username wasn't found. Check the link and the name.",
        ) from exc
    except NotYourLeagueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail=f"Unexpected data from Sleeper: {exc}") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail=f"Sleeper is unavailable: {exc}") from exc


@router.get(
    "/keepers/sleeper/{league_id}",
    response_model=LeagueReadOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.KEEPERS)
async def read_sleeper_league(
    league_id: SleeperIdPath,
    user: Annotated[str, Query(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_]+$")],
    advice: Annotated[AdviceService, Depends(get_advice)],
    client: Annotated[SleeperClient, Depends(get_sleeper_client)],
    rounds_earlier: Annotated[int, Query(alias="roundsEarlier", ge=0, le=5)] = 0,
) -> LeagueReadOut:
    """A Sleeper keeper league read for the calculator: its format, your players and
    each one's cost by the rule most leagues use (last season's round, less
    ``roundsEarlier``; last season's price in an auction). Nothing is kept."""
    with _sleeper_problems():
        read = await read_league(client, league_id, user, rounds_earlier)
    return LeagueReadOut(
        league=read.format,
        league_name=read.name,
        players=await read_players(advice, read.format, read.candidates),
        cost_season=read.cost_season,
        rounds_earlier=read.rounds_earlier,
    )


async def read_players(
    advice: AdviceService, fmt: LeagueFormat, candidates: Sequence[ReadCandidate]
) -> list[ReadPlayer]:
    """A league's players with this season's numbers in its scoring, best first."""
    inputs = await _inputs(advice)
    league = _league_of(
        KeeperLeague(
            teams=fmt.teams,
            lineup=fmt.lineup,
            scoring=fmt.scoring,
            bench=fmt.bench,
            flex=fmt.flex,
            te_premium=fmt.te_premium,
            kicker=fmt.kicker,
        )
    )
    board = inputs.store.board(inputs.payload, league.scoring_settings)
    known = {b.player_id.removeprefix("sleeper:"): b for b in board.baselines}
    players = []
    for candidate in candidates:
        found = known.get(candidate.player_id)
        players.append(
            ReadPlayer(
                player_id=candidate.player_id,
                name=found.name if found else None,
                position=found.position.value if found and found.position else None,
                team=found.nfl_team if found else None,
                points=round(found.points, 1) if found else None,
                round=candidate.round,
                price=candidate.price,
                drafted=candidate.drafted,
            )
        )
    players.sort(key=lambda p: -(p.points if p.points is not None else -1.0))
    return players[:MAX_READ]


BACK_IN = 20
"""Players shown as back in the draft."""
GUESS_SECONDS = 3600.0
"""How long one team's best set is kept."""
MOST_GUESSES = 2000


class KeptPlayer(DomainModel):
    player_id: str
    name: str | None
    position: str | None = None
    team: str | None = None
    round: int | None = None
    price: int | None = None
    named: bool
    """Named as a keeper on Sleeper."""
    likely: Literal["likely", "maybe"] | None = None
    """How clear our guess is (``None`` for a named player)."""


class TeamGuess(DomainModel):
    name: str
    """The team's name on Sleeper: other people's text."""
    mine: bool
    keepers: list[KeptPlayer]
    """The named players first, then our guess by what each is worth keeping."""
    no_cost: int
    """Players nobody drafted last season: no cost, so not guessed."""


class BackPlayer(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    pick: int | None
    """His usual pick: his place on the ADP list of the league's format, as the caller may
    see it (#2918); ``None``: not on that list."""


class EveryoneOut(DomainModel):
    league_name: str | None
    draft_type: Literal["snake", "linear", "auction"]
    max_keepers: int | None
    """The most each team may keep, as used; ``None``: the league doesn't say and none
    was given, so nothing is guessed yet."""
    final: bool
    """The draft has started: only the named keepers are shown."""
    cost_season: str | None
    rounds_earlier: int
    teams: list[TeamGuess]
    back: list[BackPlayer]
    picks_from: Source = "sleeper"
    """Whose average picks ``back`` holds."""
    unmatched: int = Field(default=0, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """ESPN: rostered players we couldn't match, left out (left out when none)."""


class _Guesses:
    """Each team's best set for an hour, and one worker a league at a time: two people
    of one league work it out once, and one who leaves stops after the team under way
    (what was done is kept for the next who asks)."""

    def __init__(self) -> None:
        self._kept: dict[str, tuple[float, KeeperPlan | None]] = {}
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    def lock(self, league_id: str) -> asyncio.Lock:
        lock = self._locks.get(league_id)
        if lock is None:
            lock = self._locks[league_id] = asyncio.Lock()
        return lock

    def get(self, key: str) -> tuple[KeeperPlan | None] | None:
        found = self._kept.get(key)
        if found is None or found[0] < time.monotonic():
            return None
        return (found[1],)

    def put(self, key: str, plan: KeeperPlan | None) -> None:
        self._kept.pop(key, None)
        self._kept[key] = (time.monotonic() + GUESS_SECONDS, plan)
        while len(self._kept) > MOST_GUESSES:
            del self._kept[next(iter(self._kept))]


def _guesses(request: Request) -> _Guesses:
    guesses: _Guesses | None = getattr(request.app.state, "keeper_guesses", None)
    if guesses is None:
        guesses = request.app.state.keeper_guesses = _Guesses()
    return guesses


class _Table:
    """What every team of one league is worked out on."""

    def __init__(self, read: EveryoneRead, inputs: Inputs, most: int) -> None:
        fmt = read.format
        self.read = read
        self.format = KeeperLeague(
            teams=fmt.teams,
            lineup=fmt.lineup,
            scoring=fmt.scoring,
            bench=fmt.bench,
            flex=fmt.flex,
            te_premium=fmt.te_premium,
            kicker=fmt.kicker,
            draft_type=fmt.draft_type,
            reversal_round=fmt.reversal_round,
            budget=fmt.budget,
            max_keepers=most,
            slots=fmt.slots or None,
            pass_td=6 if (fmt.pass_td or 4) >= 6 else 4,
        )
        self.payload = inputs.payload
        self.league = _league_of(self.format)
        self.auction = fmt.draft_type == "auction"
        self.rounds = min(self.league.rounds, MAX_ROUNDS)
        board = inputs.store.board(inputs.payload, self.league.scoring_settings)
        self.baselines = board.baselines
        self.known = {
            b.player_id.removeprefix("sleeper:"): b for b in board.baselines if b.position
        }
        self.points = {p: b.points for p, b in self.known.items()}
        self.places = {
            str(p): place
            for p, place in listed_places(inputs.payload.rows, self.league.adp_key).items()
        }
        self.findings = inputs.researched.findings if inputs.researched is not None else ()
        self.season = f"{inputs.payload.season} {board.source}"


async def _plan_of(request: Request, table: _Table, team: TeamRead, ask: Ask) -> KeeperPlan | None:
    """The team's best set (kept an hour); ``None`` when it can't be worked out."""
    picks = (
        None if table.auction else held_picks(table.read, team, table.rounds, table.format.teams)
    )
    slot = team.slot if team.slot is not None and team.slot <= table.format.teams else None
    format_ = table.format.model_copy(update={"slot": slot, "max_keepers": ask.most})
    key = repr((table.season, format_, ask, picks and sorted(picks.items())))
    guesses = _guesses(request)
    if (found := guesses.get(key)) is not None:
        return found[0]
    if await request.is_disconnected():
        raise HTTPException(status_code=499, detail="The page was left.")
    try:
        plan = await _turns(request).run(
            _caller_key(request),
            _run,
            format_,
            table.league,
            [c.model_copy(update={"player_id": _key(c.player_id)}) for c in ask.candidates],
            table.baselines,
            {_key(p): place for p, place in table.places.items()},
            table.findings,
            KeeperSettings(max_keepers=ask.most),
            picks,
            tuple(_key(p) for p in ask.kept),
        )
    except KeeperError:
        plan = None
    guesses.put(key, plan)
    return plan


def _kept_player(table: _Table, team: TeamRead, player_id: str, gain: float | None) -> KeptPlayer:
    cost = next((c for c in team.candidates if c.player_id == player_id), None)
    found = table.known.get(player_id)
    named = player_id in team.named
    return KeptPlayer(
        player_id=player_id,
        name=found.name if found else None,
        position=found.position.value if found and found.position else None,
        team=found.nfl_team if found else None,
        round=None if table.auction or cost is None else cost.round,
        price=cost.price if table.auction and cost is not None else None,
        named=named,
        likely=None if named or gain is None else likely(gain, table.auction),
    )


async def _team_guess(request: Request, table: _Table, team: TeamRead) -> TeamGuess:
    gains: dict[str, float] = {}
    if not table.read.final:
        ask = ask_of(
            team,
            table.points,
            auction=table.auction,
            rounds=table.rounds,
            most=table.format.max_keepers,
        )
        plan = None if ask is None else await _plan_of(request, table, team, ask)
        if plan is not None:
            gains = {_plain_text(o.player_id): o.gain for o in plan.options if o.keep}
    guessed = sorted((p for p in gains if p not in team.named), key=lambda p: (-gains[p], p))
    return TeamGuess(
        name=team.name,
        mine=team.mine,
        keepers=[_kept_player(table, team, p, gains.get(p)) for p in (*team.named, *guessed)],
        no_cost=sum(not c.drafted for c in team.candidates),
    )


async def _back(request: Request, table: _Table, teams: Sequence[TeamGuess]) -> list[BackPlayer]:
    """Who comes back, by the list the keepers were worked out with; the pick beside each
    is the caller's own list's."""
    field = table.league.adp_key
    rows = await rows_to_show(request, table.payload.season, table.payload.rows, (field,))
    shown = listed_places(rows, field)
    kept = {p.player_id for team in teams for p in team.keepers}
    return [
        BackPlayer(
            player_id=p,
            name=table.known[p].name,
            position=position.value if (position := table.known[p].position) else None,
            team=table.known[p].nfl_team,
            pick=max(1, round(shown[p])) if p in shown else None,
        )
        for p, _ in back_in_the_draft(table.places, table.known, kept, BACK_IN)
    ]


@router.get(
    "/keepers/sleeper/{league_id}/everyone",
    response_model=EveryoneOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.KEEPERS)
async def everyone_keeps(
    request: Request,
    league_id: SleeperIdPath,
    user: Annotated[str, Query(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_]+$")],
    advice: Annotated[AdviceService, Depends(get_advice)],
    client: Annotated[SleeperClient, Depends(get_sleeper_client)],
    rounds_earlier: Annotated[int, Query(alias="roundsEarlier", ge=0, le=5)] = 0,
    max_keepers: Annotated[int | None, Query(alias="maxKeepers", ge=1, le=MAX_KEEPERS)] = None,
) -> EveryoneOut:
    """Whom each team of a Sleeper keeper league will probably keep, and the best
    players who come back into the draft. A guess, by the calculation the page makes for
    your own team, with one rule for the costs for every team."""
    try:
        with _sleeper_problems():
            read = await read_everyone(client, league_id, user, rounds_earlier)
    except DynastyLeagueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return await _everyone(request, advice, read, league_id, max_keepers, rounds_earlier)


async def _everyone(
    request: Request,
    advice: AdviceService,
    read: EveryoneRead,
    key: str,
    max_keepers: int | None,
    rounds_earlier: int,
) -> EveryoneOut:
    """``key``: names the league, so one of its askers works it out at a time."""
    most = max_keepers or read.format.max_keepers
    out = EveryoneOut(
        league_name=read.name,
        draft_type=read.format.draft_type,
        max_keepers=most,
        final=read.final,
        cost_season=read.cost_season,
        rounds_earlier=rounds_earlier,
        teams=[],
        back=[],
    )
    if most is None and not read.final:
        return out
    inputs = await _inputs(advice)
    table = _Table(read, inputs, most or MAX_KEEPERS)
    async with _guesses(request).lock(key):
        teams = [await _team_guess(request, table, team) for team in read.teams]
    back = await _back(request, table, teams)
    return out.model_copy(
        update={"teams": teams, "back": back, "picks_from": picks_source(request)}
    )


NO_ESPN_READ = "No ESPN read of this league yet: open it on ESPN with the extension."
NO_ESPN_DRAFT = "No past draft read yet: open the league's history on ESPN with the extension."
NOT_KEEPER = "This league keeps no players, as ESPN tells it."
NO_RULES = "ESPN didn't send this league's scoring. Update the extension and open the league."


@router.get(
    "/keepers/espn/{league_id}/everyone",
    response_model=EveryoneOut,
    dependencies=[restored(Kind.HISTORY, Kind.WAIVERS), Depends(league_place)],
)
@counts_as(Feature.KEEPERS)
async def espn_everyone_keeps(
    request: Request,
    league_id: EspnLeagueId,
    advice: Annotated[AdviceService, Depends(get_advice)],
    rounds_earlier: Annotated[int, Query(alias="roundsEarlier", ge=0, le=5)] = 0,
    max_keepers: Annotated[int | None, Query(alias="maxKeepers", ge=1, le=MAX_KEEPERS)] = None,
) -> EveryoneOut:
    """The same for an ESPN keeper league, from what the extension sent: the rosters of its
    last read and the costs from the last finished draft. Nothing is kept."""
    caller = _caller_key(request)
    kept = get_espn_store_of(request.app).get(caller, league_id)
    sent = b"" if kept is None else kept.sent()
    if not sent:
        raise HTTPException(status_code=404, detail=NO_ESPN_READ)
    card = get_card_store_of(request.app).get(caller, league_id)
    draft = None if card is None else card.picks
    if draft is None:
        raise HTTPException(status_code=404, detail=NO_ESPN_DRAFT)
    snapshot = EspnWaiverSnapshot.model_validate_json(sent)
    shape = kept.shape if kept is not None else None
    keepers = None if shape is None else shape.keepers
    if keepers is None:
        history = get_store_of(request.app).get(caller, league_id)
        keepers = None if history is None else history.keepers
    if keepers == 0:
        raise HTTPException(status_code=422, detail=NOT_KEEPER)
    news = get_espn_news(request.app)
    index = None if news is None else await news.player_index()
    if index is None:
        raise HTTPException(status_code=503, detail="Player names couldn't be read. Try again.")
    try:
        found = espn_everyone(
            snapshot,
            draft,
            index,
            team_names_of_league(request.app, caller, league_id),
            keepers=keepers,
            drafted=None if shape is None else shape.drafted,
            name=None if shape is None else shape.name,
            rounds_earlier=rounds_earlier,
        )
    except NoRulesError as exc:
        raise HTTPException(status_code=422, detail=NO_RULES) from exc
    out = await _everyone(
        request, advice, found.read, f"espn:{caller}:{league_id}", max_keepers, rounds_earlier
    )
    return out.model_copy(update={"unmatched": found.unmatched})
