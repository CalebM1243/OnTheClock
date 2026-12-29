"""An ESPN league whose season is over, to look back at (issue #2497): each team's last
roster, everyone's place on it and the season's points in the league's scoring.

The rosters are the last waivers read's, which is kept a week after the last visit. After
that they are the last week of the season's history, kept 180 days. The points are the
season's games in Sleeper's stats, as for a Sleeper league: nothing here is advice."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass

from fastapi import HTTPException, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.espn.mapping import POSITIONS, defense_team, nfl_team
from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.api.waivers import (
    _caller_key,
    finished_season,
    get_espn_news,
    get_espn_store_of,
    look_back,
    season_to_date,
)
from ontheclock.domain.enums import Position
from ontheclock.league_copies import Kind, restore_kinds
from ontheclock.trades.league import TradeTeam
from ontheclock.trades.sleeper import Finished
from ontheclock.trades.store import get_trade_store_of
from ontheclock.waivers.espn import EspnWaiverSnapshot, season_ended
from ontheclock.waivers.espn_news import sleeper_id
from ontheclock.waivers.season_end import season_over_text
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.stats import SeasonStats

log = logging.getLogger(__name__)

NO_PLAYERS = "Open your league on ESPN once with the extension to see its players."


@dataclass(frozen=True)
class EspnFinished:
    finished: Finished
    """The teams as they ended, players by ESPN id."""
    players: Mapping[str, SleeperPlayer]
    """By ESPN id, everyone the read knows: name, position and club."""
    keys: Mapping[str, str]
    """By ESPN id, the id Sleeper knows him by; no entry: no sure match."""
    matched: bool
    """False: Sleeper's players can't be read, so nobody could be matched."""
    stats: SeasonStats | None
    """The season's games in this league's scoring; ``None``: they can't be had."""
    season: int


@dataclass(frozen=True)
class _Kept:
    season: int
    final_week: int
    teams: tuple[TradeTeam, ...]
    players: Mapping[str, SleeperPlayer]
    keys: Mapping[str, str]
    matched: bool


async def espn_finished(
    request: Request, league_id: str, service: WaiverService
) -> EspnFinished | None:
    """``None``: the season isn't over, or nothing says it is. 409 with what to do when it
    is over and no rosters are kept."""
    await restore_kinds(request, league_id, Kind.HISTORY, Kind.RULES)
    index = await _index(request)
    read = get_espn_store_of(request.app).get(_caller_key(request), league_id)
    snapshot = None if read is None else read.snapshot
    if snapshot is None:
        kept = _from_history(request, league_id, index)
    else:
        kept = await _from_read(request, league_id, snapshot, index)
    if kept is None:
        return None
    return EspnFinished(
        Finished(season_over_text(kept.final_week), kept.final_week, {}, kept.teams),
        kept.players,
        kept.keys,
        kept.matched,
        await _season_stats(request, league_id, service, kept.season),
        kept.season,
    )


async def _index(request: Request) -> SleeperIndex | None:
    advice = getattr(request.app.state, "advice", None)
    if advice is None:
        return None
    try:
        index: SleeperIndex = await advice.players.index()
        return index
    except (AdapterError, ValueError) as exc:
        log.warning("an ESPN league's players could not be matched (%s)", type(exc).__name__)
        return None


async def _from_read(
    request: Request, league_id: str, snapshot: EspnWaiverSnapshot, index: SleeperIndex | None
) -> _Kept | None:
    final = snapshot.final_scoring_period
    if final is None:
        return None
    news = get_espn_news(request.app)
    week = None if news is None else await news.week_now(snapshot.season)
    # The teams' names and records are the trade analyzer's copy of the same read: the
    # waivers copy keeps neither.
    league = get_trade_store_of(request.app).get(_caller_key(request), league_id)
    if not season_ended(snapshot, week) or league is None:
        return None
    if not any(t.players for t in league.teams):
        return None
    teams = league.teams
    players, keys = {}, {}
    for p in snapshot.players:
        espn_id = str(p.id)
        position = POSITIONS.get(p.default_position_id)
        players[espn_id] = SleeperPlayer(espn_id, p.full_name, position, nfl_team(p.pro_team_id))
        if index is not None and (key := defense_team(p.id) or sleeper_id(p, index)):
            keys[espn_id] = key
    return _Kept(snapshot.season, final, teams, players, keys, index is not None)


def _from_history(request: Request, league_id: str, index: SleeperIndex | None) -> _Kept | None:
    """The last week of the finished season's history."""
    # Imported here: the history's routes load the trade pages' through the odds pages'.
    from ontheclock.api.powerrank import get_store_of
    from ontheclock.api.transactions import get_card_store_of

    caller = _caller_key(request)
    ended = finished_season(request.app, caller, league_id)
    if ended is None:
        return None
    season, final = ended
    graded = get_card_store_of(request.app).get(caller, league_id)
    data = None if graded is None or graded.season != season else graded.season_data
    if graded is None or data is None or graded.card.injuries is None or not data.rosters:
        raise HTTPException(status_code=409, detail=NO_PLAYERS)
    power = get_store_of(request.app).get(caller, league_id)
    mine = None if power is None else power.team
    luck = graded.card.luck
    records = {} if luck is None else {t.team: t for t in luck.teams}
    teams = []
    for team, roster in sorted(data.rosters[max(data.rosters)].items()):
        record = records.get(team)
        wins, losses, ties = (
            (0, 0, 0) if record is None else (record.wins, record.losses, record.ties)
        )
        teams.append(
            TradeTeam(
                team_id=str(team),
                label=graded.card.team_names.get(team) or f"Team {team}",
                players=tuple(sorted(roster)),
                wins=wins + 0.5 * ties,
                losses=losses + 0.5 * ties,
                ties=ties,
                mine=team == mine,
            )
        )
    players, keys = {}, {}
    for espn_id, name in graded.card.injuries.names.items():
        position = data.positions.get(espn_id)
        key, club = _matched(int(espn_id), name, position, index)
        players[espn_id] = SleeperPlayer(espn_id, name, position, club)
        if key is not None:
            keys[espn_id] = key
    return _Kept(season, final, tuple(teams), players, keys, index is not None)


def _matched(
    espn_id: int, name: str, position: Position | None, index: SleeperIndex | None
) -> tuple[str | None, str | None]:
    """``(Sleeper's id, club today)`` of a player the history names."""
    if (club := defense_team(espn_id)) is not None:
        return club, club
    if index is None:
        return None, None
    found = index.by_espn_id(espn_id)
    if found is None and position is not None:
        found = index.by_name(name, position, None)
    return (None, None) if found is None else (found.player_id, found.team)


async def _season_stats(
    request: Request, league_id: str, service: WaiverService, season: int
) -> SeasonStats | None:
    back = look_back(request, league_id)
    if back is None or back.season != season:
        return None
    try:
        _, stats = await season_to_date(service, back.season, back.scoring)
    except (AdapterError, ValueError) as exc:
        log.warning("an ESPN league's games could not be read (%s)", type(exc).__name__)
        return None
    return stats
