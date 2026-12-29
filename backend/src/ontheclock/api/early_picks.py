"""Next season's first 200 picks beside this season's (issue #2260).

* ``GET /api/v1/early-picks?scoring=&superflex=``: where players go in drafts for next
  season, where they went for this one, how they finished, and the change since a week
  ago. With ``league`` and ``user`` (Sleeper), the person's own players are named.

Sleeper's numbers for the owner and Fantasy Football Calculator's for everyone else
(#2918); no advice and no value of ours. Reading it changes nothing: the
weekly copies are kept by the server's hourly look (:mod:`ontheclock.board.snapshots`)."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.adapters.sleeper.team_names import rosters_by_owner
from ontheclock.api.my_team import MyUser
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.shown_picks import Source, picks_source, rows_to_show, shown_picks
from ontheclock.board.early_picks import EarlyPicks
from ontheclock.board.early_view import Early, Listing, early_view, finishes, places, season_over
from ontheclock.board.shown_picks import SITE, Ours, ShownPicks, our_players
from ontheclock.domain.models import DomainModel
from ontheclock.dynasty.roster_value import age_at
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sessions.advice import (
    AdviceNotSetUpError,
    AdviceService,
    ProjectionsUnavailableError,
)
from ontheclock.usage.features import Feature, counts_as

log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["board"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

LIST_FIELD = {"ppr": "adp_ppr", "half": "adp_half_ppr", "std": "adp_std"}
LAST_KEPT_SECONDS = 6 * 3600.0
LAST_RETRY_SECONDS = 300.0

SleeperLeague = Annotated[str | None, Query(pattern=r"^\d{6,25}$")]


class EarlyPlayer(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    """``None``: no club now."""
    age: int | None
    place: int
    """1 to 200, by average pick."""
    average_pick: float
    position_place: int
    last_place: int | None
    last_average_pick: float | None
    """Both ``None``: not on last season's list."""
    finish: int | None
    """Last season's place at his position; ``None``: he did not play."""
    week_change: int | None
    """Places gained since ``since`` (negative: fell)."""


class EarlyPicksOut(DomainModel):
    season: str
    last_season: str
    source: str = "Sleeper"
    picks_from: Source = "sleeper"
    last_read: bool = True
    """False: last season couldn't be read, so its columns are empty."""
    finish_final: bool
    """False: last season's finishes count the games played so far."""
    since: date | None = None
    """The day of the copy ``week_change`` compares with; ``None``: none yet."""
    board_ready: bool
    """The Board has next season's projected points."""
    players: list[EarlyPlayer]
    risers: list[EarlyPlayer] = Field(default_factory=list)
    fallers: list[EarlyPlayer] = Field(default_factory=list)
    yours: list[str] = Field(default_factory=list)
    """Ids of the named user's players in the named league."""


@dataclass(frozen=True)
class Last:
    """This season, cut down to what is shown: its places and finishes."""

    places: Mapping[str, Mapping[str, Listing]]
    finishes: Mapping[str, Mapping[str, int]]
    listed: tuple[Ours, ...] = ()
    """The players Sleeper's lists place, to find them on another list."""


class LastSeason:
    """Last season's list and results, read rarely (they barely change) and kept small."""

    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._monotonic = monotonic
        self._lock = asyncio.Lock()
        self._held: dict[str, tuple[float, Last]] = {}
        self._failed_at: dict[str, float] = {}

    async def get(self, client: SleeperClient, season: str) -> Last | None:
        """``None`` when it can't be read and none is held."""
        async with self._lock:
            now = self._monotonic()
            held = self._held.get(season)
            if held is not None and now - held[0] < LAST_KEPT_SECONDS:
                return held[1]
            failed = self._failed_at.get(season)
            if failed is not None and now - failed < LAST_RETRY_SECONDS:
                return None if held is None else held[1]
            try:
                last = await _read(client, season)
            except (AdapterError, ValueError) as exc:
                log.warning("last season could not be read (%s)", type(exc).__name__)
                self._failed_at[season] = now
                return None if held is None else held[1]
            self._held = {season: (now, last)}
            return last


async def _read(client: SleeperClient, season: str) -> Last:
    rows = await client.get_season_projections(season)
    raw = await client.get_raw_season_stats(season)
    results = await asyncio.to_thread(STAT_ROWS.validate_python, raw)
    fields = [*LIST_FIELD.values(), "adp_2qb"]
    return Last(
        places={field: places(rows, field) for field in fields},
        finishes={scoring: finishes(results, scoring) for scoring in LIST_FIELD},
        listed=tuple(our_players(row for row in rows if any(f in row.stats for f in fields))),
    )


