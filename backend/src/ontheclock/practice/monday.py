"""The Monday mock (issue #3045): a person's league drafted once a week, the same way each
time, so that only the news changes it.

Every random number belongs to the season, the league, the seat, the round and the player
(:mod:`ontheclock.practice.luck`), never to the date. The person's seat follows the first
advice each time. When the league or the pick model has changed since last week, last
week's list is drafted again as things are now, and this week is compared with that.

Drafts are played one at a time through :meth:`~ontheclock.practice.many.FirstRounds.when_quiet`:
after what people are waiting for, and never while a live draft is followed.
"""

from __future__ import annotations

import hashlib
import math
import random
import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import numpy as np
from pydantic import Field

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.domain.enums import LeagueKind, Position
from ontheclock.domain.models import DomainModel, DraftPick
from ontheclock.engine import DraftEngine
from ontheclock.practice.drafts import PracticeDraft, PracticeDrafts, PracticeError, Steady
from ontheclock.practice.espn import KeptLeague
from ontheclock.practice.league import (
    LeagueNotUsableError,
    Order,
    PracticeSettings,
    read_sleeper_league,
)
from ontheclock.practice.luck import SteadyLuck
from ontheclock.practice.many import FirstRounds, first_advice
from ontheclock.prediction.adp import ListedPlayer, RoomList
from ontheclock.prediction.live import PredictionUnavailableError
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.scouting.styles import TeamStyles
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceFullError,
    AdviceService,
    ProjectionsUnavailableError,
)

EASTERN = ZoneInfo("America/New_York")
PLAYED_FROM = time(5)
"""Monday, Eastern."""
LIST_DEPTH = 400
"""Players of the room's list a draft is made from, and kept for the next week."""
MANY_LEAGUES = 60
"""A whole draft takes some 20 seconds of one processor. With more leagues than this the
week's drafts would take over 20 minutes, so they stop after :data:`SHORT_ROUNDS`."""
SHORT_ROUNDS = 10
MIN_MOVE = 2.0
"""How many places a player has to move on the list to be named."""
MOST_MOVED = 6

Platform = Literal["sleeper", "espn"]


def week_of(now: datetime) -> date:
    """The Monday whose draft is the newest one due."""
    local = now.astimezone(EASTERN)
    monday = local.date() - timedelta(days=local.weekday())
    if local < datetime.combine(monday, PLAYED_FROM, EASTERN):
        monday -= timedelta(days=7)
    return monday


def next_play(now: datetime) -> datetime:
    return datetime.combine(week_of(now) + timedelta(days=7), PLAYED_FROM, EASTERN)


class Follow(DomainModel):
    """A league the person has a mock of every Monday."""

    platform: Platform
    league: str
    team: str | None = None
    """Sleeper: which team is theirs."""
    slot: int | None = None
    """The spot they chose, for a league with no order to go by."""
    since: date
    ended: str | None = None
    """The season whose real draft is over: no more mocks."""
    mark: str = Field(default_factory=lambda: secrets.token_hex(8))
    """New each time the league is switched on or changed, so a draft played from the
    settings before is never kept as one of these."""

    def same_as(self, other: Follow) -> bool:
        """Nothing a draft is played from differs."""
        return other.model_copy(update={"mark": self.mark, "since": self.since}) == self

    def settings(self) -> PracticeSettings:
        if self.platform == "espn":
            return PracticeSettings(espn_league=self.league, slot=self.slot)
        return PracticeSettings(sleeper_league=self.league, team=self.team, slot=self.slot)


class Seat(DomainModel):
    team: str
    slot: int
    name: str


class MondayPick(DomainModel):
    pick_no: int
    round: int
    team: str
    player_id: str
    name: str
    position: str | None = None
    nfl_team: str | None = None
    kept: bool = False


class Moved(DomainModel):
    """A player whose place on the list changed since the draft before."""

    player_id: str
    name: str
    position: str | None
    nfl_team: str | None
    from_place: float | None
    """``None``: he was not on the list, or the person may not see Sleeper's places (#2918)."""
    to_place: float | None
    was_pick: int | None
    now_pick: int | None
    was_team: str | None
    now_team: str | None

    def without_places(self) -> Moved:
        return self.model_copy(update={"from_place": None, "to_place": None})


class ChangedPick(DomainModel):
    """One of the person's picks that is another player now."""

    round: int
    was: MondayPick
    now: MondayPick
    because: Moved | None = None
    """The one player whose move explains it: one of the two himself, else the first on
    the board to go at another pick. ``None``: no player moved enough to say."""


