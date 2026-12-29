"""``GET /api/v1/milestones`` (#2219): who is close to a mark, this week's birthdays and
who meets a former club (:mod:`ontheclock.lineups.milestones`). Public and counted against
the per-client limit; one worked-out answer serves everybody for :data:`KEEP_ON` or
:data:`KEEP_OFF`."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response

from ontheclock.api.lineup import game_clock_of
from ontheclock.api.nfl_games import current_week
from ontheclock.api.security import limit_client
from ontheclock.api.stat_lines import stat_lines_of
from ontheclock.api.waivers import game_lines_of
from ontheclock.domain.models import DomainModel
from ontheclock.features import GAME_CLOCK, feature_on
from ontheclock.league_facts import EASTERN
from ontheclock.lineups import milestones as worked
from ontheclock.lineups.milestone_reads import PLAYER_FIELDS, Reads
from ontheclock.lineups.milestone_stats import Game, kept_career, parse_week
from ontheclock.usage.features import NFL_NUMBERS, not_counted

_LOG = logging.getLogger(__name__)

KEEP_ON = 30.0
"""Seconds one answer serves while a game is on."""
KEEP_OFF = 300.0
GAME_LASTS = timedelta(hours=4)
"""How long after its kickoff a game is taken as over when the scores can't be read."""

router = APIRouter(prefix="/api/v1", tags=["milestones"])


class MilestonePlayer(DomainModel):
    player_id: str
    name: str
    position: str
    team: str
    injury: str | None = None
    """Sleeper's tag ("Questionable", "Out", "IR")."""


class MilestoneMark(DomainModel):
    player: MilestonePlayer
    stat: Literal["rush_yd", "rec_yd", "pass_yd", "td", "pass_td", "rec"]
    kind: Literal["season", "pace", "best", "career"]
    """``pace``: on course for ``mark``; ``best``: one more than his best season."""
    mark: int
    have: int
    missing: int
    """0: reached, this week."""
    average: float
    """A game, this season."""
    games_left: int


class MilestoneBirthday(DomainModel):
    player: MilestonePlayer
    on: date
    age: int


class MilestoneFormer(DomainModel):
    player: MilestonePlayer
    club: str


class Milestones(DomainModel):
    season: int
    week: int | None
    """``None``: the regular season is over, and the lists are empty."""
    live: bool
    """A game is on, so the numbers move."""
    marks: list[MilestoneMark]
    birthdays: list[MilestoneBirthday]
    former: list[MilestoneFormer]


@dataclass
class _State:
    reads: Reads
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    kept: tuple[float, Milestones] | None = None


def _state_of(app: FastAPI) -> _State:
    state: _State | None = getattr(app.state, "milestones", None)
    if state is None:

        async def week(season: int, number: int) -> object:
            return await app.state.sleeper_client.get_raw_week_stats(str(season), number)

        async def players() -> object:
            return await app.state.sleeper_client.get_raw_players(PLAYER_FIELDS)

        state = _State(Reads(week, players))
        app.state.milestones = state
    return state


async def _games(request: Request, season: int, week: int) -> dict[str, str]:
    """By club, where its game of the week stands."""
    if feature_on(request, GAME_CLOCK):
        read = await game_clock_of(request.app).games(season, week)
        if read is not None:
            return {team: game.state for game in read[1] for team in (game.away, game.home)}
    now = datetime.now(UTC)
    found: dict[str, str] = {}
    for away, home, at in await game_lines_of(request.app).pairs(season, week):
        state = "before" if now < at else "over" if now > at + GAME_LASTS else "on"
        found[away] = found[home] = state
    return found


async def _clubs(request: Request, season: int, week: int) -> dict[str, worked.Club]:
    """Every club's season from week ``week`` on."""
    lines = game_lines_of(request.app)
    weeks = await asyncio.gather(*(lines.pairs(season, number) for number in range(week, 19)))
    states = await _games(request, season, week)
    this = {team: other for a, h, _ in weeks[0] for team, other in ((a, h), (h, a))}
    later: dict[str, int] = {}
    for pairs in weeks[1:]:
        for away, home, _ in pairs:
            later[away] = later.get(away, 0) + 1
            later[home] = later.get(home, 0) + 1
    if not this and not later:
        raise LookupError("no schedule")
    clubs: dict[str, worked.Club] = {}
    for team in this.keys() | later.keys():
        state = states.get(team, "before") if team in this else None
        over = state in ("over", "canceled")
        left = later.get(team, 0) + (team in this and not over)
        clubs[team] = worked.Club(left, over, state == "on", this.get(team))
    return clubs


async def _this_week(request: Request, season: int, week: int) -> dict[str, Game]:
    read = await stat_lines_of(request.app).stats(season, week)
    return await asyncio.to_thread(parse_week, list(read.rows.values()))


def _answer(
    season: int,
    week: int,
    people: Mapping[str, worked.Person],
    clubs: Mapping[str, worked.Club],
    weeks: Sequence[Mapping[str, Game]],
    today: date,
) -> Milestones:
    career = kept_career()

    def player(player_id: str) -> MilestonePlayer:
        person = people[player_id]
        return MilestonePlayer(
            player_id=player_id,
            name=person.name,
            position=person.position,
            team=person.team,
            injury=person.injury,
        )

    def rest(found: object) -> dict[str, object]:
        kept = asdict(found)  # type: ignore[call-overload]
        who = player(kept.pop("player_id"))
        return {**kept, "player": who}

    return Milestones(
        season=season,
        week=week,
        live=any(club.on for club in clubs.values()),
        marks=[
            MilestoneMark.model_validate(rest(m))
            for m in worked.marks(people, clubs, weeks, career, season)
        ],
        birthdays=[
            MilestoneBirthday.model_validate(rest(b))
            for b in worked.birthdays(people, weeks, today)
        ],
        former=[
            MilestoneFormer.model_validate(rest(f))
            for f in worked.former_clubs(people, clubs, weeks, career)
        ],
    )


async def _worked_out(request: Request, reads: Reads) -> Milestones:
    season, week = await current_week(request)
    if week is None:
        return Milestones(season=season, week=None, live=False, marks=[], birthdays=[], former=[])
    try:
        people, earlier, this, clubs = await asyncio.gather(
            reads.people(),
            reads.before(season, week),
            _this_week(request, season, week),
            _clubs(request, season, week),
        )
    except Exception as error:  # feeds that are someone else's: any failure is the same here
        _LOG.warning("milestones: couldn't be worked out: %s", type(error).__name__)
        raise HTTPException(503, "Couldn't read this week's numbers. Try again.") from None
    today = datetime.now(EASTERN).date()
    return await asyncio.to_thread(_answer, season, week, people, clubs, [*earlier, this], today)


@router.get("/milestones", response_model=Milestones, dependencies=[Depends(limit_client)])
@not_counted(NFL_NUMBERS)
async def milestones(request: Request, response: Response) -> Milestones:
    state = _state_of(request.app)
    async with state.lock:
        kept = state.kept
        if kept is None or time.monotonic() >= kept[0]:
            found = await _worked_out(request, state.reads)
            kept = (time.monotonic() + (KEEP_ON if found.live else KEEP_OFF), found)
            state.kept = kept
    keep = KEEP_ON if kept[1].live else KEEP_OFF
    response.headers["Cache-Control"] = f"public, max-age={int(keep)}"
    return kept[1]
