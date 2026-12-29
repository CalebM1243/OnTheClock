"""Who is hurt in one league (issue #2078), read from what the Waivers page holds
(:mod:`ontheclock.waivers.hurt`).

* ``GET /api/v1/sleeper/leagues/{league_id}/hurt?user=``
* ``GET /api/v1/espn/leagues/{league_id}/hurt``"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from ontheclock.adapters.errors import AdapterError
from ontheclock.api.lineup import OMITTED
from ontheclock.api.listed import read_players
from ontheclock.api.practice_line import PracticeLine, has_days, practice_line
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import (
    SleeperLeagueId,
    SleeperUser,
    _espn_kept,
    _sleeper,
    get_swap_reads,
    sleeper_key,
)
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import (
    EspnLeagueId,
    Lines,
    _caller_key,
    _read_news,
    _settled,
    get_waivers,
    league_place,
)
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.defenders import Defender
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.espn_news import sleeper_id
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.hurt import Facts, Group, Opponent, Who, hurt
from ontheclock.waivers.matchup import Game, GameLines
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.swap import Context
from ontheclock.waivers.swap_espn import kept_context, team_names
from ontheclock.waivers.swap_sleeper import SwapReads

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class HandcuffOut(DomainModel):
    name: str
    status: Who
    owner: str | None


class HurtPlayerOut(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    injury: str
    """The league's site's word (``Questionable``, ``Out``, ``IR``, ``Sus`` ...)."""
    body_part: str | None
    group: Group
    owner: str | None
    """The team that has him, in ``opponent`` and ``others``."""
    starter: bool
    """In one of the person's starting spots."""
    kickoff: datetime | None
    """This week's game; ``None``: no game, or the schedule can't be read."""
    played: bool
    """His game is over: the status is about next week, or old."""
    bye: bool
    handcuff: HandcuffOut | None
    """A starting running back's backup and who has him."""
    practice: PracticeLine | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """His days of practice before this week's game; left out when there are none."""


class HurtOut(DomainModel):
    week: int
    read_at: datetime | None
    """When the statuses and numbers were read (Sleeper projections; an ESPN read)."""
    espn_read_at: datetime | None
    """ESPN leagues: when the extension read the league."""
    opponent: str | None
    """The team played this week; ``None``: no opponent, or it can't be read."""
    players: list[HurtPlayerOut]


async def _games(lines: GameLines, season: int | None, week: int) -> Mapping[str, Game]:
    found = None if season is None else await lines.week(season, week)
    return {} if found is None else found.games


def _facts(
    request: Request,
    context: Context,
    lines: GameLines,
    games: Mapping[str, Game],
    opponent: Opponent | None,
    starters: frozenset[str],
    defenders: Mapping[str, Defender],
    body_parts: Mapping[str, str],
) -> Facts:
    keeper = getattr(request.app.state, "handcuffs", None)
    listing = None if keeper is None else keeper.listing
    return Facts(
        context=context,
        now=lines.now(),
        games=games,
        opponent=opponent,
        starters=starters,
        defenders=defenders,
        body_parts=body_parts,
        handcuffs=() if listing is None else listing.teams,
    )


async def _with_practice(
    request: Request,
    facts: Facts,
    season: int | None,
    found: list[HurtPlayerOut],
    keys: Mapping[str, str],
) -> list[HurtPlayerOut]:
    """``found`` with each player's practice days. ``keys``: Sleeper's id for each player
    id that isn't one. An extra: without Sleeper's list there are none."""
    week = facts.context.view.week
    if not (found and has_days(request.app, season, week)):
        return found
    try:
        listed = await read_players(request.app)
    except (AdapterError, ValueError) as exc:
        _log.warning("Sleeper's player list could not be read (%s)", type(exc).__name__)
        return found
    return [
        entry.model_copy(
            update={
                "practice": practice_line(
                    request.app,
                    listed.get(keys.get(entry.player_id, entry.player_id)),
                    season,
                    week,
                    entry.kickoff,
                    entry.injury,
                    facts.now,
                )
            }
        )
        for entry in found
    ]


async def _answer(
    request: Request,
    facts: Facts,
    read_at: datetime | None,
    espn_read_at: datetime | None,
    season: int | None,
    keys: Mapping[str, str] | None = None,
) -> HurtOut:
    found = await turns_of(request.app).run(_caller_key(request), hurt, facts)
    return HurtOut(
        week=facts.context.view.week,
        read_at=read_at,
        espn_read_at=espn_read_at,
        opponent=None if facts.opponent is None else facts.opponent.name,
        players=await _with_practice(
            request,
            facts,
            season,
            [HurtPlayerOut.model_validate(entry, from_attributes=True) for entry in found],
            keys or {},
        ),
    )


# ------------------------------------------------------------------------------ Sleeper


def _ids(entry: Mapping[str, Any], key: str) -> frozenset[str]:
    listed = entry.get(key)
    return frozenset(str(p) for p in listed) if isinstance(listed, list) else frozenset()


