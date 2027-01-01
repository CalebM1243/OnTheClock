"""ESPN's look-back pages in the weeks after a new season's draft (issue #1038).

ESPN keeps a league's number from year to year, and a finished season's history is kept
for months. Once the person's newest waivers read of the league is of a newer season, the
kept history belongs to last season: no page may show it as this one. Until a week has
been played there is no history of the new season to show either, and nothing the person
can do on ESPN will make one, so the page says when it starts (a 409, the Sleeper pages'
words). Nothing is deleted: without a waivers read of a newer season the kept history
answers as it did.
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request

from ontheclock.api.waivers import _caller_key

ANY_SEASON = 9999
"""For a kept history that doesn't say its season: never older than a read."""

STARTS_START = "This page starts once week"
"""The start of the sentence; the client matches it (``clients/src/league/season-over.ts``)
and a test pins both."""


def starts_text(week: int) -> str:
    return f"{STARTS_START} {week} has been played."


def _own_read(app: FastAPI, caller: str, league_id: str) -> tuple[int, int, int] | None:
    """``(season, this read's NFL week, the league's first week)`` of the person's kept
    waivers read of this league; ``None``: no read, or one that doesn't say its week."""
    from ontheclock.api.waivers import get_espn_store_of

    kept = get_espn_store_of(app).get(caller, league_id)
    if kept is None:
        return None
    snapshot = kept.snapshot
    period = kept.period or (0 if snapshot is None else snapshot.period)
    if period < 1:
        return None
    first = 1
    if snapshot is not None and snapshot.first_scoring_period is not None:
        first = snapshot.first_scoring_period  # a guillotine league may start later
    return kept.season, period, first


def history_is_current(request: Request, league_id: str, season: int | None) -> bool:
    """Whether the kept history of ``season`` (``None``: there is none) may be shown.

    ``False``: the page answers 404 as it always did. Raises the 409 "starts once week N
    has been played" when there is no history of the newest season and the person's read
    is of that season's first week. Call it before any other check of the kept answer
    (the 410 and the 404 come after).
    """
    read = _own_read(request.app, _caller_key(request), league_id)
    if read is None:
        return season is not None
    newest, period, first = read
    if season is not None and season >= newest:
        return True
    if period <= first:
        raise HTTPException(status_code=409, detail=starts_text(first))
    return False
