"""This week's numbers when Sleeper's weekly projections can't be read (issue #619).

The League pages take this week's number for each player from Sleeper. When that read
fails (and the kept copy is too old), or Sleeper answers with almost nobody projected,
:class:`StandIn` supplies the week instead: our own forecast
(:mod:`ontheclock.waivers.own_week`) for quarterbacks, backs, receivers and tight ends,
and the season estimate (``FORM``) for kickers and defenses, or for everyone when the
forecast can't be made. One source for the whole page, never a mix among players of
Sleeper's numbers and ours. It was never compared with Sleeper's numbers.

The public files are fetched by a background thread, never inside a request. The
forecast uses preseason ranks that are for the owner's personal use, so the callers
only ask for a stand-in on the owner's behalf.
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal

from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.projections import (
    SleeperStatPlayer,
    SleeperStatRow,
    league_points,
    position_of,
)
from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import normalize_team
from ontheclock.sessions.kept import KeptCopies
from ontheclock.waivers.live import STATUS_CHANCE, LivePlayer
from ontheclock.waivers.own_week import (
    Forecast,
    OwnWeekStore,
    UnavailableError,
    forecast,
)
from ontheclock.waivers.own_week import league_points as to_league
from ontheclock.waivers.own_week.data import Inputs
from ontheclock.waivers.stats import GAMES_PER_SEASON

log = logging.getLogger(__name__)

Mode = Literal["auto", "sleeper", "own"]
Source = Literal["sleeper", "own", "form"]

MIN_PROJECTED = 100
"""Fewer quarterbacks, backs, receivers and tight ends than this with points in a week's
rows means the read is broken."""
REFRESH_SECONDS = 12 * 3600.0
RETRY_SECONDS = 3600.0
"""After a refresh in which something failed."""
PLAYERS_TTL_SECONDS = 3600.0
"""The player list (team and injury tag) is read again after this."""
PLAYERS_READ_SECONDS = 10.0
LOAD_WAIT_SECONDS = 10.0
"""The longest a page waits for the held files to be read (a few seconds, once)."""
MIN_FREE_BYTES = 100_000_000
"""Nothing is downloaded with less disk than this free. The biggest file is 39 MB and is
written beside the old one before it is swapped in; the captures keep their own 100 MB
floor, which this leaves alone."""
NEEDED_BYTES = 260_000_000
"""What a refresh needs: the free disk plus what this folder already holds (a refresh
replaces files, it does not add them) must reach this. The server's whole volume is
500 MB, so asking for 500 MB free (as before #859) never passed after the first run."""
LATE_AFTER = timedelta(hours=36)
"""``late`` when the last fully successful refresh is older than this."""
FIRST_START_GRACE = timedelta(hours=2)
UNPUBLISHED_GRACE = timedelta(days=7)
"""This season's files are not published before week 1. They count against a refresh
only from this long after the season's first game (a copy already held counts at once)."""
STATUS_FILE = "weekly-status.json"
"""In the folder, so a restart does not reset the clock: the first start and the last
fully successful refresh."""
_SKILL = (Position.QB, Position.RB, Position.WR, Position.TE)
_POSITIONS = {p.value: p for p in (*_SKILL, Position.K, Position.DEF)}


def projected(rows: Sequence[SleeperStatRow]) -> int:
    """Quarterbacks, backs, receivers and tight ends with points in ``rows``."""
    return sum(1 for r in rows if r.stats.get("pts_std") is not None and position_of(r) in _SKILL)


def _folder_bytes(root: Path) -> int:
    """What the folder holds now (files only; one that vanishes meanwhile counts zero)."""
    total = 0
    for path in root.rglob("*"):
        try:
            if path.is_file():
                total += path.stat().st_size
        except OSError:
            continue
    return total


def nfl_season(today: date) -> int | None:
    """The season to keep files for: August to February; ``None`` in the spring."""
    if today.month >= 8:
        return today.year
    return today.year - 1 if today.month <= 2 else None


@dataclass(frozen=True)
class Listed:
    """One player of Sleeper's player list."""

    player_id: str
    name: str
    position: Position
    team: str
    injury: str | None = None


@dataclass(frozen=True)
class Week:
    """What a stand-in week is built from."""

    season: str
    week: int
    players: Mapping[str, Listed]
    forecast: Forecast | None
    """``None``: it couldn't be made, so everyone gets ``FORM``."""
    byes: Mapping[str, int]
    playing: frozenset[str] | None
    """Teams with a game this week (``None``: not known)."""
    read_at: datetime | None
    """When the files behind it were fetched."""

    @property
    def source(self) -> Source:
        return "form" if self.forecast is None else "own"

    def playing_rows(self) -> list[SleeperStatRow]:
        """One row per team that plays, for the code that reads that from rows."""
        return [
            SleeperStatRow(
                player_id=team,
                stats={"pts_std": 1.0},
                player=SleeperStatPlayer(position="DEF", team=team),
            )
            for team in sorted(self.playing or ())
        ]


Form = Callable[[str], float]
"""A player's ``FORM`` points per game."""


def live_week(
    week: Week,
    season_rows: Sequence[SleeperStatRow],
    table: Mapping[str, float],
    form: Form,
    form_ppr: Form,
) -> dict[str, LivePlayer]:
    """The week's players in the league's scoring. ``form`` and ``form_ppr``: each
    player's ``FORM`` in the league's scoring and in PPR, which turn the forecast's PPR
    points into the league's."""
    per_game = {
        r.player_id: points / GAMES_PER_SEASON
        for r in season_rows
        if (points := league_points(r, table)) is not None
    }
    out: dict[str, LivePlayer] = {}
    for pid, p in week.players.items():
        bye = week.byes.get(p.team)
        plays = week.playing is None or p.team in week.playing
        made = None if week.forecast is None else week.forecast.players.get(pid)
        if not plays:
            this_week = 0.0
        elif made is not None and p.position in _SKILL:
            this_week = to_league(made.points, form(pid), form_ppr(pid)) * made.chance
        else:
            status = (p.injury or "").strip().lower()
            this_week = form(pid) * STATUS_CHANCE.get(status, 1.0)
        out[pid] = LivePlayer(
            player_id=pid,
            name=p.name,
            position=p.position,
            team=p.team,
            injury=p.injury,
            this_week=this_week,
            per_game=per_game.get(pid, 0.0),
            bye_week=bye,
        )
    return out


LISTED_FIELDS = frozenset(
    {
        "position",
        "fantasy_positions",
        "team",
        "first_name",
        "last_name",
        "injury_status",
    }
)
"""What :func:`listed_players` reads of each player."""


def listed_players(raw: object) -> dict[str, Listed]:
    """Sleeper's ``/players/nfl`` payload, down to players on a team in a fantasy
    position. Odd entries are skipped."""
    out: dict[str, Listed] = {}
    if not isinstance(raw, dict):
        return out
    for pid, entry in raw.items():
        if not isinstance(entry, dict):
            continue
        fantasy = entry.get("fantasy_positions")
        codes = [entry.get("position"), *(fantasy if isinstance(fantasy, list) else [])]
        position = next((_POSITIONS[c] for c in codes if str(c) in _POSITIONS), None)
        team = normalize_team(str(pid) if position is Position.DEF else _text(entry.get("team")))
        if position is None or team is None:
            continue
        name = " ".join(x for x in (entry.get("first_name"), entry.get("last_name")) if x)
        out[str(pid)] = Listed(
            str(pid), name or str(pid), position, team, _text(entry.get("injury_status")) or None
        )
    return out


def _text(value: object) -> str:
    return value.strip()[:40] if isinstance(value, str) else ""


class StandIn:
    """One server's stand-in: keeps the files and builds the week from them."""

    def __init__(
        self,
        root: Path,
        client: SleeperClient,
        *,
        mode: Mode = "auto",
        kept: KeptCopies | None = None,
        store: OwnWeekStore | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
        also: Callable[[int], bool] | None = None,
    ) -> None:
        """``also``: another job on the same files, run after each refresh with the
        season (the Wednesday forecast's). It keeps the thread going in any mode."""
        self.mode: Mode = mode
        self._also = also
        self._root = root
        self._client = client
        self._kept = kept or KeptCopies(None)
        self._store = store or OwnWeekStore(root)
        self._monotonic = monotonic
        self._today = today
        self._loading: tuple[int, asyncio.Task[Inputs | None]] | None = None
        self._built: tuple[Inputs | None, Mapping[str, Listed], Week] | None = None
        self._players: tuple[dict[str, Listed], float] | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------ fetching

    def start(self) -> None:
        """Keep the files fresh from a background thread until :meth:`stop`."""
        if (self.mode == "sleeper" and self._also is None) or self._thread is not None:
            return
        self._write_status(first=self._now())
        self._thread = threading.Thread(target=self._run, name="stand-in", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        wait = 60.0  # let the server start first
        while not self._stop.wait(wait):
            wait = REFRESH_SECONDS if self.refresh() else RETRY_SECONDS

    def refresh(self) -> bool:
        """Fetch this season's files (blocks). ``False``: something failed."""
        season = nfl_season(self._today())
        if season is None:
            return True
        try:
            self._root.mkdir(parents=True, exist_ok=True)
            free = shutil.disk_usage(self._root).free
            held = _folder_bytes(self._root)
            if free < MIN_FREE_BYTES or free + held < NEEDED_BYTES:
                log.warning(
                    "weekly stand-in: not enough disk, nothing fetched "
                    "(%d MB free, %d MB held by this folder; needs %d MB free and "
                    "%d MB free plus held)",
                    free // 1_000_000,
                    held // 1_000_000,
                    MIN_FREE_BYTES // 1_000_000,
                    NEEDED_BYTES // 1_000_000,
                )
                return False
            failed = self._store.refresh(season)
            also_ok = self._also is None or self._also(season)
        except Exception:  # the thread must live on
            log.warning("weekly stand-in: refresh failed", exc_info=True)
            return False
        finally:
            self._loading = None
        done = also_ok and not failed and not self._overdue(season)
        if done:
            self._write_status(ok=self._now())
        return done

    def _overdue(self, season: int) -> bool:
        """This season's files are still not published a week after its first game."""
        if not getattr(self._store, "unpublished", None):
            return False
        first = self._store.first_day(season)
        return first is not None and self._today() >= first + UNPUBLISHED_GRACE

    # -------------------------------------------------------------- health

    def _now(self) -> datetime:
        return datetime.now(UTC)

    def _read_status(self) -> dict[str, str]:
        try:
            held = json.loads((self._root / STATUS_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(held, dict):
            return {}
        return {k: v for k, v in held.items() if isinstance(v, str)}

    def _write_status(self, *, ok: datetime | None = None, first: datetime | None = None) -> None:
        """Keep the first start and the last full success (never lets the thread die)."""
        try:
            held = self._read_status()
            if ok is not None:
                held["ok"] = ok.isoformat()
            if first is not None and "first" not in held:
                held["first"] = first.isoformat()
            self._root.mkdir(parents=True, exist_ok=True)
            tmp = self._root / (STATUS_FILE + ".tmp")
            tmp.write_text(json.dumps(held), encoding="utf-8")
            tmp.replace(self._root / STATUS_FILE)
        except OSError:
            log.warning("weekly stand-in: status not saved", exc_info=True)

    def health(self, now: datetime | None = None) -> Literal["off", "ok", "late"]:
        """``off`` outside August to February; ``late`` when the last fully successful
        refresh is over 36 hours old (2 hours after a first start; 36 hours after the
        season's files start). Shown on /healthz as ``weeklyFiles`` (#859)."""
        now = now or self._now()
        season = nfl_season(now.date())
        if season is None:
            return "off"
        held = self._read_status()
        deadline = datetime(season, 8, 1, tzinfo=UTC) + LATE_AFTER
        try:
            if "ok" in held:
                deadline = max(deadline, datetime.fromisoformat(held["ok"]) + LATE_AFTER)
            if "first" in held:
                deadline = max(deadline, datetime.fromisoformat(held["first"]) + FIRST_START_GRACE)
        except (ValueError, TypeError):  # a status file this server can't read
            pass
        return "late" if now > deadline else "ok"

    # ------------------------------------------------------------- reading

    async def week(self, season: str, week: int) -> Week | None:
        """``None`` when there is no player list, so no stand-in at all."""
        try:
            players = await self._listed()
            if not players:
                return None
            inputs = await self._load(int(season))
            held = self._built
            if (
                held is not None
                and held[0] is inputs
                and held[1] is players
                and (held[2].season, held[2].week) == (season, week)
            ):
                return held[2]
            made = await asyncio.to_thread(self._build, season, week, players, inputs)
        except Exception:  # a stand-in must never be what fails a page
            log.warning("weekly stand-in unavailable", exc_info=True)
            return None
        self._built = (inputs, players, made)
        return made

    def _build(
        self, season: str, week: int, players: Mapping[str, Listed], inputs: Inputs | None
    ) -> Week:
        made: Forecast | None = None
        byes: dict[str, int] = {}
        playing: frozenset[str] | None = None
        read_at: datetime | None = None
        if inputs is not None:
            weeks = {g.week for g in inputs.games}
            for team in {g.team for g in inputs.games}:
                missing = weeks - {g.week for g in inputs.games if g.team == team}
                if missing:
                    byes[team] = min(missing)
            playing = frozenset(g.team for g in inputs.games if g.week == week) or None
            read_at = self._store.fetched_at(int(season))
            try:
                made = forecast(
                    inputs,
                    week,
                    tags={p.player_id: p.injury for p in players.values() if p.injury},
                    teams={p.player_id: p.team for p in players.values()},
                )
            except UnavailableError as error:
                log.warning("weekly stand-in: FORM for everyone: %s", error)
        return Week(season, week, players, made, byes, playing, read_at)

    async def _load(self, season: int) -> Inputs | None:
        """The held files read into records, kept until the next refresh; ``None`` when
        they can't be read (in time: a slow read goes on for the next page)."""
        held = self._loading
        if held is None or held[0] != season:
            task = asyncio.create_task(asyncio.to_thread(self._read_files, season))
            held = self._loading = (season, task)
        try:
            inputs = await asyncio.wait_for(asyncio.shield(held[1]), LOAD_WAIT_SECONDS)
        except TimeoutError:
            log.warning("weekly stand-in: the files are still being read")
            return None
        if inputs is None and self._loading is held:
            self._loading = None  # try again next time
        return inputs

    def _read_files(self, season: int) -> Inputs | None:
        try:
            return self._store.load(season)
        except Exception as error:
            log.warning("weekly stand-in: files not read: %r", error)
            return None

    async def _listed(self) -> dict[str, Listed]:
        held = self._players
        if held is not None and self._monotonic() - held[1] < PLAYERS_TTL_SECONDS:
            return held[0]
        try:
            raw = await asyncio.wait_for(
                self._client.get_raw_players(LISTED_FIELDS), PLAYERS_READ_SECONDS
            )
            players = await asyncio.to_thread(listed_players, raw)
        except Exception as error:
            log.warning("weekly stand-in: player list not read: %r", error)
            players = {}
        if not players:
            if held is not None:
                return held[0]
            return await asyncio.to_thread(self._kept_players)
        self._players = (players, self._monotonic())
        return players

    def _kept_players(self) -> dict[str, Listed]:
        """The copy kept for drafts: names and teams, no injury tags."""
        index = self._kept.load_players()
        if index is None:
            return {}
        return {
            p.player_id: Listed(p.player_id, p.name, p.position, team)
            for p in index.players.values()
            if p.position is not None
            and p.position.value in _POSITIONS
            and (team := normalize_team(p.team)) is not None
        }

    async def kept_season_rows(self, season: str) -> list[SleeperStatRow] | None:
        """The season projections saved on disk, for when Sleeper can't be read."""
        read = await asyncio.to_thread(self._kept.load_projections, season)
        return None if read is None else list(read[0])
