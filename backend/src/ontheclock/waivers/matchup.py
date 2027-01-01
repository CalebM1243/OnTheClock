"""Which defense to stream this week, from the betting line.

A one-week swap of a defense is worth a few points, far under the helper's claim floor
(6 points, or 10 on season projections; for a defense it doesn't shrink near the season's
end), so the helper seldom suggests one. This picks it apart from the helper's moves
(docs/WAIVERS.md, "Streaming a defense"): each starting DEF spot is compared, this week
only, with the best free one.
Kickers are left alone: the same swap has not been shown to help them.

The weights are frozen: fitted once on past seasons' closing lines, in Sleeper's default
scoring, and not rescaled for a league's own scoring table. The lines are the current
week's rows of nflverse's schedule file (CC BY 4.0), read through :class:`GameLines`,
with kickoff times moved to Sleeper's (:mod:`ontheclock.waivers.kickoff_times`).
A missing or old line means no suggestion, never a guess.
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import math
import time
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import httpx

from ontheclock import outside
from ontheclock.adapters.read_status import ReadStatus
from ontheclock.domain.nfl import NFL_TEAMS, team_code
from ontheclock.nflverse.tables import TABLES
from ontheclock.waivers.kickoff_times import FURTHEST_MOVE, KickoffTimes, Matchup
from ontheclock.waivers.resting import RestWatch

log = logging.getLogger(__name__)

SOURCE_URL = TABLES["schedules"].urls(None)[0]
SOURCE_NAME = "nflverse"
EASTERN = ZoneInfo("America/New_York")
"""The schedule file's kickoff times are US Eastern."""
REGULAR_WEEKS = range(1, 19)
"""The NFL's regular-season weeks: each team plays all of them but its bye."""
MIN_EDGE = 1.0
"""Points the free one must be better by to be worth a swap."""
MIN_GAMES = 13
"""Fewest games a week has (six teams on bye): fewer rows means a cut-off file, not byes."""

MAX_BYTES = 16 * 1024 * 1024
"""The file is about 2 MB."""
FETCH_SECONDS = 5.0
"""The longest one read may take, and so the longest an answer waits for it."""
TTL_SECONDS = 3 * 3600.0
"""How long a read is used before the file is read again."""
STALE_SECONDS = 12 * 3600.0
"""How old a kept read may get while re-reads fail."""
KEEP_SECONDS = 7 * 86400.0
"""How old the copy on disk (or a kept read) may be and still give kickoffs, venues and
byes when the file can't be read again: Sleeper's kickoff times are laid over it anyway.
Betting lines go by :data:`STALE_SECONDS`."""
FEED_RETRY_SECONDS = 60.0
"""With no file to go by, how soon after a failure Sleeper's feed is tried again."""
WARN_SECONDS = 86400.0
"""One warning a day while nothing at all gives the week's games."""
RETRY_SECONDS = 5 * 60.0
"""After a failed read, how long answers go without trying again."""
TIMES_SECONDS = 3.0
"""The longest an answer waits for Sleeper's kickoff times."""
TIMES_BACK = timedelta(days=7)
TIMES_AHEAD = timedelta(days=14)
"""Kickoff times are checked for the weeks with a game this close to today."""
JUST_ENDED = timedelta(days=4)
"""How long after the season's last kickoff its last week is still "just played", for the
messages that follow a week: Sunday night to Thursday."""
TIMES_STALE_SECONDS = STALE_SECONDS
"""How old kept kickoff times may get while re-reads fail: past this the file's stand,
which may have caught a later move."""
MAX_FILE_AGE = timedelta(days=3)
"""A file the source hasn't republished for this long is stale (in season it changes
daily)."""


def defense_points(spread: float, total: float, home: bool) -> float:
    """Expected fantasy points of a team defense. ``spread``: points the team is
    favoured by (negative for an underdog); ``total``: the game's over/under."""
    opponent = total / 2 - spread / 2
    return 16.268 - 0.361 * opponent + 0.080 * spread - 0.304 * home