def sleeper_sides(context: Context, matchups: object) -> tuple[frozenset[str], Opponent | None]:
    """The person's starters and this week's opponent, from the week's matchups. Their own
    entry is the one that holds most of their players."""
    entries = [e for e in matchups if isinstance(e, dict)] if isinstance(matchups, list) else []
    own = max(entries, key=lambda e: len(_ids(e, "players") & context.mine), default=None)
    if own is None or not _ids(own, "players") & context.mine:
        return frozenset(), None
    starters = _ids(own, "starters")
    pair = own.get("matchup_id")
    others = [e for e in entries if e is not own and e.get("matchup_id") == pair]
    if pair is None or len(others) != 1:
        return starters, None
    players = _ids(others[0], "players")
    name = next((context.owners[p] for p in sorted(players) if p in context.owners), None)
    return starters, Opponent(name, players)


async def _sleeper_week(service: WaiverService, league_id: str, week: int) -> object:
    try:
        return await service.client.get_raw(f"/league/{league_id}/matchups/{week}")
    except (AdapterError, ValueError) as exc:
        _log.warning("a league's matchups could not be read (%s)", type(exc).__name__)
        return None


async def _sleeper_defenders(service: WaiverService, context: Context) -> Mapping[str, Defender]:
    """Only for a league that rosters players the projections don't list."""
    missing = (context.mine | context.owners.keys()) - context.players.keys()
    if not missing or context.season is None:
        return {}
    return await service.defenders(str(context.season), context.view.week)


@router.get(
    "/sleeper/leagues/{league_id}/hurt",
    response_model=HurtOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_hurt(
    request: Request,
    league_id: SleeperLeagueId,
    user: SleeperUser,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    reads: Annotated[SwapReads, Depends(get_swap_reads)],
) -> HurtOut:
    """Who is hurt in this Sleeper league, the person's own players first."""
    context = await _sleeper(request, league_id, user, service, lines, reads)
    week = context.view.week
    starters, opponent = sleeper_sides(context, await _sleeper_week(service, league_id, week))
    facts = _facts(
        request,
        context,
        lines,
        await _games(lines, context.season, week),
        opponent,
        starters,
        await _sleeper_defenders(service, context),
        {},
    )
    return await _answer(request, facts, context.read_at, None, context.season)


# --------------------------------------------------------------------------------- ESPN


def espn_sides(
    snapshot: EspnWaiverSnapshot, names: Mapping[int, str]
) -> tuple[frozenset[str], Opponent | None]:
    teams = {t.id: t for t in snapshot.teams}
    mine = None if snapshot.team_id is None else teams.get(snapshot.team_id)
    starters = frozenset(str(p) for p in (mine.starters or ())) if mine else frozenset()
    number = snapshot.opponent_team_id
    other = None if number is None or number == snapshot.team_id else teams.get(number)
    if other is None:
        return starters, None
    return starters, Opponent(names.get(other.id), frozenset(str(p) for p in other.players))


async def _espn_keys(request: Request, snapshot: EspnWaiverSnapshot) -> dict[str, str]:
    """Sleeper's id for each ESPN player, ``""`` without a sure one: ESPN's own number
    must never be looked up as Sleeper's."""
    keys = {str(player.id): "" for player in snapshot.players}
    try:
        for player in snapshot.players:
            if key := await sleeper_key(request, player):
                keys[str(player.id)] = key
    except (AdapterError, ValueError) as exc:
        _log.warning("ESPN players could not be matched (%s)", type(exc).__name__)
    return keys


async def _espn_body_parts(request: Request, kept: Kept) -> dict[str, str]:
    """By ESPN id, what Sleeper says each listed player hurt; empty without the news."""
    news = await _read_news(request.app, kept.season, kept.period)
    snapshot = kept.snapshot
    if news is None or news.players is None or snapshot is None:
        return {}
    found = {}
    for player in snapshot.players:
        key = sleeper_id(player, news.players)
        row = None if key is None else news.rows.get(key)
        if row is not None and row.player is not None and row.player.injury_body_part:
            found[str(player.id)] = row.player.injury_body_part[:40]
    return found


@router.get(
    "/espn/leagues/{league_id}/hurt",
    response_model=HurtOut,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.WAIVERS)
async def espn_hurt(request: Request, league_id: EspnLeagueId, lines: Lines) -> HurtOut:
    """As :func:`sleeper_hurt`, for a league the extension read on ESPN. Statuses are the
    ones the Lineup tab shows: ESPN's, or Sleeper's where its news is newer."""
    kept, snapshot = await _espn_kept(request, league_id)
    games = await lines.week(kept.season, kept.period)
    byes = await lines.byes(kept.season)
    settled = await _settled(snapshot, lines)
    context = await turns_of(request.app).run(
        _caller_key(request), kept_context, kept, games, lines.now(), byes, settled
    )
    body_parts = await _espn_body_parts(request, kept)
    starters, opponent = espn_sides(snapshot, team_names(kept))
    facts = _facts(
        request,
        context,
        lines,
        {} if games is None else games.games,
        opponent,
        starters,
        {},
        body_parts,
    )
    keys = await _espn_keys(request, snapshot)
    return await _answer(request, facts, context.read_at, kept.read_at, kept.season, keys)
