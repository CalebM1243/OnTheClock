"""Practice drafts: a draft against computer leaguemates, on the dashboard.

1. ``POST /api/v1/practice`` with the league's settings (or a Sleeper league and the
   person's team in it). The computer seats draft up to the person's first turn; the
   answer holds the draft's id and its state.
2. ``WS /api/v1/practice/drafts/{id}/channel`` is the live channel every other draft
   has: the board, the odds, the advice and (once the draft is over) the draft report.
3. ``POST .../pick`` is the person's pick; the computer seats then run to their next
   turn. ``GET .../players`` lists who is left (name search, position filter).
4. A draft started with ``mode: "byHand"`` has no computer seats: ``POST .../pick`` is
   the pick of whichever team is on the clock, and ``POST .../undo`` takes the last
   one back.

Only the account that started a practice draft may see or change it. A practice draft
lives in the server's memory only, ends when it is finished and left alone for a while
(see :mod:`ontheclock.practice.drafts`), and when its account is deleted.
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request, WebSocket
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError, model_validator

from ontheclock.account_data import forget_if_deleted
from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.projections import LIST_FIELDS
from ontheclock.api import last_season
from ontheclock.api.board import get_notes
from ontheclock.api.channel import LiveChannels
from ontheclock.api.lineup import OMITTED
from ontheclock.api.plan import get_plan
from ontheclock.api.scouting import get_report_store_of
from ontheclock.api.security import (
    Caller,
    ClientRateLimit,
    client_address,
    limit_client,
    may_read_owned,
    request_address,
    require_token,
    websocket_session,
)
from ontheclock.api.shown_picks import Source, picks_source, shown_picks
from ontheclock.board.shown_picks import SITE, Ours
from ontheclock.config import Settings
from ontheclock.domain.enums import RosterSlot
from ontheclock.domain.models import MAX_TEAMS, DomainModel, DraftContext, PlayerRef
from ontheclock.engine import UpcomingPick
from ontheclock.features import TRY_DRAFT, feature_on
from ontheclock.league_copies import Apply, Copy, Kind, keep_copy, restored
from ontheclock.practice import starts
from ontheclock.practice.auction import AuctionTurnError, AuctionView
from ontheclock.practice.drafts import (
    PRACTICE_ID_PATTERN,
    DraftFullError,
    HandAuction,
    HandDraft,
    HandDraftsOpenError,
    HeldDraft,
    NothingToUndoError,
    NotYourTurnError,
    PlayerUnavailableError,
    PracticeDraft,
    PracticeDrafts,
    PracticeError,
    PracticeView,
    StaleBoardError,
    TooManyPracticeDraftsError,
)
from ontheclock.practice.espn import (
    EspnPracticeSnapshot,
    KeptLeague,
    espn_draft_date,
    espn_facts,
)
from ontheclock.practice.league import MAX_HAND_PICKS, PracticeSettings
from ontheclock.practice.many import ROUNDS, SOON, FirstRounds, FirstRoundsFullError, Job
from ontheclock.prediction.corpus import scoring_bucket
from ontheclock.prediction.live import PredictionUnavailableError
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.scouting.styles import TeamStyles
from ontheclock.sessions.hub import DraftSession
from ontheclock.trydraft.keeper import PackKeeper
from ontheclock.usage.features import ON_THE_WAY, UPLOAD, Feature, counts_as, not_counted

log = logging.getLogger(__name__)

MAX_BODY_BYTES = 4_096
MAX_START_BYTES = 40_000
"""A by-hand draft started again from the page's own copy of up to 600 picks."""
PracticeId = Annotated[str, Path(pattern=PRACTICE_ID_PATTERN)]
SleeperLeagueId = Annotated[str, Path(pattern=r"^\d{1,25}$")]
EspnLeagueId = Annotated[str, Path(pattern=r"^\d{1,12}$")]
MAX_ESPN_BYTES = 400_000
"""A 16-team league's settings and teams trim to well under 100 KB."""

