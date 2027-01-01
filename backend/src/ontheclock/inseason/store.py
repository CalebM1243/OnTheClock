"""Where in-season captures are kept: gzipped files plus a manifest that says when each
was taken.

Layout under the store's root::

    manifest.jsonl                                   one line per capture that reached Sleeper
    week-projections/2027/w03/20270923T140012Z.json.gz
    season-projections/2027/20270923T140013Z.json.gz
    players/nfl/20270923T140015Z.json.gz
    trending-add/24h/...   trending-drop/24h/...   state/nfl/...
    player-lines/2027/w03/...
    espn-rankers/2027/...
    ffc-adp/2027/ppr/...

**Proof of when.** Each manifest line holds the time the answer arrived (``takenAt``,
UTC), the content hash, the newest time stamp Sleeper itself put in the payload
(``latestUpdate``), and ``prev``: the hash of the line before it. The lines form a hash
chain: :meth:`CaptureStore.verify` finds a damaged, edited, dropped or inserted line.
On its own the chain can't show that the *whole* record was not rebuilt from line 1;
that is what the chain's head (:meth:`CaptureStore.head`) is for: ``/healthz`` shows it
and the daily health workflow logs it on GitHub, so a rebuilt record would end in a
head that doesn't match the ones logged. A backtest reads a capture only through
:meth:`CaptureStore.as_of`, which never returns one taken after the moment asked about.

**Storage.** A payload identical to the last one saved under the same kind and key is
not written again; its line says ``unchanged`` and names the earlier file. The store
refuses to write past ``max_bytes`` in all, or when the disk has less than
``min_free_bytes`` left, so it can never fill the server's volume.

The files are Sleeper's (supplied to it by a stats company): they live on the server's
volume or in the git-ignored ``data/`` folder and are never committed.
"""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import json
import os
import re
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from ontheclock.adapters.sleeper.snapshots import (
    SnapshotError,
    content_hash,
    exclusive_lock,
    write_gzip_atomic,
)

Kind = Literal[
    "state",
    "week-projections",
    "season-projections",
    "players",
    "trending-add",
    "trending-drop",
    "player-lines",
    "espn-rankers",
    "ffc-adp",
]
KINDS: tuple[Kind, ...] = (
    "state",
    "week-projections",
    "season-projections",
    "players",
    "trending-add",
    "trending-drop",
    "player-lines",
    "espn-rankers",
    "ffc-adp",
)
MANIFEST = "manifest.jsonl"
LOCK = ".captures.lock"
MAX_MANIFEST_BYTES = 50_000_000
MAX_FILE_BYTES = 60_000_000
"""Reading a stored file back refuses anything larger (unzipped)."""
DEFAULT_MAX_BYTES = 300_000_000
DEFAULT_MIN_FREE_BYTES = 100_000_000
_KEY = re.compile(r"[0-9a-z]{1,12}(/[0-9a-z]{1,12})?")
_HEX = re.compile(r"[0-9a-f]{64}")


class CaptureError(SnapshotError):
    """A payload, file or manifest that cannot be used."""


@dataclass(frozen=True)
class Capture:
    """One line of the manifest."""

    taken_at: datetime
    kind: Kind
    key: str
    status: Literal["saved", "unchanged"]
    sha256: str
    file: str
    """Relative to the store's root: the file written, or for ``unchanged`` the earlier
    file holding the same payload."""
    rows: int
    latest_update: datetime | None
    """The newest time stamp Sleeper put in the payload, if it has any."""
    info: str = ""
    """A short note (the NFL state as ``"2027 regular 3"``)."""
    prev: str = ""
    """The SHA-256 of the manifest line before this one ("" for the first)."""

    def to_json(self) -> str:
        return json.dumps(
            {
                "takenAt": self.taken_at.isoformat(),
                "kind": self.kind,
                "key": self.key,
                "status": self.status,
                "sha256": self.sha256,
                "file": self.file,
                "rows": self.rows,
                "latestUpdate": self.latest_update.isoformat() if self.latest_update else None,
                "info": self.info,
                "prev": self.prev,
            },
            sort_keys=True,
        )

    @classmethod
    def from_json(cls, line: str) -> Capture:
        try:
            raw = json.loads(line)
            latest = raw.get("latestUpdate")
            capture = cls(
                taken_at=utc(datetime.fromisoformat(raw["takenAt"])),
                kind=raw["kind"],
                key=str(raw["key"]),
                status=raw["status"],
                sha256=str(raw["sha256"]),
                file=str(raw["file"]),
                rows=int(raw["rows"]),
                latest_update=utc(datetime.fromisoformat(latest)) if latest else None,
                info=str(raw.get("info", ""))[:80],
                prev=str(raw.get("prev", "")),
            )
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise CaptureError(f"bad manifest line: {line[:80]!r}") from exc
        if (
            capture.kind not in KINDS
            or capture.status not in ("saved", "unchanged")
            or not _KEY.fullmatch(capture.key)
            or not _HEX.fullmatch(capture.sha256)
            or (capture.prev and not _HEX.fullmatch(capture.prev))
        ):
            raise CaptureError(f"bad manifest line: {line[:80]!r}")
        return capture


