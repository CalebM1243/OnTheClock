"""This week's lineup and waiver moves for one team (docs/WAIVERS.md). Read-only: it
never submits a claim, and every answer says how old its data is.

* ``GET /api/v1/sleeper/leagues/{league_id}/waivers?user=``: a live Sleeper league,
  read by the server.
* ``POST /api/v1/espn/leagues/{league_id}/waivers``: an ESPN league from the snapshot
  the extension read with the person's login; the answer is kept (in memory) so that
  ``GET /api/v1/espn/leagues`` and ``GET /api/v1/espn/leagues/{league_id}/waivers``
  show it on the League page."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Annotated, Literal
from weakref import WeakValueDictionary

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request
from pydantic import Field, ValidationError
from pydantic.config import JsonDict

from ontheclock.account_data import forget_if_deleted
from ontheclock.accounts import Account
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.espn.mapping import LINEUP_SLOTS
from ontheclock.adapters.espn.projections import EspnProjections
from ontheclock.adapters.sleeper import reading_fresh
from ontheclock.adapters.sleeper.seasons import GUILLOTINE_TYPE, obj
from ontheclock.api.espn import _body, _parse
from ontheclock.api.listed import listed_players, with_names
from ontheclock.api.security import Caller, limit_client, require_token
from ontheclock.api.turns import TooManyWaiting, places_of, turns_of
from ontheclock.config import Settings
from ontheclock.domain.enums import LeagueKind, RosterSlot
from ontheclock.domain.models import DomainModel, ExtensionModel
from ontheclock.dynasty.current_chart import current_chart
from ontheclock.dynasty.trade_value import Chart, TradeFormat
from ontheclock.features import STAND_IN, feature_on
from ontheclock.keep_seconds import keep_for
from ontheclock.league_copies import (
    Apply,
    Copy,
    Kind,
    keep_copy,
    read_ran_out,
    restore_each,
    restore_kinds,
    restored,
)
from ontheclock.lineups.espn import espn_week, keep_espn_week
from ontheclock.lineups.league import LineupWeek
from ontheclock.playoffodds.espn_title import keep_espn_lines
from ontheclock.powerrank.store import KEEP_SECONDS, PowerStore
from ontheclock.sessions.advice import AdviceService, ProjectionStore, current_draft_season
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.sessions.kept import KeptCopies
from ontheclock.sessions.sheet import SHEET_SLOTS
from ontheclock.trades.espn import espn_trade_league
from ontheclock.trades.store import get_trade_store_of
from ontheclock.waivers.addable import Add, add_now_first, look_again
from ontheclock.waivers.elimination import (
    GuillotineView,
    guillotine_view,
    is_guillotine,
    league_advice,
)
from ontheclock.waivers.elimination_sleeper import is_guillotine as is_sleeper_guillotine
from ontheclock.waivers.espn import EspnWaiverSnapshot, SleeperStatus, kickoffs, season_ended
from ontheclock.waivers.espn_form import LOOK_SECONDS, EspnForm
from ontheclock.waivers.espn_inputs import EspnInputs
from ontheclock.waivers.espn_keepers import Held, MyPlayer, held_of, kept_of
from ontheclock.waivers.espn_news import (
    EspnNews,
    News,
    newer_statuses,
    week_points,
    with_reserve_facts,
    with_sleeper_word,
)
from ontheclock.waivers.espn_numbers import EspnNumbers
from ontheclock.waivers.espn_store import EspnWaiverStore, Kept, LeagueShape
from ontheclock.waivers.keeping import KeepingAdvice, ReadChart
from ontheclock.waivers.kickoff_times import Matchup, sleeper_kickoffs
from ontheclock.waivers.last_pool import with_last_pool
from ontheclock.waivers.last_week import in_last_week
from ontheclock.waivers.live import LiveAdvice, LiveMove, LivePlayer, LockHold
from ontheclock.waivers.matchup import Candidate, GameLines, picks
from ontheclock.waivers.news import news_window, refresh_seconds
from ontheclock.waivers.resting import LAST_WEEK, settled_notes
from ontheclock.waivers.season_end import season_over_text
from ontheclock.waivers.service import LeagueNotReadyError, WaiverService, opener_near
from ontheclock.waivers.sleeper_average import SleeperAverage
from ontheclock.waivers.spot_pool import SpotPool

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class WaiverPlayer(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    injury: str | None
    projected: float
    """Projected points this week, in the league's scoring."""
    per_game: float
    updated_at: datetime | None = None
    """When Sleeper last updated his projection for this week (the age of the news
    behind a suggestion about him); ``None`` when not given (ESPN)."""
    status_changed: bool = False
    """ESPN: ``injury`` is newer news from Sleeper than the ESPN read."""
    averaged: bool = False
    """ESPN: ``projected`` is the average of ESPN's and Sleeper's numbers."""
    counted: float | None = None
    """What the advice counts him for this week where that isn't ``projected`` (a
    Questionable player before the inactive list is out); ``None`` when the same."""


AddState = Literal["now", "claim", "no", "unknown"]


class WaiverMove(DomainModel):
    add: WaiverPlayer
    drop: WaiverPlayer | None
    gain: float
    """Expected points added over the next four weeks (this week counting most)."""
    bid: int | None
    over_limit: int | None = None
    """The league's limit at ``add``'s position, when the move would go over it."""
    to_ir: WaiverPlayer | None
    """Who to move to an open IR slot to make room, in place of a drop."""
    weeks_left: int | None
    """A late guillotine bid: ``gain`` is over this many weeks, all that are left."""
    from_next_week: bool
    """His game this week has started: the points all come from later weeks."""
    addable: AddState | None = None
    """Whether he can be added ``now``, only claimed (``claim``), not today (``no``) or
    it can't be told (``unknown``); ``None``: not worked out."""
    after: list[WaiverPlayer] = Field(default_factory=list)
    """The players added by the moves above this one that it only makes sense after
    (alone on today's roster it would gain less than the floor); empty when it stands
    on its own."""
    drop_starts: bool = False
    """With ``after``: the player dropped starts in this week's best lineup."""


class WaiverIrReturn(DomainModel):
    """A player in an IR slot who may no longer be there."""

    player: WaiverPlayer
    drop: WaiverPlayer | None
    """Who to cut for him when the roster is full."""
    to_ir: WaiverPlayer | None
    """Or who takes the IR slot instead, so nobody is cut."""
    no_room: bool = False
    """The roster is full and nobody on it may be dropped."""


class WaiverTrend(DomainModel):
    """A player being added fast across Sleeper who is free in this league."""

    player: WaiverPlayer
    adds: int
    """Adds across Sleeper leagues in the last day (data from Sleeper)."""
    gain: float
    """What adding him, dropping ``drop``, is worth to this roster (may be below 0)."""
    drop: WaiverPlayer | None
    worth_claim: bool
    """Whether the gain clears the helper's floor for a move (the page says so)."""
    to_ir: WaiverPlayer | None
    over_limit: int | None = None
    """As for a move."""
    addable: AddState | None = None
    """Whether he can be added ``now``, only claimed (``claim``), not today (``no``) or
    it can't be told (``unknown``); ``None``: not worked out."""


OMITTED: JsonDict = {"x-omitted": True}
"""Marks a flag that is left out of the answer while it is off (as in the Lineup answer)."""


class WaiverAlert(DomainModel):
    """News that changes a player's value (docs/WAIVERS.md)."""

    kind: Literal["injury", "rising"]
    """``injury`` (a rostered player's status) or ``rising`` (a free player added fast)."""
    player: WaiverPlayer
    in_lineup: bool
    points_at_stake: float
    """Points over ``weeks`` (best lineup each week): what the status costs the roster,
    or what adding the free player brings."""
    weeks: int
    """This week through the league's last regular-season week (1 in the playoffs)."""
    action: Literal["sit", "replace", "watch", "claim", "played"]
    """``sit``, ``replace``, ``watch``, ``claim`` or ``played`` (his game has started, so
    only the weeks after this one count)."""
    replacement: WaiverMove | None = None
    adds: int | None = None
    """Adds across Sleeper leagues in the last day (``rising`` only)."""
    over_limit: int | None = None
    """``rising``: the limit at his position, when claiming him would go over it."""
    in_set_lineup: bool | None = None
    """``injury``: whether he is in the lineup the person set (ESPN's slots, Sleeper's
    starters); ``None``: not known."""
    started: bool = False
    """``injury``: his game this week has started."""
    best_ball: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """Sleeper best ball: the lineup sets itself, so he is never told to sit."""
    inactives_out: bool = False
    """``injury``, Questionable: the inactive list is out and his number is counted in full
    (the alert doesn't ask to check the inactives); not set for a number of 0."""


