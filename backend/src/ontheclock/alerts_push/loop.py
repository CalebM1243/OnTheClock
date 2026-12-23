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
import unicodedata
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from ontheclock.adapters.errors import NotFoundError
from ontheclock.alerts_push.decide import (
    FIRST_MINUTES,
    LAST_MINUTES,
    SATURDAY_TITLE,
    UNCHECKED_MINUTES,
    alert_for,
    saturday_lines,
    told_keys,
)
from ontheclock.alerts_push.store import League, PushStore, Told
from ontheclock.alerts_push.sunday import (
    UNCHECKED,
    LateLook,
    late_look,
    saturday_look,
    sunday_kickoff,
    waiver_lines,
)
from ontheclock.alerts_push.sunday import (
    UNCHECKED_MINUTES as WAIVERS_UNCHECKED_MINUTES,
)
from ontheclock.alerts_push.webpush import Delivery, Sender
from ontheclock.api.waivers import WaiverAdvice, streamed
from ontheclock.domain.enums import Position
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
SENT_SPAN = timedelta(hours=2)
"""A swap already sent for a kickoff still ahead and at most this far away isn't sent
again for another (one still ahead but within the last 10 minutes isn't due, and a swap
is only named from 45 minutes before)."""
SAID = "said"
"""In a Sunday waiver alert's record: "open your league on ESPN" was sent, and the moves
are still owed once ESPN has been read again."""
MAX_LINES = 12
PLATFORMS = {"sleeper": "Sleeper", "espn": "ESPN"}
WAIVER_MARK = 0.5
"""Added to a kickoff to keep what was sent about waivers apart from the lineup's."""
LATE_MARK = 0.25
"""Added to the end of a late look's window to keep what was sent apart from the
noon alert's and from the other late looks'."""
SATURDAY_MARK = 0.75
"""Added to the first Sunday kickoff to keep what the Saturday evening message sent apart
from every kickoff's alert, the waiver alert (:data:`WAIVER_MARK`) and the late looks."""
LEFT_OUT = frozenset({Position.K, Position.DEF})
"""The late looks add no kicker or defense (issue #747)."""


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


@dataclass(frozen=True)
class WaiverRead:
    """The Waivers tab's answer for a league as just read, or why there isn't one."""

    advice: WaiverAdvice | None = None
    failed: bool = False
    say: str = ""
    """One line to send in place of any moves (ESPN: the league must be opened)."""
    note: str = ""
    """A last line for any moves named (how old an ESPN read is)."""


WaiverReader = Callable[[int, League, Slate], Awaitable[WaiverRead]]


class SleeperWaiverReader:
    def __init__(
        self,
        waivers: WaiverService,
        lines: GameLines,
        owner: Callable[[int], bool] = lambda _: False,
    ) -> None:
        """``owner``: whether the account is the server's owner (as for the page)."""
        self._waivers = waivers
        self._lines = lines
        self._owner = owner

    async def __call__(self, account: int, league: League, slate: Slate) -> WaiverRead:
        return await self._read(account, league, slate, frozenset())

    async def _read(
        self, account: int, league: League, slate: Slate, leave_out: frozenset[Position]
    ) -> WaiverRead:
        try:
            async with asyncio.timeout(READ_SECONDS):
                live = await self._waivers.advice(
                    league.league_id,
                    league.username,
                    lines=self._lines,
                    owner=self._owner(account),
                    leave_out=leave_out,
                )
                advice = await streamed(live, self._lines, live.guillotine)
        except (LeagueNotReadyError, NotFoundError):
            return WaiverRead()
        except Exception as exc:
            log.warning("phone alerts: a league's waivers weren't read (%s)", type(exc).__name__)
            return WaiverRead(failed=True)
        read_at = advice.projections_at
        stale = read_at is not None and self._lines.now() - read_at > STALE
        if advice.week != slate.week or stale:
            return WaiverRead(failed=True)
        return WaiverRead(advice)

    async def late(self, account: int, league: League, slate: Slate) -> WaiverRead:
        """The answer for a late look: only where the tab uses the lower floor, with no
        kicker or defense added (left out before the moves are picked) and no defense
        swap. A league that doesn't qualify has nothing to say."""
        read = await self._read(account, league, slate, LEFT_OUT)
        advice = read.advice
        if advice is None:
            return read
        if not advice.small_moves:
            return WaiverRead()
        return WaiverRead(advice.model_copy(update={"streams": []}))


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
    reminder: bool = False
    """Only a reminder."""


JOINER = "\u200d"
"""Joins the parts of one emoji (a family, a flag); kept, though it is a control-like mark."""
TITLE_CHARS = 40
"""A league's name is other people's text: this many characters at most."""


