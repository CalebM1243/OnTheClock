"""One collection run: fetch each source, check it is what it claims to be, append it.

Guards, because it runs unattended (see also :mod:`ontheclock.news.fetch`): a source read
less than ``min_gap`` ago is not fetched again; a body that is empty, not text, or lacks
the table's required columns is refused and nothing is logged (an error page must not
become evidence); one source failing does not stop the next; one run at a time.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from ontheclock.adapters.sleeper.snapshots import SnapshotError
from ontheclock.news.evidence import EvidenceError, EvidenceStore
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


def check_body(source: Source, body: bytes) -> str:
    """Raise :class:`FetchError` unless ``body`` is a CSV with the table's columns."""
    if not body:
        raise FetchError("empty answer")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        raise FetchError("not UTF-8 text") from None
    header = next(csv.reader(io.StringIO(text)), [])
    if not any(set(cols) <= set(header) for cols in source.table.required):
        raise FetchError("the header lacks the table's columns")
    return text


def collect(
    store: EvidenceStore,
    fetcher: Fetcher,
    sources: Sequence[Source],
    seasons: Sequence[int],
    now: datetime,
) -> list[Result]:
    if now.tzinfo is None:
        raise ValueError("now must carry a time zone")
    now = now.astimezone(UTC)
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
    results: list[Result] = []
    with store.locked():
        for source, season in work:
            results.append(_one(store, fetcher, source, season, now))
    return results


def _one(
    store: EvidenceStore, fetcher: Fetcher, source: Source, season: int | None, now: datetime
) -> Result:
    key = source.evidence_id(season)
    try:
        last = store.last(key)
        if last is not None and now - last.fetched_at < source.min_gap:
            return Result(key, "too soon", f"last read {last.fetched_at:%Y-%m-%d %H:%M} UTC")
        for url in source.urls(season):
            try:
                got = fetcher.fetch(url, hosts=source.hosts, max_bytes=source.max_bytes)
            except NotPublishedError:
                continue
            check_body(source, got.body)
            record = store.append(key, url, got.body, now)
            return Result(key, record.status, f"{record.size} bytes, seq {record.seq}")
        return Result(key, "not published")
    except (FetchError, EvidenceError, SnapshotError, OSError) as exc:
        return Result(key, "failed", str(exc))
