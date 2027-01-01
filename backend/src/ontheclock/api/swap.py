"""Two questions about named players in one league, answered with the waiver page's own
numbers (:mod:`ontheclock.waivers.swap`). Read-only: nothing is claimed or dropped.

* ``GET /api/v1/sleeper/leagues/{league_id}/swap?user=&add=&drop=`` and
  ``GET /api/v1/espn/leagues/{league_id}/swap?add=&drop=``: what adding one player (and
  dropping another) is worth to the team, and whether the league allows it.
* ``GET /api/v1/sleeper/leagues/{league_id}/player?user=&name=`` and
  ``GET /api/v1/espn/leagues/{league_id}/player?name=``: one player's status here and
  what he is expected to score this week and in the weeks the page counts.

* ``GET /api/v1/sleeper/leagues/{league_id}/free?user=&position=`` and
  ``GET /api/v1/espn/leagues/{league_id}/free?position=``: the league's best free players
  to browse, each with what adding him is worth to the team
  (:mod:`ontheclock.waivers.free_list`).

* ``GET /api/v1/sleeper/leagues/{league_id}/drops?user=&add=`` and
  ``GET /api/v1/espn/leagues/{league_id}/drops?add=``: what adding one player is worth
  with each player of the roster dropped in turn (:mod:`ontheclock.waivers.drop_choices`).

A player is an id or a name; a name that fits two players is a 422 with both."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request
from pydantic import Field

from ontheclock.adapters.errors import (
    AdapterError,
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.espn.mapping import defense_team
from ontheclock.api.lineup import OMITTED
from ontheclock.api.meets import MeetsOut, meets_field, meets_of, with_meets
from ontheclock.api.ownership import owned_now
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import (
    WEEK_ONE,
    AddState,
    EspnLeagueId,
    Lines,
    WaiverPlayer,
    _caller_key,
    _settled,
    before_week_one,
    current_league,
    get_waivers,
    last_read_of,
    league_place,
    waiver_player,
    with_shown,
)
from ontheclock.domain.enums import Position
from ontheclock.domain.models import DomainModel
from ontheclock.features import STAND_IN, feature_on
from ontheclock.league_copies import Kind, restored
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.drop_choices import DropChoice, DropChoices, drop_choices
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.espn_news import sleeper_id
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.free_list import FreeList, FreePlayer, GameState, free_players
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import GameLines, WeekLines
from ontheclock.waivers.service import LeagueNotReadyError, WaiverService
from ontheclock.waivers.swap import (
    Context,
    Look,
    PlayerAmbiguousError,
    PlayerNotFoundError,
    Swap,
    find,
    look,
    swap,
)
from ontheclock.waivers.swap_espn import kept_context
from ontheclock.waivers.swap_sleeper import SwapReads

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

PlayerQuery = Annotated[str, Query(min_length=1, max_length=80)]
DropQuery = Annotated[str | None, Query(min_length=1, max_length=80)]
Basis = Literal["helper", "guillotine"]


class SwapAnswer(DomainModel):
    week: int
    weeks: int
    """How many weeks ``gain`` counts, this one weighing most (as a move on the Waivers
    page's)."""
    basis: Basis
    """``helper``: priced as the Waivers page prices a move. ``guillotine``: an ESPN
    Knockout league's own rule."""
    allowed: bool
    reasons: list[str]
    """Why the swap can't be made; empty when it can."""
    notes: list[str]
    add: WaiverPlayer
    drop: WaiverPlayer | None
    drop_chosen: bool
    """``drop`` was picked (the page's drop for ``add``) because none was asked for."""
    free: bool
    """Nobody in this league has ``add``."""
    owner: str | None
    """The team that has him, by the name its manager gave it."""
    addable: AddState | None
    gain: float | None
    """Expected points the swap adds over ``weeks`` weeks; ``None`` when no number can be
    given (he is already yours, or unknown)."""
    gain_this_week: float | None
    floor: float | None
    """What a move must gain for the Waivers page to suggest it."""
    clears_floor: bool | None
    best_drop: WaiverPlayer | None
    """Who the page would drop for ``add``; ``None``: nobody has to go."""
    best_drop_gain: float | None
    to_ir: WaiverPlayer | None
    """Who goes to an open IR slot to make room, in place of a drop."""
    over_limit: int | None
    this_week_source: str
    later_weeks_source: str
    projections_at: datetime | None
    """When the projections behind these numbers were read."""

    @classmethod
    def of(cls, answer: Swap, read_at: datetime | None) -> SwapAnswer:
        return cls(
            week=answer.week,
            weeks=answer.weeks,
            basis=answer.basis,
            allowed=answer.allowed,
            reasons=list(answer.reasons),
            notes=list(answer.notes),
            add=waiver_player(answer.add),
            drop=None if answer.drop is None else waiver_player(answer.drop),
            drop_chosen=answer.drop_chosen,
            free=answer.free,
            owner=answer.owner,
            addable=None if answer.addable is None else answer.addable.value,
            gain=_round(answer.gain),
            gain_this_week=_round(answer.gain_this_week),
            floor=_round(answer.floor),
            clears_floor=answer.clears_floor,
            best_drop=None if answer.best_drop is None else waiver_player(answer.best_drop),
            best_drop_gain=_round(answer.best_drop_gain),
            to_ir=None if answer.to_ir is None else waiver_player(answer.to_ir),
            over_limit=answer.over_limit,
            this_week_source=answer.sources[0],
            later_weeks_source=answer.sources[1],
            projections_at=read_at,
        )


class WeekPoints(DomainModel):
    week: int
    points: float


class PlayerAnswer(DomainModel):
    week: int
    player: WaiverPlayer
    status: Literal["yours", "free", "taken"]
    in_reserve: bool
    """He is on your team, in an IR or taxi slot."""
    owner: str | None
    addable: AddState | None
    weeks: list[WeekPoints]
    """Expected points this week and in each later week the Waivers page counts: ruled out
    or on a bye is 0."""
    this_week_source: str
    later_weeks_source: str
    notes: list[str]
    projections_at: datetime | None

    @classmethod
    def of(cls, answer: Look, read_at: datetime | None) -> PlayerAnswer:
        return cls(
            week=answer.week,
            player=waiver_player(answer.player),
            status=answer.status,
            in_reserve=answer.in_reserve,
            owner=answer.owner,
            addable=None if answer.addable is None else answer.addable.value,
            weeks=[WeekPoints(week=w, points=round(p, 1)) for w, p in answer.weeks],
            this_week_source=answer.sources[0],
            later_weeks_source=answer.sources[1],
            notes=list(answer.notes),
            projections_at=read_at,
        )


FreePosition = Literal["QB", "RB", "WR", "TE", "K", "DEF"]
PositionQuery = Annotated[FreePosition | None, Query(description="Leave out for a few of each")]


class FreePlayerOut(DomainModel):
    player: WaiverPlayer
    this_week: float
    """What the Waivers page counts him for this week (0 on a bye or ruled out)."""
    ahead: float
    """The same over the ``weeks`` of the answer."""
    addable: AddState | None
    gain: float | None
    """Expected points adding him adds to your team over those weeks, ``drop`` gone;
    ``None`` when the league doesn't allow the move or no number can be given."""
    drop: WaiverPlayer | None
    """Who the page would drop for him; ``None``: nobody has to go."""
    to_ir: WaiverPlayer | None
    clears_floor: bool | None
    """The gain is enough for the Waivers page to suggest the move."""
    kickoff: datetime | None
    """His game this week; ``None`` on a bye or with no schedule."""
    state: GameState
    """``ahead``: still to play; ``started``: kicked off; ``bye``; ``unknown``: no
    schedule to say."""
    owned: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The percent of Sleeper leagues where somebody has him; left out when not listed."""
    started: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The percent of Sleeper leagues that start him this week."""
    meets: MeetsOut | None = meets_field()
    """Whom he plays this week."""

    @classmethod
    def of(cls, row: FreePlayer) -> FreePlayerOut:
        return cls(
            player=waiver_player(row.player),
            this_week=round(row.this_week, 1),
            ahead=round(row.ahead, 1),
            addable=None if row.addable is None else row.addable.value,
            gain=_round(row.gain),
            drop=None if row.drop is None else waiver_player(row.drop),
            to_ir=None if row.to_ir is None else waiver_player(row.to_ir),
            clears_floor=row.clears_floor,
            kickoff=row.kickoff,
            state=row.state,
        )


class SidePlayerOut(DomainModel):
    """A player in the free list's numbers, to set yours beside the free ones."""

    player: WaiverPlayer
    ahead: float
    """Expected points over the ``weeks`` of the answer."""
    state: GameState
    reserve: bool
    """In one of your IR or taxi slots."""

    @classmethod
    def of(cls, row: FreePlayer) -> SidePlayerOut:
        return cls(
            player=waiver_player(row.player),
            ahead=round(row.ahead, 1),
            state=row.state,
            reserve=row.reserve,
        )


class FreePlayersAnswer(DomainModel):
    week: int
    weeks: int
    """How many weeks ``ahead`` and ``gain`` count, this one included."""
    position: FreePosition | None
    players: list[FreePlayerOut]
    """Who helps your team most first, then by expected points."""
    positions: list[FreePosition]
    """The positions with a free player to list."""
    projections_at: datetime | None
    in_play: bool
    """Some of this week's games have kicked off and some have not."""
    mine: list[SidePlayerOut] = Field(
        default_factory=list, exclude_if=lambda v: not v, json_schema_extra=OMITTED
    )
    """Your own players; empty when a position was asked for."""
    best: list[SidePlayerOut] = Field(
        default_factory=list, exclude_if=lambda v: not v, json_schema_extra=OMITTED
    )
    """The best free players at your positions, by this week and by ``weeks``."""

    @classmethod
    def of(cls, answer: FreeList, read_at: datetime | None) -> FreePlayersAnswer:
        return cls(
            week=answer.week,
            weeks=answer.weeks,
            position=None if answer.position is None else _free_position(answer.position),
            players=[FreePlayerOut.of(row) for row in answer.players],
            positions=[_free_position(position) for position in answer.positions],
            projections_at=read_at,
            in_play=answer.in_play,
            mine=[SidePlayerOut.of(row) for row in answer.mine],
            best=[SidePlayerOut.of(row) for row in answer.best],
        )


class DropChoiceOut(DomainModel):
    player: WaiverPlayer
    gain: float | None
    """Expected points the add brings with him dropped, over the ``weeks`` of the answer;
    ``None`` when he can't be dropped for this player."""
    reason: str | None
    """Why he can't be dropped; ``None`` when he can."""
    pages: bool
    """He is the drop the Waivers page itself would choose."""

    @classmethod
    def of(cls, choice: DropChoice) -> DropChoiceOut:
        return cls(
            player=waiver_player(choice.player),
            gain=_round(choice.gain),
            reason=choice.reason,
            pages=choice.pages,
        )


class DropChoicesAnswer(DomainModel):
    add: WaiverPlayer
    week: int
    weeks: int
    """How many weeks each ``gain`` counts, this one included."""
    reasons: list[str]
    """Why there are no choices at all (he can't be added to this team)."""
    choices: list[DropChoiceOut]
    """Everyone on the roster: who costs least to drop first, those who can't go last."""
    projections_at: datetime | None

    @classmethod
    def of(cls, answer: DropChoices, read_at: datetime | None) -> DropChoicesAnswer:
        return cls(
            add=waiver_player(answer.add),
            week=answer.week,
            weeks=answer.weeks,
            reasons=list(answer.reasons),
            choices=[DropChoiceOut.of(choice) for choice in answer.choices],
            projections_at=read_at,
        )


def _free_position(position: Position) -> FreePosition:
    name: FreePosition = position.value  # type: ignore[assignment]
    return name


def _free_of(
    context: Context, position: FreePosition | None, games: WeekLines | None, now: datetime
) -> FreePlayersAnswer:
    asked = None if position is None else Position(position)
    found = free_players(context, asked, games=games, now=now)
    return FreePlayersAnswer.of(found, context.read_at)


async def _free_in_turn(
    request: Request,
    context: Context,
    position: FreePosition | None,
    lines: GameLines,
    season: int | None,
) -> FreePlayersAnswer:
    """The list priced on a thread, in the caller's turn: pricing a page of players takes
    a fifth of a second and more, which no other request should wait for (a 429 when the
    account has too many calculations waiting)."""
    games = None if season is None else await lines.week(season, context.view.week)
    answer = await turns_of(request.app).run(
        _caller_key(request), _free_of, context, position, games, lines.now()
    )
    return with_meets(answer, meets_of(games))


def _drops_of(context: Context, add: LivePlayer) -> DropChoicesAnswer:
    return DropChoicesAnswer.of(drop_choices(context, add), context.read_at)


async def _drops_in_turn(request: Request, context: Context, add: str) -> DropChoicesAnswer:
    """The choices priced on a thread, in the caller's turn (as the free list is). Who
    ``add`` means is settled first, so a name nobody has is answered at once."""
    player = _found(context, add)
    return await turns_of(request.app).run(_caller_key(request), _drops_of, context, player)


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def _found(context: Context, query: str) -> LivePlayer:
    """The player ``query`` means: 404 for nobody, 422 with the choices for several."""
    try:
        return find(context.players, query)
    except PlayerNotFoundError:
        raise HTTPException(
            status_code=404, detail=f"No player in this league's numbers matches {query!r}."
        ) from None
    except PlayerAmbiguousError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "message": f"{query!r} fits more than one player: ask again with his id.",
                "choices": [
                    {
                        "playerId": p.player_id,
                        "name": p.name,
                        "position": None if p.position is None else p.position.value,
                        "team": p.team,
                    }
                    for p in exc.choices
                ],
            },
        ) from None


