"""What is different about a player since last season (issue #3121), for his view from the
end of the season to week 1: at most five facts, each with its number, read only from
what the server already holds. Facts only: no forecast and no advice.

* ``GET /api/v1/players/{player_id}/since-last-season?platform=&scoring=&passTd=&tePremium=``

Which facts are said, and in what order, is the table of limits below: an ordinary fact is
left out."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field

from ontheclock import off_season
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api import espn_numbers, injury_history, nfl_team
from ontheclock.api.ages import coming_season
from ontheclock.api.listed import listed_players
from ontheclock.api.pass_td import PassTd
from ontheclock.api.player import PlayerId
from ontheclock.api.player_seasons import season_line
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.shown_picks import picks_source
from ontheclock.api.touchdowns import gsis_ids
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import _caller_key
from ontheclock.board.adp_history import AdpHistory
from ontheclock.board.shown_picks import SITE
from ontheclock.domain.models import DomainModel, ScoringSettings
from ontheclock.domain.nfl import listed_match, normalize_team
from ontheclock.nflverse.cache import Cache
from ontheclock.rookies.draft_picks import club_code
from ontheclock.seasons_past import leaders
from ontheclock.time_out import history
from ontheclock.usage.features import ON_THE_WAY, not_counted
from ontheclock.waivers.past_seasons import PastSeason

_log = logging.getLogger(__name__)

# --------------------------------------------------------------- the table of limits

MOST_LINES = 5
LAST_GAMES = 8
"""The end of a season: his last eight games, against the ones before."""
FEWEST_BEFORE = 4
ENDING_SHARE = 0.25
"""His work a game changed by at least a quarter ..."""
ENDING_LEAST = 2.0
"""... and by at least two."""
WORK_LEFT = 0.20
"""The share of a club's targets or carries that left with its players."""
ADDED_BY_ROUND = 2
"""A rookie at his position picked this early is said."""
MISSED_GAMES = 3
PICK_MOVE = 12.0
"""A round of a twelve-team draft."""
PICK_DAYS = 30
PICK_LEAST_DAYS = 14
PICK_FRESH_DAYS = 7
OLD_FROM = {"RB": 28, "WR": 31, "TE": 31}
"""The most unusual first. "Last season" (or a rookie's draft) always leads."""
LINE_ORDER = (
    "no_club",
    "new_club",
    "new_quarterback",
    "ending",
    "average_pick",
    "work_left",
    "added",
    "missed",
    "age",
)

PART_SECONDS = 1.5
_PPR = {"ppr": 1.0, "half": 0.5, "std": 0.0}
_LIST = {"ppr": "adp_ppr", "half": "adp_half_ppr", "std": "adp_std"}
_WORK: dict[str, Literal["targets", "carries", "throws"]] = {
    "QB": "throws",
    "RB": "carries",
    "WR": "targets",
    "TE": "targets",
}

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class SinceLine(DomainModel):
    """One fact. ``kind`` says which of the other fields it has."""

    kind: Literal[
        "last_season",
        "rookie",
        "no_club",
        "new_club",
        "new_quarterback",
        "ending",
        "average_pick",
        "work_left",
        "added",
        "missed",
        "age",
    ]
    team: str | None = None
    """His club now, or for a rookie the one that drafted him."""
    before_team: str | None = None
    name: str | None = None
    """The quarterback who left, or the rookie added."""
    what: Literal["targets", "carries", "throws"] | None = None
    share: float | None = None
    now: float | None = None
    """Work a game at the end of last season, or his average pick today."""
    before: float | None = None
    """The same earlier."""
    days: int | None = None
    games: int | None = None
    rank: int | None = None
    position: str | None = None
    per_game: float | None = None
    injury: str | None = None
    age: int | None = None
    college: str | None = None
    round: int | None = None
    pick: int | None = None


class SinceLastSeason(DomainModel):
    player_id: str
    season: int | None = None
    """The season the numbers are from; ``None`` while one is being played (nothing is
    shown then)."""
    lines: list[SinceLine] = Field(default_factory=list)


@dataclass(frozen=True)
class Week:
    club: str
    targets: float
    carries: float
    throws: float