@dataclass(frozen=True)
class Venue:
    """Where a game is played, as the schedule file's row says (all as written; empty
    when the file leaves it empty)."""

    stadium_id: str = ""
    stadium: str = ""
    roof: str = ""
    """``outdoors``, ``dome``, ``closed`` or ``open``; empty before the game for the
    stadiums with a roof that moves."""
    location: str = ""
    """``Home`` or ``Neutral``."""


@dataclass(frozen=True)
class Game:
    """One team's side of one game this week."""

    spread: float | None
    """Points the team is favoured by; ``None`` while the game has no line."""
    total: float | None
    home: bool
    kickoff: datetime
    venue: Venue | None = None
    """Where it is played; ``None`` where the schedule file didn't say."""
    postponed: bool = False
    """Called off for now: ``kickoff`` is the time it did not start at."""
    opponent: str | None = None


@dataclass(frozen=True)
class WeekLines:
    games: Mapping[str, Game]
    """By team code. A team that isn't listed has a bye."""
    read_at: datetime

    def points(self, team: str | None) -> float | None:
        """Expected points this week of ``team``'s defense: 0 on a bye or with no
        team, ``None`` while its game has no line."""
        game = None if team is None else self.games.get(team)
        if game is None:
            return 0.0
        if game.spread is None or game.total is None:
            return None
        return defense_points(game.spread, game.total, game.home)

    def started(self, team: str | None, now: datetime) -> bool:
        game = None if team is None else self.games.get(team)
        return game is not None and game.kickoff <= now

    def as_played(self, now: datetime) -> WeekLines:
        """These games for judging what is over at ``now``: a postponed one is still to
        come. Its made-up time is for that alone and is never shown."""
        if not any(game.postponed for game in self.games.values()):
            return self
        later = now + timedelta(days=1)
        games = {
            team: replace(game, kickoff=later) if game.postponed else game
            for team, game in self.games.items()
        }
        return replace(self, games=games)


def _number(text: str | None) -> float | None:
    try:
        value = float(text or "")
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def kickoff_of(day: str, clock: str) -> datetime | None:
    """A game with no time yet counts from the start of its day (on the safe side)."""
    try:
        return datetime.fromisoformat(f"{day}T{clock or '00:00'}").replace(tzinfo=EASTERN)
    except ValueError:
        return None


def _venue(row: Mapping[str, str]) -> Venue | None:
    found = Venue(
        (row.get("stadium_id") or "").strip(),
        (row.get("stadium") or "").strip(),
        (row.get("roof") or "").strip().lower(),
        (row.get("location") or "").strip(),
    )
    return found if found != Venue() else None


def parse_week(rows: Iterable[Mapping[str, str]], season: int, week: int) -> dict[str, Game]:
    """The week's games by team from the schedule file's rows; empty when the week
    isn't all there. ``spread_line`` is positive when the home team is favoured."""
    games: dict[str, Game] = {}
    count = 0
    for row in rows:
        if row.get("season") != str(season) or row.get("week") != str(week):
            continue
        home, away = team_code(row.get("home_team")), team_code(row.get("away_team"))
        kickoff = kickoff_of(row.get("gameday") or "", row.get("gametime") or "")
        if home is None or away is None or kickoff is None:
            return {}  # a game we can't place would pass for two byes
        spread, total = _number(row.get("spread_line")), _number(row.get("total_line"))
        venue = _venue(row)
        off = row.get("postponed") == "1"
        games[home] = Game(spread, total, True, kickoff, venue, off, away)
        away_spread = None if spread is None else -spread
        games[away] = Game(away_spread, total, False, kickoff, venue, off, home)
        count += 1
    return games if count >= MIN_GAMES else {}


def parse_pairs(
    rows: Iterable[Mapping[str, str]], season: int, week: int
) -> list[tuple[str, str, datetime]]:
    """The week's games as ``(away, home, kickoff)`` from the schedule file's rows."""
    pairs: list[tuple[str, str, datetime]] = []
    for row in rows:
        if row.get("season") != str(season) or row.get("week") != str(week):
            continue
        home, away = team_code(row.get("home_team")), team_code(row.get("away_team"))
        kickoff = kickoff_of(row.get("gameday") or "", row.get("gametime") or "")
        if home is not None and away is not None and kickoff is not None:
            pairs.append((away, home, kickoff))
    return pairs


