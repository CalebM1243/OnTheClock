"""Grade a finished Sleeper draft from its link, without an account (#2108).

``POST /api/v1/grade`` takes a Sleeper draft or league id, reads that draft from Sleeper's
public address, and makes the same report as after a followed draft
(:func:`ontheclock.report.build.report_draft`). Behind the switch ``grade_draft``: off, both
routes are a plain 404. ``GET`` says which season's drafts can be graded.

What limits it (a stranger can call it):

* :data:`PER_VISITOR` drafts an hour for one address, and :data:`PER_DAY` calculations a day
  for everyone;
* :data:`AT_ONCE` calculations at a time, and none while the server is following many live
  drafts;
* an answer is kept by draft id (the last :data:`KEPT`), so a league that shares the link
  costs one calculation, and everyone asking at once shares it.

Nothing about the visitor is kept, and no id is written to the logs.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Annotated, Final, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.source import Listing, SleeperDraftSource
from ontheclock.api.security import client_address, limit_client, stranger_may_see
from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Position, RosterSlot
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import DomainModel, DraftContext
from ontheclock.engine import DraftEngine
from ontheclock.features import GRADE_DRAFT
from ontheclock.problems.store import AddressLimit
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.report.build import SlotStrength
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceService,
    ProjectionsUnavailableError,
)
from ontheclock.sessions.report import ReportService, ServedReport
from ontheclock.usage.features import PASTED_GRADE, not_counted

PER_VISITOR: Final = 5
PER_DAY: Final = 500
AT_ONCE: Final = 2
KEPT: Final = 200
MOST_ADDRESSES: Final = 10_000
READ_SECONDS: Final = 9.0
"""The most one grade may take, Sleeper and calculation together."""

TOO_MANY: Final = "Too many drafts right now. Try again in a few minutes."
NOT_FOUND: Final = "We couldn't find that draft or league on Sleeper."
NOT_OVER: Final = "That draft isn't finished yet. We grade finished drafts."
SEASON_ONLY: Final = "We can grade drafts from this season only."
NOT_OPEN: Final = "Grades open when this season's numbers are out."
NOT_GRADED: Final = (
    "We grade snake and auction drafts for redraft and keeper leagues, not dynasty, best ball "
    "or individual defender drafts."
)
NO_PRICES: Final = "That auction is missing some prices, so it can't be graded."
UNREADABLE: Final = "Sleeper sent something we couldn't read."
UNAVAILABLE: Final = "Sleeper is unavailable. Try again in a few minutes."

_DEFENDERS: Final = frozenset({Position.DL, Position.LB, Position.DB})
_DEFENDER_SLOTS: Final = frozenset(
    {RosterSlot.DL, RosterSlot.LB, RosterSlot.DB, RosterSlot.IDP_FLEX}
)


class GradeRequest(DomainModel):
    id: str = Field(pattern=r"^\d{1,25}$")
    """The digits of a Sleeper draft or league."""
    kind: Literal["draft", "league", "any"] = "any"
    """What the link said the digits are; ``any`` (a bare number) tries both."""


class GradePlayer(DomainModel):
    name: str
    position: Position | None
    nfl_team: str | None
    player_id: str | None
    pick_no: int
    price: int | None


class GradeTeam(DomainModel):
    place: int
    name: str
    grade: str
    points: float
    """Mean regular-season lineup points over the simulated seasons."""
    win_rate: float
    playoffs: float | None
    lineup: list[SlotStrength]
    """Where each lineup spot ranks in the league, for the grade card."""
    players: list[GradePlayer]


class GradeOut(DomainModel):
    season: str
    kind: Literal["snake", "auction"]
    teams: list[GradeTeam]
    """Best first."""


class GradeOpen(DomainModel):
    season: str
    """The season whose drafts can be graded."""


class GradeError(Exception):
    """A request that gets no grade, with the status and words to say so."""

    def __init__(self, status: int, words: str) -> None:
        super().__init__(words)
        self.status = status


def _refuse_kind(context: DraftContext) -> None:
    slots = {slot for slot, count in context.roster.slots.items() if count}
    if context.league_kind is LeagueKind.DYNASTY or context.best_ball or slots & _DEFENDER_SLOTS:
        raise GradeError(409, NOT_GRADED)


def _engine_of(context: DraftContext, picks: list[PickMade]) -> DraftEngine:
    """The engine holding the finished draft, as after following it live."""
    engine = DraftEngine(context)
    engine.apply_all(picks)
    if any(p.pick.player.position in _DEFENDERS for p in picks):
        raise GradeError(409, NOT_GRADED)
    auction = context.settings.draft_type is DraftType.AUCTION
    if auction and any(p.pick.auction_amount is None for p in picks):
        raise GradeError(409, NO_PRICES)
    return engine


def _answer(engine: DraftEngine, served: ServedReport) -> GradeOut:
    drafted: dict[str, list[GradePlayer]] = {}
    for pick in engine.picks:
        drafted.setdefault(pick.manager.platform_id, []).append(
            GradePlayer(
                name=pick.player.name or pick.player.platform_id,
                position=pick.player.position,
                nfl_team=pick.player.nfl_team,
                player_id=pick.player.platform_id,
                pick_no=pick.pick_no,
                price=pick.auction_amount,
            )
        )
    context = engine.context
    return GradeOut(
        season=context.season,
        kind="auction" if context.settings.draft_type is DraftType.AUCTION else "snake",
        teams=[
            GradeTeam(
                place=team.power_rank,
                name=team.name,
                grade=team.grade,
                points=round(team.points, 1),
                win_rate=team.win_rate,
                playoffs=team.playoffs,
                lineup=list(team.lineup),
                players=drafted.get(team.manager_id, []),
            )
            for team in served.report.teams
        ],
    )


class GradeService:
    """Reads and grades pasted drafts, within the limits (see the module description)."""

    def __init__(
        self,
        client: SleeperClient,
        advice: AdviceService,
        reports: ReportService,
        *,
        players: Listing | None = None,
        busy: Callable[[], bool] = lambda: False,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._advice = advice
        self._reports = reports
        self._players = players
        self._busy = busy
        self._clock = clock
        self._visitors = AddressLimit(PER_VISITOR, most=MOST_ADDRESSES, clock=clock)
        self._kept: OrderedDict[str, GradeOut] = OrderedDict()
        self._running: dict[str, asyncio.Task[GradeOut]] = {}
        self._day: tuple[int, int] = (0, 0)
        """The day (on ``clock``) and the calculations begun in it."""

    def playing_season(self) -> str:
        return self._advice.playing_season()

    async def grade(self, asked: GradeRequest, visitor: str) -> GradeOut:
        kept = self._kept.get(asked.id) if asked.kind != "league" else None
        if kept is not None:
            return kept
        if not self._visitors.take(visitor):
            raise GradeError(429, TOO_MANY)
        try:
            return await asyncio.wait_for(self._graded(asked), READ_SECONDS)
        except TimeoutError:
            raise GradeError(503, TOO_MANY) from None

    async def _graded(self, asked: GradeRequest) -> GradeOut:
        draft_id = await self._draft_of(asked)
        kept = self._kept.get(draft_id)
        if kept is not None:
            return kept
        task = self._running.get(draft_id)
        if task is None:
            self._take_place()
            task = asyncio.create_task(self._work(draft_id))
            self._running[draft_id] = task
            task.add_done_callback(lambda done: self._finished(draft_id, done))
        # Shielded: one visitor who gives up must not cancel what others wait for.
        return await asyncio.shield(task)

    def _take_place(self) -> None:
        if len(self._running) >= AT_ONCE or self._busy():
            raise GradeError(429, TOO_MANY)
        day, begun = self._day
        today = int(self._clock() // 86400)
        begun = begun if day == today else 0
        if begun >= PER_DAY:
            raise GradeError(429, TOO_MANY)
        self._day = (today, begun + 1)

    def _finished(self, draft_id: str, done: asyncio.Task[GradeOut]) -> None:
        self._running.pop(draft_id, None)
        if done.cancelled() or done.exception() is not None:
            return
        self._kept[draft_id] = done.result()
        while len(self._kept) > KEPT:
            self._kept.popitem(last=False)

    async def _draft_of(self, asked: GradeRequest) -> str:
        """The draft's id: the pasted one, or the league's latest finished draft."""
        if asked.kind == "draft":
            return asked.id
        if asked.kind == "any":
            try:
                await self._client.get_draft(asked.id)
                return asked.id
            except NotFoundError:
                pass
        drafts = await self._client.get_league_drafts(asked.id)
        if not drafts:
            raise NotFoundError("no drafts")
        done = [d for d in drafts if d.status == "complete"]
        if not done:
            raise GradeError(409, NOT_OVER)
        return max(done, key=lambda d: (d.season, d.start_time or 0)).draft_id

    async def _work(self, draft_id: str) -> GradeOut:
        """Shared by everyone asking, so it has its own time limit: nothing is left
        running past it, Sleeper or calculation."""
        started = time.monotonic()
        async with asyncio.timeout(READ_SECONDS):
            return await self._read_and_grade(draft_id, started + READ_SECONDS)

    async def _read_and_grade(self, draft_id: str, deadline: float) -> GradeOut:
        source = SleeperDraftSource(self._client, draft_id, players=self._players)
        context = await source.load_context()
        if context.status is not DraftStatus.COMPLETE:
            raise GradeError(409, NOT_OVER)
        if context.season != self._advice.playing_season():
            raise GradeError(409, SEASON_ONLY)
        _refuse_kind(context)
        picks = [PickMade(pick=pick) for pick in await source.fetch_picks(context)]
        if not picks:
            raise GradeError(409, NOT_OVER)
        engine = _engine_of(context, picks)
        inputs = await self._advice.grading_inputs(context)
        if inputs.payload.season != context.season:
            raise GradeError(409, NOT_OPEN)
        served = await self._reports.grade(
            engine.copy(), inputs, seconds=deadline - time.monotonic()
        )
        return _answer(engine, served)


router = APIRouter(prefix="/api/v1/grade", tags=["grade"], dependencies=[Depends(limit_client)])


def _service(request: Request) -> GradeService:
    service: GradeService | None = getattr(request.app.state, "grades", None)
    if service is None or not stranger_may_see(request, GRADE_DRAFT):
        raise HTTPException(status_code=404, detail="Not Found")
    return service


@router.get("")
@not_counted(PASTED_GRADE)
def grade_open(service: Annotated[GradeService, Depends(_service)]) -> GradeOpen:
    return GradeOpen(season=service.playing_season())


@router.post("")
@not_counted(PASTED_GRADE)
async def grade(
    asked: GradeRequest, request: Request, service: Annotated[GradeService, Depends(_service)]
) -> GradeOut:
    try:
        return await service.grade(asked, client_address(request))
    except GradeError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None
    except NotFoundError:
        raise HTTPException(status_code=404, detail=NOT_FOUND) from None
    except AdviceBusyError:
        raise HTTPException(status_code=429, detail=TOO_MANY) from None
    except (AdviceUnavailableError, ProjectionsUnavailableError):
        raise HTTPException(status_code=409, detail=NOT_OPEN) from None
    except UnexpectedPayloadError:
        raise HTTPException(status_code=502, detail=UNREADABLE) from None
    except PlatformUnavailableError:
        raise HTTPException(status_code=503, detail=UNAVAILABLE) from None
