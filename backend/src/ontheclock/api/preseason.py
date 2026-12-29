"""``GET /api/v1/preseason`` (issue #2710): the preseason games, player by player. No league
in it, so one answer serves everybody. A week is read again every few hours until three days
after its last game, then never. Signed in, as the other routes."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request

from ontheclock.adapters.errors import AdapterError, NotFoundError
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.listed import listed_depth, listed_players
from ontheclock.api.security import limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.preseason import SKILL, WEEKS, Line, Week, parse
from ontheclock.usage.features import NFL_NUMBERS, not_counted

_LOG = logging.getLogger(__name__)
_READ_SECONDS = 15.0
_AGAIN = timedelta(hours=3)
_SETTLED = timedelta(days=3)
_STARTERS = 2
"""Places of the depth chart whose rest is worth telling."""

router = APIRouter(
    prefix="/api/v1",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class PreseasonLineOut(DomainModel):
    week: int
    day: date
    game_id: str
    player_id: str
    name: str
    position: str
    team: str
    started: bool
    snaps: int | None
    team_snaps: int | None
    targets: int
    carries: int
    catches: int
    rush_yards: int
    receiving_yards: int
    passes: int
    completions: int
    pass_yards: int
    touchdowns: int


class PreseasonSatOut(DomainModel):
    week: int
    player_id: str
    name: str
    position: str
    team: str


class PreseasonOut(DomainModel):
    season: int
    current: bool
    """These games are this summer's: the regular season hasn't started."""
    lines: list[PreseasonLineOut]
    sat_out: list[PreseasonSatOut]
    """Only for this summer's games: the depth chart is today's."""


@dataclass
class _Kept:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    weeks: dict[tuple[int, int], tuple[datetime, Week]] = field(default_factory=dict)


def _kept(app: FastAPI) -> _Kept:
    found: _Kept | None = getattr(app.state, "preseason", None)
    if found is None:
        found = app.state.preseason = _Kept()
    return found


def _stands(read: datetime, week: Week, now: datetime) -> bool:
    last = max((line.day for line in week.lines), default=None)
    if last is not None and read.date() - last >= _SETTLED:
        return True
    return now - read < _AGAIN


async def _week(app: FastAPI, season: int, number: int, now: datetime) -> Week:
    kept = _kept(app)
    found = kept.weeks.get((season, number))
    if found is not None and _stands(*found, now):
        return found[1]
    try:
        async with asyncio.timeout(_READ_SECONDS):
            raw = await app.state.sleeper_client.get_raw_preseason_stats(season, number)
    except NotFoundError:
        raw = []
    week = await asyncio.to_thread(parse, number, raw)
    kept.weeks[(season, number)] = (now, week)
    return week


async def _season(app: FastAPI, season: int, now: datetime) -> list[Week]:
    async with _kept(app).lock:
        return [await _week(app, season, number, now) for number in WEEKS]


def _sat_out(app: FastAPI, weeks: list[Week]) -> list[PreseasonSatOut]:
    """The first two at a spot with no snap in a week their club played."""
    starters = []
    for player_id, player in listed_players(app).items():
        position = None if player.position is None else str(player.position)
        depth = listed_depth(app, player_id)
        if position in SKILL and player.team and depth is not None and depth[1] <= _STARTERS:
            starters.append((player_id, player.name, position, player.team))
    found = []
    for week in weeks:
        played = {line.player_id for line in week.lines}
        found += [
            PreseasonSatOut(week=week.week, player_id=pid, name=name, position=position, team=team)
            for pid, name, position, team in starters
            if team in week.clubs and pid not in played
        ]
    return found


def _out(line: Line) -> PreseasonLineOut:
    return PreseasonLineOut.model_validate(line, from_attributes=True)


async def _calendar(app: FastAPI) -> tuple[int, bool]:
    """The league's season, and whether its regular season is still to come."""
    async with asyncio.timeout(_READ_SECONDS):
        state: Mapping[str, object] = obj(await app.state.sleeper_client.get_raw_nfl_state())
    season = int(str(state.get("league_season") or state.get("season")))
    return season, state.get("season_type") in ("pre", "off")


async def _answer(app: FastAPI, asked: int | None, now: datetime) -> PreseasonOut:
    league, ahead = await _calendar(app)
    season = asked or league
    weeks = await _season(app, season, now)
    if asked is None and not any(week.lines for week in weeks):
        season -= 1  # before the first game, last summer's stand
        weeks = await _season(app, season, now)
    current = season == league and ahead
    return PreseasonOut(
        season=season,
        current=current,
        lines=[_out(line) for week in weeks for line in week.lines],
        sat_out=_sat_out(app, weeks) if current else [],
    )


class PreseasonBrief(DomainModel):
    """One player's preseason so far, for his player view."""

    games: int
    """His club's games, sat out or not."""
    started: int
    snaps: int | None
    """``None``: a game of his has no snap count."""
    targets: int
    carries: int


def _brief_of(weeks: list[Week], player_id: str) -> PreseasonBrief | None:
    lines = [line for week in weeks for line in week.lines if line.player_id == player_id]
    if not lines:
        return None
    club = lines[-1].team
    played = {line.week for line in lines} | {week.week for week in weeks if club in week.clubs}
    snaps = [line.snaps for line in lines]
    return PreseasonBrief(
        games=len(played),
        started=sum(line.started for line in lines),
        snaps=None if None in snaps else sum(n for n in snaps if n is not None),
        targets=sum(line.targets for line in lines),
        carries=sum(line.carries for line in lines),
    )


async def preseason_brief(app: FastAPI, player_id: str) -> PreseasonBrief | None:
    """From the summer's first game until week 1; ``None`` otherwise, and on any failed
    read: the player view is shown without it."""
    try:
        season, ahead = await _calendar(app)
        if not ahead:
            return None
        return _brief_of(await _season(app, season, datetime.now(UTC)), player_id)
    except (AdapterError, TimeoutError, ValueError) as error:
        _LOG.warning("preseason line: %s", type(error).__name__)
        return None


@router.get("/preseason", response_model=PreseasonOut)
@not_counted(NFL_NUMBERS)
async def preseason_route(
    request: Request,
    season: int | None = Query(None, ge=2020, le=2100),
) -> PreseasonOut:
    try:
        return await _answer(request.app, season, datetime.now(UTC))
    except (AdapterError, TimeoutError, ValueError) as error:
        _LOG.warning("preseason: %s", type(error).__name__)
        raise HTTPException(503, "Couldn't read the preseason games. Try again.") from None
