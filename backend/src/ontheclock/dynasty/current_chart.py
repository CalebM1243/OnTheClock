"""Today's dynasty trade value chart, from the season projections the server holds: for
the trade values page and for the pickups of leagues that keep their players."""

from __future__ import annotations

from ontheclock.dynasty.trade_value import Chart, TradeFormat, build_chart, load_chart_file
from ontheclock.sessions.advice import ProjectionStore, ProjectionsUnavailableError

MIN_LISTED = 50
"""A payload whose dynasty list places fewer players than this is not used."""


async def current_chart(
    store: ProjectionStore, fmt: TradeFormat, drafted: str
) -> tuple[Chart, str] | None:
    """The chart and the season whose list it is (``drafted``, the draft season's, or the
    one before); ``None`` when no list can be read."""
    curves = load_chart_file().formats[fmt]
    # Every season's payload carries the platform's current list: the draft season's
    # first, then the one before (not yet projected, or not readable).
    for season in (drafted, str(int(drafted) - 1)):
        try:
            payload = await store.payload(season)
        except ProjectionsUnavailableError:
            continue
        chart = build_chart(payload.rows, fmt, curves)
        if len(chart.players) >= MIN_LISTED:
            return chart, season
    return None
