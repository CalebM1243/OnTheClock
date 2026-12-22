"""Normalization of NFL team abbreviations and positions across platforms.

Sleeper already uses the canonical abbreviations below. ESPN and older data sources use
a handful of variants (``WSH``, ``JAC``, relocated franchises), which are mapped here so
that every adapter emits the same strings.
"""

from __future__ import annotations

import re
import unicodedata

from ontheclock.domain.enums import Position

NFL_TEAMS: frozenset[str] = frozenset(
    {
        "ARI", "ATL", "BAL", "BUF", "CAR", "CHI", "CIN", "CLE",
        "DAL", "DEN", "DET", "GB", "HOU", "IND", "JAX", "KC",
        "LAC", "LAR", "LV", "MIA", "MIN", "NE", "NO", "NYG",
        "NYJ", "PHI", "PIT", "SEA", "SF", "TB", "TEN", "WAS",
    }
)  # fmt: skip

_TEAM_ALIASES: dict[str, str] = {
    "JAC": "JAX",
    "WSH": "WAS",
    "LA": "LAR",
    "STL": "LAR",
    "SD": "LAC",
    "OAK": "LV",
    "LVR": "LV",
    "GNB": "GB",
    "KAN": "KC",
    "NWE": "NE",
    "NOR": "NO",
    "SFO": "SF",
    "TAM": "TB",
}

_POSITION_ALIASES: dict[str, Position] = {
    "DST": Position.DEF,
    "D/ST": Position.DEF,
    "D": Position.DEF,
    "PK": Position.K,
    "DE": Position.DL,
    "DT": Position.DL,
    "ILB": Position.LB,
    "OLB": Position.LB,
    "CB": Position.DB,
    "S": Position.DB,
    "SS": Position.DB,
    "FS": Position.DB,
}


def normalize_team(raw: str | None) -> str | None:
    """Return the canonical team abbreviation, or ``None`` for free agents / blanks.

    Unknown non-empty values are returned upper-cased rather than dropped, so that a new
    abbreviation shows up in the data instead of silently disappearing.
    """
    if raw is None:
        return None
    value = raw.strip().upper()
    if not value or value in {"FA", "NONE", "NULL"}:
        return None
    return _TEAM_ALIASES.get(value, value)


def team_code(raw: str | None) -> str | None:
    """A team abbreviation fit to show a user: one of :data:`NFL_TEAMS` after
    :func:`normalize_team`, else ``None``. Unlike :func:`normalize_team` an unknown
    value is dropped, since it would be shown as it came."""
    team = normalize_team(raw)
    return team if team in NFL_TEAMS else None


def normalize_position(raw: str | None) -> Position | None:
    """Return the fantasy position for a platform position string, or ``None`` if unknown."""
    if raw is None:
        return None
    value = raw.strip().upper()
    if not value:
        return None
    try:
        return Position(value)
    except ValueError:
        return _POSITION_ALIASES.get(value)


_SUFFIX = re.compile(r"\b(jr|sr|ii|iii|iv|v)\b")
_NOT_LETTERS = re.compile(r"[^a-z ]")
_SPACES = re.compile(r"\s+")


def name_key(name: str) -> str:
    """A name as it is compared: ASCII, lower case, no punctuation or suffixes
    (``D.J. Moore Jr.`` and ``DJ Moore`` are the same)."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    lowered = ascii_name.lower().replace(".", "").replace("'", "").replace("-", " ")
    cleaned = _SUFFIX.sub(" ", _NOT_LETTERS.sub(" ", lowered))
    return _SPACES.sub(" ", cleaned).strip()
