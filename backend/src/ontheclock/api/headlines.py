"""``GET /api/v1/headlines`` (issue #3107): the newest headlines about players, each with the
address of the story on its own site (:mod:`ontheclock.headlines`). ``players`` (Sleeper
ids, or ESPN's with ``platform=espn``; at most :data:`MOST_PLAYERS`) asks for theirs only;
``before`` goes on from an earlier
answer's ``next``. Each player comes with ESPN's number too, so an ESPN league's page can
tell whose he is, as with ``/api/v1/today``. No league in it. Signed in, as the other
routes, and 404 while the feature is off.

``title`` is a stranger's text: show it as plain text."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Annotated, Final, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api.listed import listed_players
from ontheclock.api.security import limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.features import HEADLINES, feature_on
from ontheclock.headlines import Headline, Headlines
from ontheclock.usage.features import TABLE, not_counted

MOST_DAYS: Final = 14
MOST_PLAYERS: Final = 60
SHOWN: Final = 100

router = APIRouter(
    prefix="/api/v1",
    tags=["headlines"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class HeadlinePlayerOut(DomainModel):
    player_id: str
    """Sleeper's id."""
    espn_id: int | None
    name: str
    position: str
    team: str | None


class HeadlineOut(DomainModel):
    time: str
    """When it was published, ISO in UTC."""
    site: str
    title: str
    url: str
    """Always https and on ``site``."""
    players: list[HeadlinePlayerOut]


class HeadlinesOut(DomainModel):
    last_read: str | None
    """Until when we know what was written; ``None`` before the first look. Hours old: the
    source is silent, and the page says so."""
    headlines: list[HeadlineOut]
    """Newest first."""
    next: str | None
    """Ask again with this as ``before`` for the ones after these; ``None``: no more."""


def _asked(players: str | None) -> frozenset[str] | None:
    """The ids asked for; ``None`` for everybody."""
    if players is None:
        return None
    ids = frozenset(part for part in players.split(",") if part)
    if len(ids) > MOST_PLAYERS:
        raise HTTPException(status_code=422, detail=f"At most {MOST_PLAYERS} players at once.")
    return ids


def _sleeper_ids(numbers: frozenset[str], listed: Mapping[str, SleeperPlayer]) -> frozenset[str]:
    """ESPN's numbers as Sleeper ids: by number only, never by name."""
    return frozenset(
        p.player_id for p in listed.values() if p.espn_id is not None and str(p.espn_id) in numbers
    )


def _before(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        when = datetime.fromisoformat(value)
        if when.tzinfo is None:
            raise ValueError("no time zone")
        return when.astimezone(UTC).isoformat()
    except (ValueError, OverflowError):
        raise HTTPException(status_code=422, detail="before is not a time.") from None


def page(rows: Sequence[Headline]) -> tuple[Sequence[Headline], str | None]:
    """The first :data:`SHOWN` rows and where to go on. Rows of one time stay together, so
    none falls between two answers."""
    if len(rows) <= SHOWN:
        return rows, None
    cut = SHOWN
    while cut and rows[cut - 1].time == rows[SHOWN].time:
        cut -= 1
    shown = rows[: cut or SHOWN]
    return shown, shown[-1].time


def _row(row: Headline, listed: Mapping[str, SleeperPlayer]) -> HeadlineOut | None:
    known = [listed[pid] for pid in row.players if pid in listed]
    if not known:
        return None
    return HeadlineOut(
        time=row.time,
        site=row.site,
        title=row.title,
        url=row.url,
        players=[
            HeadlinePlayerOut(
                player_id=p.player_id,
                espn_id=p.espn_id,
                name=p.name,
                position=p.position.value if p.position else "",
                team=p.team,
            )
            for p in known
        ],
    )


@router.get("/headlines", response_model=HeadlinesOut)
@not_counted(TABLE)
def headlines(
    request: Request,
    players: Annotated[str | None, Query(max_length=1000)] = None,
    days: Annotated[int, Query(ge=1, le=MOST_DAYS)] = 7,
    before: Annotated[str | None, Query(max_length=40)] = None,
    platform: Annotated[Literal["sleeper", "espn"], Query()] = "sleeper",
) -> HeadlinesOut:
    """``platform``: whose numbers ``players`` are."""
    if not feature_on(request, HEADLINES):
        raise HTTPException(status_code=404, detail="Not Found")
    held: Headlines | None = getattr(request.app.state, "headlines", None)
    if held is None:
        return HeadlinesOut(last_read=None, headlines=[], next=None)
    asked, end = _asked(players), _before(before)
    listed = listed_players(request.app)
    if asked is not None and platform == "espn":
        asked = _sleeper_ids(asked, listed)
    since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    rows, more = page(
        [
            row
            for row in held.rows()
            if row.time >= since
            and (end is None or row.time < end)
            and (asked is None or not asked.isdisjoint(row.players))
        ]
    )
    last = held.last_file()
    return HeadlinesOut(
        last_read=None if last is None else last.isoformat(),
        headlines=[out for row in rows if (out := _row(row, listed)) is not None],
        next=more,
    )
