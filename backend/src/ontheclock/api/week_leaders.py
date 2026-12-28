"""The best of a week (issue #2205): leaders at each position, the best lineup the week
could have made and, with a league, who has each of them. Read-only; the figures are
:mod:`ontheclock.waivers.week_leaders`'s.

* ``GET /api/v1/week-leaders?week=&scoring=``
* ``GET /api/v1/sleeper/leagues/{league_id}/week-leaders?user=&week=``
* ``GET /api/v1/espn/leagues/{league_id}/week-leaders?week=``

``week``: left out, the latest with games; 0, the season so far (its finished weeks).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ontheclock.adapters.errors import AdapterError, NotFoundError
from ontheclock.adapters.espn.mapping import defense_team
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.adapters.sleeper.team_names import owner_team_names
from ontheclock.api.board import PPR
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import SleeperLeagueId, SleeperUser, _espn_kept
from ontheclock.api.waivers import EspnLeagueId, get_game_lines, get_waivers, league_place
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import RosterSlot
from ontheclock.domain.models import DomainModel, ScoringSettings
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.league_copies import Kind, restored
from ontheclock.waivers.espn import roster_positions
from ontheclock.waivers.espn_form import league_scoring_of
from ontheclock.waivers.espn_news import sleeper_id
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.matchup import Game
from ontheclock.waivers.player_games import opponent_of
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.swap_espn import team_names
from ontheclock.waivers.week_leaders import (
    POSITIONS,
    USUAL_SEATS,
    Scorer,
    best_team,
    leaders,
    season_scorers,
    total,
    week_scorers,
)

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

LAST_WEEK = 18
_LIVE_SECONDS = 30.0
_DONE_SECONDS = 3600.0
"""A finished week's rows are read again after this long: scores are corrected."""
_KEPT_WEEKS = 6

Week = Annotated[int | None, Query(ge=0, le=LAST_WEEK)]
Status = Literal["yours", "taken", "free"]


class LeaderOut(DomainModel):
    player_id: str
    name: str
    position: str
    team: str | None
    """His club that week; ``None`` in the season's totals when not known."""
    opponent: str | None
    """Who his club played that week; ``None``: not known, or the season's totals."""
    points: float
    line: str | None
    status: Status | None
    """With a league: who has him now; ``None`` without one, or when we can't tell."""
    owner: str | None


class PositionLeadersOut(DomainModel):
    position: str
    players: list[LeaderOut]


class SeatOut(DomainModel):
    slot: str
    player: LeaderOut | None


class WeekLeadersOut(DomainModel):
    unread: bool = False
    """The scores couldn't be read: nothing else here means anything."""
    season: int
    week: int
    """The week shown; 0: the season's finished weeks together."""
    latest: int
    """The latest week with games (0: none yet)."""
    so_far: bool
    """The week shown is still being played."""
    positions: list[PositionLeadersOut]
    best: list[SeatOut]
    total: float
    yours: float | None
    """With a Sleeper league and one week: the most your roster of that week could have
    scored."""


class _UnreadError(Exception):
    """The season's games couldn't be read."""


def _nothing() -> WeekLeadersOut:
    return WeekLeadersOut(
        unread=True,
        season=0,
        week=0,
        latest=0,
        so_far=False,
        positions=[],
        best=[],
        total=0.0,
        yours=None,
    )


@dataclass(frozen=True)
class _Now:
    season: int
    week: int
    """The week being played, or the last one once the season is over."""
    over: bool


@dataclass(frozen=True)
class _League:
    """What a chosen league adds."""

    seats: tuple[RosterSlot, ...] = USUAL_SEATS
    owners: Mapping[str, tuple[Status, str | None]] | None = None
    """By Sleeper player id, who has him; ``None``: no league. Not in it: free."""
    unknown: frozenset[str] = frozenset()
    """Players we can't tell apart in this league, so nothing is said of them."""
    roster_week: int | None = None
    """My team's number, to read its roster of a week (Sleeper)."""
    league_id: str | None = None


