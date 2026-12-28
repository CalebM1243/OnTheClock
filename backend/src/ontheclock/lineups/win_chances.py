"""Each club's chance to win each week, for survivor pools (#2238). Pure: rows of
nflverse's schedule file in, a grid out.

A game with a betting line takes its chance from the line; a later week with none takes
it from the clubs' strengths, worked out from every line the season has so far, with home
field added (:func:`~ontheclock.lineups.nfl_bracket.ratings`, shared with the playoff
pool). ``docs/SURVIVOR.md`` has how both did on 2015 to 2025.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ontheclock.lineups import nfl_bracket

WEEKS = range(1, 19)


@dataclass(frozen=True)
class Cell:
    week: int
    opponent: str
    home: bool
    neutral: bool
    chance: float
    lined: bool
    """From this game's own betting line; otherwise from the two clubs' strengths."""
    won: bool | None
    """``None`` until played (a tie counts as not won)."""


@dataclass(frozen=True)
class Grid:
    week: int
    """The first week with a game still to play; 19 once the season is over."""
    clubs: Mapping[str, Mapping[int, Cell]]
    """By club, then week; a week off has no entry."""


def grid(rows: Iterable[Mapping[str, str]], season: int) -> Grid | None:
    """``None`` until the season's schedule is out with at least one line."""
    games: list[tuple[int, nfl_bracket.Game]] = []
    for row in rows:
        number = row.get("week") or ""
        if row.get("season") != str(season) or not number.isdecimal() or int(number) not in WEEKS:
            continue
        games.extend((int(number), game) for game in nfl_bracket.parse([row], season))
    games = [(week, game) for week, game in games if game.round == "REG"]
    if not any(game.line is not None for _, game in games):
        return None
    rated = nfl_bracket.ratings([game for _, game in games])
    clubs: dict[str, dict[int, Cell]] = {}
    for week, game in games:
        scored = game.home_score is not None and game.away_score is not None
        margin = (
            game.line
            if game.line is not None
            else rated.margin(game.home, game.away, neutral=game.neutral)
        )
        chance = nfl_bracket.win_chance(margin)
        for home, team, other in ((True, game.home, game.away), (False, game.away, game.home)):
            clubs.setdefault(team, {})[week] = Cell(
                week=week,
                opponent=other,
                home=home,
                neutral=game.neutral,
                chance=chance if home else 1.0 - chance,
                lined=game.line is not None,
                won=(game.winner == team) if scored else None,
            )
    unplayed = [week for week, game in games if game.home_score is None]
    return Grid(min(unplayed, default=max(WEEKS) + 1), clubs)