@dataclass(frozen=True)
class Weeks:
    """Last season's games by Sleeper id, week by week (regular season)."""

    games: Mapping[str, Mapping[int, Week]]

    def quarterback(self, club: str) -> str | None:
        """Who threw most for ``club``."""
        thrown: dict[str, float] = {}
        for player_id, weeks in self.games.items():
            for week in weeks.values():
                if week.club == club and week.throws > 0:
                    thrown[player_id] = thrown.get(player_id, 0.0) + week.throws
        return max(thrown, key=lambda p: (thrown[p], p), default=None)


@dataclass(frozen=True)
class Drafted:
    """One of this year's picks."""

    player_id: str | None
    name: str
    position: str
    club: str | None
    college: str
    round: int
    pick: int


@dataclass(frozen=True)
class Known:
    """Everything held about the season that the facts are read from."""

    last: int
    coming: int
    players: Mapping[str, SleeperPlayer]
    season: PastSeason | None
    weeks: Weeks | None
    had: Mapping[str, Mapping[str, list[float]]]
    totals: Mapping[str, list[float]]
    drafted: Sequence[Drafted]
    injuries: history.History | None
    picks: Sequence[tuple[str, float]]
    """``(day, average pick)``, oldest first."""
    rookie_year: int | None
    today: date


def _last_season(known: Known, key: str, scoring: ScoringSettings) -> SinceLine | None:
    if known.season is None:
        return None
    found = season_line(known.season, key, scoring)
    player = known.season.players.get(key)
    if found is None or player is None or player.position is None:
        return None
    return SinceLine(
        kind="last_season",
        rank=found.rank,
        position=player.position.value,
        games=found.games,
        per_game=found.per_game,
    )


def _club_now(known: Known, me: SleeperPlayer) -> SinceLine | None:
    before = None
    if known.season is not None and (held := known.season.players.get(me.player_id)):
        before = held.team
    if me.team is None:
        return SinceLine(kind="no_club", before_team=before)
    if before is None or before == me.team:
        return None
    return SinceLine(kind="new_club", team=me.team, before_team=before)


def _new_quarterback(known: Known, me: SleeperPlayer, position: str) -> SinceLine | None:
    """Only when last season's passer is gone from the club: never who starts."""
    if known.weeks is None or me.team is None or position == "QB":
        return None
    passer = known.weeks.quarterback(me.team)
    listed = None if passer is None else known.players.get(passer)
    if listed is None or listed.team == me.team:
        return None
    return SinceLine(kind="new_quarterback", team=me.team, name=listed.name)


def _ending(known: Known, key: str, position: str) -> SinceLine | None:
    what = _WORK.get(position)
    weeks = None if known.weeks is None else known.weeks.games.get(key)
    if what is None or weeks is None or len(weeks) < LAST_GAMES + FEWEST_BEFORE:
        return None
    games = [getattr(weeks[w], what) for w in sorted(weeks)]
    before = sum(games[:-LAST_GAMES]) / (len(games) - LAST_GAMES)
    now = sum(games[-LAST_GAMES:]) / LAST_GAMES
    change = abs(now - before)
    if change < ENDING_LEAST or change < ENDING_SHARE * before:
        return None
    return SinceLine(
        kind="ending", what=what, now=round(now, 1), before=round(before, 1), games=LAST_GAMES
    )


def _average_pick(known: Known) -> SinceLine | None:
    if not known.picks:
        return None
    day, now = known.picks[-1]
    newest = date.fromisoformat(day)
    if (known.today - newest).days > PICK_FRESH_DAYS:
        return None
    older = [(d, p) for d, p in known.picks if (newest - date.fromisoformat(d)).days >= PICK_DAYS]
    then_day, then = older[-1] if older else known.picks[0]
    days = (newest - date.fromisoformat(then_day)).days
    if days < PICK_LEAST_DAYS or abs(then - now) < PICK_MOVE:
        return None
    return SinceLine(kind="average_pick", now=round(now), before=round(then), days=days)


def _work_left(known: Known, me: SleeperPlayer, position: str) -> SinceLine | None:
    what = _WORK.get(position)
    if me.team is None or what not in ("targets", "carries") or me.team not in known.totals:
        return None
    found = off_season.off_season(me.team, known.had, known.totals, known.players)
    share = found.targets_free if what == "targets" else found.carries_free
    if share < WORK_LEFT:
        return None
    return SinceLine(kind="work_left", team=me.team, what=what, share=share)


