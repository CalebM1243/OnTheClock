"""The check that tells a person when a player on their team is ruled out or back (issue
#2106, docs/ALERTS.md): the reads, the waiting and the message. What counts as news is
:mod:`~ontheclock.alerts_push.status_news`.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ontheclock.alerts_push.decide import no_game
from ontheclock.alerts_push.night import NIGHT_FROM, NIGHT_TO
from ontheclock.alerts_push.status_news import (
    FOR_THE_GAME,
    MAX_KEY,
    NO_FILL,
    PLAYING,
    SAID_SECONDS,
    Hold,
    Memory,
    Sighting,
    already_said,
    grade,
    line,
    look,
)
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.lineups.advice import Advice, advise
from ontheclock.lineups.league import LineupWeek
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import EASTERN, Slate

if TYPE_CHECKING:
    from ontheclock.alerts_push.loop import Read

log = logging.getLogger(__name__)

DAYS = frozenset({1, 2, 3, 4, 5})
"""Tuesday to Saturday (Eastern). Sunday and Monday belong to the kickoff alerts."""
CHECK_SECONDS = 1800.0
BEFORE_KICKOFF = timedelta(minutes=90)
FINAL_REPORT = timedelta(hours=48)
"""A tag carried from his last game is about the next one if it is still there this near to
kickoff, after the teams' last injury reports."""
GAME_LASTS = timedelta(hours=4)
OLD_READ = timedelta(days=3)
MAX_NAMED = 5
ONE_TITLE = "Your player's status changed"
MANY_TITLE = "Your players' status changed"
LIVES = timedelta(hours=18)


@dataclass(frozen=True)
class _Found:
    """A rostered player, with the league he was seen in."""

    league: League
    week: LineupWeek
    player: LivePlayer
    sighting: Sighting
    starter: bool
    unsure: bool


@dataclass(frozen=True)
class Hooks:
    """What the alert loop does for this check."""

    read: Callable[[int, League, Slate], Awaitable[Read | None]]
    """The league as this check of the loop reads it; ``None``: nothing for its platform."""
    worked: Callable[[LineupWeek, Slate], Awaitable[LineupWeek]]
    names: Callable[[int], Awaitable[dict[tuple[str, str], str] | None]]
    send: Callable[[int, dict[str, object], datetime], Awaitable[bool]]
    """Sends one message that stops mattering at the time given; ``False``: none got it."""
    link: Callable[[list[League], str], str]


def zone_of(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, KeyError, OSError):
        return EASTERN


def asleep(now: datetime, zone: str) -> bool:
    return not NIGHT_TO <= now.astimezone(zone_of(zone)).hour < NIGHT_FROM


def _seen(league: League, read: Read, now: datetime) -> list[_Found]:
    """The players of a read league; none where there is nothing to say (team out, no
    game, best ball)."""
    week = read.week
    if week is None or week.out or week.best_ball or no_game(week):
        return []
    unsure = read.read_at is not None and now - read.read_at > OLD_READ
    starters = set(week.mine.starters or ())
    found = []
    for pid in (*week.mine.active, *week.mine.ir):
        player = week.players.get(pid)
        if player is None:
            continue
        key = f"{player.name.casefold()}|{player.team or ''}"[:MAX_KEY]
        sighting = Sighting(key, grade(player.injury), player.injury or "")
        found.append(_Found(league, week, player, sighting, pid in starters, unsure))
    return found


