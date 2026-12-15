"""Dated copies of Sleeper's season projections payload, kept for fair backtests.

Sleeper rewrites a season's "season projections" while that season is played: the
2024 and 2026 payloads read in December carry in-season knowledge, so a backtest that
starts from them knows how the season went. The only way to score a projection (or
the ADP in the same payload) as it stood on draft day is to keep a copy from before
the season. This module keeps those copies.

**What is kept.** One call to Sleeper's projections endpoint returns every player's
projected season totals *and* the season's ADP columns (``adp_ppr``, ``adp_half_ppr``,
``adp_2qb``...), so one payload per day covers both. It is stored as Sleeper sent it,
gzipped, under ``<root>/projections/<season>/<UTC time>.json.gz``; nothing is renamed
or dropped, so later questions can be asked of it.

**The manifest.** Every attempt that reached Sleeper adds one JSON line to
``<root>/manifest.jsonl``: when, which season, the content hash, how many rows, how
many carry projected points and ADP, the newest ``updated_at`` in the payload, and the
file written. A payload identical to the season's last saved one is not written again;
its line says ``unchanged`` and names the earlier file, so the record still shows that
Sleeper had not moved on that day.

**Guards** (a scheduled job runs unattended):

* outside the date window (default 1 July to 15 September) nothing is fetched;
* a season checked less than ``min_gap`` ago (default 20 hours) is not fetched again,
  so a job that fires twice, or a loop, costs nothing;
* a payload that is not a list of projection rows, has fewer than ``MIN_ROWS`` rows,
  or more than ``MAX_ROWS``, is refused and nothing is written;
* one season keeps at most ``MAX_SAVED_PER_SEASON`` files (about a year of dailies);
* a lock file stops two runs at once (a lock older than ``LOCK_STALE`` is left over
  from a run that died and is taken over, by moving it aside under a unique name so
  only one of two waiting runs gets it); files are written to a temporary name,
  flushed to disk and renamed, so a crash never leaves half a file under a real name;
* every manifest line ends in a newline, so a bad last line without one can only be
  an append cut off by a crash: it is ignored, and cut before the next line is written.
  A bad line anywhere else stops the run.

The files are Sleeper's (supplied to it by a stats company): they belong in the
git-ignored ``data/`` folder and are never committed.
"""

from __future__ import annotations

import asyncio
import contextlib
import gzip
import hashlib
import json
import os
import re
import uuid
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import ValidationError

from ontheclock.adapters.epoch import from_epoch_ms
from ontheclock.adapters.sleeper.projections import MAX_ROWS, STAT_ROWS

MIN_ROWS = 100
"""Sleeper lists about 3,300 players. A payload of fewer than this is a broken or
partial answer and is not kept."""

MAX_SAVED_PER_SEASON = 400
MAX_FILE_BYTES = 60_000_000
"""Reading a stored file back refuses anything larger (unzipped)."""

MAX_MANIFEST_BYTES = 50_000_000
DEFAULT_WINDOW = ("07-01", "09-15")
DEFAULT_MIN_GAP = timedelta(hours=20)
LOCK_STALE = timedelta(hours=1)
FETCH_TIMEOUT_SECONDS = 180.0
"""One season's fetch, retries included, may take this long before it is given up."""

MANIFEST = "manifest.jsonl"
#: A manifest line is a few hundred bytes; this much of the file's end always holds
#: the whole last line.
MAX_LINE_BYTES = 64_000
LOCK = ".snapshot.lock"
_SEASON = re.compile(r"\d{4}")
_MONTH_DAY = re.compile(r"(\d{2})-(\d{2})")

Status = Literal["saved", "unchanged", "outside window", "too soon", "failed"]


class SnapshotError(Exception):
    """A payload, file or manifest that cannot be used."""


class ProjectionsReader(Protocol):
    async def get_raw_season_projections(self, season: str) -> Any: ...


@dataclass(frozen=True)
class Summary:
    rows: int
    projected: int
    """Rows with projected PPR points."""
    with_adp: int
    """Rows with a real PPR ADP (Sleeper writes 999 for none)."""
    latest_update: datetime | None
    """The newest ``updated_at`` stamp in the payload."""
    payload_season: str | None


