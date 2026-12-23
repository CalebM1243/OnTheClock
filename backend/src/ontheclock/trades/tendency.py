"""Which managers tend to trade (issue #779, docs/TRADES.md "Who trades, and when").

Completed trades show who is likely to make one: managers who traded and made moves
(waiver claims, adds, drops: Sleeper's tried or done, ESPN's only done) in the weeks
before this one trade more later on. The likeliest third of a league made 1.40x the trades of the average team in the
2022 to 2024 seasons (not used in the fit), the least likely third 0.66x. That says who
to ask, not who will say yes: refusals are in no data we have, and ranking offers by it
gave no gain, so nothing here changes which ideas are shown or their order.

Only counts per team number are read: no manager or account name, nothing is stored.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

TRADES_WEIGHT = 0.716
MOVES_WEIGHT = 0.452
"""Fitted on 2025 (trades so far and moves so far, each as ln(1 + count))."""
FIRST_WEEK = 4
"""No label before this week: there is too little to go by."""
MORE = "More likely to trade"
LESS = "Less likely to trade"


@dataclass(frozen=True)
class Event:
    """A completed trade (``trade``), or a waiver claim, add or drop (``move``; Sleeper:
    done or tried, ESPN: done only), and the teams it involved."""

    kind: str
    week: int
    teams: tuple[str, ...]


def sleeper_events(weeks: Mapping[int, Any]) -> list[Event]:
    """The events of Sleeper's ``transactions/{week}`` payloads, by week. A trade counts
    when it is complete; a waiver claim or free-agent add counts whatever became of it."""
    events: list[Event] = []
    for week, payload in weeks.items():
        if not isinstance(payload, list):
            continue
        for item in payload:
            if not isinstance(item, dict):
                continue
            kind = item.get("type")
            if kind == "trade" and item.get("status") == "complete":
                events.append(Event("trade", week, _ids(item.get("roster_ids"))))
            elif kind in ("waiver", "free_agent"):
                moved = [*_values(item.get("adds")), *_values(item.get("drops"))]
                events.append(Event("move", week, _ids(moved)))
    return events


def _values(found: object) -> list[object]:
    return list(found.values()) if isinstance(found, dict) else []


def _ids(found: object) -> tuple[str, ...]:
    items = found if isinstance(found, list) else []
    return tuple(sorted({str(i) for i in items if type(i) is int}))


def tendencies(teams: Sequence[str], events: Iterable[Event], week: int) -> dict[str, str]:
    """A label for the likeliest third of ``teams`` and the least likely third, from the
    events of weeks before ``week``. The middle third gets none, nor does a team tied
    across a third's edge, and nobody before week :data:`FIRST_WEEK`."""
    if week < FIRST_WEEK or len(teams) < 3:
        return {}
    trades: Counter[str] = Counter()
    moves: Counter[str] = Counter()
    for event in events:
        if event.week >= week:
            continue
        for team in set(event.teams):
            (trades if event.kind == "trade" else moves)[team] += 1
    score = {
        t: TRADES_WEIGHT * math.log1p(trades[t]) + MOVES_WEIGHT * math.log1p(moves[t])
        for t in teams
    }
    ordered = sorted(teams, key=lambda t: (-score[t], t))
    third = len(teams) // 3
    out: dict[str, str] = {}
    outside_top = score[ordered[third]]
    for t in ordered[:third]:
        if score[t] > outside_top:
            out[t] = MORE
    outside_bottom = score[ordered[len(teams) - third - 1]]
    for t in ordered[len(teams) - third :]:
        if score[t] < outside_bottom:
            out[t] = LESS
    return out
