"""A download cache for nflverse tables, with a manifest.

Each file lives at ``<root>/<table>/<file name>``; ``<root>/manifest.json`` records, per
file, its source URL, when it was fetched, its sha256, size and row count. Downloads are
streamed to a temporary file, checked (header columns, size cap) and renamed into place,
so an interrupted run leaves no half file. nflverse files are overwritten in place when
stats are corrected, so the manifest is what lets a later run say exactly which copy a
result was built from.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import logging
import os
import tempfile
import time
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

import httpx

from ontheclock.nflverse.tables import EXTRA_TABLES, TABLES, Table

log = logging.getLogger(__name__)

MAX_BYTES = 600 * 1024 * 1024
"""A file bigger than this is refused (a season of play by play is ~50 MB gzipped)."""
MAX_DECOMPRESSED = 4 * 1024**3
"""Reading a file stops with an error after this many bytes of text (a season of play by
play is a few hundred MB), so a small gzip can't expand without limit."""
DEADLINE_S = 20 * 60
"""Total time allowed for one file. The httpx timeouts are per socket operation, so a
server dribbling one chunk a minute would otherwise hold a download for hours."""
TIMEOUT = httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=15.0)
ATTEMPTS = 3
CHUNK = 1 << 20


class NflverseError(Exception):
    """A download or file problem the caller should report and stop on."""


class NotPublishedError(NflverseError):
    """None of the candidate URLs exists (the season is not published yet)."""


class CorruptFileError(NflverseError):
    """A downloaded or cached file can't be read (truncated, bad gzip, not UTF-8, a
    field too large). A fresh download is worth trying."""


@dataclass(frozen=True)
class Entry:
    table: str
    season: int | None
    file: str
    url: str
    fetched_at: str
    sha256: str
    bytes: int
    rows: int


def _key(table: str, season: int | None) -> str:
    return f"{table}/{season}" if season is not None else table


class _Capped(io.RawIOBase):
    """Raises once more than ``limit`` bytes have been read through it."""

    def __init__(self, inner: IO[bytes], limit: int) -> None:
        self._inner = inner
        self._left = limit

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        count = self._inner.readinto(buffer)  # type: ignore[attr-defined]
        self._left -= count
        if self._left < 0:
            raise CorruptFileError("file expands past the size limit")
        return int(count)

    def close(self) -> None:
        self._inner.close()
        super().close()


@contextmanager
def _readable(path: Path) -> Iterator[IO[str]]:
    """Open a cached table as capped UTF-8 text; every way reading can fail on a bad
    file comes out as :class:`CorruptFileError` naming the file."""
    try:
        raw: Any = (
            gzip.open(path, "rb")  # noqa: SIM115 (closed through the wrappers below)
            if path.suffix == ".gz"
            else path.open("rb")
        )
        text = io.TextIOWrapper(
            io.BufferedReader(_Capped(raw, MAX_DECOMPRESSED), CHUNK),
            encoding="utf-8",
            newline="",
        )
    except OSError as error:
        raise NflverseError(f"cannot open {path}: {error}") from error
    try:
        with text:
            yield text
    except CorruptFileError as error:
        raise CorruptFileError(f"{path}: {error}") from error
    except (EOFError, gzip.BadGzipFile, zlib.error, UnicodeDecodeError, csv.Error) as error:
        raise CorruptFileError(f"{path} is damaged: {error}") from error
    except OSError as error:
        raise NflverseError(f"{path}: {error}") from error


def read_header(path: Path) -> list[str]:
    with _readable(path) as handle:
        return next(csv.reader(handle), [])


def count_rows(path: Path) -> int:
    with _readable(path) as handle:
        reader = csv.reader(handle)
        next(reader, None)
        return sum(1 for _ in reader)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def missing_columns(table: Table, header: list[str]) -> list[str] | None:
    """``None`` when the header satisfies one of the table's column sets, else the
    columns the closest set lacks."""
    have = set(header)
    lacking = [[c for c in cols if c not in have] for cols in table.required]
    if any(not gap for gap in lacking):
        return None
    return min(lacking, key=len)


class _RetryError(Exception):
    """Internal: a transient failure worth another attempt."""