class _Rows:
    """A few weeks' stats rows, shared by everyone who asks."""

    def __init__(self) -> None:
        self._kept: OrderedDict[tuple[int, int], tuple[float, list[SleeperStatRow]]] = OrderedDict()
        self._lock = asyncio.Lock()

    async def week(
        self, service: WaiverService, season: int, week: int, *, live: bool
    ) -> list[SleeperStatRow]:
        async with self._lock:
            keep = _LIVE_SECONDS if live else _DONE_SECONDS
            found = self._kept.get((season, week))
            if found is not None and time.monotonic() - found[0] < keep:
                return found[1]
            rows = await service.client.get_week_stats(str(season), week, fresh=live)
            self._kept[(season, week)] = (time.monotonic(), rows)
            self._kept.move_to_end((season, week))
            while len(self._kept) > _KEPT_WEEKS:
                self._kept.popitem(last=False)
            return rows


def _rows_of(request: Request) -> _Rows:
    rows: _Rows | None = getattr(request.app.state, "week_leader_rows", None)
    if rows is None:
        rows = request.app.state.week_leader_rows = _Rows()
    return rows


async def _now(service: WaiverService) -> _Now:
    state = obj(await service.client.get_raw_nfl_state())
    season = int(str(state.get("season")))
    kind, week = state.get("season_type"), state.get("week")
    if kind == "regular" and isinstance(week, int) and 1 <= week <= LAST_WEEK:
        return _Now(season, week, False)
    # Over: this season once January's games begin, else the one before.
    return _Now(season if kind == "post" else season - 1, LAST_WEEK, True)


async def _latest(request: Request, service: WaiverService, now: _Now) -> int:
    """The latest week with games."""
    if now.over:
        return now.week
    rows = await _rows_of(request).week(service, now.season, now.week, live=True)
    played = any(r.stats.get("gp", 0.0) > 0 for r in rows)
    return now.week if played else now.week - 1


async def _season_totals(
    request: Request, service: WaiverService, now: _Now, latest: int, scoring: ScoringSettings
) -> list[Scorer]:
    """The finished weeks together."""
    through = latest if now.over or latest < now.week else latest - 1
    if through < 1:
        return []
    stats = await service.season_stats(str(now.season), through + 1, scoring)
    if stats is None:
        raise _UnreadError
    weeks = [stats.shown_points(w) for w in range(1, stats.weeks + 1)]
    return await asyncio.to_thread(season_scorers, weeks, stats.positions)


async def _names(request: Request) -> Mapping[str, Any]:
    """Sleeper's player list by id; empty when it can't be had."""
    advice = getattr(request.app.state, "advice", None)
    if advice is None:
        return {}
    try:
        index = await advice.players.index()
    except (AdapterError, ValueError) as exc:
        _log.warning("players could not be named (%s)", type(exc).__name__)
        return {}
    return {} if index is None else index.players


def _leader(
    scorer: Scorer, listed: Mapping[str, Any], league: _League, games: Mapping[str, Game]
) -> LeaderOut:
    entry = listed.get(scorer.player_id)
    name = scorer.name or getattr(entry, "name", None) or scorer.player_id
    status: Status | None = None
    owner = None
    if league.owners is not None and scorer.player_id not in league.unknown:
        status, owner = league.owners.get(scorer.player_id, ("free", None))
    return LeaderOut(
        player_id=scorer.player_id,
        name=name,
        position=scorer.position.value,
        team=scorer.team or (None if entry is None else entry.team),
        opponent=None if scorer.team is None else opponent_of(games, scorer.team),
        points=scorer.points,
        line=scorer.line,
        status=status,
        owner=owner,
    )


