"""``GET /api/v1/nfl/teams/{team}``: one club's depth chart with who is hurt, its defense,
and the games ahead. Everything is read from what the server already holds (Sleeper's
player list and the schedule); it makes no read of its own for a player.

The off-season's comings and goings (#2716) come from the season file the stand-in
forecast keeps and the draft class; ``GET /api/v1/nfl/open-work`` has them for all clubs."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path as FilePath
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request

from ontheclock import nfl_team, off_season
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api.club_changes import SeasonTotals, season_totals
from ontheclock.api.espn_numbers import held_number
from ontheclock.api.listed import listed_players
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.touchdowns import gsis_ids
from ontheclock.api.waivers import Lines
from ontheclock.domain.models import DomainModel
from ontheclock.domain.nfl import NFL_TEAMS, listed_match, normalize_team
from ontheclock.draft_class import POSITIONS
from ontheclock.nflverse.cache import Cache, NflverseError
from ontheclock.rookies.draft_picks import club_code
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.usage.features import ABOUT, TABLE, not_counted
from ontheclock.waivers.matchup import REGULAR_WEEKS, GameLines
from ontheclock.waivers.player_games import opponent_of

_LOG = logging.getLogger(__name__)

GAMES_AHEAD = 4
SEASON_OVER_FROM = (1, 11)
SEASON_STARTS = (9, 9)
"""Month and day: between them no NFL season is being played."""

router = APIRouter(
    prefix="/api/v1",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class SpotOut(DomainModel):
    player_id: str
    name: str
    place: int
    injury: str | None
    body_part: str | None
    next_up: bool
    """The first healthy man behind a starter who is out."""
    espn_id: int | None
    yahoo_id: int | None


class GroupOut(DomainModel):
    position: Literal["QB", "RB", "WR", "TE", "K"]
    players: list[SpotOut]


class ComingGameOut(DomainModel):
    week: int
    opponent: str
    home: bool
    kickoff: datetime


class MoverOut(DomainModel):
    player_id: str
    name: str
    position: str
    other: str | None
    """For a player who left, where to (``None``: not signed); for a new one, where from."""
    target_share: float
    """Of the targets of the club he had them at, last season, 0 to 1."""
    carry_share: float


class RookieOut(DomainModel):
    name: str
    position: str
    round: int
    pick: int
    player_id: str | None
    """``None``: not on Sleeper's list yet."""


class OffSeasonOut(DomainModel):
    season: int
    """The season the shares are from."""
    in_season: bool
    """A season is being played: the page folds the block to one line."""
    gone: list[MoverOut]
    new: list[MoverOut]
    rookies: list[RookieOut]
    targets_free: float
    """Share of the club's targets last season that left with those in ``gone``, 0 to 1."""
    carries_free: float


class OpenClubOut(DomainModel):
    team: str
    targets_free: float
    carries_free: float
    gone: MoverOut | None
    """The departure with the most of the work."""
    new: MoverOut | None


class OpenWorkOut(DomainModel):
    season: int | None
    """``None`` while last season's numbers aren't held; then there are no clubs."""
    in_season: bool
    clubs: list[OpenClubOut]


class NflTeamOut(DomainModel):
    team: str
    """The club's code, as the site writes it (``LAR`` for the Rams)."""
    positions: list[GroupOut]
    """Empty until the player list has been read since the last start."""
    defense_id: str | None
    games: list[ComingGameOut]
    """The next games, at most four; empty out of season or without the schedule."""
    bye: int | None
    read_at: datetime | None
    """When the player list was read; ``None`` while it hasn't been."""
    off_season: OffSeasonOut | None = None
    """``None`` while last season's numbers or the player list aren't held."""


@dataclass(frozen=True)
class _Numbers:
    key: tuple[int, str, str]
    year: SeasonTotals
    had: Mapping[str, Mapping[str, list[float]]]


def playing(today: date) -> bool:
    return not SEASON_OVER_FROM <= (today.month, today.day) < SEASON_STARTS


def _load(root: FilePath, season: int, held: _Numbers | None) -> _Numbers | None:
    cache = Cache(root)
    ids, entry = cache.entry("player_ids"), cache.entry("player_stats", season)
    if ids is None or entry is None:
        return None
    key = (season, entry.sha256, ids.sha256)
    if held is not None and held.key == key:
        return held
    year = season_totals(cache, season, gsis_ids(cache))
    return _Numbers(key, year, off_season.by_player(year.used))


async def season_numbers(request: Request, today: date) -> _Numbers | None:
    """Last season's targets and carries, read once for each file."""
    root: FilePath | None = request.app.state.settings.own_week_dir
    if root is None:
        return None
    held: _Numbers | None = getattr(request.app.state, "open_work_numbers", None)
    try:
        held = await asyncio.to_thread(_load, root, today.year - 1, held)
    except (NflverseError, OSError, KeyError) as error:
        _LOG.warning("off-season: the season file can't be read: %s", type(error).__name__)
        return None
    request.app.state.open_work_numbers = held
    return held


