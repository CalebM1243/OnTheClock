"""Leagues that keep their players from one season to the next (issue #1289): the players
worth keeping are never the drop. A module of its own: January's test loads
:mod:`ontheclock.waivers.live`, whose classes stay as they are."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, fields

from ontheclock.domain.enums import RosterSlot
from ontheclock.dynasty.trade_value import Chart, TradeFormat
from ontheclock.waivers.last_week import SeasonAdvice
from ontheclock.waivers.live import LiveAdvice

KEEPER, DYNASTY = 1, 2
"""Sleeper's ``settings.type``."""
DEFAULT_MAX_KEEPERS = 3
CHART_SECONDS = 3.0
"""The longest the advice waits for the chart: it comes without it then."""

ReadChart = Callable[[TradeFormat], Awaitable[Chart | None]]


@dataclass(frozen=True)
class KeepingAdvice(SeasonAdvice):
    """Advice for a league that keeps its players."""


def keeping(advice: LiveAdvice) -> KeepingAdvice:
    return KeepingAdvice(**{f.name: getattr(advice, f.name) for f in fields(type(advice))})


def keeps_players(settings: Mapping[str, float]) -> bool:
    return settings.get("type") in (KEEPER, DYNASTY)


async def kept_players(
    read: ReadChart | None,
    settings: Mapping[str, float],
    *,
    teams: int,
    seats: Sequence[RosterSlot],
) -> frozenset[str]:
    """Who is worth keeping, by Sleeper id: the first of the dynasty trade values, as
    many as the league's teams have starting spots (dynasty) or keepers. Nobody when the
    chart can't be read in time."""
    chart = await read_chart(read, seats)
    if chart is None:
        return frozenset()
    if settings.get("type") == DYNASTY:
        each = len(seats)
    else:
        each = max(0, int(settings.get("max_keepers", DEFAULT_MAX_KEEPERS)))
    return frozenset(p.player_id for p in chart.players[: teams * each])


async def read_chart(read: ReadChart | None, seats: Sequence[RosterSlot]) -> Chart | None:
    """The dynasty trade values for a league with these seats; ``None`` when they can't
    be read in time."""
    if read is None:
        return None
    quarterbacks = sum(s in (RosterSlot.QB, RosterSlot.SUPER_FLEX) for s in seats)
    fmt = TradeFormat.SUPERFLEX if quarterbacks > 1 else TradeFormat.ONE_QB
    try:
        return await asyncio.wait_for(read(fmt), CHART_SECONDS)
    except TimeoutError:
        return None
