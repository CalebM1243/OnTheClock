"""Did we call it? How many of the leaguemates' picks we named, once a followed draft is
over (issue #3048).

While a draft is followed the odds say whom each leaguemate is likely to take. When it
ends, its picks are gone through once more: before each one, the same model, average picks
and starting styles that were in use during the draft say who was likely, **from the picks
before it only**, and the pick is held against our first three names. The same is done for
the next three players by average pick who fit the team: anyone could have named those.

What counts:

* picks the other teams made themselves. Left out: the person's own picks, kept players,
  and picks the site made for someone (Sleeper says so; ESPN doesn't, so there they count);
* only the picks since this server began to follow the draft: joined halfway, or after a
  restart in the middle, the earlier ones are not counted;
* a player outside our list is a miss for both.

No card for an auction, a dynasty or a practice draft (a practice draft's other teams pick
from our own model), for a draft whose model or average picks changed on the
way, or for one that ended before it was followed. A person's own word on who is picking
for a team ("autopick") is not used: the count is the same for everyone in the draft.

The work runs on one low-priority thread, a round at a time with a rest after each, and
waits while any draft is under way. Only the counts and ten picks are kept, per account,
sealed. Nothing here trains or tunes anything.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import os
import sqlite3
import threading
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Platform
from ontheclock.domain.events import PickMade, PicksInvalidated, StatusChanged
from ontheclock.domain.models import DraftContext, DraftPick
from ontheclock.engine import DraftEngine
from ontheclock.lineups.record_store import WeekStore
from ontheclock.practice.drafts import PRACTICE_PREFIX
from ontheclock.prediction.live import LivePredictor, PredictionUnavailableError, RebuildMemo
from ontheclock.sealing import DataKey
from ontheclock.sessions.hub import DraftSession
from ontheclock.sessions.predictions import PredictionService, RoomBasis, player_id_for

log = logging.getLogger(__name__)

NAMES = 3
"""Our first three names, against the next three by average pick."""
SHOWN = 5
"""Best calls and biggest misses kept."""
PAUSE_SECONDS = 0.5
"""Rest after each round."""
QUIET_SECONDS = 20.0
"""How often a count waiting for another draft to end looks again."""
WAIT_SECONDS = 24 * 3600.0
"""A count that never found a quiet moment in this time is given up."""
MAX_WATCHED = 200
CALLED_FILE = "called.sqlite3"
KINDS = {
    LeagueKind.REDRAFT: "league",
    LeagueKind.KEEPER: "league",
    LeagueKind.GUILLOTINE: "league",
    LeagueKind.MOCK: "mock",
}


# ----------------------------------------------------------------------- the count


@dataclass(frozen=True)
class Seen:
    """One pick, and what was to be expected before it was made."""

    pick_no: int
    round: int
    manager_id: str
    slot: int
    """The column of the team that picked (not the pick's, which may have been traded)."""
    name: str
    position: str | None
    ours: int | None
    """His place among our first :data:`NAMES` names; ``None``: not among them."""
    average: int | None
    """The same by average pick."""
    chance: float | None
    """The chance we gave him; ``None``: not on our list."""


class CalledStoppedError(Exception):
    """The count was told to stop between two picks."""


def went(
    finished: DraftEngine,
    predictor: LivePredictor,
    basis: RoomBasis,
    since: int,
    until: int,
    memo: RebuildMemo,
    stop: Callable[[], bool] = lambda: False,
) -> list[Seen]:
    """Picks ``since`` to ``until`` of a finished draft, each against the odds before it.
    ``memo`` carries the draft so far from one call to the next. Blocks."""
    id_of = player_id_for(finished.context.platform)
    picks = finished.picks
    engine = finished.copy()
    engine.apply(PicksInvalidated(from_pick_no=1))
    engine.apply(StatusChanged(previous=engine.status, current=DraftStatus.DRAFTING))
    for pick in picks:  # kept players sit on the board from the start
        if pick.pick_no < since or pick.is_keeper:
            engine.apply(PickMade(pick=pick))
    column = {one.platform_id: one.draft_slot for one in finished.context.managers}
    seen = []
    for pick in picks:
        if not since <= pick.pick_no <= until:
            continue
        if stop():
            raise CalledStoppedError
        odds = None
        if _made_in_person(pick) and engine.current_pick_no() == pick.pick_no:
            odds = predictor.clock_odds(
                engine,
                manager_id=pick.manager.platform_id,
                priors=basis.priors,
                room_list=basis.room_list,
                memo=memo,
            )
        engine.apply(PickMade(pick=pick))
        if odds is None:
            continue
        player = id_of(pick.player)
        first = list(odds.chances)[:NAMES]
        seen.append(
            Seen(
                pick_no=pick.pick_no,
                round=pick.round,
                manager_id=pick.manager.platform_id,
                slot=column.get(pick.manager.platform_id) or pick.draft_slot,
                name=pick.player.name,
                position=pick.player.position.value if pick.player.position else None,
                ours=_place(player, first),
                average=_place(player, odds.by_average_pick[:NAMES]),
                chance=odds.chances.get(player),
            )
        )
    return seen


def _made_in_person(pick: DraftPick) -> bool:
    return not pick.is_keeper and pick.account_recorded is not False


def _place(player: str, names: Sequence[str]) -> int | None:
    return names.index(player) + 1 if player in names else None


# ------------------------------------------------------------------- what is kept


@dataclass(frozen=True)
class Count:
    """``of``: a round, or a team's column on the board."""

    of: int
    picks: int
    ours: int
    """Picks that were among our first three names."""
    average: int
    """Picks that were among the next three by average pick."""


@dataclass(frozen=True)
class Line:
    pick_no: int
    slot: int
    name: str
    position: str | None
    chance: float


@dataclass(frozen=True)
class Called:
    """One person's card."""

    kind: str
    """``league`` or ``mock``."""
    model: str
    """The mark of the model and average picks: the start of a hash."""
    since: int
    """The first pick counted from (1: the whole draft)."""
    picks: int
    first: int
    """Picks that were our very first name."""
    three: int
    average_first: int
    average_three: int
    rounds: tuple[Count, ...]
    teams: tuple[Count, ...]
    best: tuple[Line, ...]
    missed: tuple[Line, ...]
    made: str


def card(
    seen: Iterable[Seen], me: str, *, kind: str, model: str, since: int, made: datetime
) -> Called:
    """The counts over everyone's picks but ``me``'s."""
    theirs = [one for one in seen if one.manager_id != me]
    named = [one for one in theirs if one.ours is not None and one.chance is not None]
    # Best: a name average pick order didn't give, then the surest.
    named.sort(key=lambda one: (one.average is not None, one.ours, -(one.chance or 0), one.pick_no))
    missed = [one for one in theirs if one.ours is None and one.chance is not None]
    missed.sort(key=lambda one: (one.chance, one.pick_no))
    return Called(
        kind=kind,
        model=model,
        since=since,
        picks=len(theirs),
        first=sum(one.ours == 1 for one in theirs),
        three=sum(one.ours is not None for one in theirs),
        average_first=sum(one.average == 1 for one in theirs),
        average_three=sum(one.average is not None for one in theirs),
        rounds=_counts(theirs, lambda one: one.round),
        teams=_counts(theirs, lambda one: one.slot),
        best=tuple(map(_line, named[:SHOWN])),
        missed=tuple(map(_line, missed[:SHOWN])),
        made=made.isoformat(timespec="seconds"),
    )


def _counts(seen: Sequence[Seen], by: Callable[[Seen], int]) -> tuple[Count, ...]:
    picks = Counter(by(one) for one in seen)
    ours = Counter(by(one) for one in seen if one.ours is not None)
    average = Counter(by(one) for one in seen if one.average is not None)
    return tuple(Count(n, picks[n], ours[n], average[n]) for n in sorted(picks))


def _line(one: Seen) -> Line:
    return Line(one.pick_no, one.slot, one.name, one.position, round(one.chance or 0.0, 4))


@dataclass(frozen=True)
class Total:
    """Every counted draft of one kind together, for the operator: no draft, league or
    person."""

    kind: str
    drafts: int
    picks: int
    first: int
    three: int
    average_first: int
    average_three: int


_TOTALS = """
CREATE TABLE IF NOT EXISTS totals (
    kind TEXT PRIMARY KEY,
    drafts INTEGER NOT NULL,
    picks INTEGER NOT NULL,
    first INTEGER NOT NULL,
    three INTEGER NOT NULL,
    average_first INTEGER NOT NULL,
    average_three INTEGER NOT NULL
);
"""


class CalledStore(WeekStore[Called]):
    """The kept cards, one per account and draft (a draft has no week: always 0), and the
    totals. Sealed, deleted with the account and kept as long as the lineup advice is."""

    label = "called"

    def __init__(self, path: Path | None = None, key: DataKey | None = None) -> None:
        super().__init__(path, key)
        try:
            self._db.execute(_TOTALS)
        except sqlite3.Error:
            self.close()
            raise

    def _read(self, data: dict[str, Any]) -> Called:
        return Called(
            **{
                **data,
                "rounds": tuple(Count(**one) for one in data["rounds"]),
                "teams": tuple(Count(**one) for one in data["teams"]),
                "best": tuple(Line(**one) for one in data["best"]),
                "missed": tuple(Line(**one) for one in data["missed"]),
            }
        )

    def keep(
        self, account: str, platform: str, draft: str, season: int, kept: Called, today: date
    ) -> None:
        self.update(account, platform, draft, season, 0, lambda _: kept, today)

    def get(self, account: str, platform: str, draft: str, season: int) -> Called | None:
        return self.weeks(account, platform, draft, season).get(0)

    def add(self, kept: Called) -> None:
        """Count a draft in the totals."""
        row = (kept.picks, kept.first, kept.three, kept.average_first, kept.average_three)
        with self._lock:
            self._db.execute(
                "INSERT INTO totals VALUES (?,1,?,?,?,?,?) ON CONFLICT (kind) DO UPDATE SET "
                "drafts = drafts + 1, picks = picks + excluded.picks, "
                "first = first + excluded.first, three = three + excluded.three, "
                "average_first = average_first + excluded.average_first, "
                "average_three = average_three + excluded.average_three",
                (kept.kind, *row),
            )

    def totals(self) -> list[Total]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM totals ORDER BY kind").fetchall()
        return [Total(*row) for row in rows]


# ---------------------------------------------------------------- the service


def not_counted(context: DraftContext) -> str | None:
    """Why this kind of draft gets no card, or ``None``."""
    if context.draft_id.startswith(PRACTICE_PREFIX):
        return "a practice draft"
    if context.settings.draft_type is not DraftType.SNAKE:
        return f"a {context.settings.draft_type.value} draft"
    if context.dynasty_kind is not None or context.league_kind not in KINDS:
        return f"a {context.league_kind.value} league"
    return None


def draft_key(context: DraftContext) -> str:
    """What a draft's card is kept under. An ESPN draft is followed under an id made anew
    each time its room is opened, so it goes by its league: one draft a season."""
    if context.platform is not Platform.SLEEPER and context.league_id:
        return context.league_id
    return context.draft_id


@dataclass(eq=False)
class _Watched:
    session: DraftSession
    since: int
    predictor: LivePredictor
    basis: RoomBasis


def _lowest_priority() -> None:
    try:
        os.nice(19)  # Linux: this thread only
    except (AttributeError, OSError):  # not there (Windows), or not allowed
        return


def mark(predictor: LivePredictor) -> str:
    """The start of a hash of the model and its average picks."""
    digest = hashlib.sha256(predictor.adp.model_dump_json().encode())
    to_dict = getattr(predictor.model, "to_dict", None)
    digest.update(repr(to_dict() if to_dict is not None else predictor.model).encode())
    return digest.hexdigest()[:12]


class CalledService:
    """Watches the drafts predictions are asked for, and counts each once it is over."""

    def __init__(
        self,
        predictions: PredictionService,
        store: Callable[[], CalledStore],
        *,
        busy: Callable[[], bool],
        pause: float = PAUSE_SECONDS,
        quiet: float = QUIET_SECONDS,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._predictions, self._store, self._busy = predictions, store, busy
        self._pause, self._quiet = pause, quiet
        self._now, self._sleep = now, sleep
        self._gone: set[str] = set()
        self._totalled: set[tuple[str, str, str]] = set()
        self._tasks: dict[DraftSession, asyncio.Task[None]] = {}
        self._counting: dict[tuple[str, str], frozenset[str]] = {}
        """(platform, draft key) -> the accounts a card is being made for."""
        self._turn = asyncio.Lock()
        self._stop = threading.Event()
        self._pool = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="called", initializer=_lowest_priority
        )
        predictions.on_new = self.watch

    def watch(self, session: DraftSession) -> None:
        """Follow a draft to its end. Cheap: nothing is worked out before that."""
        if self._stop.is_set() or session in self._tasks or len(self._tasks) >= MAX_WATCHED:
            return
        engine = session.engine
        if engine.is_complete() or not_counted(engine.context) is not None:
            return
        picks = engine.picks
        since = 1 if all(pick.is_keeper for pick in picks) else (engine.current_pick_no() or 1)
        task = asyncio.create_task(self._watch(session, since), name="called")
        self._tasks[session] = task
        task.add_done_callback(lambda _: self._tasks.pop(session, None))

    def working(self, account: str, platform: str, draft: str) -> bool:
        """Whether a card for this account and draft is still being made."""
        if account in self._counting.get((platform, draft), frozenset()):
            return True
        for session in list(self._tasks):  # over, but its count hasn't begun
            context = session.engine.context
            if (context.platform.value, draft_key(context)) != (platform, draft):
                continue
            basis = self._predictions.room_basis(session)
            if session.engine.is_complete() and basis is not None and account in basis.asked_by:
                return True
        return False

    def forget(self, account: str) -> None:
        """The account is being deleted: no card still being made is kept for it."""
        self._gone.add(account)

    async def close(self) -> None:
        self._stop.set()
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._pool.shutdown(wait=False, cancel_futures=True)

    async def _watch(self, session: DraftSession, since: int) -> None:
        try:
            watched = await self._to_the_end(session, since)
            if watched is not None and watched.basis.asked_by:
                await self._count(watched)
        except (CalledStoppedError, PredictionUnavailableError) as exc:
            log.info("no count of the calls: %s", type(exc).__name__)
        except Exception:  # the count must never be why anything else fails
            log.exception("counting the calls of a draft failed")

    async def _to_the_end(self, session: DraftSession, since: int) -> _Watched | None:
        """Wait for the draft to end, holding what its odds are made from; ``None`` when
        it isn't finished, or the model or average picks changed on the way."""
        loop = asyncio.get_running_loop()
        first: LivePredictor | None = None
        basis: RoomBasis | None = None
        while True:
            # Closed on every way out: a wait nobody awaited is a warning, not an end.
            with contextlib.closing(session.wait_changed()) as changed:
                over = session.engine.is_complete()
                basis = self._predictions.room_basis(session) or basis
                if basis is not None and (first is None or over):
                    context = session.engine.context
                    predictor = await loop.run_in_executor(self._pool, basis.predictor_for, context)
                    if first is None:
                        first = predictor
                    elif predictor.model is not first.model or predictor.adp != first.adp:
                        log.info("no count of the calls: the model changed during the draft")
                        return None
                if over or session.ended:
                    break
                await changed
        if not over or first is None or basis is None:
            return None
        return _Watched(session, since, first, basis)

    async def _count(self, watched: _Watched) -> None:
        engine = watched.session.engine.copy()
        context = engine.context
        place = (context.platform.value, draft_key(context))
        self._counting[place] = frozenset(watched.basis.asked_by)
        try:
            async with self._turn:
                seen = await self._rounds(engine, watched)
            await self._keep(watched, context, seen)
        finally:
            self._counting.pop(place, None)

    async def _rounds(self, engine: DraftEngine, watched: _Watched) -> list[Seen]:
        loop, memo = asyncio.get_running_loop(), RebuildMemo()
        started = time.monotonic()
        worked = 0.0
        seen: list[Seen] = []
        teams = engine.context.settings.teams
        last = max((pick.pick_no for pick in engine.picks), default=0)
        for start in range(watched.since, last + 1, teams):
            while self._busy():
                if time.monotonic() - started > WAIT_SECONDS:
                    raise CalledStoppedError
                await self._sleep(self._quiet)
            begun = time.monotonic()
            seen += await loop.run_in_executor(
                self._pool,
                went,
                engine,
                watched.predictor,
                watched.basis,
                start,
                start + teams - 1,
                memo,
                self._stop.is_set,
            )
            worked += time.monotonic() - begun
            await self._sleep(self._pause)
        log.info("counted the calls of a draft: %d picks in %.1f s", len(seen), worked)
        return seen

    async def _keep(self, watched: _Watched, context: DraftContext, seen: list[Seen]) -> None:
        loop, now = asyncio.get_running_loop(), self._now()
        of_model = await loop.run_in_executor(self._pool, mark, watched.predictor)
        kind = KINDS[context.league_kind]
        cards = {
            account: card(seen, me, kind=kind, model=of_model, since=watched.since, made=now)
            for account, me in watched.basis.asked_by.items()
        }
        store = self._store()

        def keep() -> None:
            for account, one in cards.items():
                if one.picks and account not in self._gone:
                    store.keep(
                        account,
                        context.platform.value,
                        draft_key(context),
                        int(context.season),
                        one,
                        now.date(),
                    )
            counted = next((one for one in cards.values() if one.picks), None)
            # Two people in one ESPN draft are followed apart: counted once all the same.
            once = (context.platform.value, draft_key(context), context.season)
            if counted is not None and once not in self._totalled:
                self._totalled.add(once)
                store.add(counted)

        await asyncio.to_thread(keep)
