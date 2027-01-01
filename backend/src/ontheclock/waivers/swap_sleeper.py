"""A live Sleeper league's context for the swap and player answers
(:mod:`ontheclock.waivers.swap`): what the waiver page reads, worked out once and kept a
little while, so a question and the next one about the same league cost one read."""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from typing import Any
from weakref import WeakValueDictionary

from ontheclock.adapters.sleeper.team_names import team_names_of
from ontheclock.waivers.advice_inputs import AdviceInputs
from ontheclock.waivers.elimination import LAST_NFL_WEEK
from ontheclock.waivers.elimination_sleeper import roster_players
from ontheclock.waivers.live import prepare_from
from ontheclock.waivers.matchup import GameLines
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.swap import Context

CACHE_SECONDS = 30.0
"""How long one league's context is reused. The waiver page reads the league on every ask
(claims change it by the minute); a conversation asks several questions in a few seconds."""
CACHE_KEPT = 16

WEEK_SOURCES = {
    "sleeper": "Sleeper's projection for this week",
    "own": "our own forecast for this week (Sleeper's weekly numbers could not be read)",
    "form": "an estimate from Sleeper's season projections (its weekly numbers could not be read)",
}
LATER_SOURCE = (
    "Sleeper's season projection per game, adjusted for injuries and byes (the later weeks "
    "come from Sleeper alone)"
)


def _slots(roster: Mapping[str, Any], *keys: str) -> frozenset[str]:
    found: set[str] = set()
    for key in keys:
        value = roster.get(key)
        if isinstance(value, list):
            found.update(str(p) for p in value if isinstance(p, str | int))
    return frozenset(found)


def sleeper_context(read: AdviceInputs, users: object) -> Context:
    """The context of a league as :meth:`WaiverService.advice_inputs` read it."""
    inputs = read.inputs
    prep = prepare_from(inputs)
    team = read.team
    my_id = team.get("roster_id")
    names = team_names_of(users, read.rosters)
    rostered: frozenset[str] = inputs["rostered"]
    owners: dict[str, str] = {}
    for roster in read.rosters:
        if not isinstance(roster, dict) or roster.get("roster_id") == my_id:
            continue
        label = names.get(roster["roster_id"]) if type(roster.get("roster_id")) is int else None
        label = label or f"Team {roster.get('roster_id')}"
        owners.update((p, label) for p in roster_players(roster) if p in rostered)
    out = None
    if read.chop is not None:
        chop = read.chop
        if len(chop.alive) == 1 or chop.week > LAST_NFL_WEEK:
            out = "This guillotine league is decided: there are no more moves."
        elif my_id in chop.gone:
            out = "Your team has been knocked out of this guillotine league."
    notes: list[str] = []
    if read.forecast is not None:
        notes.append("Moves are valued with our Wednesday forecast (QB, RB, WR, TE).")
    if read.helper is not None:
        notes.append("The small-moves floor is in use: a move of 2 points clears it.")
    season = str(read.league.get("season"))
    return Context(
        season=int(season) if season.isdecimal() else None,
        view=prep.view,
        players=prep.players,
        mine=frozenset(roster_players(team)),
        reserve=_slots(team, "reserve", "taxi"),
        owners=owners,
        addable=prep.addable,
        helper=prep.helper,
        week_source=WEEK_SOURCES.get(read.source, WEEK_SOURCES["sleeper"]),
        later_source=LATER_SOURCE,
        notes=tuple(notes),
        out=out,
        bench_locked=prep.bench_locked,
        claims=prep.ahead,
        keep=inputs.get("keep", frozenset()),
        read_at=inputs.get("projections_at"),
    )


class SwapReads:
    """The contexts of the last few leagues asked about, each kept :data:`CACHE_SECONDS`."""

    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._monotonic = monotonic
        self._kept: OrderedDict[tuple[str, str, bool], tuple[Context, float]] = OrderedDict()
        self._locks: WeakValueDictionary[tuple[str, str, bool], asyncio.Lock] = (
            WeakValueDictionary()
        )

    async def context(
        self,
        service: WaiverService,
        league_id: str,
        username: str,
        *,
        lines: GameLines | None,
        owner: bool,
        refresh: bool = False,
    ) -> Context:
        key = (league_id, username.casefold(), owner)
        self._forget_old()
        lock = self._locks.get(key)
        if lock is None:
            lock = self._locks[key] = asyncio.Lock()
        async with lock:  # one read at a time for a league: a second asker reuses it
            kept = self._kept.get(key)
            if not refresh and kept is not None and self._monotonic() - kept[1] < CACHE_SECONDS:
                return kept[0]
            read = await service.advice_inputs(
                league_id, username, refresh=refresh, lines=lines, owner=owner
            )
            users = await service.league_users(league_id)
            # Off the event loop: the lineup search takes a fair part of a second.
            context = await asyncio.to_thread(sleeper_context, read, users)
            self._kept[key] = (context, self._monotonic())
            self._kept.move_to_end(key)
            self._forget_old()
            return context

    def _forget_old(self) -> None:
        """Let go of reads older than :data:`CACHE_SECONDS`, and of the oldest beyond
        :data:`CACHE_KEPT` (a read of a big league is about a megabyte)."""
        now = self._monotonic()
        for key in [k for k, (_, at) in self._kept.items() if now - at >= CACHE_SECONDS]:
            del self._kept[key]
        while len(self._kept) > CACHE_KEPT:
            self._kept.popitem(last=False)
