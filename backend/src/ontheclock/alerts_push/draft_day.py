"""The reminders before a draft (docs/ALERTS.md): the evening before and an hour before.

The daily look keeps when each undrafted league drafts. When a reminder is due that one
draft is read again, what is about to be said is saved, and only then is it sent, so a
restart can't send it twice. Only leagues are looked at, so practice and mock drafts
never remind. No log line names a league, a person or a draft.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Protocol
from urllib.parse import quote

from ontheclock.adapters.fair import alert_turn
from ontheclock.alerts_push import kept_messages
from ontheclock.alerts_push.loop import MAX_LINES, PLATFORMS, clock_text, in_zone
from ontheclock.alerts_push.names import clean_title
from ontheclock.alerts_push.store import (
    LOOK_EVERY_SECONDS,
    RETRY_SECONDS,
    DraftNote,
    PushStore,
    Setting,
)
from ontheclock.alerts_push.turns import Turns
from ontheclock.alerts_push.webpush import Delivery, Sender
from ontheclock.practice.espn import KeptLeague, espn_draft_date
from ontheclock.waivers.service import WaiverService

log = logging.getLogger(__name__)

HOUR = 3600.0
DAY_BEFORE = 24 * HOUR
TOO_LATE_FOR_THE_DAY_BEFORE = 3 * HOUR
QUIET_FROM, QUIET_TO = 21, 9
"""A day-before reminder falling between 9 PM and 9 AM goes out at :data:`EVENING` instead."""
EVENING = 19
OLD_VISIT = 7 * DAY_BEFORE
READ_SECONDS = 25.0
RUN_SECONDS = 120.0
MAX_DRAFTS = 20
"""Drafts read and kept for one account: the first this many Sleeper lists, then the
soonest of all."""
WAKE_FOR = 3 * HOUR
"""A moved draft starting at least this far off waits for the morning to be told."""
READ_SOON_SECONDS = 900.0
"""How often a Sleeper draft due within a day is read again, so that one moved to a time
only minutes away is still told."""
MOCK_STATUS = "pre_draft"
"""Sleeper's word for a draft that hasn't started."""
UNDER_WAY = ("drafting", "paused")
EXTENSION_LINE = "ESPN: use a computer with the Handcuff extension."
VISIT_LINE = "Open your league on ESPN to check its date."


@dataclass(frozen=True)
class Upcoming:
    """A league's draft as just read. ``start`` 0: no date, or nothing left to draft."""

    platform: str
    league_id: str
    draft_id: str = ""
    name: str = ""
    start: float = 0.0
    slot: int = 0
    seen: float = 0.0
    moved: float = 0.0
    """While the draft runs or is paused: when its last pick was made, or its start before
    the first one. 0: not under way."""
    timer: int = 0
    """While it is under way: the seconds a pick may take, 0 for no clock."""


class DraftFinder(Protocol):
    async def sleeper(self, username: str) -> list[Upcoming] | None:
        """The user's league drafts still ahead, or ``None`` when Sleeper can't be read."""

    async def sleeper_draft(self, username: str, note: DraftNote) -> Upcoming | None:
        """That one draft again, or ``None`` when it can't be read."""

    async def espn(self, account: int) -> list[Upcoming] | None:
        """The ESPN leagues the account's extension sent, or ``None`` when not readable."""


def _at_night(local: datetime) -> bool:
    return local.hour >= QUIET_FROM or local.hour < QUIET_TO


def day_before(start: float, zone: str) -> float:
    """When the day-before reminder is due: a day ahead, or 7 PM when that is at night."""
    local, _ = in_zone(datetime.fromtimestamp(start, UTC), zone)
    local -= timedelta(days=1)  # the same clock time, also over a clock change
    if _at_night(local):
        local = local.replace(hour=EVENING, minute=0, second=0, microsecond=0)
    return local.timestamp()


