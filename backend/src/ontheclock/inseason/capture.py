"""One capture run: read Sleeper's NFL calendar, then whatever is due of the weekly
projections, season projections, player status list, trending adds and drops and
player lines, and keep each in the :class:`~ontheclock.inseason.store.CaptureStore`.

**What is due** follows Sleeper's own calendar (``/state/nfl``):

* preseason (``pre``): week 1's projections, the season projections, players, trending;
* regular season: this week's projections (every :attr:`Gaps.this_week`) and next
  week's (every :attr:`Gaps.next_week`), plus the rest as in preseason;
* **later weeks** (in season, this week + 2 to 18; in preseason, 2 to 18): Sleeper
  projects every week left and rewrites them until kickoff. Each is read every
  :attr:`Gaps.later_weeks`, and again from Wednesday 00:00 UTC (:func:`claims_eve`),
  at most :data:`LATER_WEEKS_PER_RUN` a run, oldest copy first. Once the store is
  :data:`LATER_WEEKS_THIN_SHARE` full, only the first copy of each in every NFL week;
* **player lines** (regular season only): the open over/under prices Sleeper shows on
  single players. Every :attr:`Gaps.lines`; every :attr:`Gaps.lines_game_day` from
  :data:`GAME_DAY_HOURS` Eastern on a day the week has a kickoff. From
  :data:`LATER_WEEKS_THIN_SHARE` of the store's limit only every :attr:`Gaps.lines`, and
  none from :data:`LINES_STOP_SHARE`, so they can't fill it. The endpoint is
  unpublished: a failure or a new shape is logged and nothing else is affected;
* **ESPN's analysts' own ranks** (``espn-rankers``, :func:`rankers_job`): once a day from
  1 August until the season's first kickoff (10 September if the schedule can't be read),
  whatever Sleeper's calendar says. The lists are wiped by ESPN when the next season
  starts. A failure of this kind is logged and never makes the health ``late`` or
  touches another kind;
* anything else (``post``, ``off``): only the calendar itself, except from 1 August to
  7 September (:data:`PRESEASON_WINDOW`) while the calendar has not yet turned to this
  year's ``pre`` or ``regular``: then this calendar year's season projections are saved
  daily as in spring, and a calendar that can't be read does not stop that. The 2027
  tests stand on the August copies, which can't be fetched later.

**Spring** (1 April to 31 July, :data:`SPRING_WINDOW`): dynasty drafts are held then,
so the coming season's projections are saved once a week, whatever Sleeper's calendar
says (it may still name the season before). Nothing else is fetched.

**Guards** (it runs unattended, on the live server):

* outside the date window (default 1 August to 15 February) and the spring one nothing
  is fetched;
* each kind is fetched at most once per its gap, so a run that fires twice costs
  nothing; a failed fetch writes nothing, so the next run (an hour later on the server)
  tries again, on top of the client's own retries;
* every fetch has a time limit, and one failing does not stop the others;
* every payload is checked for its shape and a sane size, and trimmed to what a
  waiver backtest can use (projection rows with points; fantasy players' status
  fields), before it is kept. In spring, rows with a place on a dynasty list are kept
  too: the next season has lists before it has points.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any, Literal, Protocol
from zoneinfo import ZoneInfo

from ontheclock.adapters.epoch import from_epoch_ms
from ontheclock.adapters.espn.rankers import parse as parse_rankers
from ontheclock.adapters.sleeper.projections import MAX_ROWS
from ontheclock.adapters.sleeper.snapshots import in_window
from ontheclock.ffc import snapshot as ffc
from ontheclock.inseason.store import CaptureError, CaptureStore, Kind, utc

DEFAULT_WINDOW = ("08-01", "02-15")
SPRING_WINDOW = ("04-01", "07-31")
"""When the coming season's projections are saved weekly, for dynasty drafts."""
PRESEASON_WINDOW = ("08-01", "09-07")
"""Until Sleeper's calendar says ``pre`` or ``regular`` for this year, this year's season
projections are saved daily, whatever the calendar says (:func:`capture_once`)."""
RANKERS_WINDOW_START = (8, 1)
RANKERS_LAST_LOOK = (9, 20)
"""After this day the schedule isn't even asked: no season starts later."""
PRICES_WINDOW = ("07-01", "09-15")
"""When Fantasy Football Calculator's draft prices are kept daily (issue #955). It keeps one
window a year, so the prices of the days before the season are gone unless saved then."""
PRICES_RETRY = timedelta(hours=6)
"""A read that kept nothing is not asked again sooner: the site asks not to be called often."""
RANKERS_LAST_DAY = (9, 10)
"""Without a schedule, the last day ESPN's analysts' ranks are read."""
DYNASTY_LISTS = ("adp_dynasty_ppr", "adp_dynasty_2qb")
UNLISTED = 999
"""Sleeper's place for a player who is not on a draft list."""
FETCH_TIMEOUT_SECONDS = 120.0
MIN_PROJECTED_ROWS = 100
"""A week has about 500 players with projected points (fewer in bye weeks). Fewer than
this is a broken or partial answer, and is not kept."""
MIN_PLAYERS = 500
"""Sleeper lists about 2,000 rostered fantasy players."""
TRENDING_LIMIT = 100
TRENDING_LOOKBACK_HOURS = 24
LAST_REGULAR_WEEK = 18
LATER_WEEKS_PER_RUN = 6
"""Reads of later weeks in one run, so a run never makes 16 calls at once."""
CLAIMS_WEEKDAY = 2
"""Wednesday. From 00:00 UTC (Tuesday evening in the US) every later week is read again,
so the record holds what a manager saw when that week's waiver claims ran."""
LATER_WEEKS_THIN_SHARE = 0.75
"""From this share of the size limit, later weeks are kept once per NFL week, to leave
the room for this week's and next week's."""
EASTERN = ZoneInfo("America/New_York")
GAME_DAY_HOURS = range(9, 22)
"""Eastern hours (9 AM up to the 9 PM hour) in which lines are read hourly on game days."""
USUAL_GAME_DAYS = frozenset({3, 6, 0})
"""Thursday, Sunday, Monday: the game days assumed when the schedule can't be had."""
SCHEDULE_TIMEOUT_SECONDS = 30.0
GAP_SLACK = timedelta(minutes=10)
"""The loop sleeps an hour between runs, but a run doesn't reach each job at the same
second every time: without this an hourly read would be skipped now and then."""
LINES_STOP_SHARE = 0.9
"""Below the health check's "full" (95%): lines alone never turn it red."""
MAX_LINES = 100_000
"""Sleeper's list holds every sport: about 2,400 lines in December 2026."""
SEASON_TYPES = ("pre", "regular", "post", "off")
FANTASY_POSITIONS = frozenset({"QB", "RB", "WR", "TE", "K", "DEF"})
PLAYER_FIELDS = (
    "first_name",
    "last_name",
    "position",
    "fantasy_positions",
    "team",
    "status",
    "active",
    "injury_status",
    "injury_body_part",
    "injury_notes",
    "injury_start_date",
    "practice_participation",
    "practice_description",
    "depth_chart_position",
    "depth_chart_order",
    "news_updated",
    "years_exp",
)
"""What is kept of each player: roster, injury and depth-chart status. Sleeper's list
holds much more (ids at other sites, college, height...), none of which changes in
season."""

