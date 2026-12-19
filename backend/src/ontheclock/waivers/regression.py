"""Sell-high and buy-low flags for the trade market (issue #315, docs/WAIVERS.md).

Most managers price a player on his points so far. The fitted in-season form estimate
(:mod:`ontheclock.waivers.form`, PR 344) also reads his preseason projection and how
much of his scoring came from usage (targets, carries, passes) rather than touchdowns,
and it predicts the rest of the season better. Where the two disagree by
:data:`FLAG_GAP` points a game or more, the player is likely mispriced:

* **Sell high**: one of your players whose form estimate is well below his points so
  far (he has likely been scoring above what his role supports).
* **Buy low**: a rival's player whose form estimate is well above his points so far.

What was measured (2025 and 2026 weekly stats, each season scored with form weights
fitted on the other season only; cuts after weeks 6, 8 and 10): acting on a flag, in
place of an unflagged player at the same position priced the same on points so far,
gained the points per game in :data:`MEASURED`. ``backtest regression`` reruns it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from ontheclock.domain.enums import Position
from ontheclock.waivers.knowledge import Knowledge

FLAG_GAP = 2.0
"""Points per game between the form estimate and points so far that make a flag.
Chosen before the measurement; 1.5 and 3 gave the same picture."""
MIN_GAMES = 4
"""Games played before a player can be flagged: fewer is too little to call a trend."""
POSITIONS: frozenset[Position] = frozenset({Position.QB, Position.RB, Position.WR, Position.TE})
"""Kickers and defences are streamed off waivers, not traded for."""


class FlagKind(StrEnum):
    SELL = "sell"
    BUY = "buy"


@dataclass(frozen=True)
class Measured:
    """What acting on a flag gained in the measurement, per season."""

    edge_2025: float
    """Rest-of-season points per game gained over the same-priced alternative."""
    edge_2026: float
    hit_2025: float
    """Share of flagged players who moved the flagged way (fell, or rose)."""
    hit_2026: float

    @property
    def hit(self) -> float:
        return (self.hit_2025 + self.hit_2026) / 2


MEASURED: Mapping[FlagKind, Measured] = {
    # 2025: +2.56 [+1.55, +3.61], 62 players; 2026: +2.64 [+1.15, +4.08], 50 players.
    FlagKind.SELL: Measured(2.56, 2.64, 0.877, 0.797),
    # 2025: +3.28 [+1.79, +4.83], 39 players; 2026: +0.77 [-0.83, +2.28], 33 players.
    FlagKind.BUY: Measured(3.28, 0.77, 0.649, 0.688),
}
"""``ontheclock backtest regression`` on both seasons (raw output in the PR; docs/WAIVERS.md
has the intervals). Buy-low is the weaker of the two: its 2026 interval includes zero."""


@dataclass(frozen=True)
class Flag:
    kind: FlagKind
    player_id: str
    team: int
    """The roster holding him (yours for a sell, a rival's for a buy)."""
    position: Position
    games: int
    points_per_game: float
    """His points per game so far, in the league's scoring."""
    form_per_game: float
    """The form estimate of his points in a game from here on."""

    @property
    def gap(self) -> float:
        """Form minus points so far: below 0 for a sell, above 0 for a buy."""
        return self.form_per_game - self.points_per_game


def points_so_far(knowledge: Knowledge, player_id: str, week: int) -> list[float]:
    """His points in each game he played before ``week``."""
    stats = knowledge.stats
    return [
        pts
        for w in range(1, min(week, stats.weeks + 1))
        if (pts := stats.week_points(w).get(player_id)) is not None
    ]


def flag(knowledge: Knowledge, player_id: str, team: int, week: int, kind: FlagKind) -> Flag | None:
    """The flag of ``kind`` on one player when deciding ``week``, or ``None``."""
    position = knowledge.stats.positions.get(player_id)
    if position not in POSITIONS:
        return None
    games = points_so_far(knowledge, player_id, week)
    if len(games) < MIN_GAMES:
        return None
    so_far = sum(games) / len(games)
    form = knowledge.per_game(player_id, week)
    gap = form - so_far
    if (kind is FlagKind.SELL and gap > -FLAG_GAP) or (kind is FlagKind.BUY and gap < FLAG_GAP):
        return None
    return Flag(kind, player_id, team, position, len(games), so_far, form)


def regression_flags(
    knowledge: Knowledge, week: int, rosters: Mapping[int, Sequence[str]], own: int
) -> list[Flag]:
    """Sell-high flags on team ``own``'s players and buy-low flags on every other
    team's, biggest gap first. ``rosters``: team -> players (IR and taxi left out)."""
    found: list[Flag] = []
    for team, players in rosters.items():
        kind = FlagKind.SELL if team == own else FlagKind.BUY
        for player_id in sorted(set(players)):
            if (f := flag(knowledge, player_id, team, week, kind)) is not None:
                found.append(f)
    found.sort(key=lambda f: (-abs(f.gap), f.player_id))
    return found
