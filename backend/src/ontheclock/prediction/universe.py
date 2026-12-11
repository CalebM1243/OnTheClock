"""The draftable players for one draft, as arrays sorted by ADP.

Every model and the simulator index players by their position in this universe (0 =
best ADP), so "rank among available players" is just a running count.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from ontheclock.domain.enums import Position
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

    @classmethod
    def from_adp(cls, table: AdpTable, *, size: int | None = None) -> Universe:
        entries = table.entries[:size] if size is not None else table.entries
        return cls.build(
            [e.player_id for e in entries],
            [e.name for e in entries],
            [e.position for e in entries],
            [e.adp for e in entries],
            [e.sd for e in entries],
        )

    @classmethod
    def build(
        cls,
        player_ids: Sequence[str],
        names: Sequence[str],
        positions: Sequence[Position | None],
        adp: Sequence[float],
        sd: Sequence[float],
    ) -> Universe:
        if not len(player_ids) == len(names) == len(positions) == len(adp) == len(sd):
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
