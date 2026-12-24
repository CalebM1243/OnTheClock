"""Dated copies of Fantasy Football Calculator's ADP, kept for fair backtests.

Its API takes a year, not a date, and answers with one window of a few days, so a
past window can't be asked for later. The window it kept for 2026 (8 to 15 September)
starts after the first game, so 2026's draft-time prices are gone. This module keeps
one copy a day from July so that 2027 and later seasons are not lost the same way.

Fantasy Football Calculator's API is free to use with a mention and asks not to be
called too often, since the numbers change once a day (see docs/SNAPSHOTS.md for the
link and the credit). We make four calls a day, two seconds apart, with a generic client
name, and no call at all for a format read less than 20 hours ago.

Layout under the output folder::

    adp/<season>/<format>/<UTC time>.json.gz    the answer as sent (JSON, gzipped)
    manifest.jsonl                              one line per read that kept something

A read identical to the last saved one for that format writes a manifest line saying
``unchanged`` and no file. Guards: the date window, the 20 hour gap, a shape check
(refused answers write nothing), a 2 MB cap, a lock against two runs at once, and
atomic file writes (reused from the Sleeper snapshot module).

The files belong to Fantasy Football Calculator and its data partner: they go in
the git-ignored ``data/`` folder or the private capture folder, never in the repository.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import httpx

from ontheclock.adapters.sleeper.snapshots import (
    SnapshotError,
    content_hash,
    exclusive_lock,
    in_window,
    parse_window,
    write_gzip_atomic,
)

FORMATS = ("ppr", "half-ppr", "standard", "2qb")
BASE_URL = "https://fantasyfootballcalculator.com/api/v1/adp"
CLIENT_NAME = "adp-snapshot/1.0"
DEFAULT_WINDOW = "07-01:09-15"
MIN_GAP = timedelta(hours=20)
CALL_GAP_SECONDS = 2.0
TIMEOUT_SECONDS = 60.0
MAX_BYTES = 2_000_000
MIN_PLAYERS = 100
MAX_MANIFEST_BYTES = 50_000_000
MAX_SAVED_PER_FORMAT = 400
MANIFEST = "manifest.jsonl"
LOCK = ".ffc.lock"
_SEASON = re.compile(r"\d{4}")

Status = Literal["saved", "unchanged", "too soon", "outside window", "not open yet", "failed"]


class RefusedError(Exception):
    """An answer that is not kept."""


class NotOpenError(Exception):
    """The season is not served yet."""


Fetch = Callable[[str], tuple[int, bytes]]
"""Takes a URL, returns (HTTP status, body of at most MAX_BYTES + 1 bytes)."""


def http_fetch(url: str) -> tuple[int, bytes]:
    """One GET with a timeout and a size cap. No login, no cookies."""
    with (
        httpx.Client(
            timeout=TIMEOUT_SECONDS, headers={"User-Agent": CLIENT_NAME}, follow_redirects=False
        ) as client,
        client.stream("GET", url) as response,
    ):
        body = bytearray()
        for chunk in response.iter_bytes():
            body.extend(chunk)
            if len(body) > MAX_BYTES:
                break
        return response.status_code, bytes(body)


@dataclass(frozen=True)
class Entry:
    taken_at: datetime
    season: str
    format: str
    status: Literal["saved", "unchanged"]
    sha256: str
    players: int
    start_date: str | None
    end_date: str | None
    total_drafts: int | None
    file: str
    """The file written, or for ``unchanged`` the earlier file with the same content."""

    def to_json(self) -> str:
        return json.dumps(
            {
                "takenAt": self.taken_at.isoformat(),
                "season": self.season,
                "format": self.format,
                "status": self.status,
                "sha256": self.sha256,
                "players": self.players,
                "startDate": self.start_date,
                "endDate": self.end_date,
                "totalDrafts": self.total_drafts,
                "file": self.file,
            },
            sort_keys=True,
        )

    @classmethod
    def from_json(cls, line: str) -> Entry:
        try:
            raw = json.loads(line)
            entry = cls(
                taken_at=datetime.fromisoformat(raw["takenAt"]).astimezone(UTC),
                season=str(raw["season"]),
                format=str(raw["format"]),
                status=raw["status"],
                sha256=str(raw["sha256"]),
                players=int(raw["players"]),
                start_date=raw.get("startDate"),
                end_date=raw.get("endDate"),
                total_drafts=raw.get("totalDrafts"),
                file=str(raw["file"]),
            )
        except (ValueError, KeyError, TypeError) as exc:
            raise SnapshotError(f"bad manifest line: {line[:80]!r}") from exc
        if entry.status not in ("saved", "unchanged") or not _SEASON.fullmatch(entry.season):
            raise SnapshotError(f"bad manifest line: {line[:80]!r}")
        return entry


@dataclass(frozen=True)
class Result:
    format: str
    status: Status
    detail: str = ""

    def line(self) -> str:
        return f"{self.format}: {self.status}" + (f" ({self.detail})" if self.detail else "")


# --------------------------------------------------------------------------- answer


def check_answer(body: bytes) -> tuple[Any, int]:
    """Parse and check an API answer. Returns (the parsed JSON, player count).
    Raises :class:`NotOpenError` for ``Invalid year`` and :class:`RefusedError` for anything else
    that is not a usable answer."""
    if len(body) > MAX_BYTES:
        raise RefusedError(f"answer over {MAX_BYTES} bytes")
    try:
        raw = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        raise RefusedError("not JSON") from None
    if not isinstance(raw, dict):
        raise RefusedError("not a JSON object")
    status = raw.get("status")
    if status != "Success":
        errors = raw.get("errors")
        if isinstance(errors, list) and "Invalid year" in errors:
            raise NotOpenError
        raise RefusedError(f"status {status!r}")
    players = raw.get("players")
    if not isinstance(players, list) or len(players) < MIN_PLAYERS:
        count = len(players) if isinstance(players, list) else "no"
        raise RefusedError(f"{count} players (need {MIN_PLAYERS})")
    for player in players:
        if (
            not isinstance(player, dict)
            or not isinstance(player.get("name"), str)
            or not player["name"]
            or not isinstance(player.get("position"), str)
            or not player["position"]
            or isinstance(player.get("adp"), bool)
            or not isinstance(player.get("adp"), int | float)
        ):
            raise RefusedError("a player without name, position and a numeric adp")
    return raw, len(players)


def _meta(raw: dict[str, Any]) -> tuple[str | None, str | None, int | None]:
    found = raw.get("meta")
    meta: dict[str, Any] = found if isinstance(found, dict) else {}
    start, end, total = meta.get("start_date"), meta.get("end_date"), meta.get("total_drafts")
    return (
        start if isinstance(start, str) else None,
        end if isinstance(end, str) else None,
        total if isinstance(total, int) and not isinstance(total, bool) else None,
    )


# --------------------------------------------------------------------------- store


class Store:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.cut_off_line: str | None = None

    @property
    def manifest(self) -> Path:
        return self.root / MANIFEST

    def entries(self) -> list[Entry]:
        if not self.manifest.exists():
            return []
        if self.manifest.stat().st_size > MAX_MANIFEST_BYTES:
            raise SnapshotError(f"{self.manifest} is too large to be a manifest")
        text = self.manifest.read_text(encoding="utf-8")
        lines = text.splitlines()
        found = []
        for number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                found.append(Entry.from_json(line))
            except SnapshotError:
                if number == len(lines) and not text.endswith("\n"):
                    self.cut_off_line = line  # an append cut off by a crash
                    continue
                raise
        return found

    def last(self, season: str, fmt: str) -> Entry | None:
        mine = [e for e in self.entries() if e.season == season and e.format == fmt]
        return max(mine, key=lambda e: e.taken_at) if mine else None

    def record(self, season: str, fmt: str, raw: Any, players: int, now: datetime) -> Entry:
        digest = content_hash(raw)
        mine = [e for e in self.entries() if e.season == season and e.format == fmt]
        saved = [e for e in mine if e.status == "saved"]
        last_saved = max(saved, key=lambda e: e.taken_at) if saved else None
        start, end, total = _meta(raw)
        if last_saved is not None and last_saved.sha256 == digest:
            entry = Entry(
                now, season, fmt, "unchanged", digest, players, start, end, total, last_saved.file
            )
        else:
            if len(saved) >= MAX_SAVED_PER_FORMAT:
                raise SnapshotError(f"{season} {fmt} already has {len(saved)} saved files")
            relative = f"adp/{season}/{fmt}/{now.strftime('%Y%m%dT%H%M%SZ')}.json.gz"
            target = self.root / relative
            if target.exists():
                raise SnapshotError(f"{relative} already exists")
            write_gzip_atomic(target, raw)
            entry = Entry(now, season, fmt, "saved", digest, players, start, end, total, relative)
        self._append(entry)
        return entry

    def _append(self, entry: Entry) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with self.manifest.open("a+b") as handle:
            end = handle.seek(0, os.SEEK_END)
            if end:
                handle.seek(max(0, end - 64_000))
                tail = handle.read()
                if not tail.endswith(b"\n"):
                    start = tail.rfind(b"\n") + 1
                    try:
                        Entry.from_json(tail[start:].decode("utf-8", errors="replace"))
                    except SnapshotError:
                        self.cut_off_line = tail[start:].decode("utf-8", errors="replace")
                        handle.truncate(end - len(tail) + start)
                    else:
                        handle.write(b"\n")
            handle.write((entry.to_json() + "\n").encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())


# ----------------------------------------------------------------------------- job


def take_snapshots(
    store: Store,
    season: str,
    now: datetime,
    *,
    fetch: Fetch = http_fetch,
    formats: Sequence[str] = FORMATS,
    window: str | None = DEFAULT_WINDOW,
    min_gap: timedelta = MIN_GAP,
    pause: Callable[[float], None] = time.sleep,
    call_gap: float = CALL_GAP_SECONDS,
) -> list[Result]:
    """Read each format once, within the guards above. One format failing does not stop
    the next. ``window=None`` ignores the date window."""
    if not _SEASON.fullmatch(season):
        raise ValueError(f"not a season: {season!r}")
    if now.tzinfo is None:
        raise ValueError("times must carry a time zone")
    now = now.astimezone(UTC)
    if window is not None:
        span = parse_window(window)
        if not in_window(now.date(), span):
            return [Result(f, "outside window", f"{span[0]} to {span[1]}") for f in formats]
    results: list[Result] = []
    with exclusive_lock(store.root, LOCK, what="ffc run"):
        called = False
        for fmt in dict.fromkeys(formats):
            last = store.last(season, fmt)
            if last is not None and now - last.taken_at < min_gap:
                results.append(
                    Result(fmt, "too soon", f"last read {last.taken_at:%Y-%m-%d %H:%M} UTC")
                )
                continue
            if called:
                pause(call_gap)
            called = True
            results.append(_one(store, season, fmt, now, fetch))
    return results


def _one(store: Store, season: str, fmt: str, now: datetime, fetch: Fetch) -> Result:
    url = f"{BASE_URL}/{fmt}?teams=12&year={season}&position=all"
    try:
        code, body = fetch(url)
        if code != 200 and not body:
            return Result(fmt, "failed", f"HTTP {code}")
        raw, players = check_answer(body)
        entry = store.record(season, fmt, raw, players, now)
    except NotOpenError:
        return Result(fmt, "not open yet", f"{season} is not served yet")
    except RefusedError as exc:
        return Result(fmt, "failed", f"refused: {exc}")
    except (SnapshotError, OSError) as exc:
        return Result(fmt, "failed", str(exc))
    except httpx.HTTPError as exc:
        return Result(fmt, "failed", f"{type(exc).__name__}: {exc}")
    except Exception as exc:  # anything else must not stop the other formats
        return Result(fmt, "failed", f"{type(exc).__name__}: {exc}")
    where = "new file" if entry.status == "saved" else "same as"
    return Result(
        fmt,
        entry.status,
        f"{players} players, window {entry.start_date} to {entry.end_date}, {where} {entry.file}",
    )


def exit_code(results: Sequence[Result], season: str, now: datetime) -> int:
    """0 unless something failed; "not open yet" is fine before 1 August of the season
    and a failure from then on, so that someone looks."""
    late = now.astimezone(UTC).date() >= date(int(season), 8, 1)
    for result in results:
        if result.status == "failed" or (result.status == "not open yet" and late):
            return 1
    return 0


def describe(entries: Sequence[Entry], first_game: date | None = None) -> list[str]:
    """Manifest lines for ``--list``. With ``first_game``, a window that ends on or after
    it is marked: it holds prices from after the season began, so it is not clean."""
    lines = []
    for entry in entries:
        mark = ""
        if first_game is not None:
            try:
                ends = date.fromisoformat(entry.end_date or "")
            except ValueError:
                mark = "  [window unknown: not clean]"
            else:
                mark = "  [NOT CLEAN]" if ends >= first_game else "  [clean]"
        lines.append(
            f"{entry.taken_at:%Y-%m-%d %H:%M} UTC  {entry.season}  {entry.format:<8} "
            f"{entry.status:<9} {entry.players} players  window {entry.start_date} to "
            f"{entry.end_date}  drafts {entry.total_drafts}  {entry.file}{mark}"
        )
    return lines
