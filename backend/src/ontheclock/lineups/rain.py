"""Rain at an open-air game counts a player for less in the Lineup tab and its phone
alerts (docs/LINEUP.md, "Rain"). Everything here is pure except :func:`rained`, which asks
the shared forecast read (:mod:`ontheclock.adapters.hrrr`, NOAA's HRRR model).

Measured 2019-2025, rain lowers scores (QB -2.2, WR -1.4, TE -1.2, RB -0.8 points against
the sites' numbers) but it is rare, so over a season it changes about one lineup in 25
team-weeks, by +0.05 points a week [0.00, +0.10]. It is **not a proven edge**: it is for
close calls. Neither platform's projection takes most of it off.

The rule, for a player whose game is open-air, hasn't started and kicks off within
:data:`LOOK_AHEAD`: when the forecast rain over the four hours from the start of the
kickoff hour adds up to :data:`RAIN_MM` or more and the mean temperature is above
:data:`COLD_F`, a QB, WR or TE counts for 90% of his number and a RB for 95%. It
multiplies with the Questionable share. No wind rule, snow is left out, kickers and
defenses don't change.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from ontheclock.adapters.hrrr import GRID, Hrrr, Place, Weather, kickoff_hour
from ontheclock.domain.enums import Position
from ontheclock.lineups.league import LineupWeek
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import Game, WeekLines

_log = logging.getLogger(__name__)
_unknown: set[str] = set()
"""Stadium ids already logged as unknown: one line each."""

RAIN_MM = 1.0
"""Forecast rain over the four hours that counts (mm)."""
COLD_F = 34.0
"""At or below this mean temperature (°F) the precipitation is snow: no change."""
LOOK_AHEAD = timedelta(hours=24)
SHARE: Mapping[Position, float] = {
    Position.QB: 0.9,
    Position.WR: 0.9,
    Position.TE: 0.9,
    Position.RB: 0.95,
}


@dataclass(frozen=True)
class Stadium:
    name: str
    """The name in 2026; a game at a neutral site must carry it."""
    city: str
    column: int
    """Where it is on NOAA's grid (:data:`~ontheclock.adapters.hrrr.GRID`), from its
    latitude and longitude."""
    row: int


STADIUMS: Mapping[str, Stadium] = {
    "BAL00": Stadium("M&T Bank Stadium", "Baltimore", 1493, 626),
    "BOS00": Stadium("Gillette Stadium", "Foxborough", 1613, 765),
    "BUF00": Stadium("Highmark Stadium", "Buffalo", 1406, 739),
    "CAR00": Stadium("Bank of America Stadium", "Charlotte", 1401, 453),
    "CHI98": Stadium("Soldier Field", "Chicago", 1172, 668),
    "CIN00": Stadium("Paycor Stadium", "Cincinnati", 1271, 577),
    "CLE00": Stadium("Huntington Bank Field", "Cleveland", 1336, 678),
    "DEN00": Stadium("Empower Field at Mile High", "Denver", 685, 584),
    "GNB00": Stadium("Lambeau Field", "Green Bay", 1150, 765),
    "JAX00": Stadium("EverBank Stadium", "Jacksonville", 1409, 269),
    "KAN00": Stadium("GEHA Field at Arrowhead Stadium", "Kansas City", 986, 551),
    "MIA00": Stadium("Hard Rock Stadium", "Miami", 1484, 116),
    "NAS00": Stadium("Nissan Stadium", "Nashville", 1220, 461),
    "NYC01": Stadium("MetLife Stadium", "New Jersey", 1550, 698),
    "PHI00": Stadium("Lincoln Financial Field", "Philadelphia", 1528, 658),
    "PIT00": Stadium("Acrisure Stadium", "Pittsburgh", 1390, 648),
    "SEA00": Stadium("Lumen Field", "Seattle", 278, 952),
    "SFO01": Stadium("Levi's Stadium", "Santa Clara", 187, 584),
    "TAM00": Stadium("Raymond James Stadium", "Tampa", 1396, 177),
    "WAS00": Stadium("Northwest Stadium", "Landover", 1489, 611),
}
"""The open-air home stadiums (nflverse ``stadium_id``), checked every August
(docs/LINEUP.md). Fixed domes, roofs that open and games abroad are left out on purpose."""
PLACES: tuple[Place, ...] = tuple((i, s.row * GRID[0] + s.column) for i, s in STADIUMS.items())


def stadium_of(game: Game) -> str | None:
    """The table id of the open-air stadium ``game`` is played in, else ``None``: the
    roof must say ``outdoors`` (an empty roof, ``open``, ``closed`` and ``dome`` never
    count), the id must be known, and a neutral-site game must carry the table's name
    (the file sometimes gives a London game the home team's id)."""
    venue = game.venue
    if venue is None or venue.roof != "outdoors":
        return None
    known = STADIUMS.get(venue.stadium_id)
    if known is None:
        if venue.stadium_id and venue.stadium_id not in _unknown:
            _unknown.add(venue.stadium_id)
            _log.info("The rain rule doesn't know stadium %s", venue.stadium_id)
        return None
    if venue.location.lower() == "neutral" and venue.stadium != known.name:
        return None
    return venue.stadium_id


def candidates(games: WeekLines, now: datetime) -> dict[str, tuple[str, datetime]]:
    """Team -> (stadium id, kickoff) for each open-air game still to start within
    :data:`LOOK_AHEAD`."""
    out: dict[str, tuple[str, datetime]] = {}
    for team, game in games.games.items():
        stadium = stadium_of(game)
        if stadium is not None and timedelta(0) < game.kickoff - now <= LOOK_AHEAD:
            out[team] = (stadium, game.kickoff)
    return out


def rains(mm: float, fahrenheit: float) -> bool:
    """Whether the forecast says rain: :data:`RAIN_MM` or more over the four hours from
    the start of the kickoff hour, at a temperature above :data:`COLD_F`."""
    return mm >= RAIN_MM - 1e-9 and fahrenheit > COLD_F


def rain_teams(
    near: Mapping[str, tuple[str, datetime]], weather: Mapping[datetime, Weather | None]
) -> dict[str, str]:
    """NFL team -> the city of its game, for each team of ``near`` (:func:`candidates`)
    whose game has forecast rain; ``weather`` is by kickoff hour."""
    out: dict[str, str] = {}
    for team, (stadium, kickoff) in near.items():
        found = (weather.get(kickoff_hour(kickoff)) or {}).get(stadium)
        if found is not None and rains(*found):
            out[team] = STADIUMS[stadium].city
    return out


def with_rain(week: LineupWeek, teams: Mapping[str, str]) -> LineupWeek:
    """``week`` with each player of a team in ``teams`` counted for less (his ``share``
    times the rain's) and marked ``rain``. Players whose game has started or whom the
    platform has locked are left alone, and so is every other position."""
    if not teams:
        return week
    frozen = set(week.locked) | (set() if week.live is None else set(week.live.started))
    players = dict(week.players)
    marked: dict[str, str] = {}
    for player_id, player in week.players.items():
        team = player.team
        if team is None or team not in teams or player_id in frozen:
            continue
        counted = rainy(player)
        if counted is player:
            continue
        players[player_id] = counted
        marked[team] = teams[team]
    if not marked:
        return week
    return replace(week, players=players, rain_in={**week.rain_in, **marked})


def rainy(player: LivePlayer) -> LivePlayer:
    """``player`` counted for less and marked, for a game with forecast rain; as he is
    where rain doesn't touch his position or he is already marked."""
    share = None if player.position is None else SHARE.get(player.position)
    if share is None or player.rain:
        return player
    return replace(player, share=player.share * share, rain=True)


async def rain_over(
    teams: Iterable[str],
    games: WeekLines,
    forecast: Hrrr,
    now: datetime,
    wait: float | None = None,
) -> tuple[dict[str, str], bool]:
    """Which of ``teams`` have rain forecast for a game still to come (team -> its city),
    and whether a forecast is still being read with nothing held."""
    near = {t: c for t, c in candidates(games, now).items() if t in set(teams)}
    if not near:
        return {}, False
    hours = sorted({kickoff_hour(k) for _, k in near.values()})
    found = await asyncio.gather(*(forecast.weather(h, wait) for h in hours))
    rained_on = rain_teams(near, dict(zip(hours, found, strict=True)))
    pending = any(f is None and forecast.pending(h) for h, f in zip(hours, found, strict=True))
    return rained_on, pending


async def rained(
    week: LineupWeek,
    games: WeekLines | None,
    forecast: Hrrr | None,
    now: datetime,
    wait: float | None = None,
) -> LineupWeek:
    """``week`` with the rain rule applied. Unchanged, and no read made, when the rule is
    off (``forecast`` is ``None``), the schedule is missing, no player of the week has an
    open-air game coming within a day, or the forecast can't be had. ``wait``: the
    longest to wait for the forecast (the read's own default)."""
    if forecast is None or games is None or week.out:
        return week
    teams = {p.team for p in week.players.values() if p.team is not None}
    found, pending = await rain_over(teams, games, forecast, now, wait)
    counted = with_rain(week, found)
    # Still being read, with nothing held: the page says so and asks again.
    return replace(counted, rain_pending=True) if pending else counted
