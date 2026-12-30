"""What a player missed in earlier seasons and why, for the player view (issue #2718). Read
from the file ``ontheclock time-out history`` writes once a year. It says what clubs
reported; it scores nothing and advises nothing.

* ``GET /api/v1/players/{player_id}/injury-history?platform=sleeper|espn``"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field

from ontheclock.api.listed import listed_players
from ontheclock.api.player import PlayerId
from ontheclock.api.security import limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.time_out import history
from ontheclock.usage.features import ON_THE_WAY, not_counted
from ontheclock.waivers.past_seasons import PastSeasons

FILE = Path(__file__).parents[1] / "time_out" / "history.json.gz"

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class MissedStretch(DomainModel):
    injury: str
    """The body part as the report gave it, or "Not named"."""
    first_week: int
    last_week: int


class InjurySeason(DomainModel):
    year: int
    weeks: str
    """A letter a week: see :mod:`ontheclock.time_out.history`."""
    games: int
    """Games his club played while he was on it."""
    hurt: int
    other: int
    """Missed with nothing saying he was hurt."""
    injuries: list[MissedStretch]


class InjuryHistory(DomainModel):
    player_id: str
    seasons: list[InjurySeason] = Field(default_factory=list)
    """Newest first. Empty with ``new_player`` false: nothing is known, so nothing is shown."""
    new_player: bool = False
    """He came into the league after the last season counted."""


@lru_cache(maxsize=1)
def held_history(path: Path) -> history.History | None:
    return history.read(path)


def _season(year: int, found: history.Season) -> InjurySeason:
    weeks = found.weeks
    return InjurySeason(
        year=year,
        weeks=weeks,
        games=sum(weeks.count(letter) for letter in "PHOD"),
        hurt=weeks.count("H"),
        other=weeks.count("O"),
        injuries=[
            MissedStretch(injury=history.label(part), first_week=a, last_week=b)
            for part, a, b in found.injuries
        ],
    )


def injury_history_of(
    held: history.History | None, player_id: str, key: str | None, rookie_year: int | None
) -> InjuryHistory:
    """``key``: the player's Sleeper id, the only thing he is found by."""
    if held is None or key is None:
        return InjuryHistory(player_id=player_id)
    found = held.players.get(key)
    if found:
        return InjuryHistory(
            player_id=player_id,
            seasons=[_season(y, found[y]) for y in sorted(found, reverse=True)],
        )
    new = rookie_year is not None and rookie_year > held.last
    return InjuryHistory(player_id=player_id, new_player=new)


def _sleeper_of(request: Request, held: history.History, number: str) -> str | None:
    """By id only, from nflverse's table or else Sleeper's own list: never by name."""
    if key := held.espn.get(number):
        return key
    listed = listed_players(request.app).values()
    return next((p.player_id for p in listed if str(p.espn_id) == number), None)


def _rookie_year(request: Request, key: str) -> int | None:
    store: PastSeasons = request.app.state.past_seasons
    for season in store.held():
        past = season.players.get(key)
        year = past.rookie_year if past is not None else season.rookies.get(key)
        if year is not None:
            return year
    return None


@router.get("/players/{player_id}/injury-history", response_model=InjuryHistory)
@not_counted(ON_THE_WAY)
async def player_injury_history(
    request: Request,
    player_id: PlayerId,
    platform: Annotated[Literal["sleeper", "espn"], Query()] = "sleeper",
) -> InjuryHistory:
    """``platform``: whose number ``player_id`` is."""
    held = held_history(FILE)
    if held is None:
        return InjuryHistory(player_id=player_id)
    key = player_id if platform == "sleeper" else _sleeper_of(request, held, player_id)
    rookie = None if key is None else _rookie_year(request, key)
    return injury_history_of(held, player_id, key, rookie)
