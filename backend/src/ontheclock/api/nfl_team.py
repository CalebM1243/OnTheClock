"""``GET /api/v1/nfl/teams/{team}``: one club's depth chart with who is hurt, its defense,
and the games ahead. Everything is read from what the server already holds (Sleeper's
player list and the schedule); it makes no read of its own for a player."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request

from ontheclock import nfl_team
from ontheclock.api.listed import listed_players
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import Lines
from ontheclock.domain.models import DomainModel
from ontheclock.domain.nfl import NFL_TEAMS, normalize_team
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.usage.features import ABOUT, not_counted
from ontheclock.waivers.matchup import REGULAR_WEEKS, GameLines
from ontheclock.waivers.player_games import opponent_of

GAMES_AHEAD = 4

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
    )


def _spot(spot: nfl_team.Spot) -> SpotOut:
    return SpotOut(
        player_id=spot.player_id,
        name=spot.name,
        place=spot.place,
        injury=spot.injury,
        body_part=spot.body_part,
        next_up=spot.next_up,
        espn_id=spot.espn_id,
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
