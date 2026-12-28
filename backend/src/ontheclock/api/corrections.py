"""``GET /api/v1/corrections`` (issue #2220): what the NFL changed in a week after it was
over, from what the server kept (:mod:`ontheclock.lineups.corrections`), and what that did
to one of the caller's Sleeper matchups. Signed in, as the other routes. Shown only."""

from __future__ import annotations

import asyncio
import math
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ontheclock.adapters.errors import AdapterError, NotFoundError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.sleeper import Client
from ontheclock.domain.models import DomainModel
from ontheclock.lineups.corrections import LAST_WEEK, Corrections, points_change
from ontheclock.recommend.keeper_league import NotYourLeagueError, roster_of

router = APIRouter(
    prefix="/api/v1/corrections",
    tags=["corrections"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

Scoring = Literal["std", "half", "ppr"]
_POINTS: dict[Scoring, str] = {"std": "pts_std", "half": "pts_half_ppr", "ppr": "pts_ppr"}
Week = Annotated[int | None, Query(ge=1, le=LAST_WEEK)]


class StatChange(DomainModel):
    stat: str
    """Sleeper's name for it (``rec_yd``, ``sack``)."""
    before: float
    after: float


class CorrectedPlayer(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    stats: list[StatChange]
    before: float
    """Points in the scoring asked for."""
    after: float


class CorrectionsOut(DomainModel):
    season: int | None
    """``None``: the server has kept nothing yet."""
    weeks: list[int]
    """Weeks with a copy, newest first. A week that isn't here had none."""
    week: int | None
    """The week answered for: the one asked, else the newest."""
    copied: bool
    """``False``: no copy was taken on that week's Tuesday, so nothing can be told."""
    compared_at: str | None
    """``None``: not read again yet."""
    players: list[CorrectedPlayer]


class MatchupChange(DomainModel):
    changed: bool
    """``False``: no correction moved either side's points."""
    before: float = 0.0
    after: float = 0.0
    opponent_before: float | None = None
    """``None``: no opponent that week."""
    opponent_after: float | None = None


def _kept(request: Request, week: int | None) -> tuple[int | None, list[int], int | None, Any]:
    """The season, its weeks with a copy, the week asked for and what is held of it."""
    keeper: Corrections | None = getattr(request.app.state, "corrections", None)
    season = None if keeper is None else keeper.latest_season()
    if keeper is None or season is None:
        return None, [], week, None
    held = keeper.season(season)["weeks"]
    weeks = sorted((int(w) for w in held if w.isdecimal()), reverse=True)
    chosen = week if week is not None else next(iter(weeks), None)
    return season, weeks, chosen, held.get(str(chosen))


def _player(change: dict[str, Any], scoring: Scoring) -> CorrectedPlayer:
    before, after = change["points"][_POINTS[scoring]]
    return CorrectedPlayer(
        player_id=change["playerId"],
        name=change["name"],
        position=change["position"],
        team=change["team"],
        stats=[
            StatChange(stat=stat, before=was, after=change["after"].get(stat, 0.0))
            for stat, was in change["before"].items()
        ],
        before=before,
        after=after,
    )


@router.get("", response_model=CorrectionsOut)
def corrections(request: Request, week: Week = None, scoring: Scoring = "ppr") -> CorrectionsOut:
    season, weeks, chosen, entry = _kept(request, week)
    changes = [] if entry is None else entry["changes"]
    players = [_player(c, scoring) for c in changes]
    players.sort(key=lambda p: (-abs(p.after - p.before), p.name))
    return CorrectionsOut(
        season=season,
        weeks=weeks,
        week=chosen,
        copied=entry is not None,
        compared_at=None if entry is None else entry["comparedAt"],
        players=players,
    )


def _points(value: object) -> float:
    number = isinstance(value, int | float) and not isinstance(value, bool)
    return float(value) if number and math.isfinite(value) else 0.0  # type: ignore[arg-type]


async def _matchup(
    client: SleeperClient, league_id: str, username: str, season: int, week: int, changes: Any
) -> MatchupChange:
    league, user, rosters, raw = await asyncio.gather(
        client.get_league(league_id),
        client.get_user(username),
        client.get_league_rosters(league_id),
        client.get_raw(f"/league/{league_id}/matchups/{week}"),
    )
    if league.season != str(season):
        return MatchupChange(changed=False)
    mine_id = roster_of(rosters, user.user_id).roster_id
    entries = [e for e in raw if isinstance(e, dict)] if isinstance(raw, list) else []
    mine = next((e for e in entries if e.get("roster_id") == mine_id), None)
    if mine is None:
        return MatchupChange(changed=False)
    game = mine.get("matchup_id")
    theirs = next(
        (e for e in entries if game is not None and e is not mine and e.get("matchup_id") == game),
        None,
    )
    moved = [
        points_change(e.get("starters") or [], league.scoring_settings, changes)
        for e in (mine, theirs or {})
    ]
    if not any(moved):
        return MatchupChange(changed=False)
    after = _points(mine.get("points"))
    against = None if theirs is None else _points(theirs.get("points"))
    return MatchupChange(
        changed=True,
        before=round(after - moved[0], 2),
        after=after,
        opponent_before=None if against is None else round(against - moved[1], 2),
        opponent_after=against,
    )


@router.get("/league", response_model=MatchupChange)
async def league_change(
    request: Request,
    client: Client,
    league_id: Annotated[str, Query(pattern=r"^\d{1,25}$")],
    user: Annotated[str, Query(pattern=r"^[A-Za-z0-9_]{1,40}$")],
    week: Annotated[int, Query(ge=1, le=LAST_WEEK)],
) -> MatchupChange:
    """What the week's corrections did to this user's matchup in a Sleeper league."""
    season, _weeks, _chosen, entry = _kept(request, week)
    if season is None or entry is None or not entry["changes"]:
        return MatchupChange(changed=False)
    try:
        return await _matchup(client, league_id, user, season, week, entry["changes"])
    except (NotFoundError, NotYourLeagueError):
        raise HTTPException(404, "No team of yours in that league.") from None
    except AdapterError:
        raise HTTPException(503, "Sleeper isn't answering. Try again.") from None