router = APIRouter(
    prefix="/api/v1/practice",
    tags=["practice"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class RecentPickOut(DomainModel):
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
    nfl_team: str | None = None
    kept: bool = False
    """A kept player on the pick he cost: nobody chose him in this draft."""


class LeaguemateOut(DomainModel):
    slot: int
    name: str
    budget_left: int | None = None
    """Auction only: the team's money left."""
    spots_left: int | None = None


class BlockOut(DomainModel):
    player_id: str
    name: str
    position: str | None
    nfl_team: str | None
    nominator: str | None
    """The team that put him up."""


class LastSaleOut(DomainModel):
    name: str
    team: str
    price: int
    your_bid: int | None
    """What the person bid on him (``None``: they were not asked)."""


class AuctionOut(DomainModel):
    budget: int
    budget_left: int
    max_bid: int
    """The most the person can bid and still fill every spot at $1."""
    spots_left: int
    phase: Literal["nominate", "bid"] | None
    """What the auction waits for: whom the person puts up, or their most for the
    player up. ``None``: nothing (the auction is over)."""
    block: BlockOut | None
    last_sale: LastSaleOut | None


class ClockOut(DomainModel):
    pick_no: int
    round: int
    round_pick: int
    slot: int
    manager_id: str


def _first(round_: object) -> bool:
    return round_ == 1


def _none_of(count: object) -> bool:
    return count == 0


class PracticeState(DomainModel):
    draft_id: str
    slot: int
    """The person's place in the first round (board column)."""
    manager_id: str
    teams: int
    rounds: int
    picks_made: int
    total_picks: int
    complete: bool
    your_turn: bool
    clock: ClockOut | None
    clock_team: str | None
    recent: list[RecentPickOut]
    mine: list[RecentPickOut]
    leaguemates: list[LeaguemateOut]
    notes: list[str]
    """What the computer seats were started from (past drafts, or the average)."""
    auction: AuctionOut | None = None
    """Auction only: the money and who is up."""
    by_hand: bool = False
    """The person enters every team's pick (no computer seats)."""
    entered: list[str] = Field(default=[])
    """By hand only: every player on the board, in pick order (the page keeps a copy, to
    start again from if the server loses the draft)."""
    can_undo: bool = False
    """By hand only: there is a pick to take back."""
    start_round: int = Field(default=1, exclude_if=_first, json_schema_extra=OMITTED)
    """The first round the person picked in; left out when it is round 1."""
    picked_for_you: int = Field(default=0, exclude_if=_none_of, json_schema_extra=OMITTED)
    """How many of their players were picked for them before it; left out when none were."""
    sales: list[SaleOut] = Field(
        default_factory=list, exclude_if=lambda sales: not sales, json_schema_extra=OMITTED
    )
    """An auction entered by hand: every sale, in order."""


class PracticePlayer(DomainModel):
    player_id: str
    name: str
    position: str | None
    nfl_team: str | None
    adp: float | None
    """``None``: the list the caller is shown (#2918) does not have him."""


class PracticePlayers(DomainModel):
    players: list[PracticePlayer]
    picks_from: Source = "sleeper"
    """Whose average picks these are (#2918)."""


class PracticePick(DomainModel):
    player_id: str = Field(min_length=1, max_length=40)
    """By hand: ``unlisted`` is someone the list doesn't have."""
    pick_no: int | None = Field(default=None, ge=1)
    """By hand: the pick the page believes is next; if the board has moved on (another tab,
    a lost answer) nothing changes and the answer is 409."""


class FromDraft(DomainModel):
    """The draft being followed to carry over, and which team in it is the person's."""

    draft_id: str = Field(pattern=r"^(\d{1,25}|espn-[0-9a-f]{32})$")
    slot: int = Field(ge=1, le=MAX_TEAMS)


class PracticeUndo(DomainModel):
    last_pick_no: int | None = Field(default=None, ge=1)
    """The pick the page believes is the last; if it isn't, nothing changes (409)."""
    count: int = Field(default=1, ge=1, le=MAX_HAND_PICKS)
    """By hand: how many of the picks entered to take back (a paste, in one press)."""


class PracticePaste(DomainModel):
    """A list of picks for a draft entered by hand, all of them or none."""

    player_ids: list[str] = Field(min_length=1, max_length=MAX_HAND_PICKS)
    """Each the next open pick's player; ``unlisted`` is someone the list doesn't have."""
    pick_no: int = Field(ge=1)
    """The pick the page believes is next."""


class EntryPlayer(DomainModel):
    player_id: str
    name: str
    position: str | None
    nfl_team: str | None
    taken: bool


class OpenPickOut(DomainModel):
    pick_no: int
    round: int
    round_pick: int
    team: str
    is_you: bool


class PracticeEntry(DomainModel):
    players: list[EntryPlayer]
    open: list[OpenPickOut]


class PracticeBlock(DomainModel):
    player_id: str | None = Field(default=None, min_length=1, max_length=40)
    """By hand: who is up for bids; ``None``: nobody."""


class PracticeSale(DomainModel):
    """A sale of an auction entered by hand."""

    player_id: str = Field(min_length=1, max_length=40)
    slot: int = Field(ge=1, le=32)
    price: int = Field(ge=1, le=100_000)
    sale_no: int = Field(ge=1, le=MAX_HAND_PICKS)
    """The next number is a new sale; an earlier one corrects that sale."""


class SaleOut(DomainModel):
    number: int
    player_id: str
    name: str
    position: str | None
    slot: int
    price: int


class PracticeAgain(DomainModel):
    pick_no: int = Field(ge=1)
    """One of the person's own picks in the finished draft."""


class PracticeNominate(DomainModel):
    player_id: str = Field(min_length=1, max_length=40)
    max_bid: int = Field(ge=1, le=100_000)
    """The most the person will pay for him (they open at $1)."""


class PracticeBid(DomainModel):
    max_bid: int = Field(ge=0, le=100_000)
    """The most the person will pay for the player up; 0 passes."""


class PracticeTeam(DomainModel):
    team_id: str
    name: str


class PracticeKept(DomainModel):
    """A kept player a practice draft of the league would start with."""

    team_id: str
    player_id: str
    name: str
    position: str | None
    nfl_team: str | None = None
    round: int | None = None
    """The round of the pick they cost; ``None``: they cost none."""


class PracticeTeams(DomainModel):
    teams: list[PracticeTeam]
    defenders: int = 0
    """Starting spots for individual defenders (DL, LB, DB, IDP flex); 0: none. A league
    that starts any: the page offers the settings instead, as we don't predict its draft."""
    kept: list[PracticeKept] = Field(default_factory=list)
    rounds: int = 0
    """Rounds of a snake draft (0 for an auction)."""
    keeper_league: bool = False
    """A keeper league with a snake draft: kept players can be typed in."""
    pick_seconds: int | None = None
    """The league's own time for a pick; ``None``: not known, or no limit."""


class EspnPracticeLeague(DomainModel):
    """An ESPN league the person's extension sent, to practice in."""

    league_id: str
    name: str
    season: int
    teams: int
    draft_type: str
    your_team: str | None
    draft_slot: int | None = None
    """The person's first-round spot in ESPN's order; ``None`` until ESPN sets a whole one
    (and for an auction)."""
    scoring: Literal["ppr", "half", "std"] | None = None
    """Only when the league scores exactly that many points a reception; ``None``: check."""
    te_premium: float | None = None
    pass_td: Literal[4, 6] | None = None
    slots: dict[RosterSlot, int] = Field(default_factory=dict)
    """The lineup and bench in the cheat sheet's slots (empty: not readable)."""
    budget: int | None = None
    """An auction's budget."""
    draft_date: int | None = None
    """When ESPN says the draft starts, epoch milliseconds; ``None`` when no date is set."""
    read_age_seconds: int = 0
    """How long ago the extension sent this league."""
    drafted: bool = False
    """True once ESPN says the draft has started or is over."""
    kept: list[PracticeKept] = Field(default_factory=list)
    """The kept players a practice draft would start with (the list of leagues only)."""
    kept_teams: list[PracticeTeam] = Field(default_factory=list)
    """With ``kept``: the teams' names."""
    your_team_id: str | None = None
    rounds: int = 0
    keeper_league: bool = False
    last_season: bool = False
    """The newer read has run out: this is the league as its last season ended."""
    team_names: list[str] = Field(default_factory=list)
    """Every team's name, in ESPN's order (known before the season has any rosters)."""
    pick_seconds: int | None = None
    """The league's own time for a pick; ``None``: not set."""


MAX_ESPN_NAME = 60


def _kept_out(kept: Sequence[tuple[str, PlayerRef, int | None]]) -> list[PracticeKept]:
    return [
        PracticeKept(
            team_id=team,
            player_id=player.player_key.removeprefix("sleeper:"),
            name=player.name,
            position=player.position,
            nfl_team=player.nfl_team,
            round=round_no,
        )
        for team, player, round_no in kept
    ]


def _espn_out(kept: KeptLeague, age: float = 0.0) -> EspnPracticeLeague:
    """A kept ESPN league as the pages read it (what ESPN left unset is ``None``)."""
    mine = next((t for t in kept.league.teams if t.id == kept.team_id), None)
    facts = espn_facts(kept)
    return EspnPracticeLeague(
        league_id=kept.league_id,
        name=kept.name[:MAX_ESPN_NAME],
        last_season=kept.last_season is not None,
        season=kept.season,
        teams=len(kept.league.teams),
        draft_type=(kept.league.settings.draft_settings.type or "SNAKE").lower(),
        your_team=None if mine is None else mine.display_name,
        draft_slot=facts.draft_slot,
        scoring=facts.scoring,
        te_premium=facts.te_premium,
        pass_td=facts.pass_td,
        slots=facts.slots,
        budget=facts.budget,
        draft_date=espn_draft_date(kept),
        read_age_seconds=max(0, int(age)),
        drafted=kept.league.draft_detail.drafted or kept.league.draft_detail.in_progress,
        team_names=[(t.display_name or f"Team {t.id}")[:MAX_ESPN_NAME] for t in kept.league.teams],
        pick_seconds=kept.league.settings.draft_settings.time_per_selection or None,
    )


def _clock(pick: UpcomingPick | None) -> ClockOut | None:
    if pick is None:
        return None
    return ClockOut(
        pick_no=pick.pick_no,
        round=pick.round,
        round_pick=pick.round_pick,
        slot=pick.slot,
        manager_id=pick.manager_id,
    )


def _auction(view: AuctionView | None) -> AuctionOut | None:
    if view is None:
        return None
    block = view.block
    sale = view.last_sale
    return AuctionOut(
        budget=view.budget,
        budget_left=view.budget_left,
        max_bid=view.max_bid,
        spots_left=view.spots_left,
        phase=view.phase,
        block=None
        if block is None
        else BlockOut(
            player_id=block.platform_id,
            name=block.name,
            position=block.position.value if block.position else None,
            nfl_team=block.nfl_team,
            nominator=view.nominator,
        ),
        last_sale=None if sale is None else LastSaleOut.model_validate(sale, from_attributes=True),
    )


def _state(view: PracticeView) -> PracticeState:
    def recent(p: object) -> RecentPickOut:
        return RecentPickOut.model_validate(p, from_attributes=True)

    return PracticeState(
        draft_id=view.draft_id,
        slot=view.slot,
        manager_id=view.manager_id,
        teams=view.teams,
        rounds=view.rounds,
        picks_made=view.picks_made,
        total_picks=view.total_picks,
        complete=view.complete,
        your_turn=view.your_turn,
        clock=_clock(view.clock),
        clock_team=view.clock_team,
        recent=[recent(p) for p in view.recent],
        mine=[recent(p) for p in view.mine],
        leaguemates=[
            LeaguemateOut.model_validate(m, from_attributes=True) for m in view.leaguemates
        ],
        notes=list(view.notes),
        auction=_auction(view.auction),
        by_hand=view.by_hand,
        sales=[SaleOut.model_validate(x, from_attributes=True) for x in view.sales],
        entered=list(view.entered),
        can_undo=view.can_undo,
        start_round=view.start_round,
        picked_for_you=view.picked_for_you,
    )


def get_practice(request: Request) -> PracticeDrafts:
    drafts: PracticeDrafts | None = getattr(request.app.state, "practice_drafts", None)
    if drafts is None:
        raise HTTPException(status_code=503, detail="practice drafts are not available here")
    return drafts


Drafts = Annotated[PracticeDrafts, Depends(get_practice)]


async def _body(request: Request, most: int = MAX_BODY_BYTES) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None and (not declared.isdecimal() or int(declared) > most):
        raise HTTPException(status_code=413, detail=f"the body may be at most {most} bytes")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > most:
            raise HTTPException(status_code=413, detail=f"the body may be at most {most} bytes")
    return bytes(body)


async def _parse[M: DomainModel](request: Request, model: type[M]) -> M:
    return _validate(await _body(request), model)


def _validate[M: BaseModel](raw: bytes, model: type[M]) -> M:
    try:
        return model.model_validate_json(raw)
    except ValidationError as exc:
        errors = exc.errors(include_input=False, include_url=False, include_context=False)
        shown = "; ".join(f"{'.'.join(str(p) for p in e['loc'])} {e['type']}" for e in errors[:5])
        raise HTTPException(status_code=422, detail=f"unreadable request: {shown}") from None


def _mine(request: Request, drafts: PracticeDrafts, draft_id: str) -> HeldDraft:
    """The draft, if it exists and the caller may use it; else the same 404 either way."""
    draft = drafts.get(draft_id)
    caller = getattr(request.state, "caller", None)
    if draft is None or (isinstance(caller, Caller) and not may_read_owned(draft.owner, caller)):
        raise HTTPException(status_code=404, detail="no such practice draft (it may have ended)")
    return draft


def _followed(request: Request, draft_id: str, caller: Caller | None) -> DraftSession:
    """The session following ``draft_id`` (a Sleeper draft, or an ESPN feed), if the caller
    may read it; else the same 404 either way (as the live channel answers)."""
    state = request.app.state
    gone = HTTPException(status_code=404, detail="that draft is not open on the server")
    if draft_id.startswith("espn-"):
        hub, feeds = getattr(state, "espn_hub", None), getattr(state, "espn_feeds", None)
        owner = None if feeds is None else feeds.owner_of(draft_id)
        if caller is not None and not may_read_owned(owner, caller):
            raise gone
    else:
        hub = getattr(state, "draft_hub", None)
    found: DraftSession | None = None if hub is None else hub.get(draft_id)
    if found is None:
        raise gone
    if caller is not None:
        found.watched_by(caller.key)
    return found


def _said(exc: Exception) -> str:
    """The reason as a sentence for the page: a capital first, a full stop last."""
    text = str(exc)
    return text[:1].upper() + text[1:] + ("" if text.endswith((".", "!", "?")) else ".")


SIZES_TAKEN = "Practice takes leagues of 8 to 16 teams."


class CodedError(HTTPException):
    """A refusal that carries a short code beside its words (#1618)."""

    def __init__(self, refused: HTTPException, code: str) -> None:
        super().__init__(status_code=refused.status_code, detail=refused.detail)
        self.code = code


def add_coded_errors(app: FastAPI) -> None:
    """Answers a :class:`CodedError` as ``{"detail": ..., "code": ...}``."""

    @app.exception_handler(CodedError)
    async def coded(_: Request, exc: CodedError) -> JSONResponse:
        return JSONResponse({"detail": exc.detail, "code": exc.code}, exc.status_code)


def _refused(exc: Exception) -> HTTPException:
    if isinstance(exc, TooManyPracticeDraftsError):
        return HTTPException(status_code=503, detail=_said(exc), headers={"Retry-After": "60"})
    if isinstance(
        exc,
        NotYourTurnError
        | PlayerUnavailableError
        | AuctionTurnError
        | DraftFullError
        | NothingToUndoError
        | HandDraftsOpenError
        | StaleBoardError,
    ):
        return HTTPException(status_code=409, detail=_said(exc))
    if isinstance(exc, PredictionUnavailableError):
        # The model's own sentence about sizes says nothing to the person (#1566).
        if str(exc).startswith("drafts with "):
            return HTTPException(status_code=422, detail=SIZES_TAKEN)
        return HTTPException(status_code=422, detail=_said(exc))
    if isinstance(exc, PracticeError):
        refused = HTTPException(status_code=422, detail=_said(exc))
        return refused if exc.code is None else CodedError(refused, exc.code)
    return HTTPException(status_code=503, detail=f"Sleeper is unavailable: {exc}")


async def espn_styles(
    who: last_season.Who, settings: PracticeSettings, last: KeptLeague | None
) -> TeamStyles | None:
    """Where an ESPN league's teams start from: only this account's own read of the
    league's past drafts, or its last season (``last``: the league too is from there)."""
    league_id = settings.espn_league
    if league_id is None:
        return None
    newest = get_report_store_of(who.app).styles(who.client, league_id)
    styles = await last_season.team_styles(who, league_id, newest)
    drafts: PracticeDrafts | None = getattr(who.app.state, "practice_drafts", None)
    kept = last or (None if drafts is None else drafts.espn_leagues.get(who.client, league_id))
    if styles is None or kept is None:
        return styles
    return styles.only({str(team.id) for team in kept.league.teams})


@router.post(
    "",
    response_model=PracticeState,
    status_code=201,
    dependencies=[restored(Kind.PRACTICE, Kind.SCOUTING)],
)
@counts_as(Feature.PRACTICE)
async def start_practice(request: Request, drafts: Drafts) -> PracticeState:
    """Start a practice draft; the answer is its state at the person's first turn."""
    settings = _validate(await _body(request, MAX_START_BYTES), PracticeSettings)
    caller = getattr(request.state, "caller", None)
    who = last_season.Who.asking(request)
    league = await last_season.practice_league(who, settings.espn_league)
    styles = await espn_styles(who, settings, league)
    client = client_address(request)
    fill = await _early_rounds(request, settings, client)
    try:
        draft = await drafts.create(
            settings,
            styles=styles,
            league=league,
            owner=caller if isinstance(caller, Caller) else None,
            client=client,
            fill=fill,
        )
    except FirstRoundsFullError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except AdviceUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (PracticeError, PredictionUnavailableError, AdapterError) as exc:
        raise _refused(exc) from exc
    return _state(await draft.view())


async def _early_rounds(
    request: Request, settings: PracticeSettings, client: str
) -> Callable[[PracticeDraft], Awaitable[None]] | None:
    """What picks the rounds before ``settings.start_round``; ``None``: it starts at 1.
    "My plan" is the caller's own for the league practiced in."""
    if settings.start_round == 1:
        return None
    jobs: FirstRounds | None = getattr(request.app.state, "first_rounds", None)
    if jobs is None:
        raise HTTPException(status_code=503, detail="practice drafts are not available here")
    plan: dict[int, list[str]] = {}
    league = (
        f"sleeper:{settings.sleeper_league}"
        if settings.sleeper_league is not None
        else f"espn:{settings.espn_league}"
        if settings.espn_league is not None
        else None
    )
    if settings.early == "plan" and league is not None:
        saved = await get_plan(request, league, get_notes(request))
        plan = {r.round: [p.player_id for p in r.players] for r in saved.rounds}

    async def fill(draft: PracticeDraft) -> None:
        await jobs.fill(draft, client, settings.start_round, plan)

    return fill


class FillingOut(DomainModel):
    round: int | None
    """The round being picked for the caller's new draft; ``None``: none is."""


@router.get("/filling", response_model=FillingOut)
@not_counted("asked while a start is waited for; the start is counted")
async def filling(request: Request) -> FillingOut:
    """How far the early rounds of a draft being started have come."""
    jobs: FirstRounds | None = getattr(request.app.state, "first_rounds", None)
    return FillingOut(round=None if jobs is None else jobs.filling(client_address(request)))


class TookOut(DomainModel):
    pick_no: int
    round: int
    player_id: str
    name: str
    position: str | None
    nfl_team: str | None


class FirstRoundsRun(DomainModel):
    picks: list[TookOut]


class FirstRoundsOut(DomainModel):
    """Your first rounds, played out many times (:mod:`ontheclock.practice.many`)."""

    state: Literal["working", "done", "failed"]
    done: int
    total: int
    rounds: int
    played_at: datetime | None = None
    runs: list[FirstRoundsRun] = Field(default_factory=list)
    """The person's picks in each run, in order; sent once a few are played, more each ask."""
    message: str | None = None
    left_out: list[str] = Field(default_factory=list)
    """What the league has that these drafts don't, to show with the numbers."""


async def _asked(
    request: Request, settings: PracticeSettings, question: starts.Question | None = None
) -> Job:
    """The caller's job in the line of :class:`FirstRounds`, started if there is none."""
    jobs: FirstRounds | None = getattr(request.app.state, "first_rounds", None)
    if jobs is None:
        raise HTTPException(status_code=503, detail="practice drafts are not available here")
    who = last_season.Who.asking(request)
    league = await last_season.practice_league(who, settings.espn_league)
    styles = await espn_styles(who, settings, league)
    try:
        return jobs.ask(settings, client_address(request), styles, league, question)
    except FirstRoundsFullError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc


@router.post(
    "/first-rounds",
    response_model=FirstRoundsOut,
    dependencies=[restored(Kind.PRACTICE, Kind.SCOUTING)],
)
@counts_as(Feature.PRACTICE)
async def first_rounds(request: Request) -> FirstRoundsOut:
    """Play the first rounds of the settings' draft many times, in the background. Ask
    again for how far it is: the answer is kept for the day."""
    settings = _validate(await _body(request, MAX_START_BYTES), PracticeSettings)
    job = await _asked(request, settings)
    runs = job.runs if job.state == "done" or len(job.runs) >= SOON else []
    return FirstRoundsOut(
        state=job.state,
        done=len(job.runs),
        total=job.total,
        rounds=ROUNDS,
        played_at=job.played,
        runs=[
            FirstRoundsRun(picks=[TookOut.model_validate(t, from_attributes=True) for t in run])
            for run in runs
        ],
        message=job.error,
        left_out=list(job.left_out),
    )


class OpeningsAsk(DomainModel):
    settings: PracticeSettings
    player: str | None = Field(default=None, min_length=1, max_length=40)
    """One player (Sleeper's id) to compare as a fifth way to start."""
    after: starts.Opening | None = None
    """The first pick, already chosen: the second is compared. ``player``: he is it."""

    @model_validator(mode="after")
    def _names_him(self) -> OpeningsAsk:
        if self.after == "player" and self.player is None:
            raise ValueError("name the player")
        return self


class OpeningPlayer(DomainModel):
    player_id: str
    name: str
    position: str | None
    nfl_team: str | None
    times: int


class OpeningTurn(DomainModel):
    pick_no: int
    round: int
    position: str
    """The one taken most at this pick."""
    times: int
    """In how many of the tries it was that position."""
    of: int
    players: list[OpeningPlayer]
    """The players of that position taken most, the most first."""


class OpeningOut(DomainModel):
    opening: starts.Opening
    there: int
    """In how many of the beginnings it could be taken."""
    behind: int | None
    """Season points behind the best way to start, to the whole point; ``None``: it
    never could be taken."""
    turns: list[OpeningTurn]


class OpeningsOut(DomainModel):
    """Ways to start a draft from one spot, compared (:mod:`ontheclock.practice.starts`)."""

    state: Literal["working", "done", "failed"]
    done: int
    total: int
    """Beginnings: drafts whose first picks were drawn anew."""
    tries: int
    """Ways each beginning was played to its end."""
    played_at: datetime | None = None
    starts: list[OpeningOut] = Field(default_factory=list)
    """The best first; sent once all are in."""
    message: str | None = None
    left_out: list[str] = Field(default_factory=list)


def _turn_out(turn: starts.Turn, who: Mapping[str, starts.Who]) -> OpeningTurn | None:
    by_position: Counter[str] = Counter()
    for key, times in turn.taken.items():
        by_position[who[key].position or ""] += times
    if not by_position:
        return None
    # Ties by name, so that the same drafts always say the same.
    position, times = min(by_position.items(), key=lambda one: (-one[1], one[0]))
    his = [(key, n) for key, n in turn.taken.items() if (who[key].position or "") == position]
    his.sort(key=lambda one: (-one[1], who[one[0]].name))
    return OpeningTurn(
        pick_no=turn.pick_no,
        round=turn.round,
        position=position,
        times=times,
        of=turn.taken.total(),
        players=[
            OpeningPlayer.model_validate({**asdict(who[key]), "times": n})
            for key, n in his[: starts.NAMES]
        ],
    )


def _starts_out(job: Job, question: starts.Question) -> list[OpeningOut]:
    who = {key: one for found in job.beginnings for key, one in found.players.items()}
    return [
        OpeningOut(
            opening=start.opening,
            there=start.there,
            behind=None if start.behind is None else round(start.behind),
            turns=[out for t in start.turns if (out := _turn_out(t, who)) is not None],
        )
        for start in starts.compared(job.beginnings, question)
    ]


@router.post(
    "/starts",
    response_model=OpeningsOut,
    dependencies=[restored(Kind.PRACTICE, Kind.SCOUTING)],
)
@counts_as(Feature.PRACTICE)
async def compare_starts(request: Request) -> OpeningsOut:
    """Compare ways to start the settings' draft, in the background and in the line of
    ``/first-rounds`` (``DELETE`` there stops it). Ask again for how far it is: the
    answer is kept for the day."""
    body = _validate(await _body(request, MAX_START_BYTES), OpeningsAsk)
    question = starts.Question(player_id=body.player, after=body.after)
    job = await _asked(request, body.settings, question)
    return OpeningsOut(
        state=job.state,
        done=job.done,
        total=job.total,
        tries=starts.TRIES,
        played_at=job.played,
        starts=_starts_out(job, question) if job.state == "done" else [],
        message=job.error,
        left_out=list(job.left_out),
    )


@router.delete("/first-rounds", status_code=204)
@counts_as(Feature.PRACTICE)
async def stop_first_rounds(request: Request) -> None:
    """Stop playing out the caller's first rounds, or their ways to start."""
    jobs: FirstRounds | None = getattr(request.app.state, "first_rounds", None)
    if jobs is not None:
        jobs.cancel(client_address(request))


@router.post(
    "/from-draft",
    response_model=PracticeState,
    status_code=201,
    dependencies=[restored(Kind.PRACTICE)],
)
@counts_as(Feature.PRACTICE)
async def practice_from_draft(request: Request, drafts: Drafts) -> PracticeState:
    """Go on by hand from a draft being followed (the live feed died): a new by-hand
    draft with its settings, teams and picks so far. The followed draft keeps running."""
    body = _validate(await _body(request, 1_000), FromDraft)
    caller = getattr(request.state, "caller", None)
    session = _followed(request, body.draft_id, caller if isinstance(caller, Caller) else None)
    if not session.is_ready:
        raise HTTPException(status_code=409, detail="that draft has not been read yet")
    engine = session.engine
    team = engine.context.slot_to_manager_id.get(body.slot)
    if team is None:
        raise HTTPException(status_code=422, detail=f"no team in slot {body.slot} of that draft")
    try:
        draft = await drafts.from_board(
            engine.context,
            engine.picks,
            team,
            owner=caller if isinstance(caller, Caller) else None,
            client=client_address(request),
        )
    except (PracticeError, PredictionUnavailableError, AdapterError) as exc:
        raise _refused(exc) from exc
    return _state(await draft.view())


class FromTry(DomainModel):
    """The draft tried without an account to go on with: its pack and its four picks."""

    pack: str = Field(pattern=r"^[0-9a-f]{16}$")
    path: str = Field(pattern=r"^[0-3]{4}$")


TRY_EXPIRED = "That draft has expired. Start one with the same settings."


@router.post(
    "/from-try",
    response_model=PracticeState,
    status_code=201,
    dependencies=[restored(Kind.PRACTICE)],
)
@counts_as(Feature.PRACTICE)
async def practice_from_try(request: Request, drafts: Drafts) -> PracticeState:
    """Go on with the draft tried at ``/app/try/``: a practice draft with the pack's own
    picks on its board, at the person's fifth turn. The picks come from the server's
    pack, never from the browser."""
    keeper: PackKeeper | None = getattr(request.app.state, "try_draft", None)
    if keeper is None or not feature_on(request, TRY_DRAFT):
        raise HTTPException(status_code=404, detail="Not Found")
    body = _validate(await _body(request, 1_000), FromTry)
    answers = keeper.answers.get(body.pack)
    if answers is None:
        raise HTTPException(status_code=410, detail=TRY_EXPIRED)
    kept, caller = answers.kept, getattr(request.state, "caller", None)
    try:
        draft = await drafts.from_picks(
            kept.settings,
            kept.picks[body.path],
            seed=kept.seed,
            owner=caller if isinstance(caller, Caller) else None,
            client=client_address(request),
        )
    except PlayerUnavailableError as exc:
        raise HTTPException(status_code=410, detail=TRY_EXPIRED) from exc
    except (PracticeError, PredictionUnavailableError, AdapterError) as exc:
        raise _refused(exc) from exc
    return _state(await draft.view())


@router.get("/leagues/{league_id}", response_model=PracticeTeams)
@counts_as(Feature.PRACTICE)
async def practice_league(league_id: SleeperLeagueId, drafts: Drafts) -> PracticeTeams:
    """A Sleeper league's teams, to choose which is yours."""
    try:
        league = await drafts.peek_league_lineup(league_id)
    except (PracticeError, AdapterError) as exc:
        raise _refused(exc) from exc
    return PracticeTeams(
        teams=[PracticeTeam(team_id=i, name=n) for i, n in league.teams],
        defenders=league.defenders,
        kept=_kept_out(league.kept.players),
        rounds=league.kept.rounds,
        keeper_league=league.kept.keeper_league,
        pick_seconds=league.pick_seconds,
    )


@router.get(
    "/espn-leagues", response_model=list[EspnPracticeLeague], dependencies=[restored(Kind.PRACTICE)]
)
@not_counted(ON_THE_WAY)
async def espn_practice_leagues(request: Request, drafts: Drafts) -> list[EspnPracticeLeague]:
    """The ESPN leagues this person's extension sent from league pages, most recent
    first (kept in memory for two weeks)."""
    leagues = drafts.espn_leagues.leagues(client_address(request))
    return [await _listed(drafts, kept) for kept in leagues]


@router.get(
    "/last-season", response_model=list[EspnPracticeLeague], dependencies=[restored(Kind.PRACTICE)]
)
@not_counted(ON_THE_WAY)
async def last_season_leagues(request: Request, drafts: Drafts) -> list[EspnPracticeLeague]:
    """The person's ESPN leagues whose newer read has run out, as their last season ended.
    Only Practice and Scouting ask for them: they are not this season's leagues."""
    have = {k.league_id for k in drafts.espn_leagues.leagues(client_address(request))}
    return [
        await _listed(drafts, kept) for kept in await last_season.practice_leagues(request, have)
    ]


async def _listed(drafts: PracticeDrafts, kept: KeptLeague) -> EspnPracticeLeague:
    """A league with the kept players a practice draft of it would start with."""
    setup = await drafts.espn_kept(kept)
    return _espn_out(kept, drafts.espn_leagues.age(kept)).model_copy(
        update={
            "kept": _kept_out(setup.players),
            "rounds": setup.rounds,
            "keeper_league": setup.keeper_league,
            "kept_teams": [
                PracticeTeam(
                    team_id=str(t.id), name=(t.display_name or f"Team {t.id}")[:MAX_ESPN_NAME]
                )
                for t in kept.league.teams
                if setup.rounds
            ],
            "your_team_id": str(kept.team_id),
        }
    )


@router.get("/{draft_id}", response_model=PracticeState)
@counts_as(Feature.PRACTICE)
async def practice_state(request: Request, draft_id: PracticeId, drafts: Drafts) -> PracticeState:
    return _state(await _mine(request, drafts, draft_id).view())


async def _shown_adp(
    request: Request, context: DraftContext, players: Sequence[PlayerRef]
) -> dict[str, float] | None:
    """``None``: the caller sees the list the draft runs on. Else their list's picks by
    player id (#2918). The order of the players stays."""
    if picks_source(request) == SITE:
        return None
    bucket = scoring_bucket(context.scoring.points_per_reception, context.roster.is_superflex)
    ours = [
        Ours(p.platform_id, p.name, p.position.value if p.position else "", p.nfl_team)
        for p in players
    ]
    picks = shown_picks(request)
    return await asyncio.to_thread(picks.places, context.season, LIST_FIELDS[bucket], ours)


@router.get("/{draft_id}/players", response_model=PracticePlayers)
@counts_as(Feature.PRACTICE)
async def practice_players(
    request: Request,
    draft_id: PracticeId,
    drafts: Drafts,
    q: Annotated[str, Query(max_length=40)] = "",
    position: Annotated[str | None, Query(pattern=r"^(QB|RB|WR|TE|K|DEF)$")] = None,
    limit: Annotated[int, Query(ge=1, le=300)] = 60,
) -> PracticePlayers:
    """The players still on the board, best by ADP first."""
    draft = _mine(request, drafts, draft_id)
    found = await draft.available(query=q, position=position, limit=limit)
    shown = await _shown_adp(request, draft.context, draft.everyone())
    return PracticePlayers(
        picks_from=picks_source(request),
        players=[
            PracticePlayer(
                player_id=p.player_id,
                name=p.name,
                position=p.position,
                nfl_team=p.nfl_team,
                adp=p.adp if shown is None else shown.get(p.player_id),
            )
            for p in found
        ],
    )


@router.post("/{draft_id}/pick", response_model=PracticeState)
@counts_as(Feature.PRACTICE)
async def practice_pick(request: Request, draft_id: PracticeId, drafts: Drafts) -> PracticeState:
    """The person's pick. The computer seats then draft to the person's next turn."""
    body = await _parse(request, PracticePick)
    draft = _mine(request, drafts, draft_id)
    try:
        return _state(await draft.pick(body.player_id, expected=body.pick_no))
    except PracticeError as exc:
        raise _refused(exc) from exc


@router.post("/{draft_id}/undo", response_model=PracticeState)
@counts_as(Feature.PRACTICE)
async def practice_undo(request: Request, draft_id: PracticeId, drafts: Drafts) -> PracticeState:
    """Take a pick back: in a draft entered by hand the last one, in a snake draft against
    computer teams the person's own last one and every pick after it. An auction
    refuses."""
    body = _validate((await _body(request)) or b"{}", PracticeUndo)
    draft = _mine(request, drafts, draft_id)
    try:
        if isinstance(draft, HandDraft | HandAuction):
            return _state(await draft.undo(expected=body.last_pick_no, count=body.count))
        return _state(await draft.undo(expected=body.last_pick_no))
    except PracticeError as exc:
        raise _refused(exc) from exc


def _by_hand(draft: HeldDraft) -> HandDraft:
    if not isinstance(draft, HandDraft):
        raise HTTPException(status_code=422, detail="this draft isn't entered by hand")
    return draft


@router.get("/{draft_id}/entry", response_model=PracticeEntry)
@counts_as(Feature.PRACTICE)
async def practice_entry(request: Request, draft_id: PracticeId, drafts: Drafts) -> PracticeEntry:
    """By hand: every player and the picks still open, to check a pasted list against. The
    list itself never comes to the server."""
    entry = await _by_hand(_mine(request, drafts, draft_id)).entry()
    return PracticeEntry(
        players=[
            EntryPlayer(
                player_id=p.platform_id,
                name=p.name,
                position=p.position.value if p.position else None,
                nfl_team=p.nfl_team,
                taken=taken,
            )
            for p, taken in entry.players
        ],
        open=[OpenPickOut.model_validate(o, from_attributes=True) for o in entry.open],
    )


@router.post("/{draft_id}/picks", response_model=PracticeState)
@counts_as(Feature.PRACTICE)
async def practice_paste(request: Request, draft_id: PracticeId, drafts: Drafts) -> PracticeState:
    """By hand: several picks at once, all of them or none."""
    body = _validate(await _body(request, MAX_START_BYTES), PracticePaste)
    draft = _by_hand(_mine(request, drafts, draft_id))
    try:
        return _state(await draft.enter(body.player_ids, expected=body.pick_no))
    except PracticeError as exc:
        raise _refused(exc) from exc


def _hand_auction(draft: HeldDraft) -> HandAuction:
    if not isinstance(draft, HandAuction):
        raise HTTPException(status_code=422, detail="this isn't an auction entered by hand")
    return draft


@router.post("/{draft_id}/block", response_model=PracticeState)
@counts_as(Feature.PRACTICE)
async def practice_block(request: Request, draft_id: PracticeId, drafts: Drafts) -> PracticeState:
    """An auction by hand: who is up for bids."""
    body = await _parse(request, PracticeBlock)
    draft = _hand_auction(_mine(request, drafts, draft_id))
    try:
        return _state(await draft.put_up(body.player_id))
    except PracticeError as exc:
        raise _refused(exc) from exc


@router.post("/{draft_id}/sale", response_model=PracticeState)
@counts_as(Feature.PRACTICE)
async def practice_sale(request: Request, draft_id: PracticeId, drafts: Drafts) -> PracticeState:
    """An auction by hand: a new sale, or an earlier one corrected."""
    body = await _parse(request, PracticeSale)
    draft = _hand_auction(_mine(request, drafts, draft_id))
    try:
        return _state(await draft.sell(body.player_id, body.slot, body.price, body.sale_no))
    except PracticeError as exc:
        raise _refused(exc) from exc


@router.post("/{draft_id}/again", response_model=PracticeState, status_code=201)
@counts_as(Feature.PRACTICE)
async def practice_again(request: Request, draft_id: PracticeId, drafts: Drafts) -> PracticeState:
    """Go back to one of the person's picks in a finished snake draft against computer
    teams: a new draft with the same league, the picks before it as they were, and the
    person on the clock. The finished draft stays."""
    body = await _parse(request, PracticeAgain)
    draft = _mine(request, drafts, draft_id)
    caller = getattr(request.state, "caller", None)
    try:
        twin = await drafts.again(
            draft,
            body.pick_no,
            owner=caller if isinstance(caller, Caller) else None,
            client=client_address(request),
        )
    except PracticeError as exc:
        raise _refused(exc) from exc
    return _state(await twin.view())


@router.post("/{draft_id}/nominate", response_model=PracticeState)
@counts_as(Feature.PRACTICE)
async def practice_nominate(
    request: Request, draft_id: PracticeId, drafts: Drafts
) -> PracticeState:
    """In an auction, on the person's turn to put a player up: whom, and the most they
    will pay. The room then bids, sells him, and goes on to the next sale that needs
    the person."""
    body = await _parse(request, PracticeNominate)
    draft = _mine(request, drafts, draft_id)
    try:
        return _state(await draft.nominate(body.player_id, body.max_bid))
    except (PracticeError, AuctionTurnError) as exc:
        raise _refused(exc) from exc


@router.post("/{draft_id}/bid", response_model=PracticeState)
@counts_as(Feature.PRACTICE)
async def practice_bid(request: Request, draft_id: PracticeId, drafts: Drafts) -> PracticeState:
    """In an auction: the most the person will pay for the player up (0 passes). He
    goes to the highest bid at $1 over the next."""
    body = await _parse(request, PracticeBid)
    draft = _mine(request, drafts, draft_id)
    try:
        return _state(await draft.bid(body.max_bid))
    except (PracticeError, AuctionTurnError) as exc:
        raise _refused(exc) from exc


class EndedByHand(DomainModel):
    ended: int


@router.delete("/by-hand", response_model=EndedByHand)
@counts_as(Feature.PRACTICE)
async def practice_end_by_hand(request: Request, drafts: Drafts) -> EndedByHand:
    """Ends this client's drafts entered by hand, so a practice draft can start (the
    person confirmed: it can't be undone)."""
    return EndedByHand(ended=drafts.end_by_hand(client_address(request)))


@router.delete("/{draft_id}", status_code=204)
@counts_as(Feature.PRACTICE)
async def practice_end(request: Request, draft_id: PracticeId, drafts: Drafts) -> None:
    _mine(request, drafts, draft_id)
    drafts.end(draft_id)


espn_router = APIRouter(
    prefix="/api/v1/espn",
    tags=["practice"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


@espn_router.post(
    "/leagues/{league_id}/practice",
    response_model=EspnPracticeLeague,
    # After a restart the saved league is back first, so an older season is seen as older.
    dependencies=[restored(Kind.PRACTICE)],
)
@not_counted(UPLOAD)
async def espn_practice_snapshot(
    request: Request, league_id: EspnLeagueId, drafts: Drafts
) -> EspnPracticeLeague:
    """An ESPN league's settings and teams, sent by the extension from a league page,
    for practice drafts in it (docs/PRACTICE.md). Kept in memory only."""
    raw = await _body(request, MAX_ESPN_BYTES)
    snapshot = _validate(raw, EspnPracticeSnapshot)
    if not any(t.id == snapshot.team_id for t in snapshot.league.teams):
        raise HTTPException(status_code=422, detail="the person's team is not in the league")
    newer = drafts.espn_leagues.get(client_address(request), league_id)
    if newer is not None and newer.season > snapshot.season:
        # Last season's page changes nothing (#1267).
        return _espn_out(newer, drafts.espn_leagues.age(newer))
    kept = drafts.espn_leagues.put(client_address(request), league_id, snapshot)
    await keep_copy(request, league_id, Kind.PRACTICE, raw, datetime.now(UTC))
    await last_season.keep_last_season(request, league_id)
    caller = getattr(request.state, "caller", None)
    if await forget_if_deleted(request.app, caller.account if isinstance(caller, Caller) else None):
        # Deleted while this was sent (issue #226): the snapshot is dropped again.
        raise HTTPException(status_code=401, detail="This account no longer exists.")
    return _espn_out(kept)


# The channel takes its token in its first message, so it is not under the router's
# token dependency.
channel_router = APIRouter(prefix="/api/v1/practice", tags=["practice"])


@channel_router.websocket("/drafts/{draft_id}/channel")
async def practice_channel(websocket: WebSocket, draft_id: PracticeId) -> None:
    """The live channel of a practice draft: the same messages as Sleeper's."""
    channels: LiveChannels = websocket.app.state.practice_channels
    limit: ClientRateLimit = websocket.app.state.client_limit
    client = request_address(websocket)
    await channels.serve(
        websocket,
        draft_id,
        client,
        limited=limit.retry_after(client) is not None,
        cookie_token=websocket_session(websocket),
    )


async def restore_practice(app: FastAPI, caller: str, copy: Copy, age: float) -> Apply:
    snapshot = EspnPracticeSnapshot.model_validate_json(copy.payload)
    drafts: PracticeDrafts = app.state.practice_drafts

    def apply() -> None:
        drafts.espn_leagues.put(caller, copy.league_id, snapshot, age=age)

    return apply


ROUTERS = (router, espn_router, channel_router)


def install(app: FastAPI, settings: Settings) -> None:
    add_coded_errors(app)