class Cache:
    """One fetch at a time per cache directory: the manifest is read, changed and
    rewritten without a lock, so two simultaneous runs could drop each other's entries."""

    def __init__(
        self,
        root: Path,
        *,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.root = root
        self._client = client
        self._sleep = sleep
        self._now = now
        self._clock = clock

    # ------------------------------------------------------------ manifest

    @property
    def manifest_path(self) -> Path:
        return self.root / "manifest.json"

    def manifest(self) -> dict[str, Entry]:
        try:
            raw = json.loads(self.manifest_path.read_text())
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            raise NflverseError(f"unreadable manifest {self.manifest_path}: {error}") from error
        try:
            return {k: Entry(**v) for k, v in raw.items()}
        except (TypeError, AttributeError) as error:
            raise NflverseError(f"manifest {self.manifest_path} has the wrong shape") from error

    def _write_manifest(self, entries: dict[str, Entry]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self._atomic_write(
            self.manifest_path,
            json.dumps({k: asdict(v) for k, v in sorted(entries.items())}, indent=1) + "\n",
        )

    def _atomic_write(self, path: Path, text: str) -> None:
        try:
            fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
        except OSError as error:
            raise NflverseError(f"cannot write {path}: {error}") from error
        try:
            with os.fdopen(fd, "w") as handle:
                handle.write(text)
            os.replace(tmp, path)
        except OSError as error:
            Path(tmp).unlink(missing_ok=True)
            raise NflverseError(f"cannot write {path}: {error}") from error
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    # ------------------------------------------------------------- reading

    def entry(self, table: str, season: int | None = None) -> Entry | None:
        return self.manifest().get(_key(table, season))

    def file_of(self, entry: Entry) -> Path:
        return self.root / entry.table / entry.file

    def path(self, table: str, season: int | None = None) -> Path:
        entry = self.entry(table, season)
        if entry is None:
            raise NflverseError(f"{_key(table, season)} is not in the cache; fetch it first")
        return self._existing(entry)

    def _existing(self, entry: Entry) -> Path:
        path = self.file_of(entry)
        if not path.is_file():
            raise NflverseError(f"{path} is listed in the manifest but missing")
        return path

    def rows(self, table: str, season: int | None = None) -> Iterator[dict[str, str]]:
        """Stream the rows of a cached file, checking its hash first.

        A file edited or replaced by hand after the fetch fails here rather than
        silently feeding a different dataset into a backtest.
        """
        entry = self.entry(table, season)
        if entry is None:
            raise NflverseError(f"{_key(table, season)} is not in the cache; fetch it first")
        path = self._existing(entry)
        if path.stat().st_size != entry.bytes or sha256_of(path) != entry.sha256:
            raise NflverseError(f"{path} does not match its manifest entry; fetch it again")
        with _readable(path) as handle:
            yield from csv.DictReader(handle)

    # ------------------------------------------------------------ fetching

    def fetch(
        self,
        table: str,
        season: int | None = None,
        *,
        force: bool = False,
        keep_share: float = 0.0,
    ) -> Entry:
        """``keep_share``: refuse a new copy with fewer than this share of the rows of the
        one held (a cut-off download can still have a good header)."""
        spec = TABLES.get(table) or EXTRA_TABLES.get(table)
        if spec is None:
            raise NflverseError(f"unknown table {table!r}; known: {', '.join(sorted(TABLES))}")
        if spec.per_season:
            if season is None:
                raise NflverseError(f"{table} needs a season")
            if spec.first_season is not None and season < spec.first_season:
                raise NflverseError(f"{table} starts in {spec.first_season}, not {season}")
        elif season is not None:
            raise NflverseError(f"{table} is one file for every season; give no season")
        existing = self.entry(table, season)
        if existing and not force:
            path = self.file_of(existing)
            if path.is_file() and path.stat().st_size == existing.bytes:
                return existing
        self._sweep_parts(table)
        client = self._client or httpx.Client(timeout=TIMEOUT, follow_redirects=True)
        try:
            floor = int(existing.rows * keep_share) if existing else 0
            return self._fetch_new(spec, season, client, floor)
        finally:
            if self._client is None:
                client.close()

    def _sweep_parts(self, table: str) -> None:
        """Remove partial files an interrupted earlier run left behind."""
        directory = self.root / table
        if directory.is_dir():
            for leftover in directory.glob(".part-*"):
                leftover.unlink(missing_ok=True)

    def _fetch_new(
        self, spec: Table, season: int | None, client: httpx.Client, floor: int
    ) -> Entry:
        last: str = "no candidate URLs"
        for url in spec.urls(season):
            for attempt in range(1, ATTEMPTS + 1):
                tmp: Path | None = None
                try:
                    tmp = self._download(url, client, spec.name)
                    return self._install(spec, season, url, tmp, floor)
                except NotPublishedError as error:
                    last = str(error)
                    break
                except (_RetryError, CorruptFileError) as error:
                    if attempt == ATTEMPTS:
                        raise NflverseError(f"{url} failed {ATTEMPTS} times: {error}") from error
                    log.warning("retrying %s after %s", url, error)
                    self._sleep(2.0**attempt)
                finally:
                    if tmp is not None:
                        tmp.unlink(missing_ok=True)
        raise NotPublishedError(f"{_key(spec.name, season)} is not published ({last})")

    def _download(self, url: str, client: httpx.Client, table: str) -> Path:
        directory = self.root / table
        try:
            directory.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(dir=directory, prefix=".part-")
        except OSError as error:
            raise NflverseError(f"cannot write under {directory}: {error}") from error
        tmp = Path(name)
        started = self._clock()
        try:
            with os.fdopen(fd, "wb") as handle, client.stream("GET", url) as response:
                if response.status_code in (404, 410):
                    raise NotPublishedError(f"{url} answered {response.status_code}")
                if response.status_code >= 500 or response.status_code == 429:
                    raise _RetryError(f"{url} answered {response.status_code}")
                if response.status_code != 200:
                    raise NflverseError(f"{url} answered {response.status_code}")
                total = 0
                # no chunk size: httpx buffers a whole chunk before yielding, which
                # would check the clock only once per MiB on a slow server
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise NflverseError(f"{url} is larger than {MAX_BYTES} bytes")
                    if self._clock() - started > DEADLINE_S:
                        raise NflverseError(f"{url} took longer than {DEADLINE_S} seconds")
                    handle.write(chunk)
            return tmp
        except httpx.HTTPError as error:
            tmp.unlink(missing_ok=True)
            raise _RetryError(f"{url}: {error}") from error
        except OSError as error:
            tmp.unlink(missing_ok=True)
            raise NflverseError(f"cannot write {tmp}: {error}") from error
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise

    def _install(self, spec: Table, season: int | None, url: str, tmp: Path, floor: int) -> Entry:
        name = url.rsplit("/", 1)[1]
        # gzip is told apart by content, never by name alone: a wrong name must fail here
        with tmp.open("rb") as handle:
            gz = handle.read(2) == b"\x1f\x8b"
        if gz != name.endswith(".gz"):
            raise NflverseError(f"{url}: file type does not match its name")
        staged = tmp.with_name(tmp.name + (".gz" if gz else ".csv"))
        tmp.rename(staged)
        try:
            try:
                header = read_header(staged)
                gap = missing_columns(spec, header)
                if gap is not None:
                    raise NflverseError(f"{url} lacks columns {gap}; the layout changed")
                rows = count_rows(staged)
                if rows < floor:
                    raise CorruptFileError(f"only {rows} rows, under {floor}")
            except CorruptFileError as error:
                raise CorruptFileError(f"{url} is damaged: {error}") from error
            final = self.root / spec.name / name
            try:
                os.replace(staged, final)
            except OSError as error:
                raise NflverseError(f"cannot write {final}: {error}") from error
        finally:
            staged.unlink(missing_ok=True)
        entry = Entry(
            table=spec.name,
            season=season,
            file=name,
            url=url,
            fetched_at=self._now().isoformat(timespec="seconds"),
            sha256=sha256_of(final),
            bytes=final.stat().st_size,
            rows=rows,
        )
        entries = self.manifest()
        entries[_key(spec.name, season)] = entry
        self._write_manifest(entries)
        return entry


def describe(entry: Entry) -> dict[str, Any]:
    return asdict(entry)
