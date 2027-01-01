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
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime

from ontheclock.config import MAX_ACCOUNTS_LIMIT
from ontheclock.keep_seconds import WEEK_SECONDS
from ontheclock.waivers.elimination import GuillotineView
from ontheclock.waivers.espn import EspnKeptRules, EspnWaiverSnapshot
from ontheclock.waivers.espn_inputs import NOTHING, EspnInputs
from ontheclock.waivers.live import LiveAdvice

KEEP_SECONDS = WEEK_SECONDS
MAX_LEAGUES_PER_CALLER = 10
MAX_CALLERS = MAX_ACCOUNTS_LIMIT
"""As many accounts as one server may have."""
MAX_UPLOAD_BYTES = 40_000_000
"""The compressed uploads kept in all (a real league's is about 13 KB; ``espn_uploads_total_mb``).
Past it the account that holds the most gives up its oldest upload. Their leagues keep
their advice, only without newer injury news."""
MAX_CALLER_UPLOAD_BYTES = 4_000_000
"""One account's share of them: its own oldest uploads go first, so a few made-up large
leagues can't use up the total for everyone."""

REFUSED_SECONDS = 24 * 3600.0
"""How long the pages say that a league's newest read wasn't whole."""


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
    name: str | None = None
    """The league's own name; ``None`` when the read had none."""
    pictures: tuple[tuple[int, str], ...] = ()
    """Each team's own picture by team number, where ESPN hosts it."""
    keepers: int | None = None
    """How many players each team keeps; ``None``: not said (an older extension)."""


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
    inputs: EspnInputs = NOTHING
    """What ``advice`` was worked out with. The schedule in it is not used again: it is read
    fresh on each look (:meth:`~ontheclock.waivers.espn_inputs.EspnInputs.again`)."""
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
        self._refused: OrderedDict[tuple[str, str], float] = OrderedDict()
        self._rules: OrderedDict[tuple[str, str], EspnKeptRules] = OrderedDict()

    def put_rules(self, caller: str, league_id: str, rules: EspnKeptRules) -> None:
        self._rules[caller, league_id] = rules
        self._rules.move_to_end((caller, league_id))
        mine = [key for key in self._rules if key[0] == caller]
        for key in mine[:-MAX_LEAGUES_PER_CALLER]:
            del self._rules[key]
        while len(self._rules) > MAX_CALLERS:
            self._rules.popitem(last=False)

    def rules(self, caller: str, league_id: str) -> EspnKeptRules | None:
        return self._rules.get((caller, league_id))

    def drop_rules(self, caller: str, league_id: str) -> None:
        self._rules.pop((caller, league_id), None)

    def refuse(self, caller: str, league_id: str) -> None:
        """A read of this league came that wasn't whole (:mod:`ontheclock.waivers.espn_whole`):
        what is kept stays, and the pages say so until a whole one comes, for a day."""
        now = self._monotonic()
        while self._refused and now - next(iter(self._refused.values())) >= REFUSED_SECONDS:
            self._refused.popitem(last=False)
        self._refused[caller, league_id] = now
        self._refused.move_to_end((caller, league_id))
        mine = [key for key in self._refused if key[0] == caller]
        for key in mine[:-MAX_LEAGUES_PER_CALLER]:  # oldest first, as for the reads
            del self._refused[key]
        while len(self._refused) > MAX_CALLERS:
            self._refused.popitem(last=False)

    def refused(self, caller: str, league_id: str) -> bool:
        """Whether the league's newest read, at most a day ago, was refused."""
        at = self._refused.get((caller, league_id))
        return at is not None and self._monotonic() - at < REFUSED_SECONDS

    def any_refused(self, caller: str) -> bool:
        return any(self.refused(*key) for key in list(self._refused) if key[0] == caller)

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
        inputs: EspnInputs = NOTHING,
        keep: float = WEEK_SECONDS,
    ) -> None:
        now = self._monotonic()
        if not age:
            self._refused.pop((caller, league_id), None)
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
            inputs,
            keep,
        )
        leagues.move_to_end(league_id)
        while len(leagues) > MAX_LEAGUES_PER_CALLER:
            leagues.popitem(last=False)
        while len(self._by_caller) > MAX_CALLERS:
            self._by_caller.popitem(last=False)
        self._trim_uploads()

    def _trim_uploads(self) -> None:
        """An account over its share loses its own oldest uploads; then, while all are over
        the total, the account holding the most loses its oldest. A league keeps its place
        and its advice, without the upload."""

        def strip(caller: str, league_id: str, kept: Kept) -> None:
            self._by_caller[caller][league_id] = replace(kept, upload=b"")

        held: dict[str, list[tuple[str, Kept]]] = {}
        for caller, leagues in self._by_caller.items():
            mine = [(i, k) for i, k in leagues.items() if k.upload]
            if mine:
                held[caller] = sorted(mine, key=lambda item: item[1].at)
        used = {c: sum(len(k.upload) for _, k in items) for c, items in held.items()}
        for caller, items in held.items():
            while used[caller] > MAX_CALLER_UPLOAD_BYTES and len(items) > 1:
                league_id, kept = items.pop(0)
                strip(caller, league_id, kept)
                used[caller] -= len(kept.upload)
        while sum(used.values()) > self._max_upload_bytes:
            heaviest = max((c for c in held if held[c]), key=lambda c: used[c], default=None)
            if heaviest is None:
                return
            league_id, kept = held[heaviest].pop(0)
            strip(heaviest, league_id, kept)
            used[heaviest] -= len(kept.upload)

    def upload_bytes(self) -> int:
        """The compressed uploads held now, in all."""
        return sum(len(k.upload) for leagues in self._by_caller.values() for k in leagues.values())

    @property
    def max_upload_bytes(self) -> int:
        return self._max_upload_bytes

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
        started: frozenset[str],
        inputs: EspnInputs,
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
            started=started,
            inputs=inputs,
        )
        return new

    def refreshed(
        self,
        caller: str,
        kept: Kept,
        advice: LiveAdvice,
        started: frozenset[str],
        inputs: EspnInputs,
    ) -> None:
        """``kept``'s advice worked out again; its age and place stay. Nothing happens
        if a newer snapshot has arrived meanwhile."""
        leagues = self._by_caller.get(caller)
        if leagues is not None and leagues.get(kept.league_id) is kept:
            leagues[kept.league_id] = replace(kept, advice=advice, started=started, inputs=inputs)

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
        for key in [k for k in self._refused if k[0] == caller]:
            del self._refused[key]
        for key in [k for k in self._rules if k[0] == caller]:
            del self._rules[key]
        return len(self._by_caller.pop(caller, {}))

    def drop_league(self, caller: str, league_id: str) -> bool:
        """Let one league go from memory (it comes back from its saved copy). Whether it
        was kept."""
        leagues = self._by_caller.get(caller)
        if leagues is None or leagues.pop(league_id, None) is None:
            return False
        if not leagues:
            del self._by_caller[caller]
        return True

    def _expire(self, caller: str) -> None:
        leagues = self._by_caller.get(caller)
        if leagues is None:
            return
        now = self._monotonic()
        for league_id in [k for k, v in leagues.items() if now - v.at >= v.keep]:
            del leagues[league_id]
        if not leagues:
            del self._by_caller[caller]