Status = Literal["saved", "unchanged", "too soon", "outside window", "failed"]

RankersFetch = Callable[[int], Awaitable[bytes]]
"""season -> ESPN's answer with each analyst's ranks (raises on any failure)."""

Kickoffs = Callable[[int, int], Awaitable[Collection[datetime]]]
"""(season, week) -> the week's kickoff times; empty when the schedule isn't known."""


class Reader(Protocol):
    async def get_raw_nfl_state(self) -> Any: ...
    async def get_raw_week_projections(self, season: str, week: int) -> Any: ...
    async def get_raw_season_projections(self, season: str) -> Any: ...
    async def get_raw_players(self) -> Any: ...
    async def get_raw_trending(
        self, kind: str, *, lookback_hours: int = 24, limit: int = 100
    ) -> Any: ...
    async def get_raw_lines(self) -> Any: ...


@dataclass(frozen=True)
class Gaps:
    """How long after a capture the same thing is fetched again."""

    state: timedelta = timedelta(hours=6)
    """The calendar is read on every run; it is *kept* this often, or when it changes."""
    this_week: timedelta = timedelta(hours=8)
    next_week: timedelta = timedelta(hours=23)
    later_weeks: timedelta = timedelta(hours=47)
    season: timedelta = timedelta(hours=23)
    players: timedelta = timedelta(hours=23)
    """Sleeper asks that its player list be read at most once a day."""
    trending: timedelta = timedelta(hours=8)
    spring_season: timedelta = timedelta(days=7)
    lines: timedelta = timedelta(hours=4)
    lines_game_day: timedelta = timedelta(hours=1)
    rankers: timedelta = timedelta(hours=23)


