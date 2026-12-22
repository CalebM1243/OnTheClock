"""How a drafted team really did: its best starting lineup on actual points.

With weekly stats (the fair way), a team scores, every week, the points of the best
lineup its roster could field that week, summed over the weeks: "best ball". A
starter who is hurt or on his bye scores nothing that week and his backup starts, so
bench depth counts as it does in a real season. Lineups are found exactly (an
assignment of players to starting slots, flex slots included).

Best ball starts, with hindsight, whoever scored most that week, which flatters deep
benches (a third quarterback's one good week always counts). The hindsight-free mode
(``projected``) starts, each week, the lineup the preseason projections favour among
the team's players who played that week, and scores what those starters really did:
a manager who knows who is active but not how the week will go, with no waiver moves.

With only season totals, the best lineup is found once on the totals. That is cruder: it
can't see byes or which weeks a player missed, and it undervalues depth.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from copy import copy
from dataclasses import dataclass
from functools import cached_property
from typing import cast

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import linear_sum_assignment

from ontheclock.adapters.sleeper.projections import (
    SleeperStatRow,
    league_points,
    league_table,
    season_baselines,
)
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import ScoringSettings

_NOT_ALLOWED = -1e9


def league_scoring(
    ppr: float, te_premium: float = 0.0, table: Mapping[str, float] | None = None
) -> ScoringSettings:
    """A league's scoring: its own table of points per stat where the corpus kept one
    (``CorpusDraft.scoring_table``), else standard scoring with ``ppr`` per reception
    and ``te_premium`` more per TE reception (4 points a passing touchdown)."""
    return ScoringSettings(
        raw=dict(table or {}), points_per_reception=ppr, te_reception_bonus=te_premium
    )


def points_by_player(
    rows: Sequence[SleeperStatRow],
    *,
    ppr: float,
    te_premium: float = 0.0,
    scoring: ScoringSettings | None = None,
) -> dict[str, float]:
    """Season points per Sleeper player id from a stats (or projections) payload, in a
    league that pays ``ppr`` per reception and ``te_premium`` more per TE reception, or
    by ``scoring`` when given."""
    board = season_baselines(rows, scoring or league_scoring(ppr, te_premium))
    return {one.player_id.removeprefix("sleeper:"): one.points for one in board.baselines}


def week_points(
    rows: Sequence[SleeperStatRow],
    *,
    ppr: float,
    te_premium: float = 0.0,
    scoring: ScoringSettings | None = None,
) -> dict[str, float]:
    """One week's points per Sleeper player id (rows of a weekly stats payload), for
    every player who played (``gp`` over 0) or scored.

    Sleeper leaves ``pts_std`` out of a row whose standard total is 0, so a player who
    played and scored nothing counts as having played, with his 0 (plus whatever the
    league pays beyond standard scoring, such as receptions). ``scoring``, when given,
    replaces ``ppr`` and ``te_premium``."""
    table = league_table(scoring or league_scoring(ppr, te_premium))
    out: dict[str, float] = {}
    for row in rows:
        if row.player_id in out:
            continue
        if "pts_std" not in row.stats and row.stats.get("gp", 0.0) > 0:
            row = row.model_copy(update={"stats": {**row.stats, "pts_std": 0.0}})
        points = league_points(row, table)
        if points is not None:
            out[row.player_id] = points
    return out


def team_weeks(
    slots: Mapping[RosterSlot, int],
    roster: Sequence[str],
    positions: Mapping[str, Position | None],
    weeks: Sequence[Mapping[str, float]],
    projected: Mapping[str, float] | None = None,
    wire: WireWeeks | None = None,
    breakdown: dict[str, float] | None = None,
) -> list[float]:
    """The roster's points in each of ``weeks`` (each: points per player id who
    played that week; a player missing from a week did not play).

    Without ``projected``: each week's best lineup (best ball). With it (season
    projections per player id): each week the players who played are seated by their
    projections, and what those starters scored is counted. With ``wire`` too (see
    :class:`WireWeeks`), a starting slot no rostered player who played can fill goes
    to the best free agent by projection who played that week.

    ``breakdown``, if given, gains the points scored per starting slot (``"RB"``,
    ``"FLEX"``...), the weeks a slot was left empty (``"empty:RB"``) and the free
    agents started (``"wire:RB"``), summed over the weeks."""
    out: list[float] = []
    seats = _seats(slots)
    on_roster = set(roster)
    for w, week in enumerate(weeks):
        if projected is None:
            pool = [(positions.get(p), week.get(p, 0.0)) for p in roster]
            ids = list(roster)
            free = 0
        else:
            ids = [p for p in roster if p in week]
            pool = [(positions.get(p), 2 * _SEAT + max(projected.get(p, 0.0), 0.0)) for p in ids]
            free = len(ids)
            if wire is not None:
                for p in wire.candidates(w, seats, on_roster):
                    ids.append(p)
                    pool.append((positions.get(p), _SEAT + max(projected.get(p, 0.0), 0.0)))
        seated = _assign(seats, pool)
        total = 0.0
        for i, slot in seated:
            points = week.get(ids[i], 0.0) if projected is not None else max(pool[i][1], 0.0)
            total += points
            if breakdown is not None:
                breakdown[slot.value] = breakdown.get(slot.value, 0.0) + points
                if projected is not None and i >= free:
                    key = f"wire:{slot.value}"
                    breakdown[key] = breakdown.get(key, 0.0) + 1
        out.append(total)
        if breakdown is not None:
            filled = Counter(slot for _, slot in seated)
            for slot in set(seats):
                empty = seats.count(slot) - filled[slot]
                if empty:
                    breakdown[f"empty:{slot.value}"] = (
                        breakdown.get(f"empty:{slot.value}", 0.0) + empty
                    )
    return out


def team_points(
    slots: Mapping[RosterSlot, int],
    roster: Sequence[str],
    positions: Mapping[str, Position | None],
    weeks: Sequence[Mapping[str, float]],
    projected: Mapping[str, float] | None = None,
    wire: WireWeeks | None = None,
    breakdown: dict[str, float] | None = None,
) -> float:
    """The roster's points summed over ``weeks``: see :func:`team_weeks`."""
    return sum(team_weeks(slots, roster, positions, weeks, projected, wire, breakdown))