def _same(one: float, other: float) -> bool:
    return int(one // 60) == int(other // 60)


def due_now(note: DraftNote, now: float, zone: str) -> str | None:
    """``"hour"``, ``"moved"``, ``"day"`` or ``None``."""
    if note.start <= now:
        return None
    if now >= note.start - HOUR:
        return None if _same(note.hour_for, note.start) else "hour"
    if note.told and not _same(note.told, note.start):
        local, _ = in_zone(datetime.fromtimestamp(now, UTC), zone)
        return None if note.start - now >= WAKE_FOR and _at_night(local) else "moved"
    if (
        not _same(note.day_for, note.start)
        and day_before(note.start, zone) <= now < note.start - TOO_LATE_FOR_THE_DAY_BEFORE
    ):
        return "day"
    return None


def marked(note: DraftNote, what: str, now: float, zone: str) -> DraftNote:
    """The record once ``what`` has been said."""
    told = replace(note, told=note.start)
    if what == "hour":
        return replace(told, hour_for=note.start)
    if what == "day" or now >= day_before(note.start, zone):
        return replace(told, day_for=note.start)  # "moved" already said what that would
    return told


def merged(
    held: list[DraftNote],
    sleeper: list[Upcoming] | None,
    espn: list[Upcoming] | None,
    now: float,
) -> list[DraftNote]:
    """The records after a look. What was already said stays with its league. A Sleeper
    draft that is gone loses its date; an ESPN one the look missed is kept, since the
    server forgets an ESPN page after a while."""
    notes = {(n.platform, n.league_id): n for n in held}
    for platform, found in (("sleeper", sleeper), ("espn", espn)):
        if found is None:
            continue
        for draft in found:
            key = (platform, draft.league_id)
            notes[key] = updated(notes.get(key), draft)
        if platform == "sleeper":
            listed = {d.league_id for d in found}
            for key, note in list(notes.items()):
                if key[0] == platform and note.league_id not in listed:
                    notes[key] = replace(note, start=0.0)
    keep = []
    for note in notes.values():
        if note.start > now or note.told > now - 2 * DAY_BEFORE:
            keep.append(note)
    if len(keep) > MAX_DRAFTS:  # the drafts still ahead first, the soonest of them first
        keep = sorted(keep, key=lambda n: (n.start <= now, n.start))[:MAX_DRAFTS]
    return keep


def updated(old: DraftNote | None, draft: Upcoming) -> DraftNote:
    base = old or DraftNote(draft.platform, draft.league_id)
    return replace(
        base,
        draft_id=draft.draft_id,
        name=draft.name or base.name,
        start=draft.start,
        slot=draft.slot,
        seen=draft.seen,
    )


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _day(start: float, zone: str) -> str:
    """ "Saturday": never "tomorrow", which is wrong when an evening's message is read the
    next morning."""
    local, _ = in_zone(datetime.fromtimestamp(start, UTC), zone)
    return f"{local:%A}"


def _time(start: float, zone: str) -> str:
    local, label = in_zone(datetime.fromtimestamp(start, UTC), zone)
    return f"{clock_text(local)}{label}"


def _moved_to(start: float, now: float, zone: str) -> str:
    local, _ = in_zone(datetime.fromtimestamp(start, UTC), zone)
    far = timedelta(seconds=start - now) > timedelta(days=6)
    day = f"{local:%a, %b} {local.day}," if far else f"{local:%a}"
    return f"{day} {_time(start, zone)}"


def _link(note: DraftNote) -> str:
    """What a tap on one draft's reminder opens: a Sleeper draft by its number, an ESPN one
    by its league, for the Draft page to choose (clients/src/dashboard/draft-tap.ts)."""
    if note.platform == "sleeper" and note.draft_id:
        return f"/app/?draft={quote(note.draft_id, safe='')}"
    if note.platform == "espn":
        return f"/app/#draft/espn/{quote(note.league_id, safe='')}"
    return "/app/"


def message(due: list[tuple[str, DraftNote]], now: float, zone: str) -> dict[str, str]:
    """One notification for every draft due now, the soonest first. The title says when,
    so a locked phone shows it; with several drafts each line does."""
    due = sorted(due, key=lambda pair: pair[1].start)
    alone = len(due) == 1
    lines = []
    said: list[str] = []
    extension = stale = False
    for what, note in due:
        name = note.name or f"{PLATFORMS.get(note.platform, note.platform)} league"
        start = note.start
        if what == "hour":
            when = f"starts at {_time(start, zone)}"
        elif what == "moved":
            when = f"moved to {_moved_to(start, now, zone)}"
        else:
            when = f"{_day(start, zone)} at {_time(start, zone)}"
        said.append(when)
        line = f"{name}." if alone else f"{name}: {when}."
        if note.slot and what != "moved":
            line += f" You pick {_ordinal(note.slot)}."
        extension = extension or (note.platform == "espn" and what != "moved")
        stale = stale or (note.platform == "espn" and now - note.seen > OLD_VISIT)
        lines.append(line)
    if len(lines) > MAX_LINES:
        more = len(lines) - MAX_LINES + 1
        lines = [*lines[: MAX_LINES - 1], f"And {more} more drafts."]
    lines += [EXTENSION_LINE] * extension + [VISIT_LINE] * stale
    what, first = due[0]
    kinds = {kind for kind, _ in due}
    if alone:
        title = f"Your draft {said[0]}" if what == "hour" else f"Draft {said[0]}"
    elif len(kinds) > 1:
        title = f"{len(due)} draft reminders"
    else:
        ends = {"day": "coming up", "hour": "starting soon", "moved": "moved"}
        title = f"{len(due)} drafts {ends[what]}"
    link = _link(first) if len(due) == 1 else "/app/"
    return {
        "title": title,
        "body": "\n".join(lines),
        "url": link,
        "tag": f"draft-{what}-{int(first.start)}",
    }


class DraftReminders:
    def __init__(
        self,
        store: PushStore,
        sender: Sender,
        finder: DraftFinder,
        *,
        active: Callable[[int], bool],
        delivered: Callable[[int], None] | None = None,
    ) -> None:
        """``delivered``: told the account each time a message reaches a phone."""
        self.store = store
        self.sender = sender
        self.finder = finder
        self.active = active
        self.delivered = delivered
        self._locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        """One per account: a look from the card and the round each read the records
        and write the whole list back."""
        self._turns = Turns()
        self._tried: dict[tuple[int, str], float] = {}
        """When a draft due within a day was last asked for, by account and league, so
        that one Sleeper can't give isn't asked for at every check."""

    async def tick(self, now: datetime) -> None:
        stamp = now.timestamp()
        # The limit is on starting an account, never on a send: a message cut off after
        # its mark was saved would be lost. Reads stop at it too.
        clock = asyncio.get_running_loop()
        end = clock.time() + RUN_SECONDS
        for account in self._turns.order(await asyncio.to_thread(self.store.draft_accounts)):
            if clock.time() >= end:
                log.warning("phone alerts: the draft reminders ran out of time")
                return
            self._turns.begun(account)
            try:
                if self.active(account):
                    with alert_turn(account):
                        await self._account(account, stamp, end)
            except Exception:
                log.exception("phone alerts: an account's draft reminders failed")

    async def look(self, account: int, now: float) -> None:
        """Find the account's drafts and keep when they are."""
        async with self._locks[account]:
            await self._look(account, now)

    async def _look(self, account: int, now: float) -> None:
        setting = await asyncio.to_thread(self.store.setting, account)
        if not setting.drafts:
            return
        username = await self._username(account, setting)
        async with asyncio.timeout(READ_SECONDS):
            sleeper = await self.finder.sleeper(username) if username else None
            espn = await self.finder.espn(account)
        held = await asyncio.to_thread(self.store.draft_notes, account)
        failed = espn is None or (bool(username) and sleeper is None)
        looked = now - LOOK_EVERY_SECONDS + RETRY_SECONDS if failed else now
        await asyncio.to_thread(
            self.store.keep_drafts, account, merged(held, sleeper, espn, now), looked
        )

    async def _username(self, account: int, setting: Setting) -> str:
        """The one given with the switch, else a watched league's."""
        if setting.username:
            return setting.username
        leagues = await asyncio.to_thread(self.store.leagues, account)
        return next((x.username for x in leagues if x.username), "")

    async def _account(self, account: int, now: float, end: float) -> None:
        """``end``: when drafts stop being read again, on the event loop's clock."""
        setting = await asyncio.to_thread(self.store.setting, account)
        if now - setting.drafts_looked >= LOOK_EVERY_SECONDS:
            try:
                await self.look(account, now)
            except Exception as exc:  # what is kept still reminds; the next look is in an hour
                log.warning("phone alerts: drafts weren't looked up (%s)", type(exc).__name__)
                later = now - LOOK_EVERY_SECONDS + RETRY_SECONDS
                await asyncio.to_thread(
                    self.store.update_setting, account, lambda s: replace(s, drafts_looked=later)
                )
            setting = await asyncio.to_thread(self.store.setting, account)
        async with self._locks[account]:
            await self._remind(account, setting.zone, now, end)

    async def _remind(self, account: int, zone: str, now: float, end: float) -> None:
        setting = await asyncio.to_thread(self.store.setting, account)
        notes = await asyncio.to_thread(self.store.draft_notes, account)
        notes = await self._keep_current(account, setting, notes, now, end)
        zone = setting.zone
        ready = [n for n in notes if due_now(n, now, zone)]
        if not ready:
            return
        fresh = {(n.platform, n.league_id): n for n in notes}
        username = await self._username(account, setting)
        for note in ready:
            read = await self._read_again(account, username, note, end)
            if read is not None:
                fresh[note.platform, note.league_id] = updated(note, read)
        due = []
        for note in ready:
            key = (note.platform, note.league_id)
            what = due_now(fresh[key], now, zone)
            if what:
                due.append((what, fresh[key]))
        # What is about to be said is saved first. The switch may have gone off meanwhile.
        after = dict(fresh)
        for what, note in due:
            after[note.platform, note.league_id] = marked(note, what, now, zone)
        kept = await asyncio.to_thread(self.store.keep_drafts, account, list(after.values()))
        if due and kept:
            await self._deliver(account, due, list(fresh.values()), now, zone)

    async def _keep_current(
        self, account: int, setting: Setting, notes: list[DraftNote], now: float, end: float
    ) -> list[DraftNote]:
        """``notes`` with each Sleeper draft due within a day read again, so that a time
        changed on the day is found (ESPN's date comes only from the person's visit)."""
        self._tried = {k: at for k, at in self._tried.items() if now - at < READ_SOON_SECONDS}
        stale = [
            n
            for n in notes
            if n.platform == "sleeper"
            and 0 < n.start - now <= DAY_BEFORE
            and now - n.seen >= READ_SOON_SECONDS
            and (account, n.league_id) not in self._tried
        ]
        if not stale:
            return notes
        username = await self._username(account, setting)
        fresh = {(n.platform, n.league_id): n for n in notes}
        for note in stale:
            self._tried[account, note.league_id] = now
            read = await self._read_again(account, username, note, end)
            if read is not None:
                fresh[note.platform, note.league_id] = replace(updated(note, read), seen=now)
        found = list(fresh.values())
        if found != notes and not await asyncio.to_thread(self.store.keep_drafts, account, found):
            return notes
        return found

    async def _read_again(
        self, account: int, username: str, note: DraftNote, end: float
    ) -> Upcoming | None:
        try:
            clock = asyncio.get_running_loop()
            async with asyncio.timeout_at(min(clock.time() + READ_SECONDS, end)):
                if note.platform == "sleeper":
                    return await self.finder.sleeper_draft(username, note)
                found = await self.finder.espn(account)
        except Exception as exc:  # what the daily look read stands
            log.warning("phone alerts: a draft wasn't read again (%s)", type(exc).__name__)
            return None
        return next((d for d in found or [] if d.league_id == note.league_id), None)

    async def _deliver(
        self,
        account: int,
        due: list[tuple[str, DraftNote]],
        before: list[DraftNote],
        now: float,
        zone: str,
    ) -> None:
        if not await deliver(
            self.store, self.sender, account, due, now, zone, delivered=self.delivered
        ):
            # Nothing got through: leave it due, so the next check tries again.
            await asyncio.to_thread(self.store.keep_drafts, account, before)


async def deliver(
    store: PushStore,
    sender: Sender,
    account: int,
    due: list[tuple[str, DraftNote]],
    now: float,
    zone: str,
    *,
    delivered: Callable[[int], None] | None = None,
) -> bool:
    """Send the reminders due to the account's phones. ``False``: nothing got through and
    it is worth another try."""
    told = message(due, now, zone)
    # Two messages for one time must not share a tag: the phone would keep only the later,
    # without a sound. The league is named as the store hashes it.
    first = min((note for _, note in due), key=lambda note: note.start)
    told["tag"] += f"-{store.tag_of(first.platform, first.league_id)}"
    # On the screen until the last draft it names has started.
    until = int(max(note.start for _, note in due))
    whole = {**told, "until": until}
    payload = json.dumps(whole, ensure_ascii=False).encode()
    ttl = max(60, int(min(note.start for _, note in due) - now))
    outcomes = []
    for device in await asyncio.to_thread(store.devices, account):
        outcome = await sender.send(device, payload, ttl=ttl)
        outcomes.append(outcome)
        if outcome is Delivery.GONE:
            await asyncio.to_thread(store.drop_gone, account, device.endpoint)
    await kept_messages.keep(
        store,
        account,
        whole,
        sent=Delivery.SENT in outcomes,
        about=[
            f"draft:{store.tag_of(note.platform, note.league_id)}:{what}:{note.start}"
            for what, note in due
        ],
        yahoo=any(note.platform == "yahoo" for _, note in due),
    )
    if Delivery.SENT in outcomes and delivered is not None:
        await asyncio.to_thread(delivered, account)
    return not outcomes or Delivery.SENT in outcomes or Delivery.FAILED not in outcomes


class AppDraftFinder:
    def __init__(
        self,
        service: WaiverService,
        espn: Callable[[int], Awaitable[list[tuple[KeptLeague, float]]]],
        clock: Callable[[], float],
    ) -> None:
        """``espn``: the account's kept ESPN league pages, each with its age in seconds."""
        self._service = service
        self._espn = espn
        self._clock = clock

    async def sleeper(self, username: str) -> list[Upcoming] | None:
        client = self._service.client
        try:
            state = await client.get_raw_nfl_state()
            season = str(state.get("league_season") or state.get("season") or "")
            if not season.isdecimal():
                return None
            user = await client.get_user(username)
            out: list[Upcoming] = []
            for league in await client.get_user_leagues(user.user_id, season):
                if league.sport not in (None, "nfl") or league.status not in (
                    "pre_draft",
                    "drafting",
                ):
                    continue
                if len(out) >= MAX_DRAFTS:
                    break
                if league.draft_id:
                    name = clean_title(league.name or "")
                    out.append(
                        await self._draft(user.user_id, league.league_id, league.draft_id, name)
                    )
        except Exception as exc:  # Sleeper down, a bad name: keep what was found before
            log.warning("phone alerts: Sleeper drafts weren't listed (%s)", type(exc).__name__)
            return None
        return out

    async def _draft(self, user_id: str, league_id: str, draft_id: str, name: str) -> Upcoming:
        draft = await self._service.client.get_draft(draft_id, fresh=True)
        ahead = draft.status == MOCK_STATUS and draft.start_time is not None
        auction = draft.type == "auction"
        moved, timer = 0.0, 0
        if draft.status in UNDER_WAY:
            timer = draft.settings.pick_timer or 0
            moved = max(draft.last_picked or 0, draft.start_time or 0) / 1000 or self._clock()
        return Upcoming(
            "sleeper",
            league_id,
            draft_id,
            name,
            start=draft.start_time / 1000 if ahead and draft.start_time else 0.0,
            slot=0 if auction else (draft.draft_order or {}).get(user_id, 0),
            seen=self._clock(),
            moved=moved,
            timer=timer,
        )

    async def sleeper_draft(self, username: str, note: DraftNote) -> Upcoming | None:
        if not note.draft_id:
            return None
        user_id = (await self._service.client.get_user(username)).user_id if username else ""
        return await self._draft(user_id, note.league_id, note.draft_id, note.name)

    async def espn(self, account: int) -> list[Upcoming] | None:
        try:
            kept = await self._espn(account)
        except Exception as exc:
            log.warning("phone alerts: ESPN drafts weren't listed (%s)", type(exc).__name__)
            return None
        newest = max((k.season for k, _ in kept), default=0)
        return [self._espn_one(k, age) for k, age in kept if k.season == newest]

    def _espn_one(self, kept: KeptLeague, age: float) -> Upcoming:
        settings = kept.league.settings.draft_settings
        date = None if kept.league.draft_detail.drafted else espn_draft_date(kept)
        order = settings.pick_order
        auction = (settings.type or "").upper() == "AUCTION"
        mine = not auction and kept.team_id in order
        return Upcoming(
            "espn",
            kept.league_id,
            name=clean_title(kept.league.settings.name or ""),
            start=date / 1000 if date else 0.0,
            slot=order.index(kept.team_id) + 1 if mine else 0,
            seen=self._clock() - age,
        )
