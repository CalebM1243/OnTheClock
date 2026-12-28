"""The all-league team: the best starter at every spot of the league's lineup, over the
regular season (issue #2312).

A player counts for the team that started him, with the points of the weeks it did: one
traded mid-season has two entries. The first team fills the league's own starting spots
with the best entries, the second fills them again from the rest. Points on a bench count
for no team.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from ontheclock.backtest.scoring import _assign
from ontheclock.transactions.defenders import seated_as
from ontheclock.transactions.grade import Move, MoveKind, SeasonData
from ontheclock.transactions.whatif import Schedule, weeks_of

About = Callable[[str], tuple[str | None, str | None]]
"""A player's position and NFL team."""

PER_WEEK = 1e-6
"""Breaks a tie of points in favour of the more points a week, without moving any other."""


@dataclass(frozen=True)
class AllPlayer:
    """One player's season for one team."""

    player_id: str
    name: str
    position: str | None
    team: str | None
    """NFL team letters."""
    fantasy_team: int
    """The league's team that started him."""
    points: float
    weeks: int
    """Weeks the team started him (for the bench's best: weeks it sat him)."""
    slot: str | None = None
    """The lineup spot he fills on an all-league team."""


@dataclass(frozen=True)
class AllLeague:
    first: tuple[AllPlayer, ...]
    second: tuple[AllPlayer, ...]
    pickup: AllPlayer | None
    """The most points of anyone a team added from waivers or free agency."""
    benched: AllPlayer | None
    """The most points a team left one player on its bench."""
    weeks: int
    over: bool
    """The regular season has been played out."""


Entry = tuple[int, str]
"""A team and a player."""


def all_league_of(
    data: SeasonData,
    moves: Sequence[Move],
    names: Mapping[str, str],
    schedule: Schedule,
    matchup_weeks: Mapping[int, tuple[int, ...]] | None = None,
    about: About = lambda _player: (None, None),
) -> AllLeague:
    last = max(weeks_of(matchup_weeks, schedule.regular_weeks))
    weeks = [w for w in data.weeks if w <= last]
    started, sat = _totals(data, weeks)

    def made(entry: Entry, totals: Mapping[Entry, tuple[float, int]]) -> AllPlayer:
        team, player = entry
        points, played = totals[entry]
        position, club = about(player)
        if position is None:
            known = seated_as(data, player)
            position = None if known is None else known.value
        name = names.get(player, "Unknown player")
        return AllPlayer(player, name, position, club, team, round(points, 1), played)

    def team_of(pool: Sequence[Entry]) -> list[tuple[Entry, str]]:
        return _lineup(data, started, pool)

    first = team_of(sorted(started))
    taken = {entry for entry, _ in first}
    second = team_of(sorted(e for e in started if e not in taken))
    added = {
        (side.team, player)
        for move in moves
        if move.kind is not MoveKind.TRADE
        for side in move.sides
        for player in side.gets
    }
    return AllLeague(
        tuple(_seated(made(e, started), slot) for e, slot in first),
        tuple(_seated(made(e, started), slot) for e, slot in second),
        _best(added & started.keys(), started, made),
        _best(sat.keys(), sat, made),
        len(weeks),
        bool(weeks) and max(weeks) >= last,
    )


def _seated(player: AllPlayer, slot: str) -> AllPlayer:
    return AllPlayer(**{**player.__dict__, "slot": slot})


def _best(
    entries: object,
    totals: Mapping[Entry, tuple[float, int]],
    made: Callable[[Entry, Mapping[Entry, tuple[float, int]]], AllPlayer],
) -> AllPlayer | None:
    found = sorted(entries, key=lambda e: (-totals[e][0], e))  # type: ignore[call-overload]
    if not found or totals[found[0]][0] <= 0:
        return None
    return made(found[0], totals)


def _totals(
    data: SeasonData, weeks: Sequence[int]
) -> tuple[dict[Entry, tuple[float, int]], dict[Entry, tuple[float, int]]]:
    """Each team's points and weeks from each player it started, and from each it sat."""
    started: dict[Entry, list[float]] = defaultdict(list)
    sat: dict[Entry, list[float]] = defaultdict(list)
    for week in weeks:
        points = data.points.get(week, {})
        for team, lineup in data.starters.get(week, {}).items():
            if not lineup:  # a lineup the platform didn't give: the week isn't judged
                continue
            for player in lineup:
                started[team, player].append(points.get(player, 0.0))
            for player in data.rosters.get(week, {}).get(team, frozenset()) - lineup:
                sat[team, player].append(points.get(player, 0.0))

    def summed(found: Mapping[Entry, list[float]]) -> dict[Entry, tuple[float, int]]:
        return {entry: (sum(values), len(values)) for entry, values in found.items()}

    return summed(started), summed(sat)


def _lineup(
    data: SeasonData, totals: Mapping[Entry, tuple[float, int]], pool: Sequence[Entry]
) -> list[tuple[Entry, str]]:
    """The best lineup of ``pool``, in the order of the league's spots. A player with two
    entries (two teams started him) is on it once, by the better one."""
    left = list(pool)
    while True:
        players = [
            (seated_as(data, p), totals[t, p][0] + PER_WEEK * totals[t, p][0] / totals[t, p][1])
            for t, p in left
        ]
        seated = _assign(data.seats, players)
        twice: set[int] = set()
        seen: set[str] = set()
        for i, _ in sorted(seated, key=lambda pair: -players[pair[0]][1]):
            if left[i][1] in seen:
                twice.add(i)
            seen.add(left[i][1])
        if not twice:
            break
        left = [entry for i, entry in enumerate(left) if i not in twice]
    order = {slot: at for at, slot in reversed(list(enumerate(data.seats)))}
    seated = sorted(seated, key=lambda pair: (order[pair[1]], -players[pair[0]][1]))
    return [(left[i], slot.value) for i, slot in seated]
