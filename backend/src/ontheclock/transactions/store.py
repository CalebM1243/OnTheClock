"""The last ESPN report card per person and league, kept in memory only (like
:class:`ontheclock.waivers.espn_store.EspnWaiverStore`): a restart forgets it until the
extension sends the league again. The graded card is kept, and of the history only each
week's rosters and points (the record of advised pickups reads them)."""

from __future__ import annotations

import pickle
import zlib
from dataclasses import dataclass
from datetime import datetime

from ontheclock.config import MAX_ACCOUNTS_LIMIT
from ontheclock.league_memory import LeagueMemory
from ontheclock.rewind.espn import EspnDraft
from ontheclock.transactions.activity import Activity
from ontheclock.transactions.draft import DraftCard
from ontheclock.transactions.grade import SeasonData
from ontheclock.transactions.report import Card

KEEP_SECONDS = 7 * 24 * 3600.0
MAX_LEAGUES_PER_CALLER = 10
MAX_CALLERS = MAX_ACCOUNTS_LIMIT


@dataclass(frozen=True)
class KeptCard:
    league_id: str
    season: int
    card: Card
    read_at: datetime
    at: float
    draft: DraftCard | None = None
    keep: float = KEEP_SECONDS
    """How long it lives: longer for a season that is over (issue #813)."""
    last_week: int = 0
    """The newest week in the history it came from (0: not known)."""
    activity: tuple[Activity, ...] = ()
    """The league's newest moves (:mod:`.activity`)."""
    picks: EspnDraft | None = None
    """The draft itself, for rewinding it (#2263)."""
    packed_data: bytes | None = None
    """:attr:`season_data`, compressed. Unpacked it is 0.2 to 0.7 MB a league, and only the
record page reads it."""

    @property
    def season_data(self) -> SeasonData | None:
        """Each week's rosters and real points, for the record of advised pickups (#2511)."""
        if self.packed_data is None:
            return None
        # Our own object, packed by CardStore.put; nothing from outside is unpickled.
        data: SeasonData = pickle.loads(zlib.decompress(self.packed_data))  # noqa: S301
        return data

    activity_read_at: datetime | None = None
    """When ESPN was read for the moves (None: the extension didn't say)."""


class CardStore(LeagueMemory[KeptCard]):
    def _limits(self) -> tuple[int, int]:
        return MAX_LEAGUES_PER_CALLER, MAX_CALLERS

    def put(
        self,
        caller: str,
        league_id: str,
        season: int,
        card: Card,
        read_at: datetime,
        draft: DraftCard | None = None,
        age: float = 0.0,
        keep: float = KEEP_SECONDS,
        last_week: int = 0,
        activity: tuple[Activity, ...] = (),
        picks: EspnDraft | None = None,
        season_data: SeasonData | None = None,
        activity_read_at: datetime | None = None,
    ) -> None:
        self._keep(
            caller,
            league_id,
            KeptCard(
                league_id,
                season,
                card,
                read_at,
                self._monotonic() - age,
                draft,
                keep,
                last_week,
                activity,
                picks,
                None if season_data is None else zlib.compress(pickle.dumps(season_data), 1),
                activity_read_at,
            ),
        )

    def get(self, caller: str, league_id: str) -> KeptCard | None:
        return self._entry(caller, league_id)

    def leagues(self, caller: str) -> list[KeptCard]:
        """The caller's kept leagues."""
        self._expire(caller)
        return list(self._by_caller.get(caller, {}).values())
