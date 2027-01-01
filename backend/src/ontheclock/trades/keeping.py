"""A trade league that keeps its players (issue #1289). A module of its own: January's
test loads :mod:`ontheclock.trades.league`, whose classes stay as they are."""

from __future__ import annotations

from dataclasses import dataclass, fields

from ontheclock.trades.league import TradeLeague


@dataclass(frozen=True)
class KeepingTradeLeague(TradeLeague):
    """The page says its numbers count this season only."""


def keeping(league: TradeLeague) -> KeepingTradeLeague:
    return KeepingTradeLeague(**{f.name: getattr(league, f.name) for f in fields(TradeLeague)})
