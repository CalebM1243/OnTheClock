"""A league's weeks, read once for every League page tab.

The report card, playoff odds, power rankings and rivalries tabs all read the same
``matchups/{week}`` (and the report card ``transactions/{week}``). Each call waits its
turn at the server's Sleeper budget (180 a minute after a burst of 20), so reading the
same weeks again for every tab was most of a tab's load time.

Only weeks that are over are kept, in memory: those before the current week of the
running season (:data:`KEEP_SECONDS`, as long as the tabs keep their own answers, so
a stat correction shows up no later than before), and those of a finished season,
whose scores are kept longer (:data:`KEEP_FINISHED_SECONDS`). The week being played
is read every time. Kept payloads are shared: callers must not change them.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping
from typing import Any
from weakref import WeakKeyDictionary

from ontheclock.adapters.sleeper.client import SleeperClient

KEEP_SECONDS = 600.0
KEEP_FINISHED_SECONDS = 6 * 3600.0
"""A finished season's matchups (no account ids in them; transactions have some, so
they are only ever kept :data:`KEEP_SECONDS`)."""
MAX_KEPT = 300
"""Week payloads kept per client, tens of KB each; one person's League page is ~60."""
_Kept = OrderedDict[str, tuple[Any, float]]
"""Path -> (payload, when it stops being served)."""
_KEPT: WeakKeyDictionary[SleeperClient, _Kept] = WeakKeyDictionary()


def week_is_over(league: Mapping[str, Any], state: Mapping[str, Any] | None, week: int) -> bool:
    """Whether nothing is being played in ``league``'s week ``week`` any more. ``state``
    is Sleeper's ``/state/nfl``; without it only a finished season counts."""
    if league.get("status") == "complete":
        return True
    if state is None or state.get("season_type") != "regular":
        return False
    current = state.get("week")
    if str(state.get("season")) != str(league.get("season")) or not isinstance(current, int):
        return False
    return week < current


def with_set_scores(rows: list[Any]) -> list[Any]:
    """A week's ``matchups`` with ``points`` replaced by ``custom_points`` where the
    commissioner set a team's score (Sleeper leaves the old ``points`` in place). A new
    list: the rows as read may be a kept payload."""
    out = []
    for row in rows:
        score = row.get("custom_points") if isinstance(row, Mapping) else None
        # The bounds also leave out NaN and infinity.
        if isinstance(score, int | float) and not isinstance(score, bool) and -1e9 < score < 1e9:
            row = {**row, "points": score}
        out.append(row)
    return out


NO_MATCHUPS = "Teams in this league don't play each other"
"""How the odds and rivalries routes begin when :func:`without_matchups` holds. Also in
``clients/src/league/season-over.ts``."""


def without_matchups(weeks: Iterable[Any]) -> bool:
    """Whether teams have scored in ``weeks`` (each a week's ``matchups``) and no two of them
    ever shared a matchup: a guillotine league, or one played for total points."""
    scored = False
    for rows in weeks:
        for row in rows if isinstance(rows, list) else ():
            if not isinstance(row, Mapping):
                continue
            if row.get("matchup_id") is not None:
                return False
            points = row.get("points")
            scored = scored or (isinstance(points, int | float) and points > 0)
    return scored


async def read_week(
    client: SleeperClient,
    league_id: str,
    kind: str,
    week: int,
    *,
    league: Mapping[str, Any],
    state: Mapping[str, Any] | None,
    monotonic: Callable[[], float] = time.monotonic,
) -> Any:
    """``/league/{league_id}/{kind}/{week}`` (``matchups`` or ``transactions``),
    unparsed; the kept copy when there is one."""
    path = f"/league/{league_id}/{kind}/{week}"
    kept = _KEPT.setdefault(client, OrderedDict())
    found = kept.get(path)
    if found is not None and monotonic() < found[1]:
        return found[0]
    payload = await client.get_raw(path)
    # Anything else is the caller's error to report, and worth asking for again.
    if isinstance(payload, list) and week_is_over(league, state, week):
        long = kind == "matchups" and league.get("status") == "complete"
        kept.pop(path, None)
        while len(kept) >= MAX_KEPT:
            kept.popitem(last=False)
        kept[path] = (payload, monotonic() + (KEEP_FINISHED_SECONDS if long else KEEP_SECONDS))
    return payload
