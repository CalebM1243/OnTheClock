"""The one question every route that shows an average pick asks (#2918): which list may this
caller see? Sleeper's for the owner, Fantasy Football Calculator's for everyone else
(:mod:`ontheclock.board.shown_picks`)."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Literal

from fastapi import Request

from ontheclock.adapters.sleeper.projections import LIST_FIELDS, SleeperStatRow
from ontheclock.board.shown_picks import OTHERS, SITE, Ours, ShownPicks, match, rows_for_others
from ontheclock.engine import DraftEngine
from ontheclock.features import SITE_AVERAGE_PICKS, feature_on
from ontheclock.prediction.corpus import scoring_bucket
from ontheclock.prediction.live import AvailabilityReport

Source = Literal["sleeper", "ffc"]


def picks_source(request: Request) -> Source:
    return SITE if feature_on(request, SITE_AVERAGE_PICKS) else OTHERS


def shown_picks(request: Request) -> ShownPicks:
    held: ShownPicks | None = getattr(request.app.state, "shown_picks", None)
    if held is None:
        held = request.app.state.shown_picks = ShownPicks(None)
    return held


def picks_for_others(request: Request) -> ShownPicks | None:
    """The other list, for a caller who may not see Sleeper's; ``None`` for one who may."""
    return None if picks_source(request) == SITE else shown_picks(request)


def _ours(report: AvailabilityReport, engine: DraftEngine) -> list[Ours]:
    """Everyone the report could name, free or taken: with a taken man left out, another
    of his name would be given his number."""
    out = {
        p.player_id: Ours(p.player_id, p.name, p.position.value if p.position else "", p.nfl_team)
        for p in report.players
    }
    for pick in engine.picks:
        man = pick.player
        key = man.player_key.removeprefix("sleeper:")
        at = man.position.value if man.position else ""
        out.setdefault(key, Ours(key, man.name or "", at, man.nfl_team))
    return list(out.values())


async def odds_for_others(
    report: AvailabilityReport, engine: DraftEngine, picks: ShownPicks | None, top: int
) -> AvailabilityReport:
    """The first ``top`` players of ``report``, with the average picks of ``picks``
    (``None``: the caller may see Sleeper's). The chances and the order stay. Give it the
    report as it was made, not one cut short."""
    if picks is None:
        if len(report.players) <= top:
            return report
        return report.model_copy(update={"players": report.players[:top]})
    ours = _ours(report, engine)
    context = engine.context
    bucket = scoring_bucket(context.scoring.points_per_reception, context.roster.is_superflex)
    at = match(await picks.soon(context.season, LIST_FIELDS[bucket]), ours)
    players = tuple(
        p.model_copy(update={"adp": at.get(p.player_id, 0.0)}) for p in report.players[:top]
    )
    return report.model_copy(update={"players": players, "picks_from": "ffc"})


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
