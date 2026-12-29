"""The one question every route that shows an average pick asks (#2918): which list may this
caller see? Sleeper's for the owner, Fantasy Football Calculator's for everyone else
(:mod:`ontheclock.board.shown_picks`)."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Literal

from fastapi import Request

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.board.shown_picks import OTHERS, SITE, ShownPicks, rows_for_others
from ontheclock.features import SITE_AVERAGE_PICKS, feature_on

Source = Literal["sleeper", "ffc"]


def picks_source(request: Request) -> Source:
    return SITE if feature_on(request, SITE_AVERAGE_PICKS) else OTHERS


def shown_picks(request: Request) -> ShownPicks:
    held: ShownPicks | None = getattr(request.app.state, "shown_picks", None)
    if held is None:
        held = request.app.state.shown_picks = ShownPicks(None)
    return held


async def rows_to_show(
    request: Request, season: str, rows: Iterable[SleeperStatRow], fields: Iterable[str]
) -> tuple[SleeperStatRow, ...]:
    """``rows`` as the caller may see their list fields. Show only: nothing that advises,
    predicts or orders by these reads this."""
    if picks_source(request) == SITE:
        return tuple(rows)
    return await asyncio.to_thread(
        rows_for_others, shown_picks(request), season, tuple(rows), tuple(fields)
    )