def _added(known: Known, me: SleeperPlayer, position: str) -> SinceLine | None:
    for pick in sorted(known.drafted, key=lambda p: p.pick):
        if (
            pick.club == me.team
            and pick.position == position
            and pick.round <= ADDED_BY_ROUND
            and pick.player_id != me.player_id
        ):
            return SinceLine(
                kind="added", team=me.team, position=position, name=pick.name, round=pick.round
            )
    return None


def _missed(known: Known, key: str) -> SinceLine | None:
    held = known.injuries
    found = None if held is None else held.players.get(key, {}).get(known.last)
    if found is None or (missed := found.weeks.count("H")) < MISSED_GAMES:
        return None
    longest = max(found.injuries, key=lambda i: i[2] - i[1], default=None)
    injury = None if longest is None or not longest[0] else history.label(longest[0])
    return SinceLine(kind="missed", games=missed, injury=injury)


def _age(known: Known, me: SleeperPlayer, position: str) -> SinceLine | None:
    if me.birth_date is None or position not in OLD_FROM:
        return None
    age = leaders.age_on(me.birth_date, known.coming)
    return None if age < OLD_FROM[position] else SinceLine(kind="age", age=age, position=position)


def _rookie(known: Known, me: SleeperPlayer) -> SinceLine | None:
    pick = next((p for p in known.drafted if p.player_id == me.player_id), None)
    if pick is None:
        return None
    return SinceLine(
        kind="rookie", college=pick.college, round=pick.round, pick=pick.pick, team=pick.club
    )


def facts(known: Known, key: str, scoring: ScoringSettings) -> list[SinceLine]:
    """The lines for one player: the first is what he did (or where he was drafted), then
    the unusual ones in the table's order. A rookie has his draft and the open work."""
    me = known.players.get(key)
    if me is None or me.position is None or me.position.value not in _WORK:
        return []
    position = me.position.value
    drafted = _rookie(known, me)
    if drafted is not None or (known.rookie_year or 0) >= known.coming:
        return [line for line in (drafted, _work_left(known, me, position)) if line]
    found = [
        _club_now(known, me),
        _new_quarterback(known, me, position),
        _ending(known, key, position),
        _average_pick(known),
        _work_left(known, me, position),
        _added(known, me, position),
        _missed(known, key),
        _age(known, me, position),
    ]
    unusual = sorted((line for line in found if line), key=lambda line: LINE_ORDER.index(line.kind))
    first = _last_season(known, key, scoring)
    lead = [first] if first else []
    return lead + unusual[: MOST_LINES - len(lead)]


# ------------------------------------------------------------------- what is held


def _number(value: str | None) -> float:
    try:
        return float(value) if value and value != "NA" else 0.0
    except ValueError:
        return 0.0


def read_weeks(cache: Cache, season: int) -> Weeks:
    ids = gsis_ids(cache)
    games: dict[str, dict[int, Week]] = {}
    for row in cache.rows("player_stats", season):
        sleeper = ids.get(row.get("player_id") or "")
        week = row.get("week") or ""
        if sleeper is None or row.get("season_type") != "REG" or not week.isdecimal():
            continue
        games.setdefault(sleeper, {})[int(week)] = Week(
            normalize_team(row.get("team")) or "",
            _number(row.get("targets")),
            _number(row.get("carries")),
            _number(row.get("attempts")),
        )
    return Weeks(games)


def _load_weeks(root: Path, season: int, state: object) -> Weeks | None:
    """Read once for each file, and kept on ``state`` by the thread that read it, so a
    read too slow for one view serves the next."""
    cache = Cache(root)
    ids, entry = cache.entry("player_ids"), cache.entry("player_stats", season)
    if ids is None or entry is None:
        return None
    key = (season, entry.sha256, ids.sha256)
    held: tuple[tuple[int, str, str], Weeks] | None = getattr(state, "since_last_weeks", None)
    if held is None or held[0] != key:
        held = (key, read_weeks(cache, season))
        state.since_last_weeks = held  # type: ignore[attr-defined]
    return held[1]


