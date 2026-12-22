"""The folder of dated FantasyPros copies: one gzipped file per changed answer, and a
manifest line for every call that was sent (so the daily quota can be counted from it).

::

    data/fantasypros/
      manifest.jsonl                              one line per call sent
      projections/2027/20270720T150012Z.json.gz   {"fetchedAt", "name", "params", "body"}
      news/20270720T150012Z.json.gz

The body is exactly what FantasyPros sent. Projections carry no time of their own, so the
time the call was made (``fetchedAt``) is the stamp; news items carry their own ``created``.
An answer identical to the last saved one for the same call is not written again: its
line says ``unchanged``. The files belong to FantasyPros, are for this one person, and
are never committed (``data/`` is git-ignored), served or shown to other accounts.
"""

from __future__ import annotations

import gzip
import json
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from ontheclock.adapters.sleeper.snapshots import (
    SnapshotError,
    content_hash,
    exclusive_lock,
    write_gzip_atomic,
)

MANIFEST = "manifest.jsonl"
LOCK = ".fantasypros.lock"
MAX_MANIFEST_BYTES = 50_000_000
MAX_LINE_BYTES = 64_000
MAX_FILE_BYTES = 80_000_000
MAX_SAVED_PER_CALL = 3_000
_NAME = re.compile(r"[a-z][a-z0-9-]{0,40}")

Status = Literal["started", "saved", "unchanged", "failed"]
#: A ``started`` line is written before a call leaves the PC, so a call that dies in flight
#: still counts against the quota. Every call has exactly one; its result is the next line.


class StoreError(SnapshotError):
    """A manifest or file that cannot be used."""


@dataclass(frozen=True)
class Entry:
    taken_at: datetime
    name: str
    """The call: ``projections``, ``ecr``, ``adp``, ``news``, ``news-injury``."""
    season: str
    status: Status
    http_note: str
    """Short and key-free: ``ok`` or the failure text."""
    sha256: str
    file: str
    count: int
    """Players (or news items) in the answer; 0 for a failed call."""

    def to_json(self) -> str:
        return json.dumps(
            {
                "takenAt": self.taken_at.isoformat(),
                "name": self.name,
                "season": self.season,
                "status": self.status,
                "note": self.http_note,
                "sha256": self.sha256,
                "file": self.file,
                "count": self.count,
            },
            sort_keys=True,
        )

    @classmethod
    def from_json(cls, line: str) -> Entry:
        try:
            raw = json.loads(line)
            entry = cls(
                taken_at=_utc(datetime.fromisoformat(raw["takenAt"])),
                name=str(raw["name"]),
                season=str(raw["season"]),
                status=raw["status"],
                http_note=str(raw["note"]),
                sha256=str(raw["sha256"]),
                file=str(raw["file"]),
                count=int(raw["count"]),
            )
        except (ValueError, KeyError, TypeError) as exc:
            raise StoreError(f"bad manifest line: {line[:80]!r}") from exc
        if entry.status not in ("started", "saved", "unchanged", "failed") or not _NAME.fullmatch(
            entry.name
        ):
            raise StoreError(f"bad manifest line: {line[:80]!r}")
        return entry


def _utc(when: datetime) -> datetime:
    if when.tzinfo is None:
        raise ValueError("times must carry a time zone")
    return when.astimezone(UTC)


class FantasyProsStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.cut_off_line: str | None = None

    @property
    def manifest(self) -> Path:
        return self.root / MANIFEST

    def locked(self) -> Any:
        return exclusive_lock(self.root, LOCK, what="FantasyPros capture")

    def entries(self, name: str | None = None) -> list[Entry]:
        if not self.manifest.exists():
            return []
        if self.manifest.stat().st_size > MAX_MANIFEST_BYTES:
            raise StoreError(f"{self.manifest} is too large to be a manifest")
        text = self.manifest.read_text(encoding="utf-8")
        lines = text.splitlines()
        found = []
        for number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                entry = Entry.from_json(line)
            except StoreError:
                if number == len(lines) and not text.endswith("\n"):
                    self.cut_off_line = line  # an append cut off by a crash
                    continue
                raise
            if name is None or entry.name == name:
                found.append(entry)
        return found

    def calls_in_last_day(self, now: datetime) -> int:
        """Calls sent in the 24 hours up to ``now`` (a rolling window: the stricter reading
        of "100 a day", whatever hour the key's day resets). A call counts from the moment
        it was started, whether or not an answer came back."""
        now = _utc(now)
        since = now - timedelta(hours=24)
        return sum(1 for e in self.entries() if e.status == "started" and e.taken_at > since)

    def last_call_at(self) -> datetime | None:
        """When the newest call (of any kind) was started, for the one-a-second rule."""
        started = [e.taken_at for e in self.entries() if e.status == "started"]
        return max(started) if started else None

    def last_sent(self, name: str, season: str) -> Entry | None:
        """The newest attempt of a call, started, failed or answered: all count for its gap."""
        sent = [e for e in self.entries(name) if e.season == season]
        return max(sent, key=lambda e: e.taken_at) if sent else None

    def record_started(self, name: str, season: str, taken_at: datetime) -> Entry:
        """Write the line that counts the call. Call this before the request is sent."""
        entry = Entry(_utc(taken_at), name, season, "started", "sent", "", "", 0)
        self._append(entry)
        return entry

    def as_of(self, name: str, season: str, when: datetime) -> Entry | None:
        """The newest saved-or-unchanged copy of a call taken at or before ``when``."""
        when = _utc(when)
        ok = [
            e
            for e in self.entries(name)
            if e.season == season and e.status in ("saved", "unchanged") and e.taken_at <= when
        ]
        return max(ok, key=lambda e: e.taken_at) if ok else None

    def load(self, entry: Entry) -> dict[str, Any]:
        """The saved record (``fetchedAt``, ``name``, ``params``, ``body``), hash-checked."""
        if entry.status not in ("saved", "unchanged"):
            raise StoreError("only a saved copy has a file")
        path = (self.root / entry.file).resolve()
        if self.root.resolve() not in path.parents:
            raise StoreError(f"{entry.file} is outside the folder")
        with gzip.open(path, "rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise StoreError(f"{entry.file} is too large")
        record = json.loads(data)
        if content_hash(record["body"]) != entry.sha256:
            raise StoreError(f"{entry.file} does not match its manifest hash")
        if not isinstance(record, dict):
            raise StoreError(f"{entry.file} is not a record")
        return record

    def record_answer(
        self, name: str, season: str, params: dict[str, str], body: Any, taken_at: datetime
    ) -> Entry:
        taken_at = _utc(taken_at)
        digest = content_hash(body)
        count = _count(body)
        saved = [e for e in self.entries(name) if e.season == season and e.status == "saved"]
        last = max(saved, key=lambda e: e.taken_at) if saved else None
        if last is not None and last.sha256 == digest:
            entry = Entry(taken_at, name, season, "unchanged", "ok", digest, last.file, count)
        else:
            if len(saved) >= MAX_SAVED_PER_CALL:
                raise StoreError(f"{name} {season} already has {len(saved)} saved files")
            stamp = taken_at.strftime("%Y%m%dT%H%M%SZ")
            sub = f"{name}/{season}" if name not in ("news", "news-injury") else name
            relative = f"{sub}/{stamp}.json.gz"
            target = self.root / relative
            if target.exists():
                raise StoreError(f"{relative} already exists")
            record = {
                "fetchedAt": taken_at.isoformat(),
                "name": name,
                "params": params,
                "body": body,
            }
            write_gzip_atomic(target, record)
            entry = Entry(taken_at, name, season, "saved", "ok", digest, relative, count)
        self._append(entry)
        return entry

    def record_failure(self, name: str, season: str, note: str, taken_at: datetime) -> Entry:
        entry = Entry(_utc(taken_at), name, season, "failed", note[:200], "", "", 0)
        self._append(entry)
        return entry

    def _append(self, entry: Entry) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with self.manifest.open("a+b") as handle:
            end = handle.seek(0, os.SEEK_END)
            if end:
                handle.seek(max(0, end - MAX_LINE_BYTES))
                tail = handle.read()
                if not tail.endswith(b"\n"):
                    start = tail.rfind(b"\n") + 1
                    if start == 0 and end > len(tail):
                        raise StoreError(f"{self.manifest} ends in a line too long to be one")
                    try:
                        Entry.from_json(tail[start:].decode("utf-8", errors="replace"))
                    except StoreError:
                        self.cut_off_line = tail[start:].decode("utf-8", errors="replace")
                        handle.truncate(end - len(tail) + start)
                    else:
                        handle.write(b"\n")
            handle.write((entry.to_json() + "\n").encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())


def _count(body: Any) -> int:
    if isinstance(body, dict):
        for key in ("players", "items"):
            value = body.get(key)
            if isinstance(value, list):
                return len(value)
    return 0
