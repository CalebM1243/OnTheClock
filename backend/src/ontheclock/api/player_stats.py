"""``GET /api/v1/stats/players`` (issue #2879): one table of every player's stats, for any
season since 1999. Only what happened: no average pick and no rank of ours.

* This season: sums of the weeks asked for, over the weekly rows the server holds.
* The five seasons before: whole seasons, from :mod:`ontheclock.waivers.past_seasons`.
* Further back: whole seasons, the best of each position, from :mod:`ontheclock.seasons_past`.

No league is read, so one answer serves everybody with the same scoring; the last
:data:`KEPT` are kept."""

from __future__ import annotations

import logging
import time
from collections import OrderedDict
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.projections import league_table, played_scorer
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.listed import read_players
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import _caller_key, get_waivers
from ontheclock.domain.models import DomainModel, ScoringSettings
from ontheclock.seasons_past import leaders
from ontheclock.seasons_past.build import FIRST
from ontheclock.usage.features import LOOKUP_PAGE, not_counted
from ontheclock.waivers.more_stats import club_totals, more_numbers, shares, too_few
from ontheclock.waivers.past_seasons import PastSeason, PastSeasons
from ontheclock.waivers.player_list import played_totals
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.stat_table import (
    Line,
    Per,
    Position,
    WeekRow,
    summed,
    table,
    weekly_rows,
)

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

KEPT = 8
NOW_SECONDS = 60.0
"""An answer about the season being played is made again after this long."""
DONE_SECONDS = 3600.0
LAST_WEEK = 18
_PPR = {"ppr": 1.0, "half": 0.5, "std": 0.0}

Scoring = Literal["ppr", "half", "std"]
Source = Literal["weeks", "season", "best"]
"""``weeks``: this season, any weeks. ``season``: a whole season, everyone. ``best``: a
whole season, the best of each position only."""


def _unasked(value: object) -> bool:
    return value is None


class MoreOut(DomainModel):
    """The numbers asked for with ``more=1``. Counts are totals or a game's average; rates
    and shares are from the sums, shares and completion, TD and interception rates 0 to
    100."""

    rec_first_downs: float | None
    """Touchdowns are first downs too."""
    rush_first_downs: float | None
    drops: float | None
    broken_tackles: float | None
    after_contact: float | None
    """Rushing yards after contact."""
    sacks: float | None
    catch_depth: float | None
    """Yards past the line when he caught it, on average."""
    yac_catch: float | None
    yards_target: float | None
    yards_carry: float | None
    yards_attempt: float | None
    completion_rate: float | None
    td_rate: float | None
    int_rate: float | None
    target_share: float | None
    """``None`` for a whole past season: it doesn't say who changed clubs."""
    carry_share: float | None
    few: list[str]
    """"targets", "carries", "passes": too few for their rates to be ranked."""


class StatRowOut(DomainModel):
    player_id: str
    name: str
    position: str
    team: str | None
    clubs: list[str]
    """Both or all of them for a player who changed clubs, first first; else empty."""
    games: int
    points: float
    completions: float | None
    attempts: float | None
    pass_yards: float | None
    pass_touchdowns: float | None
    interceptions: float | None
    carries: float | None
    rush_yards: float | None
    rush_touchdowns: float | None
    targets: float | None
    catches: float | None
    rec_yards: float | None
    rec_touchdowns: float | None
    snaps: float | None
    """His share of his teams' offensive snaps, 0 to 100."""
    near_goal: float | None
    """Targets and carries inside the 20."""
    more: MoreOut | None = Field(
        default=None, exclude_if=_unasked, json_schema_extra={"x-omitted": True}
    )


class PlayerStatsOut(DomainModel):
    season: int
    first_season: int
    last_season: int
    """The newest season with anything to show."""
    source: Source
    latest_week: int
    """With ``source`` ``weeks``: the latest finished week (0: none yet); else 0."""
    first_week: int
    end_week: int
    per: Per
    hidden: int
    """A game's average: players left out for too few games."""
    players: list[StatRowOut]
    closed: str | None = Field(default=None)
    """Why there is nothing to show."""
    more_from: int | None = Field(
        default=None, exclude_if=_unasked, json_schema_extra={"x-omitted": True}
    )
    """With ``more=1``: the oldest season that has those numbers."""


@dataclass(frozen=True)
class Asked:
    season: int | None
    first: int
    last: int
    position: Position
    per: Per
    scoring: Scoring
    te_premium: float
    more: bool = False


@dataclass(frozen=True)
class _Now:
    season: int
    weeks: int
    """Finished weeks of ``season``; 0 before week 1 is over."""