@dataclass(frozen=True)
class Outcome:
    kind: str
    key: str
    status: Status
    detail: str = ""

    def line(self) -> str:
        what = f"{self.kind} {self.key}".strip()
        return f"{what}: {self.status}" + (f" ({self.detail})" if self.detail else "")


@dataclass(frozen=True)
class Checked:
    """A payload that passed its checks, trimmed, ready to keep."""

    payload: Any
    rows: int
    latest_update: datetime | None = None
    info: str = ""


@dataclass(frozen=True)
class NflState:
    season: str
    season_type: str
    week: int

    @property
    def info(self) -> str:
        return f"{self.season} {self.season_type} {self.week}"

    @classmethod
    def from_info(cls, info: str) -> NflState | None:
        parts = info.split()
        if len(parts) != 3 or not parts[2].isdecimal() or len(parts[2]) > 4:
            return None
        return cls(parts[0], parts[1], int(parts[2]))


# ----------------------------------------------------------------- the checks


def check_state(raw: Any) -> tuple[NflState, Checked]:
    if not isinstance(raw, dict) or len(raw) > 40:
        raise CaptureError("the NFL state is not a small object")
    season, season_type, week = raw.get("season"), raw.get("season_type"), raw.get("week")
    if not (isinstance(season, str) and len(season) == 4 and season.isdecimal()):
        raise CaptureError(f"the NFL state has no season ({season!r})")
    if season_type not in SEASON_TYPES:
        raise CaptureError(f"unknown season type {season_type!r}")
    if not isinstance(week, int) or isinstance(week, bool) or not 0 <= week <= 25:
        raise CaptureError(f"the NFL state has no week ({week!r})")
    if not all(isinstance(value, str | int | float | bool | None) for value in raw.values()):
        raise CaptureError("the NFL state holds more than plain values")
    state = NflState(season, season_type, week)
    return state, Checked(raw, rows=1, info=state.info)


def _row_ok(row: Any) -> bool:
    return (
        isinstance(row, dict)
        and isinstance(row.get("player_id"), str)
        and 0 < len(row["player_id"]) <= 40
        and isinstance(row.get("stats"), dict)
    )


def _projected(row: dict[str, Any]) -> bool:
    points = row["stats"].get("pts_ppr")
    return isinstance(points, int | float) and not isinstance(points, bool)


def _listed(row: dict[str, Any]) -> bool:
    return any(
        isinstance(place := row["stats"].get(field), int | float)
        and not isinstance(place, bool)
        and 0 < place < UNLISTED
        for field in DYNASTY_LISTS
    )


def check_projections(
    raw: Any, season: str, week: int | None, *, keep_listed: bool = False
) -> Checked:
    """Keep the rows with projected points (the rest are all zeros), as Sleeper sent
    them: each row's ``player`` holds the injury status at the time, which is the point.
    ``keep_listed``: keep players with a place on a dynasty list too."""
    if not isinstance(raw, list):
        raise CaptureError(f"expected a list of rows, got {type(raw).__name__}")
    if len(raw) > MAX_ROWS:
        raise CaptureError(f"{len(raw)} rows (at most {MAX_ROWS})")
    if not all(_row_ok(row) for row in raw):
        raise CaptureError("not projection rows")
    kept = [row for row in raw if _projected(row) or (keep_listed and _listed(row))]
    if len(kept) < MIN_PROJECTED_ROWS:
        what = "projected points or a dynasty place" if keep_listed else "projected points"
        raise CaptureError(f"only {len(kept)} rows with {what}")
    if any(str(row.get("season", season)) != season for row in kept):
        raise CaptureError(f"rows for another season than {season}")
    if week is not None and any(row.get("week", week) != week for row in kept):
        raise CaptureError(f"rows for another week than {week}")
    stamps = [
        stamp
        for row in kept
        for stamp in (row.get("updated_at"), row.get("last_modified"))
        if isinstance(stamp, int) and not isinstance(stamp, bool)
    ]
    return Checked(kept, rows=len(kept), latest_update=from_epoch_ms(max(stamps, default=None)))


def _fantasy(player: dict[str, Any]) -> bool:
    positions = player.get("fantasy_positions")
    position = player.get("position")
    listed = set(positions) if isinstance(positions, list) else set()
    if isinstance(position, str):
        listed.add(position)
    return bool(listed & FANTASY_POSITIONS) and bool(player.get("team") or player.get("active"))


