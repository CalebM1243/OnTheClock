"""``GET /api/v1/draft-class?year=``: one year's combine numbers and draft places.

Public, counted against the per-client limit, answered from what the keeper holds: nothing
is read for a visitor. The newest class also names who else is at each man's position on the club
that drafted him, by Sleeper's depth chart as held: today's chart, so no older class has it.
The names and every Sleeper id (his own, his teammates', the men built like him) go only to a
signed-in caller, as the chart does on ``/api/v1/nfl/teams``.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from typing import Final

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from ontheclock import nfl_team
from ontheclock.api import placed_by_hand
from ontheclock.api.listed import listed_players
from ontheclock.api.security import bearer, cookie_session, limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.domain.nfl import Match, listed_match, name_key
from ontheclock.draft_class import FIRST_YEAR, TESTS, DraftClasses, Prospect
from ontheclock.rookies.draft_picks import club_code
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.usage.features import ABOUT, not_counted

CACHE: Final = "public, max-age=3600"
OWN_CACHE: Final = "private, max-age=3600"
TEAMMATES: Final = 3
"""Named at most: the first on the chart."""

Charts = Callable[[str], tuple[nfl_team.Group, ...]]
"""A club's depth chart by position."""

router = APIRouter(prefix="/api/v1", tags=["draft class"])


class ClassTest(DomainModel):
    test: str
    value: float
    better_than: int | None
    """Percent of earlier players at the position this beats."""


class Alike(DomainModel):
    name: str
    year: int
    round: int | None
    pick: int | None
    club: str | None
    games: int | None
    starts: int | None
    pro_bowls: int | None
    sleeper_id: str | None = None
    """His id in Sleeper's list, when one man there has his name, drafting club and position."""


class ClassPlayer(DomainModel):
    name: str
    position: str
    college: str
    height: int | None
    weight: int | None
    round: int | None
    pick: int | None
    club: str | None
    tests: tuple[ClassTest, ...]
    alike: tuple[Alike, ...]
    sleeper_id: str | None = None
    """His id in Sleeper's list, for his player view; only for the newest class's picks."""
    teammates: tuple[str, ...] = ()
    """Others at his position on the club that drafted him, today, in depth chart order;
    only for the newest class."""
    teammate_ids: tuple[str, ...] = ()
    """Sleeper's id for each of ``teammates``, in the same order."""


class DraftClass(DomainModel):
    year: int | None
    """``None`` until the files have been read."""
    years: tuple[int, ...]
    players: tuple[ClassPlayer, ...]


def _alike(p: Prospect, match: Match | None) -> Alike:
    return Alike(
        sleeper_id=None if match is None else _listed_id(p, match),
        name=p.name,
        year=p.year,
        round=p.round,
        pick=p.pick,
        club=p.club,
        games=p.games,
        starts=p.starts,
        pro_bowls=p.pro_bowls,
    )


def teammates(player: Prospect, charts: Charts) -> tuple[nfl_team.Spot, ...]:
    """Who else is at his position on his drafting club."""
    club = club_code(player.club)
    if club is None or player.pick is None:
        return ()
    own = name_key(player.name)
    return tuple(
        spot
        for group in charts(club)
        if group.position == player.position
        for spot in group.players
        if name_key(spot.name) != own
    )[:TEAMMATES]


def _listed_id(player: Prospect, match: Match) -> str | None:
    if player.pick is None:
        return None
    return match(player.name, club_code(player.club), player.position)


def shown(
    classes: DraftClasses | None,
    year: int | None,
    charts: Charts | None = None,
    match: Match | None = None,
) -> DraftClass:
    """One year's class: the newest when none is asked for, or a year never held."""
    if classes is None or not classes.years:
        return DraftClass(year=None, years=(), players=())
    chosen = year if year in classes.years else classes.years[0]
    built_like = match  # an earlier man is found by where he was drafted, in any class
    if chosen != classes.years[0]:  # today's chart and list say nothing about older ones
        charts, match = None, None
    spots = {
        row.player: () if charts is None else teammates(row.player, charts)
        for row in classes.year(chosen)
    }
    players = tuple(
        ClassPlayer(
            name=row.player.name,
            position=row.player.position,
            college=row.player.college,
            height=row.player.height,
            weight=row.player.weight,
            round=row.player.round,
            pick=row.player.pick,
            club=row.player.club,
            tests=tuple(
                ClassTest(
                    test=test,
                    value=getattr(row.player, test),
                    better_than=row.percents.get(test),
                )
                for test in TESTS
                if getattr(row.player, test) is not None
            ),
            alike=tuple(_alike(p, built_like) for p in row.alike),
            sleeper_id=None if match is None else _listed_id(row.player, match),
            teammates=tuple(spot.name for spot in spots[row.player]),
            teammate_ids=tuple(spot.player_id for spot in spots[row.player]),
        )
        for row in classes.year(chosen)
    )
    return DraftClass(year=chosen, years=classes.years, players=players)


def _charts(request: Request) -> Charts | None:
    """The depth charts as held now; nothing is read for them."""
    held: SleeperPlayerList | None = getattr(request.app.state, "sleeper_players", None)
    if held is None:
        return None
    players, depth, conditions = listed_players(request.app), held.depth(), held.conditions()
    return cache(lambda club: nfl_team.depth_of(club, players, depth, conditions))


def _signed_in(request: Request) -> bool:
    # The gate counts a missing key as a wrong one: a visitor with none isn't asked for it.
    if not bearer(request) and not cookie_session(request):
        return False
    try:
        require_token(request)
    except HTTPException:
        return False
    return True


@router.get("/draft-class", response_model=DraftClass, dependencies=[Depends(limit_client)])
@not_counted(ABOUT)
async def draft_class(
    request: Request,
    response: Response,
    year: int | None = Query(default=None, ge=FIRST_YEAR, le=2100),
) -> DraftClass:
    signed_in = _signed_in(request)
    charts = _charts(request) if signed_in else None
    match = listed_match(listed_players(request.app)) if signed_in else None
    found = shown(request.app.state.draft_class.classes, year, charts, match)
    kept = OWN_CACHE if signed_in else CACHE
    response.headers["Cache-Control"] = kept if found.players else "no-store"
    response.headers["Vary"] = "Authorization, Cookie"
    return found


INCLUDE = placed_by_hand
