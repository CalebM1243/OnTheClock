"""Where each team's points came from: its draft, its pickups, its trades (issue #2206).

Only points scored in the starting lineup in the regular season count. A player belongs to
the way he last came to the team: drafted, dropped and picked up again counts as picked up
from then on, and traded away and back counts as traded for. It says what happened, not who
managed well. Pure: no I/O.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from ontheclock.domain.enums import Position
from ontheclock.transactions.draft import DraftPick
from ontheclock.transactions.grade import Move, MoveKind, SeasonData

DRAFTED = "drafted"
KEPT = "kept"
ADDED = "added"
TRADED = "traded"
BEFORE = "before"
"""Dynasty: on the team before this season."""
OTHER = "other"
"""Nothing says how he came: a commissioner's move, say."""
SOURCES = (DRAFTED, KEPT, ADDED, TRADED, BEFORE, OTHER)
STREAMED = frozenset({Position.K, Position.DEF})
BEST = 3


@dataclass(frozen=True)
class BuiltPlayer:
    player_id: str
    name: str
    position: str | None
    team: str | None
    points: float


@dataclass(frozen=True)
class View:
    """One team's points by source, with or without kickers and defenses."""

    points: Mapping[str, float]
    """Source -> points; only sources that gave any."""
    best: Mapping[str, tuple[BuiltPlayer, ...]]
    by_week: tuple[tuple[int, Mapping[str, float]], ...]


@dataclass(frozen=True)
class TeamBuilt:
    team: int
    all: View
    skill: View
    """Without kickers and defenses."""


@dataclass(frozen=True)
class BuiltCard:
    teams: tuple[TeamBuilt, ...]
    weeks: tuple[int, ...]
    missing_weeks: tuple[int, ...] = ()
    """Weeks before the last one that there is nothing for."""


@dataclass(frozen=True)
class _Came:
    """How players came to teams, from the moves and the draft."""

    adds: Mapping[tuple[int, str], Sequence[tuple[int, str]]]
    drops: Mapping[tuple[int, str], Sequence[int]]
    drafted: Mapping[tuple[int, str], str]
    otherwise: str

    def source(self, team: int, player: str, week: int) -> str:
        key = (team, player)
        added = [a for a in self.adds.get(key, ()) if a[0] <= week]
        since, found = max(added, key=lambda a: (a[0], a[1] == TRADED), default=(0, ""))
        if not found:
            found = self.drafted.get(key, "")
        # Let go after that, and here again with no move that says how.
        if not found or any(since < d < week for d in self.drops.get(key, ())):
            return self.otherwise
        return found


def _came(moves: Sequence[Move], draft: Sequence[DraftPick], *, dynasty: bool) -> _Came:
    adds: dict[tuple[int, str], list[tuple[int, str]]] = {}
    drops: dict[tuple[int, str], list[int]] = {}
    for move in moves:
        how = TRADED if move.kind is MoveKind.TRADE else ADDED
        for side in move.sides:
            for player in side.gets:
                adds.setdefault((side.team, player), []).append((move.week, how))
            for player in side.gives:
                drops.setdefault((side.team, player), []).append(move.week)
    drafted = {(p.team, p.player): KEPT if p.keeper else DRAFTED for p in draft}
    return _Came(adds, drops, drafted, BEFORE if dynasty else OTHER)


@dataclass(frozen=True)
class _Scored:
    """One starter's week."""

    week: int
    player: str
    source: str
    points: float


def built_of(
    data: SeasonData,
    moves: Sequence[Move],
    draft: Sequence[DraftPick],
    *,
    last_week: int,
    dynasty: bool,
    names: Mapping[str, str],
    about: Callable[[str], tuple[str | None, str | None]],
    first_week: int = 1,
) -> BuiltCard | None:
    """The season's starting points by source. ``last_week``: the last one that counts.
    ``about``: a player's position and NFL team.
    ``None`` when no lineup was read."""
    weeks = tuple(w for w in sorted(data.rosters) if w <= last_week and data.starters.get(w))
    if not weeks:
        return None
    came = _came(moves, draft, dynasty=dynasty)

    def player(player_id: str, points: float) -> BuiltPlayer:
        position, team = about(player_id)
        name = names.get(player_id, player_id)
        return BuiltPlayer(player_id, name, position, team, round(points, 2))

    scored: dict[int, list[_Scored]] = {}
    for week in weeks:
        for team, starters in data.starters[week].items():
            points = data.points.get(week, {})
            scored.setdefault(team, []).extend(
                _Scored(week, p, came.source(team, p, week), points.get(p, 0.0))
                for p in sorted(starters)
            )
    teams = tuple(
        TeamBuilt(
            team,
            _view(rows, weeks, player),
            _view([r for r in rows if data.positions.get(r.player) not in STREAMED], weeks, player),
        )
        for team, rows in sorted(scored.items())
    )
    missing = tuple(w for w in range(first_week, weeks[-1]) if w not in weeks)
    return BuiltCard(teams, weeks, missing)


def _sums(rows: Sequence[_Scored]) -> dict[str, float]:
    found: dict[str, float] = {}
    for row in rows:
        found[row.source] = found.get(row.source, 0.0) + row.points
    return {s: round(found[s], 2) for s in SOURCES if s in found}


def _view(
    rows: Sequence[_Scored], weeks: Sequence[int], player: Callable[[str, float], BuiltPlayer]
) -> View:
    players: dict[str, dict[str, float]] = {}
    for row in rows:
        of_source = players.setdefault(row.source, {})
        of_source[row.player] = of_source.get(row.player, 0.0) + row.points
    best = {}
    for source, totals in players.items():
        top = sorted(totals.items(), key=lambda t: (-t[1], t[0]))[:BEST]
        best[source] = tuple(player(p, points) for p, points in top)
    by_week = tuple((w, _sums([r for r in rows if r.week == w])) for w in weeks)
    return View(_sums(rows), best, by_week)
