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
import logging
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from weakref import WeakValueDictionary

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    FastAPI,
    HTTPException,
    Path,
    Query,
    Request,
)
from pydantic import BeforeValidator, Field, ValidationError
from pydantic.config import JsonDict

from ontheclock.account_data import forget_if_deleted
from ontheclock.accounts import Account
from ontheclock.adapters.errors import (
    AdapterError,
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.espn.mapping import LINEUP_SLOTS
from ontheclock.adapters.espn.projections import EspnProjections
from ontheclock.adapters.sleeper import reading_fresh
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.schemas import SleeperDraft, SleeperLeague
from ontheclock.adapters.sleeper.seasons import GUILLOTINE_TYPE, obj
from ontheclock.api.claim_results import ClaimResultsOut, claim_results_out
from ontheclock.api.espn import _body, _parse
from ontheclock.api.listed import listed_players, with_defenders, with_names
from ontheclock.api.over_roster import OverRosterOut, over_roster_out
from ontheclock.api.pickup_record import keep_pickups_after
from ontheclock.api.security import Caller, client_address, limit_client, require_token
from ontheclock.api.turns import TooManyWaiting, places_of, turns_of
from ontheclock.config import Settings
from ontheclock.domain.enums import LeagueKind, RosterSlot
from ontheclock.domain.models import DomainModel, ExtensionModel, ScoringSettings
from ontheclock.dynasty.current_chart import current_chart
from ontheclock.dynasty.trade_value import Chart, TradeFormat
from ontheclock.features import STAND_IN, feature_on
from ontheclock.inseason.seasons import finite_numbers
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
from ontheclock.league_teams import MAX_LISTED_TEAMS, list_teams, username_of
from ontheclock.lineups.around import EspnWeekUpload
from ontheclock.lineups.espn import espn_week, keep_espn_week
from ontheclock.lineups.league import LineupWeek
from ontheclock.playoffodds.espn_title import keep_espn_lines
from ontheclock.powerrank.store import KEEP_SECONDS, KeptWeeks, PowerStore
from ontheclock.prediction.dataset import defender_spots
from ontheclock.recommend.keeper_league import format_name
from ontheclock.sessions.advice import AdviceService, ProjectionStore, current_draft_season
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.sessions.kept import KeptCopies
from ontheclock.sessions.sheet import SHEET_SLOTS
from ontheclock.team_pictures import espn_picture, sleeper_pictures
from ontheclock.trades.espn import espn_trade_league
from ontheclock.trades.store import get_trade_store_of
from ontheclock.transactions.made import Made, moves_made
from ontheclock.usage.features import ON_THE_WAY, UPLOAD, Feature, counts_as, not_counted
from ontheclock.waivers import espn_whole
from ontheclock.waivers.addable import Add, add_now_first, espn_claim_runs, look_again
from ontheclock.waivers.counted import CountedMove
from ontheclock.waivers.elimination import (
    GuillotineView,
    guillotine_view,
    is_guillotine,
    league_advice,
)
from ontheclock.waivers.elimination_sleeper import is_guillotine as is_sleeper_guillotine
from ontheclock.waivers.espn import (
    MAX_TEAMS,
    EspnKeptRules,
    EspnWaiverSnapshot,
    SleeperStatus,
    kickoffs,
    season_ended,
)
from ontheclock.waivers.espn_form import LOOK_SECONDS, EspnForm, scoring_of_items
from ontheclock.waivers.espn_inputs import EspnInputs
from ontheclock.waivers.espn_keepers import Held, MyPlayer, held_of, kept_of
from ontheclock.waivers.espn_news import (
    EspnNews,
    News,
    newer_defenders,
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
from ontheclock.waivers.last_schedule import with_last_opponent
from ontheclock.waivers.last_week import in_last_week
from ontheclock.waivers.live import LiveAdvice, LiveMove, LivePlayer, LockHold
from ontheclock.waivers.matchup import Candidate, GameLines, picks
from ontheclock.waivers.news import news_window, refresh_seconds
from ontheclock.waivers.resting import LAST_WEEK, settled_notes
from ontheclock.waivers.rules import IDP_SLOTS
from ontheclock.waivers.season_end import season_over_text
from ontheclock.waivers.service import MAX_WEEK, LeagueNotReadyError, WaiverService, opener_near
from ontheclock.waivers.sleeper_average import SleeperAverage
from ontheclock.waivers.spot_pool import SpotPool
from ontheclock.waivers.stats import SeasonStats

log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


OMITTED: JsonDict = {"x-omitted": True}
"""Marks a flag that is left out of the answer while it is off (as in the Lineup answer)."""


class WaiverShown(DomainModel):
    """This week's number as the Lineup tab shows it: ``projected`` and ``counted`` as
    on :class:`WaiverPlayer`."""

    projected: float
    counted: float | None = None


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
    shown: WaiverShown | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Sleeper: the numbers to print for this week, where the Lineup tab's average of
    Sleeper's and ESPN's differs from ``projected``. Advice never uses them."""
    unrated: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """Your roster, a league that starts individual defenders: a player we have no numbers
    for; ``projected`` is 0 and means nothing."""


AddState = Literal["now", "claim", "no", "unknown"]
LockNote = Literal["", "ir", "drops", "open"]


class WaiverMove(DomainModel):
    add: WaiverPlayer
    drop: WaiverPlayer | None
    gain: float
    """Expected points added over ``weeks`` weeks (this week counting most)."""
    bid: int | None
    over_limit: int | None = None
    """The league's limit at ``add``'s position, when the move would go over it."""
    to_ir: WaiverPlayer | None
    """Who to move to an open IR slot to make room, in place of a drop."""
    weeks_left: int | None
    """A late guillotine bid: ``gain`` is over this many weeks, all that are left."""
    weeks: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """How many weeks ``gain`` counts, this one among them."""
    fills: str | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The position with a starting spot that nobody on the roster plays until this move."""
    from_next_week: bool
    """His game this week has started: the points all come from later weeks."""
    addable: AddState | None = None
    """Whether he can be added ``now``, only claimed (``claim``), not today (``no``) or
    it can't be told (``unknown``); ``None``: not worked out."""
    claim_runs: datetime | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """When a claim for him runs; left out when he needs none, or it isn't sure."""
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
    claim_runs: datetime | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """When a claim for it runs; left out when it needs none, or it isn't sure."""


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
    claim_place: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Your place in the claim order, in a league without waiver money."""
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
    notes: list[str] = Field(
        default_factory=list, exclude_if=lambda v: not v, json_schema_extra=OMITTED
    )
    """What to know about the numbers before going by them."""
    has_defenders: bool = False
    """The league starts, or the team holds, individual defensive players."""
    best_ball: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """Sleeper best ball: the lineup sets itself, so no one is told to bench a player."""
    over_roster: OverRosterOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra={"x-omitted": True}
    )
    """The team holds too many players: do this first."""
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
    """The weeks after this one are valued with our Wednesday forecast (QB, RB, WR, TE)."""
    lock_hold: LockNote = ""
    """ESPN: why there is no move, when locked roster spots are the reason."""
    keeps_players: bool = False
    """The league keeps players from year to year: the moves count this season only, and
    players worth keeping are never the drop."""
    guillotine: Guillotine | None = None
    """Set for a guillotine league only."""
    look_again: datetime | None = None
    """Wednesday to Saturday: when on Sunday to look again (late news often changes the
    moves)."""
    claims: ClaimResultsOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra={"x-omitted": True}
    )
    """Sleeper: what became of the team's own claims in the last waiver run, while that is
    news. Left out when there were none or nothing is certain."""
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

    def with_claim_runs(self, runs: Mapping[str, datetime]) -> WaiverAdvice:
        """The same answer with ``runs`` (player id -> when a claim for him runs) on the
        moves and defenses that have to be claimed."""

        def timed[T: (WaiverMove, WaiverStream)](rows: list[T]) -> list[T]:
            return [
                r.model_copy(update={"claim_runs": runs.get(r.add.player_id)})
                if r.addable == "claim"
                else r
                for r in rows
            ]

        return self.model_copy(update={"moves": timed(self.moves), "streams": timed(self.streams)})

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
            claim_place=advice.claim_place,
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
            lock_hold=lock_note(advice.lock_hold, advice.roster, advice.week),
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


def lock_note(hold: LockHold, roster: Sequence[LivePlayer], week: int) -> LockNote:
    """Why there is no move, as the page says it. Where the locks are why but a player of
    the team is on a bye (so isn't locked), it says he could still make way (#2571)."""
    if hold == "drops" and any(p.bye_week == week for p in roster):
        return "open"
    return hold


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
        weeks=m.weeks if isinstance(m, CountedMove) else m.weeks_left,
        fills=m.fills.value if isinstance(m, CountedMove) and m.fills else None,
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


def shown_of(p: LivePlayer) -> WaiverShown:
    return WaiverShown(
        projected=0.0 if p.chance == 0.0 else round(p.this_week, 1), counted=counted_if_less(p)
    )


def with_shown[M: DomainModel](model: M, numbers: Mapping[str, LivePlayer]) -> M:
    """``model`` with ``shown`` set on every player in it, however deep, whose averaged
    number differs from the one the advice used. Nothing else changes."""
    if not numbers:
        return model
    if isinstance(model, WaiverPlayer):
        known = numbers.get(model.player_id)
        if known is None:
            return model
        shown = shown_of(known)
        if (shown.projected, shown.counted) == (model.projected, model.counted):
            return model
        return model.model_copy(update={"shown": shown})

    def again(value: object) -> object:
        if isinstance(value, list):
            return [again(item) for item in value]
        return with_shown(value, numbers) if isinstance(value, DomainModel) else value

    return model.model_copy(update={name: again(value) for name, value in model})


waiver_player = _player
"""A player as the waiver page shows him (for the swap and player answers)."""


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


def _unrated_roster(out: WaiverAdvice) -> WaiverAdvice:
    """``out`` with each rostered player we have no position, and so no numbers, for marked."""
    roster = [
        p if p.position is not None else p.model_copy(update={"unrated": True}) for p in out.roster
    ]
    return out.model_copy(update={"roster": roster})


async def sleeper_waivers(
    request: Request,
    league_id: str,
    user: str,
    service: WaiverService,
    lines: GameLines,
    refresh: bool,
) -> WaiverAdvice:
    """The Waivers answer for a Sleeper-shaped league. Yahoo's is made here too, and nothing
    of it may be kept."""
    try:
        # Refresh reads Sleeper again rather than from what other people's pages kept.
        with reading_fresh() if refresh else nullcontext():
            found = await service.team_advice(
                league_id, user, refresh=refresh, lines=lines, owner=feature_on(request, STAND_IN)
            )
        advice = found.advice
        request.state.roster_id = found.roster_id
        out = await streamed(advice, lines, advice.guillotine)
        out = out.with_claim_runs(await service.claim_runs(league_id, advice, lines))
        out = out.model_copy(
            update={
                "over_roster": over_roster_out(found.over),
                "claims": claim_results_out(found.claims),
            }
        )
        if advice.guillotine is None and await service.is_best_ball(league_id):
            out = out.as_best_ball()
        shown = await service.shown_numbers(
            league_id,
            advice.season,
            advice.week,
            lines=lines,
            owner=feature_on(request, STAND_IN),
        )
        out = with_shown(out, shown)
        out = out.without_adds() if await service.adds_off(league_id) else out
        if notes := news_notes(service, advice.season, advice.week):
            out = out.model_copy(update={"notes": notes})
        if out.has_defenders and advice.season is not None:
            out = _unrated_roster(out)
            out = with_defenders(out, await service.defenders(str(advice.season), advice.week))
        return with_names(out, listed_players(request.app))
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LeagueNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


@router.get(
    "/sleeper/leagues/{league_id}/waivers",
    response_model=WaiverAdvice,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def league_waivers(
    request: Request,
    background: BackgroundTasks,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    user: Annotated[str, Query(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username")],
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    refresh: Annotated[
        bool, Query(description="read this week's news again (if a minute old)")
    ] = False,
) -> WaiverAdvice:
    out = await sleeper_waivers(request, league_id, user, service, lines, refresh)
    roster = getattr(request.state, "roster_id", None)
    if roster is not None:  # the pickups are graded by the team's number in the league
        keep_pickups_after(
            request, background, "sleeper", league_id, str(roster), out, lines.now(), user
        )
    return out


NO_INJURIES = "Injury news isn't available right now. Check your players before kickoff."
"""First among an answer's notes when Sleeper's players come without injury status."""


def news_notes(service: WaiverService, season: int | None, week: int) -> list[str]:
    """What an answer says first when Sleeper's newest projections for ``week`` had
    something missing: that there is no injury news, or how old the ones it uses are."""
    if not service.injuries_known(str(season), week):
        return [NO_INJURIES]
    age = service.standing_in(str(season), week)
    if age is None or age < timedelta(minutes=1):
        return []
    return [
        f"Sleeper isn't sending new projections. These are {_how_old(age)} old. "
        "Check your players for injuries before kickoff."
    ]


def _how_old(age: timedelta) -> str:
    """ "5 minutes", "1 hour", "2 days"."""
    minutes = max(1, int(age.total_seconds() // 60))
    count, unit = (minutes, "minute") if minutes < 60 else (minutes // 60, "hour")
    if unit == "hour" and count >= 48:
        count, unit = count // 24, "day"
    return f"{count} {unit}{'' if count == 1 else 's'}"


def espn_odd() -> HTTPException:
    """No read of this week, and the newest one that came wasn't whole: opening the league
    on ESPN again doesn't help."""
    return HTTPException(
        status_code=502, detail="ESPN sent something we can't read. Try again in a minute."
    )


NO_FREE_PLAYERS = "ESPN didn't send its free agents, so there are no pickups to show."


def espn_notes(app: FastAPI, caller: str, kept: Kept, *, pickups: bool = False) -> list[str]:
    """What an ESPN league's answer says first when a read had something missing: that a
    newer one couldn't be used, that nobody's injury is known, or (``pickups``: on
    Waivers) that there is no one to pick up."""
    store = get_espn_store_of(app)
    notes = []
    if store.refused(caller, kept.league_id):
        old = _how_old(timedelta(seconds=store.age(kept)))
        notes.append(
            f"ESPN isn't sending everything right now. What you see is {old} old. "
            "Check your players for injuries before kickoff."
        )
    if kept.snapshot is not None:
        if not espn_whole.injuries_known(kept.snapshot):
            notes.append(NO_INJURIES)
        if pickups and not espn_whole.free_players_known(kept.snapshot):
            notes.append(NO_FREE_PLAYERS)
    return notes


LEAGUE_STATUSES = frozenset({"pre_draft", "drafting", "in_season", "complete"})
"""The league states Sleeper's own ``status`` takes. Anything else is passed on as null."""


def league_status(value: object) -> str | None:
    """Sleeper's league ``status`` when it is one we know, else ``None``."""
    return value if isinstance(value, str) and value in LEAGUE_STATUSES else None


def league_draft_id(value: object) -> str | None:
    """Sleeper's ``draft_id`` when it is a number, else ``None``."""
    return value if isinstance(value, str) and value.isdecimal() and len(value) <= 25 else None


DRAFT_STATES = frozenset({"pre_draft", "drafting", "paused", "complete"})


_KINDS = (LeagueKind.REDRAFT, LeagueKind.KEEPER, LeagueKind.DYNASTY, LeagueKind.GUILLOTINE)


def league_kind(league: dict[str, object]) -> LeagueKind | None:
    """Sleeper's ``settings.type``: 0 redraft, 1 keeper, 2 dynasty, 3 guillotine."""
    settings = league.get("settings")
    value = settings.get("type") if isinstance(settings, dict) else None
    return _KINDS[value] if type(value) is int and 0 <= value < len(_KINDS) else None


class SleeperLeagueFormat(DomainModel):
    guillotine: bool
    """A guillotine ("Chopped") league: no head-to-head games."""
    best_ball: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """Sleeper counts each team's highest scores by itself: there is no lineup to set."""
    nothing_to_decide: bool = Field(
        default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED
    )
    """A best ball league with pickups off, and no trades to make either (a one-season league,
    or trades switched off): no message before kickoff, on pickups or on the trade deadline is
    ever sent for it."""
    trades_off: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """The commissioner has trades switched off (``disable_trades``)."""
    adds_off: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """The commissioner has pickups switched off (``disable_adds``)."""
    trades_made: bool | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Only with :attr:`trades_off`, once the league plays: whether any trade was completed
    this season (the switch may have come mid-season). ``None``: not asked, or Sleeper
    couldn't say, so no page about trades may be hidden."""
    adds_made: bool | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The same for pickups, with :attr:`adds_off`."""
    name: str | None = None
    """Other people's text: cut to :data:`MAX_LEAGUE_NAME` characters, never logged."""
    status: str | None = None
    """``pre_draft``, ``drafting``, ``in_season`` or ``complete``; ``None``: not sent or odd."""
    draft_id: str | None = None
    """The league's draft, when Sleeper names one."""
    draft_start: int | None = None
    """When that draft is set to start (Unix epoch milliseconds), while it is still to come;
    ``None``: no date, not read, or the read failed. Read for a league whose teams already
    have players (its tabs are open months before the draft), or when ``user`` was given."""
    draft_status: str | None = None
    """That draft's own state (``pre_draft``, ``drafting``, ``paused`` or ``complete``), which
    can be ahead of :attr:`status`; ``None``: not read, the read failed, or odd."""
    has_players: bool | None = None
    """Before and during the draft only: whether any team already has players (a dynasty
    league's rookie draft); ``None``: not asked, or Sleeper couldn't say."""
    draft_slot: int | None = None
    """Only when ``user`` was given: that user's seat in :attr:`draft_id`'s draft order;
    ``None``: no user, order not set, user not in the draft, or a read failed."""
    defenders: int = 0
    """Starting spots for individual defenders (DL, LB, DB, IDP flex): 0 in a league that
    starts none. We don't rate defenders, so the pages say so when this is above 0."""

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
@not_counted(ON_THE_WAY)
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
    guillotine = is_sleeper_guillotine(league)
    rules = finite_numbers(league.get("settings"))
    best_ball = bool(rules.get("best_ball")) and not guillotine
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
    dated = status == "pre_draft" and has_players is True
    draft = (
        await _read_draft(request, service, draft_id)
        if draft_id is not None and (dated or user is not None)
        else None
    )
    trades_off = rules.get("disable_trades") == 1
    adds_off = rules.get("disable_adds") == 1
    # Never read for a league with neither switch off, nor before there is a season to read.
    made = (
        await moves_made(service.client, league_id)
        if (trades_off or adds_off) and status in ("in_season", "complete")
        else Made(None, None)
    )
    return SleeperLeagueFormat(
        guillotine=guillotine,
        best_ball=best_ball,
        trades_off=trades_off,
        adds_off=adds_off,
        trades_made=made.trades if trades_off else None,
        adds_made=made.pickups if adds_off else None,
        nothing_to_decide=best_ball
        and rules.get("disable_adds") == 1
        and (rules.get("type", 0) == 0 or rules.get("disable_trades") == 1),
        name=name.strip()[:MAX_LEAGUE_NAME] or None if isinstance(name, str) else None,
        status=status,
        draft_id=draft_id,
        defenders=_defenders_of(league),
        draft_start=_sane_start(draft.start_time)
        if draft is not None and draft.status == "pre_draft"
        else None,
        draft_status=draft.status if draft is not None and draft.status in DRAFT_STATES else None,
        has_players=has_players,
        league_kind=kind,
        kept=kept,
        keepers_unset=keepers_unset,
        draft_slot=await _draft_slot(request, service, user, draft)
        if user is not None and draft is not None
        else None,
    )


class SleeperTeamPictures(DomainModel):
    pictures: dict[str, str] = Field(default_factory=dict)
    """Each team's own picture by roster number: a Sleeper picture id or ``uploads/<file>``
    (:mod:`ontheclock.team_pictures`). Empty when there is none or pictures are off."""


@router.get(
    "/sleeper/leagues/{league_id}/pictures",
    response_model=SleeperTeamPictures,
    dependencies=[Depends(league_place)],
)
@not_counted(ON_THE_WAY)
async def sleeper_team_pictures(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[WaiverService, Depends(get_waivers)],
) -> SleeperTeamPictures:
    """The league's team pictures, for the circles beside team names. A read that fails
    gives none: the circles keep their letters."""
    if not request.app.state.settings.player_pictures:
        return SleeperTeamPictures()
    try:
        rosters = await service.client.get_raw(f"/league/{league_id}/rosters")
        users = await service.league_users(league_id)
    except AdapterError:
        return SleeperTeamPictures()
    return SleeperTeamPictures(pictures=dict(sleeper_pictures(rosters, users)))


async def _read_draft(
    request: Request, service: WaiverService, draft_id: str
) -> SleeperDraft | None:
    """The league's draft, or ``None`` when it can't be read: extra reads never turn a good
    answer into an error. One more Sleeper call, so it waits for the account's others
    (:func:`league_place`)."""
    try:
        async with places_of(request.app).place(_caller_key(request)):
            return await service.client.get_draft(draft_id)
    except (TooManyWaiting, NotFoundError, UnexpectedPayloadError, PlatformUnavailableError):
        return None


class SleeperTeamChoice(DomainModel):
    roster: int
    """The team's number in its league."""
    name: str | None = None
    """The name its manager gave it."""
    manager: str | None = None
    """The manager's display name on Sleeper."""
    taken: bool = False
    """Somebody runs the team (a manager or a co-manager), so it can be chosen."""
    user: str | None = None
    """Only for the team asked for with ``roster``: the name to send as ``user``."""


class SleeperLeagueTeams(DomainModel):
    name: str | None = None
    teams: list[SleeperTeamChoice] = Field(default_factory=list)


@router.get(
    "/sleeper/leagues/{league_id}/teams",
    response_model=SleeperLeagueTeams,
    dependencies=[Depends(league_place)],
)
@not_counted(ON_THE_WAY)
async def sleeper_league_teams(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[WaiverService, Depends(get_waivers)],
    roster: Annotated[
        int | None,
        Query(ge=1, le=MAX_LISTED_TEAMS, description="The team chosen: also find its `user`"),
    ] = None,
) -> SleeperLeagueTeams:
    """The league's teams, for someone with its link who doesn't know their username. With
    ``roster``, that team also carries the name to open the league with: finding it may take
    one more call to Sleeper, so it is made for the chosen team only."""
    try:
        league = obj(await service.client.get_raw(f"/league/{league_id}"))
        rosters = await service.client.get_raw(f"/league/{league_id}/rosters")
        users = await service.client.get_raw(f"/league/{league_id}/users")
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(
            status_code=502, detail="Sleeper sent something we can't read. Try again in a minute."
        ) from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(
            status_code=503, detail="Sleeper isn't answering right now. Try again in a minute."
        ) from exc
    teams = []
    for number, name, manager, owner in list_teams(rosters, users):
        user = None
        if number == roster and owner is not None:
            user = await username_of(service.client, users, owner)
        teams.append(
            SleeperTeamChoice(
                roster=number,
                name=name,
                manager=manager,
                taken=owner is not None,
                user=user,
            )
        )
    name = league.get("name")
    return SleeperLeagueTeams(
        name=name.strip()[:MAX_LEAGUE_NAME] or None if isinstance(name, str) else None,
        teams=teams,
    )


def _defenders_of(league: dict[str, object]) -> int:
    """Individual-defender starting spots in the league's ``roster_positions`` (0 when the
    list is missing or odd)."""
    listed = league.get("roster_positions")
    if not isinstance(listed, list):
        return 0
    return min(defender_spots(p for p in listed if isinstance(p, str)), 20)


async def _draft_slot(
    request: Request, service: WaiverService, username: str, draft: SleeperDraft
) -> int | None:
    """The user's seat in the draft order, or ``None`` when the order isn't set, the user
    isn't in it, or the user can't be read (another Sleeper call, as in :func:`_read_draft`)."""
    if not draft.draft_order:
        return None
    try:
        async with places_of(request.app).place(_caller_key(request)):
            found = await service.client.get_user(username)
    except (TooManyWaiting, NotFoundError, UnexpectedPayloadError, PlatformUnavailableError):
        return None
    slot = draft.draft_order.get(found.user_id)
    return slot if slot is not None and slot >= 1 else None


def _sane_start(start: int | None) -> int | None:
    """A draft's start time (epoch milliseconds); ``None`` for no date or an odd one."""
    return start if start is not None and 1_500_000_000_000 < start < 4_100_000_000_000 else None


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
    format_name: str = ""
    """"dynasty", "keeper", "best ball" and so on; "" for a one-year league."""
    status: str | None = None
    """``pre_draft``, ``drafting``, ``in_season`` or ``complete``; ``None``: not sent or odd."""
    draft_id: str | None = None
    """The league's draft, when Sleeper names one."""
    draft_start: int | None = None
    """When that draft is set to start (Unix epoch milliseconds); ``None``: no date, or
    the user's drafts couldn't be read."""
    season: str | None = None
    """The season the league is for."""
    previous_league_id: str | None = None
    """Last year's league this one was renewed from, when Sleeper names it."""
    last_season: bool = False
    """Last season's league, not renewed: listed only when asked for (``last=true``)."""


@router.get(
    "/sleeper/users/{username}/leagues",
    response_model=list[SleeperUserLeague],
    dependencies=[Depends(league_place)],
)
@not_counted(ON_THE_WAY)
async def sleeper_user_leagues(
    username: Annotated[str, Path(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username")],
    service: Annotated[WaiverService, Depends(get_waivers)],
    last: bool = False,
) -> list[SleeperUserLeague]:
    """The NFL leagues this Sleeper user is in this season, so the League page can offer
    a list instead of asking for a league link. This season is Sleeper's own
    ``league_season``, not a constant; at most :data:`MAX_LISTED_LEAGUES`.

    ``last=true`` adds, after them, last season's leagues that no new one was renewed
    from, while this season has no games yet (:func:`_not_started`). Only the League
    page's list asks: everything else must not take one for a live league."""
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
    starts = await _draft_starts(service, user.user_id, str(season))
    found = [league for league in found if league.sport in (None, "nfl")]
    rows = [_listed(league, str(season), starts) for league in found]
    if last and _not_started(state, int(season), datetime.now(UTC)):
        renewed = {league.previous_league_id for league in found}
        rows += await _last_season(client, user.user_id, int(season) - 1, renewed)
    return rows[:MAX_LISTED_LEAGUES]


def _listed(
    league: SleeperLeague, season: str, starts: Mapping[str, int], *, last: bool = False
) -> SleeperUserLeague:
    return SleeperUserLeague(
        league_id=league.league_id,
        name=(league.name or "").strip()[:MAX_LEAGUE_NAME] or "Sleeper league",
        teams=league.total_rosters or league.settings.num_teams,
        guillotine=league.settings.type == GUILLOTINE_TYPE,
        format_name=format_name(league.settings.type, league.settings.best_ball),
        status=league_status(league.status),
        draft_id=league_draft_id(league.draft_id),
        draft_start=starts.get(league.draft_id or ""),
        season=season,
        previous_league_id=_earlier_id(league.previous_league_id),
        last_season=last,
    )


def _earlier_id(value: str | None) -> str | None:
    """Sleeper sends "0" or nothing for a league that wasn't renewed."""
    found = league_draft_id(value)  # the same shape: digits, not too long
    return None if found == "0" else found


def _not_started(state: Mapping[str, Any], season: int, now: datetime) -> bool:
    """Whether ``season``, the one Sleeper lists leagues for, has had no games: it is this
    calendar year's (Sleeper turns over about February) and the regular season isn't on.
    In January Sleeper still lists the season just played."""
    playing = str(state.get("season")) == str(season) and state.get("season_type") in (
        "regular",
        "post",
    )
    return season == now.year and not playing


async def _last_season(
    client: SleeperClient, user_id: str, season: int, renewed: set[str | None]
) -> list[SleeperUserLeague]:
    """``season``'s leagues that none of this season's was ``renewed`` from. A read that
    fails leaves this season's list as it is."""
    try:
        found = await client.get_user_leagues(user_id, str(season))
    except (NotFoundError, UnexpectedPayloadError, PlatformUnavailableError):
        return []
    return [
        _listed(league, str(season), {}, last=True)
        for league in found
        if league.sport in (None, "nfl") and league.league_id not in renewed
    ]


async def _draft_starts(service: WaiverService, user_id: str, season: str) -> dict[str, int]:
    """Start times of the user's drafts this season, by draft id. One extra read, and never
    a reason to fail the list: an unreadable answer or entry just leaves dates out."""
    try:
        drafts = await service.client.get_user_drafts(user_id, season, on_bad_entry=lambda _: None)
    except (NotFoundError, UnexpectedPayloadError, PlatformUnavailableError):
        return {}
    return {
        d.draft_id: d.start_time
        for d in drafts
        if d.start_time is not None and 1_500_000_000_000 < d.start_time < 4_100_000_000_000
    }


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
    pictures: dict[str, str] = Field(default_factory=dict)
    """Each team's own picture by team number: an address on ESPN's picture servers
    (:mod:`ontheclock.team_pictures`). Empty when pictures are switched off."""
    drafted: bool | None = None
    """Whether the league has drafted: ``False`` when no team had a player at the last
    read, ``None`` when that read can't say (an older one)."""
    season_over: bool = False
    """The league's whole season has been played: ESPN's last week for it is past, or only
    the look-back history is kept (issue #813) and its waivers read has expired."""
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
            pictures={} if shape is None else {str(team): url for team, url in shape.pictures},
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


def _starts_defenders(snapshot: EspnWaiverSnapshot) -> bool:
    counts = snapshot.lineup_slot_counts.items()
    return any(n > 0 and LINEUP_SLOTS.get(slot) in IDP_SLOTS for slot, n in counts)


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
@not_counted(UPLOAD)
async def espn_waivers_from_snapshot(
    request: Request,
    background: BackgroundTasks,
    league_id: EspnLeagueId,
    store: Annotated[EspnWaiverStore, Depends(get_espn_store)],
    lines: Lines,
) -> WaiverAdvice:
    """Advice from a league snapshot the extension read on ESPN (docs/WAIVERS.md); the
    answer is also kept for the League page."""
    raw = await _body(request, MAX_SNAPSHOT_BYTES)
    try:
        snapshot = _parse(EspnWeekUpload, raw)
    except HTTPException:
        store.refuse(_caller_key(request), league_id)
        raise
    before = store.get(_caller_key(request), league_id)
    if before is not None and before.season > snapshot.season:
        # Last season's page changes nothing: the answer is this season's (#1267).
        return await _kept_answer(request.app, _caller_key(request), before, lines)
    try:
        espn_whole.check(snapshot, datetime.now(UTC).date())
        if (
            before is not None
            and before.upload
            and store.age(before) < espn_whole.SINCE_SECONDS
            and espn_whole.emptied(snapshot)
        ):
            espn_whole.check_since(snapshot, _parse(EspnWaiverSnapshot, before.sent()))
    except espn_whole.NotWholeLeagueError as exc:
        log.warning("an ESPN league the extension sent is not whole: %s", exc)
        store.refuse(_caller_key(request), league_id)
        raise HTTPException(status_code=422, detail="ESPN left something out") from exc
    if before is not None:
        week = await lines.week(snapshot.season, snapshot.period)
        # Off the event loop: an upload may be large.
        filled = await asyncio.to_thread(
            lambda: with_last_opponent(
                with_last_pool(raw, before.sent(), before.read_at, lines.now(), week),
                before.sent(),
            )
        )
        if filled is not raw:
            raw, snapshot = filled, _parse(EspnWeekUpload, filled)
    read_at = datetime.now(UTC)
    news, corrected = await asyncio.gather(
        _read_news(request.app, snapshot.season, snapshot.period),
        _corrected(request.app, _caller_key(request), snapshot),
    )
    sleeper = await _todays_news(request.app, snapshot, news, read_at)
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
    if kind is Kind.WAIVERS and snapshot.scoring_items:
        await _keep_rules(request, league_id, snapshot, read_at)
    await _keep_numbers(request, league_id, snapshot, read_at, lines)
    await forget_if_deleted(request.app, _caller_account(request))
    out = await streamed(advice, lines, guillotine_view(snapshot))
    out = out.with_claim_runs(_espn_claim_runs(snapshot, now))
    keep_pickups_after(
        request, background, "espn", league_id, str(snapshot.team_id), out, lines.now()
    )
    return out


async def _keep_rules(
    request: Request, league_id: str, snapshot: EspnWaiverSnapshot, read_at: datetime
) -> None:
    rules = EspnKeptRules(season=snapshot.season, scoring_items=snapshot.scoring_items or [])
    get_espn_store_of(request.app).put_rules(_caller_key(request), league_id, rules)
    payload = rules.model_dump_json(by_alias=True).encode()
    await keep_copy(request, league_id, Kind.RULES, payload, read_at)


async def restore_rules(app: FastAPI, caller: str, copy: Copy, age: float) -> Apply:
    rules = EspnKeptRules.model_validate_json(copy.payload)
    return lambda: get_espn_store_of(app).put_rules(caller, copy.league_id, rules)


@dataclass(frozen=True)
class LookBack:
    """What a page that looks back reads an ESPN league's season with, once nothing is
    left ahead of it."""

    season: int
    scoring: ScoringSettings
    snapshot: EspnWaiverSnapshot | None
    """The last read, while it is still kept (a week after the last visit)."""


def look_back(request: Request, league_id: str) -> LookBack | None:
    """From the last read, else from the rules kept beside the finished season's history.
    ``None``: not drafted, or the rules are not known."""
    store = get_espn_store_of(request.app)
    caller = _caller_key(request)
    kept = store.get(caller, league_id)
    snapshot = None if kept is None else kept.snapshot
    if snapshot is not None:
        if _drafted(snapshot) is False:
            return None
        season, items = snapshot.season, snapshot.scoring_items
    elif (rules := store.rules(caller, league_id)) is not None:
        season, items = rules.season, rules.scoring_items
    else:
        return None
    scoring = scoring_of_items(items)
    return None if scoring is None else LookBack(season, scoring, snapshot)


async def season_to_date(
    service: WaiverService, season: int, scoring: ScoringSettings
) -> tuple[bool, SeasonStats | None]:
    """``(asked, stats)``: the games of ``season``, while the NFL's calendar is on it (the
    store the Sleeper pages share holds one season); after the regular season, all of them.
    ``asked`` is false when there is nothing to read yet, or the season is another."""
    state = obj(await service.client.get_raw_nfl_state())
    if str(state.get("season")) != str(season) or state.get("season_type") == "pre":
        return False, None
    week = state.get("week") if state.get("season_type") == "regular" else MAX_WEEK
    if not isinstance(week, int) or not 1 <= week <= MAX_WEEK:
        return False, None
    return True, await service.season_stats(str(season), week, scoring)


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


class _TeamLogo(ExtensionModel):
    id: int
    logo: Annotated[str | None, BeforeValidator(espn_picture)] = None


class _TeamLogos(ExtensionModel):
    """Each team's picture in the extension's upload, only where ESPN hosts it. Read apart
    from the snapshot, like the league's name, so the January test's read is unchanged."""

    teams: list[_TeamLogo] = Field(default_factory=list, max_length=MAX_TEAMS)


def _team_logos(upload: bytes) -> tuple[tuple[int, str], ...]:
    try:
        teams = _TeamLogos.model_validate_json(upload).teams
    except ValidationError:
        return ()  # the circles keep their letters
    return tuple((t.id, t.logo) for t in teams if t.logo is not None)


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
        pictures=_team_logos(upload),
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
    snapshot = EspnWeekUpload.model_validate_json(copy.payload)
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


async def _todays_news(
    app: FastAPI, snapshot: EspnWaiverSnapshot, news: News | None, read_at: datetime
) -> _FromSleeper:
    """:func:`_from_sleeper`, with the defenders' statuses in a league that starts them: a
    read of their own, one copy for everybody (issue #1692)."""
    found = _from_sleeper(app, snapshot, news, read_at)
    if news is None or news.players is None or found.injuries_at is None:
        return found
    if not _starts_defenders(snapshot) or (service := get_espn_news(app)) is None:
        return found
    defenders = await service.defenders(snapshot.season, snapshot.period)
    newer = newer_defenders(snapshot.players, defenders, news.players, read_at)
    return replace(found, statuses={**newer, **found.statuses})


async def espn_alert_week(
    app: FastAPI, snapshot: EspnWaiverSnapshot, read_at: datetime, news: News | None
) -> tuple[LineupWeek, datetime | None]:
    """The week the Lineup tab works from, for a phone alert (docs/ALERTS.md), and when
    the injury news in it was read (``None``: there was none)."""
    sleeper = await _todays_news(app, snapshot, news, read_at)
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


async def last_read_of(request: Request, league_id: str) -> Kept | None:
    """:func:`current_league` for what outlives a season (the rules, the finished weeks,
    who was on which team): a league whose last week has passed is given as it was last
    read, not refused. ``None``: no league."""
    try:
        return await current_league(request, league_id, this_week_only=False)
    except HTTPException as error:
        kept = get_espn_store_of(request.app).get(_caller_key(request), league_id)
        final = (
            None if kept is None or kept.snapshot is None else kept.snapshot.final_scoring_period
        )
        if error.status_code != 409 or final is None or error.detail != season_over_text(final):
            raise
        return kept


WEEK_ONE = "Your season starts with week 1. This page opens then."


async def before_week_one(request: Request, league_id: str) -> bool:
    """For a league with no waivers read: whether that is only because its season hasn't
    started. The league page was read (the practice copy), and no week's read ran out."""
    await restore_kinds(request, league_id, Kind.PRACTICE)
    page = request.app.state.practice_drafts.espn_leagues.get(client_address(request), league_id)
    if page is None or await read_ran_out(request, league_id, "waivers"):
        return False
    if not page.league.draft_detail.drafted:
        return True
    try:
        state = await get_waivers_of(request.app).nfl_week()
    except (AdapterError, ValueError) as exc:
        log.warning("the NFL week could not be read (%s)", type(exc).__name__)
        return False
    return state is None or int(state[0]) < page.season


async def _plain_if_finished(request: Request, caller: str, league_id: str) -> None:
    """No waivers read any more, but the history of a league whose season is over is
    still kept: the plain answer, not "open it on ESPN" (issue #813)."""
    await restore_kinds(request, league_id, Kind.HISTORY)
    if (ended := finished_season(request.app, caller, league_id)) is not None:
        raise HTTPException(status_code=409, detail=season_over_text(ended[1]))


def finished_season(app: FastAPI, caller: str, league_id: str) -> tuple[int, int] | None:
    """``(season, last week)`` of a league whose whole season is in the history kept."""
    kept = _power_store(app).get(caller, league_id)
    if kept is None or kept.keep <= KEEP_SECONDS:
        return None
    return kept.season, max(kept.final_week, *kept.league.weekly, 0)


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
            if store.refused(caller, league_id):
                raise espn_odd()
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
    snapshot = EspnWeekUpload.model_validate_json(kept.sent())
    sleeper = await _todays_news(app, snapshot, news, kept.read_at)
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
@not_counted(ON_THE_WAY)
async def espn_leagues_kept(
    request: Request, store: Annotated[EspnWaiverStore, Depends(get_espn_store)]
) -> list[EspnLeagueKept]:
    """The ESPN leagues the extension sent for this person, most recent first, then those
    whose season is over and only the look-back history is kept (issue #813)."""
    caller = _caller_key(request)
    shown: bool = request.app.state.settings.player_pictures

    def listed_as(one: Kept) -> _Listed:
        league = EspnLeagueKept.of(one)
        if not shown:
            league = league.model_copy(update={"pictures": {}})
        snapshot, shape = one.snapshot, one.shape
        if snapshot is None:
            return _Listed(one.at, league)
        held = None
        if shape is not None and shape.drafted is False:
            held = held_of(snapshot, shape.keepers)
        return _Listed(one.at, league, snapshot.final_scoring_period, season_ended(snapshot), held)

    in_memory = {k.league_id: listed_as(k) for k in store.leagues(caller)}
    # The leagues only on the file are looked at one at a time and let go of again: a list
    # needs a few fields, so only those are kept, never the unpacked league.

    def look(league_id: str) -> _Listed | None:
        one = store.get(caller, league_id)
        return None if one is None else listed_as(one)

    on_file = await restore_each(request, Kind.WAIVERS, look, name="leagues", exact=False)
    # Looked at again: a league that another page was opening meanwhile (the League page asks
    # for both at once after a restart) is no longer only on the file, and came after the
    # first look.
    in_memory |= {k.league_id: listed_as(k) for k in store.leagues(caller)}
    kept = {one.league.league_id: one for one in on_file} | in_memory
    newest_first = sorted(kept.values(), key=lambda one: one.at, reverse=True)
    found = await _with_keepers(
        request.app, newest_first, await _with_season_over(request.app, newest_first)
    )
    # After a restart the finished leagues' history copies are still on disk, whether or not
    # a live league was found (the live ones' histories are not needed to list them).
    store_of_weeks = _power_store(request.app)

    def over() -> dict[str, EspnLeagueKept]:
        return {
            league_id: _finished_league(league_id, kept_weeks)
            for league_id, kept_weeks in store_of_weeks.finished(caller)
        }

    finished = over()

    def look_back(league_id: str) -> EspnLeagueKept | None:
        kept_weeks = store_of_weeks.get(caller, league_id)
        if kept_weeks is None or kept_weeks.keep <= KEEP_SECONDS:
            return None
        return _finished_league(league_id, kept_weeks)

    old = await restore_each(request, Kind.HISTORY_OVER, look_back, name="look-back")
    finished = {one.league_id: one for one in old} | finished | over()
    listed = {k.league_id for k in found}
    found += [
        league
        for league in sorted(finished.values(), key=lambda one: one.read_at, reverse=True)
        if league.league_id not in listed
    ]
    if not found and store.any_refused(caller):
        raise espn_odd()  # not "open your league on ESPN": the person just did
    return found


@dataclass(frozen=True)
class _Listed:
    """A league of the list, and what says whether its season is over."""

    at: float
    league: EspnLeagueKept
    ends: int | None = None
    """The league's last scoring period, when ESPN said it."""
    read_after: bool = False
    """It was read after that period."""
    held: Held | None = None
    """An undrafted keeper league's rosters."""


async def _with_season_over(app: FastAPI, kept: Sequence[_Listed]) -> list[EspnLeagueKept]:
    """The leagues with ``season_over`` as :func:`_check_season_over` judges it (issue
    #1616): the NFL week is asked once a season, and only when some league says its end."""
    service = get_espn_news(app)
    seasons = {one.league.season for one in kept if one.ends is not None}
    weeks = {} if service is None else {s: await service.week_now(s) for s in sorted(seasons)}

    def over(one: _Listed) -> bool:
        week = weeks.get(one.league.season)
        return one.read_after or (one.ends is not None and week is not None and week > one.ends)

    return [
        one.league.model_copy(update={"season_over": True}) if over(one) else one.league
        for one in kept
    ]


def _finished_league(league_id: str, kept: KeptWeeks) -> EspnLeagueKept:
    """A league known only by the history of its finished season."""
    return EspnLeagueKept(
        league_id=league_id,
        name=kept.name,
        season=kept.season,
        read_at=kept.read_at,
        teams=kept.teams,
        season_over=True,
        league_kind=_espn_kind(kept.keepers),
    )


async def _with_keepers(
    app: FastAPI, listed: Sequence[_Listed], leagues: Sequence[EspnLeagueKept]
) -> list[EspnLeagueKept]:
    """``leagues`` (one for each of ``listed``, in its order), each undrafted keeper
    league's kept players matched to our ids. The player list is asked for only when there
    is such a league."""
    service = get_espn_news(app)
    index = None
    if service is not None and any(one.held is not None for one in listed):
        index = await service.player_index()

    def filled(one: _Listed, league: EspnLeagueKept) -> EspnLeagueKept:
        if one.held is None or index is None:
            return league
        found = kept_of(one.held, index)
        update = {"kept": found.kept, "keepers_unset": found.unset, "my_players": found.mine}
        return league.model_copy(update=update)

    return [filled(one, league) for one, league in zip(listed, leagues, strict=True)]


@router.get(
    "/espn/leagues/{league_id}/waivers",
    response_model=WaiverAdvice,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.WAIVERS)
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
    if get_espn_store_of(request.app).refused(_caller_key(request), league_id):
        return espn_odd()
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
    out = await streamed(advice, lines, kept.guillotine)
    if notes := espn_notes(app, caller, kept, pickups=True):
        out = out.model_copy(update={"notes": notes})
    return out.with_claim_runs(_espn_claim_runs(kept.snapshot, lines.now()))


def _espn_claim_runs(snapshot: EspnWaiverSnapshot | None, now: datetime) -> dict[str, datetime]:
    players = () if snapshot is None else snapshot.players
    return espn_claim_runs({str(p.id): (p.status, p.waiver_process_date) for p in players}, now)
