"""What a season's games produced, in one league's scoring: each week's points per
player who played, every player's position, which NFL teams had a game each week, and
each player's preseason projection per game.

The weekly points are results: the replay scores lineups with them, and a strategy may
only read the weeks already played (see :mod:`ontheclock.waivers.knowledge`). Which
teams had a game in a week is the schedule, known before the season, so it may be read
for any week.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.backtest.scoring import points_by_player, week_points
from ontheclock.domain.enums import Position
from ontheclock.domain.models import ScoringSettings
from ontheclock.domain.nfl import normalize_position, normalize_team

GAMES_PER_SEASON = 17


@dataclass(frozen=True)
class SeasonStats:
    points: tuple[Mapping[str, float], ...]
    """Week ``w`` is ``points[w - 1]``: player id -> points, for those who played."""
    positions: Mapping[str, Position]
    teams_playing: tuple[frozenset[str], ...]
    """Week ``w`` is ``teams_playing[w - 1]``: NFL teams with a game that week."""
    teams_seen: Mapping[str, tuple[tuple[int, str], ...]]
    """Each player's NFL teams as seen: ``(week, team)``, week 0 for the preseason
    projections, in order. Defences are their own team."""
    preseason: Mapping[str, float]
    """Preseason projected points per game."""
    snap_shares: tuple[Mapping[str, float], ...] = ()
    """Week ``w`` is ``snap_shares[w - 1]``: player id -> his share of his team's
    offensive snaps, for those with a snap count (a result, like the points)."""
    points_per_reception: float = 0.0
    """The league's points per reception (scales the snap-share signal)."""
    active: tuple[frozenset[str], ...] = ()
    """Week ``w`` is ``active[w - 1]``: players on that week's gameday active list
    (``gms_active`` over 0), as the inactive lists published before kickoff show it."""

    @property
    def weeks(self) -> int:
        return len(self.points)

    def week_points(self, week: int) -> Mapping[str, float]:
        return self.points[week - 1] if 1 <= week <= self.weeks else {}

    def is_active(self, player_id: str, week: int) -> bool:
        """Whether the player was active for his game in ``week``: on the gameday
        active list or (where the list is missing) seen playing. Not whether he got
        snaps: an active player who never saw the field still counts."""
        if not 1 <= week <= self.weeks:
            return False
        if week <= len(self.active) and player_id in self.active[week - 1]:
            return True
        return player_id in self.points[week - 1]

    def snap_share(self, player_id: str, week: int) -> float | None:
        if not 1 <= week <= len(self.snap_shares):
            return None
        return self.snap_shares[week - 1].get(player_id)

    def team_before(self, player_id: str, week: int) -> str | None:
        """The player's team as last seen before ``week`` (a trade shows only once he
        has played for his new team)."""
        team = None
        for seen, name in self.teams_seen.get(player_id, ()):
            if seen >= week:
                break
            team = name
        return team

    def has_game(self, player_id: str, week: int) -> bool:
        """Whether the player's team, as known before ``week``, plays that week
        (schedule, not news). A player with no known team has no game."""
        team = self.team_before(player_id, week)
        if team is None or not 1 <= week <= self.weeks:
            return False
        return team in self.teams_playing[week - 1]

    @classmethod
    def build(
        cls,
        weekly: Sequence[Sequence[SleeperStatRow]],
        preseason: Sequence[SleeperStatRow],
        scoring: ScoringSettings,
    ) -> SeasonStats:
        """``weekly``: week 1's stats rows first. ``preseason``: a season projections
        payload taken before week 1."""
        positions: dict[str, Position] = {}
        seen: dict[str, list[tuple[int, str]]] = {}
        _note_players(preseason, 0, positions, seen)
        points: list[dict[str, float]] = []
        snaps: list[dict[str, float]] = []
        active: list[frozenset[str]] = []
        playing: list[frozenset[str]] = []
        for number, rows in enumerate(weekly, start=1):
            _note_players(rows, number, positions, seen)
            week = week_points(rows, ppr=0.0, scoring=scoring)
            points.append(week)
            snaps.append(_snap_shares(rows))
            active.append(
                frozenset(r.player_id for r in rows if r.stats.get("gms_active", 0.0) > 0)
            )
            teams = {t for r in rows if r.player_id in week and (t := _team(r)) is not None}
            playing.append(frozenset(teams))
        season = points_by_player(preseason, ppr=0.0, scoring=scoring) if preseason else {}
        per_game = {p: pts / GAMES_PER_SEASON for p, pts in season.items()}
        teams_seen = {p: tuple(history) for p, history in seen.items()}
        return cls(
            tuple(points),
            positions,
            tuple(playing),
            teams_seen,
            per_game,
            tuple(snaps),
            scoring.points_per_reception,
            tuple(active),
        )


def _snap_shares(rows: Sequence[SleeperStatRow]) -> dict[str, float]:
    shares: dict[str, float] = {}
    for row in rows:
        team = row.stats.get("tm_off_snp", 0.0)
        mine = row.stats.get("off_snp")
        if mine is not None and team > 0:
            shares[row.player_id] = min(1.0, max(0.0, mine / team))
    return shares


def _team(row: SleeperStatRow) -> str | None:
    if row.player is not None and row.player.position == "DEF":
        return normalize_team(row.player_id)
    return normalize_team(row.player.team if row.player is not None else None)


def _note_players(
    rows: Sequence[SleeperStatRow],
    week: int,
    positions: dict[str, Position],
    seen: dict[str, list[tuple[int, str]]],
) -> None:
    for row in rows:
        if row.player is None:
            continue
        position = normalize_position(row.player.position)
        if position is not None:
            positions.setdefault(row.player_id, position)
        team = _team(row)
        history = seen.setdefault(row.player_id, [])
        if team is not None and (not history or history[-1][1] != team):
            history.append((week, team))