def check_players(raw: Any) -> Checked:
    """Fantasy-position players on a team (or marked active), status fields only."""
    if not isinstance(raw, dict):
        raise CaptureError(f"expected the player list, got {type(raw).__name__}")
    kept = {
        player_id: {field: player.get(field) for field in PLAYER_FIELDS}
        for player_id, player in raw.items()
        if isinstance(player_id, str) and isinstance(player, dict) and _fantasy(player)
    }
    if len(kept) < MIN_PLAYERS:
        raise CaptureError(f"only {len(kept)} fantasy players")
    stamps = [
        stamp
        for player in kept.values()
        if isinstance(stamp := player.get("news_updated"), int) and not isinstance(stamp, bool)
    ]
    return Checked(
        dict(sorted(kept.items())),
        rows=len(kept),
        latest_update=from_epoch_ms(max(stamps, default=None)),
    )


def check_trending(raw: Any) -> Checked:
    if not isinstance(raw, list) or len(raw) > TRENDING_LIMIT:
        raise CaptureError("not a trending list")
    for row in raw:
        if not (
            isinstance(row, dict)
            and isinstance(row.get("player_id"), str)
            and isinstance(row.get("count"), int)
            and not isinstance(row.get("count"), bool)
        ):
            raise CaptureError("not a trending list")
    return Checked(raw, rows=len(raw), info=f"{TRENDING_LOOKBACK_HOURS}h")


def _text(value: Any, limit: int = 60) -> bool:
    return isinstance(value, str) and 0 < len(value) <= limit


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _outcome(option: Any) -> dict[str, Any] | None:
    if not isinstance(option, dict):
        return None
    outcome, value = option.get("outcome"), option.get("outcome_value")
    payout = option.get("payout_multiplier")
    if not (_text(outcome) and _number(value) and (_number(payout) or _text(payout, 20))):
        return None
    return {"outcome": outcome, "outcome_value": value, "payout_multiplier": payout}


def _line(row: dict[str, Any], options: list[Any]) -> dict[str, Any] | None:
    """One line trimmed to what is kept, or ``None`` if a field is missing or odd."""
    player_id, stamp = row.get("subject_id"), row.get("updated_at")
    if not _text(player_id, 40):
        return None
    if not isinstance(stamp, int) or isinstance(stamp, bool) or not 0 < stamp < 10**14:
        return None
    fields = ("game_id", "wager_type", "line_type", "game_status")
    if not all(_text(row.get(field)) for field in fields):
        return None
    outcomes = [_outcome(option) for option in options]
    if None in outcomes:
        return None
    status = row.get("status")
    return {
        "player_id": player_id,
        **{field: row[field] for field in fields},
        "status": status if _text(status) else None,
        "updated_at": stamp,
        "options": sorted((o for o in outcomes if o is not None), key=lambda o: o["outcome"]),
    }


def check_lines(raw: Any) -> Checked:
    """The NFL lines of Sleeper's list (every sport's), each cut to player, game, what is
    bet on and the prices. A line missing a field is left out and counted."""
    if not isinstance(raw, list):
        raise CaptureError(f"expected a list of lines, got {type(raw).__name__}")
    if len(raw) > MAX_LINES:
        raise CaptureError(f"{len(raw)} lines (at most {MAX_LINES})")
    kept: list[dict[str, Any]] = []
    skipped = 0
    for row in raw:
        if not isinstance(row, dict):
            continue
        options = row.get("options")
        options = options if isinstance(options, list) else []
        nfl = [o for o in options if isinstance(o, dict) and o.get("sport") == "nfl"]
        if not nfl and not (row.get("sport") == "nfl" and not options):
            continue
        line = _line(row, nfl) if 0 < len(nfl) <= 10 else None
        if line is None:
            skipped += 1
        else:
            kept.append(line)
    if not kept:
        raise CaptureError(f"no usable NFL lines ({skipped} skipped)")
    kept.sort(key=lambda x: (x["game_id"], x["player_id"], x["wager_type"], x["line_type"], str(x)))
    return Checked(
        kept,
        rows=len(kept),
        latest_update=from_epoch_ms(max(line["updated_at"] for line in kept)),
        info=f"{skipped} skipped" if skipped else "",
    )


def check_rankers(raw: Any) -> Checked:
    """ESPN's answer (bytes) cut to each player's id, position and pre-season rank
    entries; raises if the shape is wrong or too few analysts rank enough players."""
    if not isinstance(raw, bytes | bytearray):
        raise CaptureError("expected ESPN's answer as bytes")
    try:
        players, info = parse_rankers(bytes(raw))
    except ValueError as exc:  # includes bad JSON
        raise CaptureError(str(exc)) from exc
    return Checked(players, rows=len(players), info=info)


# -------------------------------------------------------------------- the run