@dataclass(frozen=True)
class ScheduledGame:
    week: int
    """1 to 18, then the playoffs from 19."""
    away: str
    home: str
    kickoff: datetime
    spread: float | None
    """Positive when the home team is favoured; the closing line once it is played."""
    result: float | None
    """Home points less away points; ``None`` until the file has the score."""


def parse_games(rows: Iterable[Mapping[str, str]], season: int) -> list[ScheduledGame]:
    """Every game of the season that can be placed, playoffs included."""
    games: list[ScheduledGame] = []
    for row in rows:
        if row.get("season") != str(season) or not (row.get("week") or "").isdecimal():
            continue
        home, away = team_code(row.get("home_team")), team_code(row.get("away_team"))
        kickoff = kickoff_of(row.get("gameday") or "", row.get("gametime") or "")
        if home is None or away is None or kickoff is None:
            continue
        spread, result = _number(row.get("spread_line")), _number(row.get("result"))
        games.append(ScheduledGame(int(row["week"]), away, home, kickoff, spread, result))
    return games


def parse_byes(rows: Iterable[Mapping[str, str]], season: int) -> dict[str, int]:
    """Each team's bye week from the schedule file's rows. Empty unless every team is
    there with exactly one regular-season week off: a cut-off file would pass its
    missing games for byes."""
    played: dict[str, set[int]] = {team: set() for team in NFL_TEAMS}
    wanted = str(season)
    for row in rows:
        week = row.get("week") or ""
        if row.get("season") != wanted or not week.isdecimal() or int(week) not in REGULAR_WEEKS:
            continue
        for side in ("home_team", "away_team"):
            team = team_code(row.get(side))
            if team not in played:
                return {}
            played[team].add(int(week))
    off = {team: set(REGULAR_WEEKS) - weeks for team, weeks in played.items()}
    if any(len(weeks) != 1 for weeks in off.values()):
        return {}
    return {team: min(weeks) for team, weeks in off.items()}


@dataclass(frozen=True)
class Fixture:
    """One club's side of one scheduled game."""

    opponent: str
    home: bool
    neutral: bool
    """Played on neither club's ground (the file's ``location``)."""


Season = dict[str, list[Fixture | None]]
"""By team code, the 18 regular weeks in order; ``None`` is the bye."""


def parse_season(rows: Iterable[Mapping[str, str]], season: int) -> Season | None:
    """Every club's season from the schedule file's rows: ``{}`` when the file has no game
    of that season yet, ``None`` when what it has isn't the whole season (a cut-off file)."""
    wanted = str(season)
    ours = [r for r in rows if r.get("season") == wanted and r.get("game_type", "REG") == "REG"]
    if not ours:
        return {}
    byes = parse_byes(ours, season)
    if not byes:
        return None
    grid: Season = {team: [None] * len(REGULAR_WEEKS) for team in NFL_TEAMS}
    for row in ours:
        week = row.get("week") or ""
        if not week.isdecimal() or int(week) not in REGULAR_WEEKS:
            continue
        home, away = team_code(row.get("home_team")), team_code(row.get("away_team"))
        if home is None or away is None:
            return None
        neutral = (row.get("location") or "").strip().lower() == "neutral"
        at = int(week) - 1
        if grid[home][at] is not None or grid[away][at] is not None:
            return None  # a club twice in a week
        grid[home][at] = Fixture(away, True, neutral)
        grid[away][at] = Fixture(home, False, neutral)
    return grid


def started_players(
    lines: WeekLines | None, teams: Mapping[str, str | None], now: datetime
) -> frozenset[str]:
    """Who (player id -> NFL team) has a game this week that has kicked off; nobody
    when the week's schedule isn't known."""
    if lines is None:
        return frozenset()
    return frozenset(pid for pid, team in teams.items() if lines.started(team, now))


# ---------------------------------------------------------------------- picking


@dataclass(frozen=True)
class Candidate:
    """A team defense."""

    player_id: str
    team: str | None


@dataclass(frozen=True)
class Pick:
    """Swap ``drop`` for ``add`` this week."""

    add: str
    add_points: float
    current: str | None
    """The starter this replaces; ``None``: the spot has nobody."""
    current_points: float
    drop: str | None


