"""``ontheclock backtest lineups``: would the best lineup by Sleeper's number for the
week have beaten the lineup each real manager set?

Every team of every chosen league, every regular-season week: the best lineup its roster
could field by the week's projection (:mod:`ontheclock.waivers.week_projections`)
against its real starters, both scored with the platform's own points. Nothing is
chosen or fitted.

An **active manager** here made at least 10 adds and started at most 3 players who were
not projected to play (an empty slot, a bye, an inactive). The waiver replay counts only
empty slots (:func:`~ontheclock.waivers.replay.is_active_manager`), which keeps teams
that stopped swapping out byes; the report gives that reading too.

Leagues that start defensive players are left out: there are no projections for them, so
the app's lineup would leave those slots empty against the manager's real points.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import LeagueKindCode, LeagueSeason
from ontheclock.sealed import in_tune_part, is_sealed
from ontheclock.waivers.replay import (
    ACTIVE_ADDS,
    ACTIVE_EMPTY,
    EMPTY_SLOT,
    ReplayError,
    ReplayLeague,
    adds_made,
    best_lineup,
    is_active_manager,
)
from ontheclock.waivers.rules import IDP_SLOTS
from ontheclock.waivers.stats import SeasonStats

DRAWS = 2000


@dataclass(frozen=True)
class TeamLineups:
    """One team's season: what its lineups scored against the manager's own."""

    league: str
    active: bool
    """Kept playing: see the module's rule."""
    filled: bool
    """Active by the waiver replay's rule (empty slots only)."""
    weeks: int
    gained: float
    """App's lineup less the manager's, points over all the weeks."""
    swaps: Mapping[str, float]
    """Player id -> +points for each week only the app started him, -points for each
    week only the manager did."""
    starts: Mapping[str, int]
    """Player id -> the same, counted in starts."""


@dataclass(frozen=True)
class Difference:
    teams: int
    leagues: int
    weeks: int
    mean: float
    """Points a week, the app's lineup less the manager's."""
    low: float
    high: float


@dataclass
class LineupReport:
    part: str | None
    teams: list[TeamLineups] = field(default_factory=list)
    skipped: Counter[str] = field(default_factory=Counter)
    positions: dict[str, Position] = field(default_factory=dict)
    levels: Mapping[Position, float] = field(default_factory=dict)
    """Mean points of a real manager's starter at each position."""

    def difference(self, among: str = "all", *, seed: int = 0) -> Difference | None:
        """The mean and its 95% interval with leagues and players both resampled. A
        swapped player counts as what he scored above an average starter at his position
        (only that part is resampled with him), so that the interval measures who the
        players were, not how many points any starter scores. ``among``: ``all`` teams,
        ``active`` managers, or ``filled`` (the waiver replay's active managers)."""
        keep: Mapping[str, Callable[[TeamLineups], bool]] = {
            "all": lambda t: True,
            "active": lambda t: t.active,
            "filled": lambda t: t.filled,
        }
        teams = [t for t in self.teams if keep[among](t)]
        if not teams:
            return None
        leagues: dict[str, int] = {}
        players: dict[str, int] = {}
        cells: dict[tuple[int, int], float] = {}
        base: dict[int, float] = {}
        weeks: Counter[int] = Counter()
        for team in teams:
            league = leagues.setdefault(team.league, len(leagues))
            weeks[league] += team.weeks
            for player, points in team.swaps.items():
                position = self.positions.get(player)
                level = 0.0 if position is None else self.levels.get(position, 0.0)
                average = team.starts.get(player, 0) * level
                cell = (league, players.setdefault(player, len(players)))
                cells[cell] = cells.get(cell, 0.0) + points - average
                base[league] = base.get(league, 0.0) + average
        where = np.array(list(cells), dtype=np.intp).reshape(-1, 2)
        above = np.array(list(cells.values()), dtype=float)
        level_part = np.array([base.get(i, 0.0) for i in range(len(leagues))], dtype=float)
        count = np.array([weeks[i] for i in range(len(leagues))], dtype=float)
        rng = np.random.default_rng(seed)
        boot = np.empty(DRAWS)
        for draw in range(DRAWS):
            by_league = rng.poisson(1.0, len(leagues))
            by_player = rng.poisson(1.0, len(players))
            total = (by_league[where[:, 0]] * by_player[where[:, 1]] * above).sum()
            boot[draw] = (total + by_league @ level_part) / max(by_league @ count, 1.0)
        low, high = np.percentile(boot, [2.5, 97.5])
        total_weeks = int(count.sum())
        mean = sum(t.gained for t in teams) / total_weeks
        return Difference(len(teams), len(leagues), total_weeks, mean, float(low), float(high))

    def summary(self) -> str:
        lines = [
            f"{len({t.league for t in self.teams})} leagues ({self.part or 'all'} part). "
            "Skipped: " + (", ".join(f"{k} {v}" for k, v in self.skipped.most_common()) or "none"),
            "Best lineup by the week's projection less the manager's own, points a week "
            "(95%, leagues and players resampled):",
        ]
        for name, among in (
            ("all teams", "all"),
            ("active managers", "active"),
            ("active, counting empty slots only", "filled"),
        ):
            if (found := self.difference(among)) is None:
                lines.append(f"  {name}: none")
                continue
            lines.append(
                f"  {name}: {found.mean:+.2f} [{found.low:+.2f}, {found.high:+.2f}] "
                f"({found.teams} teams, {found.leagues} leagues, {found.weeks} team-weeks)"
            )
        lines.append("Late role news can still be in Sleeper's number.")
        return "\n".join(lines)