@dataclass(frozen=True)
class Entry:
    """One line of the manifest."""

    taken_at: datetime
    season: str
    status: Literal["saved", "unchanged"]
    sha256: str
    file: str
    """Relative to the store's root: the file written, or for ``unchanged`` the earlier
    file holding the same payload."""
    rows: int
    projected: int
    with_adp: int
    latest_update: datetime | None

    def to_json(self) -> str:
        return json.dumps(
            {
                "takenAt": self.taken_at.isoformat(),
                "season": self.season,
                "status": self.status,
                "sha256": self.sha256,
                "file": self.file,
                "rows": self.rows,
                "projected": self.projected,
                "withAdp": self.with_adp,
                "latestUpdate": self.latest_update.isoformat() if self.latest_update else None,
            },
            sort_keys=True,
        )

    @classmethod
    def from_json(cls, line: str) -> Entry:
        try:
            raw = json.loads(line)
            latest = raw.get("latestUpdate")
            entry = cls(
                taken_at=_utc(datetime.fromisoformat(raw["takenAt"])),
                season=str(raw["season"]),
                status=raw["status"],
                sha256=str(raw["sha256"]),
                file=str(raw["file"]),
                rows=int(raw["rows"]),
                projected=int(raw["projected"]),
                with_adp=int(raw["withAdp"]),
                latest_update=_utc(datetime.fromisoformat(latest)) if latest else None,
            )
        except (ValueError, KeyError, TypeError) as exc:
            raise SnapshotError(f"bad manifest line: {line[:80]!r}") from exc
        if entry.status not in ("saved", "unchanged") or not _SEASON.fullmatch(entry.season):
            raise SnapshotError(f"bad manifest line: {line[:80]!r}")
        return entry


@dataclass(frozen=True)
class Result:
    season: str
    status: Status
    detail: str
    entry: Entry | None = None

    def line(self) -> str:
        return f"{self.season}: {self.status}" + (f" ({self.detail})" if self.detail else "")


# ------------------------------------------------------------------------- payload


def summarize(raw: Any) -> Summary:
    """Check that ``raw`` is a season projections payload and count what it holds.
    Raises :class:`SnapshotError` if it is not one."""
    if not isinstance(raw, list):
        raise SnapshotError(f"expected a list of rows, got {type(raw).__name__}")
    if not MIN_ROWS <= len(raw) <= MAX_ROWS:
        raise SnapshotError(f"{len(raw)} rows (expected {MIN_ROWS} to {MAX_ROWS})")
    try:
        rows = STAT_ROWS.validate_python(raw)
    except ValidationError as exc:
        raise SnapshotError(f"not projection rows ({exc.error_count()} problems)") from None
    projected = sum(1 for row in rows if row.stats.get("pts_ppr") is not None)
    with_adp = sum(1 for row in rows if 0 < row.stats.get("adp_ppr", 999.0) < 999.0)
    stamps = [row.updated_at for row in rows if row.updated_at]
    latest = from_epoch_ms(max(stamps)) if stamps else None
    seasons = {row.season for row in rows if row.season}
    return Summary(
        rows=len(rows),
        projected=projected,
        with_adp=with_adp,
        latest_update=latest,
        payload_season=seasons.pop() if len(seasons) == 1 else None,
    )


