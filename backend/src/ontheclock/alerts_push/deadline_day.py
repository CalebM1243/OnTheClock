"""The message before a league's trade deadline (docs/ALERTS.md): two days before, from
noon the person's time, for a league with the waiver messages on.

Sleeper names a week and ESPN a moment, read by the functions the Trades page uses
(:func:`~ontheclock.trades.sleeper.deadline_week`,
:func:`~ontheclock.trades.espn.deadline_at`), so both say the same. Which deadline was
told is saved with the league before the message goes out, so a restart can't send it
twice; only another deadline is told again. No log line names a league or a person.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Protocol

from ontheclock.adapters.fair import alert_turn, for_alerts
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.seasons import to_int
from ontheclock.alerts_push import kept_messages
from ontheclock.alerts_push.all_leagues import NOT_PLAYING
from ontheclock.alerts_push.espn import KeptReader
from ontheclock.alerts_push.loop import PLATFORMS, NotYetError, clock_text, in_zone, open_link
from ontheclock.alerts_push.names import clean_title
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.turns import Turns
from ontheclock.alerts_push.webpush import Delivery, Sender
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.trades.deadline import EASTERN
from ontheclock.trades.espn import deadline_at
from ontheclock.trades.sleeper import deadline_week
from ontheclock.waivers import elimination, elimination_sleeper
from ontheclock.waivers.espn import EspnWaiverSnapshot, season_ended
from ontheclock.waivers.matchup import Slate
from ontheclock.waivers.season_end import final_week
from ontheclock.waivers.service import season_weeks

log = logging.getLogger(__name__)

DAYS_BEFORE = 2
FIRST_HOUR = 12
"""The first message goes out from noon ..."""
FROM_HOUR, TO_HOUR = 9, 21
"""... and one that is late (the switch just turned on, a deadline moved closer, the server
down) at these hours of the days after."""
LOOK_AGAIN = {
    "sleeper": timedelta(hours=3),
    "espn": timedelta(days=1),
    "yahoo": timedelta(hours=1),
}
"""How long after a read a league may be read again. Sleeper is asked only in the days a
message could be due; an ESPN read is also opened again when its deadline comes due. A
Yahoo answer is kept a day in memory (:mod:`~ontheclock.alerts_push.yahoo`), so looking
again costs no call."""
TOO_LATE = timedelta(hours=1)
READ_SECONDS = 25.0
RUN_SECONDS = 120.0
SPREAD_CHECKS = 12
READS_A_CHECK = 10
"""A check starts no more accounts once it has asked Sleeper this often, or for a twelfth
of the leagues if that is more; the next goes on from there. After a restart every league
is due at once: read in one go, they would hold up the pages people open that minute."""


@dataclass(frozen=True)
class Deadline:
    closes: datetime
    """ESPN: the moment. Sleeper: the kickoff of the last game trades stay open through."""
    mark: str
    """Which deadline this is, to tell a moved one from one already told. Sleeper's holds
    the week, not the kickoff, so a game that moves doesn't count."""
    week: int | None = None
    """Sleeper: the week it is given as."""
    name: str = field(default="", repr=False)
    """The league's name, when the read has it."""
    dated: bool = False
    """Yahoo: it names a day and no time."""


def day_of(closes: datetime, zone: str, dated: bool) -> datetime:
    """``closes`` as the message names it: the person's time, or, where the site gives only
    a day (``dated``), the East's, in which that day was made a moment."""
    return closes.astimezone(EASTERN) if dated else in_zone(closes, zone)[0]


class Schedule(Protocol):
    async def upcoming(self) -> Slate | None: ...


DeadlineReader = Callable[[int, League, Slate], Awaitable[Deadline | None]]
"""``(account, league, the week)``: ``None`` when there is nothing to tell. Raises when the
league can't be read: the next check tries again."""


def first_time(closes: datetime, zone: str, dated: bool = False) -> datetime:
    """Noon the person's time, two days before ``closes``."""
    here, _ = in_zone(closes, zone)
    day = day_of(closes, zone, dated).date() - timedelta(days=DAYS_BEFORE)
    return datetime.combine(day, time(FIRST_HOUR), tzinfo=here.tzinfo)


def by_day(now: datetime, zone: str) -> bool:
    return FROM_HOUR <= in_zone(now, zone)[0].hour < TO_HOUR


def is_time(now: datetime, closes: datetime, zone: str, dated: bool = False) -> bool:
    """Whether the message may go out: from :func:`first_time`, by day, while there is
    still time to trade."""
    return closes - now >= TOO_LATE and by_day(now, zone) and now >= first_time(closes, zone, dated)