def _swap_of(context: Context, add: LivePlayer, drop: LivePlayer | None) -> SwapAnswer:
    return SwapAnswer.of(swap(context, add, drop), context.read_at)


async def _swap_in_turn(
    request: Request, context: Context, add: str, drop: str | None
) -> SwapAnswer:
    """The swap priced on a thread, in the caller's turn (as the free list is). Who the
    names mean is settled first, so a name nobody has is answered at once."""
    added = _found(context, add)
    dropped = None if drop is None else _found(context, drop)
    return await turns_of(request.app).run(_caller_key(request), _swap_of, context, added, dropped)


def _look_of(context: Context, player: LivePlayer) -> PlayerAnswer:
    return PlayerAnswer.of(look(context, player), context.read_at)


async def _look_in_turn(request: Request, context: Context, name: str) -> PlayerAnswer:
    """One player's answer worked out as :func:`_swap_in_turn` works out a swap."""
    player = _found(context, name)
    return await turns_of(request.app).run(_caller_key(request), _look_of, context, player)


async def _as_pages_print[Printed: DomainModel](
    request: Request,
    service: WaiverService,
    league_id: str,
    context: Context,
    lines: Lines,
    answer: Printed,
) -> Printed:
    """``answer`` with the number the pages print for this week beside the one the advice
    uses, where they differ (issue #1470)."""
    shown = await service.shown_numbers(
        league_id,
        context.season,
        context.view.week,
        lines=lines,
        owner=feature_on(request, STAND_IN),
    )
    return with_shown(answer, shown)