def _mover(mover: off_season.Mover) -> MoverOut:
    return MoverOut.model_validate(asdict(mover))


def _rookies(request: Request, team: str, year: int) -> list[RookieOut]:
    """This year's picks at the positions that score, in the order picked."""
    keeper = getattr(request.app.state, "draft_class", None)
    classes = None if keeper is None else keeper.classes
    if classes is None:
        return []
    match = listed_match(listed_players(request.app))
    return [
        RookieOut(
            name=p.name,
            position=p.position,
            round=p.round,
            pick=p.pick,
            player_id=match(p.name, team, p.position),
        )
        for p in (row.player for row in classes.year(year))
        if p.position in POSITIONS
        and p.round is not None
        and p.pick is not None
        and club_code(p.club) == team
    ]


async def _off_season(request: Request, team: str, today: date) -> OffSeasonOut | None:
    players = listed_players(request.app)
    numbers = await season_numbers(request, today) if players else None
    if numbers is None:
        return None
    found = off_season.off_season(team, numbers.had, numbers.year.clubs, players)
    return OffSeasonOut(
        season=numbers.key[0],
        in_season=playing(today),
        gone=[_mover(m) for m in found.gone],
        new=[_mover(m) for m in found.new],
        rookies=_rookies(request, team, today.year),
        targets_free=found.targets_free,
        carries_free=found.carries_free,
    )


@router.get("/nfl/open-work", response_model=OpenWorkOut)
@not_counted(TABLE)
async def get_open_work(request: Request) -> OpenWorkOut:
    today = datetime.now(UTC).date()
    players = listed_players(request.app)
    numbers = await season_numbers(request, today) if players else None
    clubs: list[OpenClubOut] = []
    if numbers is not None:
        clubs = [_open_club(team, numbers, players) for team in sorted(NFL_TEAMS)]
    return OpenWorkOut(
        season=None if numbers is None else numbers.key[0],
        in_season=playing(today),
        clubs=clubs,
    )


def _open_club(team: str, numbers: _Numbers, players: Mapping[str, SleeperPlayer]) -> OpenClubOut:
    found = off_season.off_season(team, numbers.had, numbers.year.clubs, players)
    return OpenClubOut(
        team=team,
        targets_free=found.targets_free,
        carries_free=found.carries_free,
        gone=_mover(found.gone[0]) if found.gone else None,
        new=_mover(found.new[0]) if found.new else None,
    )


@router.get("/nfl/teams/{team}", response_model=NflTeamOut)
@not_counted(ABOUT)
async def get_nfl_team(
    request: Request,
    lines: Lines,
    team: Annotated[str, Path(min_length=2, max_length=4)],
) -> NflTeamOut:
    code = normalize_team(team.upper())
    if code is None or code not in NFL_TEAMS:
        raise HTTPException(404, "There is no NFL team by that name.")
    players = listed_players(request.app)
    held: SleeperPlayerList | None = getattr(request.app.state, "sleeper_players", None)
    seen = None if held is None or not held.depth() else held.seen_at
    groups = (
        () if held is None else nfl_team.depth_of(code, players, held.depth(), held.conditions())
    )
    games, bye = await _ahead(lines, code, datetime.now(UTC))
    return NflTeamOut(
        team=code,
        positions=[
            GroupOut.model_validate(
                {"position": g.position, "players": [_spot(s) for s in g.players]}
            )
            for g in groups
        ],
        defense_id=nfl_team.defense_of(code, players),
        games=games,
        bye=bye,
        read_at=seen,
        off_season=await _off_season(request, code, datetime.now(UTC).date()),
    )


def _spot(spot: nfl_team.Spot) -> SpotOut:
    return SpotOut(
        player_id=spot.player_id,
        name=spot.name,
        place=spot.place,
        injury=spot.injury,
        body_part=spot.body_part,
        next_up=spot.next_up,
        espn_id=spot.espn_id or held_number(spot.player_id),
        yahoo_id=spot.yahoo_id,
    )


async def _ahead(
    lines: GameLines, team: str, now: datetime
) -> tuple[list[ComingGameOut], int | None]:
    """The team's next games still to start, and its bye this season."""
    slate = await lines.upcoming()
    if slate is None:
        return [], None
    byes = await lines.byes(slate.season)
    games: list[ComingGameOut] = []
    for week in range(slate.week, REGULAR_WEEKS.stop):
        if len(games) >= GAMES_AHEAD:
            break
        read = await lines.week(slate.season, week)
        if read is None:
            break  # week by week from another source would keep the page waiting
        game = read.games.get(team)
        other = opponent_of(read.games, team)
        if game is not None and other is not None and game.kickoff > now:
            games.append(
                ComingGameOut(week=week, opponent=other, home=game.home, kickoff=game.kickoff)
            )
    return games, None if byes is None else byes.get(team)
