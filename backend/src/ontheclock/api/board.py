"""The pre-draft prep board (docs/PREP_BOARD.md).

* ``GET /api/v1/board``: every projected player in value tiers for a format (scoring,
  lineup shape, league size), his ADP against his place by value, and how his ADP has
  moved. The format comes as plain choices: no league id or name is ever sent.
* ``GET/PUT/DELETE /api/v1/board/notes``: the caller's own tags and notes on players,
  kept per account (the live panel shows them as badges).
* ``GET/PUT /api/v1/board/notes/order``: the order the caller put their list in. It is
  only ever a view: no value, tier or advice reads it.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request
from pydantic import Field

from ontheclock.account_data import forget_if_deleted
from ontheclock.adapters.sleeper.projections import LIST_FIELDS
from ontheclock.api.lineup import OMITTED
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.shown_picks import Source, picks_source, rows_to_show
from ontheclock.api.waivers import Lines, _caller_account, _caller_key
from ontheclock.board.adp_history import AdpHistory
from ontheclock.board.build import make_board
from ontheclock.board.notes import (
    MAX_NOTE,
    MAX_NOTES_PER_ACCOUNT,
    TAGS,
    NoteLimitError,
    NoteStore,
)
from ontheclock.board.own_calls import Call, CallsOver, SeasonCalls, counting, over
from ontheclock.board.own_calls import read as read_calls
from ontheclock.board.shown_picks import SITE
from ontheclock.domain.enums import RosterSlot
from ontheclock.domain.models import DomainModel
from ontheclock.domain.nfl import team_code
from ontheclock.dynasty.live import rookie_keys
from ontheclock.prediction.corpus import scoring_bucket
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sanity.leagues import MAX_BENCH
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceNotSetUpError,
    AdviceService,
    ProjectionsUnavailableError,
    current_date,
)
from ontheclock.sessions.room_list import listed_payload
from ontheclock.sessions.sheet import check_slots
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1/board",
    tags=["board"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

PLAYER_ID_PATTERN = r"^sleeper:[A-Za-z0-9_]{1,40}$"
PlayerId = Annotated[str, Path(pattern=PLAYER_ID_PATTERN)]
PPR = {"ppr": 1.0, "half": 0.5, "std": 0.0}
Tag = Literal["target", "avoid", "sleeper", "watch"]
assert set(TAGS) == {"target", "avoid", "sleeper", "watch"}  # noqa: S101


class BoardPlayer(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    points: float
    """Projected season points in the chosen format."""
    value: float
    """Points over what a replacement-level player gives, risk-adjusted."""
    value_rank: int
    overall_tier: int
    position_tier: int
    adp: float | None
    """Place on the platform's draft list for the format; ``None``: not listed."""
    adp_gap: float | None
    """ADP minus value rank: positive, the room takes him later than the model would."""
    label: Literal["sleeper", "overvalued"] | None
    bye: int | None = None
    """His club's bye week in the list's season; ``None``: no club, no schedule yet, or
    another season's projections stand in."""
    injury: str | None = None
    """His injury status (``IR``, ``Out``, ``PUP``, ``Questionable`` ...); ``None``:
    healthy. With ``IR``, ``Out`` or ``PUP`` on the draft's own season's projections his
    tiers are 0 (on a stand-in season's they stay, for the badge only): he is listed after the
    tiered players, not among them."""
    adp_change: float | None = None
    """Places gained on the list over ``adp_days`` days (negative: fell); ``None``: no
    history for him yet."""
    rookie: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """One of the season's rookies, as ``pool=rookies`` picks them."""
    call: Call | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The caller's own call on him, counted in his numbers here (``own_calls``)."""
    listed_points: float | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """With ``call``: his projected points without it."""


class BoardOut(DomainModel):
    season: str | None
    stands_in_for: str | None
    """The asked season, when its projections are not out and this season's stand in."""
    unread: bool = False
    """With ``stands_in_for``: the asked season could not be read."""
    source: str | None
    teams: int
    ppr: float
    pass_td: int
    superflex: bool
    list_field: str
    picks_from: Source = "sleeper"
    """Whose average picks these are (#2918)."""
    adp_season: str | None = None
    """The season of the list the average picks are from: newer than ``season`` while last
    season's points stand in, and then no player is labelled a bargain or overpriced."""
    research_used: bool
    adp_days: int | None
    """The span of the movers' comparison in days; ``None`` while there is no history."""
    history_days: int
    """Days of ADP history the server holds for the season."""
    replacement: dict[str, float]
    players: list[BoardPlayer]
    calls_over: CallsOver | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """With ``own_calls``: the caller's own calls that no longer count."""


class DayPlace(DomainModel):
    day: date
    place: float


class AveragePicks(DomainModel):
    since: date | None
    """The first day any places are kept for; ``None`` while there is no history."""
    days: list[DayPlace]
    """His average pick on the days he was listed, oldest first."""


class NoteOut(DomainModel):
    player_id: str
    tag: Tag | None
    note: str
    updated_at: datetime


