"""Where each rookie was taken in the NFL draft, from nflverse's ``draft_picks.csv``
(github.com/nflverse/nflverse-data, CC BY 4.0), matched by name. Read when first asked for,
kept a day; a failed read says nothing rather than guess."""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx

from ontheclock.domain.nfl import name_key, team_code

log = logging.getLogger(__name__)

URL = "https://github.com/nflverse/nflverse-data/releases/download/draft_picks/draft_picks.csv"
MAX_BYTES = 20_000_000
FULL_DRAFT = 200
"""Fewer picks than this for a season is a half-written file, or a draft not held yet."""
KEEP_SECONDS = 24 * 60 * 60.0
RETRY_SECONDS = 60 * 60.0
WAIT_SECONDS = 6.0

_TEAMS = {"GNB": "GB", "KAN": "KC", "LVR": "LV", "NWE": "NE", "NOR": "NO", "SFO": "SF", "TAM": "TB"}
"""Where the file's club codes differ from ours."""


def club_code(raw: str | None) -> str | None:
    """The file's club letters as ours, or ``None`` for a club that isn't one now."""
    code = (raw or "").strip().upper()
    return team_code(_TEAMS.get(code, code))


@dataclass(frozen=True)
class Taken:
    round: int
    pick: int
    team: str | None


@dataclass(frozen=True)
class Draft:
    """One season's NFL draft."""

    by_name: dict[str, list[Taken]]
    last_names: frozenset[tuple[str, str]]
    """``(last name, club)`` of every pick, to tell a name we can't match from no pick."""

    def find(self, name: str, team: str | None) -> Taken | None:
        """His pick, when the name (and, between namesakes, the club) says which."""
        found = self.by_name.get(name_key(name), [])
        if len(found) == 1:
            return found[0]
        here = [t for t in found if t.team == team]
        return here[0] if len(here) == 1 else None

    def undrafted(self, name: str, team: str | None) -> bool:
        """True only when nothing suggests he was taken: no pick of his name, and none of
        his club with his last name."""
        key = name_key(name)
        if not key or key in self.by_name:
            return False
        return team is None or (key.split()[-1], team) not in self.last_names


def parse(text: str, season: int) -> Draft | None:
    by_name: dict[str, list[Taken]] = {}
    lasts: set[tuple[str, str]] = set()
    count = 0
    for row in csv.DictReader(io.StringIO(text, newline="")):
        if row.get("season") != str(season):
            continue
        key = name_key(row.get("pfr_player_name") or "")
        number, pick = row.get("round") or "", row.get("pick") or ""
        if not key or not number.isdecimal() or not pick.isdecimal():
            continue
        team = club_code(row.get("team"))
        by_name.setdefault(key, []).append(Taken(int(number), int(pick), team))
        if team is not None:
            lasts.add((key.split()[-1], team))
        count += 1
    return Draft(by_name, frozenset(lasts)) if count >= FULL_DRAFT else None


async def download() -> str:
    async with (
        httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client,
        client.stream("GET", URL) as response,
    ):
        response.raise_for_status()
        body = bytearray()
        async for chunk in response.aiter_bytes():
            body += chunk
            if len(body) > MAX_BYTES:
                raise ValueError("the draft file is too large")
    return body.decode("utf-8")


class DraftPicks:
    def __init__(
        self,
        fetch: Callable[[], Awaitable[str]] = download,
        monotonic: Callable[[], float] = time.monotonic,
        wait_seconds: float = WAIT_SECONDS,
    ) -> None:
        self._fetch = fetch
        self._monotonic = monotonic
        self._wait = wait_seconds
        self._text: str | None = None
        self._read_at = 0.0
        self._failed_at: float | None = None
        self._reading: asyncio.Task[None] | None = None

    async def season(self, season: int) -> Draft | None:
        """That season's draft, or ``None`` when it can't be had (yet)."""
        now = self._monotonic()
        stale = self._text is None or now - self._read_at >= KEEP_SECONDS
        resting = self._failed_at is not None and now - self._failed_at < RETRY_SECONDS
        if stale and not resting:
            if self._reading is None or self._reading.done():
                self._reading = asyncio.create_task(self._read(), name="draft-picks")
            if self._text is None:
                try:
                    async with asyncio.timeout(self._wait):
                        await asyncio.shield(self._reading)
                except TimeoutError:
                    log.warning("the NFL draft file is taking long")
        if self._text is None:
            return None
        return await asyncio.to_thread(parse, self._text, season)

    async def _read(self) -> None:
        try:
            self._text = await self._fetch()
        except Exception as exc:  # an extra: the page does without it
            log.warning("the NFL draft file was not read (%s)", type(exc).__name__)
            self._failed_at = self._monotonic()
            return
        self._read_at, self._failed_at = self._monotonic(), None