def title(due: list[tuple[League, Deadline]]) -> str:
    """ "Trades close Saturday": the day, never "tomorrow" (it may be read later). "Trades
    close soon" for leagues that close on different days."""
    days = {f"{day_of(found.closes, league.zone, found.dated):%A}" for league, found in due}
    return f"Trades close {days.pop() if len(days) == 1 else 'soon'}"


def line(name: str, deadline: Deadline, zone: str) -> str:
    """ "Alpha: Saturday, December 4 at 11:00 AM.", with the Trades page's dates."""
    local, label = in_zone(deadline.closes, zone)
    if deadline.week is not None:
        return f"{name}: {local:%A}, after the last game of week {deadline.week}."
    if deadline.dated:
        day = day_of(deadline.closes, zone, True)
        return f"{name}: {day:%A}, {day:%B} {day.day}."
    return f"{name}: {local:%A}, {local:%B} {local.day} at {clock_text(local)}{label}."


class SleeperDeadlines:
    """Sleeper's deadline, from the league's own settings (one small read). It is this
    week's or nothing: the message goes out within days of the week's last game."""

    def __init__(self, client: SleeperClient) -> None:
        self._client = client

    @for_alerts
    async def __call__(self, account: int, league: League, slate: Slate) -> Deadline | None:
        closes = max(slate.kickoffs.values(), default=None)
        if closes is None:
            return None
        raw = await self._client.get_raw(f"/league/{league.league_id}")
        if not isinstance(raw, dict):
            return None
        if raw.get("season") != str(slate.season) or raw.get("status") in NOT_PLAYING:
            return None
        settings = finite_numbers(raw.get("settings"))
        if elimination_sleeper.is_guillotine(raw):
            return None
        if settings.get("best_ball") and settings.get("type", 0) == 0:
            return None  # no moves are made in a one-season best ball league
        week = deadline_week(settings)
        regular, _, playoffs = season_weeks(settings, to_int(raw.get("total_rosters")) or 0)
        if week != slate.week or week > final_week(regular, playoffs):
            return None
        name = raw.get("name")
        return Deadline(
            closes,
            f"{slate.season}-week-{week}",
            week,
            clean_title(name) if isinstance(name, str) else "",
        )


def espn_deadlines(kept: KeptReader) -> DeadlineReader:
    """ESPN's deadline, from the league as the extension last sent it this season."""

    async def read(account: int, league: League, slate: Slate) -> Deadline | None:
        found = await kept(account, league.league_id)
        if found is None or found.season != slate.season:
            return None
        snapshot = found.snapshot
        if snapshot is None:
            if not found.upload:
                return None
            snapshot = EspnWaiverSnapshot.model_validate_json(found.sent())
        closes = deadline_at(snapshot)
        if closes is None or elimination.is_guillotine(snapshot):
            return None
        last_game = max(slate.kickoffs.values(), default=None)
        final = snapshot.final_scoring_period == slate.week
        if season_ended(snapshot, slate.week) or (
            final and last_game is not None and closes > last_game
        ):
            return None  # it closes after the league's last week
        return Deadline(closes, f"{slate.season}-at-{int(closes.timestamp()) // 60}")

    return read