class Changes(DomainModel):
    since: date
    """The Monday it is compared with."""
    replayed: bool
    """That Monday's list was drafted again, because the league or the pick model changed."""
    yours: list[ChangedPick] = Field(default_factory=list)
    moved: list[Moved] = Field(default_factory=list)

    def without_places(self) -> Changes:
        """For someone who may not see Sleeper's average picks (#2918): who moved, not
        between which places."""
        yours = [
            one
            if one.because is None
            else one.model_copy(update={"because": one.because.without_places()})
            for one in self.yours
        ]
        moved = [one.without_places() for one in self.moved]
        return self.model_copy(update={"yours": yours, "moved": moved})


class MondayDraft(DomainModel):
    week: date
    played_at: datetime
    season: str
    points_season: str
    """The season whose projected points the advice went by."""
    order: Order
    me: str
    rounds: int
    seats: list[Seat]
    picks: list[MondayPick]
    left_out: list[str] = Field(default_factory=list)
    changes: Changes | None = None
    """``None``: there was nothing to compare it with."""

    def mine(self) -> dict[int, MondayPick]:
        return {p.pick_no: p for p in self.picks if p.team == self.me and not p.kept}


class Listed(DomainModel):
    """What the newest draft was made from, for the next one to be compared with."""

    week: date
    mark: str
    players: list[tuple[str, float, str, str | None, str | None]]

    def room_list(self) -> RoomList:
        return RoomList(
            ListedPlayer(pid, place, name, None if spot is None else Position(spot), club)
            for pid, place, name, spot, club in self.players
        )

    @property
    def places(self) -> dict[str, float]:
        return {row[0]: row[1] for row in self.players}


# ------------------------------------------------------------------------ the difference


def difference(
    now: MondayDraft,
    was: MondayDraft,
    places: Mapping[str, float],
    before: Mapping[str, float],
    *,
    replayed: bool,
) -> Changes:
    """What is another way in ``now`` than in ``was``, drafted from the lists ``places``
    and ``before``."""
    moved = _moved(now, was, places, before)
    by_id = {m.player_id: m for m in moved}
    first = sorted((m for m in moved if m.was_pick != m.now_pick), key=_went)
    yours = []
    old = was.mine()
    for pick_no, pick in now.mine().items():
        other = old.get(pick_no)
        if other is None or other.player_id == pick.player_id:
            continue
        own = [by_id[p.player_id] for p in (other, pick) if p.player_id in by_id]
        earlier = [m for m in first if _went(m) <= pick_no]
        because = max(own, key=_size) if own else (earlier[0] if earlier else None)
        yours.append(ChangedPick(round=pick.round, was=other, now=pick, because=because))
    top = sorted(moved, key=_size, reverse=True)[:MOST_MOVED]
    return Changes(since=was.week, replayed=replayed, yours=yours, moved=top)


def _moved(
    now: MondayDraft,
    was: MondayDraft,
    places: Mapping[str, float],
    before: Mapping[str, float],
) -> list[Moved]:
    new, old = ({p.player_id: p for p in d.picks} for d in (now, was))
    out = []
    for pid in {**new, **old}:
        a, b = before.get(pid), places.get(pid)
        if a == b or (a is not None and b is not None and abs(a - b) < MIN_MOVE):
            continue
        who = new.get(pid) or old[pid]
        out.append(
            Moved(
                player_id=pid,
                name=who.name,
                position=who.position,
                nfl_team=who.nfl_team,
                from_place=a,
                to_place=b,
                was_pick=old[pid].pick_no if pid in old else None,
                now_pick=new[pid].pick_no if pid in new else None,
                was_team=old[pid].team if pid in old else None,
                now_team=new[pid].team if pid in new else None,
            )
        )
    return out


def _went(moved: Moved) -> float:
    """The earlier of the two picks he went at."""
    return min(moved.was_pick or math.inf, moved.now_pick or math.inf)


def _size(moved: Moved) -> tuple[float, str]:
    """From 31 to 19 is more than from 180 to 160."""
    a, b = (p or LIST_DEPTH for p in (moved.from_place, moved.to_place))
    return abs(math.log(a / b)), moved.player_id


# --------------------------------------------------------------------------- playing it


@dataclass(frozen=True)
class League:
    """A followed league as read now."""

    styles: TeamStyles | None = None
    last: KeptLeague | None = None
    last_order: tuple[str, ...] = ()
    drafted: bool = False
    """Its real draft for the coming season is over."""


@dataclass(frozen=True)
class Played:
    draft: MondayDraft
    mark: str
    places: RoomList