def picks(
    lines: WeekLines,
    spots: int,
    mine: Sequence[Candidate],
    free: Sequence[Candidate],
    now: datetime,
    frozen: Collection[str] = (),
) -> list[Pick]:
    """The swaps worth making: per starting DEF spot, the best free one whose game
    hasn't started against the roster's, when at least :data:`MIN_EDGE` better. A spot
    is left alone when its defense has started or its game has no line. ``frozen``:
    the roster's players who may not be dropped or moved now."""
    if spots < 1:
        return []
    held = [(lines.points(c.team), c) for c in mine]
    # Best first, one with no line last: it can't be compared.
    held.sort(key=lambda h: (h[0] is None, -(h[0] or 0.0), h[1].player_id))
    starters: list[tuple[float | None, Candidate] | None] = list(held[:spots])
    starters += [None] * (spots - len(starters))
    # The one to drop: a spare beyond the starting spots if there is one.
    spare = [
        c for _, c in held[spots:] if c.player_id not in frozen and not lines.started(c.team, now)
    ]
    open_ = sorted(
        (
            (value, c)
            for c in free
            if c.team in lines.games
            and not lines.started(c.team, now)
            and (value := lines.points(c.team)) is not None
        ),
        key=lambda h: (-h[0], h[1].player_id),
    )
    out: list[Pick] = []
    # The weakest spot gets the best free one.
    for starter in reversed(starters):
        if not open_:
            break
        value, current = (0.0, None) if starter is None else starter
        if value is None or (
            current is not None
            and (current.player_id in frozen or lines.started(current.team, now))
        ):
            continue
        if open_[0][0] - value < MIN_EDGE:
            continue
        best_value, best = open_.pop(0)
        drop = spare.pop().player_id if spare else None
        if drop is None and current is not None:
            drop = current.player_id
        out.append(
            Pick(
                best.player_id,
                best_value,
                None if current is None else current.player_id,
                value,
                drop,
            )
        )
    return out


# ----------------------------------------------------------------------- source


class LinesError(Exception):
    """The schedule file couldn't be read or wasn't usable."""


_VENUE_COLUMNS = ("stadium_id", "stadium", "roof", "location")


class Keep(Protocol):
    """Where the last good file is kept between starts (``sessions.kept.KeptCopies``).
    Both calls block."""

    def save_schedule(self, rows: list[dict[str, str]], fetched_at: datetime) -> None: ...

    def load_schedule(self) -> tuple[list[dict[str, str]], datetime] | None: ...


Current = Callable[[], Awaitable[tuple[int, int] | None]]
"""Sleeper's ``(season, week)`` of the NFL's regular season, ``None`` outside it."""


@dataclass(frozen=True)
class _Kept:
    rows: list[dict[str, str]]
    read_at: datetime
    modified: datetime | None
    at: float


_COLUMNS = (
    "season",
    "week",
    "gameday",
    "gametime",
    "away_team",
    "home_team",
    "spread_line",
    "total_line",
)


def _rows(body: bytes) -> list[dict[str, str]]:
    """The file's rows, only the columns used."""
    try:
        reader = csv.DictReader(io.StringIO(body.decode("utf-8"), newline=""))
        missing = set(_COLUMNS) - set(reader.fieldnames or ())
        if missing:
            raise LinesError(f"the schedule file lacks columns {sorted(missing)}")
        return [
            {
                **{k: row[k] for k in _COLUMNS},
                # For the week-18 settled seeds, which do without them.
                "result": row.get("result") or "",
                # For the NFL standings and the playoff bracket (lineups/nfl_standings.py,
                # lineups/nfl_bracket.py).
                "away_score": row.get("away_score") or "",
                "home_score": row.get("home_score") or "",
                "game_type": row.get("game_type") or "REG",
                # For the rain rule (lineups/rain.py), which does without them.
                **{k: row.get(k) or "" for k in _VENUE_COLUMNS},
            }
            for row in reader
        ]
    except (UnicodeDecodeError, csv.Error) as exc:
        raise LinesError(f"the schedule file is damaged: {exc}") from exc


