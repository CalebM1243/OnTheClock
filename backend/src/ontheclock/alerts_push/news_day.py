"""The off-season news message (docs/ALERTS.md): at most one a week for each account that
asked, on Tuesday from 9 AM the person's time, February to the draft, and only when the
week holds a row about one of their own players or two about leaguemates' (the rows of
:mod:`ontheclock.league_news`, as the card shows them).

Which week was last told is saved before the message goes out, so a restart can't send it
twice. No log line names a league or a person.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime, timedelta

from ontheclock.adapters.fair import alert_turn
from ontheclock.alerts_push import kept_messages
from ontheclock.alerts_push.loop import in_zone, link_to
from ontheclock.alerts_push.names import clean_title
from ontheclock.alerts_push.store import League, PushStore, Setting
from ontheclock.alerts_push.turns import Turns
from ontheclock.alerts_push.webpush import Delivery, Sender
from ontheclock.api.league_news import LeagueNewsOut, LeagueNewsRow
from ontheclock.handcuffs.keeper import TEAMS

log = logging.getLogger(__name__)

TUESDAY = 1
FROM_HOUR, TO_HOUR = 9, 21
FROM_MONTH, TO_MONTH = 2, 9
"""February to September: a league in season or without a draft says nothing anyway."""
READ_SECONDS = 60.0
RUN_SECONDS = 120.0
TTL_SECONDS = 2 * 24 * 3600
LOOK_AGAIN = timedelta(hours=3)
"""How long after a look that had nothing to tell an account is looked at again."""
ACCOUNTS_A_CHECK = 5
LEAGUES_EACH = 5

Reader = Callable[[str, "str | None"], Awaitable[LeagueNewsOut]]
"""The card's answer for this week: a Sleeper league id and the username in it."""
EspnReader = Callable[[int, str], Awaitable[LeagueNewsOut]]
"""The same for an ESPN league, from the account's kept copy of it: account and league id."""


def is_time(now: datetime, zone: str) -> bool:
    local, _ = in_zone(now, zone)
    return (
        local.weekday() == TUESDAY
        and FROM_HOUR <= local.hour < TO_HOUR
        and FROM_MONTH <= local.month <= TO_MONTH
    )


def stamp(now: datetime, zone: str) -> int:
    year, week, _ = in_zone(now, zone)[0].isocalendar()
    return year * 100 + week


def worth_telling(rows: list[LeagueNewsRow]) -> bool:
    mine = sum(row.mine for row in rows)
    return mine >= 1 or len(rows) - mine >= 2


def _club(code: str | None) -> str:
    return TEAMS.get(code or "", code or "").split(" ")[-1]


def what_happened(row: LeagueNewsRow) -> str:
    """The card's sentence (clients/src/league/league-news-words.ts), shortened."""
    before, after = row.before, row.after
    if row.kind in ("club", "gone"):
        return f"now with the {_club(after)}" if after else "is without a club"
    if row.kind in ("starter", "not_starter"):
        return f"now {after} on the depth chart" if after else "is off the depth chart"
    if row.kind in ("hurt", "back"):
        return f"now listed as {after}" if after else f"no longer listed as {before}"
    if row.kind in ("rose", "fell"):
        way = "earlier" if row.kind == "rose" else "later"
        return f"picked a round or more {way} than a week before"
    return f"rookie {row.position} where {row.beside} plays"


def message_of(league: League, rows: list[LeagueNewsRow], tag: int) -> dict[str, object]:
    first = rows[0]
    if first.mine:
        whose = "Yours" if first.round is None else f"Yours, round {first.round}"
    else:
        whose = clean_title(first.team) or "A leaguemate's"
        if first.round is not None:
            whose += f", round {first.round}"
    body = f"{whose}."
    if len(rows) > 1:
        body += f" {len(rows) - 1} more in your league in the last 7 days."
    return {
        "title": f"{first.name}: {what_happened(first)}",
        "body": body,
        "url": link_to(league, "week"),
        "tag": f"news-{tag}",
    }


