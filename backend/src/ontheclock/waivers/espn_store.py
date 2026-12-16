"""The last ESPN waiver answer per person and league, kept in memory only.

The extension sends a fresh snapshot whenever the person has an ESPN league page
open; the League page then shows what the server made of it, on any device of the
same account. Nothing is written to disk: a restart forgets every league until the
extension sends it again, and a league nobody sent for :data:`KEEP_SECONDS` is
dropped. What is kept is the advice (player names and numbers) and the league's shape
(how many teams and lineup slots, for the cheat sheet's settings), never the snapshot.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from ontheclock.league_memory import MAX_CALLERS, MAX_LEAGUES_PER_CALLER, LeagueMemory
from ontheclock.waivers.live import LiveAdvice

__all__ = [
    "KEEP_SECONDS",
    "MAX_CALLERS",
    "MAX_LEAGUES_PER_CALLER",
    "EspnWaiverStore",
    "Kept",
    "LeagueShape",
]

KEEP_SECONDS = 7 * 24 * 3600.0


@dataclass(frozen=True)
class LeagueShape:
    """How many teams the league has and its lineup slots (ESPN slot id -> count)."""

    teams: int
    lineup_slot_counts: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class Kept:
    league_id: str
    season: int
    advice: LiveAdvice
    read_at: datetime
    at: float
    shape: LeagueShape | None = None


class EspnWaiverStore(LeagueMemory[Kept]):
    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        super().__init__(KEEP_SECONDS, monotonic)

    def put(
        self,
        caller: str,
        league_id: str,
        season: int,
        advice: LiveAdvice,
        read_at: datetime,
        shape: LeagueShape | None = None,
    ) -> None:
        kept = Kept(league_id, season, advice, read_at, self._now(), shape)
        self._keep(caller, league_id, kept)
