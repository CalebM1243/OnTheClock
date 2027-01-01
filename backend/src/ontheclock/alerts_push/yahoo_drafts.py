"""The reminders before a Yahoo draft (issue #1467): the ones of
:mod:`~ontheclock.alerts_push.draft_day`, from dates held only in memory.

Sleeper's and ESPN's draft records are saved; Yahoo's can't be, since nothing Yahoo said
is written to disk. So what is saved is only which reminder we sent and when, under a
hashed league tag: enough that a restart sends nothing twice. After a restart the dates
are read again, a few at a time (:mod:`~ontheclock.alerts_push.yahoo`).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta

from ontheclock.adapters.fair import alert_turn, for_alerts
from ontheclock.alerts_push.draft_day import (
    DAY_BEFORE,
    MAX_DRAFTS,
    RUN_SECONDS,
    Upcoming,
    deliver,
    due_now,
    marked,
    updated,
)
from ontheclock.alerts_push.loop import NotYetError
from ontheclock.alerts_push.store import DraftNote, PushStore, Setting
from ontheclock.alerts_push.turns import Turns
from ontheclock.alerts_push.webpush import Sender
from ontheclock.alerts_push.yahoo import HOUR, Facts, Listed, YahooReader

log = logging.getLogger(__name__)

SAID_FOR = {"day": timedelta(days=3), "hour": timedelta(hours=3)}
"""How long after it was sent a reminder still counts for the date read after a restart."""
FORGET = timedelta(days=7)
"""A sent reminder is dropped from the record after this long."""
DUE_AGE = timedelta(minutes=5)
"""A date this old is read again before a reminder goes out."""


class YahooDraftReminders:
    def __init__(
        self,
        store: PushStore,
        sender: Sender,
        reader: YahooReader,
        *,
        active: Callable[[int], bool],
        delivered: Callable[[int], None] | None = None,
    ) -> None:
        self.store = store
        self.sender = sender
        self.reader = reader
        self.active = active
        self.delivered = delivered
        self._notes: dict[int, dict[str, DraftNote]] = {}
        self._checked: dict[tuple[int, str, str], DraftNote] = {}
        """By account, league and reminder: the date and draft spot read for it, so one
        that can't be delivered is tried again without asking Yahoo."""
        self._turns = Turns()
        self._end = 0.0
        """When the current check stops reading, on the event loop's clock."""

    async def tick(self, now: datetime) -> None:
        stamp = now.timestamp()
        # The limit is on starting an account and on the reads, never on a send: a message
        # cut off after its mark was saved would be lost.
        clock = asyncio.get_running_loop()
        end = self._end = clock.time() + RUN_SECONDS
        accounts = await asyncio.to_thread(self.store.draft_accounts)
        self._notes = {a: n for a, n in self._notes.items() if a in accounts}
        self._checked = {
            key: note
            for key, note in self._checked.items()
            if key[0] in accounts and note.start > stamp
        }
        for account in self._turns.order(accounts):
            if clock.time() >= end:
                log.warning("phone alerts: the Yahoo draft reminders ran out of time")
                return
            self._turns.begun(account)
            try:
                if self.active(account):
                    with alert_turn(account):
                        await self._account(account, stamp)
            except Exception:
                log.exception("phone alerts: an account's Yahoo draft reminders failed")

    @for_alerts
    async def _account(self, account: int, now: float) -> None:
        try:
            leagues = await self.reader.leagues(account)
        except NotYetError:
            return
        except Exception as exc:  # tried again in an hour
            log.warning("phone alerts: Yahoo drafts weren't listed (%s)", type(exc).__name__)
            return
        if leagues is None:  # not connected
            self._notes.pop(account, None)
            self._checked = {k: n for k, n in self._checked.items() if k[0] != account}
            return
        setting = await asyncio.to_thread(self.store.setting, account)
        notes = self._notes.setdefault(account, {})
        ahead = {x.league_id: x for x in leagues if x.status == "pre_draft"}
        ahead = dict(list(ahead.items())[:MAX_DRAFTS])
        for gone in [x for x in notes if x not in ahead]:
            del notes[gone]
        for league in ahead.values():
            old = notes.get(league.league_id)
            soon = old is not None and 0 < old.start - now <= DAY_BEFORE
            found = await self._facts(account, league, soon=soon)
            if found is not None:
                notes[league.league_id] = self._note(
                    setting, notes.get(league.league_id), league, found, now
                )
        due = []
        for note in list(notes.values()):
            what = due_now(note, now, setting.zone)
            if not what:
                continue
            checked = self._checked.get((account, note.league_id, what))
            if checked is not None and checked.start == note.start:
                due.append((what, checked))
                continue
            league = ahead[note.league_id]
            fresh = await self._facts(account, league, urgent=True)
            if fresh is not None:
                note = self._note(setting, note, league, fresh, now)
            what = due_now(note, now, setting.zone)
            if what:
                note = replace(note, slot=await self.reader.slot(account, note.league_id))
                self._checked[account, note.league_id, what] = note
                due.append((what, note))
            notes[note.league_id] = note
        if due:
            await self._send(account, due, now, setting.zone)

    async def _facts(
        self, account: int, league: Listed, *, urgent: bool = False, soon: bool = False
    ) -> Facts | None:
        """``soon``: its draft is within a day, so the date is read again each hour."""
        try:
            async with asyncio.timeout_at(self._end):
                if urgent:
                    return await self.reader.facts(account, league.league_id, DUE_AGE, urgent=True)
                if soon:
                    return await self.reader.facts(account, league.league_id, HOUR, draft_soon=True)
                return await self.reader.facts(account, league.league_id)
        except NotYetError:
            return None
        except Exception as exc:  # what was read before stands
            log.warning("phone alerts: a Yahoo draft wasn't read (%s)", type(exc).__name__)
            return None

    def _note(
        self,
        setting: Setting,
        old: DraftNote | None,
        league: Listed,
        found: Facts,
        now: float,
    ) -> DraftNote:
        start = found.draft_time if found.status == "pre_draft" else 0.0
        note = updated(
            old,
            Upcoming("yahoo", league.league_id, name=found.name or league.name, start=start),
        )
        if old is not None:
            return replace(note, slot=old.slot)
        tag = self.store.tag_of("yahoo", league.league_id)
        for said, what, at in setting.yahoo_told:
            if said == tag and now - at < SAID_FOR[what].total_seconds():
                note = replace(note, told=start)
                if what == "hour":
                    note = replace(note, hour_for=start)
                else:
                    note = replace(note, day_for=start)
        return note

    async def _send(
        self, account: int, due: list[tuple[str, DraftNote]], now: float, zone: str
    ) -> None:
        """Save what is about to be said, then say it, unless the switch went off or
        Yahoo was disconnected meanwhile."""
        said = tuple(
            (self.store.tag_of("yahoo", note.league_id), "hour" if what == "hour" else "day", now)
            for what, note in due
        )
        old = (await asyncio.to_thread(self.store.setting, account)).yahoo_told
        keys = {(tag, what) for tag, what, _ in said}
        kept = tuple(
            x for x in old if now - x[2] < FORGET.total_seconds() and (x[0], x[1]) not in keys
        )
        after = await asyncio.to_thread(
            self.store.update_setting, account, lambda s: replace(s, yahoo_told=kept + said)
        )
        if not after.drafts or await self.reader.connected(account) is None:
            return
        before = {note.league_id: note for _, note in due}
        for what, note in due:
            self._notes[account][note.league_id] = marked(note, what, now, zone)
        if not await deliver(
            self.store, self.sender, account, due, now, zone, delivered=self.delivered
        ):
            self._notes[account].update(before)
            await asyncio.to_thread(
                self.store.update_setting, account, lambda s: replace(s, yahoo_told=old)
            )