class Mondays:
    """Plays one league's draft."""

    def __init__(self, jobs: FirstRounds, drafts: PracticeDrafts, advice: AdviceService) -> None:
        self._jobs = jobs
        self._drafts = drafts
        self._advice = advice

    @property
    def season(self) -> str:
        return self._advice.upcoming_season()

    async def play(
        self,
        follow: Follow,
        client: str,
        league: League,
        week: date,
        *,
        rounds: int | None = None,
        places: RoomList | None = None,
    ) -> Played:
        """The league's draft from today's list, or from ``places``."""
        name = f"{self.season}|{follow.platform}:{follow.league}"
        digest = hashlib.sha256(f"monday:{name}".encode()).hexdigest()
        luck = SteadyLuck(name)
        room = await self._drafts.rehearsals(
            follow.settings(),
            client,
            f"practice-{digest[:32]}",
            int(digest[:16], 16),
            styles=league.styles,
            league=league.last,
            steady=Steady(luck, league.last_order, places, LIST_DEPTH),
        )
        context = room.context
        if context.league_kind is LeagueKind.GUILLOTINE:
            raise PracticeError("There is no Monday mock for guillotine leagues.")
        if not isinstance(room.room_list, RoomList) or not room.room_list.players:
            raise PracticeError("The list of average picks can't be read right now.")
        inputs = await self._advice.season_inputs(context.season)
        findings = tuple(inputs.researched.findings) if inputs.researched is not None else ()
        draft = room.new(np.random.default_rng(0))
        me = draft.me.platform_id
        seat = (draft.me.draft_slot or 1) - 1
        most = min(rounds or context.settings.rounds, context.settings.rounds)

        def work(stopped: Callable[[], bool]) -> list[DraftPick] | None:
            baselines = inputs.store.board(inputs.payload, context.scoring).baselines

            def choose(engine: DraftEngine) -> str:
                clock = engine.on_the_clock()
                rng = luck.odds(seat, 0 if clock is None else clock.round, draft.public_ids)
                return first_advice(room, engine, me, baselines, findings, rng)

            # Stopped for a live draft, it goes on from the same board afterwards.
            played = draft.rehearse(most, choose, stopped)
            return None if played is None else list(draft.engine.picks)

        picks = await self._jobs.when_quiet(work)
        return Played(
            draft=MondayDraft(
                week=week,
                played_at=datetime.now(UTC),
                season=context.season,
                points_season=str(inputs.payload.season),
                order=room.order,
                me=me,
                rounds=most,
                seats=_seats(draft),
                picks=[_pick(p) for p in sorted(picks, key=lambda p: p.pick_no) if p.round <= most],
                left_out=list(room.left_out),
            ),
            mark=f"{room.mark}|{most}",
            places=room.room_list,
        )


def _seats(draft: PracticeDraft) -> list[Seat]:
    managers = sorted(draft.context.managers, key=lambda m: m.draft_slot or 0)
    return [Seat(team=m.platform_id, slot=m.draft_slot or 0, name=m.name) for m in managers]


def _pick(pick: DraftPick) -> MondayPick:
    player = pick.player
    return MondayPick(
        pick_no=pick.pick_no,
        round=pick.round,
        team=pick.manager.platform_id,
        player_id=player.platform_id.split(":", 1)[-1],
        name=player.name,
        position=None if player.position is None else player.position.value,
        nfl_team=player.nfl_team,
        kept=pick.is_keeper,
    )


async def sleeper_order(client: SleeperClient, league_id: str) -> tuple[str, ...]:
    """The first-round order of a Sleeper league's draft, by roster number; empty when it
    has none, or its draft can't be read as one."""
    try:
        context = await read_sleeper_league(
            client, league_id, draft_id="order", season="",
            rng=random.Random(0), need_order=True,  # noqa: S311 - not security
        )  # fmt: skip
    except LeagueNotUsableError:
        return ()
    return tuple(team for _, team in sorted(context.slot_to_manager_id.items()))


def listed(played: Played) -> Listed:
    return Listed(
        week=played.draft.week,
        mark=played.mark,
        players=[
            (p.player_id, p.place, p.name, p.position and p.position.value, p.nfl_team)
            for p in played.places.players
        ],
    )


TROUBLE = (
    PracticeError,
    PredictionUnavailableError,
    AdviceUnavailableError,
    AdviceBusyError,
    AdviceFullError,
    ProjectionsUnavailableError,
    AdapterError,
)
"""Why a draft can't be played for now."""


def said(exc: Exception) -> str:
    if isinstance(exc, PredictionUnavailableError):
        return "Drafts like this one can't be played out yet."
    if isinstance(exc, AdapterError):
        return "Sleeper is unavailable. We'll try again within the hour."
    own = (PracticeError, AdviceUnavailableError)
    return str(exc) if isinstance(exc, own) else "That didn't work. We'll try again soon."


__all__ = [
    "Changes",
    "Follow",
    "League",
    "Listed",
    "MondayDraft",
    "Mondays",
    "Played",
    "difference",
    "listed",
    "next_play",
    "said",
    "sleeper_order",
    "week_of",
]
