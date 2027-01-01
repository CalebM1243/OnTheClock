"""This week's players, and the rest of the season's, in one order (issue #2196). Pure: no
I/O, and no number of its own. A week's points are the ones the Lineup tab counts
(:attr:`~ontheclock.waivers.live.LivePlayer.counted`); the rest of the season's are each
week's outlook added up, as Trades adds them (:class:`~ontheclock.trades.points.PlayerPoints`)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from ontheclock.domain.enums import Position
from ontheclock.lineups.live import share_left
from ontheclock.waivers.knowledge import Outlook
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import Game
from ontheclock.waivers.player_games import opponent_of

Span = Literal["week", "rest"]
State = Literal["upcoming", "playing", "over"]

LAST_WEEK = 17
"""The last week most leagues play: what "the rest of the season" adds up to."""
RANKED = frozenset({Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF})
FLEX = frozenset({Position.RB, Position.WR, Position.TE})


@dataclass(frozen=True)
class Ranked:
    player: LivePlayer
    points: float
    opponent: str | None
    home: bool | None
    kickoff: datetime | None
    state: State


def weeks_left(week: int) -> range:
    """The weeks counted from ``week``: through :data:`LAST_WEEK`, and past it the one left."""
    return range(week, max(LAST_WEEK, week) + 1)


def _state(game: Game | None, now: datetime) -> State:
    if game is None or now < game.kickoff:
        return "upcoming"
    return "over" if share_left(game.kickoff, now) <= 0.0 else "playing"


def _points(
    player: LivePlayer, span: Span, week: int, outlook: Outlook, state: State, playing: bool
) -> float:
    """What he is ranked by; 0 leaves him off the list."""
    if span == "rest":
        return sum(outlook.outlook(player.player_id, w, week) for w in weeks_left(week))
    # Nobody without a game; before his, nobody who can't play.
    if not playing or (state == "upcoming" and player.chance == 0.0):
        return 0.0
    return player.counted


def ranking(
    players: Mapping[str, LivePlayer],
    games: Mapping[str, Game],
    outlook: Outlook,
    *,
    week: int,
    span: Span,
    now: datetime,
) -> list[Ranked]:
    """Everyone with points to show, most first, level ones by name. With no schedule read
    (``games`` empty) nobody is left off for having no game."""
    found = []
    for player in players.values():
        if player.position not in RANKED:
            continue
        game = None if player.team is None else games.get(player.team)
        state = _state(game, now)
        playing = game is not None or (not games and player.team is not None)
        points = _points(player, span, week, outlook, state, playing)
        if round(points, 1) <= 0:
            continue
        opponent = None if game is None or player.team is None else opponent_of(games, player.team)
        home = None if game is None else game.home
        kickoff = None if game is None else game.kickoff
        found.append(Ranked(player, round(points, 1), opponent, home, kickoff, state))
    return sorted(found, key=lambda r: (-r.points, r.player.name.casefold(), r.player.player_id))