@dataclass(frozen=True)
class Slate:
    """One week's kickoffs."""

    season: int
    week: int
    kickoffs: Mapping[str, datetime]
    """By team code; a team that isn't listed has no game."""
    venues: Mapping[str, Venue] = field(default_factory=dict)
    """By team code, where the file says where the game is."""


def near_weeks(rows: Iterable[Mapping[str, str]], now: datetime) -> list[tuple[int, int]]:
    """The ``(season, week)`` of each regular week with a game close to ``now``."""
    found: set[tuple[int, int]] = set()
    for row in rows:
        kickoff = kickoff_of(row.get("gameday") or "", row.get("gametime") or "")
        year, number = row.get("season") or "", row.get("week") or ""
        if kickoff is None or not year.isdecimal() or not number.isdecimal():
            continue
        if row.get("game_type", "REG") == "REG" and -TIMES_BACK <= kickoff - now <= TIMES_AHEAD:
            found.add((int(year), int(number)))
    return sorted(found)


def retimed(
    rows: list[dict[str, str]], moved: Mapping[tuple[int, int], Mapping[Matchup, datetime]]
) -> list[dict[str, str]]:
    """``rows`` with the kickoff of each game in ``moved`` (by season and week)."""
    weeks = {(str(season), str(week)): times for (season, week), times in moved.items()}
    out: list[dict[str, str]] = []
    for row in rows:
        times = weeks.get((row.get("season") or "", row.get("week") or ""))
        if times:
            away, home = team_code(row.get("away_team")), team_code(row.get("home_team"))
            new = None if away is None or home is None else times.get((away, home))
            old = kickoff_of(row.get("gameday") or "", row.get("gametime") or "")
            if new is not None and old is not None and abs(new - old) <= FURTHEST_MOVE:
                local = new.astimezone(EASTERN)
                row = {**row, "gameday": f"{local:%Y-%m-%d}", "gametime": f"{local:%H:%M}"}
            if (away, home) in getattr(times, "postponed", ()):
                row = {**row, "postponed": "1"}
        out.append(row)
    return out


def next_slate(rows: Iterable[Mapping[str, str]], now: datetime) -> Slate | None:
    """The kickoffs of the week holding the first regular-season game still to start."""
    games: list[tuple[datetime, int, int, str | None, str | None, Venue | None]] = []
    for row in rows:
        kickoff = kickoff_of(row.get("gameday") or "", row.get("gametime") or "")
        year, number = row.get("season") or "", row.get("week") or ""
        if kickoff is None or not year.isdecimal() or not number.isdecimal():
            continue
        if row.get("game_type", "REG") != "REG":
            continue
        home, away = team_code(row.get("home_team")), team_code(row.get("away_team"))
        games.append((kickoff, int(year), int(number), home, away, _venue(row)))
    ahead = [g for g in games if g[0] > now]
    if not ahead:
        return None
    _, season, week, _, _, _ = min(ahead, key=lambda g: g[0])
    kickoffs = {
        team: kickoff
        for kickoff, s, w, home, away, _ in games
        if (s, w) == (season, week)
        for team in (home, away)
        if team is not None
    }
    venues = {
        team: venue
        for _, s, w, home, away, venue in games
        if (s, w) == (season, week) and venue is not None
        for team in (home, away)
        if team is not None
    }
    return Slate(season, week, kickoffs, venues)


def ended_slate(rows: Iterable[Mapping[str, str]], now: datetime) -> Slate | None:
    """Once the last regular-season game has begun, :func:`next_slate` has no week to give,
    yet that week's final scores and recap are still to come. This is the empty week after
    it, for :data:`JUST_ENDED`; ``None`` while a game is still to start, and later."""
    last: tuple[datetime, int, int] | None = None
    for row in rows:
        kickoff = kickoff_of(row.get("gameday") or "", row.get("gametime") or "")
        year, number = row.get("season") or "", row.get("week") or ""
        if kickoff is None or not year.isdecimal() or not number.isdecimal():
            continue
        if row.get("game_type", "REG") != "REG":
            continue
        if kickoff > now:
            return None
        if last is None or kickoff > last[0]:
            last = (kickoff, int(year), int(number))
    if last is None or now - last[0] > JUST_ENDED:
        return None
    return Slate(last[1], last[2] + 1, {})


