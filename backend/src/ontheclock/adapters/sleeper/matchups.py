"""The one rule for whether a week of Sleeper's ``matchups`` has games in it."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def games_only(rows: Any) -> Any:
    """``rows`` as sent, or, when no two teams share a ``matchup_id``, with none on any team.

    A guillotine league, or one played only for total points or against the median, may send
    each team a number of its own. That is no game, and every page that asks "who do I play"
    reads ``None`` for it. A new list: ``rows`` may be a kept answer."""
    if not isinstance(rows, list):
        return rows
    ids = [
        row["matchup_id"]
        for row in rows
        if isinstance(row, Mapping) and isinstance(row.get("matchup_id"), int)
    ]
    if len(set(ids)) < len(ids):
        return rows
    return [{**row, "matchup_id": None} if isinstance(row, Mapping) else row for row in rows]