def line_hash(line: str) -> str:
    return hashlib.sha256(line.encode("utf-8")).hexdigest()


def utc(when: datetime) -> datetime:
    if when.tzinfo is None:
        raise ValueError("times must carry a time zone")
    return when.astimezone(UTC)


class CaptureStore:
    def __init__(
        self,
        root: Path,
        *,
        max_bytes: int = DEFAULT_MAX_BYTES,
        min_free_bytes: int = DEFAULT_MIN_FREE_BYTES,
    ) -> None:
        self.root = root
        self.max_bytes = max_bytes
        self.min_free_bytes = min_free_bytes
        #: Set when the manifest ends in a cut-off line (a run died mid-append); that
        #: line is ignored and cut before the next one is written.
        self.cut_off_line: str | None = None

    @property
    def manifest(self) -> Path:
        return self.root / MANIFEST

    # ------------------------------------------------------------------ reading

    def _lines(self) -> list[tuple[Capture, str]]:
        if not self.manifest.exists():
            return []
        if self.manifest.stat().st_size > MAX_MANIFEST_BYTES:
            raise CaptureError(f"{self.manifest} is too large to be a manifest")
        try:
            text = self.manifest.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise CaptureError("the manifest is not UTF-8") from None
        lines = text.splitlines()
        found = []
        for number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                found.append((Capture.from_json(line), line))
            except CaptureError:
                # Every append ends in a newline, so a bad last line with none is what an
                # interrupted append leaves: ignore it. A bad line anywhere else is damage.
                if number == len(lines) and not text.endswith("\n"):
                    self.cut_off_line = line
                    continue
                raise
        return found

    def entries(self, kind: Kind | None = None, key: str | None = None) -> list[Capture]:
        return [
            capture
            for capture, _ in self._lines()
            if (kind is None or capture.kind == kind) and (key is None or capture.key == key)
        ]

    def last(self, kind: Kind, key: str) -> Capture | None:
        """The newest capture of ``kind`` under ``key`` (saved or unchanged)."""
        found = self.entries(kind, key)
        return max(found, key=lambda c: c.taken_at) if found else None

    def as_of(self, kind: Kind, key: str, when: datetime) -> Capture | None:
        """What Sleeper was serving at or before ``when``, as far as was captured: what
        someone deciding at that moment could have seen. Never a later capture."""
        when = utc(when)
        earlier = [c for c in self.entries(kind, key) if c.taken_at <= when]
        return max(earlier, key=lambda c: c.taken_at) if earlier else None

    def load(self, capture: Capture) -> Any:
        path = self.path_of(capture.file)
        with gzip.open(path, "rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise CaptureError(f"{capture.file} is too large")
        raw = json.loads(data)
        if content_hash(raw) != capture.sha256:
            raise CaptureError(f"{capture.file} does not match its manifest hash")
        return raw

    def path_of(self, relative: str) -> Path:
        """The file at ``relative``, refusing anything outside the store (for the
        download route as much as for :meth:`load`)."""
        root = self.root.resolve()
        path = (root / relative).resolve()
        if root not in path.parents or path.suffix != ".gz":
            raise CaptureError(f"{relative} is not a capture file")
        return path

    def verify(self) -> list[str]:
        """Problems with the record: a broken hash chain, or a time that goes back.
        Empty when the manifest is whole. Files are checked by :meth:`load`."""
        problems = []
        prev = ""
        last_time: datetime | None = None
        for number, (capture, line) in enumerate(self._lines(), start=1):
            if capture.prev != prev:
                problems.append(f"line {number}: the chain is broken")
            if last_time is not None and capture.taken_at < last_time:
                problems.append(f"line {number}: taken before the line above it")
            prev = line_hash(line)
            last_time = capture.taken_at
        return problems

    def head(self) -> str:
        """The SHA-256 of the manifest's last line ("" when empty): the chain's head.
        Logged somewhere this server can't rewrite (the daily health workflow's log), it
        pins the record up to then: a rebuilt chain would end in another head."""
        lines = self._lines()
        return line_hash(lines[-1][1]) if lines else ""

    def stored_bytes(self) -> int:
        if not self.root.exists():
            return 0
        return sum(path.stat().st_size for path in self.root.rglob("*.gz") if path.is_file())

    # ------------------------------------------------------------------ writing

    def record(
        self,
        kind: Kind,
        key: str,
        payload: Any,
        taken_at: datetime,
        *,
        rows: int,
        latest_update: datetime | None = None,
        info: str = "",
    ) -> Capture:
        """Keep ``payload`` (already checked) unless it equals the last one saved under
        ``kind``/``key``, and add its manifest line."""
        if kind not in KINDS or not _KEY.fullmatch(key):
            raise ValueError(f"not a capture kind and key: {kind!r} {key!r}")
        taken_at = utc(taken_at)
        lines = self._lines()
        if lines and taken_at < lines[-1][0].taken_at:
            raise CaptureError("the clock is behind the last capture; not recording")
        digest = content_hash(payload)
        saved = [c for c, _ in lines if c.kind == kind and c.key == key and c.status == "saved"]
        last = max(saved, key=lambda c: c.taken_at) if saved else None
        prev = line_hash(lines[-1][1]) if lines else ""
        if last is not None and last.sha256 == digest:
            status: Literal["saved", "unchanged"] = "unchanged"
            relative = last.file
        else:
            status = "saved"
            relative = f"{kind}/{key}/{taken_at.strftime('%Y%m%dT%H%M%SZ')}.json.gz"
            self._make_room_check()
            target = self.root / relative
            if target.exists():
                raise CaptureError(f"{relative} already exists")
            write_gzip_atomic(target, payload)
        capture = Capture(
            taken_at=taken_at,
            kind=kind,
            key=key,
            status=status,
            sha256=digest,
            file=relative,
            rows=rows,
            latest_update=latest_update,
            info=info[:80],
            prev=prev,
        )
        self._append(capture)
        return capture

    def append_copied(self, capture: Capture) -> None:
        """Adds a line copied from another store. The caller (``inseason/pull.py``) has
        checked that it continues this one's chain and that its file is in place."""
        self._append(capture)

    def _make_room_check(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        if self.stored_bytes() >= self.max_bytes:
            raise CaptureError(f"the store holds {self.max_bytes // 1_000_000} MB, its limit")
        if shutil.disk_usage(self.root).free < self.min_free_bytes:
            raise CaptureError("the disk is nearly full; not saving")

    def _append(self, capture: Capture) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with self.manifest.open("a+b") as handle:
            end = handle.seek(0, os.SEEK_END)
            if end:
                handle.seek(0)
                text = handle.read()
                if not text.endswith(b"\n"):
                    # A run died mid-append: its cut-off line was ignored when the chain
                    # was read (so ``prev`` skips it); remove it so the new line starts clean.
                    # A whole line that only lost its newline was read as a line: keep it.
                    start = text.rfind(b"\n") + 1
                    tail = text[start:].decode("utf-8", errors="replace")
                    try:
                        Capture.from_json(tail)
                    except CaptureError:
                        self.cut_off_line = tail
                        handle.truncate(start)
                        handle.seek(0, os.SEEK_END)
                    else:
                        handle.write(b"\n")
            handle.write((capture.to_json() + "\n").encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())

    @contextlib.contextmanager
    def locked(self) -> Iterator[None]:
        with exclusive_lock(self.root, LOCK, what="capture run"):
            yield
