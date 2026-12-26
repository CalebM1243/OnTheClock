"""What one player did this season, week by week, for the player view
(:mod:`ontheclock.api.player`). Facts only: every number is a game that was played, in the
league's scoring, from the season the waiver page already holds
(:class:`~ontheclock.waivers.stats.SeasonStats`). Nothing here is a forecast."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from ontheclock.waivers.matchup import Game, WeekLines
from ontheclock.waivers.stats import SeasonStats


class Schedule(Protocol):
    """The part of :class:`~ontheclock.waivers.matchup.GameLines` read here."""

    async def byes(self, season: int) -> Mapping[str, int] | None: ...

    async def week(self, season: int, week: int) -> WeekLines | None: ...


@dataclass(frozen=True)
class PlayedWeek:
    week: int
    points: float | None
    """``None``: he has no points that week (on a bye, hurt, or never got in)."""
    bye: bool
    """His team had no game that week."""


@dataclass(frozen=True)
class SeasonLine:
    games: int
    points: float
    rank: int
    """His place among the players of his position by points so far (1 is the most; level
    players share a place)."""
    ranked: int
    """How many of them have played."""


def played_weeks(stats: SeasonStats, player_id: str) -> tuple[PlayedWeek, ...]:
    """Every week behind us, week 1 first."""
    return tuple(
        PlayedWeek(week, stats.shown_points(week).get(player_id), _bye(stats, player_id, week))
        for week in range(1, stats.weeks + 1)
    )


def _bye(stats: SeasonStats, player_id: str, week: int) -> bool:
    if player_id in stats.week_points(week) or not stats.teams_playing[week - 1]:
        return False
    team = stats.team_before(player_id, week)
    return team is not None and team not in stats.teams_playing[week - 1]


def club_in(stats: SeasonStats, player_id: str, week: int, club_now: str | None) -> str | None:
    """The NFL team he belonged to in a week behind us, by the games he played. ``None``
    for a week he missed around a change of clubs: nothing says when he moved."""
    history = stats.teams_seen.get(player_id, ())
    club = next((name for seen, name in reversed(history) if seen <= week), None)
    if player_id in stats.week_points(week):
        return club
    moved = next((seen for seen, _ in history if seen > week), None)
    if moved is None and club_now in (None, club):
        return club
    # He changed clubs later on: still his old one if he played for it after this week.
    until = stats.weeks + 1 if moved is None else moved
    later = any(player_id in stats.week_points(w) for w in range(week + 1, until))
    return club if later else None


async def opponents_in(
    lines: Schedule, season: int, clubs: Mapping[int, str | None]
) -> dict[int, str]:
    """By week, who his team plays: "vs KC" at home, "@ BUF" away. ``clubs``: his team in
    each week. Weeks on a bye or without a team are left out; all of them when the season's
    schedule can't be read (week by week from another source would keep the page waiting)."""
    wanted = {week: club for week, club in clubs.items() if club is not None}
    if not wanted or await lines.byes(season) is None:
        return {}
    found: dict[int, str] = {}
    for week, club in wanted.items():
        read = await lines.week(season, week)
        other = None if read is None else opponent_of(read.games, club)
        if read is not None and other is not None:
            found[week] = f"{'vs' if read.games[club].home else '@'} {other}"
    return found


def season_line(stats: SeasonStats, player_id: str) -> SeasonLine | None:
    """His season so far; ``None`` before his first game or without a position."""
    position = stats.positions.get(player_id)
    if position is None:
        return None
    totals: dict[str, float] = {}
    games = 0
    for week in range(1, stats.weeks + 1):
        points = stats.shown_points(week)
        games += player_id in points
        for other, scored in points.items():
            if stats.positions.get(other) is position:
                totals[other] = totals.get(other, 0.0) + scored
    if not games:
        return None
    # Rounded, so a sum's last digits never put two level players in two places.
    mine = round(totals[player_id], 2)
    ahead = sum(1 for total in totals.values() if round(total, 2) > mine)
    return SeasonLine(games, mine, ahead + 1, len(totals))


def opponent_of(games: Mapping[str, Game], team: str) -> str | None:
    """Who ``team`` plays this week. The schedule keeps each side of a game apart; the
    other side is the one with the same kickoff, place and betting line. ``None`` when
    that doesn't settle it."""
    mine = games.get(team)
    if mine is None:
        return None
    found = [
        other
        for other, game in games.items()
        if other != team
        and game.home is not mine.home
        and game.kickoff == mine.kickoff
        and game.venue == mine.venue
        and game.total == mine.total
        and _mirrored(game.spread, mine.spread)
    ]
    return found[0] if len(found) == 1 else None


def _mirrored(one: float | None, other: float | None) -> bool:
    return one is other is None or (one is not None and other is not None and one == -other)
