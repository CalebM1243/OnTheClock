"""``GET /api/v1/board/since`` (issue #2708): what changed for the players on the caller's
own list since they last looked: a new club, a new injury word, a new place on the depth
chart. The changes are those the daily keeps wrote (:mod:`ontheclock.club_changes`,
:mod:`ontheclock.injury_changes`, :mod:`ontheclock.depth_changes`); no average pick, rank
or forecast. Off while the NFL's regular season runs: the League pages do this work then.

``POST /api/v1/board/since/got-it`` notes that they have read it."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Collection, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Protocol

from fastapi import APIRouter, Depends, Query, Request

from ontheclock.account_data import forget_if_deleted
from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api.board import get_notes
from ontheclock.api.listed import read_players
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import _caller_account, _caller_key, get_waivers
from ontheclock.board.notes import LIST_TAGS, Look, NoteStore
from ontheclock.domain.models import DomainModel
from ontheclock.usage.features import ON_THE_WAY, not_counted
from ontheclock.waivers.service import WaiverService

_LOG = logging.getLogger(__name__)

MOST_DAYS = 45
DEFAULT_DAYS = 14
"""What a first visit, and "Show the last two weeks", go back."""

router = APIRouter(
    prefix="/api/v1/board",
    tags=["board"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class ClubMoveOut(DomainModel):
    before: str | None
    after: str | None


class InjuryMoveOut(DomainModel):
    before: str | None
    after: str | None


class PlaceMoveOut(DomainModel):
    before: int | None
    """``None``: not on the chart, or on another club's."""
    after: int | None
    position: str
    club: str


