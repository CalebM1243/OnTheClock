"""The last ESPN waiver answer per person and league, kept in memory only.

The extension sends a fresh snapshot whenever the person has an ESPN league page
open; the League page then shows what the server made of it, on any device of the
same account. Nothing is written to disk: a restart forgets every league until the
extension sends it again, and a league nobody sent for :data:`KEEP_SECONDS` (a league that
has not drafted: :data:`~ontheclock.keep_seconds.UNDRAFTED_SECONDS`) is dropped. What is
kept is the advice (player names and numbers), the league's shape
(how many teams and lineup slots, for the cheat sheet's settings), what the advice
was worked out from (the snapshot without team names or records), so it can be worked
out again once a game has kicked off, and the upload, compressed, to work it out again
with newer injury news (:mod:`ontheclock.waivers.espn_news`).
"""

from __future__ import annotations

import time
import zlib
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime

from ontheclock.keep_seconds import WEEK_SECONDS
from ontheclock.waivers.elimination import GuillotineView
from ontheclock.waivers.espn import EspnWaiverSnapshot, SleeperStatus
from ontheclock.waivers.live import LiveAdvice

KEEP_SECONDS = WEEK_SECONDS
MAX_LEAGUES_PER_CALLER = 10
MAX_CALLERS = 1000
MAX_UPLOAD_BYTES = 40_000_000
"""The compressed uploads kept in all (a real league's is about 13 KB); past it the oldest
go first. Their leagues keep their advice, only without newer injury news."""


@dataclass(frozen=True)
class LeagueShape:
    """How many teams the league has and its lineup slots (ESPN slot id -> count)."""

    teams: int
    lineup_slot_counts: tuple[tuple[int, int], ...]
    guillotine: bool = False
    """A Knockout league: no head-to-head games (the League page hides what needs them)."""
    drafted: bool | None = None
    """``True``: a team had players; ``False``: none did before week 2; ``None``: not known
    (an empty read in season is never taken for "not drafted")."""


@dataclass(frozen=True)
class Kept:
    league_id: str
    season: int
    advice: LiveAdvice
    read_at: datetime
    at: float
    shape: LeagueShape | None = None
    period: int = 0
    """The NFL week the league was read in."""
    guillotine: GuillotineView | None = None
    upload: bytes = b""
    """What the extension sent, compressed (:meth:`sent`)."""
    checked: float | None = None
    """When injury news was last applied (``monotonic``); ``None``: never."""

    def sent(self) -> bytes:
        return zlib.decompress(self.upload) if self.upload else b""

    snapshot: EspnWaiverSnapshot | None = None
    started: frozenset[str] = frozenset()
    """Who had already kicked off when ``advice`` was worked out."""
    statuses: Mapping[int, SleeperStatus] | None = None
    """The injury news ``advice`` was worked out with, newer than the ESPN read."""
    sleeper: Mapping[int, float] | None = None
    """Sleeper's numbers ``advice`` was averaged with."""
    corrected: Mapping[str, float] | None = None
    """The kicker and defense values it was worked out with
    (:mod:`ontheclock.waivers.espn_form`)."""
    settled: frozenset[str] = frozenset()
    """The settled-seed clubs ``advice`` was worked out with (week 18 only)."""
    keep: float = WEEK_SECONDS
    """How long this read lives (a league that has not drafted: longer)."""


