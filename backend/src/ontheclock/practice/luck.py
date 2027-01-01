"""The same luck every week, for the Monday mock (:mod:`ontheclock.practice.monday`).

A practice draft draws its numbers one after another, so a single change early on gives
every later pick other numbers, and two drafts can't be compared. Here every number belongs
to a player and to a seat's pick: the same seed, seat, round and player give the same number
whatever else happened. Two drafts then differ only where the players' places do.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Any

import numpy as np
from numpy.typing import NDArray

ROWS = 4099
"""Numbers kept per player. Each simulated run of each pick reads one row of them; a prime,
well above the runs one simulation handles together."""
MAX_SEATS = 64


def _seed(*parts: object) -> int:
    return int.from_bytes(hashlib.sha256("|".join(map(str, parts)).encode()).digest()[:16], "big")


class SteadyLuck:
    """Every random number of one draft, by what it is for."""

    def __init__(self, seed: str) -> None:
        self._name = seed
        self._columns: dict[str, NDArray[np.float32]] = {}
        self._tables: dict[tuple[str, ...], NDArray[np.float32]] = {}

    def taste(self, player_ids: Sequence[str]) -> NDArray[np.float64]:
        """How the room sees each player: one standard normal draw each."""
        return np.array(
            [
                np.random.default_rng(_seed(self._name, "taste", pid)).standard_normal()
                for pid in player_ids
            ]
        )

    def pick(self, seat: int, round_no: int, player_ids: Sequence[str]) -> SteadyDraws:
        """The numbers of a computer seat's pick."""
        row = (round_no * MAX_SEATS + seat) % ROWS
        return SteadyDraws(_seed(self._name, seat, round_no), self._table(player_ids), row)

    def odds(self, seat: int, round_no: int, player_ids: Sequence[str]) -> SteadyDraws:
        """The numbers the person's odds are simulated with before a pick of theirs."""
        return SteadyDraws(_seed(self._name, "odds", seat, round_no), self._table(player_ids))

    def _table(self, player_ids: Sequence[str]) -> NDArray[np.float32]:
        ids = tuple(player_ids)
        if ids not in self._tables:
            for pid in ids:
                if pid not in self._columns:
                    own = np.random.default_rng(_seed(self._name, "player", pid))
                    self._columns[pid] = own.standard_exponential(ROWS, dtype=np.float32)
            self._tables[ids] = np.stack([self._columns[pid] for pid in ids], axis=1)
        return self._tables[ids]


class SteadyDraws(np.random.Generator):
    """A generator whose table of exponential draws, one per run and player, comes from the
    players' own numbers. Its other draws (a seat's style, say) are its seed's."""

    def __init__(self, seed: int, table: NDArray[np.float32], row: int | None = None) -> None:
        super().__init__(np.random.PCG64(seed))
        self._table = table
        self._row = row

    def standard_exponential(self, *args: Any, **kwargs: Any) -> Any:
        out = kwargs.get("out")
        if out is None or out.ndim != 2 or out.shape[1] != self._table.shape[1]:
            return super().standard_exponential(*args, **kwargs)
        first = int(self.integers(ROWS)) if self._row is None else self._row
        rows = (first + np.arange(out.shape[0])) % ROWS
        np.take(self._table, rows, axis=0, out=out)
        return out