@dataclass(frozen=True)
class WireWeeks:
    """Free agents for the hindsight-free lineups: per week, per position, the players
    who played that week, best preseason projection first, and the players a league's
    teams hold (``taken``), who are never free.

    A stand-in for the waiver wire: a team whose rostered players can't fill a
    starting slot (byes, injuries, no player of that position) starts the best free
    agent by projection, as a manager streaming a kicker or a defence would. Every
    team may pick up the same player (there is no waiver order), and a free agent is
    used only for an empty slot, never in place of a rostered player who played."""

    by_week: tuple[Mapping[Position, Iterable[str]], ...]
    taken: frozenset[str] = frozenset()

    @classmethod
    def build(
        cls,
        weeks: Sequence[Mapping[str, float]],
        positions: Mapping[str, Position | None],
        projected: Mapping[str, float],
        taken: frozenset[str] = frozenset(),
    ) -> WireWeeks:
        by_week: list[dict[Position, list[str]]] = []
        for week in weeks:
            lists: dict[Position, list[str]] = {}
            for p in week:
                position = positions.get(p)
                if position is not None and p in projected:
                    lists.setdefault(position, []).append(p)
            for ids in lists.values():
                ids.sort(key=lambda p: (-projected[p], p))
            by_week.append(lists)
        return cls(tuple(by_week), taken)

    def with_taken(self, taken: frozenset[str]) -> WireWeeks:
        return WireWeeks(self.by_week, taken)

    def candidates(self, week: int, seats: Sequence[RosterSlot], roster: set[str]) -> list[str]:
        """For each position, as many of the best free agents as there are starting
        slots it can fill (enough for any slot left empty)."""
        out: list[str] = []
        for position, ids in self.by_week[week].items():
            room = sum(1 for slot in seats if position in slot.eligible)
            for p in ids:
                if room == 0:
                    break
                if p not in self.taken and p not in roster:
                    out.append(p)
                    room -= 1
        return out


_SEAT = 1e4
"""Added to every eligible player's projection so that an open slot is always filled
(a manager starts somebody), whatever his projection. Rostered players get it twice,
so a free agent only ever fills a slot none of them can."""


def _seats(slots: Mapping[RosterSlot, int]) -> list[RosterSlot]:
    return [slot for slot, n in sorted(slots.items()) if slot.is_starter for _ in range(n)]


def _assign(
    seats: Sequence[RosterSlot], players: Sequence[tuple[Position | None, float]]
) -> list[tuple[int, RosterSlot]]:
    """The players (indices) the best lineup by points starts, with their slots.
    Nobody with negative points starts; a player of unknown position can't."""
    if not seats or not players:
        return []
    worth = np.full((len(players), len(seats)), _NOT_ALLOWED)
    for i, (position, points) in enumerate(players):
        if position is None:
            continue
        for j, slot in enumerate(seats):
            if position in slot.eligible:
                worth[i, j] = max(points, 0.0)
    rows, cols = linear_sum_assignment(worth, maximize=True)
    return [(int(i), seats[int(j)]) for i, j in zip(rows, cols, strict=True) if worth[i, j] > 0]