class NoteIn(DomainModel):
    tag: Tag | None = None
    #: Left out, the note already kept stays: the star in a draft changes only the tag.
    note: str | None = Field(default=None, max_length=MAX_NOTE)


class ListOrder(DomainModel):
    players: list[Annotated[str, Field(pattern=PLAYER_ID_PATTERN)]] = Field(
        max_length=MAX_NOTES_PER_ACCOUNT
    )


def get_history(request: Request) -> AdpHistory:
    history: AdpHistory | None = getattr(request.app.state, "adp_history", None)
    if history is None:
        history = AdpHistory(None)
        request.app.state.adp_history = history
    return history


def get_notes_of(app: FastAPI) -> NoteStore:
    store: NoteStore | None = getattr(app.state, "notes", None)
    if store is None:
        store = NoteStore(None)
        app.state.notes = store
    return store


def get_notes(request: Request) -> NoteStore:
    return get_notes_of(request.app)


def _spots(text: str) -> list[RosterSlot]:
    """``slots`` as a list of spots, under the cheat sheet's limits (422 otherwise)."""
    try:
        spots = [RosterSlot(name) for name in text.split(",")]
        counts = Counter(spots)
        check_slots(counts)
        if counts[RosterSlot.BENCH] > MAX_BENCH:
            raise ValueError(f"at most {MAX_BENCH} bench spots")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"slots: {exc}") from exc
    return spots


async def _kept_calls(request: Request) -> SeasonCalls | None:
    store = get_notes_of(request.app)
    return read_calls(await asyncio.to_thread(store.own_calls, _caller_key(request)))


async def own_calls_for(request: Request, season: str) -> dict[str, Call]:
    """The caller's own calls that count in ``season``'s numbers; none once it has started."""
    advice: AdviceService = request.app.state.advice
    return counting(await _kept_calls(request), season, advice.today())


@router.get(
    "", response_model=BoardOut, responses={409: {"description": "No board for this season."}}
)
@counts_as(Feature.PREP_BOARD)
async def board(
    request: Request,
    history: Annotated[AdpHistory, Depends(get_history)],
    lines: Lines,
    scoring: Annotated[Literal["ppr", "half", "std"], Query()] = "ppr",
    pass_td: Annotated[int, Query(ge=4, le=6, description="4 or 6 points.")] = 4,
    superflex: bool = False,
    teams: Annotated[int, Query(ge=4, le=20)] = 12,
    season: Annotated[str | None, Query(pattern=r"^20\d\d$")] = None,
    te_premium: Annotated[float, Query(ge=0, le=2)] = 0.0,
    pool: Annotated[
        Literal["all", "rookies"],
        Query(description="rookies: only that season's rookies, placed among themselves."),
    ] = "all",
    slots: Annotated[
        str | None,
        Query(max_length=400, description="The lineup and bench, spot by spot: QB,RB,RB,BN"),
    ] = None,
    own_calls: Annotated[
        bool, Query(description="Count the caller's own calls on players.")
    ] = False,
) -> BoardOut:
    """Tiers from the same value model as the live advice (research findings applied
    when the server has checked ones), before any pick is made."""
    if pass_td not in (4, 6):
        raise HTTPException(status_code=422, detail="pass_td must be 4 or 6")
    own = None if slots is None else _spots(slots)
    advice: AdviceService = request.app.state.advice
    wanted = season or advice.upcoming_season()
    try:
        inputs = await advice.season_inputs(wanted)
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
    today = datetime.now(UTC).date()
    field = LIST_FIELDS[scoring_bucket(PPR[scoring], superflex)]
    # The list practice drafts and pick odds read too, so one player has one average pick.
    listed = await listed_payload(inputs.store, wanted, field, current_date())
    byes = await lines.byes(int(wanted)) or {}
    kept_calls = await _kept_calls(request) if own_calls else None
    calls = counting(kept_calls, wanted, advice.today())
    source = picks_source(request)
    shown = None
    if source != SITE:  # Another list to show; values and order are read as for anyone.
        base = listed or inputs.payload
        rows = await rows_to_show(request, base.season, base.rows, [field])
        shown = replace(base, rows=rows)

    def work() -> BoardOut:
        for payload in {p.season: p for p in (inputs.payload, listed) if p is not None}.values():
            if not payload.saved_copy:  # saved before a restart: not today's list
                history.record(payload.season, payload.rows, today)
        made = make_board(
            inputs,
            season=wanted,
            ppr=PPR[scoring],
            pass_td=pass_td,
            superflex=superflex,
            teams=teams,
            # Days are compared within one list: the kept ones are Sleeper's.
            history=history if shown is None else AdpHistory(None),
            today=today,
            # Hundredths, so that hardly different premiums share one kept list.
            te_premium=round(te_premium, 2),
            slots=own,
            listed=shown or listed,
            calls=calls,
        )
        span = next(iter(made.moves.values())).days if made.moves else None
        # Another season's rows name last season's clubs: no byes beside them.
        off = {} if made.stands_in_for is not None else byes
        new = rookie_keys(inputs.payload.rows, int(wanted))
        only = new if pool == "rookies" else None
        players: list[BoardPlayer] = []
        for row in made.rows:
            if only is not None and row.player_id not in only:
                continue
            move = made.moves.get(row.player_id)
            players.append(
                BoardPlayer(
                    player_id=row.player_id,
                    name=row.name,
                    position=row.position,
                    team=row.team,
                    bye=off.get(team_code(row.team) or ""),
                    points=round(row.points, 1),
                    value=round(row.value, 1),
                    value_rank=row.value_rank if only is None else len(players) + 1,
                    overall_tier=row.overall_tier,
                    position_tier=row.position_tier,
                    # The list's places are a full draft's: no use to a rookie draft.
                    adp=row.adp if only is None else None,
                    adp_gap=None
                    if row.adp_gap is None or only is not None
                    else round(row.adp_gap, 1),
                    label=row.label if only is None else None,
                    injury=row.injury,
                    adp_change=None if move is None else round(move.change, 1),
                    rookie=row.player_id in new,
                    call=calls.get(row.player_id),
                    listed_points=None
                    if row.player_id not in made.listed_points
                    else round(made.listed_points[row.player_id], 1),
                )
            )
        return BoardOut(
            season=made.season,
            stands_in_for=made.stands_in_for,
            unread=made.unread,
            source=made.source,
            teams=teams,
            ppr=PPR[scoring],
            pass_td=pass_td,
            superflex=superflex,
            list_field=made.list_field,
            picks_from=source,
            adp_season=made.list_season,
            research_used=made.research_used,
            adp_days=span,
            history_days=made.history_days,
            replacement={k: round(v, 1) for k, v in made.replacement.items()},
            players=players,
            calls_over=over(kept_calls, advice.today()),
        )

    return await asyncio.to_thread(work)