class GameLines:
    """The season's games and this week's betting lines, read from nflverse and kept a
    few hours."""

    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        timeout: float = FETCH_SECONDS,
        resting: RestWatch | None = None,
        times: KickoffTimes | None = None,
        keep: Keep | None = None,
        current: Current | None = None,
        fallback: bool = True,
    ) -> None:
        """``times``: newer kickoff times than the file's (``None``: the file's).
        ``keep``: where the last good file is saved, and loaded from at the first need
        (a restart while the source is down). ``current``: Sleeper's season and week, for
        the week's kickoffs from ``times`` alone when there is no file and no copy."""
        self._times = times
        self._keep = keep
        self._current = current
        self._fallback = fallback
        self._loaded = keep is None
        self.status = ReadStatus(clock, source=outside.SCHEDULE)
        """Whether the file's last read worked (``/healthz``)."""
        self._warned: float | None = None
        self._sleeper: dict[object, tuple[float, Any]] = {}
        """What Sleeper's feed last said with no file to go by, by what was asked (a
        week, or ``"current"``): kept :data:`TTL_SECONDS`, a failure :data:`FEED_RETRY_SECONDS`,
        so a page never waits on a feed that is down."""
        self._moved: dict[tuple[int, int], tuple[float, Mapping[Matchup, datetime]]] = {}
        """By season and week: when read (monotonic) and the times."""
        self._times_due = -math.inf
        self._times_lock = asyncio.Lock()
        self._retimed: tuple[_Kept, _Kept] | None = None
        self._resting = resting or RestWatch()
        self._client = client
        self._monotonic = monotonic
        self._clock = clock
        self._timeout = timeout
        self._kept: _Kept | None = None
        self._failed: float | None = None
        self._lock = asyncio.Lock()

    def now(self) -> datetime:
        return self._clock()

    async def week(self, season: int, week: int) -> WeekLines | None:
        """The week's games, or ``None`` when no fresh copy of them can be had."""
        kept = await self._fresh(KEEP_SECONDS)
        if kept is None:
            return await self._sleeper_week(season, week)
        games = await asyncio.to_thread(parse_week, kept.rows, season, week)
        if self._monotonic() - kept.at >= STALE_SECONDS:  # old lines are never used
            games = {t: replace(g, spread=None, total=None) for t, g in games.items()}
        return WeekLines(games, kept.read_at) if games else None

    async def pairs(self, season: int, week: int) -> list[tuple[str, str, datetime]]:
        """The week's games as ``(away, home, kickoff)``; empty when the schedule can't
        be had."""
        kept = await self._fresh(KEEP_SECONDS)
        if kept is None:
            found = await self._sleeper_times(season, week)
            return [(away, home, at) for (away, home), at in (found or {}).items()]
        return await asyncio.to_thread(parse_pairs, kept.rows, season, week)

    async def season_games(self, season: int) -> list[ScheduledGame]:
        """The season's games with their lines and results; empty when the schedule
        can't be had."""
        kept = await self._fresh(KEEP_SECONDS)
        if kept is None:
            return []
        return await asyncio.to_thread(parse_games, kept.rows, season)

    async def rows(self) -> list[dict[str, str]] | None:
        """Every season's games as the file has them; ``None`` when it can't be had."""
        kept = await self._fresh(KEEP_SECONDS)
        return None if kept is None else kept.rows

    async def upcoming(self) -> Slate | None:
        """The week with the next game to start (``None``: no schedule, or the season
        is over)."""
        kept = await self._fresh(KEEP_SECONDS)
        if kept is None:
            return await self._sleeper_slate()
        return await asyncio.to_thread(next_slate, kept.rows, self._clock())

    async def ended(self) -> Slate | None:
        """The empty week after the season's last, just after it (:func:`ended_slate`).
        ``None`` too with no schedule file or copy."""
        kept = await self._fresh(KEEP_SECONDS)
        if kept is None:
            return None
        return await asyncio.to_thread(ended_slate, kept.rows, self._clock())

    async def settled_clubs(self, season: int) -> frozenset[str] | None:
        """The clubs whose seed is settled before week 18, if worked out yet (the work
        is started in the background)."""
        kept = await self._fresh(KEEP_SECONDS)
        return None if kept is None else self._resting.latest(season, kept.rows)

    async def byes(self, season: int) -> Mapping[str, int] | None:
        """Each team's bye week that season, or ``None`` when the schedule can't be
        had (:meth:`week`'s limits)."""
        kept = await self._fresh(KEEP_SECONDS)
        if kept is None:
            return None
        return await asyncio.to_thread(parse_byes, kept.rows, season) or None

    async def season(self, season: int) -> Season | None:
        """Each club's whole season (:func:`parse_season`); ``None`` when the schedule
        can't be had."""
        kept = await self._fresh(KEEP_SECONDS)
        if kept is None:
            return None
        return await asyncio.to_thread(parse_season, kept.rows, season)

    async def results(self, season: int) -> list[dict[str, str]] | None:
        """The season's rows with their scores; ``None`` when the schedule can't be had."""
        kept = await self._fresh(KEEP_SECONDS)
        if kept is None:
            return None
        wanted = str(season)
        return [row for row in kept.rows if row.get("season") == wanted]

    async def _fresh(self, limit: float = STALE_SECONDS) -> _Kept | None:
        """The file as last read (or kept: ``limit`` seconds at most), unless the source
        stopped republishing it."""
        kept = await self._read(limit)
        if kept is None:
            return None
        if kept.modified is not None and self._clock() - kept.modified > MAX_FILE_AGE:
            return None
        return await self._checked(kept)

    async def _checked(self, kept: _Kept) -> _Kept:
        """``kept`` with Sleeper's kickoff times for the weeks around now."""
        if self._times is None:
            return kept
        async with self._times_lock:
            if self._monotonic() >= self._times_due:
                weeks = near_weeks(kept.rows, self._clock())
                reads = (asyncio.wait_for(self._times(*w), TIMES_SECONDS) for w in weeks)
                found = await asyncio.gather(*reads, return_exceptions=True)
                wait = TTL_SECONDS
                for week, times in zip(weeks, found, strict=True):
                    if isinstance(times, BaseException):
                        log.warning("kickoff times not read: %s", type(times).__name__)
                        wait = RETRY_SECONDS
                    else:
                        self._moved[week] = (self._monotonic(), times)
                oldest = self._monotonic() - TIMES_STALE_SECONDS
                self._moved = {w: kept_ for w, kept_ in self._moved.items() if kept_[0] > oldest}
                self._times_due = self._monotonic() + wait
                self._retimed = None
            if self._retimed is None or self._retimed[0] is not kept:
                moved = {week: times for week, (_, times) in self._moved.items()}
                rows = await asyncio.to_thread(retimed, kept.rows, moved)
                self._retimed = (kept, replace(kept, rows=rows))
            return self._retimed[1]

    async def _read(self, limit: float = STALE_SECONDS) -> _Kept | None:
        async with self._lock:
            if self._kept is None and not self._loaded:
                self._loaded = True
                self._kept = await self._from_disk()
            kept = self._kept
            age = None if kept is None else self._monotonic() - kept.at
            if age is not None and age < TTL_SECONDS:
                return kept
            usable = kept if age is not None and age < limit else None
            if self._failed is not None and self._monotonic() - self._failed < RETRY_SECONDS:
                return usable
            try:
                fresh = await asyncio.wait_for(self._fetch(), self._timeout)
            except (LinesError, httpx.HTTPError, TimeoutError) as exc:
                log.warning("betting lines not read: %s", type(exc).__name__)
                self._failed = self._monotonic()
                self.status.bad()
                return usable
            self._failed = None
            self._kept = fresh
            self.status.good()
            await self._to_disk(fresh)
            return fresh

    async def _from_disk(self) -> _Kept | None:
        """The copy saved by an earlier run, if it is whole and not over a week old. It
        counts as read when it was, so the file is tried again at once."""
        if self._keep is None:
            return None
        try:
            found = await asyncio.to_thread(self._keep.load_schedule)
        except Exception as exc:  # a damaged copy never stops the server
            log.warning("the saved schedule could not be read (%s)", type(exc).__name__)
            return None
        if found is None:
            return None
        rows, read_at = found
        age = max(0.0, (self._clock() - read_at).total_seconds())
        if age >= KEEP_SECONDS:
            return None
        if "home_score" not in rows[0]:  # saved before the scores were kept: read again
            age = max(age, float(TTL_SECONDS))
        return _Kept(rows, read_at, None, self._monotonic() - age)

    async def _to_disk(self, kept: _Kept) -> None:
        if self._keep is None:
            return
        try:
            await asyncio.to_thread(self._keep.save_schedule, kept.rows, kept.read_at)
        except Exception as exc:  # an extra: the read itself worked
            log.warning("the schedule could not be saved (%s)", type(exc).__name__)

    async def _asked[T](self, key: object, ask: Callable[[], Awaitable[T]]) -> T | None:
        """``ask()`` for the Sleeper fallback, once in a while, never raising."""
        held = self._sleeper.get(key)
        if held is not None:
            at, value = held
            if self._monotonic() - at < (FEED_RETRY_SECONDS if value is None else TTL_SECONDS):
                return value  # type: ignore[no-any-return]
        try:
            value = await asyncio.wait_for(ask(), TIMES_SECONDS)
        except Exception as exc:  # the feed is an extra
            log.warning("Sleeper's feed not read: %s", type(exc).__name__)
            value = None
        self._sleeper[key] = (self._monotonic(), value)
        return value  # type: ignore[no-any-return]

    async def _sleeper_times(self, season: int, week: int) -> Mapping[Matchup, datetime] | None:
        """The week's games as Sleeper has them (no file to start from), or ``None``."""
        if self._times is None or not self._fallback:
            return None
        times = self._times
        found = await self._asked((season, week), lambda: times(season, week))
        return found if found is not None and len(found) >= MIN_GAMES else None

    async def _sleeper_week(self, season: int, week: int) -> WeekLines | None:
        """No file and no copy: Sleeper's kickoffs, with no lines and no venues."""
        found = await self._sleeper_times(season, week)
        if found is None:
            self._nothing()
            return None
        games: dict[str, Game] = {}
        for (away, home), kickoff in found.items():
            off = (away, home) in getattr(found, "postponed", ())
            games[away] = Game(None, None, False, kickoff, postponed=off, opponent=home)
            games[home] = Game(None, None, True, kickoff, postponed=off, opponent=away)
        return WeekLines(games, self._clock())

    async def _sleeper_slate(self) -> Slate | None:
        """No file and no copy: the week with the next game from Sleeper's kickoffs."""
        if self._current is None or not self._fallback:
            self._nothing()
            return None
        now_week = await self._asked("current", self._current)
        if now_week is None:
            self._nothing()
            return None
        season, first = now_week
        for week in (first, first + 1):
            found = await self._sleeper_times(season, week) if week in REGULAR_WEEKS else None
            if found and max(found.values()) > self._clock():
                kickoffs = {t: k for (away, home), k in found.items() for t in (away, home)}
                return Slate(season, week, kickoffs)
        self._nothing()
        return None

    def _nothing(self) -> None:
        """Nothing gives the week's games: one warning a day, and ``/healthz`` says it."""
        self.status.bad()
        if self._warned is None or self._monotonic() - self._warned >= WARN_SECONDS:
            self._warned = self._monotonic()
            log.warning("no schedule: the file, its saved copy and Sleeper's feed all failed")
        return None

    async def _fetch(self) -> _Kept:
        client = self._client or httpx.AsyncClient(timeout=self._timeout)
        try:
            async with client.stream("GET", SOURCE_URL, follow_redirects=True) as response:
                if response.status_code != 200:
                    raise LinesError(f"status {response.status_code}")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise LinesError("the schedule file is too large")
                modified = _http_date(response.headers.get("last-modified"))
        finally:
            if self._client is None:
                await client.aclose()
        rows = await asyncio.to_thread(_rows, bytes(body))
        return _Kept(rows, self._clock(), modified, self._monotonic())


def _http_date(text: str | None) -> datetime | None:
    if text is None:
        return None
    try:
        when = parsedate_to_datetime(text)
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)
