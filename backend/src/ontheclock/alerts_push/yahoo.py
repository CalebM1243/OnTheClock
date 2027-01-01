"""What the alerts read of a Yahoo league: before kickoff (issue #1394), and the dates
behind the draft, trade deadline and week recap alerts (issue #1467).

The league is read with the account's own Yahoo connection by the same ``LineupService``
the Lineup page uses. Yahoo allows the whole server few calls, so a league is read once
for each kickoff, :data:`~ontheclock.alerts_push.decide.SWAPS_FROM_MINUTES` before it (by
then the inactive players are out), one league at a time, and what Yahoo said stays
in memory until that kickoff: each check works the week out again from it with the newest
injury news and numbers, which aren't Yahoo's. The Saturday evening message reads a league
once more. Nothing read from Yahoo is written to disk.

The other three need only a league's settings (one call) and, for drafts, the list of the
account's leagues (one call). Both are kept in memory and read at most once a day, but for
a recap (hourly until the week is final) and a draft about to be announced. All of them
together take at most :data:`READS_PER_CHECK` calls a check, so a restart spreads its
reads and the pages keep their share of Yahoo's calls.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any

from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.fair import for_alerts
from ontheclock.adapters.yahoo import season
from ontheclock.adapters.yahoo.answers import as_dict, flag, text, whole
from ontheclock.adapters.yahoo.players import KEY_PREFIX
from ontheclock.adapters.yahoo.season_api import YahooSignedOutError
from ontheclock.adapters.yahoo.season_client import Tape, replaying
from ontheclock.alerts_push.deadline_day import Deadline
from ontheclock.alerts_push.decide import SWAPS_FROM_MINUTES
from ontheclock.alerts_push.loop import (
    READ_SECONDS,
    STALE,
    NotYetError,
    Read,
    clock_text,
    due_kickoffs,
    in_zone,
)
from ontheclock.alerts_push.names import clean_title
from ontheclock.alerts_push.recap_day import Weekly
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.words import SEEN_LINE
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.sleeper import LineupService
from ontheclock.trades.deadline import closes_at, end_of
from ontheclock.waivers.matchup import Slate
from ontheclock.waivers.service import LeagueNotReadyError, WaiverService
from ontheclock.yahoo_accounts import Person, YahooAccounts

log = logging.getLogger(__name__)

CHECK_SECONDS = 300.0
READS_PER_CHECK = 10
"""Calls the date alerts make between them in five minutes (2 a minute of the 60 the
server allows itself)."""
READS_PER_ACCOUNT = 3
"""The most of those for one account, so a few big ones can't take them all."""
WAITING_CHECKS = 2
"""An account refused a call keeps its place in line this many checks without asking."""
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)


@dataclass(frozen=True)
class Facts:
    """What the date alerts need of a league's settings. In memory only."""

    name: str = field(repr=False)
    season: int
    status: str
    """``pre_draft``, ``drafting``, ``in_season`` or ``complete``."""
    start_week: int
    end_week: int
    current_week: int
    draft_time: float
    """Epoch seconds; 0: no date."""
    deadline: date | None
    """The day trades close."""


def facts_of(league: dict[str, Any]) -> Facts:
    settings = as_dict(league.get("settings"))
    try:
        deadline = date.fromisoformat(text(settings, "trade_end_date") or "")
    except ValueError:
        deadline = None
    end = whole(league, "end_week") or season.LAST_WEEK
    return Facts(
        clean_title(text(league, "name") or ""),
        whole(league, "season") or 0,
        season.status_of(league),
        whole(league, "start_week") or 1,
        end,
        end + 1 if flag(league, "is_finished") else whole(league, "current_week") or 1,
        float(whole(settings, "draft_time") or 0),
        deadline,
    )


@dataclass(frozen=True)
class Listed:
    """One of the account's leagues, as its list of them says it."""

    league_id: str = field(repr=False)
    name: str = field(repr=False)
    status: str