@dataclass(frozen=True)
class Job:
    kind: Kind
    key: str
    gap: timedelta
    fetch: Callable[[], Awaitable[Any]]
    check: Callable[[Any], Checked]


def jobs_for(state: NflState, reader: Reader, gaps: Gaps) -> list[Job]:
    """What a run fetches, given Sleeper's calendar."""
    season = state.season
    if state.season_type == "pre":
        weeks = [(1, gaps.this_week)]
    elif state.season_type == "regular":
        now = min(max(1, state.week), LAST_REGULAR_WEEK)
        weeks = [(now, gaps.this_week)]
        if now < LAST_REGULAR_WEEK:
            weeks.append((now + 1, gaps.next_week))
    else:
        return []
    found = [_week_job(reader, season, week, gap) for week, gap in weeks]
    found.append(
        Job(
            "season-projections",
            season,
            gaps.season,
            partial(reader.get_raw_season_projections, season),
            partial(check_projections, season=season, week=None),
        )
    )
    found.append(Job("players", "nfl", gaps.players, reader.get_raw_players, check_players))
    found.extend(_trending_job(reader, kind, gaps.trending) for kind in ("add", "drop"))
    return found


def later_weeks(state: NflState) -> range:
    """The weeks after next week (in preseason, after week 1) that Sleeper projects."""
    if state.season_type == "pre":
        return range(2, LAST_REGULAR_WEEK + 1)
    if state.season_type == "regular":
        now = min(max(1, state.week), LAST_REGULAR_WEEK)
        return range(now + 2, LAST_REGULAR_WEEK + 1)
    return range(0)


def claims_eve(now: datetime) -> datetime:
    """The newest Wednesday 00:00 UTC that is not after ``now``."""
    day = now.astimezone(UTC).date()
    day -= timedelta(days=(day.weekday() - CLAIMS_WEEKDAY) % 7)
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def later_jobs(
    state: NflState, reader: Reader, store: CaptureStore, gaps: Gaps, now: datetime
) -> tuple[list[Job], str]:
    """The later weeks this run reads, the longest without a copy first, and a note for
    the log if the store is filling up and they are being kept less often."""
    weeks = later_weeks(state)
    if not weeks:
        return [], ""
    note = ""
    week_began: datetime | None = None
    entries = store.entries()
    if store.stored_bytes() >= LATER_WEEKS_THIN_SHARE * store.max_bytes:
        note = (
            f"the store is over {LATER_WEEKS_THIN_SHARE:.0%} of its limit: "
            "keeping one copy of each later week per NFL week"
        )
        week_began = min(
            (c.taken_at for c in entries if c.kind == "state" and c.info == state.info),
            default=None,
        )
    newest: dict[str, datetime] = {}
    for capture in entries:
        if capture.kind == "week-projections":
            newest[capture.key] = max(capture.taken_at, newest.get(capture.key, capture.taken_at))
    eve = claims_eve(now)
    due: list[tuple[datetime, int, timedelta]] = []
    for week in weeks:
        last = newest.get(_week_key(state.season, week))
        gap = gaps.later_weeks
        if last is not None:
            if week_began is not None:
                if now - last < gap or last >= week_began:
                    continue
            elif last < eve:
                gap = timedelta()
            elif now - last < gap:
                continue
        due.append((last or datetime.min.replace(tzinfo=UTC), week, gap))
    return [
        _week_job(reader, state.season, week, gap)
        for _, week, gap in sorted(due)[:LATER_WEEKS_PER_RUN]
    ], note


def _week_key(season: str, week: int) -> str:
    return f"{season}/w{week:02d}"


def _week_job(reader: Reader, season: str, week: int, gap: timedelta) -> Job:
    return Job(
        "week-projections",
        _week_key(season, week),
        gap,
        partial(reader.get_raw_week_projections, season, week),
        partial(check_projections, season=season, week=week),
    )


def _trending_job(reader: Reader, kind: Literal["add", "drop"], gap: timedelta) -> Job:
    return Job(
        "trending-add" if kind == "add" else "trending-drop",
        f"{TRENDING_LOOKBACK_HOURS}h",
        gap,
        partial(
            reader.get_raw_trending,
            kind,
            lookback_hours=TRENDING_LOOKBACK_HOURS,
            limit=TRENDING_LIMIT,
        ),
        check_trending,
    )