class WaiverStream(DomainModel):
    """A defense worth swapping in for this week only, by the betting line."""

    add: WaiverPlayer
    add_points: float
    """Expected points this week from the line, in default scoring."""
    current: WaiverPlayer | None
    """The starter it is compared with; ``None`` when the spot is empty."""
    current_points: float
    drop: WaiverPlayer | None
    needs_drop: bool
    """The roster is full and no defense is there to drop: someone else must go."""
    bid: int | None
    """0 in FAAB leagues; ``None`` in a waiver-order league, or when he can be added
    now (no claim, so no bid)."""
    addable: AddState | None = None
    """Whether he can be added ``now``, only claimed (``claim``), not today (``no``) or
    it can't be told (``unknown``); ``None``: not worked out."""


class GuillotineTeam(DomainModel):
    team_id: int
    name: str
    mine: bool
    budget_left: int | None
    """FAAB left, as ESPN shows it; ``None``: unknown."""
    waiver_rank: int | None


class GuillotineGone(DomainModel):
    """A team that has been knocked out."""

    team_id: int
    name: str
    mine: bool
    week: int | None
    """The week it went out; ``None`` when the platform didn't say."""


class Guillotine(DomainModel):
    """A guillotine league: who is still in and what each can bid."""

    weeks_left: int
    """Weeks still to be played, this one included."""
    final_week: int
    teams: list[GuillotineTeam]
    """Teams still in, most money first."""
    teams_out: int
    out: list[GuillotineGone] = Field(default_factory=list)
    """Every team that is out, latest first; those with no week said come last."""
    you_are_out: bool
    out_week: int | None
    """The week ESPN marks your team out; ``None`` while in, or when it was told from an
    empty roster because ESPN said nothing."""
    uses_faab: bool
    over: bool
    """The season is decided: one team is left or the last week is past."""

    @classmethod
    def of(cls, view: GuillotineView) -> Guillotine:
        state = view.state
        richest = sorted(
            state.alive,
            key=lambda t: (
                t.budget_left is None,  # unknown money last
                -(t.budget_left or 0),
                t.waiver_rank or 99,
                t.team_id,
            ),
        )
        return cls(
            weeks_left=state.weeks_left,
            final_week=state.final_week,
            teams=[
                GuillotineTeam(
                    team_id=t.team_id,
                    name=view.names[t.team_id],
                    mine=t.team_id == view.my_team,
                    budget_left=t.budget_left,
                    waiver_rank=t.waiver_rank,
                )
                for t in richest
            ],
            teams_out=len(state.out),
            out=[
                GuillotineGone(
                    team_id=team, name=view.names[team], mine=team == view.my_team, week=week
                )
                for team, week in sorted(
                    state.out.items(), key=lambda o: (o[1] is None, -(o[1] or 0), o[0])
                )
            ],
            you_are_out=view.my_team in state.out,
            out_week=state.out.get(view.my_team),
            uses_faab=view.uses_faab,
            over=view.over,
        )


class WaiverAdvice(DomainModel):
    week: int
    season: int | None = None
    """The season the advice is about (``None``: not known)."""
    starters: list[str]
    roster: list[WaiverPlayer]
    moves: list[WaiverMove]
    """In order: each move assumes the ones before it were made."""
    budget_left: int | None
    projections_at: datetime | None
    """When this week's projections (and the injury news in them) were read."""
    trending: list[WaiverTrend]
    """Most added first; empty when Sleeper's trending list couldn't be read."""
    trending_at: datetime | None
    news_window: str | None = None
    """``waiver run`` or ``game day`` when news moves fast and the server reads it
    more often; ``None`` otherwise."""
    refresh_seconds: int | None = None
    """How old this week's projections may get before the server reads them again:
    the page can ask again after this long. ``None`` for ESPN (the extension sends)."""
    alerts: list[WaiverAlert]
    """News that changes player value, biggest first."""
    played: list[str] = Field(default_factory=list)
    """Roster players whose game this week has started."""
    injuries_at: datetime | None = None
    """ESPN: when the injury news used was read from Sleeper; ``None`` when the statuses
    are ESPN's own."""
    ir_returns: list[WaiverIrReturn]
    """Players to take out of IR, before any move."""
    streams: list[WaiverStream] = Field(default_factory=list)
    """Defense swaps for this week (apart from ``moves``)."""
    lines_at: datetime | None = None
    """When the betting lines (from nflverse) were read; ``None`` when there are none
    to go by, or the league starts no DEF."""
    resting: list[str] = Field(default_factory=list)
    """In week 18: a line for each club, of a player here or suggested, whose seed is
    settled."""
    has_defenders: bool = False
    """The league starts, or the team holds, individual defensive players."""
    best_ball: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """Sleeper best ball: the lineup sets itself, so no one is told to bench a player."""
    last_week: bool = Field(
        default=False, exclude_if=lambda v: not v, json_schema_extra={"x-omitted": True}
    )
    """This is the league's last week: there are no next weeks for a move to pay off in."""
    weekly_source: str = "sleeper"
    """Where this week's numbers came from: ``sleeper``; or, when Sleeper's can't be
    read, our ``own`` forecast or the season estimate (``form``)."""
    small_moves: bool = False
    """Moves may be worth as little as 2 points, up to 4 of them (the owner's Sleeper
    leagues, where that was tested)."""
    wednesday_forecast: bool = False
    """The moves are valued with our Wednesday forecast (QB, RB, WR, TE)."""
    lock_hold: LockHold = ""
    """ESPN: why there is no move, when locked roster spots are the reason."""
    keeps_players: bool = False
    """The league keeps players from year to year: the moves count this season only, and
    players worth keeping are never the drop."""
    guillotine: Guillotine | None = None
    """Set for a guillotine league only."""
    look_again: datetime | None = None
    """Wednesday to Saturday: when on Sunday to look again (late news often changes the
    moves)."""
    adds_off: bool = Field(
        default=False, exclude_if=lambda v: not v, json_schema_extra={"x-omitted": True}
    )
    """The league has pickups switched off now (Sleeper): nobody can be added, so no move, no
    defense and no free player is listed."""

    def without_adds(self) -> WaiverAdvice:
        """The same answer for a league with pickups switched off (issue #1565): what a pickup
        needs is left out, and the news about the team's own players stays."""
        alerts = [
            a.model_copy(update={"replacement": None}) for a in self.alerts if a.kind != "rising"
        ]
        return self.model_copy(
            update={
                "adds_off": True,
                "moves": [],
                "streams": [],
                "lines_at": None,
                "trending": [],
                "trending_at": None,
                "alerts": alerts,
                "budget_left": None,
                "lock_hold": "",
                "look_again": None,
            }
        )

    def as_best_ball(self) -> WaiverAdvice:
        """The same answer for a Sleeper best ball league (issue #1227): no news says to sit."""
        alerts = [a.model_copy(update={"best_ball": True}) for a in self.alerts]
        return self.model_copy(update={"best_ball": True, "alerts": alerts})

    @classmethod
    def of(cls, advice: LiveAdvice, view: GuillotineView | None = None) -> WaiverAdvice:
        return cls(
            guillotine=None if view is None else Guillotine.of(view),
            week=advice.week,
            season=advice.season,
            starters=list(advice.starters),
            roster=[_player(p) for p in advice.roster],
            moves=[_move(m, advice.addable) for m in advice.moves],
            budget_left=advice.budget_left,
            projections_at=advice.projections_at,
            trending=[
                WaiverTrend(
                    player=_player(t.player),
                    adds=t.adds,
                    gain=round(t.gain, 1),
                    drop=None if t.drop is None else _player(t.drop),
                    worth_claim=t.worth_claim,
                    over_limit=t.over_limit,
                    to_ir=None if t.to_ir is None else _player(t.to_ir),
                    addable=_addable(advice.addable, t.player.player_id),
                )
                for t in advice.trending
            ],
            trending_at=advice.trending_at,
            news_window=advice.news_window,
            refresh_seconds=advice.refresh_seconds,
            injuries_at=advice.injuries_at,
            played=sorted(advice.started),
            alerts=[
                WaiverAlert(
                    kind=a.kind.value,
                    player=_player(a.player),
                    in_lineup=a.in_lineup,
                    points_at_stake=round(a.points_at_stake, 1),
                    action=a.action.value,
                    weeks=a.weeks,
                    replacement=None
                    if a.replacement is None
                    else _move(a.replacement, advice.addable),
                    adds=a.adds,
                    over_limit=a.over_limit,
                    in_set_lineup=a.in_set_lineup,
                    started=a.started,
                    inactives_out=a.player.doubt_settled,
                )
                for a in advice.alerts
            ],
            has_defenders=advice.has_defenders,
            last_week=in_last_week(advice),
            weekly_source=advice.weekly_source,
            small_moves=advice.small_moves,
            wednesday_forecast=advice.wednesday_forecast,
            lock_hold=advice.lock_hold,
            keeps_players=isinstance(advice, KeepingAdvice),
            ir_returns=[
                WaiverIrReturn(
                    player=_player(r.player),
                    drop=None if r.drop is None else _player(r.drop),
                    to_ir=None if r.to_ir is None else _player(r.to_ir),
                    no_room=r.no_room,
                )
                for r in advice.ir_returns
            ],
        )


