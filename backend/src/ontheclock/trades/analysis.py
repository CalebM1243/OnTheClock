"""Analyze one proposed trade between two teams of a league (docs/TRADES.md).

A side's number (``value``) is the change in its best-lineup points over the weeks
counted (:mod:`lineup`) plus :data:`SUM_WEIGHT` times the players' points added up,
gets minus gives (:mod:`points`). On held-out real trades this named the side that
really gained more more often than either part alone (docs/TRADES.md)."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.points import PlayerPoints

MAX_TRADE_PLAYERS = 10
"""Most players one side may give: a trade bigger than this is a typo."""
SUM_WEIGHT = 0.25
"""Weight of the players' points added up in a side's value, next to its lineup change.
Picked on the tune part of the 2025 trade check; held-out test (13,403 trades): 63.2%
winners named, against 61.7% for the sum alone and 62.0% for the lineup alone."""
CONFIDENCE: tuple[tuple[float, float], ...] = (
    (0.0, 0.50),
    (10.0, 0.56),
    (25.0, 0.61),
    (50.0, 0.65),
    (100.0, 0.75),
)
"""How often the side ahead on ``value`` really came out ahead, by how far ahead it is
(the gap between the two sides' values, from each lower bound up). Measured on the tune
part of the 2025 trade check; held-out test part: 52%, 56%, 61%, 67%, 76%
(docs/TRADES.md)."""


class TradeError(ValueError):
    """The proposed trade can't be analyzed (unknown team, player not on the team, ...)."""


@dataclass(frozen=True)
class SideResult:
    team_id: str
    label: str
    gives: tuple[str, ...]
    gets: tuple[str, ...]
    dropped: tuple[str, ...]
    """Players the team has to drop to fit its roster after the trade."""
    points_given: float
    """Expected points of the players given, over the weeks counted."""
    points_got: float
    lineup_before: float
    """Best-lineup points over the weeks counted, before and after the trade."""
    lineup_after: float

    @property
    def points_delta(self) -> float:
        """The players' expected points added up: gets minus gives."""
        return self.points_got - self.points_given

    @property
    def lineup_delta(self) -> float:
        return self.lineup_after - self.lineup_before

    @property
    def value(self) -> float:
        """The side's number: lineup change plus :data:`SUM_WEIGHT` x points added up."""
        return self.lineup_delta + SUM_WEIGHT * self.points_delta


@dataclass(frozen=True)
class TradeResult:
    week: int
    weeks_counted: int
    sides: tuple[SideResult, SideResult]

    @property
    def gap(self) -> float:
        """How far the side ahead on ``value`` is ahead."""
        a, b = self.sides
        return abs(a.value - b.value)

    @property
    def favoured(self) -> SideResult:
        a, b = self.sides
        return a if a.value >= b.value else b

    @property
    def confidence(self) -> float:
        """How often trades with this :attr:`gap` went the favoured side's way."""
        return confidence(self.gap)


def confidence(gap: float) -> float:
    """:data:`CONFIDENCE`'s rate for a gap between the two sides' values."""
    rate = CONFIDENCE[0][1]
    for floor, share in CONFIDENCE:
        if abs(gap) >= floor:
            rate = share
    return rate


def confidence_band(gap: float) -> tuple[float, float | None]:
    """The :data:`CONFIDENCE` band a gap falls in: its lower bound and the next one
    (``None`` for the top band)."""
    floors = [floor for floor, _share in CONFIDENCE]
    low = max(f for f in floors if abs(gap) >= f)
    higher = [f for f in floors if f > low]
    return low, (min(higher) if higher else None)


def analyze_trade(
    league: TradeLeague,
    team_a: str,
    team_b: str,
    a_gives: Collection[str],
    b_gives: Collection[str],
) -> TradeResult:
    if league.week > league.last_week:
        raise TradeError("the season is over")
    a, b = _team(league, team_a), _team(league, team_b)
    if a is b:
        raise TradeError("a trade needs two different teams")
    give_a, give_b = _gives(a, a_gives), _gives(b, b_gives)
    if not give_a and not give_b:
        raise TradeError("pick at least one player to trade")
    points = PlayerPoints(league)
    lineups = Lineups(points)

    def side(team: TradeTeam, gives: frozenset[str], gets: frozenset[str]) -> SideResult:
        active = frozenset(team.active)
        limit = max(league.roster_cap, len(active))
        after, dropped = lineups.fit((active - gives) | gets, limit)
        return SideResult(
            team.team_id,
            team.label,
            tuple(sorted(gives)),
            tuple(sorted(gets)),
            tuple(dropped),
            sum(points.of(p) for p in gives),
            sum(points.of(p) for p in gets),
            lineups.points(active),
            lineups.points(after),
        )

    return TradeResult(
        league.week, points.window(), (side(a, give_a, give_b), side(b, give_b, give_a))
    )


def _team(league: TradeLeague, team_id: str) -> TradeTeam:
    team = league.team(team_id)
    if team is None:
        raise TradeError("that team is not in the league")
    return team


def _gives(team: TradeTeam, players: Collection[str]) -> frozenset[str]:
    chosen = frozenset(players)
    if len(chosen) > MAX_TRADE_PLAYERS:
        raise TradeError(f"at most {MAX_TRADE_PLAYERS} players from one team")
    if not chosen <= set(team.players):
        raise TradeError("a player offered is not on that team")
    return chosen