async def _now(service: WaiverService) -> _Now:
    """The season being played, or the one just played, and its finished weeks."""
    state = obj(await service.client.get_raw_nfl_state())
    season = int(str(state.get("season")))
    kind, week = state.get("season_type"), state.get("week")
    if kind == "regular" and isinstance(week, int) and 1 <= week <= LAST_WEEK:
        return _Now(season, week - 1)
    if kind == "post":
        return _Now(season, LAST_WEEK)
    return _Now(season - 1, 0)


def _settings(asked: Asked) -> ScoringSettings:
    return ScoringSettings(
        points_per_reception=_PPR[asked.scoring], te_reception_bonus=asked.te_premium
    )


def _weeks_lines(
    held: Sequence[Sequence[WeekRow]],
    points: Mapping[str, tuple[int, float]],
    positions: Mapping[str, str],
    names: Mapping[str, str],
    first: int,
    last: int,
    more: bool,
) -> list[Line]:
    found = []
    by_player = {
        player_id: [
            ((week, row.team or ""), dict(zip(row.keys, row.values, strict=True)))
            for week, row in rows
        ]
        for player_id, rows in weekly_rows(held, first, last).items()
    }
    everyone = [game for player, games in by_player.items() for game in games if _one(player)]
    totals = club_totals(everyone) if more else {}
    present = {key for _, stats in everyone for key in stats} if more else set()
    for player_id, rows in by_player.items():
        if player_id not in points or player_id not in names:
            continue
        clubs = tuple(dict.fromkeys(club for (_, club), _ in rows if club))
        games, total = points[player_id]
        stats = [one for _, one in rows]
        found.append(
            Line(
                player_id,
                names[player_id],
                positions.get(player_id, ""),
                clubs[-1] if clubs else None,
                clubs,
                games,
                total,
                summed(stats),
                {**more_numbers(stats, present), **shares(rows, totals)} if more else {},
                too_few(stats, last - first + 1) if more else (),
            )
        )
    return found


def _one(player_id: str) -> bool:
    """Not a row of a whole team's totals."""
    return not player_id.startswith("TEAM_")


def _season_lines(
    season: PastSeason,
    names: Mapping[str, str],
    score: Callable[[Mapping[str, float]], float],
    more: bool,
) -> list[Line]:
    found = []
    for player_id, player in season.players.items():
        if player_id not in names or player.position is None:
            continue
        stats = season.stats(player)
        found.append(
            Line(
                player_id,
                names[player_id],
                player.position.value,
                player.team,
                (player.team,) if player.team else (),
                round(stats.get("gp", 0.0)),
                score(stats),
                summed([stats]),
                more_numbers([stats], season.keys) if more else {},
                too_few([stats], LAST_WEEK) if more else (),
            )
        )
    return found


def _best_lines(
    year: int, score: Callable[[Mapping[str, float]], float], listed: Collection[str]
) -> list[Line]:
    """A player still on Sleeper's list goes by his number there, so his face and his view
    work; the others keep the files' number."""
    ids = leaders.sleeper_ids()

    def number(player_id: str) -> str:
        found = ids.get(player_id)
        return found if found is not None and found in listed else player_id

    return [
        Line(
            number(one.player_id),
            one.name,
            one.position,
            one.team,
            (one.team,) if one.team else (),
            one.games,
            score(one.stats),
            summed([one.stats]),
        )
        for one in leaders.every_season().get(year, ())
    ]


def _out(line: Line) -> StatRowOut:
    return StatRowOut(
        player_id=line.player_id,
        name=line.name,
        position=line.position,
        team=line.team,
        clubs=list(line.clubs) if len(line.clubs) > 1 else [],
        games=line.games,
        points=line.points,
        **line.numbers,
        more=MoreOut(**line.more, few=list(line.few)) if line.more else None,
    )


def _answer(lines: list[Line], asked: Asked, shell: PlayerStatsOut, weeks: int) -> PlayerStatsOut:
    found, hidden = table(lines, asked.position, asked.per, weeks)
    return shell.model_copy(update={"players": [_out(line) for line in found], "hidden": hidden})


def _shell(asked: Asked, season: int, newest: int, source: Source) -> PlayerStatsOut:
    return PlayerStatsOut(
        season=season,
        first_season=FIRST,
        last_season=newest,
        source=source,
        latest_week=0,
        first_week=0,
        end_week=0,
        per=asked.per,
        hidden=0,
        players=[],
    )


