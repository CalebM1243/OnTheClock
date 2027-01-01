"""A person's chance to win as it went during the games (issue #2182): what is kept.

A point is added when the points or the chance have changed, at most one a minute. While
nothing changes, the last point's ``until`` is moved on, so a stretch where somebody was
looking can be told from a gap where nobody was: more than :data:`GAP` between a point's
``until`` and the next one's ``at``. Each point also has what the two lineups' players
had scored where that changed, so the biggest turn can be put down to a player.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from ontheclock.lineups.league import LineupWeek

GAP = timedelta(minutes=20)
APART = timedelta(minutes=1)
BEFORE = timedelta(minutes=10)
"""A game window starts this long before a kickoff, so the line starts at the chance then."""
GAME = timedelta(hours=4, minutes=30)
"""And ends this long after it: the longest a game runs, overtime and all."""
MAX_POINTS = 700
"""Most points kept for one week of one league."""


@dataclass(frozen=True)
class Point:
    at: datetime
    until: datetime
    """When it was last seen to still hold."""
    mine: float
    theirs: float
    chance: float
    scored: Mapping[str, float] = field(default_factory=dict)
    """Players whose points changed since the point before (the first: all of them)."""


@dataclass(frozen=True)
class Line:
    team_id: str
    points: tuple[Point, ...] = ()
    names: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Reading:
    """The person's game as one answer had it."""

    mine: float
    theirs: float
    chance: float


def in_game_window(kickoffs: Iterable[datetime], now: datetime) -> bool:
    return any(kickoff - BEFORE <= now <= kickoff + GAME for kickoff in kickoffs)


def players_scored(week: LineupWeek) -> tuple[dict[str, float], dict[str, str]]:
    """What the two teams' starters have scored, and their names."""
    teams = [team for team in (week.mine, week.opponent) if team is not None]
    starters = [p for team in teams for p in team.starters or ()]
    scored = week.scored or {}
    points = {p: round(scored[p], 2) for p in starters if p in scored}
    names = {p: known.name for p in points if (known := week.players.get(p))}
    return points, names


def with_reading(
    kept: Line | None, week: LineupWeek, reading: Reading, now: datetime
) -> Line | None:
    """``kept`` with ``reading``; ``None``: nothing to write."""
    if kept is not None and kept.team_id != week.mine.team_id:
        kept = None
    points = () if kept is None else kept.points
    if points and now - points[-1].at < APART:
        return None
    scored, names = players_scored(week)
    before = scored_after(points)
    point = Point(
        at=now,
        until=now,
        mine=round(reading.mine, 2),
        theirs=round(reading.theirs, 2),
        chance=round(reading.chance, 4),
        scored={p: s for p, s in scored.items() if before.get(p) != s},
    )
    last = points[-1] if points else None
    if (
        last is not None
        and now - last.until <= GAP
        and (last.mine, last.theirs, last.chance) == (point.mine, point.theirs, point.chance)
    ):
        points = (*points[:-1], replace(last, until=now))
    else:
        points = _capped((*points, point))
    held = {} if kept is None else dict(kept.names)
    return Line(week.mine.team_id, points, {**held, **names})


def scored_after(points: Iterable[Point]) -> dict[str, float]:
    """What each player had scored once all of ``points`` had happened."""
    totals: dict[str, float] = {}
    for point in points:
        totals.update(point.scored)
    return totals


def _capped(points: tuple[Point, ...]) -> tuple[Point, ...]:
    """At most :data:`MAX_POINTS`: the point that moved the chance least is folded into
    the next one (never the first or the last)."""
    if len(points) <= MAX_POINTS:
        return points
    at = min(range(1, len(points) - 1), key=lambda i: abs(points[i].chance - points[i - 1].chance))
    after = points[at + 1]
    folded = replace(after, scored={**points[at].scored, **after.scored})
    return (*points[:at], folded, *points[at + 2 :])


TURN = 0.05
"""A smaller step than this between two readings isn't called a turn."""
SCORE = 0.5
"""Less than this between two readings isn't put down to a player."""


@dataclass(frozen=True)
class Turn:
    """The largest step of a line between two readings somebody was there for."""

    at: datetime
    before: float
    after: float
    player: str | None = None
    """Whose points changed most with it; ``None``: nobody's can be told."""
    by: float = 0.0
    news: bool = False
    """Neither team's points changed: something was heard, not scored."""


def biggest_turn(line: Line) -> Turn | None:
    """A step over a gap is left out: nobody saw when it happened."""
    best: Turn | None = None
    totals: dict[str, float] = {}
    last: Point | None = None
    for point in line.points:
        gained = {p: s - totals.get(p, 0.0) for p, s in point.scored.items()}
        totals.update(point.scored)
        before, last = last, point
        if before is None or point.at - before.until > GAP:
            continue
        step = abs(point.chance - before.chance)
        if step < TURN or (best is not None and step <= abs(best.after - best.before)):
            continue
        news = (point.mine, point.theirs) == (before.mine, before.theirs)
        best = Turn(point.at, before.chance, point.chance, news=news)
        moved = {p: by for p, by in gained.items() if abs(by) >= SCORE and p in line.names}
        if moved and not news:
            who = max(moved, key=lambda p: abs(moved[p]))
            best = replace(best, player=line.names[who], by=round(moved[who], 2))
    return best


def comeback(line: Line) -> float:
    """How far up a won-looking game came from its lowest chance; 0 when it ended behind."""
    if not line.points or line.points[-1].chance <= 0.5:
        return 0.0
    return line.points[-1].chance - min(point.chance for point in line.points)
