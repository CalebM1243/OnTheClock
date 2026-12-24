"""ESPN leagues for practice drafts: what the extension read on a league page.

A private ESPN league can only be read with its member's own login, which only the
person's browser has. So the extension, on any ESPN league page, sends the league's
settings and teams (the same cut-down league JSON a live ESPN draft sends, without
account ids) and which team is the person's; the practice page then offers to practice
in it. Kept in this process's memory only, per account, for :data:`KEEP_SECONDS`;
nothing is written, a restart forgets it until the extension sends it again, and
deleting the account forgets it at once.

The league becomes a practice draft like a chosen-settings one: its draft type, teams,
roster, scoring and draft order (a random order where none is set yet), its teams'
names, and the person's own team. The computer seats start from the average drafter:
past ESPN seasons are not read here (the leagues this was built for have none yet).
"""

from __future__ import annotations

import random
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.espn.mapping import build_context
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.config import MAX_ACCOUNTS_LIMIT
from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Platform
from ontheclock.domain.models import DraftContext, ExtensionModel
from ontheclock.practice.league import MIN_TEAMS, ORDER_NOT_SET, YOU, LeagueNotUsableError

KEEP_SECONDS = 14 * 24 * 3600.0
MAX_LEAGUES_PER_CALLER = 10
MAX_CALLERS = MAX_ACCOUNTS_LIMIT


class EspnPracticeSnapshot(ExtensionModel):
    """What the extension sends from an ESPN league page."""

    season: int
    team_id: int
    """The person's own team (by the account id in the page, which never leaves it)."""
    league: EspnLeague


@dataclass(frozen=True)
class KeptLeague:
    league_id: str
    season: int
    team_id: int
    league: EspnLeague
    at: float

    @property
    def name(self) -> str:
        return self.league.settings.name or f"ESPN league {self.league_id}"


class EspnPracticeLeagues:
    """The ESPN leagues each caller's extension sent, most recent first."""

    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._monotonic = monotonic
        self._by_caller: OrderedDict[str, OrderedDict[str, KeptLeague]] = OrderedDict()

    def put(
        self, caller: str, league_id: str, snapshot: EspnPracticeSnapshot, age: float = 0.0
    ) -> KeptLeague:
        kept = KeptLeague(
            league_id, snapshot.season, snapshot.team_id, snapshot.league, self._monotonic() - age
        )
        leagues = self._by_caller.setdefault(caller, OrderedDict())
        self._by_caller.move_to_end(caller)
        leagues[league_id] = kept
        leagues.move_to_end(league_id)
        while len(leagues) > MAX_LEAGUES_PER_CALLER:
            leagues.popitem(last=False)
        while len(self._by_caller) > MAX_CALLERS:
            self._by_caller.popitem(last=False)
        return kept

    def leagues(self, caller: str) -> list[KeptLeague]:
        self._expire(caller)
        found = reversed(self._by_caller.get(caller, OrderedDict()).values())
        return sorted(found, key=lambda kept: kept.at, reverse=True)

    def get(self, caller: str, league_id: str) -> KeptLeague | None:
        self._expire(caller)
        return self._by_caller.get(caller, OrderedDict()).get(league_id)

    def count(self, caller: str) -> int:
        return len(self.leagues(caller))

    def forget(self, caller: str) -> int:
        return len(self._by_caller.pop(caller, OrderedDict()))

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
        for league_id in [k for k, v in leagues.items() if now - v.at >= KEEP_SECONDS]:
            del leagues[league_id]
        if not leagues:
            del self._by_caller[caller]


def espn_practice_context(
    kept: KeptLeague, *, draft_id: str, season: str, rng: random.Random, need_order: bool = False
) -> DraftContext:
    """The kept league as a practice draft still to be held, the person's team named
    "You". Raises :class:`LeagueNotUsableError` with the reason it can't be."""
    league = kept.league
    draft = league.settings.draft_settings
    if (draft.type or "").upper() == "OFFLINE":
        # Drafted in person, nearly always as a snake: practiced as one.
        settings = league.settings.model_copy(
            update={"draft_settings": draft.model_copy(update={"type": "SNAKE"})}
        )
        league = league.model_copy(update={"settings": settings})
    try:
        read, _ = build_context(league, draft_id=draft_id, league_id=kept.league_id, season=season)
    except (UnexpectedPayloadError, ValueError) as exc:
        raise LeagueNotUsableError("this ESPN league's settings can't be read") from exc
    if read.settings.draft_type not in (DraftType.SNAKE, DraftType.AUCTION):
        raise LeagueNotUsableError("only snake drafts and auctions can be practiced")
    ids = sorted(m.platform_id for m in read.managers)
    if len(ids) < MIN_TEAMS:
        raise LeagueNotUsableError("this league's teams can't be read")
    me = str(kept.team_id)
    if me not in ids:
        raise LeagueNotUsableError("your team is not in this league")
    slot_map = dict(read.slot_to_manager_id)
    if sorted(slot_map) != list(range(1, len(ids) + 1)) or sorted(slot_map.values()) != ids:
        if need_order:
            raise LeagueNotUsableError(ORDER_NOT_SET)
        order = list(ids)
        rng.shuffle(order)
        slot_map = dict(enumerate(order, start=1))
    slot_of = {pid: slot for slot, pid in slot_map.items()}
    managers = tuple(
        m.model_copy(
            update={
                "draft_slot": slot_of[m.platform_id],
                "display_name": YOU if m.platform_id == me else m.team_name,
                "user_id": None,
                "has_account": None,
            }
        )
        for m in read.managers
    )
    # Held like a chosen-settings draft (Sleeper player ids, no league to read past
    # drafts from): the league's settings and names stay in this draft's memory only.
    return read.model_copy(
        update={
            "platform": Platform.SLEEPER,
            "league_id": None,
            "status": DraftStatus.DRAFTING,
            "league_kind": LeagueKind.REDRAFT,
            "keepers": (),
            "traded_picks": (),
            "start_time": None,
            "slot_to_manager_id": slot_map,
            "managers": managers,
        }
    )
