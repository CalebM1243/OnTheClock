"""Keeps the list of 32 backfields: read once a day, held in memory, kept on the volume.

A failed, empty or half-written download changes nothing: the last good list stays, and a
restart reads it back from disk. Nothing is worked out for a visitor.
"""

from __future__ import annotations

import asyncio
import csv
import json
import logging
import os
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from ontheclock import outside
from ontheclock.adapters.read_status import ReadStatus
from ontheclock.handcuffs.depth import Chart, read_chart

log = logging.getLogger(__name__)

URL = (
    "https://github.com/nflverse/nflverse-data/releases/download/depth_charts/"
    "depth_charts_{season}.csv"
)
TIMEOUT = httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=15.0)
DEADLINE_S = 10 * 60
MAX_BYTES = 400 * 1024 * 1024
CHUNK = 64 * 1024
FIRST_DELAY_S = 30.0
EVERY_S = 24 * 60 * 60
AFTER_FAILURE_S = 60 * 60
STALE_DAYS = 7
FULL_ENOUGH = 30
"""A list with fewer teams than this is a broken file, not a new league."""
NOT_CLEAR = "Not clear yet"

TEAMS: dict[str, str] = {
    "ARI": "Arizona Cardinals",
    "ATL": "Atlanta Falcons",
    "BAL": "Baltimore Ravens",
    "BUF": "Buffalo Bills",
    "CAR": "Carolina Panthers",
    "CHI": "Chicago Bears",
    "CIN": "Cincinnati Bengals",
    "CLE": "Cleveland Browns",
    "DAL": "Dallas Cowboys",
    "DEN": "Denver Broncos",
    "DET": "Detroit Lions",
    "GB": "Green Bay Packers",
    "HOU": "Houston Texans",
    "IND": "Indianapolis Colts",
    "JAX": "Jacksonville Jaguars",
    "KC": "Kansas City Chiefs",
    "LV": "Las Vegas Raiders",
    "LAC": "Los Angeles Chargers",
    "LA": "Los Angeles Rams",
    "MIA": "Miami Dolphins",
    "MIN": "Minnesota Vikings",
    "NE": "New England Patriots",
    "NO": "New Orleans Saints",
    "NYG": "New York Giants",
    "NYJ": "New York Jets",
    "PHI": "Philadelphia Eagles",
    "PIT": "Pittsburgh Steelers",
    "SF": "San Francisco 49ers",
    "SEA": "Seattle Seahawks",
    "TB": "Tampa Bay Buccaneers",
    "TEN": "Tennessee Titans",
    "WAS": "Washington Commanders",
}
LOGO_CODE = {"LA": "lar", "WAS": "wsh"}
"""Where the logo server's name for a team differs from nflverse's."""


class NotPublishedError(RuntimeError):
    """The season has no file yet."""


@dataclass(frozen=True)
class Team:
    team: str
    name: str
    logo: str
    starter: str
    backup: str
    starter_id: str | None = None
    backup_id: str | None = None


@dataclass(frozen=True)
class Listing:
    taken: date
    teams: tuple[Team, ...]

    def line(self, today: date) -> str:
        """What the page says about the list's age."""
        said = f"Depth charts as of {self.taken.day} {self.taken:%B %Y}."
        if (today - self.taken).days > STALE_DAYS:
            said += " Not refreshed since then."
        return said


def listing_of(chart: Chart) -> Listing:
    """The page's list from a chart; raises on one too thin to be believed."""
    taken = date.fromisoformat(chart.taken)
    filled = sum(1 for code, back in chart.teams.items() if code in TEAMS and back.starter)
    if filled < FULL_ENOUGH:
        raise ValueError(f"only {filled} teams have a starter")
    rows = []
    for code, name in sorted(TEAMS.items(), key=lambda item: item[1]):
        back = chart.teams.get(code)
        rows.append(
            Team(
                team=code,
                name=name,
                logo=LOGO_CODE.get(code, code.lower()),
                starter=(back.starter if back else None) or NOT_CLEAR,
                backup=(back.backup if back else None) or NOT_CLEAR,
                starter_id=back.starter_id if back else None,
                backup_id=back.backup_id if back else None,
            )
        )
    return Listing(taken, tuple(rows))


def _lines(response: httpx.Response) -> Iterator[str]:
    """The file's lines. Bytes are counted as they arrive, before they are split, so a
    broken file without line breaks stops at the limit too."""
    started, read = time.monotonic(), 0
    held = b""
    for chunk in response.iter_bytes(CHUNK):
        read += len(chunk)
        if read > MAX_BYTES or time.monotonic() - started > DEADLINE_S:
            raise RuntimeError("the depth chart file is too big or too slow")
        *whole, held = (held + chunk).split(b"\n")
        for line in whole:
            yield line.decode("utf-8").rstrip("\r")
    if held:
        yield held.decode("utf-8")


def download(season: int) -> Chart:
    """The season's newest chart, read as it arrives (never held whole)."""
    with (
        httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client,
        client.stream("GET", URL.format(season=season)) as response,
    ):
        if response.status_code == 404:
            raise NotPublishedError(str(season))
        response.raise_for_status()
        return read_chart(csv.DictReader(_lines(response)))


def season_of(today: date) -> int:
    """Clubs' charts for a new season start in March."""
    return today.year if today.month >= 3 else today.year - 1


def _today() -> date:
    return datetime.now(UTC).date()


class Keeper:
    def __init__(
        self,
        folder: Path | None,
        *,
        fetch: Callable[[int], Chart] = download,
        today: Callable[[], date] = _today,
    ) -> None:
        self._path = folder / "handcuffs.json" if folder else None
        self._fetch = fetch
        self.today = today
        self.listing: Listing | None = self._read()
        self.status = ReadStatus(source=outside.DEPTH_CHARTS)

    def _read(self) -> Listing | None:
        if self._path is None or not self._path.is_file():
            return None
        try:
            kept = json.loads(self._path.read_text("utf-8"))
            teams = tuple(Team(**team) for team in kept["teams"])
            return Listing(date.fromisoformat(kept["taken"]), teams)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            log.warning("the kept handcuff list can't be read (%s)", type(exc).__name__)
            return None

    def _write(self, listing: Listing) -> None:
        if self._path is None:
            return
        data = {
            "taken": listing.taken.isoformat(),
            "teams": [team.__dict__ for team in listing.teams],
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        part = self._path.with_suffix(".part")
        part.write_text(json.dumps(data), "utf-8")
        os.replace(part, self._path)

    def refresh(self) -> bool:
        """Read the newest chart; ``False`` leaves the list as it was. Never raises."""
        season = season_of(self.today())
        try:
            try:
                chart = self._fetch(season)
            except NotPublishedError:
                chart = self._fetch(season - 1)
            listing = listing_of(chart)
        except Exception as exc:  # an extra: the last good list stays
            log.warning("the handcuff list was not refreshed (%s)", type(exc).__name__)
            self.status.bad()
            return False
        self.status.good()
        if self.listing is not None and listing.taken < self.listing.taken:
            return True  # a finished read: the list held is newer than the file's
        self.listing = listing
        try:
            self._write(listing)
        except OSError as exc:
            # The page has the new list; a volume that can't be written to is no reason
            # to download the file again every hour.
            log.warning("the handcuff list could not be kept (%s)", type(exc).__name__)
        return True

    async def run(self) -> None:
        wait = FIRST_DELAY_S
        while True:
            await asyncio.sleep(wait)
            wait = EVERY_S if await asyncio.to_thread(self.refresh) else AFTER_FAILURE_S
