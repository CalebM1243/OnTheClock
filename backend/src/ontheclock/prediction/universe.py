"""The draftable players for one draft, as arrays sorted by ADP.

Every model and the simulator index players by their position in this universe (0 =
best ADP), so "rank among available players" is just a running count.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property

import numpy as np
from numpy.typing import NDArray

from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import team_code
from ontheclock.prediction.adp import REFERENCE_TEAMS, AdpTable

POSITION_GROUPS: tuple[Position | None, ...] = (
    Position.QB,
    Position.RB,
    Position.WR,
    Position.TE,
    Position.K,
    Position.DEF,
    None,  # anything else: IDP or unknown
)
G = len(POSITION_GROUPS)
OTHER = G - 1
_GROUP = {p: i for i, p in enumerate(POSITION_GROUPS) if p is not None}


MIN_LIST_COVER = 0.5
"""A room's list that places fewer than this share of the universe's players is not
used: it is another game's list, or a payload gone wrong."""


def group_of(position: Position | None) -> int:
    """Index of ``position`` in :data:`POSITION_GROUPS` (IDP and unknown -> OTHER)."""
    if position is None:
        return OTHER
    return _GROUP.get(position, OTHER)


@dataclass(frozen=True)
class Universe:
    player_ids: tuple[str, ...]
    names: tuple[str, ...]
    group: NDArray[np.int64]
    """Position group per player (see :data:`POSITION_GROUPS`)."""
    adp: NDArray[np.float64]
    """12-team ADP per player, ascending."""
    sd: NDArray[np.float64]
    index: dict[str, int] = field(repr=False, compare=False)
    nfl_teams: tuple[str | None, ...] = ()
    """NFL team per player as the ADP table last saw it (empty: not known). Shown with
    the odds, and read by the stack offsets (:mod:`ontheclock.prediction.stacks`)."""
    list_order: NDArray[np.int64] | None = field(default=None, compare=False)
    """The players (as indices) in the order of the draft room's own list, the one the
    platform's autopick drafts from: best first, players the list does not place last.
    ``None``: no such list is known, and autopick is taken to follow the ADP order."""

    def with_list(self, places: Mapping[str, float]) -> Universe:
        """This universe with the draft room's list: ``places`` gives a player id's
        place on it (lower is earlier; ties and players it does not place keep their
        ADP order, the latter after everyone placed). A list that places too few of
        the players (:data:`MIN_LIST_COVER`) is not taken: the same universe back."""
        place = np.asarray([places.get(pid, np.inf) for pid in self.player_ids], dtype=np.float64)
        place = np.where(np.isfinite(place) & (place > 0), place, np.inf)
        if not self.size or np.isfinite(place).mean() < MIN_LIST_COVER:
            return self
        order = np.lexsort((np.arange(self.size), place)).astype(np.int64)
        return replace(self, list_order=order)

    def nfl_team(self, j: int) -> str | None:
        return self.nfl_teams[j] if j < len(self.nfl_teams) else None

    @cached_property
    def nfl_team_index(self) -> NDArray[np.int64]:
        """(players,) a number per NFL team (0, 1, ... in order of first appearance),
        -1 where the team is not known."""
        numbers: dict[str, int] = {}
        out = np.full(self.size, -1, dtype=np.int64)
        for j, team in enumerate(self.nfl_teams[: self.size]):
            if team:
                out[j] = numbers.setdefault(team, len(numbers))
        return out

    @classmethod
    def from_adp(cls, table: AdpTable, *, size: int | None = None) -> Universe:
        entries = table.entries[:size] if size is not None else table.entries
        return cls.build(
            [e.player_id for e in entries],
            [e.name for e in entries],
            [e.position for e in entries],
            [e.adp for e in entries],
            [e.sd for e in entries],
            nfl_teams=[team_code(e.nfl_team) for e in entries],
        )

    @classmethod
    def build(
        cls,
        player_ids: Sequence[str],
        names: Sequence[str],
        positions: Sequence[Position | None],
        adp: Sequence[float],
        sd: Sequence[float],
        *,
        nfl_teams: Sequence[str | None] = (),
    ) -> Universe:
        if not len(player_ids) == len(names) == len(positions) == len(adp) == len(sd):
            raise ValueError("universe columns must have the same length")
        if nfl_teams and len(nfl_teams) != len(player_ids):
            raise ValueError("universe columns must have the same length")
        if len(set(player_ids)) != len(player_ids):
            raise ValueError("duplicate player ids in universe")
        adp_arr = np.asarray(adp, dtype=np.float64)
        if adp_arr.size and (np.any(np.diff(adp_arr) < 0) or adp_arr[0] <= 0):
            raise ValueError("universe must be sorted by positive ADP")
        return cls(
            player_ids=tuple(player_ids),
            names=tuple(names),
            group=np.asarray([group_of(p) for p in positions], dtype=np.int64),
            adp=adp_arr,
            sd=np.maximum(np.asarray(sd, dtype=np.float64), 1e-6),
            index={pid: i for i, pid in enumerate(player_ids)},
            nfl_teams=tuple(nfl_teams),
        )

    @property
    def size(self) -> int:
        return len(self.player_ids)

    def expected_pick(self, teams: int) -> NDArray[np.float64]:
        """ADP converted to a ``teams``-team draft's overall pick number."""
        return np.asarray(np.maximum(self.adp * teams / REFERENCE_TEAMS, 1.0))

    def spread(self, teams: int) -> NDArray[np.float64]:
        return np.asarray(self.sd * teams / REFERENCE_TEAMS)


def universe_size_for(total_picks: int, available: int) -> int:
    """How many players a draft's universe needs: comfortably more than get drafted."""
    return min(available, int(total_picks * 1.5) + 40)
