"""Injury luck (issue #2311): what players out hurt cost each fantasy team, in points.

It describes the weeks played; it forecasts nothing and advises nothing. docs/LUCK.md
says what counts. :mod:`ontheclock.luck.health` reads who was out hurt.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.nfl import NFL_TEAMS
from ontheclock.transactions.grade import SeasonData, season_averages, starting_from

MIN_GAMES = 3
"""Fewer games played than this is no fair average."""


@dataclass(frozen=True)
class InjuryBase:
    """What the report card read that injury luck needs: the season, the finished
    regular-season weeks and the players' names."""

    data: SeasonData
    weeks: tuple[int, ...]
    names: Mapping[str, str]


@dataclass(frozen=True)
class Health:
    """Who was out hurt in one NFL season, by one platform's player ids."""

    hurt: Mapping[str, frozenset[int]]
    known: frozenset[str]
    """Every player the roster file names: the others can't be matched."""
    weeks: frozenset[int]
    """Weeks the roster file holds."""
    clubs: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class HurtPlayer:
    player: str
    name: str
    position: str | None
    weeks: tuple[int, ...]
    """The weeks that cost points (or, with too few games, the weeks out)."""
    points: float


@dataclass(frozen=True)
class TeamInjuries:
    team: int
    points: float
    players: tuple[HurtPlayer, ...]
    """Worst first."""
    too_few: tuple[HurtPlayer, ...]
    """Out hurt with fewer than three games played: left out of the sum."""
    by_week: Mapping[int, float]


@dataclass(frozen=True)
class InjuryLuck:
    teams: tuple[TeamInjuries, ...]
    """Most points lost first."""
    weeks: tuple[int, ...]
    missing_weeks: tuple[int, ...]
    """Finished weeks the injury files don't hold yet."""
    matched: int
    unmatched: int
    """Rostered players (team defences aside) found, and not found, in the files."""


def _would_start(
    seats: tuple[RosterSlot, ...],
    positions: Mapping[str, Position],
    averages: Mapping[str, float],
    roster: frozenset[str],
) -> frozenset[str]:
    """Who would have started with the whole roster healthy, by season average."""
    players = sorted(p for p in roster if p in averages)
    chosen = starting_from(seats, [(positions.get(p), averages[p]) for p in players])
    return frozenset(players[i] for i in chosen)


class _Count:
    def __init__(self) -> None:
        self.points: dict[str, float] = defaultdict(float)
        self.weeks: dict[str, list[int]] = defaultdict(list)
        self.short: dict[str, list[int]] = defaultdict(list)
        self.by_week: dict[int, float] = defaultdict(float)


def injury_luck(base: InjuryBase, health: Health) -> InjuryLuck:
    data = base.data
    averages, levels = season_averages(data)
    games: dict[str, int] = defaultdict(int)
    for scored in data.points.values():
        for player, value in scored.items():
            games[player] += value != 0
    counted = tuple(w for w in base.weeks if w in health.weeks)
    counts: dict[int, _Count] = defaultdict(_Count)
    seen: set[str] = set()
    for week in counted:
        for team, roster in data.rosters.get(week, {}).items():
            count = counts[team]
            seen |= roster
            out = [
                p
                for p in sorted(roster)
                if week in health.hurt.get(p, ()) and not data.points.get(week, {}).get(p)
            ]
            if not out:
                continue
            starters = _would_start(data.seats, data.positions, averages, roster)
            for player in out:
                if games[player] < MIN_GAMES:
                    count.short[player].append(week)
                    continue
                position = data.positions.get(player)
                if position is None or player not in starters:
                    continue
                free = data.replacement.get(week, {}).get(position, levels.get(position))
                if free is None or (cost := averages[player] - free) <= 0:
                    continue
                count.points[player] += cost
                count.weeks[player].append(week)
                count.by_week[week] += cost

    def named(player: str, weeks: list[int], points: float) -> HurtPlayer:
        position = data.positions.get(player)
        return HurtPlayer(
            player,
            base.names.get(player, "A player we can't name"),
            None if position is None else position.value,
            tuple(weeks),
            points,
        )

    teams = []
    for team, count in counts.items():
        players = sorted(count.points, key=lambda p: (-count.points[p], p))
        teams.append(
            TeamInjuries(
                team,
                sum(count.points.values()),
                tuple(named(p, count.weeks[p], count.points[p]) for p in players),
                tuple(named(p, w, 0.0) for p, w in sorted(count.short.items())),
                dict(count.by_week),
            )
        )
    # Team defences: a team's letters on Sleeper, a negative number on ESPN.
    people = {p for p in seen if p not in NFL_TEAMS and not p.startswith("-")}
    return InjuryLuck(
        tuple(sorted(teams, key=lambda t: (-t.points, t.team))),
        counted,
        tuple(w for w in base.weeks if w not in health.weeks),
        len(people & health.known),
        len(people - health.known),
    )