class ChangedPlayerOut(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    day: str
    """The newest of his changes."""
    moved_club: ClubMoveOut | None = None
    injury: InjuryMoveOut | None = None
    place: PlaceMoveOut | None = None


class SinceOut(DomainModel):
    since: date
    off: bool
    """The season is on: nothing is listed."""
    has_list: bool
    players: list[ChangedPlayerOut]


class _Row(Protocol):
    @property
    def player_id(self) -> str: ...
    @property
    def day(self) -> str: ...


def since_day(look: Look, today: date) -> tuple[date, bool]:
    """``(day, whether a change on that day counts)``: from Got it, else the last visit
    before today; never further back than :data:`MOST_DAYS`."""
    said = look.got_it or look.earlier
    if said is None:
        day, counts = today - timedelta(days=DEFAULT_DAYS), True
    else:
        day, counts = date.fromisoformat(said), look.got_it is None
    oldest = today - timedelta(days=MOST_DAYS)
    return (oldest, True) if day < oldest else (day, counts)


def _mine[R: _Row](
    rows: Sequence[R], listed: Collection[str], day: str, counts: bool
) -> dict[str, list[R]]:
    """Each listed player's rows of the period, oldest first."""
    found: dict[str, list[R]] = {}
    for row in rows:
        if row.player_id in listed and (row.day > day or (counts and row.day == day)):
            found.setdefault(row.player_id, []).append(row)
    return found


def changed(
    listed: Collection[str],
    players: Mapping[str, SleeperPlayer],
    stores: tuple[object | None, object | None, object | None],
    day: date,
    counts: bool,
) -> list[ChangedPlayerOut]:
    """One row a player, newest change first. What went and came back is left out."""
    clubs_held, injuries_held, depth_held = stores
    at = day.isoformat()
    clubs = _mine(_rows(clubs_held), listed, at, counts)
    injuries = _mine(_rows(injuries_held), listed, at, counts)
    places = _mine(_rows(depth_held), listed, at, counts)
    out = []
    for pid in clubs.keys() | injuries.keys() | places.keys():
        one = _player(pid, players.get(pid), clubs.get(pid), injuries.get(pid), places.get(pid))
        if one is not None:
            out.append(one)
    out.sort(key=lambda p: (p.name, p.player_id))
    out.sort(key=lambda p: p.day, reverse=True)
    return out


def _rows(held: object | None) -> list:  # type: ignore[type-arg]
    return [] if held is None else held.rows()  # type: ignore[attr-defined]


def _player(
    pid: str,
    listed: SleeperPlayer | None,
    clubs: list | None,  # type: ignore[type-arg]
    injuries: list | None,  # type: ignore[type-arg]
    places: list | None,  # type: ignore[type-arg]
) -> ChangedPlayerOut | None:
    club = injury = place = None
    if clubs and clubs[0].before != clubs[-1].after:
        club = ClubMoveOut(before=clubs[0].before, after=clubs[-1].after)
    if injuries and injuries[0].before != injuries[-1].after:
        injury = InjuryMoveOut(before=injuries[0].before, after=injuries[-1].after)
    if places:
        first, last = places[0], places[-1]
        # At a new club his old place says nothing; a club that changed back does.
        moved = first.was_club is not None or first.club != last.club
        before = None if moved else first.before
        if moved or before != last.after:
            place = PlaceMoveOut(
                before=before, after=last.after, position=last.position, club=last.club
            )
        if place is not None and moved and club is None and first.club == last.club:
            place = None
    if club is None and injury is None and place is None:
        return None
    rows = [*(clubs or []), *(injuries or []), *(places or [])]
    name = rows[-1].name if listed is None else listed.name
    position = None if listed is None or listed.position is None else listed.position.value
    return ChangedPlayerOut(
        player_id=pid,
        name=name,
        position=position,
        team=None if listed is None else listed.team,
        day=max(row.day for row in rows),
        moved_club=club,
        injury=injury,
        place=place,
    )


def listed_ids(store: NoteStore, account: str) -> set[str]:
    """Sleeper's ids of the players on the caller's list."""
    return {n.player_id.removeprefix("sleeper:") for n in store.all(account) if n.tag in LIST_TAGS}


async def _in_season(service: WaiverService) -> bool:
    try:
        return await service.nfl_week() is not None
    except (AdapterError, ValueError) as exc:
        _LOG.warning("the NFL week could not be read (%s)", type(exc).__name__)
        return False


@router.get("/since", response_model=SinceOut)
@not_counted(ON_THE_WAY)
async def since_you_looked(
    request: Request,
    store: Annotated[NoteStore, Depends(get_notes)],
    service: Annotated[WaiverService, Depends(get_waivers)],
    asked: Annotated[date | None, Query(alias="from")] = None,
) -> SinceOut:
    """With ``from``: from that day, and the visit isn't noted."""
    today = datetime.now(UTC).date()
    account = _caller_key(request)
    if await _in_season(service):
        return SinceOut(since=today, off=True, has_list=True, players=[])
    if asked is None:
        look = await asyncio.to_thread(store.visit, account, today.isoformat())
        await forget_if_deleted(request.app, _caller_account(request))
        day, counts = since_day(look, today)
    else:
        day, counts = max(asked, today - timedelta(days=MOST_DAYS)), True
    listed = await asyncio.to_thread(listed_ids, store, account)
    if not listed:
        return SinceOut(since=day, off=False, has_list=False, players=[])
    state = request.app.state
    stores = (
        getattr(state, "club_changes", None),
        getattr(state, "injury_changes", None),
        getattr(state, "depth_changes", None),
    )
    players = await read_players(request.app)
    found = await asyncio.to_thread(changed, listed, players, stores, day, counts)
    return SinceOut(since=day, off=False, has_list=True, players=found)


@router.post("/since/got-it", status_code=204)
@not_counted(ON_THE_WAY)
async def got_it(request: Request, store: Annotated[NoteStore, Depends(get_notes)]) -> None:
    today = datetime.now(UTC).date().isoformat()
    await asyncio.to_thread(store.got_it, _caller_key(request), today)
    await forget_if_deleted(request.app, _caller_account(request))