async def _weeks_answer(
    request: Request, service: WaiverService, now: _Now, asked: Asked
) -> PlayerStatsOut:
    shell = _shell(asked, now.season, now.season, "weeks")
    first = min(asked.first, now.weeks)
    last = max(first, min(asked.last, now.weeks))
    stats = await service.season_stats(str(now.season), now.weeks + 1, _settings(asked))
    if stats is None:
        return shell.model_copy(update={"closed": "This season's games can't be read just now."})
    held = cast("Sequence[Sequence[WeekRow]]", service.held_rows(str(now.season), now.weeks + 1))
    listed = await read_players(request.app)
    # A player's weeks and points are those All players and the player view count.
    until = replace(stats, points=stats.points[:last])
    points = {p: (t.games, t.points) for p, t in played_totals(until, first).items()}
    positions = {p: k.value for p, k in stats.positions.items()}
    names = {p: listed[p].name for p in points if p in listed}

    def made() -> PlayerStatsOut:
        lines = _weeks_lines(held, points, positions, names, first, last, asked.more)
        answer = _answer(lines, asked, shell, last - first + 1)
        return answer.model_copy(
            update={"latest_week": now.weeks, "first_week": first, "end_week": last}
        )

    return await turns_of(request.app).run(_caller_key(request), made)


async def _past_answer(
    request: Request, asked: Asked, year: int, newest: int, season: PastSeason | None
) -> PlayerStatsOut:
    score = played_scorer(league_table(_settings(asked)))
    listed = await read_players(request.app)
    names = {p: entry.name for p, entry in listed.items() if entry.name}
    shell = _shell(asked, year, newest, "season" if season is not None else "best")

    def made() -> PlayerStatsOut:
        lines = (
            _best_lines(year, score, listed)
            if season is None
            else _season_lines(season, names, score, asked.more)
        )
        return _answer(lines, asked, shell, 16 if year < 2021 else 17)

    return await turns_of(request.app).run(_caller_key(request), made)


async def _made(request: Request, service: WaiverService, asked: Asked) -> PlayerStatsOut:
    now = await _now(service)
    store: PastSeasons = request.app.state.past_seasons
    held = {season.year: season for season in store.held()}
    newest = now.season if now.weeks else max(held, default=max(leaders.every_season()))
    year = newest if asked.season is None else min(max(asked.season, FIRST), newest)
    if year == now.season and now.weeks:
        answer = await _weeks_answer(request, service, now, asked)
    else:
        answer = await _past_answer(request, asked, year, newest, held.get(year))
    if not asked.more:
        return answer
    return answer.model_copy(update={"more_from": min(held, default=now.season)})


class _Store:
    """The last :data:`KEPT` answers."""

    def __init__(self) -> None:
        self.kept: OrderedDict[Asked, tuple[float, PlayerStatsOut]] = OrderedDict()

    def get(self, asked: Asked) -> PlayerStatsOut | None:
        found = self.kept.get(asked)
        if found is None:
            return None
        at, answer = found
        life = NOW_SECONDS if answer.source == "weeks" else DONE_SECONDS
        if time.monotonic() - at >= life:
            del self.kept[asked]
            return None
        self.kept.move_to_end(asked)
        return answer

    def put(self, asked: Asked, answer: PlayerStatsOut) -> None:
        self.kept[asked] = (time.monotonic(), answer)
        self.kept.move_to_end(asked)
        while len(self.kept) > KEPT:
            self.kept.popitem(last=False)


def _store(request: Request) -> _Store:
    store: _Store | None = getattr(request.app.state, "player_stats", None)
    if store is None:
        store = request.app.state.player_stats = _Store()
    return store


@router.get("/stats/players", response_model=PlayerStatsOut)
@not_counted(LOOKUP_PAGE)
async def player_stats(
    request: Request,
    service: Annotated[WaiverService, Depends(get_waivers)],
    season: Annotated[int | None, Query(ge=FIRST, le=2100)] = None,
    first: Annotated[int, Query(alias="from", ge=1, le=LAST_WEEK)] = 1,
    last: Annotated[int, Query(alias="to", ge=1, le=LAST_WEEK)] = LAST_WEEK,
    position: Annotated[Position, Query()] = "all",
    per: Annotated[Per, Query()] = "total",
    scoring: Annotated[Scoring, Query()] = "ppr",
    te_premium: Annotated[Literal["0", "0.5", "1"], Query()] = "0",
    more: Annotated[bool, Query()] = False,
) -> PlayerStatsOut:
    """Every player's stats for a season, or for some weeks of this one."""
    asked = Asked(season, first, last, position, per, scoring, float(te_premium), more)
    store = _store(request)
    if (found := store.get(asked)) is not None:
        return found
    try:
        answer = await _made(request, service, asked)
    except (AdapterError, ValueError) as exc:
        _log.warning("the stats table can't be read (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="The stats can't be read just now. Try again in a minute.",
            headers={"Retry-After": "60"},
        ) from exc
    if answer.closed is None and answer.players:
        store.put(asked, answer)
    return answer
