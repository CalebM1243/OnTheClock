"""The server's alert loop: every five minutes, if a kickoff of the week is 10 to 80
minutes away, read each league that asked and send what :mod:`~ontheclock.alerts_push.decide`
says is due (docs/ALERTS.md).

The numbers read are at most five minutes old whatever the weekday. What was sent is
saved before it goes out, so a restart can't send it twice. One league that fails
doesn't stop the others, every read and every run has a time limit, and no log line
names a league, a person or a player.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from ontheclock.adapters.errors import NotFoundError
from ontheclock.alerts_push.decide import (
    FIRST_MINUTES,
    LAST_MINUTES,
    UNCHECKED_MINUTES,
    alert_for,
)
from ontheclock.alerts_push.store import League, PushStore, Told
from ontheclock.alerts_push.webpush import Delivery, Sender
from ontheclock.lineups.advice import advise
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.live import live_week
from ontheclock.lineups.sleeper import LineupService
from ontheclock.waivers.matchup import Game, GameLines, Slate, WeekLines
from ontheclock.waivers.service import LeagueNotReadyError, WaiverService

log = logging.getLogger(__name__)

INTERVAL_SECONDS = 300.0
FIRST_DELAY_SECONDS = 30.0
RUN_SECONDS = 240.0
READ_SECONDS = 30.0
AT_ONCE = 4
MAX_AGE_SECONDS = 300.0
"""How old this week's projections and injury news may be."""
STALE = timedelta(minutes=10)
"""A read older than this means Sleeper can't be read now."""
MAX_LINES = 12
PLATFORMS = {"sleeper": "Sleeper", "espn": "ESPN"}


@dataclass(frozen=True)
class Read:
    """A league's week as just read, or why it wasn't."""

    week: LineupWeek | None = None
    failed: bool = False
    """``False`` with no week: there is nothing to alert about (season over, team gone)."""
    missing: bool = False
    """ESPN: no read of this NFL week to look at, so the person is told."""
    outdated: bool = False
    """With ``missing``: the extension sent this week's league without the set lineup, so
    opening the league again won't help until it is updated."""
    note: str = ""
    """A last line for any alert from this read (how old an ESPN read is)."""


Reader = Callable[[int, League, Slate], Awaitable[Read]]
"""``(account, league, the week)``."""


