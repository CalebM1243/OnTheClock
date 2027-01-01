"""What one player did this season, week by week, for the player view
(:mod:`ontheclock.api.player`). Facts only: every number is a game that was played, in the
league's scoring, from the season the waiver page already holds
(:class:`~ontheclock.waivers.stats.SeasonStats`). Nothing here is a forecast."""

from __future__ import annotations

import math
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
    line: str | None = None
    """What he did in the game, in words (:func:`stat_line`); ``None`` when not known."""


@dataclass(frozen=True)
class SeasonLine:
    games: int
    points: float
    rank: int
    """His place among the players of his position by points so far (1 is the most; level
    players share a place)."""
    ranked: int
    """How many of them have played."""


def played_weeks(
    stats: SeasonStats, player_id: str, lines: Mapping[int, Mapping[str, float]] | None = None
) -> tuple[PlayedWeek, ...]:
    """Every week behind us, week 1 first. ``lines``: his own stats by week, where held."""
    return tuple(
        PlayedWeek(
            week,
            points := stats.shown_points(week).get(player_id),
            _bye(stats, player_id, week),
            None if points is None or not lines or week not in lines else stat_line(lines[week]),
        )
        for week in range(1, stats.weeks + 1)
    )


def _count(stats: Mapping[str, float], name: str) -> int:
    value = stats.get(name, 0.0)
    return round(value) if math.isfinite(value) else 0


def _scores(count: int, word: str = "TD") -> list[str]:
    return [f"{count} {word}"] if count else []


def _passing(stats: Mapping[str, float]) -> tuple[int, str] | None:
    tried = _count(stats, "pass_att")
    if tried <= 0:
        return None
    yards = _count(stats, "pass_yd")
    parts = [f"{_count(stats, 'pass_cmp')}/{tried} pass", f"{yards} yds"]
    parts += _scores(_count(stats, "pass_td")) + _scores(_count(stats, "pass_int"), "INT")
    return yards, ", ".join(parts)


def _rushing(stats: Mapping[str, float]) -> tuple[int, str] | None:
    carries = _count(stats, "rush_att")
    if carries <= 0:
        return None
    yards = _count(stats, "rush_yd")
    parts = [f"{carries} car", f"{yards} yds"]
    return yards, ", ".join(parts + _scores(_count(stats, "rush_td")))


def _receiving(stats: Mapping[str, float], targets: bool = True) -> tuple[int, str] | None:
    caught, thrown = _count(stats, "rec"), _count(stats, "rec_tgt")
    # Thrown to and nothing caught is a line only where the targets are said.
    if caught <= 0 and (thrown <= 0 or not targets):
        return None
    yards = _count(stats, "rec_yd")
    catches = f"{caught} rec"
    # A source without targets still has the catches.
    if targets and thrown >= caught and thrown > 0:
        catches += f" ({thrown} tgt)"
    return yards, ", ".join([catches, f"{yards} yds", *_scores(_count(stats, "rec_td"))])


def _kicking(stats: Mapping[str, float]) -> str | None:
    goals, points = _count(stats, "fga"), _count(stats, "xpa")
    made, extra = _count(stats, "fgm"), _count(stats, "xpm")
    parts = []
    if max(goals, made) > 0:
        parts.append(f"{made}/{max(goals, made)} FG")
    if max(points, extra) > 0:
        parts.append(f"{extra}/{max(points, extra)} XP")
    return ", ".join(parts) or None


def _defending(stats: Mapping[str, float]) -> str | None:
    if "pts_allow" not in stats:
        return None
    sacks, taken = _count(stats, "sack"), _count(stats, "int") + _count(stats, "fum_rec")
    parts = [f"{_count(stats, 'pts_allow')} pts allowed"]
    parts += _scores(sacks, "sack" if sacks == 1 else "sacks")
    parts += _scores(taken, "takeaway" if taken == 1 else "takeaways")
    return ", ".join(parts + _scores(_count(stats, "def_td")))


def _snaps(stats: Mapping[str, float]) -> str | None:
    his, all_of = stats.get("off_snp", 0.0), stats.get("tm_off_snp", 0.0)
    if not (math.isfinite(his) and math.isfinite(all_of)) or his <= 0.0 or all_of < his:
        return None
    return f"{round(100 * his / all_of)}% snaps"


def stat_line(stats: Mapping[str, float], *, short: bool = False) -> str | None:
    """What he did in one game, in a line short enough for a phone: "6 rec (8 tgt),
    94 yds, 1 TD · 3 car, 12 yds · 81% snaps", the part with the most yards first. A club's defense
    and a kicker get theirs. ``None`` when the row has none of it (a defender, say).
    ``short``: for a row in a list, without the targets and the snaps: "6 rec, 94 yds,
    1 TD · 3 car, 12 yds"."""
    ways = (_passing(stats), _rushing(stats), _receiving(stats, targets=not short))
    parts = [words for _, words in sorted((w for w in ways if w), key=lambda way: -way[0])]
    if not parts:
        parts = [words for words in (_kicking(stats), _defending(stats)) if words]
    snaps = _snaps(stats) if parts and not short else None
    return " \u00b7 ".join([*parts, *([snaps] if snaps else [])]) or None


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


_SPOTS = {
    "QB": "QB",
    "RB": "RB",
    "FB": "FB",
    "TE": "TE",
    "WR": "WR",
    "LWR": "WR (left)",
    "RWR": "WR (right)",
    "SWR": "slot WR",
    "K": "K",
    "PK": "K",
}
_PLACES = ("1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th", "9th")


def depth_words(spot: str | None, order: int | None) -> str | None:
    """His place on his club's depth chart, short enough for a phone: "2nd RB", "1st slot
    WR". Receivers are counted at each of a club's three spots, so the spot is said with
    the place. ``None`` for a spot or place that says nothing to a manager."""
    where = _SPOTS.get(spot or "")
    if where is None or order is None or not 1 <= order <= len(_PLACES):
        return None
    return f"{_PLACES[order - 1]} {where}"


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