async def _with_owned(
    request: Request,
    service: WaiverService,
    answer: FreePlayersAnswer,
    keys: Mapping[str, str],
) -> FreePlayersAnswer:
    """``answer`` with each player's ownership, found by ``keys`` (his id in the answer to
    Sleeper's number)."""
    owned = await owned_now(request.app, service, keys.values())
    if not owned:
        return answer
    players = [
        row
        if (found := owned.get(keys.get(row.player.player_id, ""))) is None
        else row.model_copy(update={"owned": found.owned, "started": found.started})
        for row in answer.players
    ]
    return answer.model_copy(update={"players": players})


async def sleeper_key(request: Request, player: Any) -> str | None:
    """The id Sleeper knows an ESPN league's player by; ``None`` without a sure match."""
    key = defense_team(player.id)
    if key is None:
        advice = getattr(request.app.state, "advice", None)
        index = None if advice is None else await advice.players.index()
        key = None if index is None else sleeper_id(player, index)
    return key


async def _espn_owner_keys(
    request: Request, league_id: str, answer: FreePlayersAnswer
) -> dict[str, str]:
    """Sleeper's number for each player of an ESPN league's free list that has a sure one."""
    _, snapshot = await _espn_kept(request, league_id)
    listed = {row.player.player_id for row in answer.players}
    keys: dict[str, str] = {}
    try:
        for player in snapshot.players:
            if str(player.id) in listed and (key := await sleeper_key(request, player)):
                keys[str(player.id)] = key
    except (AdapterError, ValueError) as exc:
        _log.warning("ownership: ESPN players couldn't be matched (%s)", type(exc).__name__)
    return keys


