"""One collection run: fetch each source, check it is what it claims to be, append it.

Guards, because it runs unattended (see also :mod:`ontheclock.news.fetch`): a source read
less than ``min_gap`` ago is not fetched again; a body that is empty, not text, or lacks
the table's required columns is refused and nothing is logged (an error page must not
become evidence); one source failing does not stop the next; one run at a time.

The news feed (:data:`~ontheclock.news.sources.GDELT`) is read by the UTC day, after the
tables, because matching its articles needs the season roster in the log: finished days not
yet logged, newest first, at most ``MAX_DAYS`` a run and none older than ``LOOKBACK``.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

import httpx

from ontheclock.adapters.sleeper.snapshots import SnapshotError
from ontheclock.news.anchor import (
    ANCHOR_DIR,
    Anchor,
    AnchorError,
    Authority,
    imprint_of,
    request_stamp,
)
from ontheclock.news.evidence import ROOTS, Digest, EvidenceError, EvidenceStore
from ontheclock.news.fetch import Fetcher, FetchError, NotPublishedError
from ontheclock.news.gdelt import GdeltError, Names, Reader, build_body, day_url, roster_names
from ontheclock.news.sources import GDELT, Source
from ontheclock.news.trust import check_signature, fetch_root, pinned_roots

Status = Literal["saved", "unchanged", "too soon", "not published", "failed"]


@dataclass(frozen=True)
class Result:
    key: str
    status: Status
    detail: str = ""

    def line(self) -> str:
        return f"{self.key}: {self.status}" + (f" ({self.detail})" if self.detail else "")


HEAD_BYTES = 65_536
ROSTERS = "nflverse.rosters."
ROSTER_SEASONS = 2
"""Names come from this many of the newest season rosters: a veteran not signed yet is not on
this season's, and a new season's file starts out incomplete."""
MAX_DAYS = 7
MAX_DAY_BODY = 20_000_000
"""A day is a few hundred kB: one far past that is a fault, not news."""
LOOKBACK = 30
SETTLE = timedelta(hours=6)
"""A day is read this long after it ends, so that its last files are there."""
NO_NEW_DAY_AFTER_S = 600.0
"""A run starts no further day after this long (the scheduled task is stopped at 30
minutes, and one day may take 15)."""


@dataclass(frozen=True)
class NewsDays:
    """Read the news feed: one ``day``, or (None) the recent days not yet in the log."""

    reader: Reader
    day: date | None = None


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
    anchors: list[str]


def collect(
    store: EvidenceStore,
    fetcher: Fetcher,
    sources: Sequence[Source],
    seasons: Sequence[int],
    clock: Callable[[], datetime],
    authorities: Sequence[Authority] = (),
    http: httpx.Client | None = None,
    news: NewsDays | None = None,
) -> Run:
    """Read each source (``clock`` is read after each answer arrives, so a line is
    stamped with when the body was in hand, not when the run began) and add the day's
    checkpoint, all under the one lock. With ``authorities`` the
    head is then stamped by each; a stamp that fails is reported and never fails the run."""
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
        if news is not None:
            results += _news(store, news, clock)
        digest = store.checkpoint(_aware(clock()).date())
        anchors = _stamp(store, fetcher, digest, authorities, http)
    return Run(results, digest, anchors)


def _stamp(
    store: EvidenceStore,
    fetcher: Fetcher,
    digest: Digest,
    authorities: Sequence[Authority],
    http: httpx.Client | None,
) -> list[str]:
    seq, head = digest.through_seq, digest.head_hash
    if seq == 0:
        return []
    done = {a.authority for a in store.anchors()[0] if (a.seq, a.head) == (seq, head)}
    lines: list[str] = []
    for authority in authorities:
        if authority.name in done:
            lines.append(f"anchor {authority.name}: already stamped seq {seq}")
            continue
        try:
            lines.append(_stamp_with(store, fetcher, authority, digest, http))
        except (AnchorError, EvidenceError, OSError) as exc:
            lines.append(f"anchor {authority.name}: failed ({exc})")
    return lines


def _stamp_with(
    store: EvidenceStore,
    fetcher: Fetcher,
    authority: Authority,
    digest: Digest,
    http: httpx.Client | None,
) -> str:
    """Stamp the head with one authority and keep the answer. The answer's signature is
    checked first when the authority's root is at hand (it is fetched once if need be); a
    bad one is never kept."""
    seq, head = digest.through_seq, digest.head_hash
    folder = store.root / ROOTS
    roots = pinned_roots(authority, folder)
    if roots is None:
        try:
            fetch_root(authority, fetcher, folder)
            roots = pinned_roots(authority, folder)
        except AnchorError:
            roots = None  # the stamp is still kept; verify says it was not signature-checked
    answer, stamp = request_stamp(
        authority.url,
        imprint_of(seq, head),
        http,
        shipped_root=authority.root_pem is not None,
    )
    if roots is not None:
        check_signature(answer, roots, stamp.gen_time)
    file = f"{ANCHOR_DIR}/{seq}-{authority.name}.tsr"
    sha = hashlib.sha256(answer).hexdigest()
    store.add_anchor(Anchor(seq, head, authority.name, stamp.gen_time, file, sha), answer)
    checked = "signature checked" if roots is not None else "signature NOT checked yet (no root)"
    when = f"{stamp.gen_time:%Y-%m-%d %H:%M} UTC"
    return f"anchor {authority.name}: stamped seq {seq} at {when}, {checked}"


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


def _roster(store: EvidenceStore) -> Names:
    """The names to look for, from the newest season rosters in the log."""
    latest = {r.source: r for r in store.records() if r.source.startswith(ROSTERS)}
    newest = sorted(latest, reverse=True)[:ROSTER_SEASONS]
    try:
        names = roster_names(*[store.load(latest[source]) for source in newest])
    except csv.Error as exc:
        raise EvidenceError(f"a season roster in the log is damaged: {exc}") from exc
    if not len(names):
        raise EvidenceError("no season roster in the log: collect nflverse.rosters first")
    return names


def news_days(store: EvidenceStore, now: datetime, day: date | None) -> list[date]:
    """The days to read now. A named day must be over; otherwise the finished days of the
    last ``LOOKBACK`` that the log lacks, newest first, at most ``MAX_DAYS``."""
    newest = (_aware(now) - SETTLE).date() - timedelta(days=1)
    if day is not None:
        if day > newest:
            raise EvidenceError(f"{day} is not over yet (the newest finished day is {newest})")
        return [day]
    logged = {r.url for r in store.records() if r.source == GDELT.id}
    recent = (newest - timedelta(days=n) for n in range(LOOKBACK))
    return [d for d in recent if day_url(d) not in logged][:MAX_DAYS]


def _news(store: EvidenceStore, news: NewsDays, clock: Callable[[], datetime]) -> list[Result]:
    try:
        days = news_days(store, clock(), news.day)
        if not days:
            return []
        names = _roster(store)
    except (EvidenceError, SnapshotError, OSError) as exc:
        return [Result(GDELT.id, "failed", str(exc))]
    results: list[Result] = []
    started = news.reader.clock()
    for day in days:
        if news.reader.clock() - started > NO_NEW_DAY_AFTER_S:
            break  # the next run reads the rest
        results.append(_news_day(store, news.reader, day, names, clock))
    return results


def _news_day(
    store: EvidenceStore,
    reader: Reader,
    day: date,
    names: Names,
    clock: Callable[[], datetime],
) -> Result:
    key = f"{GDELT.id} {day}"
    try:
        read = reader.read_day(day, names)
        if not read.articles:
            raise GdeltError("no article names a player on the roster")
        body = build_body(read.articles)
        if len(body) > MAX_DAY_BODY:
            raise GdeltError(f"the day's body is {len(body)} bytes, over {MAX_DAY_BODY}")
        record = store.append(GDELT.id, day_url(day), body, _aware(clock()))
    except (GdeltError, EvidenceError, SnapshotError, OSError) as exc:
        return Result(key, "failed", str(exc))
    players = {p for a in read.articles for p in a.players}
    stale = ", ".join(f"{n} {reason}" for reason, n in read.stale.items())
    detail = (
        f"{len(read.articles)} items naming {len(players)} players, from {read.files} files "
        f"of {read.bytes / 1_000_000:.0f} MB, {read.bad_lines} bad lines; "
        f"old stories dropped: {stale}; "
        f"{len(body) / 1000:.0f} kB, {len(gzip.compress(body)) / 1000:.0f} kB stored, "
        f"seq {record.seq}"
    )
    return Result(key, record.status, detail)
