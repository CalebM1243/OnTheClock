"""``GET /api/v1/injuries`` (issue #2197): the week's injury reports by game, with what each
player did at practice day by day. From the days :mod:`ontheclock.waivers.practice_days`
keeps of nflverse's file (CC BY 4.0). Signed in, the same for everyone; no league in it.
It describes and advises nothing."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import get_game_lines, get_waivers
from ontheclock.domain.models import DomainModel
from ontheclock.domain.nfl import Match, listed_match, name_key, team_code
from ontheclock.usage.features import NFL_NUMBERS, not_counted
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.practice_days import (
    EASTERN,
    Kept,
    Mark,
    Player,
    Week,
    practice_dates,
    practice_mark,
)
from ontheclock.waivers.service import WaiverService

_log = logging.getLogger(__name__)

KEEP_SECONDS = 60.0
_ORDER = {"QB": 0, "RB": 1, "FB": 2, "WR": 3, "TE": 4, "K": 5}

router = APIRouter(
    prefix="/api/v1",
    tags=["players"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class InjuredPlayer(DomainModel):
    player_id: str
    """nflverse's number, which tells two of one name apart."""
    sleeper_id: str | None = None
    """His id in Sleeper's list, when exactly one there has this name, club and position."""
    name: str
    team: str
    position: str
    injury: str
    """The body part, or why he is listed; empty when the report gives none."""
    practice: list[Mark]
    """One for each of the game's ``days``."""
    status: str
    """The game status the club gave ("Questionable"); empty until it does."""
    tag: str | None
    """Sleeper's tag, only when it says something else and its news is newer."""
    tag_at: datetime | None


class InjuryGame(DomainModel):
    away: str
    home: str
    kickoff: datetime
    days: list[date]
    players: list[InjuredPlayer]


class Injuries(DomainModel):
    season: int | None
    week: int | None
    """``None``: the schedule has no week to show."""
    published: datetime | None
    """When the newest version of the report read for this week was published."""
    games: list[InjuryGame]


def _latest(player: Player) -> tuple[str, str]:
    """His newest body part and game status."""
    last = player.reports[-1] if player.reports else None
    return ("", "") if last is None else (last.injury, last.status)


Tags = Mapping[tuple[str, str], tuple[str, datetime]]


def _no_match(*_: object) -> None:
    return None


async def _sleeper(service: WaiverService, season: int, week: int) -> tuple[Tags, Match]:
    """Sleeper's injury tags by name and club, with when its news last changed, and its
    id for a player; neither when its list can't be read."""
    try:
        players: dict[str, LivePlayer] = await service.directory(str(season), week)
    except (AdapterError, ValueError) as exc:
        _log.warning("Sleeper's injury tags can't be read (%s)", type(exc).__name__)
        return {}, _no_match
    found = {}
    for player_id, player in players.items():
        team = team_code(player.team)
        if player.injury and team and (at := service.news_at(player_id)) is not None:
            found[(name_key(player.name), team)] = (player.injury, at)
    return found, listed_match(players)


def _row(
    player_id: str,
    player: Player,
    week: Week,
    days: tuple[date, ...],
    today: date,
    tags: Tags,
    match: Match,
) -> InjuredPlayer:
    team = team_code(player.team) or player.team
    injury, status = _latest(player)
    tag = tags.get((name_key(player.name), team))
    newer = (
        tag is not None
        and tag[0].casefold() != status.casefold()
        and tag[1] > datetime.fromisoformat(week.published[-1])
    )
    return InjuredPlayer(
        player_id=player_id,
        sleeper_id=match(player.name, team, player.position),
        name=player.name,
        team=team,
        position=player.position,
        injury=injury,
        practice=[practice_mark(week, player, day, today) for day in days],
        status=status,
        tag=tag[0] if tag is not None and newer else None,
        tag_at=tag[1] if tag is not None and newer else None,
    )


def games_of(
    pairs: list[tuple[str, str, datetime]],
    week: Week,
    today: date,
    tags: Tags,
    match: Match = _no_match,
) -> list[InjuryGame]:
    """The week's games in order of kickoff, each with its two clubs' listed players."""
    clubs: dict[str, list[tuple[str, Player]]] = {}
    for player_id, player in week.players.items():
        clubs.setdefault(team_code(player.team) or player.team, []).append((player_id, player))
    games = []
    for away, home, kickoff in sorted(pairs, key=lambda p: (p[2], p[1])):
        days = practice_dates(kickoff)
        listed = [
            _row(player_id, player, week, days, today, tags, match)
            for club in (away, home)
            for player_id, player in sorted(
                clubs.get(club, []), key=lambda p: (_ORDER.get(p[1].position, 9), p[1].name)
            )
        ]
        games.append(
            InjuryGame(away=away, home=home, kickoff=kickoff, days=list(days), players=listed)
        )
    return games


async def _build(request: Request, service: WaiverService) -> Injuries:
    lines = get_game_lines(request)
    slate = await lines.upcoming()
    if slate is None:
        return Injuries(season=None, week=None, published=None, games=[])
    pairs = await lines.pairs(slate.season, slate.week)
    kept: Kept = request.app.state.practice_days.kept
    week = kept.seasons.get(slate.season, {}).get(slate.week, Week())
    tags, match = (
        await _sleeper(service, slate.season, slate.week) if week.published else ({}, _no_match)
    )
    today = datetime.now(UTC).astimezone(EASTERN).date()
    return Injuries(
        season=slate.season,
        week=slate.week,
        published=datetime.fromisoformat(week.published[-1]) if week.published else None,
        games=games_of(pairs, week, today, tags, match),
    )


@router.get("/injuries", response_model=Injuries)
@not_counted(NFL_NUMBERS)
async def injuries(
    request: Request, service: Annotated[WaiverService, Depends(get_waivers)]
) -> Injuries:
    """The week's injury report by game."""
    state = request.app.state
    lock: asyncio.Lock | None = getattr(state, "injuries_lock", None)
    if lock is None:
        lock = state.injuries_lock = asyncio.Lock()
    async with lock:
        held: tuple[float, Injuries] | None = getattr(state, "injuries_kept", None)
        if held is not None and time.monotonic() < held[0]:
            return held[1]
        answer = await _build(request, service)
        state.injuries_kept = (time.monotonic() + KEEP_SECONDS, answer)
        return answer
