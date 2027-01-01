"""How old the best players have been (issue #2881), from the season files that ship with
the server (:mod:`ontheclock.seasons_past.ages`). A record, not advice.

* ``GET /api/v1/ages?scoring=ppr|half|std``: the counts by position and age
* ``GET /api/v1/ages/seasons?position=&age=``: the seasons behind one bar
* ``GET /api/v1/ages/yours?platform=&players=``: how old your own will be next season"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.api.espn_numbers import player_of
from ontheclock.api.security import limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.seasons_past import ages, leaders
from ontheclock.usage.features import PAST_SEASONS, not_counted

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

MOST_PLAYERS = 120
_PER_CATCH = {"ppr": 1.0, "half": 0.5, "std": 0.0}
Scoring = Annotated[Literal["ppr", "half", "std"], Query()]
Position = Literal["QB", "RB", "WR", "TE"]


class AgedSeason(DomainModel):
    player_id: str
    name: str
    team: str | None
    year: int
    age: int
    rank: int
    again: bool | None
    """Among the best 24 the season after too; ``None``: that season isn't over."""


class AgeBar(DomainModel):
    age: int
    top12: int
    top24: int
    again: int
    of: int


class AgesPosition(DomainModel):
    position: str
    bars: list[AgeBar]
    oldest: list[AgedSeason]
    youngest: list[AgedSeason]


class Ages(DomainModel):
    season: int
    """The season that hasn't started: your own players' ages are for it."""
    first: int
    last: int
    positions: list[AgesPosition]
    without_birth_date: int


class AgeSeasons(DomainModel):
    rows: list[AgedSeason]


class YourPlayer(DomainModel):
    player_id: str
    name: str
    position: str
    team: str | None
    age: int


class YourAges(DomainModel):
    players: list[YourPlayer]


def coming_season(today: date) -> int:
    """The year of the next 1 September."""
    return today.year if today < date(today.year, 9, 1) else today.year + 1


def _row(one: ages.Aged) -> AgedSeason:
    season = one.season
    return AgedSeason(
        player_id=season.player_id,
        name=season.name,
        team=season.team,
        year=season.year,
        age=one.age,
        rank=one.rank,
        again=one.again,
    )


def _position(position: str, per_catch: float) -> AgesPosition:
    found = ages.held(position, per_catch)
    oldest, youngest = ages.extremes(found)
    return AgesPosition(
        position=position,
        bars=[
            AgeBar(age=b.age, top12=b.top12, top24=b.top24, again=b.again, of=b.of)
            for b in ages.bars(found)
        ],
        oldest=[_row(a) for a in oldest],
        youngest=[_row(a) for a in youngest],
    )


@router.get("/ages", response_model=Ages)
@not_counted(PAST_SEASONS)
def how_old(scoring: Scoring = "half") -> Ages:
    seasons = leaders.every_season()
    return Ages(
        season=coming_season(datetime.now(UTC).date()),
        first=min(seasons),
        last=max(seasons),
        positions=[_position(p, _PER_CATCH[scoring]) for p in ages.POSITIONS],
        without_birth_date=ages.unborn(seasons),
    )


@router.get("/ages/seasons", response_model=AgeSeasons)
@not_counted(PAST_SEASONS)
def age_seasons(
    position: Annotated[Position, Query()],
    age: Annotated[int, Query(ge=18, le=50)],
    scoring: Scoring = "half",
) -> AgeSeasons:
    found = [a for a in ages.held(position, _PER_CATCH[scoring]) if a.age == age]
    found.sort(key=lambda a: (-a.season.year, a.rank))
    return AgeSeasons(rows=[_row(a) for a in found])


def yours(
    index: SleeperIndex, platform: str, players: Sequence[str], season: int
) -> list[YourPlayer]:
    """The players asked about that the list knows with a birth date."""
    out = []
    for asked in players:
        if platform == "espn":
            one: SleeperPlayer | None = player_of(index, asked)
        else:
            one = index.players.get(asked)
        if one is None or one.birth_date is None or one.position is None:
            continue
        if one.position.value not in ages.POSITIONS:
            continue
        out.append(
            YourPlayer(
                player_id=one.player_id,
                name=one.name,
                position=one.position.value,
                team=one.team,
                age=leaders.age_on(one.birth_date, season),
            )
        )
    return out


@router.get("/ages/yours", response_model=YourAges)
@not_counted(PAST_SEASONS)
async def your_ages(
    request: Request,
    players: Annotated[str, Query(pattern=r"^[0-9A-Z,-]*$", max_length=1500)],
    platform: Annotated[Literal["sleeper", "espn"], Query()] = "sleeper",
) -> YourAges:
    try:
        index = await request.app.state.advice.players.index()
    except (AdapterError, ValueError) as exc:
        _log.warning("players' ages could not be read (%s)", type(exc).__name__)
        index = None
    if index is None:
        return YourAges(players=[])
    asked = [p for p in players.split(",") if p][:MOST_PLAYERS]
    season = coming_season(datetime.now(UTC).date())
    return YourAges(players=yours(index, platform, asked, season))
