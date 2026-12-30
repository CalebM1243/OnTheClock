"""Drafts made up from league settings, for the printable cheat sheet.

The cheat sheet is printed before draft night, often before the platform has a draft
room to read (an ESPN league's room opens an hour before its draft). So the server can
also work one out from the league's settings alone: a draft of that size, lineup and
scoring with nothing picked yet, advised and predicted like a live one.

Such a draft is a :class:`~ontheclock.sessions.hub.DraftSession` whose source sends its
context once and nothing more (:class:`SettingsSource`). The same settings get the same
session, so the prediction and advice services reuse their work for them; at most
:attr:`SheetSessions.max_sessions` are kept, the least recently asked dropped first.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Collection, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.board.own_calls import Call, with_calls, without_called
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.events import ContextLoaded, DraftEvent
from ontheclock.domain.models import DomainModel, DraftContext, DraftPick, RosterRequirements
from ontheclock.dynasty.live import rookie_keys
from ontheclock.engine import DraftSnapshot
from ontheclock.prediction.live import AvailabilityReport, PredictionUnavailableError
from ontheclock.recommend.auction import (
    AuctionAdvice,
    AuctionOption,
    AuctionUnavailableError,
    advise_auction,
    open_levels,
)
from ontheclock.recommend.live import LIVE_TEAM
from ontheclock.sanity.leagues import AUCTION_BUDGET, MAX_BENCH, MAX_TEAMS, League
from ontheclock.sessions.advice import AdviceService, ServedAdvice, auction_list, format_list
from ontheclock.sessions.hub import DraftSession
from ontheclock.sessions.predictions import PredictionService
from ontheclock.valuation.findings import Finding
from ontheclock.valuation.replacement import ReplacementLevels
from ontheclock.valuation.value import Baseline

SHEET_SLOTS = frozenset(
    {
        RosterSlot.QB,
        RosterSlot.RB,
        RosterSlot.WR,
        RosterSlot.TE,
        RosterSlot.FLEX,
        RosterSlot.WRRB_FLEX,
        RosterSlot.REC_FLEX,
        RosterSlot.SUPER_FLEX,
        RosterSlot.K,
        RosterSlot.DEF,
        RosterSlot.BENCH,
    }
)
"""The slots a league's settings may set: what a redraft of offensive players fills."""
MAX_STARTERS = 20
MAX_PER_STARTING_SLOT = 10

SHEET_DRAFT_PREFIX = "sheet-"
"""The draft id of a made-up draft: never a platform's id (those are numbers, or
``espn-`` and hex), so nothing the server keeps for real drafts can be reached by it."""


def check_slots(slots: Mapping[RosterSlot, int]) -> None:
    """A league's own lineup and bench as a page may send it; ``ValueError`` if not."""
    if any(slot not in SHEET_SLOTS for slot in slots):
        raise ValueError("only offensive, flex, K, DEF and bench slots can be set")
    starting = [n for slot, n in slots.items() if slot is not RosterSlot.BENCH]
    if not 1 <= sum(starting) <= MAX_STARTERS:
        raise ValueError(f"1 to {MAX_STARTERS} starting slots")
    if any(n > MAX_PER_STARTING_SLOT for n in starting):
        raise ValueError(f"at most {MAX_PER_STARTING_SLOT} of one starting slot")


def quarterbacks_of(slots: Mapping[RosterSlot, int]) -> Literal["1qb", "sf", "2qb"]:
    """The quarterback format a lineup makes (it picks the ADP list)."""
    if slots.get(RosterSlot.SUPER_FLEX, 0) > 0:
        return "sf"
    return "2qb" if slots.get(RosterSlot.QB, 0) >= 2 else "1qb"


