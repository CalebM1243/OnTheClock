"""What a dynasty league's rosters are worth, by the dynasty trade value chart
(:mod:`ontheclock.dynasty.trade_value`): each of one team's players with his value, and
where the team stands among the league's (docs/DYNASTY_TRADES.md)."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.dynasty.trade_value import Chart, ChartPlayer, TradeFormat

MAX_PLAYERS = 120
"""Most players of one roster that are listed; Sleeper's own limits are far below it."""


@dataclass(frozen=True, slots=True)
class OwnedPlayer:
    player_id: str
    name: str | None
    """``None``: neither the chart nor the player list knows him."""
    position: str | None
    team: str | None
    age: int | None
    value: float | None
    """``None``: he is not on the dynasty list (a kicker, a defense, a deep backup)."""


@dataclass(frozen=True, slots=True)
class RosterValue:
    players: tuple[OwnedPlayer, ...]
    """Most valuable first; those without a value last."""
    total: int
    rank: int
    """1 = the league's highest total; equal totals share a place."""
    teams: int


def format_of(lineup: Iterable[object]) -> TradeFormat:
    """The values a league's lineup calls for: superflex with a superflex spot or two
    quarterback spots, else 1 QB (as the Dynasty page chooses, league-format.ts)."""
    spots = list(lineup)
    two = spots.count("SUPER_FLEX") > 0 or spots.count("QB") > 1
    return TradeFormat.SUPERFLEX if two else TradeFormat.ONE_QB


def shown(value: float) -> int:
    """A value in whole points, as every page writes it (a half goes up)."""
    return math.floor(value + 0.5)


def total_of(players: Iterable[str], chart: Mapping[str, ChartPlayer]) -> int:
    """A roster's total: the sum of its values as they are shown, so that a reader who
    adds them up gets the same number."""
    return sum(shown(chart[p].value) for p in set(players) if p in chart)


def age_at(birth: date | None, today: date) -> int | None:
    if birth is None:
        return None
    before = (today.month, today.day) < (birth.month, birth.day)
    age = today.year - birth.year - before
    return age if 15 <= age <= 60 else None


def value_roster(
    mine: Sequence[str],
    others: Iterable[Sequence[str]],
    chart: Chart,
    listed: Mapping[str, SleeperPlayer],
    today: date,
) -> RosterValue:
    """``mine`` and the other teams' players by Sleeper id. ``listed``: Sleeper's player
    list, for ages and for the players the chart doesn't hold."""
    by_id = {p.player_id: p for p in chart.players}
    owned = [
        _owned(player_id, by_id.get(player_id), listed.get(player_id), today)
        for player_id in dict.fromkeys(mine)
    ]
    owned.sort(key=lambda p: (p.value is None, -(p.value or 0.0), p.name or "~", p.player_id))
    total = total_of(mine, by_id)
    rest = [total_of(roster, by_id) for roster in others]
    return RosterValue(
        players=tuple(owned[:MAX_PLAYERS]),
        total=total,
        rank=1 + sum(other > total for other in rest),
        teams=1 + len(rest),
    )


def _owned(
    player_id: str, valued: ChartPlayer | None, listed: SleeperPlayer | None, today: date
) -> OwnedPlayer:
    age = age_at(listed.birth_date, today) if listed is not None else None
    if valued is not None:
        return OwnedPlayer(player_id, valued.name, valued.position, valued.team, age, valued.value)
    if listed is None:
        return OwnedPlayer(player_id, None, None, None, None, None)
    position = listed.position.value if listed.position is not None else None
    return OwnedPlayer(player_id, listed.name or None, position, listed.team, age, None)