def game_day(kickoffs: Collection[datetime], now: datetime) -> bool:
    """Is it, Eastern time, a day with a kickoff and an hour to read lines hourly?
    Without a schedule, the usual game days."""
    local = now.astimezone(EASTERN)
    if local.hour not in GAME_DAY_HOURS:
        return False
    if not kickoffs:
        return local.weekday() in USUAL_GAME_DAYS
    return any(kickoff.astimezone(EASTERN).date() == local.date() for kickoff in kickoffs)


async def lines_job(
    state: NflState,
    reader: Reader,
    store: CaptureStore,
    gaps: Gaps,
    now: datetime,
    kickoffs: Kickoffs | None,
) -> Job | Outcome | None:
    """The read of player lines this run may make; an outcome if the store is too full
    for it; ``None`` outside the regular season."""
    if state.season_type != "regular":
        return None
    week = min(max(1, state.week), LAST_REGULAR_WEEK)
    key = _week_key(state.season, week)
    share = await asyncio.to_thread(store.stored_bytes) / store.max_bytes
    if share >= LINES_STOP_SHARE:
        note = f"the store is over {LINES_STOP_SHARE:.0%} of its limit: not saving lines"
        return Outcome("player-lines", key, "too soon", note)
    gap = gaps.lines
    if share < LATER_WEEKS_THIN_SHARE:
        found: Collection[datetime] = ()
        if kickoffs is not None:
            try:
                found = await asyncio.wait_for(
                    kickoffs(int(state.season), week), SCHEDULE_TIMEOUT_SECONDS
                )
            except Exception:  # the schedule is another site's: assume the usual days
                found = ()
        if game_day(found, now):
            gap = gaps.lines_game_day
    return Job("player-lines", key, gap - GAP_SLACK, reader.get_raw_lines, check_lines)


def _spring_job(reader: Reader, season: str, gap: timedelta) -> Job:
    return Job(
        "season-projections",
        season,
        gap,
        partial(reader.get_raw_season_projections, season),
        partial(check_projections, season=season, week=None, keep_listed=True),
    )


def _now() -> datetime:
    return datetime.now(UTC)


async def _capture_sleeper(
    reader: Reader,
    store: CaptureStore,
    *,
    clock: Callable[[], datetime] = _now,
    window: tuple[str, str] | None = DEFAULT_WINDOW,
    gaps: Gaps | None = None,
    timeout_seconds: float = FETCH_TIMEOUT_SECONDS,
    kickoffs: Kickoffs | None = None,
) -> list[Outcome]:
    """Fetch and keep whatever is due. ``window=None`` ignores the date window. From
    April to July only the coming season's projections are due (:data:`SPRING_WINDOW`).
    ``clock`` gives the time each answer arrived, which is what the manifest records.
    ``kickoffs`` says which days lines are read hourly."""
    gaps = gaps or Gaps()
    start = utc(clock())
    spring = in_window(start.date(), SPRING_WINDOW)
    if not spring and window is not None and not in_window(start.date(), window):
        return [Outcome("all", "", "outside window", f"{window[0]} to {window[1]}")]
    with store.locked():
        if spring:
            # The season drafted for is this calendar year's, whatever Sleeper's
            # calendar still says, so it is not asked.
            job = _spring_job(reader, str(start.year), gaps.spring_season)
            return [await _run(job, store, clock, timeout_seconds)]
        preseason = in_window(start.date(), PRESEASON_WINDOW)
        try:
            raw = await asyncio.wait_for(reader.get_raw_nfl_state(), timeout_seconds)
            state, checked = check_state(raw)
        except Exception as exc:
            failure = Outcome("state", "nfl", "failed", _reason(exc, timeout_seconds))
            if not preseason:
                return [failure]
            # The calendar is not needed for this year's projections: save them anyway.
            job = _spring_job(reader, str(start.year), gaps.season)
            return [failure, await _run(job, store, clock, timeout_seconds)]
        outcomes = [await asyncio.to_thread(_keep_state, store, checked, clock, gaps)]
        if preseason and not (
            state.season == str(start.year) and state.season_type in ("pre", "regular")
        ):
            job = _spring_job(reader, str(start.year), gaps.season)
            outcomes.append(await _run(job, store, clock, timeout_seconds))
            return outcomes
        for job in jobs_for(state, reader, gaps):
            outcomes.append(await _run(job, store, clock, timeout_seconds))
        try:
            found = await lines_job(state, reader, store, gaps, utc(clock()), kickoffs)
        except (CaptureError, OSError) as exc:
            outcomes.append(Outcome("player-lines", "", "failed", str(exc)[:200]))
        else:
            if isinstance(found, Job):
                outcomes.append(await _run(found, store, clock, timeout_seconds))
            elif found is not None:
                outcomes.append(found)
        # Last, so that a slow Sleeper can't use up the run's time before the rest.
        try:
            later, note = await asyncio.to_thread(
                later_jobs, state, reader, store, gaps, utc(clock())
            )
        except (CaptureError, OSError) as exc:
            outcomes.append(Outcome("week-projections", "later", "failed", str(exc)[:200]))
        else:
            if note:
                outcomes.append(Outcome("week-projections", "later", "too soon", note))
            for job in later:
                outcomes.append(await _run(job, store, clock, timeout_seconds))
    return outcomes