def _part[T](read: Callable[[], T], what: str) -> T | None:
    """One source. A part that fails is left out."""
    try:
        return read()
    except Exception as error:  # an extra, from someone else's files
        _log.warning("since last season: no %s (%s)", what, type(error).__name__)
        return None


async def _part_async[T](reading: Awaitable[T], what: str) -> T | None:
    try:
        return await asyncio.wait_for(reading, PART_SECONDS)
    except Exception as error:
        _log.warning("since last season: no %s (%s)", what, type(error).__name__)
        return None


async def _weeks(request: Request, season: int) -> Weeks | None:
    root: Path | None = request.app.state.settings.own_week_dir
    if root is None:
        return None
    reading = asyncio.to_thread(_load_weeks, root, season, request.app.state)
    return await _part_async(reading, "weeks")


def _drafted(request: Request, year: int) -> list[Drafted]:
    keeper = getattr(request.app.state, "draft_class", None)
    classes = None if keeper is None else keeper.classes
    if classes is None:
        return []
    match = listed_match(listed_players(request.app))
    return [
        Drafted(
            match(p.name, club_code(p.club), p.position),
            p.name,
            p.position,
            club_code(p.club),
            p.college,
            p.round,
            p.pick,
        )
        for p in (row.player for row in classes.year(year))
        if p.round is not None and p.pick is not None
    ]


def _picks(request: Request, key: str, scoring: str) -> list[tuple[str, float]]:
    kept: AdpHistory | None = getattr(request.app.state, "adp_history", None)
    if kept is None or picks_source(request) != SITE:  # the days kept are Sleeper's
        return []
    return kept.series(_LIST[scoring], f"sleeper:{key}")[1]


def _rookie_year(seasons: Sequence[PastSeason], key: str) -> int | None:
    for season in seasons:
        player = season.players.get(key)
        year = player.rookie_year if player is not None else season.rookies.get(key)
        if year is not None:
            return year
    return None


async def _known(request: Request, key: str, scoring: str, today: date) -> Known:
    last = today.year - 1
    seasons = request.app.state.past_seasons.held()
    numbers = await _part_async(nfl_team.season_numbers(request, today), "club shares")
    return Known(
        last=last,
        coming=coming_season(today),
        players=listed_players(request.app),
        season=next((s for s in seasons if s.year == last), None),
        weeks=await _weeks(request, last),
        had={} if numbers is None else numbers.had,
        totals={} if numbers is None else numbers.year.clubs,
        drafted=_part(lambda: _drafted(request, today.year), "draft class") or [],
        injuries=_part(lambda: injury_history.held_history(injury_history.FILE), "injuries"),
        picks=_part(lambda: _picks(request, key, scoring), "average picks") or [],
        rookie_year=_rookie_year(seasons, key),
        today=today,
    )


def _sleeper_id(request: Request, player_id: str, platform: str) -> str | None:
    """By id only, never by name."""
    if platform == "sleeper":
        return player_id
    listed = listed_players(request.app).values()
    noted = next((p.player_id for p in listed if str(p.espn_id) == player_id), None)
    return noted or espn_numbers.sleeper_id_of(player_id)


def _today() -> date:
    return datetime.now(UTC).date()


@router.get("/players/{player_id}/since-last-season", response_model=SinceLastSeason)
@not_counted(ON_THE_WAY)
async def since_last_season(
    request: Request,
    player_id: PlayerId,
    platform: Annotated[Literal["sleeper", "espn"], Query()] = "sleeper",
    scoring: Annotated[Literal["ppr", "half", "std"], Query()] = "half",
    pass_td: PassTd = 4,
    te_premium: Annotated[float, Query(alias="tePremium", ge=0.0, le=2.0)] = 0.0,
) -> SinceLastSeason:
    """``platform``: whose number ``player_id`` is."""
    today = _today()
    key = _sleeper_id(request, player_id, platform)
    if nfl_team.playing(today) or key is None:
        return SinceLastSeason(player_id=player_id)
    settings = ScoringSettings(
        points_per_reception=_PPR[scoring],
        passing_td_points=float(pass_td),
        te_reception_bonus=te_premium,
    )
    known = await _known(request, key, scoring, today)
    lines = await turns_of(request.app).run(_caller_key(request), facts, known, key, settings)
    return SinceLastSeason(player_id=player_id, season=known.last, lines=lines)
