"""Who is it? (issue #2880): one player a day to guess from his seasons.

The answer for a day is picked from :data:`ORDER`, a fixed shuffled list of players with at
least two seasons among the best 24 at quarterback, running back, receiver or tight end
since 2005 (half PPR). Days are counted in US Central time, so everyone gets the same
player. Read from the files :mod:`.build` made. A game: no advice reads it."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Final
from zoneinfo import ZoneInfo

from ontheclock.domain.models import ScoringSettings
from ontheclock.seasons_past import leaders

ORDER: Final = Path(__file__).parent / "puzzle_order.json"
SINCE: Final = 2005
TOP: Final = 24
TWICE: Final = 2
"""Seasons among the best :data:`TOP` that make a player an answer."""
POSITIONS: Final[tuple[leaders.Position, ...]] = ("QB", "RB", "WR", "TE")
DAY_ONE: Final = date(2026, 1, 1)
CENTRAL: Final = ZoneInfo("America/Chicago")
SCORING: Final = ScoringSettings(points_per_reception=0.5)
_NOW: Final = {"STL": "LAR", "SD": "LAC", "OAK": "LV"}
"""Clubs that moved, under their name today: the same club in common."""


@dataclass(frozen=True, slots=True)
class Candidate:
    """A player who can be guessed."""

    player_id: str
    name: str
    position: str
    clubs: tuple[str, ...]
    years: tuple[int, ...]
    best: float
    """Half PPR points of his best season."""
    best_year: int
    best_club: str | None
    line: str
    seasons: tuple[tuple[int, float], ...]
    top: int
    """How many of his seasons were among the best :data:`TOP`."""


def day_number(now: datetime) -> int:
    """1 on :data:`DAY_ONE`, by the date in US Central time."""
    return (now.astimezone(CENTRAL).date() - DAY_ONE).days + 1


def _count(stats: Mapping[str, float], *keys: str) -> str:
    return f"{int(sum(stats.get(key, 0.0) for key in keys)):,}"


def clue_line(position: str, stats: Mapping[str, float]) -> str:
    """His best season without name or year."""
    if position == "QB":
        return (
            f"{_count(stats, 'pass_yd')} passing yards, {_count(stats, 'pass_td')} touchdown "
            f"passes, {_count(stats, 'pass_int')} interceptions"
        )
    if position == "RB":
        return (
            f"{_count(stats, 'rush_att')} carries, {_count(stats, 'rush_yd')} yards, "
            f"{_count(stats, 'rush_td', 'rec_td')} touchdowns"
        )
    return (
        f"{_count(stats, 'rec')} catches, {_count(stats, 'rec_yd')} yards, "
        f"{_count(stats, 'rec_td')} touchdowns"
    )


@cache
def candidates() -> Mapping[str, Candidate]:
    """Everyone with a season among the best :data:`TOP` since :data:`SINCE`, by id."""
    every = leaders.every_season()
    tops: dict[str, int] = {}
    for year in (year for year in every if year >= SINCE):
        for position in POSITIONS:
            for placed in leaders.of_season(year, position, SCORING, "total")[:TOP]:
                tops[placed.season.player_id] = tops.get(placed.season.player_id, 0) + 1
    out: dict[str, Candidate] = {}
    for player_id, top in tops.items():
        held = sorted(leaders.of_player(player_id, SCORING, "total"), key=lambda p: p.season.year)
        best = max(held, key=lambda p: (p.points, p.season.year))
        teams = [p.season.team for p in held if p.season.team is not None]
        clubs = dict.fromkeys(_NOW.get(team, team) for team in teams)
        out[player_id] = Candidate(
            player_id=player_id,
            name=best.season.name,
            position=best.season.position,
            clubs=tuple(clubs),
            years=tuple(p.season.year for p in held),
            best=best.points,
            best_year=best.season.year,
            best_club=best.season.team,
            line=clue_line(best.season.position, best.season.stats),
            seasons=tuple((p.season.year, p.points) for p in held),
            top=top,
        )
    return out


@cache
def order() -> Sequence[str]:
    return tuple(json.loads(ORDER.read_text(encoding="utf-8")))


def answer_of(day: int) -> Candidate:
    """The player of a day: nobody comes again until everyone has had a turn."""
    ids = order()
    return candidates()[ids[(day - 1) % len(ids)]]
