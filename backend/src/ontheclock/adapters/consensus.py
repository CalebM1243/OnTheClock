"""Expert consensus ranks (FantasyPros ECR), as published by DynastyProcess.

DynastyProcess keeps free copies of FantasyPros' consensus rankings in a public GitHub
repository (``dynastyprocess/data``: ``db_fpecr_latest.csv`` is the newest scrape,
``db_fpecr.parquet`` every scrape, ``db_playerids.csv`` maps FantasyPros ids to Sleeper
ids). Only the redraft PPR draft rankings are used: ``ecr_type`` ``ro`` on the
``ppr-cheatsheets`` page, which is there before and during draft season only.

This is the one reader of those rows: live advice gives it the CSV's rows
(:func:`consensus_ranks`), and anything that wants a dated ranking from the history
(issue #652) can give :func:`snapshots` the parquet file's rows, which have the same
column names, and pick one with :func:`newest_complete`.

**Terms.** The DynastyProcess repository is GPL-3; the rankings in it are FantasyPros'
data, for personal, non-commercial use only (with attribution). So nothing reads them
unless the server is told to (``ONTHECLOCK_ADVICE_CONSENSUS``): ``owner`` mixes them for
the operator's own account only, and ``all`` (everyone) is refused while sign-up is open
and must stay off in any public or paid release until a licence is in place (issues #222,
#1111).

Nothing here trusts the files: sizes are capped, rows that don't parse are skipped, and a
file without a usable table raises :class:`ValueError` for the caller to fall back on.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from ontheclock.domain.enums import Position

ECR_URL = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/db_fpecr_latest.csv"
IDS_URL = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/db_playerids.csv"

MAX_BYTES = 16 * 1024 * 1024
"""Both CSV files are a few MB; anything far larger is not them."""

MAX_ROWS = 200_000
"""Most rows read from one CSV file."""

RANK_TYPE = "ro"
RANK_PAGE = "ppr-cheatsheets"

MIN_RANKED: Mapping[Position, int] = {
    Position.QB: 20,
    Position.RB: 50,
    Position.WR: 60,
    Position.TE: 20,
}
"""Players with a Sleeper id a ranking needs at each position to be whole. A scrape can
miss a position (20 August 2020 had no quarterback and no running back)."""


@dataclass(frozen=True)
class ExpertRank:
    position: Position
    ecr: float
    """Consensus rank; lower is better. Only the order within a position is used."""


@dataclass(frozen=True)
class Snapshot:
    """The ranking of one scrape date."""

    scraped: date
    ranks: Mapping[str, ExpertRank]
    """By Sleeper player id."""
    unmapped: tuple[str, ...] = ()
    """Names of ranked players who have no Sleeper id."""


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return None if text in ("", "NA", "NaN", "nan", "None") else text


def _rows(data: bytes) -> Iterable[Mapping[str, str]]:
    if len(data) > MAX_BYTES:
        raise ValueError("file too large")
    reader = csv.DictReader(io.StringIO(data.decode("utf-8", errors="replace")))
    try:
        for count, row in enumerate(reader):
            if count >= MAX_ROWS:
                raise ValueError("too many rows")
            yield row
    except csv.Error as exc:
        raise ValueError("not a CSV file") from exc


def sleeper_ids(data: bytes) -> dict[str, str]:
    """FantasyPros id to Sleeper id, from ``db_playerids.csv``."""
    out: dict[str, str] = {}
    for row in _rows(data):
        fantasypros = _text(row.get("fantasypros_id"))
        sleeper = _text(row.get("sleeper_id"))
        if fantasypros is None or sleeper is None or len(sleeper) > 40:
            continue
        out.setdefault(fantasypros, sleeper)
    if not out:
        raise ValueError("no ids in the id map")
    return out


def snapshots(rows: Iterable[Mapping[str, object]], ids: Mapping[str, str]) -> dict[date, Snapshot]:
    """The redraft PPR rankings in ``rows``, one per scrape date.

    ``rows`` have DynastyProcess' columns (``ecr_type``, ``fp_page``, ``scrape_date``,
    ``id``, ``pos``, ``ecr``, ``player``); ``ids`` maps their ids to Sleeper's.
    """
    positions = {position.value: position for position in MIN_RANKED}
    ranks: dict[date, dict[str, ExpertRank]] = {}
    unmapped: dict[date, list[str]] = {}
    for row in rows:
        if _text(row.get("ecr_type")) != RANK_TYPE:
            continue
        if RANK_PAGE not in (_text(row.get("fp_page")) or ""):
            continue
        position = positions.get(_text(row.get("pos")) or "")
        if position is None:
            continue
        try:
            scraped = date.fromisoformat((_text(row.get("scrape_date")) or "")[:10])
            ecr = float(_text(row.get("ecr")) or "nan")
        except ValueError:
            continue
        if not 0.0 < ecr < 10_000.0:
            continue
        table = ranks.setdefault(scraped, {})
        fantasypros = _text(row.get("id"))
        sleeper = ids.get(fantasypros) if fantasypros is not None else None
        if sleeper is None:
            unmapped.setdefault(scraped, []).append(_text(row.get("player")) or "?")
            continue
        held = table.get(sleeper)
        if held is None or ecr < held.ecr:
            table[sleeper] = ExpertRank(position, ecr)
    return {day: Snapshot(day, table, tuple(unmapped.get(day, ()))) for day, table in ranks.items()}


def is_complete(snapshot: Snapshot) -> bool:
    """Whether every position has at least :data:`MIN_RANKED` players."""
    counts = dict.fromkeys(MIN_RANKED, 0)
    for rank in snapshot.ranks.values():
        counts[rank.position] += 1
    return all(counts[position] >= least for position, least in MIN_RANKED.items())


def newest_complete(
    found: Mapping[date, Snapshot],
    *,
    not_after: date | None = None,
    not_before: date | None = None,
) -> Snapshot:
    """The newest whole ranking dated within the bounds (both included).

    Raises :class:`ValueError` when there is none.
    """
    for day in sorted(found, reverse=True):
        if not_after is not None and day > not_after:
            continue
        if not_before is not None and day < not_before:
            break
        if is_complete(found[day]):
            return found[day]
    raise ValueError("no whole draft ranking in the file")


def consensus_ranks(ecr: bytes, ids: bytes) -> Snapshot:
    """The newest whole ranking of the two CSV files (rankings, then the id map)."""
    return newest_complete(snapshots(_rows(ecr), sleeper_ids(ids)))
