"""nflverse's play-by-play, read once a night as it arrives (issues #2226, #2231).

The season's file is some 17 MB packed and many times that unpacked, so it is never held
whole and never written to disk: it is unpacked a piece at a time, each play is handed on,
and only what a page needs is kept (a small JSON file). A download that fails, stops half
way or has fewer weeks than the one held changes nothing: the last good copy stays.

nflverse data is CC BY 4.0; a page that shows it says so.
"""

from __future__ import annotations

import asyncio
import csv
import json
import logging
import os
import time
import zlib
from collections.abc import Callable, Iterable, Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from ontheclock.domain.nfl import normalize_team
from ontheclock.handcuffs.keeper import NotPublishedError, season_of

log = logging.getLogger(__name__)

_RELEASES = "https://github.com/nflverse/nflverse-data/releases/download"
PLAYS_URL = _RELEASES + "/pbp/play_by_play_{season}.csv.gz"
ROSTER_URL = _RELEASES + "/rosters/roster_{season}.csv"

TIMEOUT = httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=15.0)
DEADLINE_S = 15 * 60
MAX_BYTES = 800 * 1024 * 1024
"""Unpacked."""
CHUNK = 64 * 1024
NIGHT_HOUR_UTC = 9
"""3 or 4 in the morning in the middle of the country: no games, few visitors."""
FIRST_DELAY_S = 90.0
AFTER_FAILURE_S = 60 * 60

Play = Mapping[str, str]


def _unpacked(chunks: Iterable[bytes]) -> Iterator[bytes]:
    """The gzip stream's bytes, a piece at a time; raises when it stops half way."""
    unzip = zlib.decompressobj(16 + zlib.MAX_WBITS)
    started, total = time.monotonic(), 0
    for chunk in chunks:
        data = chunk
        while data:
            out = unzip.decompress(data, CHUNK * 16)
            data = unzip.unconsumed_tail
            total += len(out)
            if total > MAX_BYTES or time.monotonic() - started > DEADLINE_S:
                raise RuntimeError("the play file is too big or too slow")
            yield out
    if not unzip.eof:
        raise RuntimeError("the play file stopped half way")


def _lines(pieces: Iterable[bytes]) -> Iterator[str]:
    """Lines with their ends, as :mod:`csv` wants them (a quoted field may hold one)."""
    held = b""
    for piece in pieces:
        *whole, held = (held + piece).split(b"\n")
        for line in whole:
            yield line.decode("utf-8") + "\n"
        if len(held) > CHUNK * 16:
            raise RuntimeError("the play file has no line breaks")
    if held:
        yield held.decode("utf-8")


def plays_of(chunks: Iterable[bytes], columns: tuple[str, ...]) -> Iterator[Play]:
    """Each play of a packed file with only ``columns``; a missing column raises."""
    reader = csv.reader(_lines(_unpacked(chunks)))
    header = next(reader, [])
    places = [(name, header.index(name)) for name in columns]
    for row in reader:
        if len(row) != len(header):
            raise RuntimeError("the play file has a broken line")
        yield {name: row[at] for name, at in places}


def sleeper_ids(rows: Iterable[Mapping[str, str]]) -> dict[str, str]:
    """nflverse's player id (gsis) to Sleeper's, from a season's roster file."""
    found: dict[str, str] = {}
    for row in rows:
        gsis, sleeper = row.get("gsis_id"), (row.get("sleeper_id") or "").removesuffix(".0")
        if gsis and sleeper.isdecimal():
            found[gsis] = sleeper
    return found


def club(code: str) -> str:
    """nflverse's club code as this app writes it (``LA`` is ``LAR``)."""
    return normalize_team(code) or code


def _packed_chunks(response: httpx.Response) -> Iterator[bytes]:
    if response.status_code == 404:
        raise NotPublishedError("no file yet")
    response.raise_for_status()
    return response.iter_bytes(CHUNK)


Build = Callable[[Iterator[Play], list[dict[str, str]]], dict[str, Any]]
"""Turns the season's plays and roster rows into what is kept; it has a ``"through"``
week."""


def download(
    season: int, columns: tuple[str, ...], build: Build, seen: str | None
) -> dict[str, Any] | None:
    """The season's figures, or ``None`` when the file is the one already read (``seen``)."""
    with (
        httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client,
        client.stream("GET", PLAYS_URL.format(season=season)) as response,
    ):
        chunks = _packed_chunks(response)
        tag = response.headers.get("etag")
        if seen is not None and tag == seen:
            return None
        roster = client.get(ROSTER_URL.format(season=season))
        roster.raise_for_status()
        listed = list(csv.DictReader(roster.text.splitlines()))
        kept = build(plays_of(chunks, columns), listed)
    return {**kept, "season": season, "etag": tag}


Fetch = Callable[[int, str | None], dict[str, Any] | None]
"""``(season, tag already read)`` to the figures, ``None`` for no change."""


def seconds_to_night(now: datetime) -> float:
    at = now.replace(hour=NIGHT_HOUR_UTC, minute=0, second=0, microsecond=0)
    return ((at if at > now else at + timedelta(days=1)) - now).total_seconds()


class PlayKeeper:
    """One page's figures: read once a night, held in memory, kept on the volume."""

    def __init__(
        self,
        path: Path | None,
        fetch: Fetch,
        *,
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
    ) -> None:
        self._path = path
        self._fetch = fetch
        self._today = today
        self.held: dict[str, Any] | None = self._read()

    def _read(self) -> dict[str, Any] | None:
        if self._path is None or not self._path.is_file():
            return None
        try:
            kept = json.loads(self._path.read_text("utf-8"))
            int(kept["season"]), int(kept["through"])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            log.warning("kept play figures can't be read (%s)", type(exc).__name__)
            return None
        return dict(kept)

    def _write(self, kept: dict[str, Any]) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        part = self._path.with_suffix(".part")
        part.write_text(json.dumps(kept, separators=(",", ":")), "utf-8")
        os.replace(part, self._path)

    def _get(self, season: int) -> dict[str, Any] | None:
        held = self.held
        seen = held["etag"] if held is not None and held["season"] == season else None
        return self._fetch(season, seen)

    def refresh(self) -> bool:
        """Read the newest file; ``False`` leaves what is held. Never raises."""
        season = season_of(self._today())
        try:
            try:
                found = self._get(season)
            except NotPublishedError:
                found = self._get(season - 1)
            if found is None:
                return True
            held = self.held
            if held is not None and (found["season"], found["through"]) < (
                held["season"],
                held["through"],
            ):
                raise ValueError("fewer weeks than already held")
            if not found["through"]:
                raise ValueError("no games in the file")
        except Exception as exc:  # an extra: the last good copy stays
            log.warning("play figures were not refreshed (%s)", type(exc).__name__)
            return False
        self.held = found
        try:
            self._write(found)
        except OSError as exc:
            log.warning("play figures could not be kept (%s)", type(exc).__name__)
        return True

    async def run(self) -> None:
        wait = FIRST_DELAY_S if self.held is None else seconds_to_night(datetime.now(UTC))
        while True:
            await asyncio.sleep(wait)
            ok = await asyncio.to_thread(self.refresh)
            wait = seconds_to_night(datetime.now(UTC)) if ok else AFTER_FAILURE_S
