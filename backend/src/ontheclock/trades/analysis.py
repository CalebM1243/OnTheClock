"""Analyze one proposed trade between two teams of a league (docs/TRADES.md)."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.points import PlayerPoints

MAX_TRADE_PLAYERS = 10
"""Most players one side may give: a trade bigger than this is a typo."""


class TradeError(ValueError):
    """The proposed trade can't be analyzed (unknown team, player not on the team, ...)."""


@dataclass(frozen=True)
class SideResult:
    team_id: str
    label: str
    gives: tuple[str, ...]
    gets: tuple[str, ...]
    points_given: float
    """Expected points of the players given, over the weeks counted."""
    points_got: float

    @property
    def delta(self) -> float:
        """The players' expected points added up: gets minus gives."""
        return self.points_got - self.points_given


@dataclass(frozen=True)
class TradeResult:
    week: int
    weeks_counted: int
    sides: tuple[SideResult, SideResult]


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

    def side(team: TradeTeam, gives: frozenset[str], gets: frozenset[str]) -> SideResult:
        return SideResult(
            team.team_id,
            team.label,
            tuple(sorted(gives)),
            tuple(sorted(gets)),
            sum(points.of(p) for p in gives),
            sum(points.of(p) for p in gets),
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
