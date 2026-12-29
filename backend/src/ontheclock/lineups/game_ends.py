"""When a game is really over (docs/LINEUP.md, "During the games"). Pure: no I/O.

:func:`~ontheclock.lineups.live.share_left` tells what is left of a game from its kickoff
alone, and so counts one as unfinished for four hours: most end an hour sooner, and one held
up by the weather can end later. Where the scores feed says how a game stands,
:func:`as_told` moves its kickoff so that the same rule gives the right answer. As with
:meth:`~ontheclock.waivers.matchup.WeekLines.as_played`, a moved time is for judging what is
left and is never shown.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from ontheclock.lineups.game_clock import GAME_MINUTES, Told, minutes_left
from ontheclock.lineups.live import GAME, OVER, STILL_LEFT, share_left
from ontheclock.waivers.matchup import Game, WeekLines

SETTLE = timedelta(minutes=2)
"""After the feed says a game is over, the points of its last plays may still be coming."""
SHORTEST = timedelta(minutes=140)
"""No NFL game ends sooner after kickoff: a feed that says so is wrong."""
BEHIND = 0.1
"""How much more of a game than its kickoff suggests must be left before the feed's clock
is used instead. Below it the kickoff is as good, and the chances stay as they were."""
FRESH = timedelta(minutes=2)
"""Points older than this don't go with the clock of this moment."""


def as_told(
    games: WeekLines | None, told: Told, now: datetime, read_at: datetime | None = None
) -> WeekLines | None:
    """``games`` for judging what is left at ``now``. ``read_at``: when the points beside
    them were read (``None``: just now); points from before a game's end go with the game as
    it was then. A game ``told`` doesn't know stays as it is, so with no feed nothing
    changes."""
    if games is None:
        return None
    at = read_at or now
    moved = {
        team: new
        for team, game in games.games.items()
        if (new := _moved(game, team, told, now, at)) is not game
    }
    return replace(games, games={**games.games, **moved}) if moved else games


def _moved(game: Game, team: str, told: Told, now: datetime, at: datetime) -> Game:
    if team in told.postponed:
        return game if game.postponed else replace(game, postponed=True)
    if game.postponed or game.kickoff > now:
        return game
    seen = told.over.get(team)
    if seen is not None:
        end = max(seen + SETTLE, game.kickoff + SHORTEST)
        # Past the usual limit it is over anyway, such as after a restart late at night.
        early = at >= end and end - OVER < game.kickoff
        return replace(game, kickoff=end - OVER) if early else game
    clock = told.clocks.get(team)
    if clock is None or clock.state != "on" or now - at > FRESH:
        return game
    minutes = minutes_left(clock)
    left = STILL_LEFT if minutes is None else max(STILL_LEFT, minutes / GAME_MINUTES)
    counted = share_left(game.kickoff, now)
    if counted > 0.0 and left <= counted + BEHIND:
        return game
    return replace(game, kickoff=max(game.kickoff, now - GAME * (1.0 - min(left, 0.99))))
