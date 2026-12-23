"""``ontheclock news ranks``: dated expert consensus ranks for the 2027 test (#652), as
a small JSON file that ``news arms --ranks`` reads.

They come from DynastyProcess' file of every scrape, ``db_fpecr.parquet`` (its ``csv.gz``
twin stopped in August 2025), read by :mod:`ontheclock.adapters.consensus`, the one reader
of these rows. Reading parquet needs ``pyarrow`` (the ``ranks`` dependency group, which a
plain ``uv sync`` installs).

The file holds the scrape's date, the address and SHA-256 of the source it came from, and
each ranked player's Sleeper id, position and consensus rank. The ranks are FantasyPros'
(personal, non-commercial use only): keep the file in the git-ignored ``data/``.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ontheclock.adapters import consensus
from ontheclock.news.fetch import Fetcher

POSITIONS = tuple(position.value for position in consensus.MIN_RANKED)
MAX_AGE = timedelta(days=14)
MAX_BYTES = 2_000_000
SOURCE_URL = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/db_fpecr.parquet"
HOSTS = frozenset({"raw.githubusercontent.com"})
MAX_SOURCE_BYTES = 200_000_000
"""The history was 40 MB in December 2026."""
MAX_IDS_BYTES = consensus.MAX_BYTES
_COLUMNS = ["ecr_type", "fp_page", "scrape_date", "id", "pos", "ecr", "player"]


class RanksError(ValueError):
    """A ranks file that cannot be used."""


@dataclass(frozen=True)
class Ranks:
    scraped: date
    source: str
    source_sha256: str
    ecr: Mapping[str, float]
    """Sleeper player id to consensus rank, lower is better."""
    text: str
    """The file as read, to be sealed beside the forecasts."""


def parse_ranks(text: str, cutoff: datetime) -> Ranks:
    """The ranks in ``text``, refused if dated after the cutoff's UTC day or more than
    :data:`MAX_AGE` before it."""
    try:
        raw = json.loads(text)
        scraped = date.fromisoformat(raw["scrapeDate"])
        source, digest = raw["source"], raw["sha256"]
        ecr: dict[str, float] = {}
        for player in raw["players"]:
            key, value = player["playerId"], player["ecr"]
            if player["position"] not in POSITIONS or not isinstance(key, str) or key in ecr:
                raise ValueError(f"bad or repeated player {key!r}")
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"player {key}: ecr must be a positive number")
            ecr[key] = float(value)
        if not (isinstance(source, str) and isinstance(digest, str)):
            raise ValueError("source and sha256 must be text")
    except (ValueError, KeyError, TypeError) as exc:
        raise RanksError(f"not a ranks file: {exc}") from None
    day = cutoff.astimezone(UTC).date()
    if scraped > day:
        raise RanksError(f"the ranks of {scraped} are dated after the cutoff")
    if day - scraped > MAX_AGE:
        raise RanksError(f"the ranks of {scraped} are more than {MAX_AGE.days} days old")
    if not ecr:
        raise RanksError("the ranks file ranks nobody")
    return Ranks(scraped, source, digest, ecr, text)


def load_ranks(path: Path, cutoff: datetime) -> Ranks:
    if path.stat().st_size > MAX_BYTES:
        raise RanksError("the ranks file is too large")
    return parse_ranks(path.read_text(encoding="utf-8"), cutoff)


def _read(where: str, fetcher: Fetcher, max_bytes: int) -> tuple[bytes, str]:
    """The bytes at ``where`` (an https address or a file) and what to call the source:
    the address, or the file's name, so that nothing depends on where a copy sits."""
    if urlparse(where).scheme == "https":
        return fetcher.fetch(where, hosts=HOSTS, max_bytes=max_bytes).body, where
    path = Path(where)
    if path.stat().st_size > max_bytes:
        raise RanksError(f"{path.name} is too large")
    return path.read_bytes(), path.name


def parquet_rows(body: bytes, ecr_type: str = consensus.RANK_TYPE) -> list[dict[str, Any]]:
    """The rows of one ``ecr_type`` of ``db_fpecr.parquet`` (the redraft ones by default)."""
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError:
        raise RanksError("reading the ranks needs pyarrow: run `uv sync` in backend/") from None
    try:
        table = pq.read_table(
            pa.BufferReader(body),
            columns=_COLUMNS,
            filters=[("ecr_type", "=", ecr_type)],
        )
    except (pa.ArrowException, OSError, ValueError, TypeError, KeyError) as exc:
        raise RanksError(f"not DynastyProcess' ranks file: {exc}") from None
    rows: list[dict[str, Any]] = table.to_pylist()
    return rows


@dataclass(frozen=True)
class Written:
    lines: list[str]


def build(
    cutoff: datetime,
    out: Path,
    source: str = SOURCE_URL,
    ids: str = consensus.IDS_URL,
    fetcher: Fetcher | None = None,
) -> Written:
    """Write the newest whole ranking dated on or before the cutoff's UTC day, and at most
    :data:`MAX_AGE` before it. Writes nothing when there is none."""
    fetcher = fetcher or Fetcher()
    body, name = _read(source, fetcher, MAX_SOURCE_BYTES)
    id_map = consensus.sleeper_ids(_read(ids, fetcher, MAX_IDS_BYTES)[0])
    day = cutoff.astimezone(UTC).date()
    found = consensus.snapshots(parquet_rows(body), id_map)
    try:
        newest = consensus.newest_complete(found, not_after=day, not_before=day - MAX_AGE)
    except ValueError:
        raise RanksError(
            f"no whole ranking dated from {day - MAX_AGE} to {day} "
            f"(newest date in the file: {max(found, default='none')})"
        ) from None
    players = [
        {"playerId": player, "position": rank.position.value, "ecr": rank.ecr}
        for player, rank in sorted(newest.ranks.items())
    ]
    text = json.dumps(
        {
            "scrapeDate": newest.scraped.isoformat(),
            "source": name,
            "sha256": hashlib.sha256(body).hexdigest(),
            "players": players,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes((text + "\n").encode("utf-8"))
    counts = {p: sum(1 for r in players if r["position"] == p) for p in POSITIONS}
    lines = [
        f"ranks of {newest.scraped}: " + ", ".join(f"{n} {p}" for p, n in counts.items()),
        f"ranked without a Sleeper id: {len(newest.unmapped)}"
        + (f" ({', '.join(newest.unmapped)})" if newest.unmapped else ""),
        f"wrote {out}",
    ]
    return Written(lines)
