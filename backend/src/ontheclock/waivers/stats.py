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
from functools import cached_property

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.adapters.sleeper.projections import position_of as row_position
from ontheclock.backtest.scoring import points_by_player, week_points
from ontheclock.domain.enums import Position
from ontheclock.domain.models import ScoringSettings
from ontheclock.domain.nfl import normalize_position, normalize_team
from ontheclock.waivers.form import opportunity_points

GAMES_PER_SEASON = 17
LEVEL_PLAYERS = 24
"""How many of a position's best preseason projections make up its level."""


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
    opportunity: tuple[Mapping[str, float], ...] = ()
    """Week ``w`` is ``opportunity[w - 1]``: player id -> what his usage that week
    (targets, carries, passes) is worth on average in the league's scoring
    (:func:`~ontheclock.waivers.form.opportunity_points`), for those who played at a
    position with a fit (a result, like the points)."""
    active: tuple[frozenset[str], ...] = ()
    """Week ``w`` is ``active[w - 1]``: players on that week's gameday active list
    (``gms_active`` over 0), as the inactive lists published before kickoff show it."""

    @property
    def weeks(self) -> int:
        return len(self.points)

    def position_level(self, position: Position) -> float | None:
        """Mean preseason points per game of the position's :data:`LEVEL_PLAYERS` best
        projections; ``None`` when nobody at the position has one."""
        return self._levels.get(position)

    @cached_property
    def _levels(self) -> Mapping[Position, float]:
        found: dict[Position, list[float]] = {}
        for player_id, per_game in self.preseason.items():
            if (position := self.positions.get(player_id)) is not None:
                found.setdefault(position, []).append(per_game)
        best = {p: sorted(v, reverse=True)[:LEVEL_PLAYERS] for p, v in found.items()}
        return {p: sum(v) / len(v) for p, v in best.items()}

    def week_points(self, week: int) -> Mapping[str, float]:
        return self.points[week - 1] if 1 <= week <= self.weeks else {}

    def shown_points(self, week: int) -> Mapping[str, float]:
        """:meth:`week_points` as a page shows them. The same here; see
        :class:`~ontheclock.waivers.shown.ShownStats`."""
        return self.week_points(week)

    def is_active(self, player_id: str, week: int) -> bool:
        """Whether the player was on the gameday active list for ``week`` (not whether
        he got snaps: an active backup who never saw the field still counts)."""
        return 1 <= week <= len(self.active) and player_id in self.active[week - 1]

    @property
    def has_active_lists(self) -> bool:
        """Whether every week someone played has an active list (stats without
        ``gms_active`` have none, and the ``inactives`` news mode needs them). Defences
        are active by their points, not by a list, so they don't make a week listed."""
        return len(self.active) == self.weeks and all(
            self._listed(listed) or not played
            for listed, played in zip(self.active, self.points, strict=True)
        )

    def _listed(self, active: frozenset[str]) -> bool:
        return any(self.positions.get(pid) != Position.DEF for pid in active)

    def snap_share(self, player_id: str, week: int) -> float | None:
        if not 1 <= week <= len(self.snap_shares):
            return None
        return self.snap_shares[week - 1].get(player_id)

    def opportunity_points(self, player_id: str, week: int) -> float | None:
        if not 1 <= week <= len(self.opportunity):
            return None
        return self.opportunity[week - 1].get(player_id)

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
        opportunity: list[dict[str, float]] = []
        active: list[frozenset[str]] = []
        playing: list[frozenset[str]] = []
        scale = _scoring_scale(preseason, scoring)
        for number, rows in enumerate(weekly, start=1):
            _note_players(rows, number, positions, seen)
            week = week_points(rows, ppr=0.0, scoring=scoring)
            points.append(week)
            snaps.append(_snap_shares(rows))
            opportunity.append(_opportunity(rows, week, positions, scoring, scale))
            active.append(frozenset(r.player_id for r in rows if _on_active_list(r, week)))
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
            tuple(opportunity),
            tuple(active),
        )


def _plain(scoring: ScoringSettings) -> ScoringSettings:
    """Standard scoring with the league's points per reception and TE bonus: what
    :func:`~ontheclock.waivers.form.opportunity_points` is fitted in."""
    return ScoringSettings(
        points_per_reception=scoring.points_per_reception,
        te_reception_bonus=scoring.te_reception_bonus,
    )


def _scoring_scale(
    preseason: Sequence[SleeperStatRow], scoring: ScoringSettings
) -> dict[Position, float]:
    """Per position, the league's scoring over :func:`_plain` scoring, on the preseason
    projections (known before the season): 1 for a league that scores like the plain
    table, more where it pays more (say six points a passing touchdown)."""
    if not scoring.raw or not preseason:
        return {}
    league = points_by_player(preseason, ppr=0.0, scoring=scoring)
    plain = points_by_player(preseason, ppr=0.0, scoring=_plain(scoring))
    totals: dict[Position, list[float]] = {}
    for row in preseason:
        # The listed position on purpose: moving fullbacks in among the running backs
        # would shift every running back's scale.
        position = normalize_position(row.player.position) if row.player is not None else None
        mine, base = league.get(row.player_id), plain.get(row.player_id)
        if position is None or mine is None or base is None or base <= 0:
            continue
        pair = totals.setdefault(position, [0.0, 0.0])
        pair[0] += mine
        pair[1] += base
    return {pos: mine / base for pos, (mine, base) in totals.items() if base > 0 and mine > 0}


def _opportunity(
    rows: Sequence[SleeperStatRow],
    played: Mapping[str, float],
    positions: Mapping[str, Position],
    scoring: ScoringSettings,
    scale: Mapping[Position, float],
) -> dict[str, float]:
    out: dict[str, float] = {}
    for row in rows:
        if row.player_id not in played or row.player_id in out:
            continue
        position = positions.get(row.player_id)
        value = opportunity_points(
            row.stats, position, scoring.points_per_reception, scoring.te_reception_bonus
        )
        if value is not None and position is not None:
            out[row.player_id] = value * scale.get(position, 1.0)
    return out


def _on_active_list(row: SleeperStatRow, week: Mapping[str, float]) -> bool:
    """Whether the row's player was on that week's gameday active list. Team defences
    carry no ``gms_active`` stat (they have no inactive list: the unit plays whenever its
    team has a game), so a defence that has points that week counts as active."""
    if row.stats.get("gms_active", 0.0) > 0:
        return True
    return row.player is not None and row.player.position == "DEF" and row.player_id in week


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
    # The row's own team is the game's; the player block's is today's, which would give
    # every team a game in every past week (no byes).
    current = row.player.team if row.player is not None else None
    return normalize_team(row.team or current)


def _note_players(
    rows: Sequence[SleeperStatRow],
    week: int,
    positions: dict[str, Position],
    seen: dict[str, list[tuple[int, str]]],
) -> None:
    for row in rows:
        if row.player is None:
            continue
        position = row_position(row)
        if position is not None:
            positions.setdefault(row.player_id, position)
        team = _team(row)
        history = seen.setdefault(row.player_id, [])
        if team is not None and (not history or history[-1][1] != team):
            history.append((week, team))
