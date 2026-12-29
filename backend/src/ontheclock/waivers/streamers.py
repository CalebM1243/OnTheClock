"""Every club's defense or kicker for this week and the three after it (issue #2204).

A pure function of what was read: this week's betting lines, each week's games and
Sleeper's projections for those weeks. A defense this week is priced from the line
(:func:`~ontheclock.waivers.matchup.defense_points`), as Waivers prices the one it names,
so the two agree; every other number is Sleeper's projection for that week in the scoring
given. No advice number changes.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from ontheclock.adapters.sleeper.projections import SleeperStatRow, league_table
from ontheclock.backtest.scoring import league_scoring, week_points
from ontheclock.domain.models import ScoringSettings
from ontheclock.domain.nfl import NFL_TEAMS, team_code
from ontheclock.lineups.espn_count import POINTS_BANDS, YARDS_BANDS
from ontheclock.waivers.matchup import WeekLines

AHEAD = 3
"""Weeks shown after the one being played."""
LAST_WEEK = 18


@dataclass(frozen=True)
class Cell:
    week: int
    opponent: str | None
    """``None`` on a bye, or where the week's games aren't known."""
    home: bool
    bye: bool
    points: float | None


@dataclass(frozen=True)
class Row:
    team: str
    player_id: str | None
    """The defense, or the club's kicker; ``None``: no kicker is projected."""
    name: str
    opponent_total: float | None
    """What this week's betting line says the opponent will score."""
    started: bool
    cells: tuple[Cell, ...]


def weeks_shown(week: int) -> tuple[int, ...]:
    return tuple(range(week, min(week + AHEAD, LAST_WEEK) + 1))


def _person(row: SleeperStatRow) -> str:
    player = row.player
    if player is None:
        return ""
    return " ".join(part for part in (player.first_name, player.last_name) if part)


def _of_position(rows: Sequence[SleeperStatRow], position: str) -> dict[str, list[SleeperStatRow]]:
    """This position's rows by club."""
    found: dict[str, list[SleeperStatRow]] = {}
    for row in rows:
        player = row.player
        if player is None or player.position != position:
            continue
        team = team_code(player.team)
        if team is not None:
            found.setdefault(team, []).append(row)
    return found


def _band(
    bands: tuple[tuple[int, int | None, int | None], ...],
    total: float | None,
    pays: Mapping[int, float],
) -> float:
    """What a projected total of points or yards allowed is paid. Projections come as
    averages (20.4 points) and ESPN pays by steps, so the nearest whole number is read."""
    if total is None:
        return 0.0
    amount = int(total + 0.5)
    for rule, low, high in bands:
        if (low is None or amount >= low) and (high is None or amount <= high):
            return pays.get(rule, 0.0)
    return 0.0


def _week(
    rows: Sequence[SleeperStatRow], scoring: ScoringSettings, bands: Mapping[int, float] | None
) -> dict[str, float]:
    """One week's points by player. ``bands``: what an ESPN league pays for each of its
    bands of points and yards allowed, by ESPN's rule number. They are cut elsewhere than
    Sleeper's, so they are paid from the totals and Sleeper's band stats are not."""
    if bands is None:
        return week_points(rows, ppr=0.0, scoring=scoring)
    table = {
        key: pays
        for key, pays in league_table(scoring).items()
        if not key.startswith(("pts_allow_", "yds_allow_"))
    }
    points = week_points(rows, ppr=0.0, scoring=league_scoring(0.0, table=table))
    for row in rows:
        if row.player_id in points and row.player is not None and row.player.position == "DEF":
            points[row.player_id] += _band(POINTS_BANDS, row.stats.get("pts_allow"), bands)
            points[row.player_id] += _band(YARDS_BANDS, row.stats.get("yds_allow"), bands)
    return points


def streamers(
    position: str,
    week: int,
    lines: WeekLines | None,
    games: Mapping[int, Sequence[tuple[str, str, datetime]]],
    projections: Mapping[int, Sequence[SleeperStatRow]],
    scoring: ScoringSettings,
    now: datetime,
    bands: Mapping[int, float] | None = None,
) -> list[Row]:
    """One row per club, the best this week first (a bye or no number last). ``games``:
    each week's ``(away, home, kickoff)``; ``projections``: each week's rows. ``bands``: an ESPN
    league's own (:func:`_week`)."""
    weeks = weeks_shown(week)
    points = {w: _week(projections.get(w, ()), scoring, bands) for w in weeks}
    held = [_of_position(projections.get(w, ()), position) for w in weeks]
    out: list[Row] = []
    for team in sorted(NFL_TEAMS):
        # The club's kicker is the one projected highest this week; on a bye there is no
        # row this week, so the first later week that lists the club names him.
        shown, rows = next(
            ((w, found[team]) for w, found in zip(weeks, held, strict=True) if team in found),
            (week, []),
        )
        best = max(
            rows,
            key=lambda r: (points[shown].get(r.player_id, 0.0), r.player_id),
            default=None,
        )
        player_id = team if position == "DEF" else (None if best is None else best.player_id)
        cells = tuple(
            _cell(position, team, player_id, w, w == week, lines, games, points) for w in weeks
        )
        line = None if lines is None else lines.games.get(team)
        total = None
        if line is not None and line.spread is not None and line.total is not None:
            total = line.total / 2 - line.spread / 2
        name = "" if best is None else _person(best)
        started = lines is not None and lines.started(team, now)
        out.append(Row(team, player_id, name or team, total, started, cells))
    out.sort(key=lambda r: _rank(r))
    return out


def _rank(row: Row) -> tuple[bool, float, str]:
    """As :func:`~ontheclock.waivers.matchup.picks` orders free defenses."""
    now = row.cells[0]
    value = None if now.bye else now.points
    return value is None, -(value or 0.0), row.player_id or row.team


def _cell(
    position: str,
    team: str,
    player_id: str | None,
    week: int,
    current: bool,
    lines: WeekLines | None,
    games: Mapping[int, Sequence[tuple[str, str, datetime]]],
    points: Mapping[int, Mapping[str, float]],
) -> Cell:
    played = games.get(week, ())
    opponent, home = None, False
    for away, host, _ in played:
        if team == host:
            opponent, home = away, True
        elif team == away:
            opponent = host
    if played and opponent is None:
        return Cell(week, None, False, True, None)
    if position == "DEF" and current:
        # A game with no line has no number: never a guess.
        value = None if lines is None else lines.points(team)
    else:
        value = None if player_id is None else points[week].get(player_id)
    return Cell(week, opponent, home, False, value)