def get_swap_reads(request: Request) -> SwapReads:
    return swap_reads_of(request.app)


def swap_reads_of(app: FastAPI) -> SwapReads:
    reads: SwapReads | None = getattr(app.state, "swap_reads", None)
    if reads is None:
        reads = app.state.swap_reads = SwapReads()
    return reads


@contextmanager
def _sleeper_errors() -> Iterator[None]:
    """The answers the Waivers route gives for the same failures."""
    try:
        yield
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LeagueNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


SleeperUser = Annotated[str, Query(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username")]
SleeperLeagueId = Annotated[str, Path(pattern=r"^\d{1,25}$")]


async def _sleeper(
    request: Request,
    league_id: str,
    user: str,
    service: WaiverService,
    lines: Lines,
    reads: SwapReads,
) -> Context:
    with _sleeper_errors():
        return await reads.context(
            service, league_id, user, lines=lines, owner=feature_on(request, STAND_IN)
        )


@router.get(
    "/sleeper/leagues/{league_id}/swap",
    response_model=SwapAnswer,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_swap(
    request: Request,
    league_id: SleeperLeagueId,
    user: SleeperUser,
    add: PlayerQuery,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    reads: Annotated[SwapReads, Depends(get_swap_reads)],
    drop: DropQuery = None,
) -> SwapAnswer:
    """What adding ``add`` (and dropping ``drop``) is worth to this team, priced as the
    Waivers page prices a move, and whether the league allows it. ``drop`` left out: the
    page's own drop when the roster is full."""
    context = await _sleeper(request, league_id, user, service, lines, reads)
    return await _swap_in_turn(request, context, add, drop)


@router.get(
    "/sleeper/leagues/{league_id}/player",
    response_model=PlayerAnswer,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_player(
    request: Request,
    league_id: SleeperLeagueId,
    user: SleeperUser,
    name: PlayerQuery,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    reads: Annotated[SwapReads, Depends(get_swap_reads)],
) -> PlayerAnswer:
    """One player's status in this league and his expected points, as the pages show them."""
    context = await _sleeper(request, league_id, user, service, lines, reads)
    answer = await _look_in_turn(request, context, name)
    return await _as_pages_print(request, service, league_id, context, lines, answer)


@router.get(
    "/sleeper/leagues/{league_id}/free",
    response_model=FreePlayersAnswer,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_free(
    request: Request,
    league_id: SleeperLeagueId,
    user: SleeperUser,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    reads: Annotated[SwapReads, Depends(get_swap_reads)],
    position: PositionQuery = None,
) -> FreePlayersAnswer:
    """The league's best free players at ``position`` (left out: a few of each), each with
    what adding him is worth to this team, priced as the Waivers page prices a move."""
    context = await _sleeper(request, league_id, user, service, lines, reads)
    answer = await _free_in_turn(request, context, position, lines, context.season)
    mine = {row.player.player_id: row.player.player_id for row in answer.players}
    answer = await _with_owned(request, service, answer, mine)
    return await _as_pages_print(request, service, league_id, context, lines, answer)


@router.get(
    "/sleeper/leagues/{league_id}/drops",
    response_model=DropChoicesAnswer,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_drops(
    request: Request,
    league_id: SleeperLeagueId,
    user: SleeperUser,
    add: PlayerQuery,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    reads: Annotated[SwapReads, Depends(get_swap_reads)],
) -> DropChoicesAnswer:
    """What adding ``add`` is worth to this team with each player of its roster dropped in
    turn, priced as the Waivers page prices a move; those who can't be dropped say why."""
    context = await _sleeper(request, league_id, user, service, lines, reads)
    return await _drops_in_turn(request, context, add)


async def _espn_kept(
    request: Request, league_id: str, *, finished_ok: bool = False
) -> tuple[Kept, EspnWaiverSnapshot]:
    """The caller's kept league (a 404 before the extension has read it; a 409 once its
    week has passed). ``finished_ok``: a finished season's last read is given too."""
    kept = await (last_read_of if finished_ok else current_league)(request, league_id)
    if kept is None or kept.snapshot is None:
        if await before_week_one(request, league_id):
            raise HTTPException(status_code=409, detail=WEEK_ONE)
        raise HTTPException(
            status_code=404,
            detail="No ESPN read of this league yet: open the league on ESPN with the extension.",
        )
    return kept, kept.snapshot


async def _espn(request: Request, league_id: str, lines: Lines) -> Context:
    """The kept league worked out as the ESPN Waivers tab works it."""
    kept, snapshot = await _espn_kept(request, league_id)
    games = await lines.week(kept.season, kept.period)
    byes = await lines.byes(kept.season)
    settled = await _settled(snapshot, lines)
    return await turns_of(request.app).run(
        _caller_key(request),
        kept_context,
        kept,
        games,
        lines.now(),
        byes,
        settled,
    )


@router.get(
    "/espn/leagues/{league_id}/swap",
    response_model=SwapAnswer,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.WAIVERS)
async def espn_swap(
    request: Request,
    league_id: EspnLeagueId,
    add: PlayerQuery,
    lines: Lines,
    drop: DropQuery = None,
) -> SwapAnswer:
    """As :func:`sleeper_swap`, for a league the extension read on ESPN."""
    return await _swap_in_turn(request, await _espn(request, league_id, lines), add, drop)


@router.get(
    "/espn/leagues/{league_id}/player",
    response_model=PlayerAnswer,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.WAIVERS)
async def espn_player(
    request: Request, league_id: EspnLeagueId, name: PlayerQuery, lines: Lines
) -> PlayerAnswer:
    """As :func:`sleeper_player`, for a league the extension read on ESPN."""
    return await _look_in_turn(request, await _espn(request, league_id, lines), name)


@router.get(
    "/espn/leagues/{league_id}/free",
    response_model=FreePlayersAnswer,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.WAIVERS)
async def espn_free(
    request: Request,
    league_id: EspnLeagueId,
    lines: Lines,
    service: Annotated[WaiverService, Depends(get_waivers)],
    position: PositionQuery = None,
) -> FreePlayersAnswer:
    """As :func:`sleeper_free`, for a league the extension read on ESPN."""
    context = await _espn(request, league_id, lines)
    kept, _ = await _espn_kept(request, league_id)
    answer = await _free_in_turn(request, context, position, lines, kept.season)
    keys = await _espn_owner_keys(request, league_id, answer)
    return await _with_owned(request, service, answer, keys)


@router.get(
    "/espn/leagues/{league_id}/drops",
    response_model=DropChoicesAnswer,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.WAIVERS)
async def espn_drops(
    request: Request, league_id: EspnLeagueId, add: PlayerQuery, lines: Lines
) -> DropChoicesAnswer:
    """As :func:`sleeper_drops`, for a league the extension read on ESPN."""
    return await _drops_in_turn(request, await _espn(request, league_id, lines), add)
