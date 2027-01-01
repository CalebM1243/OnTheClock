"""Each day's practice report, kept as it appears (issue #2197).

nflverse's injury file (CC BY 4.0) has one row for a player and week, holding only the
newest practice, so the days before are gone unless we keep them. The file is asked for
every few hours, and read only when it has changed. What is kept is what each version
said and when the file was published, nothing worked out from it: which day a value
belongs to is for whoever reads this, and the publishing times also tell how late the
file runs (:attr:`Week.published`). No person or league is in it.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import httpx

from ontheclock.domain.nfl import name_key, team_code

log = logging.getLogger(__name__)

URL = "https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_{season}.csv"
TIMEOUT = httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=15.0)
MAX_BYTES = 20 * 1024 * 1024
"""A whole season's file is a few megabytes."""
FIRST_DELAY_S = 40.0
EVERY_S = 2 * 60 * 60
"""An unchanged file costs one small request."""
AFTER_FAILURE_S = 30 * 60
FILE = "practice_days.json"
POSITIONS = frozenset({"QB", "RB", "FB", "WR", "TE", "K"})
SEASONS_KEPT = 2
"""This one and the last: past days can't be fetched again, and two come to a few
megabytes."""
MAX_PLAYERS = 800
"""A week."""
MAX_SEEN = 40
"""Changes kept for one player and week, and publishing times for one week."""

EASTERN = ZoneInfo("America/New_York")
FILED = timedelta(hours=16)
"""Practice reports are filed late in the afternoon, Eastern time, and the file has been
published overnight (07:01 UTC on 28 December 2026). So a version speaks for the day that
ended 16 hours before it, however soon after midnight that was."""

Mark = Literal["full", "limited", "none", "resting", "unknown", "later"]
_MARKS: Mapping[str, Mark] = {
    "full participation in practice": "full",
    "limited participation in practice": "limited",
    "did not participate in practice": "none",
}


@dataclass(frozen=True)
class Report:
    """What one version of the file said about a player."""

    at: str
    """When that version was published (ISO, UTC)."""
    practice: str
    """The file's words ("Did Not Participate In Practice"); empty when it has none."""
    injury: str
    status: str
    """The game status ("Questionable"); empty until it is given."""


@dataclass(frozen=True)
class Player:
    name: str
    team: str
    position: str
    reports: tuple[Report, ...]
    """One for each change, oldest first."""


@dataclass(frozen=True)
class Week:
    published: tuple[str, ...] = ()
    """When each version of the file that was read was published, oldest first. A player
    whose last report is older than these said the same in all of them."""
    players: Mapping[str, Player] = field(default_factory=dict)
    """By nflverse's player number (GSIS), which tells two of one name apart."""


@dataclass(frozen=True)
class Kept:
    season: int = 0
    """The newest season read; ``etag`` is its file's."""
    etag: str = ""
    seasons: Mapping[int, Mapping[int, Week]] = field(default_factory=dict)
    """Weeks by season."""


@dataclass(frozen=True)
class Version:
    """The file as downloaded."""

    text: str
    published: datetime
    etag: str


def season_of(today: date) -> int:
    return today.year if today.month >= 3 else today.year - 1


def download(season: int, etag: str) -> Version | None:
    """The season's file; ``None`` when it is the version ``etag`` names, or there is none
    yet (before the first report in September)."""
    headers = {"If-None-Match": etag} if etag else {}
    with (
        httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client,
        client.stream("GET", URL.format(season=season), headers=headers) as response,
    ):
        if response.status_code in (304, 404):
            return None
        response.raise_for_status()
        body = bytearray()
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) > MAX_BYTES:
                raise RuntimeError("the injury file is too big")
        said = response.headers.get("last-modified")
        published = parsedate_to_datetime(said) if said else datetime.now(UTC)
        return Version(
            body.decode("utf-8"), published.astimezone(UTC), response.headers.get("etag", "")
        )


def spoken_for(published: str) -> date:
    """The day whose practice a version published then tells of."""
    return (datetime.fromisoformat(published).astimezone(EASTERN) - FILED).date()


def practice_dates(kickoff: datetime) -> tuple[date, date, date]:
    """The three days a club practices and reports before this game: Wednesday to Friday
    for a Sunday, a day later for a Monday, and the three days just before a game in the
    middle of the week."""
    day = kickoff.astimezone(EASTERN).date()
    short = day.weekday() in (2, 3, 4)  # Wednesday, Thursday, Friday
    first = day - timedelta(days=3 if short else 4)
    return first, first + timedelta(days=1), first + timedelta(days=2)


def practice_mark(week: Week, player: Player, day: date, today: date) -> Mark:
    """What the player did on ``day``, by the last version that speaks for it."""
    versions = [at for at in week.published if spoken_for(at) == day]
    if not versions:
        # Yesterday's file may not be out yet.
        return "later" if day >= today - timedelta(days=1) else "unknown"
    said = [r for r in player.reports if r.at <= versions[-1]]
    if not said:
        return "unknown"
    mark = _MARKS.get(said[-1].practice.strip().lower(), "unknown")
    if mark != "full" and "resting" in said[-1].injury.lower():
        return "resting"
    return mark


def _spot(position: str) -> str:
    return "RB" if position == "FB" else position


