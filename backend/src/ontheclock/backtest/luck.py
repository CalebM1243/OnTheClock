"""How much of a measured gain is luck: which drafts were replayed, and which players
happened to break out that season.

*These drafts*: seats of one draft share its other teams, so intervals resample whole
drafts (:func:`bootstrap_means`).

*Any season*: every draft of a season is scored on the same player results, and more
drafts never average that out. A **world** is another way the season could have gone:
:func:`deal` swaps whole seasons among players of one position who were projected about
the same, and the rosters, already drafted, are scored again on those results
(:class:`DealtWeek`, :class:`DealtWire`).
"""

from __future__ import annotations

from collections.abc import Hashable, Iterator, Mapping, Sequence

import numpy as np
from numpy.typing import NDArray

from ontheclock.domain.enums import Position

BLOCK = 6
"""Players next to each other in projection who could have had each other's season."""


def bootstrap_means(
    gains: Sequence[float] | NDArray[np.float64],
    clusters: Sequence[Hashable],
    *,
    samples: int,
    rng: np.random.Generator,
) -> NDArray[np.float64] | None:
    """The mean gain of ``samples`` resamples of whole clusters (drafts). ``None``
    without samples or with fewer than two clusters: nothing to resample."""
    groups: dict[Hashable, list[float]] = {}
    for gain, cluster in zip(gains, clusters, strict=True):
        groups.setdefault(cluster, []).append(float(gain))
    if samples == 0 or len(groups) < 2:
        return None
    sums = np.array([sum(v) for v in groups.values()])
    counts = np.array([len(v) for v in groups.values()])
    picks = rng.integers(0, len(sums), size=(samples, len(sums)))
    means: NDArray[np.float64] = sums[picks].sum(axis=1) / counts[picks].sum(axis=1)
    return means


def deal(
    ranked: Sequence[Sequence[str]], rng: np.random.Generator, *, block: int = BLOCK
) -> dict[str, str]:
    """Player -> the player whose season he has in one world. ``ranked`` holds each
    position's players, best projection first; each is cut into blocks of ``block`` at a
    random offset and shuffled within its blocks. A player left with his own season is
    not listed."""
    out: dict[str, str] = {}
    for players in ranked:
        offset = int(rng.integers(0, block))
        for start in range(-offset, len(players), block):
            group = players[max(start, 0) : start + block]
            for mine, theirs in zip(group, rng.permutation(len(group)), strict=True):
                if group[theirs] != mine:
                    out[mine] = group[theirs]
    return out


class DealtWeek(Mapping[str, float]):
    """One week's points per player in a world: each has the week of the player
    ``source`` names (his own if not named), including not having played."""

    def __init__(self, week: Mapping[str, float], source: Mapping[str, str]) -> None:
        self._week = week
        self._source = source

    def __getitem__(self, player: str) -> float:
        return self._week[self._source.get(player, player)]

    def __contains__(self, player: object) -> bool:
        return isinstance(player, str) and self._source.get(player, player) in self._week

    def __iter__(self) -> Iterator[str]:
        moved = set(self._source.values())
        yield from (player for player in self._week if player not in moved)
        yield from (mine for mine, theirs in self._source.items() if theirs in self._week)

    def __len__(self) -> int:
        return sum(1 for _ in self)


class DealtWire(Mapping[Position, Iterator[str]]):
    """A world's free agents of one week: each position's players who played it, best
    projection first. Read as it is asked for, so a world costs only the few players a
    lineup looks at instead of a list of everyone."""

    def __init__(self, ranked: Mapping[Position, Sequence[str]], week: DealtWeek) -> None:
        self._ranked = ranked
        self._week = week

    def __getitem__(self, position: Position) -> Iterator[str]:
        return (player for player in self._ranked[position] if player in self._week)

    def __iter__(self) -> Iterator[Position]:
        return iter(self._ranked)

    def __len__(self) -> int:
        return len(self._ranked)