class DeadlineAlerts:
    def __init__(
        self,
        store: PushStore,
        sender: Sender,
        lines: Schedule,
        readers: dict[str, DeadlineReader],
        *,
        active: Callable[[int], bool],
        delivered: Callable[[int], None] | None = None,
    ) -> None:
        """``delivered``: told the account each time a message reaches a phone."""
        self.store = store
        self.sender = sender
        self.lines = lines
        self.readers = readers
        self.active = active
        self.delivered = delivered
        self._turns = Turns()
        self._next: dict[tuple[int, str, str], datetime] = {}
        """When each league read lately may be read again (:data:`LOOK_AGAIN`). Forgotten
        by a restart, which only costs a read."""
        self._asked = 0
        """Sleeper reads begun in this check."""

    async def tick(self, now: datetime) -> None:
        slate: Slate | None = None
        looked = False
        self._next = {key: at for key, at in self._next.items() if at > now}
        # The limit is on starting an account and on the reads, never on a send: a message
        # cut off after its mark was saved would be lost for the season.
        clock = asyncio.get_running_loop()
        end = clock.time() + RUN_SECONDS
        accounts = await asyncio.to_thread(self.store.listening)
        self._asked = 0
        watched = await asyncio.to_thread(self.store.leagues_watched)
        most = max(READS_A_CHECK, math.ceil(watched / SPREAD_CHECKS))
        for account in self._turns.order(accounts):
            if self._asked >= most:
                return
            if clock.time() >= end:
                log.warning("phone alerts: the trade deadlines ran out of time")
                return
            self._turns.begun(account)
            try:
                if not self.active(account):
                    continue
                wanted = [
                    x
                    for x in await asyncio.to_thread(self.store.leagues, account)
                    if x.wants_waivers
                    and x.platform in self.readers
                    and by_day(now, x.zone)
                    and (account, x.platform, x.league_id) not in self._next
                ]
                if not wanted:
                    continue
                if not looked:
                    async with asyncio.timeout_at(end):
                        slate, looked = await self.lines.upcoming(), True
                if slate is not None:
                    with alert_turn(account):
                        await self._account(account, wanted, slate, now, end)
            except Exception:
                log.exception("phone alerts: an account's trade deadlines failed")

    async def _account(
        self, account: int, leagues: list[League], slate: Slate, now: datetime, end: float
    ) -> None:
        """``end``: when reads stop, on the event loop's clock."""
        last_game = max(slate.kickoffs.values(), default=None)
        due: list[tuple[League, Deadline]] = []
        for league in leagues:
            key = (account, league.platform, league.league_id)
            if league.platform == "sleeper" and (
                last_game is None or not is_time(now, last_game, league.zone)
            ):
                continue  # Sleeper isn't asked until this week's deadline would be due
            self._asked += league.platform == "sleeper"
            try:
                clock = asyncio.get_running_loop()
                async with asyncio.timeout_at(min(clock.time() + READ_SECONDS, end)):
                    found = await self.readers[league.platform](account, league, slate)
            except NotYetError:
                continue
            except Exception as exc:  # the next check tries again
                log.warning("phone alerts: a trade deadline wasn't read (%s)", type(exc).__name__)
                continue
            self._next[key] = now + LOOK_AGAIN[league.platform]
            if found is None or found.mark == league.deadline:
                continue
            if is_time(now, found.closes, league.zone, found.dated):
                due.append((league, found))
            elif (first := first_time(found.closes, league.zone, found.dated)) > now:
                self._next[key] = min(self._next[key], first)
        # Saved first; only a league whose switch is still on is said.
        kept = [
            (league, found)
            for league, found in due
            if await asyncio.to_thread(self.store.mark_deadline, account, league, found.mark)
        ]
        if kept:
            await self._deliver(account, kept, now)

    async def _deliver(
        self, account: int, due: list[tuple[League, Deadline]], now: datetime
    ) -> None:
        due = sorted(due, key=lambda pair: pair[1].closes)  # the soonest first
        lines = [
            line(
                found.name or league.title or f"{PLATFORMS.get(league.platform)} league",
                found,
                league.zone,
            )
            for league, found in due
        ]
        first = due[0][1].closes
        message = {
            "title": title(due),
            "body": "\n".join(lines),
            "url": open_link([x for x, _ in due], "trade"),
            "tag": f"deadline-{int(now.timestamp())}",
            # On the screen until the last deadline it names has passed.
            "until": int(due[-1][1].closes.timestamp()),
        }
        payload = json.dumps(message, ensure_ascii=False).encode()
        ttl = int((first - now).total_seconds())
        outcomes = []
        for device in await asyncio.to_thread(self.store.devices, account):
            outcome = await self.sender.send(device, payload, ttl=ttl)
            outcomes.append(outcome)
            if outcome is Delivery.GONE:
                await asyncio.to_thread(self.store.drop_gone, account, device.endpoint)
        await kept_messages.keep(
            self.store,
            account,
            message,
            sent=Delivery.SENT in outcomes,
            about=[
                f"deadline:{self.store.tag_of(x.platform, x.league_id)}:{found.mark}"
                for x, found in due
            ],
            yahoo=any(x.platform == "yahoo" for x, _ in due),
        )
        if Delivery.SENT in outcomes and self.delivered is not None:
            await asyncio.to_thread(self.delivered, account)
        if outcomes and Delivery.SENT not in outcomes and Delivery.FAILED in outcomes:
            # Nothing got through: leave it due, so the next check tries again.
            for league, _ in due:
                self._next.pop((account, league.platform, league.league_id), None)
                await asyncio.to_thread(self.store.mark_deadline, account, league, league.deadline)