class NewsAlerts:
    def __init__(
        self,
        store: PushStore,
        sender: Sender,
        read: Reader,
        *,
        active: Callable[[int], bool],
        delivered: Callable[[int], None] | None = None,
        espn: EspnReader | None = None,
    ) -> None:
        self.store = store
        self.sender = sender
        self.read = read
        self.espn = espn
        self.active = active
        self.delivered = delivered
        self._turns = Turns()
        self._next: dict[int, datetime] = {}

    async def tick(self, now: datetime) -> None:
        self._next = {account: at for account, at in self._next.items() if at > now}
        clock = asyncio.get_running_loop()
        end = clock.time() + RUN_SECONDS
        looked = 0
        for account in self._turns.order(await asyncio.to_thread(self.store.news_accounts)):
            if looked >= ACCOUNTS_A_CHECK or clock.time() >= end:
                return
            self._turns.begun(account)
            if account in self._next or not self.active(account):
                continue
            try:
                setting = await asyncio.to_thread(self.store.setting, account)
                if not is_time(now, setting.zone) or setting.news_told >= stamp(now, setting.zone):
                    continue
                looked += 1
                self._next[account] = now + LOOK_AGAIN
                with alert_turn(account):
                    await self._account(account, setting, now)
            except Exception:
                log.exception("phone alerts: an account's league news failed")

    async def _account(self, account: int, setting: Setting, now: datetime) -> None:
        found = await self._best(account, setting)
        if found is None:
            return
        league, rows = found
        week = stamp(now, setting.zone)
        # Saved first, and only while the switch is still on.
        if not await self._mark(account, week):
            return
        if not await self._deliver(account, message_of(league, rows, week)):
            # Nothing got through: leave it due, so a later check tries again.
            await asyncio.to_thread(
                self.store.update_setting,
                account,
                lambda x: replace(x, news_told=setting.news_told),
            )
            self._next.pop(account, None)

    async def _best(
        self, account: int, setting: Setting
    ) -> tuple[League, list[LeagueNewsRow]] | None:
        """The league with the most rows of the person's own players, then of the others'."""
        found: list[tuple[League, list[LeagueNewsRow]]] = []
        leagues = await asyncio.to_thread(self.store.leagues, account)
        sites = ("sleeper",) if self.espn is None else ("sleeper", "espn")
        read = [x for x in leagues if x.platform in sites and not x.muted]
        for league in read[:LEAGUES_EACH]:
            try:
                async with asyncio.timeout(READ_SECONDS):
                    told = await self._read(account, setting, league)
            except Exception as exc:  # a later check tries again
                log.warning("phone alerts: league news wasn't read (%s)", type(exc).__name__)
                continue
            if told.state == "ok" and worth_telling(told.rows):
                found.append((league, told.rows))
        if not found:
            return None
        return max(found, key=lambda x: (sum(row.mine for row in x[1]), len(x[1])))

    async def _read(self, account: int, setting: Setting, league: League) -> LeagueNewsOut:
        if league.platform == "espn" and self.espn is not None:
            return await self.espn(account, league.league_id)
        return await self.read(league.league_id, league.username or setting.username)

    async def _mark(self, account: int, week: int) -> bool:
        marked = False

        def change(now: Setting) -> Setting:
            nonlocal marked
            marked = now.news and now.news_told < week
            return replace(now, news_told=week) if marked else now

        await asyncio.to_thread(self.store.update_setting, account, change)
        return marked

    async def _deliver(self, account: int, message: dict[str, object]) -> bool:
        """``False``: nothing got through and it is worth another try."""
        payload = json.dumps(message, ensure_ascii=False).encode()
        outcomes = []
        for device in await asyncio.to_thread(self.store.devices, account):
            outcome = await self.sender.send(device, payload, ttl=TTL_SECONDS)
            outcomes.append(outcome)
            if outcome is Delivery.GONE:
                await asyncio.to_thread(self.store.drop_gone, account, device.endpoint)
        sent = Delivery.SENT in outcomes
        await kept_messages.keep(
            self.store, account, message, sent=sent, about=[str(message["tag"])], yahoo=False
        )
        if sent and self.delivered is not None:
            await asyncio.to_thread(self.delivered, account)
        return sent or Delivery.FAILED not in outcomes