class StatusAlerts:
    def __init__(self, store: PushStore, hooks: Hooks, clock: Callable[[], datetime]) -> None:
        self._store = store
        self._hooks = hooks
        self._clock = clock

    async def check(
        self,
        account: int,
        slate: Slate,
        leagues: list[League],
        reads: Mapping[tuple[str, str], Read],
    ) -> None:
        """``reads``: the leagues this check of the loop has read already."""
        now = self._clock()
        wanted = [x for x in leagues if x.wants_status]
        if not wanted:
            if await asyncio.to_thread(self._store.status_memory, account) is not None:
                await asyncio.to_thread(self._store.keep_status_memory, account, None)
            return
        if now.astimezone(EASTERN).weekday() not in DAYS or asleep(now, wanted[0].zone):
            return
        kept = await asyncio.to_thread(self._store.status_memory, account)
        memory = Memory.from_json(kept)
        if memory.season != slate.season:
            memory = Memory(slate.season)
        if now.timestamp() - memory.at < CHECK_SECONDS:
            return
        found, whole = await self._read(account, slate, wanted, reads, now)
        if not found:
            # The look is still counted, or nothing to report on is read on every pass.
            looked = replace(memory, at=now.timestamp())
            await asyncio.to_thread(self._store.keep_status_memory, account, looked.to_json())
            return
        day = now.astimezone(zone_of(wanted[0].zone)).date().isoformat()
        said = await self._recently_said(account, now)
        by_key = {x.sighting.key: x for x in reversed(found)}

        def hold(sighting: Sighting, carried: bool) -> Hold:
            return self._hold(by_key[sighting.key], slate, now, said, carried)

        fresh, news = look(memory, [x.sighting for x in by_key.values()], slate.week, day, hold)
        # A player gone from every team starts again if he comes back.
        known = {k: v for k, v in fresh.known.items() if not whole or k in by_key}
        fresh = replace(fresh, at=now.timestamp(), known=known)
        # Saved before anything goes out, so a restart can't send it twice.
        await asyncio.to_thread(self._store.keep_status_memory, account, fresh.to_json())
        if news and not await self._tell(account, slate, [by_key[s.key] for s in news]):
            await asyncio.to_thread(self._store.keep_status_memory, account, kept)

    async def _read(
        self,
        account: int,
        slate: Slate,
        leagues: list[League],
        reads: Mapping[tuple[str, str], Read],
        now: datetime,
    ) -> tuple[list[_Found], bool]:
        """The players of every league that could be read, Sleeper's first (its status is
        the newest), and whether every league was."""
        found: list[_Found] = []
        whole = True
        for league in sorted(leagues, key=lambda x: x.platform != "sleeper"):
            try:
                read = reads.get((league.platform, league.league_id))
                if read is None:
                    read = await self._hooks.read(account, league, slate)
            except Exception:
                log.exception("phone alerts: a league's status check failed")
                read = None
            if read is None or read.week is None:
                whole = False
                continue
            found += _seen(league, read, now)
        return found, whole

    async def _recently_said(self, account: int, now: datetime) -> list[str]:
        messages = await asyncio.to_thread(self._store.messages, account)
        return [m.body for m in messages if now.timestamp() - m.at <= SAID_SECONDS]

    @staticmethod
    def _hold(found: _Found, slate: Slate, now: datetime, said: list[str], carried: bool) -> Hold:
        kickoff = slate.kickoffs.get(found.player.team or "")
        if kickoff is None:  # a bye, or no team
            return "carry" if carried else "accept"
        if kickoff - BEFORE_KICKOFF <= now < kickoff:
            return "accept"  # the kickoff alert's
        if kickoff <= now < kickoff + GAME_LASTS:
            return "wait"
        over = now >= kickoff + GAME_LASTS
        if over and found.sighting.grade in FOR_THE_GAME:
            return "carry"  # about the game just played
        if carried and now < kickoff - FINAL_REPORT:
            return "carry"
        if already_said(said, found.player.name, found.sighting.grade):
            return "accept"
        return "tell"

    async def _fill(self, found: _Found, slate: Slate, seen: dict[str, Advice]) -> str | None:
        """Who to start instead of a starter who is now worse off, as the Lineup tab says."""
        if not found.starter or found.sighting.grade == PLAYING:
            return None
        key = found.league.league_id
        if key not in seen:
            week = await self._hooks.worked(found.week, slate)
            seen[key] = await asyncio.to_thread(advise, week)
        advice, pid = seen[key], found.player.player_id
        for hole in advice.holes:
            if hole.player == pid:
                return _name(found.week.players, hole.fix.start if hole.fix else None) or NO_FILL
        swap = next((s for s in advice.changes if s.sit == pid), None)
        return None if swap is None else _name(found.week.players, swap.start)

    async def _tell(self, account: int, slate: Slate, news: list[_Found]) -> bool:
        news = sorted(news, key=lambda x: not x.starter)
        now = self._clock()
        names = await self._hooks.names(account) or {}
        advice: dict[str, Advice] = {}
        lines: list[str] = []
        no_fill: list[_Found] = []
        for found in news[:MAX_NAMED]:
            fill = None
            try:
                fill = await self._fill(found, slate, advice)
            except Exception:  # the news goes without a fill-in
                log.exception("phone alerts: a fill-in wasn't worked out")
            if fill == NO_FILL:
                no_fill.append(found)
            kickoff = slate.kickoffs.get(found.player.team or "")
            day = (
                kickoff.astimezone(zone_of(found.league.zone)).strftime("%A")
                if kickoff is not None and kickoff > now
                else ""
            )
            text = line(found.player.name, found.sighting, day, unsure=found.unsure, fill=fill)
            name = names.get((found.league.platform, found.league.league_id))
            lines.append(text if name is None else f"{name}: {text}")
        if len(news) > MAX_NAMED:
            lines.append(f"and {len(news) - MAX_NAMED} more.")
        where = no_fill or news
        message: dict[str, object] = {
            "title": ONE_TITLE if len(news) == 1 else MANY_TITLE,
            "body": "\n".join(lines),
            "url": self._hooks.link([x.league for x in where], "waivers" if no_fill else "lineup"),
            "tag": f"status-{int(now.timestamp())}",
        }
        return await self._hooks.send(account, message, now + LIVES)


def _name(players: Mapping[str, LivePlayer], pid: str | None) -> str | None:
    found = None if pid is None else players.get(pid)
    return None if found is None else found.name