def clean_title(raw: str) -> str:
    """A league name safe to put in a notification: no line breaks or control characters,
    spaces collapsed, cut at :data:`TITLE_CHARS`."""
    kept = "".join(
        " " if (unicodedata.category(c).startswith("C") and c != JOINER) or c.isspace() else c
        for c in raw
    )
    return " ".join(kept.split())[:TITLE_CHARS].strip()


def _key(league: League) -> tuple[str, str]:
    return (league.platform, league.league_id)


def _compose(due: list[_Due], names: dict[tuple[str, str], str] | None, more: str) -> list[str]:
    """The lines of one notification. With one league on, equal lines are merged and the
    rest is as it always was. With two or more, each league's lines come after its name;
    equal lines merge only inside one league, and the limit counts the names too and never
    ends on one."""
    if names is None:
        lines = list(dict.fromkeys(line for item in due for line in item.lines))
        if len(lines) > MAX_LINES:
            lines = [*lines[: MAX_LINES - 1], more]
        return lines
    blocks: dict[tuple[str, str], list[str]] = {}
    for item in due:
        blocks.setdefault(_key(item.league), []).extend(item.lines)
    rows: list[tuple[str, bool]] = []
    for key, block in blocks.items():
        rows.append((f"{names.get(key, 'League')}:", True))
        rows += [(line, False) for line in dict.fromkeys(block)]
    if len(rows) > MAX_LINES:
        rows = rows[: MAX_LINES - 1]
        while rows and rows[-1][1]:
            rows.pop()
        rows.append((more, False))
    return [text for text, _ in rows]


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
        waiver_readers: dict[str, WaiverReader] | None = None,
        late_readers: dict[str, WaiverReader] | None = None,
        reminders: bool = True,
    ) -> None:
        """``active``: whether the account may still use the server. ``late_readers``: the
        reads for the late Sunday and Monday looks (Sleeper only). ``reminders``: the one
        reminder for a change not made (Sleeper only, docs/ALERTS.md)."""
        self.store = store
        self.sender = sender
        self.lines = lines
        self.readers = readers
        self.waiver_readers = waiver_readers or {}
        self.late_readers = late_readers or {}
        self.active = active
        self.clock = clock
        self.reminders = reminders

    async def tick(self) -> None:
        now = self.clock()
        slate = await self.lines.upcoming()
        if slate is None or not (
            due_kickoffs(slate, now) or late_look(slate, now) or saturday_look(slate, now)
        ):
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
        leagues = await asyncio.to_thread(self.store.leagues, account)
        for league in leagues:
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
        await self._saturday(account, slate, {line for item in due for line in item.lines})
        await self._waivers(account, slate)
        await self._late_waivers(account, slate)

    async def _names(self, account: int) -> dict[tuple[str, str], str] | None:
        """What to call each league in a notification, or ``None`` when the account has
        only one league on (nothing to tell apart). The last name read is kept with the
        league; with none, "Sleeper league"; equal names get their place in the list."""
        leagues = [
            league
            for league in await asyncio.to_thread(self.store.leagues, account)
            if league.platform in self.readers
        ]
        if len(leagues) < 2:
            return None
        base = [
            league.title or f"{PLATFORMS.get(league.platform, league.platform)} league"
            for league in leagues
        ]
        taken = {name for name in base if base.count(name) == 1}
        places: dict[str, int] = {}
        names: dict[tuple[str, str], str] = {}
        for league, name in zip(leagues, base, strict=True):
            if base.count(name) == 1:
                names[_key(league)] = name
                continue
            # Equal names get their place, skipping a number that is another league's name.
            while True:
                places[name] = places.get(name, 0) + 1
                numbered = f"{name} {places[name]}"
                if numbered not in taken:
                    break
            taken.add(numbered)
            names[_key(league)] = numbered
        return names

    async def _saturday(self, account: int, slate: Slate, said: set[str]) -> None:
        """The Saturday evening message: once a week, every open change on each league's
        Lineup tab, all leagues in one notification. What a kickoff alert just said at this
        check (``said``) isn't repeated. It never marks anything told for a Sunday kickoff:
        a change still open then is alerted as usual. A league that can't be read is
        tried again at the next check, until the window ends."""
        look = saturday_look(slate, self.clock())
        if look is None:
            return
        mark = look.kickoff.timestamp() + SATURDAY_MARK
        due: list[_Due] = []
        for league in await asyncio.to_thread(self.store.leagues, account):
            reader = self.readers.get(league.platform)
            if reader is None:
                continue
            told = await asyncio.to_thread(self.store.told, account, league, mark)
            if told.count:
                continue
            try:
                read = await reader(account, league, slate)
                if read.week is None:  # ESPN with no read of this week: its own message
                    continue
                now = self.clock()
                week = live_week(read.week, _games(slate, now), now)
                advice = await asyncio.to_thread(advise, week)
                lines = [x for x in saturday_lines(week, advice, slate.kickoffs) if x not in said]
            except Exception:
                log.exception("phone alerts: a league's Saturday check failed")
                continue
            done = Told(1, checked=True)
            if lines:
                lines = [*lines, read.note] if read.note else lines
                due.append(_Due(league, look.kickoff, tuple(lines), done, told))
            else:
                await asyncio.to_thread(self.store.tell, account, league, mark, done)
        if due:
            await self._send_saturday(account, due)

    async def _send_saturday(self, account: int, due: list[_Due]) -> None:
        kickoff = due[0].kickoff
        lines = _compose(due, await self._names(account), "More in your lineup.")
        await self._remember(account, due, SATURDAY_MARK)
        await self._deliver(
            account,
            due,
            {
                "title": SATURDAY_TITLE,
                "body": "\n".join(lines),
                "url": _link(due[0].league, "lineup"),
                "tag": f"saturday-{int(kickoff.timestamp())}",
            },
            kickoff,
            SATURDAY_MARK,
        )

    async def _waivers(self, account: int, slate: Slate) -> None:
        """The Sunday waiver alert: each league is looked at once, and all with
        something to do share one notification."""
        kickoff = sunday_kickoff(slate, self.clock())
        if kickoff is None:
            return
        mark = kickoff.timestamp() + WAIVER_MARK
        due: list[_Due] = []
        # Read again: the lineup check may have saved what it read of each league.
        for league in await asyncio.to_thread(self.store.leagues, account):
            reader = self.waiver_readers.get(league.platform)
            if not league.waivers or reader is None:
                continue
            told = await asyncio.to_thread(self.store.told, account, league, mark)
            if told.count:
                continue
            try:
                read = await reader(account, league, slate)
                lines = [] if read.advice is None else waiver_lines(read.advice)
                if lines and read.note:
                    lines.append(read.note)
                if read.say:
                    if SAID in told.out:
                        continue  # "open your league" was sent; wait for the fresh read
                    lines = [read.say]
            except Exception:
                log.exception("phone alerts: a league's waiver check failed")
                continue
            if read.failed:
                if kickoff - self.clock() > timedelta(minutes=WAIVERS_UNCHECKED_MINUTES):
                    continue
                lines = [UNCHECKED]
            # "Open your league" doesn't use up the alert: once he has, the moves follow.
            done = Told(0, frozenset({SAID}), True) if read.say else Told(1, checked=True)
            if lines:
                due.append(_Due(league, kickoff, tuple(lines), done, told))
            else:
                await asyncio.to_thread(self.store.tell, account, league, mark, done)
        if due:
            await self._send_waivers(account, due)

    async def _late_waivers(self, account: int, slate: Slate) -> None:
        """The three late looks (Sunday 3:45 PM and 7:30 PM, Monday 7 PM Eastern): each
        league is read once per look and all with a move share one notification. A look
        with nothing to say is silent, and one that couldn't be read is tried again at the
        next check; it never says it couldn't look."""
        look = late_look(slate, self.clock())
        if look is None:
            return
        due: list[_Due] = []
        for league in await asyncio.to_thread(self.store.leagues, account):
            reader = self.late_readers.get(league.platform)
            if not league.waivers or reader is None:
                continue
            told = await asyncio.to_thread(self.store.told, account, league, self._late_at(look))
            if told.count:
                continue
            try:
                read = await reader(account, league, slate)
                lines = [] if read.advice is None else waiver_lines(read.advice)
            except Exception:
                log.exception("phone alerts: a league's late waiver check failed")
                continue
            if read.failed:
                continue
            done = Told(1, checked=True)
            if lines:
                due.append(_Due(league, look.end, tuple(lines), done, told))
            else:
                await asyncio.to_thread(self.store.tell, account, league, self._late_at(look), done)
        if due:
            await self._send_waivers(account, due, look)

    @staticmethod
    def _late_at(look: LateLook) -> float:
        return look.end.timestamp() + LATE_MARK

    async def _send_waivers(
        self, account: int, due: list[_Due], look: LateLook | None = None
    ) -> None:
        kickoff = due[0].kickoff
        mark = WAIVER_MARK if look is None else LATE_MARK
        lines = _compose(due, await self._names(account), "More on your Waivers tab.")
        await self._remember(account, due, mark)
        await self._deliver(
            account,
            due,
            {
                "title": "Waivers before kickoff" if look is None else look.title,
                "body": "\n".join(lines),
                "url": _link(due[0].league, "waivers"),
                "tag": f"waivers-{int(kickoff.timestamp())}-{int(self.clock().timestamp())}",
            },
            kickoff,
            mark,
        )

    async def _league(self, account: int, league: League, read: Read, slate: Slate) -> list[_Due]:
        if read.missing:
            return self._missing(league, slate, read.outdated)
        if read.week is None:
            return await self._unread(account, league, slate) if read.failed else []
        now = self.clock()
        teams = _nfl_teams(read.week)
        title = clean_title(
            read.week.league_name or (read.week.mine.label if league.platform == "espn" else "")
        )
        if (teams, slate.week, title or league.title) != (league.teams, league.week, league.title):
            league = replace(league, teams=teams, week=slate.week, title=title or league.title)
            await asyncio.to_thread(self.store.remember, account, league)
        week = live_week(read.week, _games(slate, now), now)
        advice = await asyncio.to_thread(advise, week)
        out: list[_Due] = []
        due = due_kickoffs(slate, now)
        # What was already sent for a nearby kickoff (4:05 and 4:25 PM, say): a swap that
        # spans both can only be made before the first, so it is pushed once, not each.
        sent: frozenset[str] = frozenset()
        for near in sorted(set(slate.kickoffs.values())):
            if not timedelta(0) < near - now <= SENT_SPAN:
                continue
            before = await asyncio.to_thread(self.store.told, account, league, near.timestamp())
            sent |= told_keys(before)
        for kickoff in due:
            at = kickoff.timestamp()
            told = await asyncio.to_thread(self.store.told, account, league, at)
            minutes = (kickoff - now).total_seconds() / 60.0
            alert = alert_for(
                week,
                advice,
                slate.kickoffs,
                kickoff,
                minutes,
                told,
                sent,
                remind=self.reminders and league.platform == "sleeper",
            )
            if alert is not None:
                sent |= told_keys(alert.told)
                lines = (*alert.lines, read.note) if read.note else alert.lines
                out.append(
                    _Due(league, kickoff, lines, alert.told, told, reminder=alert.reminder_only)
                )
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
        """One notification for everything due at kickoffs, saved before it goes."""
        await self._remember(account, due)
        now = self.clock()
        first = min(due, key=lambda d: d.kickoff)
        minutes = max(1, round((first.kickoff - now).total_seconds() / 60.0))
        lines = _compose(due, await self._names(account), "More in your lineup.")
        await self._deliver(
            account,
            due,
            {
                "title": (
                    f"Reminder, kickoff in {minutes} min"
                    if all(item.reminder for item in due)
                    else f"Kickoff in {minutes} min"
                ),
                "body": "\n".join(lines),
                "url": _link(first.league, "lineup"),
                "tag": f"kickoff-{int(first.kickoff.timestamp())}-{int(now.timestamp())}",
            },
            first.kickoff,
        )

    async def _remember(self, account: int, due: list[_Due], mark: float = 0.0) -> None:
        """Save what is about to be said (``mark``: see :data:`WAIVER_MARK`)."""
        for item in due:
            if item.warned:
                await asyncio.to_thread(self.store.remember, account, item.league)
            else:
                at = item.kickoff.timestamp() + mark
                await asyncio.to_thread(self.store.tell, account, item.league, at, item.told)

    async def _deliver(
        self,
        account: int,
        due: list[_Due],
        message: dict[str, str],
        until: datetime,
        mark: float = 0.0,
    ) -> None:
        """Send what was saved as said; it lives on the push service until ``until``.
        When nothing gets through it is left due again."""
        payload = json.dumps(message, ensure_ascii=False).encode()
        ttl = max(60, int((until - self.clock()).total_seconds()))
        outcomes = []
        for device in await asyncio.to_thread(self.store.devices, account):
            outcome = await self.sender.send(device, payload, ttl=ttl)
            outcomes.append(outcome)
            if outcome is Delivery.GONE:
                await asyncio.to_thread(self.store.remove, account, device.endpoint)
        if outcomes and Delivery.SENT not in outcomes and Delivery.FAILED in outcomes:
            # Nothing got through: leave it due, so the next check tries again.
            for item in due:
                at = item.kickoff.timestamp() + mark
                if item.warned:
                    unwarned = replace(item.league, warned=0)
                    await asyncio.to_thread(self.store.remember, account, unwarned)
                else:
                    await asyncio.to_thread(self.store.tell, account, item.league, at, item.before)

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


def _link(league: League, tab: str) -> str:
    """What a tap opens: the league's ``tab`` (clients/src/league/deep-link.ts)."""
    path = f"/app/league/#{tab}/{league.platform}/{quote(league.league_id, safe='')}"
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