def _answer(
    scorers: list[Scorer],
    listed: Mapping[str, Any],
    league: _League,
    *,
    now: _Now,
    week: int,
    latest: int,
    mine: frozenset[str] | None,
    games: Mapping[str, Game],
) -> WeekLeadersOut:
    named = [
        s if s.name else replace(s, name=getattr(listed.get(s.player_id), "name", None))
        for s in scorers
    ]
    best = best_team(named, league.seats)
    ranked = leaders(named)
    yours = None
    if mine is not None:
        yours = total(best_team([s for s in named if s.player_id in mine], league.seats))
    return WeekLeadersOut(
        season=now.season,
        week=week,
        latest=latest,
        so_far=week == now.week and not now.over,
        positions=[
            PositionLeadersOut(
                position=p.value, players=[_leader(s, listed, league, games) for s in ranked[p]]
            )
            for p in POSITIONS
        ],
        best=[
            SeatOut(
                slot=slot.value, player=None if s is None else _leader(s, listed, league, games)
            )
            for slot, s in best
        ],
        total=total(best),
        yours=yours,
    )


async def _my_roster(service: WaiverService, league: _League, week: int) -> frozenset[str] | None:
    """Who was on my roster in ``week``; ``None`` when that isn't known."""
    if league.league_id is None or league.roster_week is None:
        return None
    try:
        matchups = await service.client.get_raw(f"/league/{league.league_id}/matchups/{week}")
    except AdapterError as exc:
        _log.warning("a week's roster could not be read (%s)", type(exc).__name__)
        return None
    for entry in matchups if isinstance(matchups, list) else []:
        if isinstance(entry, dict) and entry.get("roster_id") == league.roster_week:
            players = entry.get("players")
            return frozenset(map(str, players)) if isinstance(players, list) else None
    return None


async def _answered(
    request: Request,
    service: WaiverService,
    asked: int | None,
    scoring: ScoringSettings,
    league: _League,
) -> WeekLeadersOut:
    try:
        now = await _now(service)
        latest = await _latest(request, service, now)
        week = latest if asked is None else min(asked, latest)
        if week == 0:
            scorers = await _season_totals(request, service, now, latest, scoring)
        else:
            live = not now.over and week == now.week
            rows = await _rows_of(request).week(service, now.season, week, live=live)
            scorers = await asyncio.to_thread(week_scorers, rows, scoring)
    except (AdapterError, ValueError, _UnreadError) as exc:
        _log.warning("week leaders could not be read (%s)", type(exc).__name__)
        return _nothing()
    listed = await _names(request)
    mine = None if week == 0 else await _my_roster(service, league, week)
    found = None if week == 0 else await get_game_lines(request).week(now.season, week)
    return await asyncio.to_thread(
        _answer,
        scorers,
        listed,
        league,
        now=now,
        week=week,
        latest=latest,
        mine=mine,
        games={} if found is None else found.games,
    )


@router.get("/week-leaders", response_model=WeekLeadersOut)
async def week_leaders(
    request: Request,
    service: Annotated[WaiverService, Depends(get_waivers)],
    week: Week = None,
    scoring: Annotated[Literal["ppr", "half", "std"], Query()] = "ppr",
) -> WeekLeadersOut:
    """The week's leaders in a usual lineup, no league chosen."""
    table = league_scoring(PPR[scoring])
    return await _answered(request, service, week, table, _League())


def _seats(positions: object) -> tuple[RosterSlot, ...]:
    """A league's starting seats; the usual ones when it names none we know."""
    names = positions if isinstance(positions, list) else []
    known = {s.value for s in RosterSlot} - {RosterSlot.BENCH.value}
    return tuple(RosterSlot(n) for n in names if n in known) or USUAL_SEATS


