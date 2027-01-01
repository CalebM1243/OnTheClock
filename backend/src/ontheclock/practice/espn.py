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
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.espn.mapping import build_context, keeper_picks
from ontheclock.adapters.espn.players import PlayerResolver, SleeperIndex
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.config import MAX_ACCOUNTS_LIMIT
from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Platform, RosterSlot
from ontheclock.domain.models import DraftContext, ExtensionModel, Keeper
from ontheclock.practice.league import (
    MIN_TEAMS,
    ORDER_NOT_SET,
    YOU,
    LeagueNotUsableError,
    LeftOut,
    order_of,
)
from ontheclock.sessions.sheet import SHEET_SLOTS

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
    last_season: date | None = None
    """The league as its season ended (:mod:`ontheclock.practice.last_season`), used once the
    newer read has run out: the day ESPN was read for it."""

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

    def age(self, kept: KeptLeague) -> float:
        """Seconds since ``kept`` was sent."""
        return max(0.0, self._monotonic() - kept.at)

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


@dataclass(frozen=True)
class EspnFacts:
    """What the person's prep pages need from a kept league: nothing guessed, ``None`` (or
    an empty lineup) for what ESPN hasn't set or we can't read."""

    draft_slot: int | None = None
    """The person's first-round spot; ``None`` unless ESPN has set a whole order."""
    scoring: Literal["ppr", "half", "std"] | None = None
    """``ppr``, ``half`` or ``std``, only for a league that scores exactly that."""
    te_premium: float | None = None
    pass_td: Literal[4, 6] | None = None
    """4 or 6 points; ``None`` for anything else."""
    slots: dict[RosterSlot, int] = field(default_factory=dict)
    budget: int | None = None
    """An auction's budget; ``None`` for a snake draft."""


_RECEPTION_LABELS: dict[float, Literal["ppr", "half", "std"]] = {
    0.0: "std",
    0.5: "half",
    1.0: "ppr",
}


def _whole_order(read: DraftContext) -> bool:
    ids = sorted(m.platform_id for m in read.managers)
    slot_map = dict(read.slot_to_manager_id)
    return (
        bool(ids)
        and sorted(slot_map) == list(range(1, len(ids) + 1))
        and sorted(slot_map.values()) == ids
    )


# A draft date outside these years is a placeholder (ESPN sends 0 or a far-off default).
_MIN_DATE_MS = 1_577_836_800_000  # 2020-01-01
_MAX_DATE_MS = 4_102_444_800_000  # 2100-01-01


def espn_draft_date(kept: KeptLeague) -> int | None:
    """When ESPN says the draft starts (epoch ms), or ``None`` when no sensible date is set."""
    date = kept.league.settings.draft_settings.date
    return date if date is not None and _MIN_DATE_MS <= date <= _MAX_DATE_MS else None


def espn_facts(kept: KeptLeague) -> EspnFacts:
    """The kept league's draft spot, scoring and lineup as the prep pages take them. A
    league that can't be read gives no facts at all."""
    league = kept.league
    draft = league.settings.draft_settings
    if (draft.type or "").upper() == "OFFLINE":
        settings = league.settings.model_copy(
            update={"draft_settings": draft.model_copy(update={"type": "SNAKE"})}
        )
        league = league.model_copy(update={"settings": settings})
    try:
        read, _ = build_context(
            league, draft_id="facts", league_id=kept.league_id, season=str(kept.season)
        )
    except (UnexpectedPayloadError, ValueError):
        return EspnFacts()
    auction = read.settings.draft_type is DraftType.AUCTION
    spot = None
    if _whole_order(read) and not auction:
        spot = next(
            (s for s, pid in read.slot_to_manager_id.items() if pid == str(kept.team_id)), None
        )
    scoring = read.scoring
    pass_td: Literal[4, 6] | None = {4.0: 4, 6.0: 6}.get(scoring.passing_td_points)  # type: ignore[assignment]
    return EspnFacts(
        draft_slot=spot,
        scoring=_RECEPTION_LABELS.get(scoring.points_per_reception),
        te_premium=scoring.te_reception_bonus,
        pass_td=pass_td,
        slots={s: n for s, n in read.roster.slots.items() if s in SHEET_SLOTS and n > 0},
        budget=read.settings.auction_budget if auction else None,
    )


def _keepers(league: EspnLeague, teams: int, players: SleeperIndex | None) -> tuple[Keeper, ...]:
    """The kept players on the league's board, by their Sleeper ids, each with the round
    of the pick he is on. One we can't match is left out."""
    resolver = PlayerResolver(players, {})
    found: dict[str, Keeper] = {}
    for pick_no, team_id, espn_id, _ in keeper_picks(league):
        source, _, player_id = resolver.resolve(espn_id).player_key.partition(":")
        if source == "sleeper" and teams > 0:
            found[player_id] = Keeper(
                manager_id=str(team_id),
                player_platform_id=player_id,
                round=(pick_no - 1) // teams + 1,
            )
    return tuple(found.values())


def espn_practice_context(
    kept: KeptLeague,
    *,
    draft_id: str,
    season: str,
    rng: random.Random,
    need_order: bool = False,
    left_out: LeftOut | None = None,
    carry: bool = False,
    players: SleeperIndex | None = None,
    last_order: Sequence[str] = (),
) -> DraftContext:
    """The kept league as a practice draft still to be held, the person's team named
    "You". ``carry``: a snake draft still to be held keeps the league's traded picks, and
    the kept players already on its board that ``players`` (Sleeper's list) knows. Raises
    :class:`LeagueNotUsableError` with the reason it can't be. ``last_order``: as in
    :func:`~ontheclock.practice.league.order_of`."""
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
        raise LeagueNotUsableError(
            "We couldn't read this league's settings. Open it on ESPN again, then try again."
        ) from exc
    if read.settings.draft_type not in (DraftType.SNAKE, DraftType.AUCTION):
        raise LeagueNotUsableError("You can practice snake drafts and auctions only.")
    # A finished draft's trades were for that draft, not the one to come.
    carry = (
        carry and read.settings.draft_type is DraftType.SNAKE and not league.draft_detail.drafted
    )
    keepers = _keepers(league, len(read.managers), players) if carry else ()
    if left_out is not None:
        left_out.keeper_league = read.league_kind is LeagueKind.KEEPER or bool(keeper_picks(league))
        left_out.keepers = not keepers and (
            read.league_kind is LeagueKind.KEEPER or bool(keeper_picks(league))
        )
        left_out.traded_picks = bool(read.traded_picks) and not carry
        listed = {(pick_no, espn_id) for pick_no, _, espn_id, _ in keeper_picks(league)}
        left_out.unread_keepers = max(0, len(listed) - len(keepers)) if carry else 0
    ids = sorted(m.platform_id for m in read.managers)
    if len(ids) < MIN_TEAMS:
        raise LeagueNotUsableError("this league's teams can't be read")
    me = str(kept.team_id)
    if me not in ids:
        raise LeagueNotUsableError("your team is not in this league")
    slot_map, where = order_of(
        read.slot_to_manager_id, ids, last_order, held=league.draft_detail.drafted
    )
    if left_out is not None:
        left_out.order = where
    if slot_map is None:
        if need_order and read.settings.draft_type is not DraftType.AUCTION:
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
            "keepers": keepers,
            "traded_picks": read.traded_picks if carry else (),
            "start_time": None,
            "slot_to_manager_id": slot_map,
            "managers": managers,
        }
    )