async def streamed(
    advice: LiveAdvice, lines: GameLines, view: GuillotineView | None = None
) -> WaiverAdvice:
    """The answer with this week's defense swaps, picked as it is asked for (a game
    may have started since the league was read)."""
    out = await _rested(WaiverAdvice.of(advice, view), advice.season, lines)
    week = None if advice.season is None else await lines.week(advice.season, advice.week)
    out = out.model_copy(update={"look_again": look_again(lines.now(), week)})
    pool = advice.stream_pool
    if pool is None or not pool.spots or advice.season is None:
        return out
    if week is None:
        return out
    players = {p.player_id: p for p in (*pool.mine, *pool.free)}
    free = pool.free
    if add_now_first(lines.now(), week):
        # A swap is for this week only: on Sunday, only what can be made at once.
        late = (Add.CLAIM, Add.NO)
        free = tuple(p for p in free if advice.addable.get(p.player_id) not in late)
    found = picks(
        week,
        pool.spots,
        [Candidate(p.player_id, p.team) for p in pool.mine],
        [Candidate(p.player_id, p.team) for p in free],
        lines.now(),
        pool.frozen,
    )
    # A swap that shares a player with one of the helper's moves can't be made as well.
    moving = {m.add.player_id for m in advice.moves}
    moving |= {m.drop.player_id for m in advice.moves if m.drop is not None}
    # Each move with neither a drop nor a trip to IR takes one of the open spots.
    spots, min_bid = 0 if pool.full else 1, 0
    if isinstance(pool, SpotPool):
        spots, min_bid = pool.open_spots, pool.min_bid
    spots -= sum(1 for m in advice.moves if not (m.drop or m.to_ir))
    money = _money_after(advice, min_bid)
    streams = []
    for s in found:
        if s.add in moving or s.drop in moving:
            continue
        bid = None
        if money is not None and advice.addable.get(s.add) != Add.NOW:
            if money < min_bid:
                continue
            bid = min_bid
            money -= bid
        streams.append(
            WaiverStream(
                add=_player(players[s.add]),
                add_points=round(s.add_points, 1),
                current=None if s.current is None else _player(players[s.current]),
                current_points=round(s.current_points, 1),
                drop=None if s.drop is None else _player(players[s.drop]),
                needs_drop=s.drop is None and spots <= 0,
                bid=bid,
                addable=_addable(advice.addable, s.add),
            )
        )
        if s.drop is None:
            spots -= 1
    return out.model_copy(update={"streams": streams, "lines_at": week.read_at})


def _money_after(advice: LiveAdvice, min_bid: int) -> int | None:
    """What is left for a defense claim once the claims listed are won (``None``: no
    bidding). Without a minimum a swap bids $0, so nothing is taken off."""
    if advice.budget_left is None or not min_bid:
        return advice.budget_left
    claimed = (m for m in advice.moves if advice.addable.get(m.add.player_id) != Add.NOW)
    return advice.budget_left - sum(m.bid or 0 for m in claimed)


async def _settled(snapshot: EspnWaiverSnapshot, lines: GameLines) -> frozenset[str]:
    """The clubs with a settled seed, for bids before week 18; empty until worked out."""
    if snapshot.period != LAST_WEEK:
        return frozenset()
    return await lines.settled_clubs(snapshot.season) or frozenset()


async def _rested(out: WaiverAdvice, season: int | None, lines: GameLines) -> WaiverAdvice:
    """The answer with the clubs that may rest their starters, in week 18."""
    if season is None or out.week != LAST_WEEK:
        return out
    clubs = await lines.settled_clubs(season)
    if clubs is None:
        return out
    teams = {p.team for p in (*out.roster, *(m.add for m in out.moves))}
    return out.model_copy(update={"resting": settled_notes(clubs, teams)})


def _addable(states: Mapping[str, Add], player_id: str) -> AddState | None:
    state = states.get(player_id)
    return None if state is None else state.value


def _move(m: LiveMove, states: Mapping[str, Add]) -> WaiverMove:
    state = _addable(states, m.add.player_id)
    return WaiverMove(
        addable=state,
        add=_player(m.add),
        drop=None if m.drop is None else _player(m.drop),
        gain=round(m.gain, 1),
        weeks_left=m.weeks_left,
        bid=None if state == "now" else m.bid,
        over_limit=m.over_limit,
        to_ir=None if m.to_ir is None else _player(m.to_ir),
        from_next_week=m.from_next_week,
        after=[_player(p) for p in m.after],
        drop_starts=m.drop_starts,
    )


def counted_if_less(p: LivePlayer) -> float | None:
    """:attr:`WaiverPlayer.counted`."""
    if p.chance == 0.0 or round(p.counted, 1) == round(p.this_week, 1):
        return None
    return round(p.counted, 1)


def _player(p: LivePlayer) -> WaiverPlayer:
    return WaiverPlayer(
        player_id=p.player_id,
        name=p.name,
        position=None if p.position is None else p.position.value,
        team=p.team,
        injury=p.injury,
        # Ruled out: nothing this week, as the Lineup tab counts him.
        projected=0.0 if p.chance == 0.0 else round(p.this_week, 1),
        per_game=round(p.per_game, 1),
        updated_at=p.updated_at,
        status_changed=p.status_changed,
        averaged=p.averaged,
        counted=counted_if_less(p),
    )


def game_lines_of(app: FastAPI) -> GameLines:
    lines: GameLines | None = getattr(app.state, "game_lines", None)
    if lines is None:
        # The client is looked up at each read: the capture loop asks for the lines
        # while the server is starting, before there is one.
        async def times(season: int, week: int) -> Mapping[Matchup, datetime]:
            return await sleeper_kickoffs(app.state.sleeper_client)(season, week)

        async def current() -> tuple[int, int] | None:
            state = obj(await app.state.sleeper_client.get_raw_nfl_state())
            season, week = state.get("season"), state.get("week")
            if state.get("season_type") == "pre" and opener_near(state, datetime.now(UTC)):
                week = 1  # the days before week 1 (see waivers.service.week_to_advise)
            elif state.get("season_type") != "regular" or not isinstance(week, int):
                return None
            return (int(str(season)), week) if str(season).isdecimal() else None

        settings: Settings | None = getattr(app.state, "settings", None)
        keep = KeptCopies(None if settings is None else settings.kept_dir)
        fallback = settings is not None and settings.schedule_fallback
        lines = GameLines(times=times, keep=keep, current=current, fallback=fallback)
        app.state.game_lines = lines
    return lines