class EspnWaiverStore:
    def __init__(
        self,
        monotonic: Callable[[], float] = time.monotonic,
        max_upload_bytes: int = MAX_UPLOAD_BYTES,
    ) -> None:
        self._monotonic = monotonic
        self._max_upload_bytes = max_upload_bytes
        self._by_caller: OrderedDict[str, OrderedDict[str, Kept]] = OrderedDict()

    def put(
        self,
        caller: str,
        league_id: str,
        season: int,
        advice: LiveAdvice,
        read_at: datetime,
        shape: LeagueShape | None = None,
        guillotine: GuillotineView | None = None,
        age: float = 0.0,
        upload: bytes = b"",
        checked: bool = False,
        period: int = 0,
        snapshot: EspnWaiverSnapshot | None = None,
        started: frozenset[str] = frozenset(),
        statuses: Mapping[int, SleeperStatus] | None = None,
        sleeper: Mapping[int, float] | None = None,
        corrected: Mapping[str, float] | None = None,
        settled: frozenset[str] = frozenset(),
        keep: float = WEEK_SECONDS,
    ) -> None:
        now = self._monotonic()
        leagues = self._by_caller.setdefault(caller, OrderedDict())
        self._by_caller.move_to_end(caller)
        if snapshot is not None:
            bare = {"name": None, "wins": None, "losses": None, "ties": 0, "points_for": None}
            teams = [t.model_copy(update=bare) for t in snapshot.teams]
            snapshot = snapshot.model_copy(update={"teams": teams})
        leagues[league_id] = Kept(
            league_id,
            season,
            advice,
            read_at,
            now - age,
            shape,
            period,
            guillotine,
            zlib.compress(upload, 1) if upload else b"",
            now if checked else None,
            snapshot,
            started,
            statuses,
            sleeper,
            corrected,
            settled,
            keep,
        )
        leagues.move_to_end(league_id)
        while len(leagues) > MAX_LEAGUES_PER_CALLER:
            leagues.popitem(last=False)
        while len(self._by_caller) > MAX_CALLERS:
            self._by_caller.popitem(last=False)
        self._trim_uploads()

    def _trim_uploads(self) -> None:
        held = [k for kept in self._by_caller.values() for k in kept.items() if k[1].upload]
        total = sum(len(kept.upload) for _, kept in held)
        if total <= self._max_upload_bytes:
            return
        owners = {
            id(kept): leagues for leagues in self._by_caller.values() for kept in leagues.values()
        }
        for league_id, kept in sorted(held, key=lambda k: k[1].at):
            owners[id(kept)][league_id] = replace(kept, upload=b"")  # keeps its place
            total -= len(kept.upload)
            if total <= self._max_upload_bytes:
                return

    def due(self, kept: Kept, seconds: float) -> bool:
        """Whether news was last applied ``seconds`` or more ago (or never)."""
        return kept.checked is None or self._monotonic() - kept.checked >= seconds

    def age(self, kept: Kept) -> float:
        return self._monotonic() - kept.at

    def update(
        self,
        caller: str,
        old: Kept,
        advice: LiveAdvice,
        statuses: Mapping[int, SleeperStatus],
        started: frozenset[str],
        sleeper: Mapping[int, float] | None = None,
        settled: frozenset[str] = frozenset(),
    ) -> Kept | None:
        """``old``'s advice worked out again; its age and place are unchanged. ``None``
        when something newer has replaced ``old`` meanwhile."""
        leagues = self._by_caller.get(caller)
        if leagues is None or leagues.get(old.league_id) is not old:
            return None
        new = leagues[old.league_id] = replace(
            old,
            advice=advice,
            checked=self._monotonic(),
            statuses=statuses,
            sleeper=sleeper,
            started=started,
            settled=settled,
        )
        return new

    def refreshed(
        self,
        caller: str,
        kept: Kept,
        advice: LiveAdvice,
        started: frozenset[str],
        corrected: Mapping[str, float] | None = None,
        settled: frozenset[str] | None = None,
    ) -> None:
        """``kept``'s advice worked out again; its age and place stay. Nothing happens
        if a newer snapshot has arrived meanwhile."""
        leagues = self._by_caller.get(caller)
        if leagues is not None and leagues.get(kept.league_id) is kept:
            leagues[kept.league_id] = replace(
                kept,
                advice=advice,
                started=started,
                corrected=kept.corrected if corrected is None else corrected,
                settled=kept.settled if settled is None else settled,
            )

    def leagues(self, caller: str) -> list[Kept]:
        """The caller's leagues, most recently sent first."""
        self._expire(caller)
        found = reversed(self._by_caller.get(caller, OrderedDict()).values())
        return sorted(found, key=lambda kept: kept.at, reverse=True)

    def get(self, caller: str, league_id: str) -> Kept | None:
        self._expire(caller)
        return self._by_caller.get(caller, OrderedDict()).get(league_id)

    def forget(self, caller: str) -> int:
        """Drop everything kept for ``caller`` (their account was deleted). How many
        leagues were dropped."""
        return len(self._by_caller.pop(caller, {}))

    def _expire(self, caller: str) -> None:
        leagues = self._by_caller.get(caller)
        if leagues is None:
            return
        now = self._monotonic()
        for league_id in [k for k, v in leagues.items() if now - v.at >= v.keep]:
            del leagues[league_id]
        if not leagues:
            del self._by_caller[caller]
