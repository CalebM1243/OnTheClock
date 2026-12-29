"""Rivalries of an ESPN league, from the games the extension reads in the person's
browser (ESPN needs their own login for a private league).

The extension reads this season's schedule (``view=mMatchupScore``) and the league's
earlier seasons (``status.previousSeasons``), keeps the regular season, and renumbers
each past season's teams to this season's by the team's owner, which it matches in the
page. Owner ids never leave the page: teams are numbers, games are scores.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from ontheclock.domain.models import ExtensionModel
from ontheclock.rivalry.compute import Game, rivalries
from ontheclock.rivalry.service import LeagueRivalries
from ontheclock.rivalry.sleeper import MAX_SEASONS

MAX_TEAMS = 32
MAX_WEEKS = 22
MAX_GAMES = MAX_WEEKS * MAX_TEAMS // 2
TeamId = Annotated[int, Field(ge=0, le=1000)]
Score = Annotated[float, Field(ge=-100, le=1000, allow_inf_nan=False)]


class RivalryGame(ExtensionModel):
    week: Annotated[int, Field(ge=1, le=MAX_WEEKS)]
    home: TeamId
    away: TeamId
    home_score: Score
    away_score: Score


class RivalrySeason(ExtensionModel):
    season: Annotated[int, Field(ge=2000, le=2100)]
    games: Annotated[list[RivalryGame], Field(max_length=MAX_GAMES)]


class EspnRivalrySnapshot(ExtensionModel):
    teams: Annotated[list[TeamId], Field(min_length=1, max_length=MAX_TEAMS)]
    """This season's team numbers."""
    my_team: TeamId | None = None
    """The person's own team, when the page could tell."""
    seasons: Annotated[list[RivalrySeason], Field(min_length=1, max_length=MAX_SEASONS)]
    left_out: Annotated[int, Field(ge=0, le=MAX_GAMES * MAX_SEASONS)] = 0
    """Past games not sent because a team's owner is not in the league now."""


def espn_rivalries(snapshot: EspnRivalrySnapshot) -> LeagueRivalries:
    """Raises ``ValueError`` when no game has been played yet."""
    current = set(snapshot.teams)
    games = [
        Game(season.season, g.week, g.home, g.away, g.home_score, g.away_score)
        for season in snapshot.seasons
        for g in season.games
        if g.home in current and g.away in current and not (g.home_score == g.away_score == 0)
    ]
    if not games:
        raise ValueError("no game has been played yet")
    mine = snapshot.my_team if snapshot.my_team in current else None
    return LeagueRivalries(
        rivalries(games),
        tuple(sorted(current)),
        len({s.season for s in snapshot.seasons if s.games}),
        snapshot.left_out,
        mine,
        latest_season=max(g.season for g in games),
        games=tuple(games),
    )