def get_game_lines(request: Request) -> GameLines:
    return game_lines_of(request.app)


Lines = Annotated[GameLines, Depends(get_game_lines)]


def _sleeper_average(app: FastAPI) -> SleeperAverage | None:
    """ESPN's number for Sleeper lineups; ``None``: switched off
    (``sleeper_projection_average``)."""
    if not app.state.settings.sleeper_projection_average:
        return None

    def players() -> SleeperPlayerList | None:
        advice: AdviceService | None = getattr(app.state, "advice", None)
        return None if advice is None else advice.players

    projections = EspnProjections()
    app.state.espn_projections = projections  # /healthz shows whether its last read worked
    return SleeperAverage(projections, players)


def _dynasty_chart(app: FastAPI) -> ReadChart:
    async def read(fmt: TradeFormat) -> Chart | None:
        store: ProjectionStore | None = getattr(app.state, "projections", None)
        found = None if store is None else await current_chart(store, fmt, current_draft_season())
        return None if found is None else found[0]

    return read


def get_waivers_of(app: FastAPI) -> WaiverService:
    service: WaiverService | None = getattr(app.state, "waivers", None)
    if service is None:
        service = WaiverService(
            app.state.sleeper_client,
            in_season_form=app.state.settings.in_season_form,
            stand_in=getattr(app.state, "stand_in", None),
            wednesday=getattr(app.state, "wednesday", None),
            lines=game_lines_of(app),
            average=_sleeper_average(app),
            dynasty_chart=_dynasty_chart(app),
        )
        app.state.waivers = service
    return service


def get_waivers(request: Request) -> WaiverService:
    return get_waivers_of(request.app)


async def league_place(request: Request) -> AsyncIterator[None]:
    """FastAPI dependency: a Sleeper league page waits for its account's others."""
    async with places_of(request.app).place(_caller_key(request)):
        yield