def rankers_open(now: datetime, kickoffs: Collection[datetime] | None) -> bool:
    """Is ``now`` in the days ESPN's analysts' ranks are saved: from 1 August until the
    season's first kickoff, or without one until 10 September?"""
    day = (now.month, now.day)
    if day < RANKERS_WINDOW_START:
        return False
    if kickoffs:
        return now < min(kickoffs)
    return day <= RANKERS_LAST_DAY


async def rankers_outcome(
    fetch: RankersFetch,
    store: CaptureStore,
    gaps: Gaps,
    clock: Callable[[], datetime],
    timeout_seconds: float,
    kickoffs: Kickoffs | None,
) -> Outcome | None:
    """The day's read of the analysts' ranks; ``None`` outside its days. Never raises."""
    now = utc(clock())
    key = str(now.year)
    try:
        if not RANKERS_WINDOW_START <= (now.month, now.day) <= RANKERS_LAST_LOOK:
            return None
        last = await asyncio.to_thread(store.last, "espn-rankers", key)
        if last is not None and now - last.taken_at < gaps.rankers:
            return Outcome(
                "espn-rankers", key, "too soon", f"last {last.taken_at:%Y-%m-%d %H:%M} UTC"
            )
        found: Collection[datetime] = ()
        if kickoffs is not None:
            try:
                found = await asyncio.wait_for(kickoffs(now.year, 1), SCHEDULE_TIMEOUT_SECONDS)
            except Exception:  # the schedule is another site's: use 10 September
                found = ()
        if not rankers_open(now, found):
            return None
        job = Job(
            "espn-rankers",
            key,
            gaps.rankers,
            partial(fetch, now.year),
            check_rankers,
        )
        return await _run(job, store, clock, timeout_seconds)
    except Exception as exc:  # an extra: never touches another kind
        return Outcome("espn-rankers", key, "failed", _reason(exc, timeout_seconds))


def _keep_state(
    store: CaptureStore, checked: Checked, clock: Callable[[], datetime], gaps: Gaps
) -> Outcome:
    """The calendar is kept when it changed or every :attr:`Gaps.state`: it is the
    record of which week Sleeper said it was."""
    taken_at = utc(clock())
    last = store.last("state", "nfl")
    if last is not None and last.info == checked.info and taken_at - last.taken_at < gaps.state:
        return Outcome("state", "nfl", "too soon", checked.info)
    try:
        capture = store.record("state", "nfl", checked.payload, taken_at, rows=1, info=checked.info)
    except (CaptureError, OSError) as exc:
        return Outcome("state", "nfl", "failed", str(exc))
    return Outcome("state", "nfl", capture.status, checked.info)


async def _run(
    job: Job, store: CaptureStore, clock: Callable[[], datetime], timeout_seconds: float
) -> Outcome:
    last = await asyncio.to_thread(store.last, job.kind, job.key)
    if last is not None and utc(clock()) - last.taken_at < job.gap:
        return Outcome(job.kind, job.key, "too soon", f"last {last.taken_at:%Y-%m-%d %H:%M} UTC")
    try:
        raw = await asyncio.wait_for(job.fetch(), timeout_seconds)
        taken_at = utc(clock())
        checked = await asyncio.to_thread(job.check, raw)
        del raw  # the player list is megabytes; only the trimmed copy is kept
        capture = await asyncio.to_thread(
            store.record,
            job.kind,
            job.key,
            checked.payload,
            taken_at,
            rows=checked.rows,
            latest_update=checked.latest_update,
            info=checked.info,
        )
    except Exception as exc:
        return Outcome(job.kind, job.key, "failed", _reason(exc, timeout_seconds))
    note = f", {checked.info}" if job.kind == "player-lines" and checked.info else ""
    return Outcome(job.kind, job.key, capture.status, f"{capture.rows} rows, {capture.file}{note}")


def _reason(exc: BaseException, timeout_seconds: float) -> str:
    if isinstance(exc, TimeoutError):
        return f"no answer within {timeout_seconds:g} s"
    if isinstance(exc, CaptureError | OSError):
        return str(exc)[:200]
    return f"{type(exc).__name__}: {exc}"[:200]