def player_days(
    week: Week,
    name: str,
    team: str,
    position: str,
    kickoff: datetime,
    today: date,
) -> tuple[tuple[date, Mark], ...]:
    """One player's three days before ``kickoff`` (issue #2576), matched by name, club
    and position; empty when the report doesn't list him or lists two it could be."""
    club, spoken = team_code(team) or team, name_key(name)
    found = [
        p
        for p in week.players.values()
        if (team_code(p.team) or p.team) == club
        and _spot(p.position) == _spot(position)
        and name_key(p.name) == spoken
    ]
    if len(found) != 1 or not week.published:
        return ()
    return tuple(
        (day, practice_mark(week, found[0], day, today)) for day in practice_dates(kickoff)
    )


def newest_week(rows: Iterable[Mapping[str, str]]) -> tuple[int, dict[str, tuple[str, ...]]]:
    """The file's latest week and, for each player of it at a position we list:
    name, team, position, practice, body part, game status."""
    found: dict[int, dict[str, tuple[str, ...]]] = {}
    for row in rows:
        week, player = row.get("week") or "", row.get("gsis_id") or ""
        if not (week.isdecimal() and player and row.get("position") in POSITIONS):
            continue
        found.setdefault(int(week), {})[player] = (
            row.get("full_name") or player,
            row.get("team") or "",
            row.get("position") or "",
            row.get("practice_status") or "",
            row.get("practice_primary_injury") or row.get("report_primary_injury") or "",
            row.get("report_status") or "",
        )
    if not found:
        raise ValueError("the injury file has no player rows")
    latest = max(found)
    return latest, found[latest]


def with_version(kept: Kept, season: int, version: Version) -> Kept:
    """``kept`` with what ``version`` says; raises on a file that can't be believed."""
    number, rows = newest_week(csv.DictReader(io.StringIO(version.text)))
    weeks = dict(kept.seasons.get(season, {}))
    held = weeks.get(number, Week())
    at = version.published.isoformat()
    if held.published and at <= held.published[-1]:
        return replace(kept, etag=version.etag)  # an older or the same copy
    players = dict(held.players)
    for player_id, (name, team, position, practice, injury, status) in rows.items():
        before = players.get(player_id)
        if before is None and len(players) >= MAX_PLAYERS:
            continue
        reports = () if before is None else before.reports
        last = reports[-1] if reports else None
        if last is None or (last.practice, last.injury, last.status) != (practice, injury, status):
            reports = (*reports, Report(at, practice, injury, status))[-MAX_SEEN:]
        players[player_id] = Player(name, team, position, reports)
    weeks[number] = Week((*held.published, at)[-MAX_SEEN:], players)
    seasons = {
        year: held_weeks
        for year, held_weeks in {**kept.seasons, season: weeks}.items()
        if year > season - SEASONS_KEPT
    }
    return Kept(season, version.etag, seasons)


def _week(week: Mapping[str, object]) -> Week:
    return Week(
        tuple(week["published"]),  # type: ignore[arg-type]
        {
            player_id: Player(
                p["name"],
                p["team"],
                p["position"],
                tuple(Report(**r) for r in p["reports"]),
            )
            for player_id, p in week["players"].items()  # type: ignore[attr-defined]
        },
    )


def _from_json(data: Mapping[str, object]) -> Kept:
    seasons = {
        int(year): {int(number): _week(week) for number, week in weeks.items()}
        for year, weeks in data["seasons"].items()  # type: ignore[attr-defined]
    }
    return Kept(int(data["season"]), str(data["etag"]), seasons)  # type: ignore[call-overload]


class PracticeDays:
    """The kept days: in memory, and in a file of ``folder`` that a restart reads back."""

    def __init__(
        self,
        folder: Path | None,
        *,
        fetch: Callable[[int, str], Version | None] = download,
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
    ) -> None:
        self._path = folder / FILE if folder else None
        self._fetch = fetch
        self._today = today
        self.kept = self._read()

    def _read(self) -> Kept:
        if self._path is None or not self._path.is_file():
            return Kept()
        try:
            return _from_json(json.loads(self._path.read_text("utf-8")))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            log.warning("the kept practice days can't be read (%s)", type(exc).__name__)
            aside = self._path.with_suffix(".damaged")
            os.replace(self._path, aside)  # past days can't be fetched again
            return Kept()

    def _write(self) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        part = self._path.with_suffix(".part")
        part.write_text(json.dumps(asdict(self.kept)), "utf-8")
        os.replace(part, self._path)

    def refresh(self) -> bool:
        """Keep the file's newest version; ``False`` when it couldn't be had. Never
        raises."""
        season = season_of(self._today())
        try:
            etag = self.kept.etag if self.kept.season == season else ""
            version = self._fetch(season, etag)
            if version is None:
                return True
            self.kept = with_version(self.kept, season, version)
            log.info("injury file published %s was read", version.published.isoformat())
            self._write()
        except Exception as exc:  # an extra: what is kept stays
            log.warning("the practice report was not kept (%s)", type(exc).__name__)
            return False
        return True

    async def run(self) -> None:
        wait = FIRST_DELAY_S
        while True:
            await asyncio.sleep(wait)
            wait = EVERY_S if await asyncio.to_thread(self.refresh) else AFTER_FAILURE_S
