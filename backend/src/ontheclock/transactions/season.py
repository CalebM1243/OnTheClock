"""Build a grading input from a platform-free :class:`LeagueSeason`.

Replacement level is estimated from what the league itself shows: for each week and
position, the lower quartile of the points of rostered players who played and sat on a
bench. A true waiver pickup scores about that (the free agents are not listed in a
league's matchups), and it is a stable measure rather than the hindsight best pickup.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import replace

from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import (
    MAX_WEEK,
    LeagueKindCode,
    LeagueSeason,
    Transaction,
    TransactionStatus,
    TransactionType,
)
from ontheclock.story.facts import Knockout
from ontheclock.transactions.grade import Move, MoveKind, SeasonData, Side
from ontheclock.transactions.whatif import Game, Schedule, schedule_of_weeks
from ontheclock.waivers.replay import EMPTY_SLOT, lineup_seats

MIN_BENCH_SAMPLES = 4

_KINDS = {
    TransactionType.TRADE: MoveKind.TRADE,
    TransactionType.WAIVER: MoveKind.WAIVER,
    TransactionType.FREE_AGENT: MoveKind.FREE_AGENT,
}


def season_input(
    season: LeagueSeason, positions: Mapping[str, Position]
) -> tuple[SeasonData, list[Move]]:
    rosters: dict[int, dict[int, frozenset[str]]] = {}
    points: dict[int, dict[str, float]] = {}
    replacement: dict[int, dict[Position, float]] = {}
    starters: dict[int, dict[int, frozenset[str]]] = {}
    # A league that began late still lists the weeks before, at times with scores; the
    # platform counts none of them, so no page may.
    first = int(season.settings.get("start_week", 1))
    for week in season.weeks:
        if week.week < first:
            continue
        played = [t for t in week.teams if any(p != EMPTY_SLOT for p in t.starters)]
        if not played:
            continue
        rosters[week.week] = {t.roster_id: frozenset(t.players) for t in played}
        points[week.week] = {p: v for t in played for p, v in t.player_points.items()}
        # A starter not on the team (Sleeper has listed one) scored nothing for it, while
        # the week's points may hold what he scored for the team that had him.
        starters[week.week] = {
            t.roster_id: frozenset(t.starters) & frozenset(t.players) - {EMPTY_SLOT} for t in played
        }
        replacement[week.week] = replacement_level(
            ((set(t.starters), t.player_points) for t in played), positions
        )
    data = SeasonData(
        lineup_seats(season.roster_positions),
        positions,
        rosters,
        points,
        replacement,
        starters,
        first,
    )
    moves = [m for week in season.weeks for t in week.transactions if (m := _move(t)) is not None]
    return data, moves


def replacement_level(
    teams: Iterable[tuple[Set[str], Mapping[str, float]]], positions: Mapping[str, Position]
) -> dict[Position, float]:
    """One week's replacement level per position. ``teams``: each team's starters and
    every rostered player's points."""
    bench: dict[Position, list[float]] = defaultdict(list)
    for started, scored in teams:
        for player, value in scored.items():
            position = positions.get(player)
            if position is not None and player not in started and value != 0:
                bench[position].append(value)
    out: dict[Position, float] = {}
    for position, values in bench.items():
        if len(values) >= MIN_BENCH_SAMPLES:
            out[position] = max(0.0, statistics.quantiles(values, n=4, method="inclusive")[0])
    return out


def _move(t: Transaction) -> Move | None:
    kind = _KINDS.get(t.type)
    if kind is None or t.status is not TransactionStatus.COMPLETE:
        return None
    teams = sorted({*t.adds.values(), *t.drops.values()})
    if not teams or not (t.adds or t.drops):
        return None
    sides = tuple(
        Side(
            team,
            frozenset(p for p, to in t.adds.items() if to == team),
            frozenset(p for p, frm in t.drops.items() if frm == team),
        )
        for team in teams
    )
    if kind is MoveKind.TRADE and len(sides) != 2:
        return None
    if kind is not MoveKind.TRADE and len(sides) != 1:
        return None
    return Move(kind, t.week, sides, t.traded_draft_picks)


def sleeper_knockout(season: LeagueSeason) -> Knockout:
    """The week recap's view of the league's format (Sleeper always says its type)."""
    return Knockout(
        season.kind is LeagueKindCode.GUILLOTINE,
        {r.roster_id: r.eliminated_week for r in season.rosters if r.eliminated_week},
        frozenset(r.roster_id for r in season.rosters),
    )


def sleeper_pairings(season: LeagueSeason) -> dict[int, list[tuple[int, int]]]:
    """Each read week's pairings (teams sharing a matchup id)."""
    return {w.week: _pairs((t.matchup_id, t.roster_id) for t in w.teams) for w in season.weeks}


def pairings_as_read(rows: Iterable[object]) -> list[tuple[int, int]]:
    """The pairings in a week's ``matchups`` as Sleeper sends them, for a week that is
    still to come."""
    found = [(r.get("matchup_id"), r.get("roster_id")) for r in rows if isinstance(r, Mapping)]
    return _pairs((m, t) for m, t in found if isinstance(m, int) and isinstance(t, int))


def _pairs(sides: Iterable[tuple[int | None, int]]) -> list[tuple[int, int]]:
    by_id: dict[int, list[int]] = defaultdict(list)
    for matchup, team in sides:
        if matchup is not None:
            by_id[matchup].append(team)
    return [(ids[0], ids[1]) for ids in map(sorted, by_id.values()) if len(ids) == 2]


def sleeper_schedule(season: LeagueSeason) -> Schedule:
    """The games of a Sleeper season (teams sharing a matchup id), split into regular
    season and playoffs by the league's ``playoff_week_start``. 0 is a league without
    playoffs: every week counts, as in Sleeper's own records."""
    start = season.settings.get("playoff_week_start")
    teams = season.settings.get("playoff_teams")
    median = season.settings.get("league_average_match") == 1
    # The platform's records begin at start_week, whatever was scored before it.
    first = season.settings.get("start_week", 1)
    regular = int(start) - 1 if start is not None and start > 1 else None
    if start == 0:
        regular = MAX_WEEK
    weeks = {
        w.week: [(t.roster_id, t.matchup_id, t.points) for t in w.teams]
        for w in season.weeks
        if w.week >= first
    }
    schedule = schedule_of_weeks(
        weeks,
        regular_weeks=regular,
        playoff_teams=int(teams) if teams is not None and teams > 0 else None,
        median_game=median,
    )
    return _with_empty_games(schedule, weeks)


def _with_empty_games(
    schedule: Schedule, weeks: Mapping[int, Sequence[tuple[int, int | None, float | None]]]
) -> Schedule:
    """``schedule`` with the games that ended 0-0 because nobody was on either team: Sleeper's
    standings count them as ties, and a 0 against the weekly median like any other score.
    :func:`schedule_of_weeks` takes both for a week still to play; the weeks here are over,
    unless nobody in the league has scored."""
    games = list(schedule.games)
    medians = dict(schedule.median_scores)
    league = {team for rows in weeks.values() for team, _, _ in rows}
    for week, rows in weeks.items():
        scores = {team: points for team, _, points in rows if points is not None}
        if not any(scores.values()):
            continue
        for a, b in _pairs((matchup, team) for team, matchup, _ in rows):
            if scores.get(a) == 0 and scores.get(b) == 0:
                games.append(Game(week, a, b, 0.0, 0.0))
        if schedule.median_game and scores.keys() == league:
            medians[week] = scores
    games.sort(key=lambda g: g.week)
    return replace(schedule, games=tuple(games), median_scores=medians)