def run_lineup_check(
    seasons: Iterable[LeagueSeason],
    numbers_for: Callable[[LeagueSeason], SeasonStats],
    *,
    part: str | None = None,
    max_leagues: int | None = None,
) -> LineupReport:
    """``numbers_for``: the weekly projections in a league's scoring, as a
    :class:`SeasonStats` whose points are the projected ones."""
    report = LineupReport(part)
    points: dict[Position, list[float]] = {}
    leagues = 0
    for season in seasons:
        if max_leagues is not None and leagues >= max_leagues:
            break
        if reason := _left_out(season, part):
            report.skipped[reason] += 1
            continue
        try:
            numbers = numbers_for(season)
            league = ReplayLeague.build(season, numbers)
        except (ReplayError, ValueError):
            report.skipped["can't be replayed"] += 1
            continue
        found = _league(league, points)
        if not found:
            report.skipped["no team-weeks"] += 1
            continue
        report.positions.update(numbers.positions)
        report.teams.extend(found)
        leagues += 1
    report.levels = {position: _mean(values) for position, values in points.items()}
    return report


def _mean(values: Sequence[float]) -> float:
    return values[0] / values[1]


def _league(league: ReplayLeague, points: dict[Position, list[float]]) -> list[TeamLineups]:
    """Each team's season; adds its real starters' points to ``points`` as
    ``[total, starts]`` per position."""
    out: list[TeamLineups] = []
    positions = league.stats.positions
    for roster in league.season.rosters:
        if not roster.owner_hash or roster.roster_id not in league.initial:
            continue
        swaps: dict[str, float] = {}
        starts: Counter[str] = Counter()
        weeks, gained, idle = 0, 0.0, 0
        for week in league.weeks:
            team = league.team_week(roster.roster_id, week)
            if team is None or not team.players or len(team.starters) != len(league.seats):
                continue
            projected = league.stats.week_points(week)
            app = set(best_lineup(league.seats, team.players, positions, projected))
            real = {p for p in team.starters if p != EMPTY_SLOT}
            idle += sum(projected.get(p, 0.0) <= 0 for p in team.starters)
            scored = team.player_points
            weeks += 1
            gained += sum(scored.get(p, 0.0) for p in sorted(app))
            gained -= sum(scored.get(p, 0.0) for p in sorted(real))
            # Sorted: the order decides which random weight each player gets in the range.
            for player in sorted(app ^ real):
                sign = 1 if player in app else -1
                swaps[player] = swaps.get(player, 0.0) + sign * scored.get(player, 0.0)
                starts[player] += sign
            for player in sorted(real):
                if (position := positions.get(player)) is not None:
                    found = points.setdefault(position, [0.0, 0.0])
                    found[0] += scored.get(player, 0.0)
                    found[1] += 1
        if weeks:
            active = adds_made(league, roster.roster_id) >= ACTIVE_ADDS and idle <= ACTIVE_EMPTY
            out.append(
                TeamLineups(
                    league.season.league_hash,
                    active,
                    is_active_manager(league, roster.roster_id),
                    weeks,
                    gained,
                    dict(sorted(swaps.items())),
                    dict(sorted(starts.items())),
                )
            )
    return out


def _left_out(season: LeagueSeason, part: str | None) -> str | None:
    key = _ByLeague(season.league_hash)
    if is_sealed(key):
        return "sealed"
    if part is not None and in_tune_part(key) != (part == "tune"):
        return "other part"
    if season.best_ball:
        return "best ball"
    if season.kind is not LeagueKindCode.REDRAFT:
        return "not redraft"
    if any(slot.value in season.roster_positions for slot in IDP_SLOTS):
        return "starts defenders"  # no projections: the app would leave those slots empty
    return None


@dataclass(frozen=True)
class _ByLeague:
    """Adapts a season to the sealed split's interface (keyed by the league's hash)."""

    draft_hash: str