@router.get(
    "/sleeper/leagues/{league_id}/waivers",
    response_model=WaiverAdvice,
    dependencies=[Depends(league_place)],
)
async def league_waivers(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    user: Annotated[str, Query(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username")],
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    refresh: Annotated[
        bool, Query(description="read this week's news again (if a minute old)")
    ] = False,
) -> WaiverAdvice:
    try:
        # Refresh reads Sleeper again rather than from what other people's pages kept.
        with reading_fresh() if refresh else nullcontext():
            advice = await service.advice(
                league_id, user, refresh=refresh, lines=lines, owner=feature_on(request, STAND_IN)
            )
        out = await streamed(advice, lines, advice.guillotine)
        if advice.guillotine is None and await service.is_best_ball(league_id):
            out = out.as_best_ball()
        out = out.without_adds() if await service.adds_off(league_id) else out
        return with_names(out, listed_players(request.app))
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LeagueNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


LEAGUE_STATUSES = frozenset({"pre_draft", "drafting", "in_season", "complete"})
"""The league states Sleeper's own ``status`` takes. Anything else is passed on as null."""


def league_status(value: object) -> str | None:
    """Sleeper's league ``status`` when it is one we know, else ``None``."""
    return value if isinstance(value, str) and value in LEAGUE_STATUSES else None


def league_draft_id(value: object) -> str | None:
    """Sleeper's ``draft_id`` when it is a number, else ``None``."""
    return value if isinstance(value, str) and value.isdecimal() and len(value) <= 25 else None


_KINDS = (LeagueKind.REDRAFT, LeagueKind.KEEPER, LeagueKind.DYNASTY, LeagueKind.GUILLOTINE)


def league_kind(league: dict[str, object]) -> LeagueKind | None:
    """Sleeper's ``settings.type``: 0 redraft, 1 keeper, 2 dynasty, 3 guillotine."""
    settings = league.get("settings")
    value = settings.get("type") if isinstance(settings, dict) else None
    return _KINDS[value] if type(value) is int and 0 <= value < len(_KINDS) else None


class SleeperLeagueFormat(DomainModel):
    guillotine: bool
    """A guillotine ("Chopped") league: no head-to-head games."""
    name: str | None = None
    """Other people's text: cut to :data:`MAX_LEAGUE_NAME` characters, never logged."""
    status: str | None = None
    """``pre_draft``, ``drafting``, ``in_season`` or ``complete``; ``None``: not sent or odd."""
    draft_id: str | None = None
    """The league's draft, when Sleeper names one."""
    has_players: bool | None = None
    """Before and during the draft only: whether any team already has players (a dynasty
    league's rookie draft); ``None``: not asked, or Sleeper couldn't say."""
    draft_slot: int | None = None
    """Only when ``user`` was given: that user's seat in :attr:`draft_id`'s draft order;
    ``None``: no user, order not set, user not in the draft, or a read failed."""

    league_kind: LeagueKind | None = None
    """Whether teams keep no player, some or all; ``None``: not sent or an unknown kind."""
    kept: list[str] | None = None
    """A keeper league before its draft only: the players its teams have chosen to keep, or
    all that their rosters hold once last season's players are gone. ``None``: not such a
    league, or the rosters can't say."""
    keepers_unset: bool = False
    """A keeper league before its draft whose rosters still hold more players than a team may
    keep (last season's players), with no keeper chosen: :attr:`kept` is ``None``."""


@router.get("/sleeper/leagues/{league_id}/format", response_model=SleeperLeagueFormat)
async def sleeper_league_format(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[WaiverService, Depends(get_waivers)],
    user: Annotated[
        str | None,
        Query(
            pattern=r"^[A-Za-z0-9_]{1,40}$",
            description="Sleeper username, to find your seat in the league's draft",
        ),
    ] = None,
) -> SleeperLeagueFormat:
    """What kind of league this is, for the League page's tabs. With ``user``, also that
    user's draft seat (``draftSlot``), so the draft panel can skip "Which team is yours?"."""
    try:
        league = obj(await service.client.get_raw(f"/league/{league_id}"))
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
    name = league.get("name")
    status = league_status(league.get("status"))
    draft_id = league_draft_id(league.get("draft_id"))
    rosters = (
        await _rosters(request, service, league_id) if status in ("pre_draft", "drafting") else None
    )
    has_players = None if rosters is None else any(_players_of(roster) for roster in rosters)
    kind = league_kind(league)
    kept, keepers_unset = (
        _kept(league, rosters)
        if kind == "keeper" and status == "pre_draft" and rosters is not None and has_players
        else (None, False)
    )
    return SleeperLeagueFormat(
        guillotine=is_sleeper_guillotine(league),
        name=name.strip()[:MAX_LEAGUE_NAME] or None if isinstance(name, str) else None,
        status=status,
        draft_id=draft_id,
        has_players=has_players,
        league_kind=kind,
        kept=kept,
        keepers_unset=keepers_unset,
        draft_slot=await _draft_slot(request, service, user, draft_id)
        if user is not None and draft_id is not None
        else None,
    )


async def _draft_slot(
    request: Request, service: WaiverService, username: str, draft_id: str
) -> int | None:
    """The user's seat in the draft order, or ``None`` when the order isn't set, the user
    isn't in it, or any read fails: extra reads never turn a good answer into an error.
    Two more Sleeper calls, so it waits for the account's others (:func:`league_place`)."""
    try:
        async with places_of(request.app).place(_caller_key(request)):
            found = await service.client.get_user(username)
            draft = await service.client.get_draft(draft_id)
    except (TooManyWaiting, NotFoundError, UnexpectedPayloadError, PlatformUnavailableError):
        return None
    slot = (draft.draft_order or {}).get(found.user_id)
    return slot if slot is not None and slot >= 1 else None


async def _rosters(request: Request, service: WaiverService, league_id: str) -> list[object] | None:
    """The league's rosters as Sleeper sends them; ``None`` when they can't be read. A second
    Sleeper call, so it waits for the account's others (:func:`league_place`)."""
    try:
        async with places_of(request.app).place(_caller_key(request)):
            rosters = await service.client.get_raw(f"/league/{league_id}/rosters")
    except (TooManyWaiting, NotFoundError, UnexpectedPayloadError, PlatformUnavailableError):
        return None
    return rosters if isinstance(rosters, list) else None


def _players_of(roster: object) -> list[str]:
    """The player ids one roster lists."""
    players = roster.get("players") if isinstance(roster, dict) else None
    if not isinstance(players, list):
        return []
    return [p for p in players if isinstance(p, str) and 0 < len(p) <= MAX_PLAYER_ID]


def _chosen(roster: object) -> list[str]:
    """The keepers a team has chosen: Sleeper lists them beside all its players, who stay on
    the roster (and may be chosen instead) until the draft begins."""
    return _players_of({"players": roster.get("keepers")} if isinstance(roster, dict) else None)


def _kept(league: dict[str, object], rosters: list[object]) -> tuple[list[str] | None, bool]:
    """A keeper league's kept players before its draft, and whether they aren't set yet: from
    the spring Sleeper may still list all of last season's players. While a team holds more
    than the league lets it keep, only the keepers the teams have chosen are kept; none
    chosen anywhere, they aren't set yet."""
    settings = league.get("settings")
    most = settings.get("max_keepers") if isinstance(settings, dict) else None
    if type(most) is not int or most < 1:
        return None, False
    rosters = rosters[:MAX_ROSTERS]
    held = [_players_of(roster) for roster in rosters]
    if any(len(players) > min(most, MAX_KEPT_EACH) for players in held):
        held = [_chosen(roster)[:MAX_KEPT_EACH] for roster in rosters]
        if not any(held):
            return None, True
    return sorted({p for players in held for p in players}), False


MAX_ROSTERS = 64
MAX_KEPT_EACH = 40
"""More than any league's keeper count: above it the setting is not believed."""
MAX_PLAYER_ID = 20
MAX_LISTED_LEAGUES = 50
MAX_LEAGUE_NAME = 100


class SleeperUserLeague(DomainModel):
    league_id: str
    name: str
    """Other people's text: cut to :data:`MAX_LEAGUE_NAME` characters, never logged."""
    teams: int | None
    guillotine: bool
    status: str | None = None
    """``pre_draft``, ``drafting``, ``in_season`` or ``complete``; ``None``: not sent or odd."""
    draft_id: str | None = None
    """The league's draft, when Sleeper names one."""


@router.get(
    "/sleeper/users/{username}/leagues",
    response_model=list[SleeperUserLeague],
    dependencies=[Depends(league_place)],
)
async def sleeper_user_leagues(
    username: Annotated[str, Path(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username")],
    service: Annotated[WaiverService, Depends(get_waivers)],
) -> list[SleeperUserLeague]:
    """The NFL leagues this Sleeper user is in this season, so the League page can offer
    a list instead of asking for a league link. This season is Sleeper's own
    ``league_season``, not a constant; at most :data:`MAX_LISTED_LEAGUES`."""
    client = service.client
    try:
        state = obj(await client.get_raw_nfl_state())
        season = state.get("league_season") or state.get("season")
        if not isinstance(season, str | int) or not str(season).isdecimal():
            raise UnexpectedPayloadError("no season in Sleeper's state")
        user = await client.get_user(username)
        found = await client.get_user_leagues(user.user_id, str(season))
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail="No Sleeper user by that name.") from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
    return [
        SleeperUserLeague(
            league_id=league.league_id,
            name=(league.name or "").strip()[:MAX_LEAGUE_NAME] or "Sleeper league",
            teams=league.total_rosters or league.settings.num_teams,
            guillotine=league.settings.type == GUILLOTINE_TYPE,
            status=league_status(league.status),
            draft_id=league_draft_id(league.draft_id),
        )
        for league in found
        if league.sport in (None, "nfl")
    ][:MAX_LISTED_LEAGUES]


# ---------------------------------------------------------------------------- ESPN

MAX_SNAPSHOT_BYTES = 1_000_000
"""A 12-team league with 200 free agents trims to about 60 KB."""


class EspnLeagueKept(DomainModel):
    league_id: str
    name: str | None = None
    """The league's own name; ``None`` when not known (an older extension)."""
    season: int
    read_at: datetime
    """When the extension last read the league on ESPN."""
    teams: int | None = None
    """How many teams the league has (``None``: not kept, an older read)."""
    slots: dict[RosterSlot, int] = Field(default_factory=dict)
    """Its lineup and bench, in our slots (empty: not kept). For the cheat sheet's
    settings; slots we don't draft for (IR, defensive players) are left out."""
    guillotine: bool = False
    """A Knockout (guillotine) league: no head-to-head games."""
    drafted: bool | None = None
    """Whether the league has drafted: ``False`` when no team had a player at the last
    read, ``None`` when that read can't say (an older one)."""
    season_over: bool = False
    """Only the look-back history is kept: the league's whole season has been played
    (issue #813), and its waivers read has expired."""
    league_kind: LeagueKind | None = None
    """``keeper`` or ``redraft``, from how many players ESPN says a team keeps; ``None``:
    not said (an older extension)."""
    kept: list[str] | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """A keeper league before its draft only: the players its teams keep. ``None``: not
    such a league, not known, or not set yet."""
    keepers_unset: bool = Field(
        default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED
    )
    """A keeper league before its draft whose teams still hold last season's players."""
    my_players: list[MyPlayer] = Field(
        default_factory=list, exclude_if=lambda v: not v, json_schema_extra=OMITTED
    )
    """The person's own team in such a league, for the Keepers page."""

    @classmethod
    def of(cls, kept: Kept) -> EspnLeagueKept:
        shape = kept.shape
        return cls(
            league_id=kept.league_id,
            name=None if shape is None else shape.name,
            season=kept.season,
            read_at=kept.read_at,
            teams=None if shape is None else shape.teams,
            slots={} if shape is None else sheet_slots(shape),
            guillotine=shape is not None and shape.guillotine,
            drafted=None if shape is None else shape.drafted,
            league_kind=None if shape is None else _espn_kind(shape.keepers),
        )


def sheet_slots(shape: LeagueShape) -> dict[RosterSlot, int]:
    """An ESPN league's lineup slot counts in our slots, as the cheat sheet takes them."""
    slots: dict[RosterSlot, int] = {}
    for slot_id, count in shape.lineup_slot_counts:
        slot = LINEUP_SLOTS.get(slot_id)
        if slot in SHEET_SLOTS and count > 0:
            slots[slot] = slots.get(slot, 0) + count
    return slots


def get_espn_store_of(app: FastAPI) -> EspnWaiverStore:
    store: EspnWaiverStore | None = getattr(app.state, "espn_waivers", None)
    if store is None:
        store = EspnWaiverStore()
        app.state.espn_waivers = store
    return store


def get_espn_store(request: Request) -> EspnWaiverStore:
    return get_espn_store_of(request.app)


def _caller_account(request: Request) -> Account | None:
    caller = getattr(request.state, "caller", None)
    return caller.account if isinstance(caller, Caller) else None


def _caller_key(request: Request) -> str:
    caller = getattr(request.state, "caller", None)
    return caller.key if isinstance(caller, Caller) else "local"


EspnLeagueId = Annotated[str, Path(pattern=r"^\d{1,12}$")]


@router.post(
    "/espn/leagues/{league_id}/waivers",
    response_model=WaiverAdvice,
    # After a restart the saved read is back first, so an older season is seen as older
    # and a read without free agents keeps the last one's.
    dependencies=[restored(Kind.WAIVERS)],
)
async def espn_waivers_from_snapshot(
    request: Request,
    league_id: EspnLeagueId,
    store: Annotated[EspnWaiverStore, Depends(get_espn_store)],
    lines: Lines,
) -> WaiverAdvice:
    """Advice from a league snapshot the extension read on ESPN (docs/WAIVERS.md); the
    answer is also kept for the League page."""
    raw = await _body(request, MAX_SNAPSHOT_BYTES)
    snapshot = _parse(EspnWaiverSnapshot, raw)
    before = store.get(_caller_key(request), league_id)
    if before is not None and before.season > snapshot.season:
        # Last season's page changes nothing: the answer is this season's (#1267).
        return await _kept_answer(request.app, _caller_key(request), before, lines)
    if before is not None:
        week = await lines.week(snapshot.season, snapshot.period)
        # Off the event loop: an upload may be large.
        filled = await asyncio.to_thread(
            lambda: with_last_pool(raw, before.sent(), before.read_at, lines.now(), week)
        )
        if filled is not raw:
            raw, snapshot = filled, _parse(EspnWaiverSnapshot, filled)
    read_at = datetime.now(UTC)
    news, corrected = await asyncio.gather(
        _read_news(request.app, snapshot.season, snapshot.period),
        _corrected(request.app, _caller_key(request), snapshot),
    )
    sleeper = _from_sleeper(request.app, snapshot, news, read_at)
    # Off the event loop: a big league takes a fair part of a second (docs/WAIVERS.md).
    games = await lines.week(snapshot.season, snapshot.period)
    byes = await lines.byes(snapshot.season)
    now = lines.now()
    inputs = EspnInputs(
        statuses=sleeper.statuses,
        sleeper=sleeper.points,
        corrected=corrected,
        byes=byes,
        games=games,
        settled=await _settled(snapshot, lines),
    )
    advice = await _advised(request.app, _caller_key(request), snapshot, read_at, now, inputs)
    advice = replace(advice, injuries_at=sleeper.injuries_at)
    started, _ = kickoffs(snapshot, games, now)
    _keep_waivers(
        request.app,
        _caller_key(request),
        league_id,
        snapshot,
        advice,
        read_at,
        inputs,
        started=started,
        upload=raw,
        checked=sleeper.read_at is not None,
    )
    kind = Kind.WAIVERS_PRE if _drafted(snapshot) is False else Kind.WAIVERS
    await keep_copy(request, league_id, kind, raw, read_at)
    await _keep_numbers(request, league_id, snapshot, read_at, lines)
    await forget_if_deleted(request.app, _caller_account(request))
    return await streamed(advice, lines, guillotine_view(snapshot))


async def _advised(
    app: FastAPI,
    caller: str,
    snapshot: EspnWaiverSnapshot,
    read_at: datetime,
    now: datetime,
    inputs: EspnInputs,
) -> LiveAdvice:
    """The league's advice, worked out in the person's turn. Every place that shows an ESPN
    league's advice gets it here, so none can leave an input out."""
    return await turns_of(app).run(
        caller,
        league_advice,
        snapshot,
        read_at,
        inputs.games,
        now,
        inputs.statuses,
        inputs.corrected,
        inputs.byes,
        sleeper=inputs.sleeper,
        settled=inputs.settled,
    )


async def _keep_numbers(
    request: Request,
    league_id: str,
    snapshot: EspnWaiverSnapshot,
    read_at: datetime,
    lines: GameLines,
) -> None:
    """The week's copy of ESPN's numbers (:mod:`ontheclock.waivers.espn_numbers`), for
    accounts only: it is deleted with the account. Before ``forget_if_deleted``."""
    store: EspnNumbers | None = getattr(request.app.state, "espn_numbers", None)
    account = _caller_account(request)
    if store is None or account is None:
        return
    week = await lines.week(snapshot.season, snapshot.period)
    await asyncio.to_thread(store.keep, account.id, league_id, snapshot, read_at, week)


MAX_LEAGUE_NAME = 100


class _LeagueName(ExtensionModel):
    """The league's own name (ESPN's ``settings.name``) in the extension's upload; older
    extensions send none. Read apart from the snapshot, which the advice and the January
    test work from. People write it: shown as text only, never logged."""

    name: str | None = None


def _league_name(upload: bytes) -> str | None:
    try:
        name = _LeagueName.model_validate_json(upload).name
    except ValidationError:
        return None  # not text: the number is shown, as without a name
    return (name or "").strip()[:MAX_LEAGUE_NAME].strip() or None


class _LeagueKeepers(ExtensionModel):
    """ESPN's ``settings.draftSettings.keeperCount`` in the extension's upload; older
    extensions send none. Read apart from the snapshot, like the league's name."""

    keeper_count: Annotated[int, Field(ge=0, le=100)] | None = None


def _keeper_count(upload: bytes) -> int | None:
    try:
        return _LeagueKeepers.model_validate_json(upload).keeper_count
    except ValidationError:
        return None  # odd: not said


def _espn_kind(keepers: int | None) -> LeagueKind | None:
    if keepers is None:
        return None
    return LeagueKind.KEEPER if keepers > 0 else LeagueKind.REDRAFT


def _drafted(snapshot: EspnWaiverSnapshot) -> bool | None:
    """Whether the league has drafted, as far as this read can say. Players on any team
    mean yes. Teams with no players mean "not yet" only in scoring period 1 (ESPN
    never goes lower): later, an empty read is a degraded one, and nothing is guessed.
    ESPN's own flag (``snapshot.drafted``, from an extension that sends it) wins: a keeper
    league has players on its rosters before its draft. This one answer decides the page,
    the kind kept on disk and how long the read lives (issue #997)."""
    if snapshot.drafted is not None:
        return snapshot.drafted
    if any(team.players for team in snapshot.teams):
        return True
    return False if snapshot.period <= 1 else None


def _keep_waivers(
    app: FastAPI,
    caller: str,
    league_id: str,
    snapshot: EspnWaiverSnapshot,
    advice: LiveAdvice,
    read_at: datetime,
    inputs: EspnInputs,
    age: float = 0.0,
    started: frozenset[str] = frozenset(),
    *,
    upload: bytes,
    checked: bool = False,
) -> None:
    shape = LeagueShape(
        teams=len(snapshot.teams),
        lineup_slot_counts=tuple(sorted(snapshot.lineup_slot_counts.items())),
        guillotine=is_guillotine(snapshot),
        drafted=_drafted(snapshot),
        name=_league_name(upload),
        keepers=_keeper_count(upload),
    )
    view = guillotine_view(snapshot)
    get_espn_store_of(app).put(
        caller,
        league_id,
        snapshot.season,
        advice,
        read_at,
        shape,
        view,
        age=age,
        upload=upload,
        checked=checked,
        period=snapshot.period,
        snapshot=snapshot,
        started=started,
        inputs=inputs,
        keep=keep_for(_drafted(snapshot)),
    )
    _keep_for_other_tabs(app, caller, league_id, snapshot, read_at, age, inputs)


async def restore_waivers(app: FastAPI, caller: str, copy: Copy, age: float) -> Apply:
    snapshot = EspnWaiverSnapshot.model_validate_json(copy.payload)
    lines = game_lines_of(app)
    inputs = EspnInputs(
        # A start must not wait for Sleeper: the first look asks it (:func:`_refreshed`).
        statuses=None,
        sleeper=None,
        corrected=await _corrected(app, caller, snapshot),
        byes=await lines.byes(snapshot.season),
        games=await lines.week(snapshot.season, snapshot.period),
        settled=await _settled(snapshot, lines),
    )
    # "Now" is the time of the read: the first look takes out the games started since.
    advice = await _advised(app, caller, snapshot, copy.read_at, copy.read_at, inputs)
    return lambda: _keep_waivers(
        app,
        caller,
        copy.league_id,
        snapshot,
        advice,
        copy.read_at,
        inputs,
        age,
        upload=copy.payload,
    )


def _keep_for_other_tabs(
    app: FastAPI,
    caller: str,
    league_id: str,
    snapshot: EspnWaiverSnapshot,
    read_at: datetime,
    age: float,
    inputs: EspnInputs,
) -> None:
    """Keep the league for the Trades tab, the Lineup tab and the title odds too (in memory,
    like the advice), from the same inputs."""
    news, byes, games, sleeper = inputs.statuses, inputs.byes, inputs.games, inputs.sleeper
    try:
        league = espn_trade_league(snapshot, read_at, news, byes, games=games, sleeper=sleeper)
    except ValueError:
        pass  # no lineup can be seated from it: left out rather than failing the waivers
    else:
        get_trade_store_of(app).put(caller, league_id, league, age=age)
    keep_espn_week(app, caller, league_id, snapshot, read_at, age, news, byes, games, sleeper)
    keep_espn_lines(app, caller, league_id, snapshot, read_at, age, news, byes, games, sleeper)


BEFORE_DRAFT = (
    "This league was last read on ESPN before its draft, more than a week ago: open it on "
    "ESPN again (with the extension) to see this week."
)
REOPEN = (
    "The NFL week has moved on since this league was read: open it on ESPN again "
    "(with the extension) to see this week. Once the NFL regular season is over there "
    "are no more moves to show."
)


async def _check_season_over(app: FastAPI, kept: Kept) -> None:
    """409 for a league whose last scoring period has passed (no moves, lineup or odds
    for a week that doesn't exist); one that doesn't say is as it was."""
    snapshot = kept.snapshot
    if snapshot is None or snapshot.final_scoring_period is None:
        return
    service = get_espn_news(app)
    week = None if service is None else await service.week_now(snapshot.season)
    if season_ended(snapshot, week):
        raise HTTPException(status_code=409, detail=season_over_text(snapshot.final_scoring_period))


def get_espn_news(app: FastAPI) -> EspnNews | None:
    """``None``: both uses of Sleeper are switched off (``espn_injury_news``,
    ``espn_projection_average``)."""
    news: EspnNews | None = getattr(app.state, "espn_news", None)
    settings = app.state.settings
    if news is None and (settings.espn_injury_news or settings.espn_projection_average):
        advice: AdviceService | None = getattr(app.state, "advice", None)
        news = EspnNews(get_waivers_of(app), None if advice is None else advice.players)
        app.state.espn_news = news
    return news


async def _corrected(
    app: FastAPI, caller: str, snapshot: EspnWaiverSnapshot, seconds: float | None = None
) -> dict[str, float] | None:
    """``None``: ESPN's own numbers (switched off, ``espn_waiver_form``, or no stats)."""
    if not app.state.settings.espn_waiver_form:
        return None
    form: EspnForm | None = getattr(app.state, "espn_form", None)
    if form is None:
        advice: AdviceService | None = getattr(app.state, "advice", None)
        form = EspnForm(get_waivers_of(app), None if advice is None else advice.players)
        app.state.espn_form = form
    return await form.read(caller, snapshot, seconds)


async def _news_seconds(lines: GameLines, season: int, week: int) -> int:
    """How old Sleeper's injury news may get for an ESPN league this week."""
    games = await lines.week(season, week)
    kickoffs = None if games is None else [g.kickoff for g in games.games.values()]
    return refresh_seconds(news_window(lines.now(), kickoffs=kickoffs))


async def _read_news(app: FastAPI, season: int, period: int) -> News | None:
    service = get_espn_news(app)
    if service is None:
        return None
    max_age = await _news_seconds(game_lines_of(app), season, period)
    return await service.read(season, period, max_age)


@dataclass(frozen=True)
class _FromSleeper:
    statuses: Mapping[int, SleeperStatus] = field(default_factory=dict)
    """Those newer than the ESPN read."""
    points: Mapping[int, float] = field(default_factory=dict)
    """This week's, in the league's scoring."""
    read_at: datetime | None = None
    """When Sleeper was read; ``None``: there was nothing to check against."""
    injuries_at: datetime | None = None
    """``read_at`` when the statuses were checked."""


def _from_sleeper(
    app: FastAPI, snapshot: EspnWaiverSnapshot, news: News | None, read_at: datetime
) -> _FromSleeper:
    if news is None or news.moved_on or news.players is None:
        return _FromSleeper()
    settings = app.state.settings
    injuries = settings.espn_injury_news
    average = settings.espn_projection_average
    statuses: Mapping[int, SleeperStatus] = {}
    if injuries:
        newer = newer_statuses(snapshot.players, news, read_at)
        statuses = with_sleeper_word(
            with_reserve_facts(newer, snapshot.players, news), snapshot.players, news
        )
    return _FromSleeper(
        statuses=statuses,
        points=week_points(snapshot.players, snapshot.scoring_items, news) if average else {},
        read_at=news.read_at,
        injuries_at=news.read_at if injuries else None,
    )


async def espn_alert_week(
    app: FastAPI, snapshot: EspnWaiverSnapshot, read_at: datetime, news: News | None
) -> tuple[LineupWeek, datetime | None]:
    """The week the Lineup tab works from, for a phone alert (docs/ALERTS.md), and when
    the injury news in it was read (``None``: there was none)."""
    sleeper = _from_sleeper(app, snapshot, news, read_at)
    lines = game_lines_of(app)
    games = await lines.week(snapshot.season, snapshot.period)
    byes = await lines.byes(snapshot.season)
    week = espn_week(snapshot, read_at, sleeper.statuses, byes, games, sleeper.points)
    return week, sleeper.injuries_at


async def current_league(
    request: Request, league_id: str, *, this_week_only: bool = True
) -> Kept | None:
    """The caller's kept league with today's injury news in it, worked out again at most
    once per news refresh (:mod:`ontheclock.waivers.news`); the trade analyzer's and the
    Lineup tab's copies with it. ``None``: no league. Once the NFL week has passed the one
    it was read in, 409 if ``this_week_only`` (last week's moves and lineup are never
    shown), else the league as it was read. Also 409 once the
    league's last scoring period has passed (issue #813)."""
    caller = _caller_key(request)
    kept = await _current_of(request.app, caller, league_id, this_week_only=this_week_only)
    if kept is None:
        await _plain_if_finished(request, caller, league_id)
    return kept


async def _plain_if_finished(request: Request, caller: str, league_id: str) -> None:
    """No waivers read any more, but the history of a league whose season is over is
    still kept: the plain answer, not "open it on ESPN" (issue #813)."""
    await restore_kinds(request, league_id, Kind.HISTORY)
    kept = _power_store(request.app).get(caller, league_id)
    if kept is not None and kept.keep > KEEP_SECONDS:
        final = max(kept.final_week, *kept.league.weekly, 0)
        raise HTTPException(status_code=409, detail=season_over_text(final))


def _power_store(app: FastAPI) -> PowerStore:
    from ontheclock.api.powerrank import get_store_of

    return get_store_of(app)


async def _current_of(
    app: FastAPI, caller: str, league_id: str, *, this_week_only: bool, ended_ok: bool = False
) -> Kept | None:
    """:func:`current_league` without a request (the phone alerts)."""
    store = get_espn_store_of(app)
    kept = store.get(caller, league_id)
    if kept is None:
        return None
    if kept.keep > KEEP_SECONDS and store.age(kept) >= KEEP_SECONDS:
        # Kept for weeks because the league had not drafted: a read from before the draft
        # is never this week's advice (issue #997). The League page still lists it.
        if ended_ok:
            return None
        raise HTTPException(status_code=409, detail=BEFORE_DRAFT)
    if not ended_ok:
        await _check_season_over(app, kept)
    if get_espn_news(app) is None:
        return await _with_late_values(app, caller, league_id, game_lines_of(app))
    news = await _read_news(app, kept.season, kept.period)
    if news is not None and news.moved_on:
        if this_week_only:
            raise HTTPException(status_code=409, detail=REOPEN)
        return kept
    lines = game_lines_of(app)
    async with _league_lock(app, caller, league_id):  # one recompute at a time
        await _refreshed(app, caller, league_id, news, lines)
    return await _with_late_values(app, caller, league_id, lines)


async def _with_late_values(
    app: FastAPI, caller: str, league_id: str, lines: GameLines
) -> Kept | None:
    """The kept league, worked out again with what was not ready when its advice was:
    kicker and defense values (the first read after a server start takes longer than a
    page waits), and in week 18 the clubs with a settled seed."""
    store = get_espn_store_of(app)
    async with _league_lock(app, caller, league_id):
        kept = store.get(caller, league_id)
        if kept is None or kept.snapshot is None:
            return kept
        settled = await _settled(kept.snapshot, lines)
        corrected = None
        if kept.inputs.corrected is None:
            corrected = await _corrected(app, caller, kept.snapshot, LOOK_SECONDS)
        if corrected is None and settled == kept.inputs.settled:
            return kept
        games = await lines.week(kept.season, kept.period)
        byes = await lines.byes(kept.season)
        now = lines.now()
        inputs = kept.inputs.again(byes=byes, games=games, settled=settled)
        if corrected is not None:
            inputs = replace(inputs, corrected=corrected)
        try:
            advice = await _advised(app, caller, kept.snapshot, kept.read_at, now, inputs)
        except TooManyWaiting:
            return kept  # the next look asks again
        started, _ = kickoffs(kept.snapshot, games, now)
        advice = replace(advice, injuries_at=kept.advice.injuries_at)
        store.refreshed(caller, kept, advice, started, inputs)
        return store.get(caller, league_id)


def _league_lock(app: FastAPI, caller: str, league_id: str) -> asyncio.Lock:
    locks: WeakValueDictionary[tuple[str, str], asyncio.Lock] | None
    locks = getattr(app.state, "espn_news_locks", None)
    if locks is None:
        locks = app.state.espn_news_locks = WeakValueDictionary()
    lock = locks.get((caller, league_id))
    if lock is None:
        lock = locks[(caller, league_id)] = asyncio.Lock()
    return lock


async def _refreshed(
    app: FastAPI, caller: str, league_id: str, news: News | None, lines: GameLines
) -> Kept | None:
    store = get_espn_store_of(app)
    kept = store.get(caller, league_id)  # a newer read may have landed meanwhile
    if kept is None or not kept.upload:
        return kept
    seconds = await _news_seconds(lines, kept.season, kept.period)
    if not store.due(kept, seconds):
        return kept
    snapshot = EspnWaiverSnapshot.model_validate_json(kept.sent())
    sleeper = _from_sleeper(app, snapshot, news, kept.read_at)
    if sleeper.read_at is None:
        return kept  # Sleeper down or slow: what was there
    games = await lines.week(snapshot.season, snapshot.period)
    now = lines.now()
    byes = await lines.byes(snapshot.season)
    inputs = EspnInputs(
        statuses=sleeper.statuses,
        sleeper=sleeper.points,
        corrected=kept.inputs.corrected,
        byes=byes,
        games=games,
        settled=await _settled(snapshot, lines),
    )
    try:
        advice = await _advised(app, caller, snapshot, kept.read_at, now, inputs)
    except TooManyWaiting:
        return kept  # as when Sleeper is slow
    started, _ = kickoffs(snapshot, games, now)
    advice = replace(advice, injuries_at=sleeper.injuries_at)
    new = store.update(caller, kept, advice, started, inputs)
    if new is None:
        return store.get(caller, league_id)
    _keep_for_other_tabs(app, caller, league_id, snapshot, new.read_at, store.age(new), inputs)
    return new


@router.get("/espn/leagues", response_model=list[EspnLeagueKept])
async def espn_leagues_kept(
    request: Request, store: Annotated[EspnWaiverStore, Depends(get_espn_store)]
) -> list[EspnLeagueKept]:
    """The ESPN leagues the extension sent for this person, most recent first, then those
    whose season is over and only the look-back history is kept (issue #813)."""
    caller = _caller_key(request)

    def listed_as(one: Kept) -> _Listed:
        shape, held = one.shape, None
        if one.snapshot is not None and shape is not None and shape.drafted is False:
            held = held_of(one.snapshot, shape.keepers)
        return _Listed(one.at, EspnLeagueKept.of(one), held)

    kept = [listed_as(k) for k in store.leagues(caller)]
    # The leagues only on the file are looked at one at a time and let go of again: a list
    # needs a few fields, so only those are kept, never the unpacked league.

    def look(league_id: str) -> _Listed | None:
        one = store.get(caller, league_id)
        return None if one is None else listed_as(one)

    for seen in await restore_each(request, Kind.WAIVERS, look, exact=False):
        if all(one.league.league_id != seen.league.league_id for one in kept):
            kept.append(seen)
    kept.sort(key=lambda one: one.at, reverse=True)
    found = await _with_keepers(request.app, kept)
    # After a restart the finished leagues' history copies are still on disk, whether or not
    # a live league was found (the live ones' histories are not needed to list them).
    store_of_weeks = _power_store(request.app)
    finished = [
        (kept_weeks.read_at, league_id, kept_weeks.season, kept_weeks.keepers)
        for league_id, kept_weeks in store_of_weeks.finished(caller)
    ]

    def look_back(league_id: str) -> tuple[datetime, str, int, int | None] | None:
        kept_weeks = store_of_weeks.get(caller, league_id)
        if kept_weeks is None or kept_weeks.keep <= KEEP_SECONDS:
            return None
        return kept_weeks.read_at, league_id, kept_weeks.season, kept_weeks.keepers

    finished += await restore_each(request, Kind.HISTORY_OVER, look_back)
    listed = {k.league_id for k in found}
    finished.sort(key=lambda row: row[0], reverse=True)
    found += [
        EspnLeagueKept(
            league_id=league_id,
            season=season,
            read_at=read_at,
            season_over=True,
            league_kind=_espn_kind(keepers),
        )
        for read_at, league_id, season, keepers in finished
        if league_id not in listed
    ]
    return found


@dataclass(frozen=True)
class _Listed:
    """A league of the list."""

    at: float
    league: EspnLeagueKept
    held: Held | None = None
    """An undrafted keeper league's rosters."""


async def _with_keepers(app: FastAPI, listed: Sequence[_Listed]) -> list[EspnLeagueKept]:
    """The leagues, each undrafted keeper league's kept players matched to our ids. The
    player list is asked for only when there is such a league."""
    service = get_espn_news(app)
    index = None
    if service is not None and any(one.held is not None for one in listed):
        index = await service.player_index()

    def filled(one: _Listed) -> EspnLeagueKept:
        if one.held is None or index is None:
            return one.league
        found = kept_of(one.held, index)
        update = {"kept": found.kept, "keepers_unset": found.unset, "my_players": found.mine}
        return one.league.model_copy(update=update)

    return [filled(one) for one in listed]


@router.get(
    "/espn/leagues/{league_id}/waivers",
    response_model=WaiverAdvice,
    dependencies=[restored(Kind.WAIVERS)],
)
async def espn_waivers_kept(
    request: Request, league_id: EspnLeagueId, lines: Lines
) -> WaiverAdvice:
    kept = await current_league(request, league_id)
    if kept is None:
        raise await no_espn_read(request, league_id)
    return await _kept_answer(request.app, _caller_key(request), kept, lines)


NO_ESPN_READ = "No ESPN read of this league yet: open the league on ESPN with the extension."
EXPIRED_ESPN_READ = (
    "The last ESPN read of this league has expired: open the league on ESPN with the extension."
)


async def no_espn_read(request: Request, league_id: str) -> HTTPException:
    """The answer for a league page that has no waivers read: 410 when one was kept and
    has run out, else 404 (issue #997). Every page that reads the same upload says the same."""
    if await read_ran_out(request, league_id, "waivers"):
        return HTTPException(status_code=410, detail=EXPIRED_ESPN_READ)
    return HTTPException(status_code=404, detail=NO_ESPN_READ)


async def espn_tab(app: FastAPI, caller: str, league_id: str) -> tuple[WaiverAdvice, Kept] | None:
    """What the ESPN Waivers tab would answer now, for the phone alerts, and the read it
    is from; a read from an earlier week too (its week says so). ``None``: no read."""
    kept = await _current_of(app, caller, league_id, this_week_only=False, ended_ok=True)
    if kept is None:
        return None
    return await _kept_answer(app, caller, kept, game_lines_of(app)), kept


async def _kept_answer(app: FastAPI, caller: str, kept: Kept, lines: GameLines) -> WaiverAdvice:
    """The kept advice, worked out again when a game has started since."""
    advice = kept.advice
    if kept.snapshot is not None:
        games = await lines.week(kept.season, advice.week)
        now = lines.now()
        started, _ = kickoffs(kept.snapshot, games, now)
        if games is not None and started != kept.started:
            byes = await lines.byes(kept.season)
            settled = await _settled(kept.snapshot, lines)
            inputs = kept.inputs.again(byes=byes, games=games, settled=settled)
            worked = await _advised(app, caller, kept.snapshot, kept.read_at, now, inputs)
            advice = replace(worked, injuries_at=advice.injuries_at)
            get_espn_store_of(app).refreshed(caller, kept, advice, started, inputs)
    return await streamed(advice, lines, kept.guillotine)