class SheetSettings(DomainModel):
    """A league's settings, as the person enters them (or the page fills them in)."""

    platform: Literal["espn", "sleeper"] = "espn"
    """``espn``: ESPN's standard scoring for the receptions chosen, read the way the
    ESPN adapter reads an ESPN league. ``sleeper``: Sleeper's."""
    teams: int = Field(ge=2, le=MAX_TEAMS)
    lineup: Literal["1qb", "sf", "2qb"] = "1qb"
    scoring: Literal["ppr", "half", "std"] = "ppr"
    bench: int = Field(default=7, ge=0, le=MAX_BENCH)
    flex: int = Field(default=1, ge=0, le=3)
    kicker: bool = True
    te_premium: float = Field(default=0.0, ge=0, le=2)
    auction: bool = False
    """An auction instead of a snake draft."""
    budget: int = Field(default=AUCTION_BUDGET, ge=1, le=1000)
    """Each team's money, in an auction only ($200 is ESPN's and Sleeper's default)."""
    pass_td: Literal[4, 6] = 4
    """Points for a passing touchdown."""
    pool: Literal["all", "rookies"] = "all"
    """``rookies``: the board lists only that season's rookies. The values are worked out
    from every player, as for any sheet."""
    slot: int = Field(ge=1, le=MAX_TEAMS)
    """The person's place in the draft order (in an auction: any team; all start equal)."""
    slots: dict[RosterSlot, Annotated[int, Field(ge=0, le=MAX_BENCH)]] | None = Field(
        default=None, max_length=len(SHEET_SLOTS)
    )
    """The league's own lineup and bench, slot by slot (``None``: the usual one built from
    ``lineup``, ``flex``, ``kicker`` and ``bench``, which are then ignored). Only the
    offensive slots, flexes, K, DEF and the bench."""

    @model_validator(mode="after")
    def _check_slots(self) -> Self:
        if self.slots is not None:
            check_slots(self.slots)
        return self

    def roster(self) -> RosterRequirements | None:
        """The league's own lineup, if it was given."""
        if self.slots is None:
            return None
        return RosterRequirements(slots={s: n for s, n in self.slots.items() if n > 0})

    def _lineup(self) -> Literal["1qb", "sf", "2qb"]:
        """The quarterback format, from the slots when given (it picks the ADP list)."""
        return self.lineup if self.slots is None else quarterbacks_of(self.slots)

    def league(self, season: str) -> League:
        if self.slot > self.teams:
            raise ValueError("the draft slot must be one of the teams")
        return League(
            teams=self.teams,
            lineup=self._lineup(),
            scoring=self.scoring,
            bench=self.bench,
            te_premium=self.te_premium,
            kicker=self.kicker,
            flex=self.flex,
            season=season,
            as_espn=self.platform == "espn",
            auction=self.auction,
            budget=self.budget if self.auction else AUCTION_BUDGET,
            pass_td=self.pass_td,
        )

    def draft_id(self, season: str) -> str:
        """The same league settings (the slot aside) and season give the same draft."""
        # A field left at its usual value is left out, so the id is what it was before
        # the field existed.
        usual = {"slot"}
        if not self.auction or self.budget == AUCTION_BUDGET:
            usual.add("budget")
        if self.pass_td == 4:
            usual.add("pass_td")
        if self.pool == "all":
            usual.add("pool")
        text = self.model_dump_json(exclude=usual) + season
        return SHEET_DRAFT_PREFIX + hashlib.sha256(text.encode()).hexdigest()[:24]


def sheet_context(settings: SheetSettings, season: str) -> DraftContext:
    """The made-up draft: no league behind it (so no past drafts are looked up), and
    nothing picked."""
    league = settings.league(season)
    context = league.context(settings.draft_id(season))
    update: dict[str, object] = {"league_id": None}
    roster = settings.roster()
    if roster is not None:
        update["roster"] = roster
        update["settings"] = context.settings.model_copy(update={"rounds": roster.size})
    return context.model_copy(update=update)


class SettingsSource:
    """A draft source that has nothing to read: it sends the context and then waits,
    without ever calling a platform, until it is stopped."""

    def __init__(self, context: DraftContext) -> None:
        self.context = context
        self._sent = asyncio.Event()

    async def load_context(self) -> DraftContext:
        return self.context

    async def fetch_picks(self, context: DraftContext) -> list[DraftPick]:
        return []

    async def events(self) -> AsyncIterator[DraftEvent]:
        yield ContextLoaded(context=self.context)
        self._sent.set()
        await asyncio.Event().wait()  # until the session stops the feed

    @property
    def synced(self) -> bool:
        return self._sent.is_set()

    async def wait_synced(self) -> None:
        await self._sent.wait()


