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
import json
import logging
import os
import tempfile
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

import httpx

from ontheclock.nflverse.tables import TABLES, Table

log = logging.getLogger(__name__)

MAX_BYTES = 600 * 1024 * 1024
"""A file bigger than this is refused (a season of play by play is ~50 MB gzipped)."""
TIMEOUT = httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=15.0)
ATTEMPTS = 3
CHUNK = 1 << 20
csv.field_size_limit(1 << 24)


class NflverseError(Exception):
    """A download or file problem the caller should report and stop on."""


class NotPublishedError(NflverseError):
    """None of the candidate URLs exists (the season is not published yet)."""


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


def open_text(path: Path) -> IO[str]:
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", newline="")
    return path.open("r", encoding="utf-8", newline="")


def read_header(path: Path) -> list[str]:
    with open_text(path) as handle:
        return next(csv.reader(handle), [])


def count_rows(path: Path) -> int:
    with open_text(path) as handle:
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


class Cache:
    def __init__(
        self,
        root: Path,
        *,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.root = root
        self._client = client
        self._sleep = sleep
        self._now = now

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
        except TypeError as error:
            raise NflverseError(f"manifest {self.manifest_path} has the wrong shape") from error

    def _write_manifest(self, entries: dict[str, Entry]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self._atomic_write(
            self.manifest_path,
            json.dumps({k: asdict(v) for k, v in sorted(entries.items())}, indent=1) + "\n",
        )

    def _atomic_write(self, path: Path, text: str) -> None:
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
        try:
            with os.fdopen(fd, "w") as handle:
                handle.write(text)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    # ------------------------------------------------------------- reading

    def entry(self, table: str, season: int | None = None) -> Entry | None:
        return self.manifest().get(_key(table, season))

    def path(self, table: str, season: int | None = None) -> Path:
        entry = self.entry(table, season)
        if entry is None:
            raise NflverseError(f"{_key(table, season)} is not in the cache; fetch it first")
        path = self.root / table / entry.file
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
        path = self.path(table, season)
        if path.stat().st_size != entry.bytes or sha256_of(path) != entry.sha256:
            raise NflverseError(f"{path} does not match its manifest entry; fetch it again")
        with open_text(path) as handle:
            yield from csv.DictReader(handle)

    # ------------------------------------------------------------ fetching

    def fetch(self, table: str, season: int | None = None, *, force: bool = False) -> Entry:
        spec = TABLES.get(table)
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
            path = self.root / table / existing.file
            if path.is_file() and path.stat().st_size == existing.bytes:
                return existing
        client = self._client or httpx.Client(timeout=TIMEOUT, follow_redirects=True)
        try:
            return self._fetch_new(spec, season, client)
        finally:
            if self._client is None:
                client.close()

    def _fetch_new(self, spec: Table, season: int | None, client: httpx.Client) -> Entry:
        last: str = "no candidate URLs"
        for url in spec.urls(season):
            try:
                tmp = self._download(url, client, spec.name)
            except NotPublishedError as error:
                last = str(error)
                continue
            try:
                return self._install(spec, season, url, tmp)
            finally:
                tmp.unlink(missing_ok=True)
        raise NotPublishedError(f"{_key(spec.name, season)} is not published ({last})")

    def _download(self, url: str, client: httpx.Client, table: str) -> Path:
        directory = self.root / table
        directory.mkdir(parents=True, exist_ok=True)
        for attempt in range(1, ATTEMPTS + 1):
            fd, name = tempfile.mkstemp(dir=directory, prefix=".part-")
            tmp = Path(name)
            try:
                with os.fdopen(fd, "wb") as handle, client.stream("GET", url) as response:
                    if response.status_code in (404, 410):
                        raise NotPublishedError(f"{url} answered {response.status_code}")
                    if response.status_code >= 500 or response.status_code == 429:
                        raise _RetryError(f"{url} answered {response.status_code}")
                    if response.status_code != 200:
                        raise NflverseError(f"{url} answered {response.status_code}")
                    total = 0
                    for chunk in response.iter_bytes(CHUNK):
                        total += len(chunk)
                        if total > MAX_BYTES:
                            raise NflverseError(f"{url} is larger than {MAX_BYTES} bytes")
                        handle.write(chunk)
                return tmp
            except (_RetryError, httpx.TransportError) as error:
                tmp.unlink(missing_ok=True)
                if attempt == ATTEMPTS:
                    raise NflverseError(f"{url} failed {ATTEMPTS} times: {error}") from error
                log.warning("retrying %s after %s", url, error)
                self._sleep(2.0**attempt)
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise
        raise AssertionError("unreachable")  # pragma: no cover

    def _install(self, spec: Table, season: int | None, url: str, tmp: Path) -> Entry:
        name = url.rsplit("/", 1)[1]
        # gzip is told apart by content, never by name alone: a wrong name must fail here
        with tmp.open("rb") as handle:
            gz = handle.read(2) == b"\x1f\x8b"
        if gz != name.endswith(".gz"):
            raise NflverseError(f"{url}: file type does not match its name")
        staged = tmp.with_name(tmp.name + (".gz" if gz else ".csv"))
        tmp.rename(staged)
        try:
            header = read_header(staged)
            gap = missing_columns(spec, header)
            if gap is not None:
                raise NflverseError(f"{url} lacks columns {gap}; the layout changed")
            rows = count_rows(staged)
            final = self.root / spec.name / name
            os.replace(staged, final)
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


class _RetryError(Exception):
    """Internal: a transient server answer worth another attempt."""


def describe(entry: Entry) -> dict[str, Any]:
    return asdict(entry)