def chosen_lineup(
    slots: Mapping[RosterSlot, int],
    players: Sequence[tuple[Position | None, float]],
) -> list[int]:
    """The players (indices) the best lineup by ``points`` starts. Nobody with
    negative points starts; a player of unknown position can't."""
    return [i for i, _ in _assign(_seats(slots), players)]


def lineup_points(
    slots: Mapping[RosterSlot, int],
    players: Sequence[tuple[Position | None, float]],
) -> float:
    """Points of the best lineup ``players`` (position, season points) can field in
    ``slots``. A slot nobody can fill scores nothing, and nobody is made to start at a
    loss: a player with negative points sits."""
    return float(sum(max(players[i][1], 0.0) for i in chosen_lineup(slots, players)))


def ranks(scores: Mapping[int, float]) -> dict[int, float]:
    """1 for the highest score; tied teams share the average of their places."""
    ordered = sorted(scores.values(), reverse=True)
    out: dict[int, float] = {}
    for team, score in scores.items():
        first = ordered.index(score) + 1
        last = len(ordered) - ordered[::-1].index(score)
        out[team] = (first + last) / 2
    return out


# ---------------------------------------------------------------------------- season replay

REPLAY_PRIOR_GAMES: Mapping[Position, int] = {
    Position.QB: 10,
    Position.RB: 4,
    Position.WR: 6,
    Position.TE: 8,
}
"""How many games of results the preseason projection counts for, by position (others
:data:`REPLAY_OTHER_PRIOR_GAMES`). Fitted on 2020-2024."""
REPLAY_OTHER_PRIOR_GAMES = 8
REPLAY_GAMES_PER_SEASON = 17
"""A season projection over this is its points per game."""
REPLAY_PICKUP_WEIGHT = 0.45
"""The weight of the reading in which a free agent may replace a weaker starter: the
chance that this team, not a rival, picked him up."""


@dataclass(frozen=True)
class ReplaySeason:
    """A season as the replay score reads it (:class:`ReplayLeague`): every player who
    was projected or played, best projection first, with his weeks."""

    ids: tuple[str, ...]
    positions: tuple[Position, ...]
    per_game: NDArray[np.float64]
    """Preseason projected points per game (0 for a player nobody projected)."""
    points: NDArray[np.float64]
    """Weeks x players: what he scored (0 where he did not play)."""
    played: NDArray[np.bool_]

    @classmethod
    def build(
        cls,
        weeks: Sequence[Mapping[str, float]],
        positions: Mapping[str, Position | None],
        projected: Mapping[str, float],
    ) -> ReplaySeason:
        """``weeks`` as :func:`team_weeks` takes them; ``projected`` is season points.
        A player of unknown position is left out: he can't start."""
        known = {p for week in weeks for p in week} | projected.keys()
        ids = tuple(
            sorted(
                (p for p in known if positions.get(p) is not None),
                key=lambda p: (-projected.get(p, 0.0), p),
            )
        )
        return cls(
            ids,
            tuple(position for p in ids if (position := positions.get(p)) is not None),
            np.array([projected.get(p, 0.0) / REPLAY_GAMES_PER_SEASON for p in ids]),
            np.array([[week.get(p, 0.0) for p in ids] for week in weeks]),
            np.array([[p in week for p in ids] for week in weeks], dtype=bool),
        )

    @cached_property
    def index(self) -> dict[str, int]:
        return {p: i for i, p in enumerate(self.ids)}

    def columns(self, source: Mapping[str, str]) -> list[int]:
        """Whose column of results each player has in a world
        (:func:`ontheclock.backtest.luck.deal`): the player ``source`` names, else his
        own."""
        index = self.index
        return [index.get(source.get(p, p), i) for i, p in enumerate(self.ids)]

    @cached_property
    def prior(self) -> NDArray[np.float64]:
        """Games of results each player's preseason projection counts for."""
        return np.array(
            [REPLAY_PRIOR_GAMES.get(p, REPLAY_OTHER_PRIOR_GAMES) for p in self.positions],
            dtype=np.float64,
        )


def replay_estimates(
    season: ReplaySeason, points: NDArray[np.float64], played: NDArray[np.bool_]
) -> NDArray[np.float64]:
    """Weeks x players: the points expected of each before that week, the preseason
    projection moving toward the results of **earlier weeks only**:
    ``(k x projection per game + points so far) / (k + games so far)``."""
    first = np.zeros((1, len(season.ids)))
    games = np.vstack([first, np.cumsum(played, axis=0)[:-1]])
    scored = np.vstack([first, np.cumsum(points * played, axis=0)[:-1]])
    prior = season.prior
    estimates: NDArray[np.float64] = (prior * season.per_game + scored) / (prior + games)
    return estimates


