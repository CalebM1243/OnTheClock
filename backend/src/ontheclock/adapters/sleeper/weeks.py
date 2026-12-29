"""A league's weeks, read once for every League page tab.

The report card, playoff odds, power rankings and rivalries tabs all read the same
``matchups/{week}`` (and the report card ``transactions/{week}``). Each call waits its
turn at the server's Sleeper budget (180 a minute after a burst of 20), so reading the
same weeks again for every tab was most of a tab's load time.

Only weeks that are over are kept, in memory: those before the current week of the
running season (:data:`KEEP_SECONDS`, as long as the tabs keep their own answers, so
a stat correction shows up no later than before), and those of a finished season,
whose scores are kept longer (:data:`KEEP_FINISHED_SECONDS`). The week being played
is read every time.

A week is held as compressed JSON, so that a Sunday's leagues fit: a parsed week of
matchups takes tens of kilobytes and its text a tenth of that. Each reader gets a copy of
its own.
"""

from __future__ import annotations

import asyncio
import json
import time
import zlib
from collections import OrderedDict, deque
from collections.abc import Callable, Coroutine, Iterable, Mapping
from typing import Any
from weakref import WeakKeyDictionary

from ontheclock.adapters.sleeper.client import SleeperClient

KEEP_SECONDS = 600.0
KEEP_FINISHED_SECONDS = 6 * 3600.0
"""A finished season's matchups (no account ids in them; transactions have some, so
they are only ever kept :data:`KEEP_SECONDS`)."""
MAX_KEPT_BYTES = 8_000_000
"""Compressed weeks held per client, the oldest going first: some 100 to 200 leagues'
whole seasons (one League page is ~30 weeks of a league)."""
SWEEP_SECONDS = 60.0
WEEK_READS_AT_ONCE = 6
"""A season's weeks one page asks for at the same time. Each still waits its turn at the
server's Sleeper budget: this only stops a page with nobody ahead of it from waiting for
one answer before it asks for the next."""


class _Kept:
    """Path -> (compressed JSON, when it stops being served), oldest first."""

    def __init__(self) -> None:
        self.weeks: OrderedDict[str, tuple[bytes, float]] = OrderedDict()
        self.bytes = 0
        self.swept = 0.0

    def drop(self, path: str) -> None:
        gone = self.weeks.pop(path, None)
        if gone is not None:
            self.bytes -= len(gone[0])

    def keep(self, path: str, payload: list[Any], now: float, seconds: float) -> None:
        packed = zlib.compress(json.dumps(payload, separators=(",", ":")).encode(), 1)
        self.drop(path)
        # What has run out goes too (transactions hold account ids).
        if now - self.swept >= SWEEP_SECONDS:
            self.swept = now
            for old in [p for p, (_, until) in self.weeks.items() if now >= until]:
                self.drop(old)
        self.weeks[path] = (packed, now + seconds)
        self.bytes += len(packed)
        while self.weeks and self.bytes > MAX_KEPT_BYTES:
            self.drop(next(iter(self.weeks)))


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


async def in_week_order[T](
    client: SleeperClient, reads: Iterable[Coroutine[Any, Any, T]]
) -> list[T]:
    """The answers of ``reads`` in the order given, :data:`WEEK_READS_AT_ONCE` of them
    under way at a time. One at a time while calls are queued at the Sleeper budget: each
    waiting call may only wait so long for its turn, and an account's turns come one by
    one, so calls asked together would be refused where calls asked in turn are not. (The
    first is always asked alone, which is how a queue shows itself.)

    As one after another: the first that fails in that order is raised, and what has not
    been asked yet is then not asked (``reads`` must make each coroutine as it is taken,
    as a generator does)."""
    queued = getattr(client, "waiting", lambda: 0)  # (a stand-in client may have none)
    answers: list[T] = []
    under_way: deque[asyncio.Future[T]] = deque()
    try:
        for read in reads:
            try:
                while under_way and len(under_way) >= (
                    WEEK_READS_AT_ONCE if answers and not queued() else 1
                ):
                    answers.append(await under_way.popleft())
            except BaseException:
                read.close()  # taken but never to be started
                raise
            under_way.append(asyncio.ensure_future(read))
        while under_way:
            answers.append(await under_way.popleft())
        return answers
    finally:
        for task in under_way:
            task.cancel()
        await asyncio.gather(*under_way, return_exceptions=True)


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
    ever shared a matchup: a guillotine league, or one played for total points. Sleeper
    gives such a league's teams no ``matchup_id``, or each team one of its own."""
    scored = False
    for rows in weeks:
        taken: set[object] = set()
        for row in rows if isinstance(rows, list) else ():
            if not isinstance(row, Mapping):
                continue
            matchup = row.get("matchup_id")
            if isinstance(matchup, int):
                if matchup in taken:
                    return False
                taken.add(matchup)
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
    kept = _KEPT.get(client)
    if kept is None:
        kept = _KEPT[client] = _Kept()
    found = kept.weeks.get(path)
    if found is not None and monotonic() < found[1]:
        return json.loads(zlib.decompress(found[0]))
    payload = await client.get_raw(path)
    # Anything else is the caller's error to report, and worth asking for again.
    if isinstance(payload, list) and week_is_over(league, state, week):
        long = kind == "matchups" and league.get("status") == "complete"
        kept.keep(path, payload, monotonic(), KEEP_FINISHED_SECONDS if long else KEEP_SECONDS)
    return payload