@dataclass(frozen=True)
class _Held:
    """What one kickoff's checks of a league work from."""

    kickoff: datetime
    connected: datetime
    tape: Tape = field(repr=False)
    """Yahoo's own answers (:func:`~ontheclock.adapters.yahoo.season_client.replaying`)."""
    nothing: bool = False
    """There was nothing to alert about: that stands until the kickoff."""
    read_at: datetime | None = None
    """When Yahoo was first asked."""


@dataclass(frozen=True)
class _Kept:
    at: datetime
    connected: datetime
    value: Any = None
    """``None``: Yahoo has no such league."""
    failed: bool = False


class YahooReader:
    def __init__(
        self,
        accounts: Callable[[], YahooAccounts | None],
        waivers: WaiverService,
        lineups: Callable[[Person], LineupService],
        *,
        allowed: Callable[[int], bool],
        clock: Callable[[], datetime],
    ) -> None:
        """``allowed``: whether the Yahoo switch is on for the account. ``lineups``: the
        person's own lineup service, the one their pages use."""
        self._accounts = accounts
        self._waivers = waivers
        self._lineups = lineups
        self._allowed = allowed
        self._clock = clock
        self._one = asyncio.Lock()
        """One Yahoo league at a time, so alerts never crowd out a page."""
        self._read: dict[tuple[int, str], _Held] = {}
        """By account and league."""
        self._saturdays: dict[tuple[int, str], tuple[int, int]] = {}
        """By account and league: the season and week read for a Saturday message."""
        self._kept: dict[tuple[int, str], _Kept] = {}
        """By account and league (``""``: its list of leagues)."""
        self._window = 0
        self._spent = 0
        self._spent_by: dict[int, int] = {}
        """This check's calls, by account."""
        self._waiting: dict[int, int] = {}
        """Accounts refused a call and not served since, longest waiting first, each with
        the check it last asked in."""

    def forget(self, account: int) -> None:
        self._read = {key: held for key, held in list(self._read.items()) if key[0] != account}
        self._kept = {key: kept for key, kept in list(self._kept.items()) if key[0] != account}

    async def connected(self, account: int) -> datetime | None:
        """When the account connected Yahoo, if alerts may read it. ``None``: they may not,
        and nothing read for it is held any longer."""
        accounts = self._accounts()
        at = None
        if accounts is not None and self._allowed(account):
            at = await asyncio.to_thread(accounts.connected_at, account)
        if at is None:
            self.forget(account)
        return at

    def _spend(self, account: int, calls: int, urgent: bool) -> None:
        """Count ``calls`` against this check, or raise :class:`NotYetError`. Accounts that
        were refused come first: a call is held back for each of those ahead of this one,
        whatever order the accounts are gone through in."""
        window = int(self._clock().timestamp() // CHECK_SECONDS)
        if window != self._window:
            self._window, self._spent, self._spent_by = window, 0, {}
            self._waiting = {
                a: at for a, at in self._waiting.items() if window - at <= WAITING_CHECKS
            }
        had = self._spent_by.get(account, 0)
        if not urgent:
            line = list(self._waiting)
            ahead = line[: line.index(account)] if account in self._waiting else line
            held = sum(1 for a in ahead if a not in self._spent_by)
            if had + calls > READS_PER_ACCOUNT or self._spent + held + calls > READS_PER_CHECK:
                self._waiting[account] = window
                raise NotYetError
            self._waiting.pop(account, None)
        self._spent += calls
        self._spent_by[account] = had + calls

    async def _answer[T](
        self,
        account: int,
        what: str,
        max_age: timedelta,
        read: Callable[[Person], Awaitable[T]],
        *,
        urgent: bool = False,
    ) -> T | None:
        """The answer kept under ``what``, or read now. ``None``: not connected, or Yahoo
        has no such league. Raises :class:`NotYetError` when this check has read enough, or the
        read just failed. ``urgent``: a message is due, so it isn't put off."""
        connected = await self.connected(account)
        accounts = self._accounts()
        if connected is None or accounts is None:
            return None
        now = self._clock()
        kept = self._kept.get((account, what))
        if kept is not None and kept.connected == connected:
            if kept.failed and now - kept.at < HOUR:
                raise NotYetError
            if not kept.failed and now - kept.at < max_age:
                held: T | None = kept.value
                return held
        self._spend(account, 1, urgent)
        value: T | None
        try:
            async with asyncio.timeout(READ_SECONDS), self._one:
                value = await read(accounts.person(account))
        except YahooSignedOutError:
            self.forget(account)
            return None  # the kickoff alert is the one that says so
        except NotFoundError:
            value = None
        except Exception:
            self._kept[account, what] = _Kept(now, connected, failed=True)
            raise
        self._kept[account, what] = _Kept(now, connected, value)
        return value

    async def facts(
        self,
        account: int,
        league_id: str,
        max_age: timedelta = DAY,
        *,
        urgent: bool = False,
        draft_soon: bool = False,
    ) -> Facts | None:
        """``draft_soon``: its draft is within a day, so ``max_age`` stands before it too."""

        async def read(person: Person) -> Facts:
            return facts_of(await person.client.settings_of(league_id))

        held = self._kept.get((account, league_id))
        old = held is not None and held.value is not None and held.value.status != "in_season"
        if old and not draft_soon:
            # Only a season under way changes within a day (a draft due soon is urgent).
            max_age = max_age if urgent else max(max_age, DAY)
        return await self._answer(account, league_id, max_age, read, urgent=urgent)

    async def leagues(self, account: int) -> list[Listed] | None:
        """The account's football leagues of its newest season."""

        async def read(person: Person) -> list[Listed]:
            return [
                Listed(number, clean_title(text(x, "name") or ""), season.status_of(x))
                for x in await person.client.my_leagues()
                if (number := season.league_number(text(x, "league_key"))) is not None
            ]

        return await self._answer(account, "", DAY, read)

    async def slot(self, account: int, league_id: str) -> int:
        """The person's place in the draft order; 0 when Yahoo doesn't say, or for an
        auction. Read when a reminder is due, so it isn't put off or kept."""
        accounts = self._accounts()
        if await self.connected(account) is None or accounts is None:
            return 0
        self._spend(account, 2, urgent=True)
        try:
            async with asyncio.timeout(READ_SECONDS), self._one:
                _, draft = await accounts.person(account).client.setup_facts(league_id)
        except Exception as exc:
            log.warning("phone alerts: a Yahoo draft spot wasn't read (%s)", type(exc).__name__)
            return 0
        order = draft.get("draft_order") or {}
        return 0 if draft.get("type") == "auction" else int(order.get(season.ME, 0))

    @for_alerts
    async def __call__(self, account: int, league: League, slate: Slate) -> Read:
        now = self._clock()
        self._read = {key: held for key, held in list(self._read.items()) if held.kickoff > now}
        accounts = self._accounts()
        if accounts is None or not self._allowed(account):
            return Read()
        soon = [
            k for k in due_kickoffs(slate, now) if k - now <= timedelta(minutes=SWAPS_FROM_MINUTES)
        ]
        if not soon:
            return Read()
        try:
            connected = await asyncio.to_thread(accounts.connected_at, account)
            if connected is None:
                self.forget(account)
                return Read(missing=True, ended=True)
            key = (account, league.league_id)
            held = self._read.get(key)
            if held is None or (held.kickoff, held.connected) != (soon[-1], connected):
                held = _Held(soon[-1], connected, Tape())
            if held.nothing:
                return Read()
            asked = held.read_at or self._clock()
            async with self._one:
                with replaying(held.tape):
                    read = await self._week(accounts.person(account), league, slate)
        except YahooSignedOutError:
            return Read(missing=True, ended=True)
        if await asyncio.to_thread(accounts.connected_at, account) != connected:
            return Read()  # disconnected while it was read: nothing of it is kept or said
        # Also after a failure: what Yahoo did say isn't asked for again.
        self._read[key] = replace(
            held, nothing=read.week is None and not read.failed, read_at=asked
        )
        if held.read_at is None or read.week is None:
            return read
        return replace(read, note=_seen(asked, league.zone))

    @for_alerts
    async def saturday(self, account: int, league: League, slate: Slate) -> Read:
        """The league for the Saturday evening message: read once a week, and not again
        after a failure, so the other leagues' message is never followed by a second."""
        accounts = self._accounts()
        key, week = (account, league.league_id), (slate.season, slate.week)
        if accounts is None or not self._allowed(account) or self._saturdays.get(key) == week:
            return Read()
        self._saturdays = {k: at for k, at in self._saturdays.items() if at == week}
        self._saturdays[key] = week
        try:
            if await asyncio.to_thread(accounts.connected_at, account) is None:
                self.forget(account)
                return Read()  # the kickoff alert is the one that says so
            async with asyncio.timeout(READ_SECONDS):
                await self._one.acquire()  # the other leagues' message waits no longer
            try:
                return await self._week(accounts.person(account), league, slate)
            finally:
                self._one.release()
        except YahooSignedOutError:
            return Read()
        except TimeoutError:
            return Read(failed=True)

    async def _week(self, person: Person, league: League, slate: Slate) -> Read:
        try:
            async with asyncio.timeout(READ_SECONDS):
                _, read_at = await self._waivers.week_rows(
                    str(slate.season), slate.week, max_age=STALE.total_seconds() / 2
                )
                if self._clock() - read_at > STALE:
                    return Read(failed=True)
                week = await self._lineups(person).week(league.league_id, season.ME)
        except YahooSignedOutError:
            raise
        except (LeagueNotReadyError, NotFoundError):
            return Read()
        except Exception as exc:
            log.warning("phone alerts: a Yahoo league wasn't read (%s)", type(exc).__name__)
            return Read(failed=True)
        if (week.season, week.week) != (slate.season, slate.week):
            return Read(failed=True)
        return Read(_named(week, person))


def _seen(read_at: datetime, zone: str) -> str:
    """ "From Yahoo, Sun 11:15 AM CT.": a change made on Yahoo since then isn't known."""
    local, label = in_zone(read_at, zone)
    return f"{SEEN_LINE}{local:%a} {clock_text(local)}{label}."


def _named(week: LineupWeek, person: Person) -> LineupWeek:
    """Players only Yahoo knows, under Yahoo's names (the shared code has only their id)."""
    players = {
        player_id: replace(player, name=person.client.name_of(player_id) or "a player")
        if player_id.startswith(KEY_PREFIX)
        else player
        for player_id, player in week.players.items()
    }
    return replace(week, players=players)


class YahooDeadlines:
    """The day Yahoo says trades close, for :mod:`~ontheclock.alerts_push.deadline_day`."""

    def __init__(self, reader: YahooReader, store: PushStore) -> None:
        self._reader = reader
        self._store = store

    @for_alerts
    async def __call__(self, account: int, league: League, slate: Slate) -> Deadline | None:
        found = await self._reader.facts(account, league.league_id)
        if found is None or found.deadline is None:
            return None
        # The moment the Trades page uses: the end of that day in the East.
        closes = closes_at(end_of(found.deadline))
        if closes is None:
            return None
        if found.season != slate.season or found.status != "in_season":
            return None
        # A keyed hash: which day was told stays unreadable, and a moved one is told again.
        mark = self._store.tag_of("yahoo-deadline", found.deadline.isoformat())
        return Deadline(closes, mark, name=found.name, dated=True)


class YahooRecaps:
    """Whether a Yahoo league's last week is final, for
    :mod:`~ontheclock.alerts_push.recap_day`. The message has no headline: the facts of a
    week take dozens of calls, which the Week recap page makes when it is opened."""

    def __init__(self, reader: YahooReader) -> None:
        self._reader = reader

    @for_alerts
    async def __call__(self, account: int, league: League) -> Weekly | None:
        found = await self._reader.facts(account, league.league_id, HOUR)
        if found is None or found.status in ("pre_draft", "drafting"):
            return None
        week = min(found.current_week - 1, found.end_week)
        if week < found.start_week:
            return None
        return Weekly(found.season, week, "", found.name)
