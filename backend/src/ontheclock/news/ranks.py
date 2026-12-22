"""Dated expert consensus ranks for the 2027 test (#652), as a small JSON file.

The file holds the scrape's date, the address and SHA-256 of the source it came from, and
each ranked player's Sleeper id, position and consensus rank. The ranks are FantasyPros'
(personal, non-commercial use only): keep the file in the git-ignored ``data/``.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

POSITIONS = ("QB", "RB", "WR", "TE")
MAX_AGE = timedelta(days=14)
MAX_BYTES = 2_000_000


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
