"""The counts a milestone is made of, read from Sleeper's stats of one week, and the past
seasons' totals kept in ``career.json`` (:mod:`ontheclock.lineups.career_build` writes it).

Only what the page needs is held: a week's rows are megabytes, and eighteen of them would
not fit beside the rest of the server.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from importlib import resources
from typing import Any

from ontheclock.domain.nfl import team_code

STATS = ("rush_yd", "rec_yd", "pass_yd", "rush_td", "rec_td", "pass_td", "rec")
"""Sleeper's names for what is counted, in the order ``career.json`` keeps them."""
FIRST_SEASON = 2009
"""Sleeper's stats are whole from here; a player who began earlier has no career number."""
MOST_ROWS = 10_000
"""A week has about 2,000 rows; many more is a fault in the feed."""

Counts = tuple[int, ...]
NOTHING: Counts = (0,) * len(STATS)


@dataclass(frozen=True)
class Game:
    """One player's game."""

    team: str | None
    counts: Counts


@dataclass(frozen=True)
class Past:
    """One player's seasons before this one."""

    seasons: Mapping[int, Counts]
    clubs: frozenset[str]


@dataclass(frozen=True)
class Career:
    through: int
    """The last season the file holds."""
    players: Mapping[str, Past]


def add(one: Counts, other: Counts) -> Counts:
    return tuple(a + b for a, b in zip(one, other, strict=True))


def total(counts: Iterable[Counts]) -> Counts:
    found = NOTHING
    for one in counts:
        found = add(found, one)
    return found


def _counts(stats: Mapping[str, Any]) -> Counts:
    values = (stats.get(name) for name in STATS)
    return tuple(round(v) if isinstance(v, int | float) and -1e6 < v < 1e6 else 0 for v in values)


def _game(row: object) -> tuple[str, Game] | None:
    """A player's row of a week, or ``None`` when he didn't play in it."""
    if not isinstance(row, dict):
        return None
    player_id, stats = row.get("player_id"), row.get("stats")
    if not isinstance(player_id, str) or not isinstance(stats, dict) or not stats.get("gp"):
        return None
    team = row.get("team")
    return player_id, Game(team_code(team) if isinstance(team, str) else None, _counts(stats))


def parse_week(raw: object) -> dict[str, Game]:
    """By Sleeper's player number, the game of everyone who played."""
    rows = raw if isinstance(raw, list) else []
    if len(rows) > MOST_ROWS:
        raise ValueError(f"{len(rows)} rows in a week's stats")
    return dict(found for row in rows if (found := _game(row)) is not None)


def parse_career(text: str) -> Career:
    kept = json.loads(text)
    players = {
        player_id: Past(
            {int(season): tuple(counts) for season, counts in seasons.items()},
            frozenset(clubs),
        )
        for player_id, (seasons, clubs) in kept["players"].items()
    }
    return Career(kept["through"], players)


def kept_career() -> Career:
    """The file that ships with the server."""
    return parse_career(resources.files(__package__).joinpath("career.json").read_text("utf-8"))
