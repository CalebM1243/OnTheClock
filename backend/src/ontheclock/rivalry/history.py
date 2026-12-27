"""A league's history from the games the rivalries are made of (docs/RIVALRIES.md):
champions, everyone's all-time record, the best and worst season and the longest runs.

Platform-free and pure. Teams are the current season's team numbers, as in
:mod:`.compute`; regular-season games between managers still in the league.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from ontheclock.rivalry.compute import Game

SHARE_OF_SEASON = 0.5
"""A season counts as a best or worst one only with at least this share of the most games
anybody played in a season, so one week of a new season is never "the best ever"."""
MIN_RUN = 2


@dataclass(frozen=True)
class Champion:
    season: int
    team: int | None
    """``None``: not known, or a manager who has left (``former``)."""
    former: bool = False


@dataclass(frozen=True)
class Record:
    team: int
    wins: int
    losses: int
    ties: int
    points_per_game: float
    seasons: int = 1
    season: int | None = None
    """The season of a one-season record; ``None``: all of them together."""


@dataclass(frozen=True)
class Run:
    team: int
    season: int
    games: int


@dataclass(frozen=True)
class History:
    records: tuple[Record, ...]
    """All-time, the best share of games won first."""
    best: Record | None
    worst: Record | None
    winning_run: Run | None
    losing_run: Run | None
    first_season: int | None
    last_season: int | None


@dataclass(frozen=True)
class _Result:
    week: int
    points: float
    side: int
    """+1 won, -1 lost, 0 tied."""


Results = dict[tuple[int, int], list[_Result]]
"""(team, season) -> the team's games of that season, in week order."""


def _results(games: Iterable[Game]) -> Results:
    out: Results = defaultdict(list)
    for game in games:
        if game.team_a == game.team_b:
            continue
        for team, points in ((game.team_a, game.points_a), (game.team_b, game.points_b)):
            side = 0 if game.winner is None else 1 if game.winner == team else -1
            out[team, game.season].append(_Result(game.week, points, side))
    for played in out.values():
        played.sort(key=lambda r: r.week)
    return out


def _record(team: int, played: list[_Result], season: int | None, seasons: int) -> Record:
    return Record(
        team,
        sum(r.side > 0 for r in played),
        sum(r.side < 0 for r in played),
        sum(r.side == 0 for r in played),
        round(sum(r.points for r in played) / len(played), 2),
        seasons,
        season,
    )


def _strength(record: Record) -> tuple[float, float]:
    """Share of games won (a tie is half), then points a game."""
    games = record.wins + record.losses + record.ties
    return (record.wins + record.ties / 2) / games, record.points_per_game


def _totals(results: Results) -> tuple[Record, ...]:
    by_team: dict[int, list[_Result]] = defaultdict(list)
    seasons: dict[int, int] = defaultdict(int)
    for (team, _), played in results.items():
        by_team[team].extend(played)
        seasons[team] += 1
    records = [_record(t, played, None, seasons[t]) for t, played in by_team.items()]
    return tuple(sorted(records, key=lambda r: (*(-s for s in _strength(r)), r.team)))


def _season_records(results: Results) -> list[Record]:
    most = max((len(played) for played in results.values()), default=0)
    return [
        _record(team, played, season, 1)
        for (team, season), played in sorted(results.items())
        if len(played) >= most * SHARE_OF_SEASON
    ]


def _longest(results: Results, side: int) -> Run | None:
    """The longest run inside one season; of equal ones, the latest season's."""
    found: list[Run] = []
    for (team, season), played in results.items():
        run = 0
        for result in played:
            run = run + 1 if result.side == side else 0
            if run >= MIN_RUN:
                found.append(Run(team, season, run))
    return max(found, key=lambda r: (r.games, r.season, -r.team), default=None)


def history(games: Iterable[Game]) -> History:
    results = _results(games)
    seasons = [season for _, season in results]
    records = _season_records(results)
    return History(
        _totals(results),
        max(records, key=_strength, default=None),
        min(records, key=_strength, default=None),
        _longest(results, 1),
        _longest(results, -1),
        min(seasons, default=None),
        max(seasons, default=None),
    )