class SheetSessions:
    """The made-up drafts being asked about, the most recently asked last.

    A session is only stopped when nobody is using it (see :meth:`use`): more than
    ``max_sessions`` may be kept for as long as requests are inside all of them, and
    the extra ones go as soon as those requests are done."""

    def __init__(self, max_sessions: int = 6, ready_seconds: float = 5.0) -> None:
        if max_sessions < 1:
            raise ValueError("max_sessions must be >= 1")
        self.max_sessions = max_sessions
        self.ready_seconds = ready_seconds
        self._sessions: OrderedDict[str, DraftSession] = OrderedDict()
        self._users: dict[str, int] = {}
        self._lock = asyncio.Lock()
        self._closed = False

    def __len__(self) -> int:
        return len(self._sessions)

    @asynccontextmanager
    async def use(self, context: DraftContext) -> AsyncIterator[DraftSession]:
        """The session for this made-up draft, started and read, kept running while the
        block runs. Raises the session's ``SessionNotReadyError`` if its first read
        takes longer than ``ready_seconds`` (it can't: there is nothing to read)."""
        draft_id = context.draft_id
        async with self._lock:
            if self._closed:
                raise RuntimeError("the server is shutting down")
            session = self._sessions.get(draft_id)
            if session is None:
                session = DraftSession(draft_id, SettingsSource(context), monotonic=time.monotonic)
                session.start()
                self._sessions[draft_id] = session
            self._sessions.move_to_end(draft_id)
            self._users[draft_id] = self._users.get(draft_id, 0) + 1
            session.touch()
        try:
            await session.ready(self.ready_seconds)
            yield session
        finally:
            async with self._lock:
                left = self._users.get(draft_id, 1) - 1
                if left > 0:
                    self._users[draft_id] = left
                else:
                    self._users.pop(draft_id, None)
                await self._trim()

    async def _trim(self) -> None:
        """Stop the least recently asked sessions nobody is using, while too many are
        kept. (Called holding the lock.)"""
        for draft_id in list(self._sessions):
            if len(self._sessions) <= self.max_sessions:
                return
            if draft_id in self._users:
                continue
            await self._sessions.pop(draft_id).stop()

    async def close(self) -> None:
        async with self._lock:
            self._closed = True
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for session in sessions:
            await session.stop()


# ----------------------------------------------------------------- the sheet


MAX_BOARD = 400
"""Players listed for the tiers: more than a page holds."""
SHEET_OPTIONS = 200
"""Advice options sent (in an auction: the players with a price)."""
SHEET_ODDS = 300
POSITIONS_SHOWN = frozenset(
    {Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF}
)


class SheetPlayer(DomainModel):
    """One player for the sheet's tiers: every projected player still on the board, not
    only the advice's best options (those leave out the kickers and most backups)."""

    player_id: str
    name: str
    position: Position | None
    nfl_team: str | None = None
    points: float
    """Projected season points in the league's scoring (before research)."""
    value: float
    """Points over his position's replacement level on the board as it stands."""
    adp: float | None = None
    """His place on the list the platform's draft room shows for the league's format."""
    injury: str | None = None
    """His injury status as the projections list it (``IR``, ``Out``, ``Questionable``
    ...); ``None``: healthy or not given."""
    bye: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra={"x-omitted": True}
    )
    """His team's week off, from the season's schedule; left out when not known."""
    price: int | None = None
    """In an auction: what the room is likely to pay for him, in dollars."""
    bid_up_to: int | None = None
    """In an auction: the most to bid for him (his worth to the team, within its means)."""
    call: Call | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra={"x-omitted": True}
    )
    """The person's own call on him, counted in his numbers here. ``advice`` and
    ``availability`` don't have it."""
    listed_points: float | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra={"x-omitted": True}
    )
    """With ``call``: his projected points without it."""


class Sheet(DomainModel):
    snapshot: DraftSnapshot
    """The draft: its settings, teams and board (empty for a made-up one)."""
    advice: ServedAdvice
    availability: AvailabilityReport | None
    """The pick predictions for the person's next three picks; ``None`` in an auction
    or where the server has none (``no_odds_because`` says why)."""
    no_odds_because: str | None = None
    board: tuple[SheetPlayer, ...] = ()
    """Every projected player still on the board, most value first."""
    picks_from: Literal["sleeper", "ffc"] = "sleeper"
    """Whose average picks ``board`` holds (#2918)."""


def sheet_board(
    baselines: Sequence[Baseline],
    places: Mapping[str, float],
    replacement: Mapping[Position, float],
    taken: Collection[str],
    limit: int = MAX_BOARD,
    calls: Mapping[str, Call] | None = None,
) -> list[SheetPlayer]:
    """The players still on the board (not in ``taken``), most value first. ``baselines``
    are the listed ones; ``calls`` are the person's own, who are always listed."""
    calls = calls or {}
    points_of = {b.player_id: b.points for b in baselines}
    players = [
        SheetPlayer(
            player_id=b.player_id,
            name=b.name,
            position=b.position,
            nfl_team=b.nfl_team,
            points=round(b.points, 1),
            value=round(b.points - replacement.get(b.position, 0.0), 1),
            adp=places.get(b.player_id),
            injury=b.injury,
            call=calls.get(b.player_id),
            listed_points=round(points_of[b.player_id], 1) if b.player_id in calls else None,
        )
        for b in with_calls(baselines, calls)
        if b.player_id not in taken and b.position in POSITIONS_SHOWN
    ]
    players.sort(key=lambda p: (-p.value, p.adp if p.adp is not None else math.inf))
    return players[:limit] + [p for p in players[limit:] if p.call is not None]


