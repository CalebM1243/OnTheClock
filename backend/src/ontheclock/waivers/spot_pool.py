"""What a defense swap shown beside this week's moves needs to know of the team. A module
of its own: January's test loads :mod:`ontheclock.waivers.live`, whose classes stay as
they are."""

from __future__ import annotations

from dataclasses import dataclass

from ontheclock.waivers.live import StreamPool


@dataclass(frozen=True)
class SpotPool(StreamPool):
    """A :class:`~ontheclock.waivers.live.StreamPool` with its open spots and the
    league's smallest bid."""

    open_spots: int = 0
    """Roster spots with nobody in them, before this week's moves."""
    min_bid: int = 0
    """The smallest bid the league takes (0: it has no minimum)."""