class SleeperReader:
    def __init__(
        self,
        waivers: WaiverService,
        lineups: LineupService,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._waivers = waivers
        self._lineups = lineups
        self._clock = clock

    async def __call__(self, account: int, league: League, slate: Slate) -> Read:
        try:
            async with asyncio.timeout(READ_SECONDS):
                _, read_at = await self._waivers.week_rows(
                    str(slate.season), slate.week, max_age=MAX_AGE_SECONDS
                )
                if self._clock() - read_at > STALE:
                    return Read(failed=True)
                week = await self._lineups.week(league.league_id, league.username)
        except (LeagueNotReadyError, NotFoundError):
            return Read()
        except Exception as exc:
            log.warning("phone alerts: a league wasn't read (%s)", type(exc).__name__)
            return Read(failed=True)
        if (week.season, week.week) != (slate.season, slate.week):
            return Read(failed=True)
        return Read(week)


@dataclass(frozen=True)
class _Due:
    """One league's part of a notification, and how to take back its record."""

    league: League
    kickoff: datetime
    lines: tuple[str, ...]
    told: Told
    before: Told
    warned: bool = False
    """The once-a-week "open it on ESPN", to take back if it doesn't get out."""


def _nfl_teams(week: LineupWeek) -> tuple[str, ...]:
    found = (week.players.get(p) for p in week.mine.active)
    return tuple(sorted({p.team for p in found if p is not None and p.team is not None}))


def _games(slate: Slate, now: datetime) -> WeekLines:
    """The slate as :func:`~ontheclock.lineups.live.live_week` reads it (no lines)."""
    return WeekLines({t: Game(None, None, True, k) for t, k in slate.kickoffs.items()}, now)


def due_kickoffs(slate: Slate, now: datetime) -> list[datetime]:
    return sorted(
        k
        for k in set(slate.kickoffs.values())
        if timedelta(minutes=LAST_MINUTES) <= k - now <= timedelta(minutes=FIRST_MINUTES)
    )


class AlertLoop:
    def __init__(
        self,
        store: PushStore,
        sender: Sender,
        lines: GameLines,
        readers: dict[str, Reader],
        *,
        active: Callable[[int], bool],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """``active``: whether the account may still use the server."""
        self.store = store
        self.sender = sender
        self.lines = lines
        self.readers = readers
        self.active = active
        self.clock = clock

    async def tick(self) -> None:
        now = self.clock()
        slate = await self.lines.upcoming()
        if slate is None or not due_kickoffs(slate, now):
            return
        slot = asyncio.Semaphore(AT_ONCE)

        async def account(account_id: int) -> None:
            async with slot:
                try:
                    await self._account(account_id, slate)
                except Exception:
                    log.exception("phone alerts: an account's check failed")

        accounts = await asyncio.to_thread(self.store.listening)
        async with asyncio.timeout(RUN_SECONDS):
            await asyncio.gather(*(account(a) for a in accounts if self.active(a)))

    async def _account(self, account: int, slate: Slate) -> None:
        due: list[_Due] = []
        for league in await asyncio.to_thread(self.store.leagues, account):
            reader = self.readers.get(league.platform)
            if reader is None:
                continue
            try:
                read = await reader(account, league, slate)
                due += await self._league(account, league, read, slate)
            except Exception:
                log.exception("phone alerts: a league's check failed")
        if due:
            await self._send(account, due)

    async def _league(self, account: int, league: League, read: Read, slate: Slate) -> list[_Due]:
        if read.missing:
            return self._missing(league, slate, read.outdated)
        if read.week is None:
            return await self._unread(account, league, slate) if read.failed else []
        now = self.clock()
        teams = _nfl_teams(read.week)
        if (teams, slate.week) != (league.teams, league.week):
            league = replace(league, teams=teams, week=slate.week)
            await asyncio.to_thread(self.store.remember, account, league)
        week = live_week(read.week, _games(slate, now), now)
        advice = await asyncio.to_thread(advise, week)
        out: list[_Due] = []
        for kickoff in due_kickoffs(slate, now):
            at = kickoff.timestamp()
            told = await asyncio.to_thread(self.store.told, account, league, at)
            minutes = (kickoff - now).total_seconds() / 60.0
            alert = alert_for(week, advice, slate.kickoffs, kickoff, minutes, told)
            if alert is not None:
                lines = (*alert.lines, read.note) if read.note else alert.lines
                out.append(_Due(league, kickoff, lines, alert.told, told))
            elif not told.checked:
                seen = replace(told, checked=True)
                await asyncio.to_thread(self.store.tell, account, league, at, seen)
        return out

    def _missing(self, league: League, slate: Slate, outdated: bool) -> list[_Due]:
        """Once a week, before the first kickoff that matters: nothing was checked."""
        stamp = slate.season * 100 + slate.week
        if league.warned == stamp:
            return []
        for kickoff in due_kickoffs(slate, self.clock()):
            # Who played for this team last time says which kickoffs matter.
            if league.teams and not any(slate.kickoffs.get(t) == kickoff for t in league.teams):
                continue
            name = PLATFORMS.get(league.platform, league.platform)
            line = f"Couldn't check your {name} lineup, open the league on {name}."
            if outdated:
                line = (
                    f"Couldn't check your {name} lineup. Update the OnTheClock extension, "
                    f"then open the league on {name}."
                )
            told = Told()
            return [_Due(replace(league, warned=stamp), kickoff, (line,), told, told, warned=True)]
        return []

    async def _unread(self, account: int, league: League, slate: Slate) -> list[_Due]:
        """One "couldn't check" for a kickoff that is close and was never looked at."""
        now = self.clock()
        out: list[_Due] = []
        for kickoff in due_kickoffs(slate, now):
            if kickoff - now > timedelta(minutes=UNCHECKED_MINUTES):
                continue
            # Another week's players say nothing about this week's kickoffs.
            mine = league.teams if league.week == slate.week else ()
            if mine and not any(slate.kickoffs.get(t) == kickoff for t in mine):
                continue
            told = await asyncio.to_thread(self.store.told, account, league, kickoff.timestamp())
            if told.checked or told.count:
                continue
            name = PLATFORMS.get(league.platform, league.platform)
            line = f"Couldn't check your {name} lineup. Look before kickoff."
            out.append(_Due(league, kickoff, (line,), Told(1, told.out, False), told))
        return out

    async def _send(self, account: int, due: list[_Due]) -> None:
        """One notification for everything due, saved before it goes."""
        for item in due:
            if item.warned:
                await asyncio.to_thread(self.store.remember, account, item.league)
            else:
                await asyncio.to_thread(
                    self.store.tell, account, item.league, item.kickoff.timestamp(), item.told
                )
        now = self.clock()
        first = min(due, key=lambda d: d.kickoff)
        minutes = max(1, round((first.kickoff - now).total_seconds() / 60.0))
        lines = list(dict.fromkeys(line for item in due for line in item.lines))
        if len(lines) > MAX_LINES:
            lines = [*lines[: MAX_LINES - 1], "More in your lineup."]
        payload = json.dumps(
            {
                "title": f"Kickoff in {minutes} min",
                "body": "\n".join(lines),
                "url": _link(first.league),
                "tag": f"kickoff-{int(first.kickoff.timestamp())}-{first.told.count}",
            }
        ).encode()
        ttl = max(60, int((first.kickoff - now).total_seconds()))
        outcomes = []
        for device in await asyncio.to_thread(self.store.devices, account):
            outcome = await self.sender.send(device, payload, ttl=ttl)
            outcomes.append(outcome)
            if outcome is Delivery.GONE:
                await asyncio.to_thread(self.store.remove, account, device.endpoint)
        if outcomes and Delivery.SENT not in outcomes and Delivery.FAILED in outcomes:
            # Nothing got through: leave it due, so the next check tries again.
            for item in due:
                if item.warned:
                    unwarned = replace(item.league, warned=0)
                    await asyncio.to_thread(self.store.remember, account, unwarned)
                else:
                    await asyncio.to_thread(
                        self.store.tell,
                        account,
                        item.league,
                        item.kickoff.timestamp(),
                        item.before,
                    )

    async def run(self) -> None:
        await asyncio.sleep(FIRST_DELAY_SECONDS)
        loop = asyncio.get_running_loop()
        while True:
            started = loop.time()
            try:
                await self.tick()
            except Exception:  # a bug or a slow run must not end the loop for the season
                log.exception("phone alerts: a run failed")
            await asyncio.sleep(max(1.0, INTERVAL_SECONDS - (loop.time() - started)))


def _link(league: League) -> str:
    """What a tap opens: the league's Lineup tab (clients/src/league/deep-link.ts)."""
    path = f"/app/league/#lineup/{league.platform}/{quote(league.league_id, safe='')}"
    return f"{path}/{quote(league.username, safe='')}" if league.username else path


@contextlib.asynccontextmanager
async def running(loop: AlertLoop | None) -> AsyncIterator[None]:
    """Runs ``loop`` in the background while open (nothing if it is ``None``)."""
    if loop is None:
        yield
        return
    task = asyncio.create_task(loop.run(), name="phone-alerts")
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
