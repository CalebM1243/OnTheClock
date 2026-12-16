"""Expert consensus ranks (FantasyPros ECR), as published by DynastyProcess.

DynastyProcess keeps free, weekly copies of FantasyPros' consensus rankings in a public
GitHub repository (``dynastyprocess/data``, files ``db_fpecr_latest.csv`` for the newest
scrape and ``db_playerids.csv`` to map FantasyPros ids to Sleeper ids). Only the
redraft PPR draft rankings are used: ``ecr_type`` ``ro`` on the ``ppr-cheatsheets``
page, which FantasyPros publishes before and during draft season.

**Terms.** The DynastyProcess repository is GPL-3; the rankings in it are FantasyPros'
data, whose terms allow personal, non-commercial use only (with attribution, and not to
compete with FantasyPros). So this source is off unless the server is told to use it
(``ONTHECLOCK_ADVICE_CONSENSUS``), and must stay off in any public or paid release until
a licence is in place (issue #222).

Nothing here trusts the files: sizes are capped, rows that don't parse are skipped, and a
file without a usable table raises :class:`ValueError` for the caller to fall back on.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

ECR_URL = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/db_fpecr_latest.csv"
IDS_URL = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/db_playerids.csv"

MAX_BYTES = 16 * 1024 * 1024
"""Both files are a few MB; anything far larger is not them."""

MAX_ROWS = 200_000

RANK_TYPE = "ro"
RANK_PAGE = "ppr-cheatsheets"

MIN_PLAYERS = 50
"""A table that ranks fewer players than this is not a draft ranking."""


@dataclass(frozen=True)
class ConsensusRanks:
    ranks: Mapping[str, float]
    """Sleeper player id to consensus rank (lower is better)."""
    scraped: date
    """When the newest rows used were scraped."""


def _text(data: bytes | str) -> str:
    if isinstance(data, bytes):
        if len(data) > MAX_BYTES:
            raise ValueError("file too large")
        return data.decode("utf-8", errors="replace")
    if len(data) > MAX_BYTES:
        raise ValueError("file too large")
    return data


def _rows(data: bytes | str) -> csv.DictReader[str]:
    return csv.DictReader(io.StringIO(_text(data)))


def _present(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return None if value in ("", "NA", "NaN", "None") else value


def sleeper_ids(data: bytes | str) -> dict[str, str]:
    """FantasyPros id to Sleeper id, from ``db_playerids.csv``."""
    out: dict[str, str] = {}
    for count, row in enumerate(_rows(data)):
        if count >= MAX_ROWS:
            raise ValueError("too many rows in the id map")
        fantasypros = _present(row.get("fantasypros_id"))
        sleeper = _present(row.get("sleeper_id"))
        if fantasypros is None or sleeper is None or len(sleeper) > 40:
            continue
        out.setdefault(fantasypros, sleeper)
    if not out:
        raise ValueError("no ids in the id map")
    return out


def consensus_ranks(
    ecr: bytes | str, ids: Mapping[str, str], *, before: date | None = None
) -> ConsensusRanks:
    """The newest redraft PPR ranking in ``ecr`` scraped strictly before ``before``
    (any date when ``None``), keyed by Sleeper id.

    ``before`` is what keeps a backtest fair: a draft only sees a ranking that existed
    on the day it started.
    """
    tables: dict[date, dict[str, float]] = {}
    for count, row in enumerate(_rows(ecr)):
        if count >= MAX_ROWS:
            raise ValueError("too many rows in the rankings")
        if _present(row.get("ecr_type")) != RANK_TYPE:
            continue
        if RANK_PAGE not in (row.get("fp_page") or ""):
            continue
        try:
            scraped = date.fromisoformat((row.get("scrape_date") or "")[:10])
            rank = float(row.get("ecr") or "nan")
        except ValueError:
            continue
        if before is not None and scraped >= before:
            continue
        if not 0.0 < rank < 10_000.0:
            continue
        fantasypros = _present(row.get("id"))
        sleeper = ids.get(fantasypros) if fantasypros is not None else None
        if sleeper is None:
            continue
        table = tables.setdefault(scraped, {})
        table[sleeper] = min(rank, table.get(sleeper, rank))
    usable = [day for day, table in tables.items() if len(table) >= MIN_PLAYERS]
    if not usable:
        raise ValueError("no usable redraft ranking in the file")
    newest = max(usable)
    return ConsensusRanks(tables[newest], newest)