def with_prices(players: Sequence[SheetPlayer], *sheets: AuctionAdvice | None) -> list[SheetPlayer]:
    """The players with the price and most-to-bid of the first auction advice in
    ``sheets`` that lists them (the served advice first: it has the research)."""
    listed: dict[str, AuctionOption] = {}
    for sheet in reversed(sheets):
        if sheet is not None:
            listed.update({option.player_id: option for option in sheet.options})
    return [
        p.model_copy(update={"price": o.price, "bid_up_to": o.bid_up_to})
        if (o := listed.get(p.player_id)) is not None
        else p
        for p in players
    ]


async def _every_price(
    advice: AdviceService,
    session: DraftSession,
    manager_id: str,
    baselines: Sequence[Baseline],
    rows: Sequence[SleeperStatRow],
    findings: Iterable[Finding] = (),
) -> AuctionAdvice | None:
    """An auction's prices for every player on the board, not only the advice's best
    options (worked out like them, without research), off the event loop."""
    engine = session.engine.copy()
    context = engine.context
    adp = auction_list(context, rows, advice.espn_places(context) if advice.espn_places else None)
    if not adp:
        return None
    try:
        full, *_ = await asyncio.to_thread(
            advise_auction,
            engine,
            manager_id,
            baselines,
            findings,
            adp=adp,
            team=LIVE_TEAM,
            options=MAX_BOARD,
        )
    except AuctionUnavailableError:
        return None
    return full


async def make_sheet(
    advice: AdviceService,
    predictions: PredictionService,
    session: DraftSession,
    manager_id: str,
    client: str | None,
    *,
    owner: bool = False,
    rookies: bool = False,
    calls: Mapping[str, Call] | None = None,
) -> Sheet:
    """The sheet for ``manager_id`` in the session's draft as it stands. Raises what the
    advice raises; missing predictions only leave the odds out (``PredictionBusyError``
    is raised: ask again). ``calls``: the person's own calls on players, which count in
    ``board`` alone."""
    report: AvailabilityReport | None = None
    no_odds: str | None = None
    try:
        report = await predictions.availability(session, manager_id, client=client)
    except PredictionUnavailableError as exc:  # not set up, an auction, too few teams...
        no_odds = str(exc)
    served = await advice.advice(session, manager_id, client=client, owner=owner)
    engine = session.engine
    context = engine.context
    inputs = await advice.inputs(session, owner=owner)
    board = inputs.store.board(inputs.payload, context.scoring)
    snapshot = engine.snapshot()
    taken = engine.taken_player_keys()  # picks, and keepers with no pick on the board yet
    calls = calls or {}
    everyone = with_calls(board.baselines, calls)
    findings: Sequence[Finding] = ()
    levels: ReplacementLevels | None = None
    if calls:
        researched = inputs.researched.findings if inputs.researched is not None else ()
        findings = without_called(researched, calls)
        levels = await asyncio.to_thread(open_levels, engine.copy(), everyone, findings)
    listed = board.baselines
    if rookies:
        only = rookie_keys(inputs.payload.rows, int(context.season))
        listed = tuple(b for b in listed if b.player_id in only)
    players = sheet_board(
        listed,
        format_list(context, inputs.payload.rows),
        served.advice.replacement if levels is None else levels.points,
        taken,
        calls=calls,
    )
    if served.advice.auction is not None:
        every = await _every_price(
            advice, session, manager_id, everyone, inputs.payload.rows, findings
        )
        # With a call the most to bid changes for others too: the served advice has none.
        served_prices = () if calls else (served.advice.auction,)
        players = with_prices(players, *served_prices, every)
    if report is not None and len(report.players) > SHEET_ODDS:
        report = report.model_copy(update={"players": report.players[:SHEET_ODDS]})
    return Sheet(
        snapshot=snapshot,
        advice=served.top(SHEET_OPTIONS),
        availability=report,
        no_odds_because=no_odds or served.no_odds_because,
        board=tuple(players),
    )