class Prices:
    """The daily copy of Fantasy Football Calculator's draft prices, one per format.
    ``fetch`` is one bounded GET, as in :mod:`ontheclock.ffc.snapshot`."""

    def __init__(self, fetch: ffc.Fetch, *, call_gap: float = ffc.CALL_GAP_SECONDS) -> None:
        self.fetch = fetch
        self.call_gap = call_gap
        self._tried: dict[str, datetime] = {}

    async def outcomes(
        self, store: CaptureStore, clock: Callable[[], datetime], timeout_seconds: float
    ) -> list[Outcome]:
        """What this run read; nothing outside :data:`PRICES_WINDOW`. Never raises."""
        now = utc(clock())
        if not in_window(now.date(), PRICES_WINDOW):
            return []
        found: list[Outcome] = []
        for fmt in ffc.FORMATS:
            key = f"{now.year}/{fmt.replace('-', '')}"
            try:
                last = await asyncio.to_thread(store.last, "ffc-adp", key)
                tried = self._tried.get(key)
                if (last is not None and now - last.taken_at < ffc.MIN_GAP) or (
                    tried is not None and now - tried < PRICES_RETRY
                ):
                    continue
                if found:
                    await asyncio.sleep(self.call_gap)
                self._tried[key] = now
                found.append(await self._one(store, fmt, key, clock, timeout_seconds))
            except Exception as exc:  # an extra: never touches another kind
                found.append(Outcome("ffc-adp", key, "failed", _reason(exc, timeout_seconds)))
        return found

    async def _one(
        self,
        store: CaptureStore,
        fmt: str,
        key: str,
        clock: Callable[[], datetime],
        timeout_seconds: float,
    ) -> Outcome:
        year = utc(clock()).year
        url = f"{ffc.BASE_URL}/{fmt}?teams=12&year={year}&position=all"
        _, body = await asyncio.wait_for(asyncio.to_thread(self.fetch, url), timeout_seconds)
        try:
            raw, players = await asyncio.to_thread(ffc.check_answer, body)
        except ffc.NotOpenError:
            # Fine in July; from August the season should be there, so someone looks.
            status: Literal["too soon", "failed"] = (
                "failed" if utc(clock()).month >= 8 else "too soon"
            )
            return Outcome("ffc-adp", key, status, f"{year} is not served yet")
        capture = await asyncio.to_thread(
            store.record, "ffc-adp", key, raw, utc(clock()), rows=players, info=_price_days(raw)
        )
        return Outcome("ffc-adp", key, capture.status, f"{players} players, {capture.file}")


def _price_days(raw: Any) -> str:
    """The days the prices were drawn from: a test takes the last copy ending before the
    season's first game."""
    meta = raw.get("meta") if isinstance(raw, dict) else None
    if not isinstance(meta, dict):
        return ""
    return f"{str(meta.get('start_date'))[:10]} to {str(meta.get('end_date'))[:10]}"


async def capture_once(
    reader: Reader,
    store: CaptureStore,
    *,
    clock: Callable[[], datetime] = _now,
    window: tuple[str, str] | None = DEFAULT_WINDOW,
    gaps: Gaps | None = None,
    timeout_seconds: float = FETCH_TIMEOUT_SECONDS,
    kickoffs: Kickoffs | None = None,
    rankers: RankersFetch | None = None,
    prices: Prices | None = None,
) -> list[Outcome]:
    """Fetch and keep whatever is due (:func:`_capture_sleeper`), then the draft prices of
    ``prices`` (on their own days), then, if ``rankers``
    reads ESPN's analysts' lists, the day's copy of them. That read follows Sleeper's, in
    its own step: its failure or its shape changing can't touch another kind."""
    gaps = gaps or Gaps()
    outcomes = await _capture_sleeper(
        reader,
        store,
        clock=clock,
        window=window,
        gaps=gaps,
        timeout_seconds=timeout_seconds,
        kickoffs=kickoffs,
    )
    if prices is not None:
        with store.locked():
            outcomes += await prices.outcomes(store, clock, timeout_seconds)
    if rankers is None or (window is not None and not in_window(utc(clock()).date(), window)):
        return outcomes
    with store.locked():
        found = await rankers_outcome(rankers, store, gaps, clock, timeout_seconds, kickoffs)
    if found is not None:
        outcomes.append(found)
    return outcomes


def failed(outcomes: Sequence[Outcome]) -> bool:
    return any(outcome.status == "failed" for outcome in outcomes)
