"""How a player did with and without a teammate (issue #2876): his games this season, each
teammate who missed some of them, and both averages. A game is one he got into on offense
(:func:`~ontheclock.waivers.usage_line.played`). A bye, and a week a teammate was with
another club, are neither with nor without him. Facts only: nothing here is advice."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.domain.enums import Position
from ontheclock.waivers.roles import left_early_weeks
from ontheclock.waivers.usage_line import played, usage_weeks

REST_WEEK = 18
"""Listed with the games, left out of the averages: starters sit."""
MIN_WITHOUT = 2
MIN_WITH = 3
MIN_POINTS = 6.0
"""A teammate matters when he gave this many points a game."""
MOST = 6
TOP_POINTS = 8.0
"""A player is on the season's list when one of his two averages reaches this."""

POSITIONS = {p.value: p for p in (Position.QB, Position.RB, Position.WR, Position.TE)}

Scorer = Callable[[Mapping[str, float]], float]


@dataclass(frozen=True)
class Game:
    week: int
    team: str
    points: float
    targets: int
    carries: int
    snaps: int | None
    left_early: bool = False


@dataclass
class Player:
    position: str
    lines: dict[int, Mapping[str, float]] = field(default_factory=dict)
    teams: dict[int, str] = field(default_factory=dict)
    """By week he has a row: the club he was with."""
    games: dict[int, Game] = field(default_factory=dict)
    """By week he played."""

    def club(self, week: int) -> str | None:
        """His club that week. Without a row: the one he had on both sides of it, or on the
        only side there is; ``None`` when he changed clubs around it."""
        if (team := self.teams.get(week)) is not None:
            return team
        before = max((w for w in self.teams if w < week), default=None)
        after = min((w for w in self.teams if w > week), default=None)
        near = {self.teams[w] for w in (before, after) if w is not None}
        return near.pop() if len(near) == 1 else None


@dataclass(frozen=True)
class Side:
    games: int
    points: float
    targets: float
    carries: float


@dataclass(frozen=True)
class Teammate:
    player_id: str
    beside: Side
    """With him."""
    without: Side
    weeks_beside: tuple[int, ...]
    weeks_without: tuple[int, ...]

    @property
    def size(self) -> float:
        return abs(self.without.points - self.beside.points)


@dataclass(frozen=True)
class Season:
    players: Mapping[str, Player]
    clubs: Mapping[str, tuple[str, ...]]
    """By club, everyone who had a row with it."""


def _number(stats: Mapping[str, float], name: str) -> int:
    return round(stats.get(name, 0.0))


def _add(players: dict[str, Player], week: int, row: SleeperStatRow, score: Scorer) -> None:
    listed = row.player
    position = None if listed is None else listed.position
    if position is None or position not in POSITIONS or not row.team:
        return
    one = players.setdefault(row.player_id, Player(position))
    one.teams[week] = row.team
    one.lines[week] = row.stats
    if played(row.stats):
        share = row.stats.get("tm_off_snp", 0.0)
        one.games[week] = Game(
            week,
            row.team,
            round(score(row.stats), 2),
            _number(row.stats, "rec_tgt"),
            _number(row.stats, "rush_att"),
            round(100 * row.stats.get("off_snp", 0.0) / share) if share > 0 else None,
        )


def _mark_left_early(one: Player) -> None:
    usage = usage_weeks(one.lines, POSITIONS[one.position])
    for week in left_early_weeks(usage):
        game = one.games.get(week)
        if game is not None:
            one.games[week] = replace(game, left_early=True)


def season(weeks: Sequence[Sequence[SleeperStatRow]], score: Scorer) -> Season:
    """``weeks``: week 1's rows first. ``score``: a row's points in the league's scoring."""
    players: dict[str, Player] = {}
    for number, rows in enumerate(weeks, start=1):
        for row in rows:
            _add(players, number, row, score)
    clubs: dict[str, set[str]] = {}
    for player_id, one in players.items():
        _mark_left_early(one)
        for team in one.teams.values():
            clubs.setdefault(team, set()).add(player_id)
    return Season(players, {team: tuple(sorted(ids)) for team, ids in clubs.items()})


def side(games: Sequence[Game]) -> Side:
    """Averages a game; nothing to average is zeros with a count of 0."""
    count = len(games)
    if not count:
        return Side(0, 0.0, 0.0, 0.0)
    return Side(
        count,
        round(sum(g.points for g in games) / count, 1),
        round(sum(g.targets for g in games) / count, 1),
        round(sum(g.carries for g in games) / count, 1),
    )


def counted(one: Player) -> list[Game]:
    """His games that go into averages, week 1 first."""
    return [g for week, g in sorted(one.games.items()) if week < REST_WEEK]


def _against(games: Sequence[Game], other_id: str, other: Player) -> Teammate | None:
    clubs = {g.team for g in games}
    theirs = [g.points for g in counted(other) if g.team in clubs]
    if not theirs or sum(theirs) / len(theirs) < MIN_POINTS:
        return None
    beside: list[Game] = []
    without: list[Game] = []
    for game in games:
        if other.club(game.week) != game.team:
            continue
        there = other.games.get(game.week)
        (beside if there is not None else without).append(game)
    if len(without) < MIN_WITHOUT or len(beside) < MIN_WITH:
        return None
    return Teammate(
        other_id,
        side(beside),
        side(without),
        tuple(g.week for g in beside),
        tuple(g.week for g in without),
    )


def teammates(found: Season, player_id: str) -> list[Teammate]:
    """The teammates who missed some of his games, best scorers first, at most
    :data:`MOST`."""
    one = found.players.get(player_id)
    if one is None:
        return []
    games = counted(one)
    near = {other for team in {g.team for g in games} for other in found.clubs.get(team, ())}
    shared = [
        with_him
        for other in sorted(near - {player_id})
        if (with_him := _against(games, other, found.players[other])) is not None
    ]
    shared.sort(key=lambda t: -side(counted(found.players[t.player_id])).points)
    return shared[:MOST]


def largest(found: Season) -> list[tuple[str, Teammate]]:
    """Each player's biggest difference in points, the biggest of all first."""
    rows = []
    for player_id in found.players:
        matter = [
            t
            for t in teammates(found, player_id)
            if max(t.beside.points, t.without.points) >= TOP_POINTS
        ]
        if matter:
            rows.append((player_id, max(matter, key=lambda t: t.size)))
    return sorted(rows, key=lambda row: (-row[1].size, row[0]))