def content_hash(raw: Any) -> str:
    """The same payload gives the same hash whatever order Sleeper sent its keys in."""
    text = json.dumps(raw, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- window


def parse_window(text: str) -> tuple[str, str]:
    """``"07-01:09-15"`` -> ``("07-01", "09-15")``. A window may wrap the new year."""
    parts = text.split(":")
    if len(parts) != 2 or not all(_valid_month_day(part) for part in parts):
        raise ValueError(f"window must look like 07-01:09-15, not {text!r}")
    return parts[0], parts[1]


def _valid_month_day(text: str) -> bool:
    match = _MONTH_DAY.fullmatch(text)
    if not match:
        return False
    try:
        date(2024, int(match[1]), int(match[2]))  # a leap year: 02-29 is allowed
    except ValueError:
        return False
    return True


def in_window(day: date, window: tuple[str, str]) -> bool:
    today = f"{day.month:02d}-{day.day:02d}"
    start, end = window
    if start <= end:
        return start <= today <= end
    return today >= start or today <= end


# ---------------------------------------------------------------------------- store


class SnapshotStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        #: Set when the manifest ends in a cut-off line (a run died mid-append); that
        #: line is ignored and cut before the next one is written.
        self.cut_off_line: str | None = None

    @property
    def manifest(self) -> Path:
        return self.root / MANIFEST

    def entries(self, season: str | None = None) -> list[Entry]:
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
                entry = Entry.from_json(line)
            except SnapshotError:
                # Every append ends in a newline, so a bad last line with none is what an
                # interrupted append leaves: ignore it. A bad line anywhere else is damage.
                if number == len(lines) and not text.endswith("\n"):
                    self.cut_off_line = line
                    continue
                raise
            if season is None or entry.season == season:
                found.append(entry)
        return found

    def last_checked(self, season: str) -> Entry | None:
        entries = self.entries(season)
        return max(entries, key=lambda e: e.taken_at) if entries else None

    def as_of(self, season: str, when: datetime) -> Entry | None:
        """The newest payload Sleeper was serving at or before ``when``: what a draft
        held at that moment could have seen. Use it to pick a backtest's baseline."""
        when = _utc(when)
        earlier = [e for e in self.entries(season) if e.taken_at <= when]
        return max(earlier, key=lambda e: e.taken_at) if earlier else None

    def load(self, entry: Entry) -> Any:
        path = (self.root / entry.file).resolve()
        if self.root.resolve() not in path.parents:
            raise SnapshotError(f"{entry.file} is outside the snapshot folder")
        with gzip.open(path, "rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise SnapshotError(f"{entry.file} is too large")
        raw = json.loads(data)
        if content_hash(raw) != entry.sha256:
            raise SnapshotError(f"{entry.file} does not match its manifest hash")
        return raw

    def record(self, season: str, raw: Any, taken_at: datetime) -> Entry:
        """Keep ``raw`` (already checked by :func:`summarize`) unless it is the same as
        the season's last saved payload, and add its manifest line."""
        if not _SEASON.fullmatch(season):
            raise ValueError(f"not a season: {season!r}")
        summary = summarize(raw)
        digest = content_hash(raw)
        taken_at = _utc(taken_at)
        saved = [e for e in self.entries(season) if e.status == "saved"]
        last = max(saved, key=lambda e: e.taken_at) if saved else None
        if last is not None and last.sha256 == digest:
            entry = _entry(season, "unchanged", digest, last.file, summary, taken_at)
        else:
            if len(saved) >= MAX_SAVED_PER_SEASON:
                raise SnapshotError(
                    f"season {season} already has {len(saved)} saved files; not saving more"
                )
            relative = f"projections/{season}/{taken_at.strftime('%Y%m%dT%H%M%SZ')}.json.gz"
            target = self.root / relative
            if target.exists():
                raise SnapshotError(f"{relative} already exists")
            write_gzip_atomic(target, raw)
            entry = _entry(season, "saved", digest, relative, summary, taken_at)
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
                    # A run died mid-append. A complete line that only lacks its newline
                    # is kept; a cut-off one is removed so the new line starts clean.
                    start = tail.rfind(b"\n") + 1
                    if start == 0 and end > len(tail):
                        raise SnapshotError(f"{self.manifest} ends in a line too long to be one")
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

    def locked(self) -> contextlib.AbstractContextManager[None]:
        """Only one run at a time (:func:`exclusive_lock`)."""
        return exclusive_lock(self.root, LOCK, what="snapshot run")


def _entry(
    season: str,
    status: Literal["saved", "unchanged"],
    digest: str,
    file: str,
    summary: Summary,
    taken_at: datetime,
) -> Entry:
    return Entry(
        taken_at=taken_at,
        season=season,
        status=status,
        sha256=digest,
        file=file,
        rows=summary.rows,
        projected=summary.projected,
        with_adp=summary.with_adp,
        latest_update=summary.latest_update,
    )


@contextlib.contextmanager
def exclusive_lock(root: Path, name: str, *, what: str = "run") -> Iterator[None]:
    """Only one holder at a time of the lock file ``root/name``. A lock older than
    :data:`LOCK_STALE` is left over from a run that died, and is taken over. Its age is
    read from the wall clock (file times are), not from the time a run was given."""
    root.mkdir(parents=True, exist_ok=True)
    lock = root / name
    token = f"{os.getpid()} {uuid.uuid4().hex}"
    for _ in range(3):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if not _stale(lock):
                raise SnapshotError(f"another {what} is in progress") from None
            _take_over(lock, what)
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(token)
        break
    else:
        raise SnapshotError(f"could not take the {what} lock")
    try:
        yield
    finally:
        # Remove the lock only while it is still ours (a run that outlived
        # LOCK_STALE may have been taken over).
        with contextlib.suppress(OSError):
            if lock.read_text(encoding="utf-8") == token:
                lock.unlink()


def _take_over(lock: Path, what: str) -> None:
    """Move a stale lock aside under a unique name, so that of two runs that both
    saw it stale only one moves it. If what was moved turns out to be fresh (the
    other run took over first and made a new lock), put it back and stop."""
    aside = lock.with_name(f"{lock.name}.stale-{uuid.uuid4().hex}")
    try:
        os.rename(lock, aside)
    except FileNotFoundError:
        return  # someone else moved it or finished; try to create again
    try:
        if not _stale(aside):
            with contextlib.suppress(OSError):
                os.link(aside, lock)  # fails if a lock exists again: theirs holds
            raise SnapshotError(f"another {what} is in progress")
    finally:
        aside.unlink(missing_ok=True)


def _stale(lock: Path) -> bool:
    """Whether ``lock`` is older than :data:`LOCK_STALE` by the wall clock (file times
    are), not by the time a run was given. A lock that is gone counts as stale."""
    try:
        started = datetime.fromtimestamp(lock.stat().st_mtime, tz=UTC)
    except FileNotFoundError:
        return True
    return datetime.now(UTC) - started >= LOCK_STALE


def write_gzip_atomic(target: Path, raw: Any) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".part")
    body = json.dumps(raw, ensure_ascii=False).encode("utf-8")
    try:
        with temporary.open("wb") as handle:
            with gzip.GzipFile(fileobj=handle, mode="wb") as zipped:
                zipped.write(body)
            handle.flush()
            os.fsync(handle.fileno())  # on disk before its name is
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _utc(when: datetime) -> datetime:
    if when.tzinfo is None:
        raise ValueError("times must carry a time zone")
    return when.astimezone(UTC)


# -------------------------------------------------------------------------- the job


async def take_snapshots(
    reader: ProjectionsReader,
    store: SnapshotStore,
    seasons: Sequence[str],
    now: datetime,
    *,
    window: tuple[str, str] | None = DEFAULT_WINDOW,
    min_gap: timedelta = DEFAULT_MIN_GAP,
    timeout_seconds: float = FETCH_TIMEOUT_SECONDS,
) -> list[Result]:
    """Fetch and keep each season's payload once, within the guards above.
    ``window=None`` ignores the date window. One season failing does not stop the next."""
    now = _utc(now)
    if not seasons:
        raise ValueError("no seasons given")
    for season in seasons:
        if not _SEASON.fullmatch(season):
            raise ValueError(f"not a season: {season!r}")
    if window is not None and not in_window(now.date(), window):
        return [Result(s, "outside window", f"{window[0]} to {window[1]}") for s in seasons]
    results = []
    with store.locked():
        for season in dict.fromkeys(seasons):
            last = store.last_checked(season)
            if last is not None and now - last.taken_at < min_gap:
                results.append(
                    Result(season, "too soon", f"last checked {last.taken_at:%Y-%m-%d %H:%M} UTC")
                )
                continue
            results.append(await _one(reader, store, season, now, timeout_seconds))
    return results


async def _one(
    reader: ProjectionsReader,
    store: SnapshotStore,
    season: str,
    now: datetime,
    timeout_seconds: float,
) -> Result:
    try:
        raw = await asyncio.wait_for(reader.get_raw_season_projections(season), timeout_seconds)
        entry = await asyncio.to_thread(store.record, season, raw, now)
    except TimeoutError:
        return Result(season, "failed", f"no answer within {timeout_seconds:g} s")
    except (SnapshotError, OSError) as exc:
        return Result(season, "failed", str(exc))
    except Exception as exc:  # the adapter's errors, and anything else on the way
        return Result(season, "failed", f"{type(exc).__name__}: {exc}")
    detail = (
        f"{entry.rows} rows, {entry.projected} projected, {entry.with_adp} with ADP, "
        f"{'new file ' if entry.status == 'saved' else 'same as '}{entry.file}"
    )
    return Result(season, entry.status, detail, entry)
