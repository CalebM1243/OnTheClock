"""One collection run: fetch each source, check it is what it claims to be, append it.

Guards, because it runs unattended (see also :mod:`ontheclock.news.fetch`): a source read
less than ``min_gap`` ago is not fetched again; a body that is empty, not text, or lacks
the table's required columns is refused and nothing is logged (an error page must not
become evidence); one source failing does not stop the next; one run at a time.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from ontheclock.adapters.sleeper.snapshots import SnapshotError
from ontheclock.news.evidence import Digest, EvidenceError, EvidenceStore
from ontheclock.news.fetch import Fetcher, FetchError, NotPublishedError
from ontheclock.news.sources import Source

Status = Literal["saved", "unchanged", "too soon", "not published", "failed"]


@dataclass(frozen=True)
class Result:
    key: str
    status: Status
    detail: str = ""

    def line(self) -> str:
        return f"{self.key}: {self.status}" + (f" ({self.detail})" if self.detail else "")


HEAD_BYTES = 65_536


def check_body(source: Source, body: bytes) -> None:
    """Raise :class:`FetchError` unless ``body`` is a CSV with the table's columns. Only
    the start is read (a file can be 100 MB): enough lines to hold the header."""
    if not body:
        raise FetchError("empty answer")
    head = body[:HEAD_BYTES]
    if len(body) > HEAD_BYTES and b"\n" in head:
        head = head[: head.rindex(b"\n")]  # never cut a multi-byte character in half
    try:
        text = head.decode("utf-8")
    except UnicodeDecodeError:
        raise FetchError("not UTF-8 text") from None
    header = next(csv.reader(io.StringIO(text)), [])
    if not any(set(cols) <= set(header) for cols in source.table.required):
        raise FetchError("the header lacks the table's columns")


@dataclass(frozen=True)
class Run:
    results: list[Result]
    digest: Digest


def collect(
    store: EvidenceStore,
    fetcher: Fetcher,
    sources: Sequence[Source],
    seasons: Sequence[int],
    clock: Callable[[], datetime],
) -> Run:
    """Read each source (``clock`` is read after each answer arrives, so a line is
    stamped with when the body was in hand, not when the run began) and add the day's
    checkpoint, all under the one lock."""
    work: list[tuple[Source, int | None]] = []
    for source in sources:
        if source.table.per_season:
            work += [
                (source, s)
                for s in seasons
                if source.table.first_season is not None and s >= source.table.first_season
            ]
        else:
            work.append((source, None))
    with store.locked():
        results = [_one(store, fetcher, source, season, clock) for source, season in work]
        digest = store.checkpoint(_aware(clock()).date())
    return Run(results, digest)


def _aware(when: datetime) -> datetime:
    if when.tzinfo is None:
        raise ValueError("the clock must carry a time zone")
    return when.astimezone(UTC)


def _one(
    store: EvidenceStore,
    fetcher: Fetcher,
    source: Source,
    season: int | None,
    clock: Callable[[], datetime],
) -> Result:
    key = source.evidence_id(season)
    if not source.runnable:
        return Result(key, "failed", "no terms check on record")
    try:
        last = store.last(key)
        started = _aware(clock())
        if last is not None and started - last.fetched_at < source.min_gap:
            return Result(key, "too soon", f"last read {last.fetched_at:%Y-%m-%d %H:%M} UTC")
        for url in source.urls(season):
            try:
                got = fetcher.fetch(url, hosts=source.hosts, max_bytes=source.max_bytes)
            except NotPublishedError:
                continue
            check_body(source, got.body)
            record = store.append(key, url, got.body, _aware(clock()))
            return Result(key, record.status, f"{record.size} bytes, seq {record.seq}")
        return Result(key, "not published")
    except (FetchError, EvidenceError, SnapshotError, OSError) as exc:
        return Result(key, "failed", str(exc))