def _rows(table: NDArray[np.float64]) -> list[Sequence[float]]:
    """A table's rows as memory views: read like lists of floats, without first making
    every float."""
    return [cast("Sequence[float]", row.data) for row in np.ascontiguousarray(table)]


class ReplayLeague:
    """One league's replay score: each week a roster starts the best lineup by the
    points expected then (:func:`replay_estimates`) among those who played, and
    is credited with what the starters really scored.

    Two readings are averaged. In one, a free agent fills only a slot nobody on the
    roster can; in the other (weight :data:`REPLAY_PICKUP_WEIGHT`) he also replaces a
    weaker starter. Free agents are never the players in ``taken`` (the draft's real
    picks) nor those on the roster scored."""

    def __init__(
        self, season: ReplaySeason, slots: Mapping[RosterSlot, int], taken: frozenset[str]
    ) -> None:
        self._season = season
        self._slots = slots
        seats = _seats(slots)
        groups = Counter(slot.eligible for slot in seats)
        self._groups = sorted(groups.items(), key=lambda g: (len(g[0]), sorted(g[0])))
        # Seating best first into the narrowest open slot is exact only when any two
        # slots' positions nest or do not overlap.
        self._greedy = all(a <= b or b <= a or not a & b for a in groups for b in groups)
        # For each position that can start: how many free agents of it could, and who
        # is free to be one. The same in every world.
        self._spare = sum(slots.values())  # enough to still have some after a roster's own
        self._rooms: list[tuple[int, NDArray[np.intp]]] = []
        for position in sorted(set(season.positions)):
            room = sum(1 for slot in seats if position in slot.eligible)
            free = np.array(
                [
                    i
                    for i, (p, his) in enumerate(zip(season.ids, season.positions, strict=True))
                    if his == position and p not in taken
                ],
                dtype=np.intp,
            )
            if room and len(free):
                self._rooms.append((room, free))
        self._read(season.points, season.played)

    def dealt(self, source: Mapping[str, str]) -> ReplayLeague:
        """This league in a world of the season: each player has the weeks of the player
        ``source`` names, and his own projection."""
        columns = self._season.columns(source)
        world = copy(self)
        world._read(self._season.points[:, columns], self._season.played[:, columns])
        return world

    def _read(self, points: NDArray[np.float64], played: NDArray[np.bool_]) -> None:
        """Take in one season of results."""
        value = replay_estimates(self._season, points, played) * played
        # Rows as memory views: read like lists, without first making every float.
        self._values = _rows(value)
        self._points = _rows(points)
        self._free: list[list[tuple[int, list[int]]]] = [[] for _ in self._values]
        for room, free in self._rooms:
            # Stable: players expected the same stay in order of projection.
            order = np.argsort(-value[:, free], axis=1, kind="stable")[:, : room + self._spare]
            for week, row in enumerate(free[order].tolist()):
                values = self._values[week]
                self._free[week].append((room, [i for i in row if values[i] > 0]))

    def team_weeks(self, roster: Sequence[str]) -> list[float]:
        """The roster's score in each week."""
        index = self._season.index
        mine = [index[p] for p in roster if p in index]
        on_roster = set(mine)
        out: list[float] = []
        for values, points, free in zip(self._values, self._points, self._free, strict=True):
            own = [i for i in mine if values[i] > 0]
            pool = own.copy()
            for room, ranked in free:
                for i in ranked:
                    if room == 0:
                        break
                    if i not in on_roster:
                        pool.append(i)
                        room -= 1
            open_to_all = [values[i] for i in pool]
            own_first = [v + _SEAT if j < len(own) else v for j, v in enumerate(open_to_all)]
            total = 0.0
            for weight, worth in (
                (1 - REPLAY_PICKUP_WEIGHT, own_first),
                (REPLAY_PICKUP_WEIGHT, open_to_all),
            ):
                total += weight * sum(points[pool[j]] for j in self._lineup(pool, worth))
            out.append(total)
        return out

    def _lineup(self, pool: Sequence[int], worth: Sequence[float]) -> list[int]:
        """Who of ``pool`` (player indices, each worth more than 0) starts, as places
        in ``pool``."""
        if not self._greedy:
            return chosen_lineup(
                self._slots,
                [(self._season.positions[i], v) for i, v in zip(pool, worth, strict=True)],
            )
        room = [n for _, n in self._groups]
        left = sum(room)
        out: list[int] = []
        for j in sorted(range(len(pool)), key=worth.__getitem__, reverse=True):
            position = self._season.positions[pool[j]]
            for g, (eligible, _) in enumerate(self._groups):
                if room[g] and position in eligible:
                    room[g] -= 1
                    left -= 1
                    out.append(j)
                    break
            if not left:
                break
        return out