@router.get("/players/{player_id}/average-picks", response_model=AveragePicks)
@counts_as(Feature.PREP_BOARD)
async def average_picks(
    request: Request,
    player_id: PlayerId,
    history: Annotated[AdpHistory, Depends(get_history)],
    list_field: Annotated[
        Literal["adp_ppr", "adp_half_ppr", "adp_std", "adp_2qb"], Query(alias="list")
    ],
) -> AveragePicks:
    """One player's average pick day by day, from the copies already kept."""
    if picks_source(request) != SITE:  # the days kept are Sleeper's
        return AveragePicks(since=None, days=[])
    since, places = history.series(list_field, player_id)
    return AveragePicks(
        since=None if since is None else date.fromisoformat(since),
        days=[DayPlace(day=date.fromisoformat(day), place=place) for day, place in places],
    )


def _out(note) -> NoteOut:  # type: ignore[no-untyped-def]
    return NoteOut(
        player_id=note.player_id, tag=note.tag, note=note.note, updated_at=note.updated_at
    )


@router.get("/notes", response_model=list[NoteOut])
@counts_as(Feature.PREP_BOARD)
async def list_notes(
    request: Request, store: Annotated[NoteStore, Depends(get_notes)]
) -> list[NoteOut]:
    """The caller's own notes, newest first."""
    notes = await asyncio.to_thread(store.all, _caller_key(request))
    return [_out(n) for n in notes]


# Before the routes with a player's id in their path.
@router.get("/notes/order", response_model=ListOrder)
@counts_as(Feature.PREP_BOARD)
async def get_order(request: Request, store: Annotated[NoteStore, Depends(get_notes)]) -> ListOrder:
    """The order of the caller's list; empty when none was set."""
    return ListOrder(players=await asyncio.to_thread(store.order, _caller_key(request)))


@router.put("/notes/order", response_model=ListOrder)
@counts_as(Feature.PREP_BOARD)
async def put_order(
    request: Request, body: ListOrder, store: Annotated[NoteStore, Depends(get_notes)]
) -> ListOrder:
    """Replace the order of the caller's list."""
    try:
        players = await asyncio.to_thread(store.set_order, _caller_key(request), body.players)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # A request let in just before the account was deleted must not leave an order.
    await forget_if_deleted(request.app, _caller_account(request))
    return ListOrder(players=players)


@router.put("/notes/{player_id}", response_model=NoteOut | None)
@counts_as(Feature.PREP_BOARD)
async def put_note(
    request: Request,
    player_id: PlayerId,
    body: NoteIn,
    store: Annotated[NoteStore, Depends(get_notes)],
) -> NoteOut | None:
    """Save the caller's tag and note on a player; both empty removes it. A request
    without ``note`` leaves the kept note as it is."""
    try:
        saved = await asyncio.to_thread(
            store.put, _caller_key(request), player_id, body.tag, body.note
        )
    except NoteLimitError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    # A request let in just before the account was deleted must not leave a note.
    await forget_if_deleted(request.app, _caller_account(request))
    return None if saved.tag is None and not saved.note else _out(saved)


@router.delete("/notes/{player_id}", status_code=204)
@counts_as(Feature.PREP_BOARD)
async def delete_note(
    request: Request, player_id: PlayerId, store: Annotated[NoteStore, Depends(get_notes)]
) -> None:
    await asyncio.to_thread(store.put, _caller_key(request), player_id, None, "")
