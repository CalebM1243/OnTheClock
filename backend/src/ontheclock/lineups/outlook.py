"""This week's games with their weather and the points each club is expected to score
(issue #2145). No league in it. Pure, but for :func:`forecasts`, which asks the shared
rain read (:mod:`ontheclock.adapters.hrrr`)."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from typing import Literal

from ontheclock.adapters.hrrr import Hrrr, Weather, candidate_runs, kickoff_hour
from ontheclock.domain.models import DomainModel
from ontheclock.lineups.rain import LOOK_AHEAD, STADIUMS, rains, stadium_of
from ontheclock.waivers.matchup import Game, WeekLines

FORECAST_AHEAD = timedelta(hours=42)
"""The longest before a kickoff the page says a forecast may be there ("from Friday
evening" for a Sunday afternoon); NOAA's long runs reach 48 hours."""
_RUN_LAG = timedelta(hours=2)
"""A model run is only asked for once it has had this long to be published: a failed read
would hold back the Lineup tab's too."""

CITIES: Mapping[str, str] = {
    "ARI": "Glendale", "ATL": "Atlanta", "BAL": "Baltimore", "BUF": "Buffalo",
    "CAR": "Charlotte", "CHI": "Chicago", "CIN": "Cincinnati", "CLE": "Cleveland",
    "DAL": "Arlington", "DEN": "Denver", "DET": "Detroit", "GB": "Green Bay",
    "HOU": "Houston", "IND": "Indianapolis", "JAX": "Jacksonville", "KC": "Kansas City",
    "LAC": "Inglewood", "LAR": "Inglewood", "LV": "Las Vegas", "MIA": "Miami",
    "MIN": "Minneapolis", "NE": "Foxborough", "NO": "New Orleans", "NYG": "East Rutherford",
    "NYJ": "East Rutherford", "PHI": "Philadelphia", "PIT": "Pittsburgh", "SEA": "Seattle",
    "SF": "Santa Clara", "TB": "Tampa", "TEN": "Nashville", "WAS": "Landover",
}  # fmt: skip
"""Where each club plays at home."""

Roof = Literal["dome", "closed", "open", "may_close", "outdoors", "unknown"]
Sky = Literal["indoors", "ready", "later", "nowhere", "unread", "none"]
"""``ready``: the forecast is here. ``later``: too far off. ``nowhere``: not on NOAA's
grid (abroad). ``unread``: couldn't be read just now. ``none``: nothing to say (the game
has started, or its roof moves)."""


class OutlookGame(DomainModel):
    away: str
    home: str
    kickoff: datetime
    stadium: str | None
    city: str | None
    roof: Roof
    sky: Sky
    forecast_from: datetime | None = None
    """With ``later``: when the forecast should be there."""
    rain_mm: float | None = None
    """Over the four hours from the kickoff hour."""
    temp_f: int | None = None
    rain: bool = False
    counted: bool = False
    """Rain that the Lineup tab counts a QB, RB, WR or TE down for."""
    away_points: float | None = None
    home_points: float | None = None


def expected(game: Game) -> float | None:
    """The points the betting line expects of this side: half the total, plus or minus half
    the spread."""
    if game.spread is None or game.total is None:
        return None
    return round((game.total + game.spread) / 2, 1)


def roof_of(game: Game) -> Roof:
    venue = game.venue
    if venue is None:
        return "unknown"
    if venue.roof == "outdoors":
        return "outdoors"
    if venue.roof == "dome":
        return "dome"
    if venue.roof == "closed":
        return "closed"
    if venue.roof == "open":
        return "open"
    return "may_close"


def askable(game: Game, now: datetime) -> str | None:
    """The open-air stadium whose forecast may be asked for now, else ``None``."""
    stadium = stadium_of(game)
    ahead = game.kickoff - now
    if stadium is None or not timedelta(0) < ahead <= FORECAST_AHEAD:
        return None
    runs = candidate_runs(now, game.kickoff)
    return stadium if any(now - run >= _RUN_LAG for run, _ in runs) else None


async def forecasts(
    games: Iterable[Game], forecast: Hrrr | None, now: datetime
) -> tuple[dict[datetime, Weather | None], bool]:
    """The forecast by kickoff hour for the games that may have one, and whether a read is
    still going. Started games get the copy already held and no read."""
    if forecast is None:
        return {}, False
    games = list(games)
    hours = sorted({kickoff_hour(g.kickoff) for g in games if askable(g, now)})
    found = await asyncio.gather(*(forecast.weather(h) for h in hours))
    weather = dict(zip(hours, found, strict=True))
    for game in games:
        if game.kickoff <= now and stadium_of(game):
            weather[kickoff_hour(game.kickoff)] = forecast.held(game.kickoff)
    return weather, any(forecast.pending(h) for h, f in weather.items() if f is None)


def _sky(game: Game, roof: Roof, now: datetime, found: Weather | None) -> Sky:
    if roof in ("dome", "closed"):
        return "indoors"
    if roof in ("may_close", "open", "unknown"):
        return "none"
    stadium = stadium_of(game)
    if stadium is None:
        return "nowhere"
    if found is not None and stadium in found:
        return "ready"
    if game.kickoff <= now:
        return "none"
    return "unread" if askable(game, now) else "later"


def row(
    away: str, home: str, game: Game, now: datetime, weather: Mapping[datetime, Weather | None]
) -> OutlookGame:
    """One game's line of the page; ``game`` is the home side's."""
    roof = roof_of(game)
    venue = game.venue
    stadium = None if venue is None else venue.stadium or None
    neutral = venue is not None and venue.location.lower() == "neutral"
    found = weather.get(kickoff_hour(game.kickoff))
    sky = _sky(game, roof, now, found)
    place = stadium_of(game)
    reading = found.get(place) if sky == "ready" and found and place else None
    wet = reading is not None and rains(*reading)
    points = expected(game)
    return OutlookGame(
        away=away,
        home=home,
        kickoff=game.kickoff,
        stadium=stadium,
        city=None if neutral else CITIES.get(home),
        roof=roof,
        sky=sky,
        forecast_from=game.kickoff - FORECAST_AHEAD if sky == "later" else None,
        rain_mm=None if reading is None else round(reading[0], 1),
        temp_f=None if reading is None else round(reading[1]),
        rain=wet,
        counted=wet and timedelta(0) < game.kickoff - now <= LOOK_AHEAD,
        home_points=points,
        away_points=None if points is None or game.total is None else round(game.total - points, 1),
    )


def rows(
    pairs: Iterable[tuple[str, str, datetime]],
    week: WeekLines,
    now: datetime,
    weather: Mapping[datetime, Weather | None],
) -> list[OutlookGame]:
    """Every game in order of kickoff."""
    out = [
        row(away, home, week.games[home], now, weather)
        for away, home, _ in pairs
        if home in week.games
    ]
    return sorted(out, key=lambda g: (g.kickoff, g.home))


__all__ = ["CITIES", "STADIUMS", "OutlookGame", "forecasts", "row", "rows"]