def _their_places(picks: ShownPicks, season: str, field: str, last: Last) -> dict[str, Listing]:
    """Last season's places on Fantasy Football Calculator's list. Blocks on a read."""
    found = picks.places(season, field, last.listed)
    ordered = sorted(found.items(), key=lambda kv: (kv[1], kv[0]))
    return {pid: Listing(place, at) for place, (pid, at) in enumerate(ordered, start=1)}


def _last_season(request: Request) -> LastSeason:
    held: LastSeason | None = getattr(request.app.state, "early_last", None)
    if held is None:
        held = request.app.state.early_last = LastSeason()
    return held


async def _yours(client: SleeperClient, league: str | None, user: str | None) -> list[str]:
    """The user's players in the league; empty when not readable: a list without marks
    beats no list."""
    if not league or not user:
        return []
    try:
        user_id = (await client.get_user(user)).user_id
        rosters = await client.get_raw(f"/league/{league}/rosters")
    except (AdapterError, ValueError) as exc:
        log.info("a person's players weren't found (%s)", type(exc).__name__)
        return []
    mine = rosters_by_owner(rosters).get(user_id)
    for roster in rosters if isinstance(rosters, list) else []:
        if isinstance(roster, dict) and roster.get("roster_id") == mine:
            held = roster.get("players")
            return [p for p in held if isinstance(p, str)] if isinstance(held, list) else []
    return []


async def _births(advice: AdviceService) -> Mapping[str, date]:
    try:
        index = await advice.players.index()
    except (AdapterError, ValueError) as exc:
        log.info("players' ages couldn't be read (%s)", type(exc).__name__)
        return {}
    if index is None:
        return {}
    return {pid: p.birth_date for pid, p in index.players.items() if p.birth_date is not None}


def _out(one: Early, births: Mapping[str, date], today: date) -> EarlyPlayer:
    return EarlyPlayer(age=age_at(births.get(one.player_id), today), **asdict(one))


@router.get(
    "/early-picks",
    response_model=EarlyPicksOut,
    responses={409: {"description": "No list for next season."}},
)
@counts_as(Feature.PREP_BOARD)
async def early_picks(
    request: Request,
    scoring: Annotated[Literal["ppr", "half", "std"], Query()] = "ppr",
    superflex: bool = False,
    league: SleeperLeague = None,
    user: MyUser = None,
) -> EarlyPicksOut:
    """Who goes first in next season's drafts so far, beside this season's."""
    advice: AdviceService = request.app.state.advice
    season = advice.upcoming_season()
    last_season = str(int(season) - 1)
    try:
        payload = await advice.own_rows(season)
    except AdviceNotSetUpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AdviceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ProjectionsUnavailableError as exc:
        raise HTTPException(
            status_code=503, detail=str(exc), headers={"Retry-After": "60"}
        ) from exc
    client: SleeperClient = request.app.state.sleeper_client
    last, yours, births = await asyncio.gather(
        _last_season(request).get(client, last_season),
        _yours(client, league, user),
        _births(advice),
    )
    list_field = "adp_2qb" if superflex else LIST_FIELD[scoring]
    today = datetime.now(UTC).date()
    store: EarlyPicks | None = getattr(request.app.state, "early_picks", None)
    source = picks_source(request)
    # The weekly copies are Sleeper's: they are compared with Sleeper's list only.
    kept = store if source == SITE else None
    copy = None if kept is None else kept.week_ago(season, list_field, today)
    rows = await rows_to_show(request, season, payload.rows, [list_field])
    last_places = {} if last is None else last.places.get(list_field, {})
    if source != SITE and last is not None:
        last_places = await asyncio.to_thread(
            _their_places, shown_picks(request), last_season, list_field, last
        )

    def work() -> EarlyPicksOut:
        view = early_view(
            rows,
            list_field,
            last_places,
            {} if last is None else last.finishes[scoring],
            None if copy is None else copy.places,
        )
        return EarlyPicksOut(
            season=season,
            last_season=last_season,
            last_read=last is not None,
            finish_final=season_over(int(last_season), today),
            since=None if copy is None else copy.day,
            board_ready=any("pts_std" in row.stats for row in rows),
            source="Sleeper" if source == SITE else "Fantasy Football Calculator",
            picks_from=source,
            players=[_out(one, births, today) for one in view.players],
            risers=[_out(one, births, today) for one in view.risers],
            fallers=[_out(one, births, today) for one in view.fallers],
            yours=yours,
        )

    return await asyncio.to_thread(work)