async def _sleeper_league(
    service: WaiverService, league_id: str, user: str
) -> tuple[ScoringSettings, _League]:
    client = service.client
    try:
        league, rosters, users, who = await asyncio.gather(
            client.get_raw(f"/league/{league_id}"),
            client.get_raw(f"/league/{league_id}/rosters"),
            client.get_raw(f"/league/{league_id}/users"),
            client.get_user(user),
        )
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Couldn't find that league or user.") from None
    except AdapterError as exc:
        _log.warning("a league could not be read (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503, detail="Couldn't read your league. Try again."
        ) from None
    league = obj(league)
    names = owner_team_names(users)
    owners: dict[str, tuple[Status, str | None]] = {}
    mine_number = None
    for roster in rosters if isinstance(rosters, list) else []:
        if not isinstance(roster, dict):
            continue
        held = [str(o) for o in (roster.get("owner_id"), *(roster.get("co_owners") or [])) if o]
        mine = who.user_id in held
        label = next((names[o] for o in held if o in names), None)
        if mine:
            mine_number = roster.get("roster_id")
        for player_id in roster.get("players") or []:
            owners[str(player_id)] = ("yours", None) if mine else ("taken", label)
    if mine_number is None:
        raise HTTPException(status_code=404, detail="That user has no team in this league.")
    scoring = finite_numbers(league.get("scoring_settings"))
    table = league_scoring(scoring.get("rec", 0.0), scoring.get("bonus_rec_te", 0.0), table=scoring)
    return table, _League(
        _seats(league.get("roster_positions")),
        owners,
        roster_week=mine_number,
        league_id=league_id,
    )


@router.get(
    "/sleeper/leagues/{league_id}/week-leaders",
    response_model=WeekLeadersOut,
    dependencies=[Depends(league_place)],
)
async def sleeper_week_leaders(
    request: Request,
    league_id: SleeperLeagueId,
    user: SleeperUser,
    service: Annotated[WaiverService, Depends(get_waivers)],
    week: Week = None,
) -> WeekLeadersOut:
    """As :func:`week_leaders`, in this league's scoring and lineup."""
    scoring, league = await _sleeper_league(service, league_id, user)
    return await _answered(request, service, week, scoring, league)


@router.get(
    "/espn/leagues/{league_id}/week-leaders",
    response_model=WeekLeadersOut,
    dependencies=[restored(Kind.WAIVERS)],
)
async def espn_week_leaders(
    request: Request,
    league_id: EspnLeagueId,
    service: Annotated[WaiverService, Depends(get_waivers)],
    week: Week = None,
) -> WeekLeadersOut:
    """As :func:`week_leaders`, for a league the extension read on ESPN."""
    kept, snapshot = await _espn_kept(request, league_id, finished_ok=True)
    scoring = league_scoring_of(snapshot)
    if scoring is None:
        raise HTTPException(
            status_code=409,
            detail="Open your ESPN league once with the extension to see this.",
        )
    advice = getattr(request.app.state, "advice", None)
    index = None
    if advice is not None:
        try:
            index = await advice.players.index()
        except (AdapterError, ValueError) as exc:
            _log.warning("an ESPN league's players could not be matched (%s)", type(exc).__name__)
    seats = _seats(roster_positions(snapshot.lineup_slot_counts))
    league = _League(seats) if index is None else _espn_owners(kept, index, seats)
    return await _answered(request, service, week, scoring, league)


def _espn_owners(kept: Kept, index: Any, seats: tuple[RosterSlot, ...]) -> _League:
    snapshot = kept.snapshot
    assert snapshot is not None  # noqa: S101  # _espn_kept refused it otherwise
    names = team_names(kept)
    keys = {p.id: defense_team(p.id) or sleeper_id(p, index) for p in snapshot.players}
    owners: dict[str, tuple[Status, str | None]] = {}
    unmatched = False
    for team in snapshot.teams:
        mine = team.id == snapshot.team_id
        for espn_id in team.players:
            key = keys.get(espn_id) or defense_team(espn_id)
            if key is None:
                unmatched = True
                continue
            owners[key] = (
                ("yours", None) if mine else ("taken", names.get(team.id) or f"Team {team.id}")
            )
    # A player we can't match could be anyone's, so then only the matched free ones are free.
    unknown = (
        frozenset(index.players) - {k for k in keys.values() if k} if unmatched else frozenset()
    )
    return _League(seats, owners, unknown)
