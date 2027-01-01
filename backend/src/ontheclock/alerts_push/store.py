"""The phones that asked for alerts, sealed on the volume beside the accounts file.

One SQLite file holds the server's signing key and each account's push subscriptions.
Every value is sealed with ``ONTHECLOCK_DATA_KEY`` and bound to its row, and a device is
named by a keyed hash of its address, so a copy of the volume shows no address. Without
the data key the feature is off; a file an earlier run made is still opened, so deleting
an account removes its phones.
"""

from __future__ import annotations

import contextlib
import json
import logging
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

from ontheclock.alerts_push.webpush import Subscription, VapidKey
from ontheclock.damaged import DataHealth, opened_or_replaced, verify
from ontheclock.sealing import DataKey, SealError
from ontheclock.sqlite_erase import erase_deleted, erase_earlier, erase_log

log = logging.getLogger(__name__)

PUSH_FILE = "phone_alerts.sqlite3"
MAX_DEVICES = 5
"""Per account; a sixth phone takes the place of the one added longest ago."""
MAX_LEAGUES = 10
"""Per account."""
LOOK_EVERY_SECONDS = 24 * 3600.0
"""How often the leagues of an account with "Alert me for all my leagues" are looked up."""
RETRY_SECONDS = 3600.0
"""When a look-up failed, the next one is due this long after."""
SENT_KEEP_SECONDS = 14 * 24 * 3600.0
MESSAGE_KEEP_SECONDS = 14 * 24 * 3600.0
"""How long a message can be read again in the app."""
MAX_MESSAGES = 40
"""Per account; the oldest goes first."""
BUSY_TIMEOUT_MS = 2000

_SCHEMA = """
CREATE TABLE IF NOT EXISTS server (name TEXT PRIMARY KEY, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS devices (
    device TEXT PRIMARY KEY,
    account INTEGER NOT NULL,
    added REAL NOT NULL,
    data BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS leagues (
    account INTEGER NOT NULL,
    league TEXT NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (account, league)
);
CREATE TABLE IF NOT EXISTS account_alerts (
    account INTEGER PRIMARY KEY,
    data BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS sent (
    account INTEGER NOT NULL,
    league TEXT NOT NULL,
    kickoff REAL NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (account, league, kickoff)
);
CREATE TABLE IF NOT EXISTS drafts (
    account INTEGER NOT NULL,
    draft TEXT NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (account, draft)
);
CREATE TABLE IF NOT EXISTS dropped_phones (account INTEGER PRIMARY KEY, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS statuses (account INTEGER PRIMARY KEY, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS finals (account INTEGER PRIMARY KEY, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS scores (account INTEGER PRIMARY KEY, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS messages (
    account INTEGER NOT NULL,
    at REAL NOT NULL,
    tag TEXT NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (account, tag)
);
"""
_KEY_CONTEXT = "phone-alerts\nsigning-key"
_SIGNING_KEY = "SELECT data FROM server WHERE name = 'vapid'"


@dataclass(frozen=True)
class League:
    """A league that asked for alerts."""

    platform: str
    league_id: str = field(repr=False)
    username: str = field(default="", repr=False)
    """Whose team (Sleeper)."""
    teams: tuple[str, ...] = ()
    """The NFL teams on the roster when it was last read: which kickoffs matter when
    it can't be read."""
    week: int = 0
    """The NFL week of that read."""
    waivers: bool = False
    """Also alert on Sunday about waiver moves."""
    zone: str = ""
    """The person's time zone, for saying when an ESPN league was read."""
    warned: int = 0
    """The week (season * 100 + week) they were last told it couldn't be checked."""
    deadline: str = ""
    """The trade deadline last told, as :mod:`~ontheclock.alerts_push.deadline_day`
    writes it; another one (the commissioner moved it, or a new season) is told again."""
    title: str = field(default="", repr=False)
    """What the league was called when last read (Sleeper: its name; ESPN: the person's own
    team), to say which league a line is about when two or more are on."""
    auto: bool = False
    """Found by "Alert me for all my leagues" rather than ticked by the person: the daily
    look adds and drops these, and never touches a ticked one."""
    season: int = 0
    """ESPN: the season it was found for. A found ESPN league stays when a look finds
    nothing (the extension's read expires after 7 days) until a newer season's are found."""
    last_week: int = 0
    """ESPN: the league's last week (season * 100 + week) as a read said it, 0 when none has.
    Reads expire after 7 days; this still says that a finished league is finished."""
    recap: bool = False
    """Also alert on Tuesday when the week's recap is ready."""
    recap_week: int = 0
    """The week (season * 100 + week) whose recap was last told."""
    kickoff: bool = True
    """Alerted before kickoff, and on Saturday evening."""
    muted: bool = False
    """Left out on the alerts settings: kept, so it can be put back, but nothing is sent."""
    status: bool = False
    """Also alert when a player on the team is ruled out or back (issue #2106)."""
    scores: bool = False
    """Also alert when a starter scores a touchdown (issue #2276)."""

    @property
    def wants_scores(self) -> bool:
        """Not Yahoo's: what was told is kept, and nothing Yahoo said is."""
        return self.scores and not self.muted and self.platform != "yahoo"

    @property
    def wants_kickoff(self) -> bool:
        return self.kickoff and not self.muted

    @property
    def wants_waivers(self) -> bool:
        """The waiver alerts, and the message before the trade deadline."""
        return self.waivers and not self.muted

    @property
    def wants_status(self) -> bool:
        """Not Yahoo's: what was last seen is kept, and nothing Yahoo said is."""
        return self.status and not self.muted and self.platform != "yahoo"

    @property
    def wants_recap(self) -> bool:
        return self.recap and not self.muted


@dataclass(frozen=True)
class Setting:
    """An account's "Alert me for all my leagues" switch (``chosen`` False: never touched,
    so only the leagues ticked by hand are watched, as before the switch existed)."""

    chosen: bool = False
    on: bool = False
    waivers: bool = False
    """Also the Sunday and Monday waiver alerts, for the leagues the switch finds."""
    username: str = field(default="", repr=False)
    """The Sleeper username whose leagues are looked up (kept once per account)."""
    zone: str = ""
    looked: float = 0.0
    """When the leagues were last looked up (epoch seconds; the next look is due a day
    later)."""
    tried: float = 0.0
    """When a look was last tried, even if it failed: opening the card waits at least ten
    minutes between tries."""
    excluded: frozenset[str] = frozenset()
    """Leagues turned off by hand while the switch is on (hashed league tags)."""
    left_out: tuple[tuple[str, str, str], ...] = ()
    """Found but not watched because the account is at :data:`MAX_LEAGUES`:
    ``(platform, league id, name)``."""
    drafts: bool = False
    """"Remind me before my drafts"."""
    drafts_looked: float = 0.0
    """When the drafts' dates were last looked up."""
    near: bool = False
    """"When my pick is near" (:mod:`.pick_near`)."""
    news: bool = False
    """The weekly message about the off-season news in the leagues (:mod:`.news_day`)."""
    news_told: int = 0
    """The week (year * 100 + week) it was last told."""
    near_told: tuple[str, ...] = ()
    """The turns already told of, ``<draft tag>:<pick>``, newest last."""
    kickoff: bool = True
    """With :attr:`waivers` and :attr:`recap`: what a league added later starts with."""
    recap: bool = False
    status: bool = False
    scores: bool = False
    score_theirs: bool = False
    """With :attr:`scores`: also the opponent's touchdowns."""
    score_tens: bool = False
    """With :attr:`scores`: also each ten points a starter of mine passes."""
    yahoo_told: tuple[tuple[str, str, float], ...] = ()
    """The reminders sent before a Yahoo draft: ``(hashed league tag, "day" or "hour",
    when it was sent)``. Nothing Yahoo said is in it."""


@dataclass(frozen=True)
class DraftNote:
    """One league's draft, as last read, and what was said about it. The three ``_for``
    and ``told`` are start times (epoch seconds; 0: nothing said)."""

    platform: str
    league_id: str = field(repr=False)
    draft_id: str = field(default="", repr=False)
    name: str = field(default="", repr=False)
    start: float = 0.0
    slot: int = 0
    seen: float = 0.0
    """When the date was read (ESPN: when the extension sent it)."""
    day_for: float = 0.0
    hour_for: float = 0.0
    told: float = 0.0


@dataclass(frozen=True)
class Found:
    """A league the switch found for an account."""

    platform: str
    league_id: str = field(repr=False)
    title: str = field(default="", repr=False)
    ready: bool = True
    """It has a set lineup to read (ESPN: a read of it with the lineup); listed first."""
    season: int = 0
    """ESPN: the season the league was read for."""


@dataclass(frozen=True)
class Told:
    """What was sent for one league's kickoff."""

    count: int = 0
    out: frozenset[str] = frozenset()
    """The starters already named."""
    checked: bool = False
    """Whether the lineup was read at all while the kickoff was near."""
    last: float = 0.0
    """When the last message for this kickoff went out (epoch seconds; 0 if unknown)."""
    reminded: bool = False
    """Whether the one reminder for this kickoff was sent."""
    added: frozenset[str] = frozenset()
    """The free players a message said to add, so the Sunday waiver alert doesn't again."""


@dataclass(frozen=True)
class Message:
    """A message as it was sent to the account's phones."""

    tag: str
    title: str = field(repr=False)
    body: str = field(repr=False)
    url: str = field(default="", repr=False)
    until: int = 0
    """The moment it stops mattering (epoch seconds); 0: it doesn't."""
    sent: bool = False
    """Whether at least one phone's push service took it."""
    about: frozenset[str] = frozenset()
    """What it is about, so that a later try of one that no phone took replaces it."""
    at: float = 0.0
    """When it was composed; set by the store."""


Kind = Literal["kickoff", "waivers", "recap", "status", "scores"]
"""One kind of league alert (draft reminders are their own switch)."""


def _with_kind[T: (League, Setting)](kept: T, kind: Kind, on: bool) -> T:
    if kind == "kickoff":
        return replace(kept, kickoff=on)
    if kind == "waivers":
        return replace(kept, waivers=on)
    if kind == "status":
        return replace(kept, status=on)
    if kind == "scores":
        return replace(kept, scores=on)
    return replace(kept, recap=on)


def _memory_context(table: str, account: int) -> str:
    return f"phone-alerts\n{table}\n{account}"


def _number(league_id: str) -> int:
    return int(league_id) if league_id.isdecimal() else 0


class PushStore:
    """Safe to call from any thread. A failure raises: a person who turns alerts on or
    off must not be told it worked when it didn't."""

    def __init__(
        self, path: Path, *, key: DataKey | None, clock: Callable[[], float] = time.time
    ) -> None:
        self.path = path
        self._data_key = key
        self._clock = clock
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        try:
            self._db.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
            verify(self._db)  # junk or a cut-short file raises sqlite3.DatabaseError here
            erase_deleted(self._db)
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.executescript(_SCHEMA)
            erase_earlier(self._db)
        except BaseException:
            self._db.close()
            raise

    @property
    def usable(self) -> bool:
        """Whether there is a data key, so things can be read and saved."""
        return self._data_key is not None

    @property
    def _key(self) -> DataKey:
        if self._data_key is None:
            raise SealError("no data key: phone alerts are off")
        return self._data_key

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @contextlib.contextmanager
    def _writing(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
                self._db.execute("COMMIT")
            except BaseException:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise

    def _erase(self) -> None:
        with self._lock:
            erase_log(self._db)

    def signing_key(self) -> VapidKey:
        """The server's key, made on the first call and kept. Raises
        :class:`~ontheclock.sealing.SealError` when the data key can't open it, and
        deletes nothing: with the old data key set back, every phone works again
        (#1297)."""
        with self._writing() as db:
            row = db.execute(_SIGNING_KEY).fetchone()
            return self._new_key(db) if row is None else self._opened_key(row[0])

    def drop_unreadable(self) -> int | None:
        """For a data key lost for good. If the signing key can't be opened, make a new
        one and forget what was kept under the old one; returns how many phones that was.
        ``None``, and nothing changes, when the key opens (or there is no data key)."""
        if not self.usable:
            return None
        with self._writing() as db:
            row = db.execute(_SIGNING_KEY).fetchone()
            if row is None:
                return None
            try:
                self._opened_key(row[0])
                return None
            except SealError:
                pass
            phones = int(db.execute("SELECT COUNT(*) FROM devices").fetchone()[0])
            for table in (
                "devices",
                "leagues",
                "sent",
                "account_alerts",
                "drafts",
                "messages",
                "statuses",
                "finals",
                "scores",
                "dropped_phones",
            ):
                db.execute(f"DELETE FROM {table}")  # noqa: S608
            self._new_key(db)
        self._erase()
        return phones

    def _opened_key(self, data: bytes) -> VapidKey:
        try:
            return VapidKey.from_bytes(self._key.open_bytes(data, _KEY_CONTEXT))
        except ValueError as exc:
            raise SealError("the phone alerts signing key can't be read") from exc

    def _new_key(self, db: sqlite3.Connection) -> VapidKey:
        made = VapidKey.new()
        db.execute(
            "INSERT OR REPLACE INTO server VALUES ('vapid', ?)",
            (self._key.seal_bytes(made.to_bytes(), _KEY_CONTEXT),),
        )
        return made

    @staticmethod
    def _context(account: int, device: str) -> str:
        return f"phone-alerts\n{account}\n{device}"

    def add(self, account: int, subscription: Subscription) -> None:
        """Keep a phone for ``account``. One phone notifies one account: if another had
        it (someone else signed in on it), that one loses it."""
        device = self._key.tag(subscription.endpoint)
        data = json.dumps(
            {
                "endpoint": subscription.endpoint,
                "p256dh": subscription.p256dh,
                "auth": subscription.auth,
            }
        ).encode()
        with self._writing() as db:
            db.execute(
                "INSERT OR REPLACE INTO devices VALUES (?, ?, ?, ?)",
                (
                    device,
                    account,
                    self._clock(),
                    self._key.seal_bytes(data, self._context(account, device)),
                ),
            )
            db.execute(
                "DELETE FROM devices WHERE account = ? AND device NOT IN (SELECT device FROM "
                "devices WHERE account = ? ORDER BY added DESC, rowid DESC LIMIT ?)",
                (account, account, MAX_DEVICES),
            )
            db.execute("DELETE FROM dropped_phones WHERE account = ?", (account,))
        self._erase()

    def devices(self, account: int) -> list[Subscription]:
        """The account's phones. A row that can't be opened is left out."""
        with self._lock:
            rows = self._db.execute(
                "SELECT device, data FROM devices WHERE account = ? ORDER BY added", (account,)
            ).fetchall()
        out: list[Subscription] = []
        for device, data in rows:
            try:
                told = json.loads(self._key.open_bytes(data, self._context(account, device)))
                out.append(Subscription(told["endpoint"], told["p256dh"], told["auth"]))
            except (SealError, ValueError, KeyError, TypeError):
                log.warning("phone alerts: a saved phone can't be opened")
        return out

    def accounts_with_a_phone(self) -> int:
        """How many accounts have alerts on for at least one phone."""
        with self._lock:
            row = self._db.execute("SELECT COUNT(DISTINCT account) FROM devices").fetchone()
        return int(row[0])

    def leagues_watched(self) -> int:
        """How many leagues all accounts have on, of every platform."""
        with self._lock:
            row = self._db.execute("SELECT COUNT(*) FROM leagues").fetchone()
        return int(row[0])

    def remove(self, account: int, endpoint: str) -> bool:
        with self._writing() as db:
            gone = db.execute(
                "DELETE FROM devices WHERE account = ? AND device = ?",
                (account, self._key.tag(endpoint)),
            ).rowcount
        if gone:
            self._erase()
        return bool(gone)

    def drop_gone(self, account: int, endpoint: str) -> None:
        """Forget a phone the push service says is gone, and keep when, so the person
        can be told. A phone turned off by the person goes through :meth:`remove`."""
        with self._writing() as db:
            gone = db.execute(
                "DELETE FROM devices WHERE account = ? AND device = ?",
                (account, self._key.tag(endpoint)),
            ).rowcount
            if gone:
                db.execute(
                    "INSERT OR REPLACE INTO dropped_phones VALUES (?, ?)",
                    (account, self._clock()),
                )
        if gone:
            self._erase()

    def dropped_at(self, account: int) -> float | None:
        """When a push service last dropped a phone of the account, since a phone was
        last added; ``None``: none has."""
        with self._lock:
            row = self._db.execute(
                "SELECT at FROM dropped_phones WHERE account = ?", (account,)
            ).fetchone()
        return None if row is None else float(row[0])

    def remove_all(self, account: int) -> int:
        """Forget every phone of the account (its leagues and settings stay). How many."""
        with self._writing() as db:
            gone = db.execute("DELETE FROM devices WHERE account = ?", (account,)).rowcount
            # Turning alerts off everywhere is the person's own word: nothing left to tell.
            db.execute("DELETE FROM dropped_phones WHERE account = ?", (account,))
        if gone:
            self._erase()
        return gone

    def _league_key(self, platform: str, league_id: str) -> str:
        return self._key.tag(f"{platform}\n{league_id}")

    @staticmethod
    def _league_context(account: int, league: str) -> str:
        return f"phone-alerts-league\n{account}\n{league}"

    def watch(self, account: int, league: League) -> bool:
        """Keep ``league`` (or what was last read of it). ``False``: the account has
        :data:`MAX_LEAGUES` others already."""
        tag = self._league_key(league.platform, league.league_id)
        with self._writing() as db:
            # Switching a setting on or off doesn't forget the name last read, the trade
            # deadline or recap already told, or that an ESPN league is over.
            row = db.execute(
                "SELECT data FROM leagues WHERE account = ? AND league = ?", (account, tag)
            ).fetchone()
            kept = None if row is None else self._opened_league(account, tag, row[0])
            if kept is not None:
                league = replace(
                    league,
                    title=league.title or kept.title,
                    deadline=kept.deadline,
                    last_week=league.last_week or kept.last_week,
                    recap_week=kept.recap_week,
                )
            sealed = self._sealed_league(db, account, tag, league)
            others = db.execute(
                "SELECT COUNT(*) FROM leagues WHERE account = ? AND league != ?", (account, tag)
            ).fetchone()[0]
            if others >= MAX_LEAGUES:
                # A league ticked by hand takes the place of one the switch found.
                found = [
                    t
                    for t, data in db.execute(
                        "SELECT league, data FROM leagues WHERE account = ? AND league != ? "
                        "ORDER BY rowid DESC",
                        (account, tag),
                    ).fetchall()
                    if (x := self._opened_league(account, t, data)) is not None and x.auto
                ]
                if not found:
                    return False
                db.execute(
                    "DELETE FROM leagues WHERE account = ? AND league = ?", (account, found[0])
                )
                db.execute("DELETE FROM sent WHERE account = ? AND league = ?", (account, found[0]))
            db.execute("INSERT OR REPLACE INTO leagues VALUES (?, ?, ?)", (account, tag, sealed))
        return True

    def _kept_over(self, row: tuple[bytes] | None, context: str, fields: dict[str, Any]) -> bytes:
        """``fields`` sealed, with whatever else the record in ``row`` held. A newer
        version may have written fields this one doesn't know (a switch a person turned
        off, say): going back to this version must not drop them."""
        older: dict[str, Any] = {}
        if row is not None:
            try:
                opened = json.loads(self._key.open_bytes(row[0], context))
                if isinstance(opened, dict):
                    older = opened
            except (SealError, ValueError):
                pass
        return self._key.seal_bytes(json.dumps({**older, **fields}).encode(), context)

    def _sealed_league(
        self, db: sqlite3.Connection, account: int, tag: str, league: League
    ) -> bytes:
        row = db.execute(
            "SELECT data FROM leagues WHERE account = ? AND league = ?", (account, tag)
        ).fetchone()
        return self._kept_over(
            row,
            self._league_context(account, tag),
            {
                "platform": league.platform,
                "leagueId": league.league_id,
                "username": league.username,
                "teams": list(league.teams),
                "week": league.week,
                "waivers": league.waivers,
                "zone": league.zone,
                "warned": league.warned,
                "deadline": league.deadline,
                "title": league.title,
                "auto": league.auto,
                "season": league.season,
                "lastWeek": league.last_week,
                "recap": league.recap,
                "recapWeek": league.recap_week,
                "kickoff": league.kickoff,
                "muted": league.muted,
                "status": league.status,
                "scores": league.scores,
            },
        )

    def remember(self, account: int, league: League) -> None:
        """Save what was read of a league, only if it is still asked for (the person
        may have turned it off while it was being read). What they asked for is left
        as it is now, not as it was when the read began."""
        tag = self._league_key(league.platform, league.league_id)
        with self._writing() as db:
            row = db.execute(
                "SELECT data FROM leagues WHERE account = ? AND league = ?", (account, tag)
            ).fetchone()
            if row is None:
                return
            kept = self._opened_league(account, tag, row[0])
            if kept is not None:
                league = replace(
                    league,
                    waivers=kept.waivers,
                    kickoff=kept.kickoff,
                    muted=kept.muted,
                    auto=kept.auto,
                    deadline=kept.deadline,
                    recap=kept.recap,
                    recap_week=kept.recap_week,
                    status=kept.status,
                    scores=kept.scores,
                )
            sealed = self._sealed_league(db, account, tag, league)
            db.execute(
                "UPDATE leagues SET data = ? WHERE account = ? AND league = ?",
                (sealed, account, tag),
            )

    def mark_recap(self, account: int, league: League, week: int) -> bool:
        """Note that ``week``'s recap is told. ``False``, and nothing noted: the league
        no longer asks for recaps."""
        return self._mark(
            account,
            league,
            lambda kept: replace(kept, recap_week=week) if kept.wants_recap else None,
        )

    def mark_deadline(self, account: int, league: League, deadline: str) -> bool:
        """Note that this trade ``deadline`` is told. ``False``, and nothing noted: the
        league no longer asks for the waiver messages it belongs to."""
        return self._mark(
            account,
            league,
            lambda kept: replace(kept, deadline=deadline) if kept.wants_waivers else None,
        )

    def _mark(
        self, account: int, league: League, change: Callable[[League], League | None]
    ) -> bool:
        """Save ``change`` of the league as it is kept now; ``False``, and nothing saved,
        when it is no longer kept or ``change`` says ``None``."""
        tag = self._league_key(league.platform, league.league_id)
        with self._writing() as db:
            row = db.execute(
                "SELECT data FROM leagues WHERE account = ? AND league = ?", (account, tag)
            ).fetchone()
            kept = None if row is None else self._opened_league(account, tag, row[0])
            changed = None if kept is None else change(kept)
            if changed is None:
                return False
            sealed = self._sealed_league(db, account, tag, changed)
            db.execute(
                "UPDATE leagues SET data = ? WHERE account = ? AND league = ?",
                (sealed, account, tag),
            )
        return True

    def unwatch(self, account: int, platform: str, league_id: str) -> None:
        tag = self._league_key(platform, league_id)
        with self._writing() as db:
            db.execute("DELETE FROM leagues WHERE account = ? AND league = ?", (account, tag))
            db.execute("DELETE FROM sent WHERE account = ? AND league = ?", (account, tag))
        self._erase()

    def set_kind(self, account: int, kind: Kind, on: bool) -> None:
        """Switch one kind of alert for every league kept, and for those added later."""
        with self._writing() as db:
            row = db.execute(
                "SELECT data FROM account_alerts WHERE account = ?", (account,)
            ).fetchone()
            setting = self._opened_setting(account, row[0]) if row is not None else Setting()
            db.execute(
                "INSERT OR REPLACE INTO account_alerts VALUES (?, ?)",
                (account, self._sealed_setting(db, account, _with_kind(setting, kind, on))),
            )
            for tag, data in db.execute(
                "SELECT league, data FROM leagues WHERE account = ?", (account,)
            ).fetchall():
                league = self._opened_league(account, tag, data)
                if league is not None:
                    sealed = self._sealed_league(db, account, tag, _with_kind(league, kind, on))
                    db.execute(
                        "UPDATE leagues SET data = ? WHERE account = ? AND league = ?",
                        (sealed, account, tag),
                    )
            if kind == "status" and not on:  # turned on again, it starts afresh
                db.execute("DELETE FROM statuses WHERE account = ?", (account,))
            if kind == "scores" and not on:
                db.execute("DELETE FROM scores WHERE account = ?", (account,))

    def score_memory(self, account: int) -> object:
        """What the touchdown check has told the account, or ``None``."""
        return self._memory("scores", account)

    def keep_score_memory(self, account: int, memory: object) -> None:
        self._keep_memory("scores", account, memory)

    def status_memory(self, account: int) -> object:
        """What the status check knew of the account's players, or ``None``."""
        return self._memory("statuses", account)

    def keep_status_memory(self, account: int, memory: object) -> None:
        """Save ``memory`` (``None``: forget it)."""
        self._keep_memory("statuses", account, memory)

    def final_memory(self, account: int) -> object:
        """What the final score check keeps for the account, or ``None``."""
        return self._memory("finals", account)

    def keep_final_memory(self, account: int, memory: object) -> None:
        self._keep_memory("finals", account, memory)

    def _memory(self, table: str, account: int) -> object:
        with self._lock:
            row = self._db.execute(
                f"SELECT data FROM {table} WHERE account = ?",  # noqa: S608 - our own names
                (account,),
            ).fetchone()
        if row is None:
            return None
        try:
            return json.loads(self._key.open_bytes(row[0], _memory_context(table, account)))
        except (SealError, ValueError):
            log.warning("phone alerts: a check's memory can't be opened")
            return None

    def _keep_memory(self, table: str, account: int, memory: object) -> None:
        with self._writing() as db:
            if memory is None:
                db.execute(f"DELETE FROM {table} WHERE account = ?", (account,))  # noqa: S608
                return
            sealed = self._key.seal_bytes(
                json.dumps(memory).encode(), _memory_context(table, account)
            )
            db.execute(f"INSERT OR REPLACE INTO {table} VALUES (?, ?)", (account, sealed))  # noqa: S608

    def mute(self, account: int, platform: str, league_id: str, muted: bool) -> None:
        """Leave a kept league out, or put it back. Nothing for a league that isn't kept."""
        league = League(platform, league_id)
        self._mark(account, league, lambda kept: replace(kept, muted=muted))

    def leagues(self, account: int) -> list[League]:
        with self._lock:
            rows = self._db.execute(
                "SELECT league, data FROM leagues WHERE account = ? ORDER BY rowid", (account,)
            ).fetchall()
        opened = (self._opened_league(account, tag, data) for tag, data in rows)
        return [league for league in opened if league is not None]

    def _opened_league(self, account: int, tag: str, data: bytes) -> League | None:
        """A saved row, or ``None`` when it can't be opened."""
        try:
            told = json.loads(self._key.open_bytes(data, self._league_context(account, tag)))
            return League(
                told["platform"],
                told["leagueId"],
                told["username"],
                tuple(told["teams"]),
                told["week"],
                waivers=bool(told.get("waivers", False)),
                zone=told.get("zone", ""),
                warned=told.get("warned", 0),
                deadline=str(told.get("deadline", "")),
                title=str(told.get("title", "")),
                auto=bool(told.get("auto", False)),
                season=int(told.get("season", 0)),
                last_week=int(told.get("lastWeek", 0)),
                recap=bool(told.get("recap", False)),
                recap_week=int(told.get("recapWeek", 0)),
                kickoff=bool(told.get("kickoff", True)),
                muted=bool(told.get("muted", False)),
                status=bool(told.get("status", False)),
                scores=bool(told.get("scores", False)),
            )
        except (SealError, ValueError, KeyError, TypeError):
            log.warning("phone alerts: a saved league can't be opened")
            return None

    def listening(self) -> list[int]:
        """Accounts with both a phone and a league: who the loop looks at."""
        with self._lock:
            rows = self._db.execute(
                "SELECT DISTINCT account FROM leagues WHERE account IN "
                "(SELECT account FROM devices) ORDER BY account"
            ).fetchall()
        return [int(r[0]) for r in rows]

    @staticmethod
    def _told_context(account: int, league: str, kickoff: float) -> str:
        return f"phone-alerts-sent\n{account}\n{league}\n{kickoff}"

    def told(self, account: int, league: League, kickoff: float) -> Told:
        tag = self._league_key(league.platform, league.league_id)
        with self._lock:
            row = self._db.execute(
                "SELECT data FROM sent WHERE account = ? AND league = ? AND kickoff = ?",
                (account, tag, kickoff),
            ).fetchone()
        if row is None:
            return Told()
        try:
            data = json.loads(
                self._key.open_bytes(row[0], self._told_context(account, tag, kickoff))
            )
            return Told(
                data["count"],
                frozenset(data["out"]),
                data["checked"],
                float(data.get("last", 0.0)),
                bool(data.get("reminded", False)),
                frozenset(str(x) for x in data.get("added", [])),
            )
        except (SealError, ValueError, KeyError, TypeError):
            # Can't tell what was sent: say nothing more rather than repeat it.
            return Told(count=99, checked=True)

    def drop_old_sent(self) -> None:
        """Sent records and kept messages past their time go. :meth:`tell` and
        :meth:`keep_message` drop them too, but say nothing from February to August."""
        with self._writing() as db:
            gone = db.execute(
                "DELETE FROM sent WHERE kickoff < ?", (self._clock() - SENT_KEEP_SECONDS,)
            ).rowcount
            gone += db.execute(
                "DELETE FROM messages WHERE at < ?", (self._clock() - MESSAGE_KEEP_SECONDS,)
            ).rowcount
        if gone:
            self._erase()

    def tell(self, account: int, league: League, kickoff: float, told: Told) -> None:
        tag = self._league_key(league.platform, league.league_id)
        fields = {
            "count": told.count,
            "out": sorted(told.out),
            "checked": told.checked,
            "last": told.last,
            "reminded": told.reminded,
            "added": sorted(told.added),
        }
        with self._writing() as db:
            row = db.execute(
                "SELECT data FROM sent WHERE account = ? AND league = ? AND kickoff = ?",
                (account, tag, kickoff),
            ).fetchone()
            sealed = self._kept_over(row, self._told_context(account, tag, kickoff), fields)
            db.execute("DELETE FROM sent WHERE kickoff < ?", (self._clock() - SENT_KEEP_SECONDS,))
            # Only while the league is still kept: it may have been turned off, or the
            # account deleted, while it was being read.
            db.execute(
                "INSERT OR REPLACE INTO sent SELECT ?, ?, ?, ? WHERE EXISTS "
                "(SELECT 1 FROM leagues WHERE account = ? AND league = ?)",
                (
                    account,
                    tag,
                    kickoff,
                    sealed,
                    account,
                    tag,
                ),
            )

    # ------------------------------------------------ messages, to read them again

    @staticmethod
    def _message_context(account: int, tag: str) -> str:
        return f"phone-alerts-message\n{account}\n{tag}"

    def _opened_message(self, account: int, tag: str, at: float, data: bytes) -> Message | None:
        try:
            told = json.loads(self._key.open_bytes(data, self._message_context(account, tag)))
            return Message(
                tag,
                str(told["title"]),
                str(told["body"]),
                str(told.get("url", "")),
                int(told.get("until", 0)),
                bool(told.get("sent", False)),
                frozenset(str(x) for x in told.get("about", [])),
                at,
            )
        except (SealError, ValueError, KeyError, TypeError):
            log.warning("phone alerts: a kept message can't be opened")
            return None

    def keep_message(self, account: int, message: Message) -> None:
        """Keep ``message``, in place of one with its tag, and of any that no phone took
        and that is about nothing else. Nothing is kept for an account with no league and
        no setting: it may have been deleted while the message was on its way."""
        now = self._clock()
        fields = {
            "title": message.title,
            "body": message.body,
            "url": message.url,
            "until": message.until,
            "sent": message.sent,
            "about": sorted(message.about),
        }
        sealed = self._key.seal_bytes(
            json.dumps(fields).encode(), self._message_context(account, message.tag)
        )
        with self._writing() as db:
            known = db.execute(
                "SELECT 1 FROM leagues WHERE account = ? UNION ALL "
                "SELECT 1 FROM account_alerts WHERE account = ? LIMIT 1",
                (account, account),
            ).fetchone()
            if known is None:
                return
            gone = 0
            for tag, at, data in db.execute(
                "SELECT tag, at, data FROM messages WHERE account = ?", (account,)
            ).fetchall():
                old = self._opened_message(account, tag, at, data)
                if old is not None and not old.sent and old.about and old.about <= message.about:
                    gone += db.execute(
                        "DELETE FROM messages WHERE account = ? AND tag = ?", (account, tag)
                    ).rowcount
            db.execute(
                "INSERT OR REPLACE INTO messages VALUES (?, ?, ?, ?)",
                (account, now, message.tag, sealed),
            )
            gone += db.execute(
                "DELETE FROM messages WHERE account = ? AND at < ?",
                (account, now - MESSAGE_KEEP_SECONDS),
            ).rowcount
            gone += db.execute(
                "DELETE FROM messages WHERE account = ? AND tag NOT IN (SELECT tag FROM messages "
                "WHERE account = ? ORDER BY at DESC, rowid DESC LIMIT ?)",
                (account, account, MAX_MESSAGES),
            ).rowcount
        if gone:
            self._erase()

    def messages(self, account: int) -> list[Message]:
        """The account's messages of the last two weeks, newest first."""
        with self._lock:
            rows = self._db.execute(
                "SELECT tag, at, data FROM messages WHERE account = ? AND at >= ? "
                "ORDER BY at DESC, rowid DESC",
                (account, self._clock() - MESSAGE_KEEP_SECONDS),
            ).fetchall()
        opened = (self._opened_message(account, tag, at, data) for tag, at, data in rows)
        return [message for message in opened if message is not None]

    def clear_messages(self, account: int) -> None:
        with self._writing() as db:
            db.execute("DELETE FROM messages WHERE account = ?", (account,))
        self._erase()

    # ------------------------------------------------ "Alert me for all my leagues"

    @staticmethod
    def _setting_context(account: int) -> str:
        return f"phone-alerts-setting\n{account}"

    def tag_of(self, platform: str, league_id: str) -> str:
        """What names a league in :attr:`Setting.excluded` (a keyed hash, not its number)."""
        return self._league_key(platform, league_id)

    def setting(self, account: int) -> Setting:
        with self._lock:
            row = self._db.execute(
                "SELECT data FROM account_alerts WHERE account = ?", (account,)
            ).fetchone()
        if row is None:
            return Setting()
        return self._opened_setting(account, row[0])

    def _opened_setting(self, account: int, data: bytes) -> Setting:
        try:
            told = json.loads(self._key.open_bytes(data, self._setting_context(account)))
            return Setting(
                chosen=bool(told.get("chosen", True)),
                on=bool(told["on"]),
                waivers=bool(told.get("waivers", False)),
                username=str(told.get("username", "")),
                zone=str(told.get("zone", "")),
                looked=float(told.get("looked", 0.0)),
                tried=float(told.get("tried", 0.0)),
                excluded=frozenset(str(x) for x in told.get("excluded", [])),
                left_out=tuple((str(a), str(b), str(c)) for a, b, c in told.get("leftOut", [])),
                drafts=bool(told.get("drafts", False)),
                drafts_looked=float(told.get("draftsLooked", 0.0)),
                near=bool(told.get("near", False)),
                news=bool(told.get("news", False)),
                news_told=int(told.get("newsTold", 0)),
                near_told=tuple(str(x) for x in told.get("nearTold", [])),
                kickoff=bool(told.get("kickoff", True)),
                recap=bool(told.get("recap", False)),
                status=bool(told.get("status", False)),
                scores=bool(told.get("scores", False)),
                score_theirs=bool(told.get("scoreTheirs", False)),
                score_tens=bool(told.get("scoreTens", False)),
                yahoo_told=tuple(
                    (str(a), str(b), float(c)) for a, b, c in told.get("yahooTold", [])
                ),
            )
        except (SealError, ValueError, KeyError, TypeError):
            log.warning("phone alerts: a saved setting can't be opened")
            return Setting()

    def _sealed_setting(self, db: sqlite3.Connection, account: int, setting: Setting) -> bytes:
        row = db.execute("SELECT data FROM account_alerts WHERE account = ?", (account,)).fetchone()
        return self._kept_over(
            row,
            self._setting_context(account),
            {
                "on": setting.on,
                "waivers": setting.waivers,
                "username": setting.username,
                "zone": setting.zone,
                "looked": setting.looked,
                "tried": setting.tried,
                "excluded": sorted(setting.excluded),
                "leftOut": [list(x) for x in setting.left_out],
                "chosen": setting.chosen,
                "drafts": setting.drafts,
                "draftsLooked": setting.drafts_looked,
                "near": setting.near,
                "news": setting.news,
                "newsTold": setting.news_told,
                "nearTold": list(setting.near_told),
                "kickoff": setting.kickoff,
                "recap": setting.recap,
                "status": setting.status,
                "scores": setting.scores,
                "scoreTheirs": setting.score_theirs,
                "scoreTens": setting.score_tens,
                "yahooTold": [list(x) for x in setting.yahoo_told],
            },
        )

    def save_setting(self, account: int, setting: Setting) -> None:
        with self._writing() as db:
            db.execute(
                "INSERT OR REPLACE INTO account_alerts VALUES (?, ?)",
                (account, self._sealed_setting(db, account, setting)),
            )

    def update_setting(
        self, account: int, change: Callable[[Setting], Setting], *, create: bool = False
    ) -> Setting:
        """Read, change and save an account's setting in one step. Only an existing row
        is changed unless ``create``: an account deleted meanwhile must not get its row
        (and the Sleeper name in it) back. Without a row, the unchanged default comes back."""
        with self._writing() as db:
            row = db.execute(
                "SELECT data FROM account_alerts WHERE account = ?", (account,)
            ).fetchone()
            if row is None and not create:
                return Setting()
            now = self._opened_setting(account, row[0]) if row is not None else Setting()
            new = change(now)
            db.execute(
                "INSERT OR REPLACE INTO account_alerts VALUES (?, ?)",
                (account, self._sealed_setting(db, account, new)),
            )
        return new

    def due_for_look(self, now: float, every: float) -> list[int]:
        """Accounts with the switch on and a phone whose leagues were last looked up
        more than ``every`` seconds ago."""
        with self._lock:
            rows = self._db.execute(
                "SELECT account, data FROM account_alerts WHERE account IN "
                "(SELECT account FROM devices) ORDER BY account"
            ).fetchall()
        due = []
        for account, data in rows:
            setting = self._opened_setting(int(account), data)
            if setting.on and now - setting.looked >= every:
                due.append(int(account))
        return due

    def sync_found(
        self,
        account: int,
        *,
        sleeper: list[Found] | None,
        espn: list[Found] | None,
        failed: bool = False,
        now: float | None = None,
    ) -> list[League]:
        """Make the account's found leagues match what was just looked up, and return the
        leagues now watched. ``None`` for a platform: it could not be looked up, so what
        was found there last time is kept. A league ticked by hand is never replaced or
        dropped; one the person turned off stays out. At most :data:`MAX_LEAGUES` in all:
        the ones ticked by hand, then those with a set lineup, then the lowest league
        number. What did not fit is saved in :attr:`Setting.left_out`."""
        stamp = self._clock() if now is None else now
        with self._writing() as db:
            row = db.execute(
                "SELECT data FROM account_alerts WHERE account = ?", (account,)
            ).fetchone()
            setting = self._opened_setting(account, row[0]) if row is not None else Setting()
            if row is None or not setting.on:
                return []
            held: dict[str, League] = {}
            for tag, data in db.execute(
                "SELECT league, data FROM leagues WHERE account = ? ORDER BY rowid", (account,)
            ).fetchall():
                opened = self._opened_league(account, tag, data)
                if opened is not None:
                    held[tag] = opened
            manual = {t: x for t, x in held.items() if not x.auto}
            candidates: list[tuple[str, Found]] = []
            for platform, found in (("sleeper", sleeper), ("espn", espn)):
                if found is None:
                    # Not looked up now: last time's leagues of that platform stay as they are.
                    candidates += [
                        (t, Found(x.platform, x.league_id, x.title, True, x.season))
                        for t, x in held.items()
                        if x.auto and x.platform == platform
                    ]
                    continue
                for item in found:
                    tag = self._league_key(item.platform, item.league_id)
                    if tag in setting.excluded or tag in manual:
                        continue
                    candidates.append((tag, item))
                if platform == "espn":
                    # ESPN forgets a league a week after its last read, so a look that
                    # misses a found league doesn't mean it is gone: it stays until
                    # leagues of a newer season are found (or the person leaves it out).
                    newest = max((f.season for f in found), default=0)
                    answered = {self._league_key(f.platform, f.league_id) for f in found}
                    candidates += [
                        (t, Found(x.platform, x.league_id, x.title, True, x.season))
                        for t, x in held.items()
                        if x.auto
                        and x.platform == "espn"
                        and t not in answered
                        and t not in setting.excluded
                        and x.season >= newest
                    ]
            seen: set[str] = set()
            unique: list[tuple[str, Found]] = []
            for tag, item in candidates:
                if tag not in seen:
                    seen.add(tag)
                    unique.append((tag, item))
            unique.sort(key=lambda pair: (not pair[1].ready, _number(pair[1].league_id)))
            room = max(0, MAX_LEAGUES - len(manual))
            chosen, left = unique[:room], unique[room:]
            keep = {tag for tag, _ in chosen}
            for tag, old in held.items():
                if old.auto and tag not in keep:
                    db.execute(
                        "DELETE FROM leagues WHERE account = ? AND league = ?", (account, tag)
                    )
                    db.execute("DELETE FROM sent WHERE account = ? AND league = ?", (account, tag))
            for tag, item in chosen:
                prev = held.get(tag)
                league = League(
                    item.platform,
                    item.league_id,
                    setting.username if item.platform == "sleeper" else "",
                    teams=prev.teams if prev else (),
                    week=prev.week if prev else 0,
                    waivers=setting.waivers,
                    zone=setting.zone,
                    warned=prev.warned if prev else 0,
                    deadline=prev.deadline if prev else "",
                    title=(prev.title if prev and prev.title else item.title),
                    auto=True,
                    season=item.season or (prev.season if prev else 0),
                    last_week=prev.last_week if prev else 0,
                    recap=prev.recap if prev else setting.recap,
                    kickoff=prev.kickoff if prev else setting.kickoff,
                    muted=prev.muted if prev else False,
                    status=prev.status if prev else setting.status,
                    scores=prev.scores if prev else setting.scores,
                    recap_week=prev.recap_week if prev else 0,
                )
                db.execute(
                    "INSERT OR REPLACE INTO leagues VALUES (?, ?, ?)",
                    (account, tag, self._sealed_league(db, account, tag, league)),
                )
            left_out = tuple((item.platform, item.league_id, item.title) for _, item in left)
            looked = stamp - LOOK_EVERY_SECONDS + RETRY_SECONDS if failed else stamp
            new = replace(setting, looked=looked, tried=stamp, left_out=left_out)
            db.execute(
                "INSERT OR REPLACE INTO account_alerts VALUES (?, ?)",
                (account, self._sealed_setting(db, account, new)),
            )
        self._erase()
        return self.leagues(account)

    # ------------------------------------------------ reminders before a draft

    def draft_accounts(self) -> list[int]:
        """Accounts with draft reminders on and a phone."""
        with self._lock:
            rows = self._db.execute(
                "SELECT account, data FROM account_alerts WHERE account IN "
                "(SELECT account FROM devices) ORDER BY account"
            ).fetchall()
        return [int(a) for a, data in rows if self._opened_setting(int(a), data).drafts]

    @staticmethod
    def _draft_context(account: int, tag: str) -> str:
        return f"phone-alerts-draft\n{account}\n{tag}"

    def near_accounts(self) -> list[int]:
        """The accounts with "When my pick is near" on and a phone."""
        with self._lock:
            rows = self._db.execute(
                "SELECT account, data FROM account_alerts WHERE account IN "
                "(SELECT account FROM devices) ORDER BY account"
            ).fetchall()
        return [int(a) for a, data in rows if self._opened_setting(int(a), data).near]

    def news_accounts(self) -> list[int]:
        """Accounts with a phone and the league news switched on."""
        with self._lock:
            rows = self._db.execute(
                "SELECT account, data FROM account_alerts WHERE account IN "
                "(SELECT account FROM devices) ORDER BY account"
            ).fetchall()
        return [int(a) for a, data in rows if self._opened_setting(int(a), data).news]

    def draft_notes(self, account: int) -> list[DraftNote]:
        with self._lock:
            rows = self._db.execute(
                "SELECT draft, data FROM drafts WHERE account = ? ORDER BY rowid", (account,)
            ).fetchall()
        out = []
        for tag, data in rows:
            try:
                opened = self._key.open_bytes(data, self._draft_context(account, tag))
                out.append(DraftNote(**json.loads(opened)))
            except (SealError, ValueError, TypeError):
                log.warning("phone alerts: a saved draft date can't be opened")
        return out

    def keep_drafts(
        self, account: int, notes: list[DraftNote], looked: float | None = None
    ) -> bool:
        """Replace the account's draft records, only while draft reminders are on (they
        may have been turned off, or the account deleted, while a draft was read).
        ``looked``: also note when the drafts were looked up. Whether they were kept."""
        with self._writing() as db:
            row = db.execute(
                "SELECT data FROM account_alerts WHERE account = ?", (account,)
            ).fetchone()
            setting = self._opened_setting(account, row[0]) if row is not None else Setting()
            if not setting.drafts:
                return False
            db.execute("DELETE FROM drafts WHERE account = ?", (account,))
            for note in notes:
                tag = self._league_key(note.platform, note.league_id)
                data = json.dumps(asdict(note)).encode()
                db.execute(
                    "INSERT OR REPLACE INTO drafts VALUES (?, ?, ?)",
                    (account, tag, self._key.seal_bytes(data, self._draft_context(account, tag))),
                )
            if looked is not None:
                db.execute(
                    "UPDATE account_alerts SET data = ? WHERE account = ?",
                    (
                        self._sealed_setting(db, account, replace(setting, drafts_looked=looked)),
                        account,
                    ),
                )
        return True

    def drop_drafts(self, account: int) -> None:
        """Forget the draft records (the switch was turned off)."""
        with self._writing() as db:
            db.execute("DELETE FROM drafts WHERE account = ?", (account,))
        self._erase()

    def unwatch_platform(self, account: int, platform: str) -> None:
        """Stop watching every league of one platform (Yahoo was disconnected)."""
        for league in self.leagues(account):
            if league.platform == platform:
                self.unwatch(account, platform, league.league_id)
        if platform == "yahoo" and self.setting(account).yahoo_told:
            self.update_setting(account, lambda now: replace(now, yahoo_told=()))
            self._erase()

    def drop_found(self, account: int) -> None:
        """Forget the leagues the switch found (the switch was turned off)."""
        with self._writing() as db:
            for tag, data in db.execute(
                "SELECT league, data FROM leagues WHERE account = ?", (account,)
            ).fetchall():
                opened = self._opened_league(account, tag, data)
                if opened is not None and opened.auto:
                    db.execute(
                        "DELETE FROM leagues WHERE account = ? AND league = ?", (account, tag)
                    )
                    db.execute("DELETE FROM sent WHERE account = ? AND league = ?", (account, tag))
        self._erase()

    def kept(self, account: int) -> int:
        """Phones, leagues and messages kept for the account."""
        with self._lock:
            row = self._db.execute(
                "SELECT COUNT(*) FROM messages WHERE account = ?", (account,)
            ).fetchone()
        return self.count(account) + len(self.leagues(account)) + int(row[0])

    def count(self, account: int) -> int:
        with self._lock:
            row = self._db.execute(
                "SELECT COUNT(*) FROM devices WHERE account = ?", (account,)
            ).fetchone()
        return int(row[0])

    def delete_account(self, account: int) -> int:
        with self._writing() as db:
            gone = db.execute("DELETE FROM devices WHERE account = ?", (account,)).rowcount
            gone += db.execute("DELETE FROM leagues WHERE account = ?", (account,)).rowcount
            gone += db.execute("DELETE FROM account_alerts WHERE account = ?", (account,)).rowcount
            db.execute("DELETE FROM sent WHERE account = ?", (account,))
            db.execute("DELETE FROM drafts WHERE account = ?", (account,))
            db.execute("DELETE FROM statuses WHERE account = ?", (account,))
            db.execute("DELETE FROM finals WHERE account = ?", (account,))
            db.execute("DELETE FROM scores WHERE account = ?", (account,))
            db.execute("DELETE FROM dropped_phones WHERE account = ?", (account,))
            gone += db.execute("DELETE FROM messages WHERE account = ?", (account,)).rowcount
        self._erase()
        return gone


@contextlib.contextmanager
def opened_push_store(
    path: Path | None, key: DataKey | None, health: DataHealth | None = None
) -> Iterator[PushStore | None]:
    """The store for the server's life. ``None``: nothing is kept (no accounts file, or
    no data key and no file from before), or the file can't be opened. Phone alerts are
    then off; the rest of the server works. A damaged file is moved aside and a new one
    opened; ``health`` says so on ``/healthz``."""
    store = None
    if path is not None and (key is not None or path.exists()):
        store = opened_or_replaced(
            lambda: PushStore(path, key=key), path, "phone alerts", health or DataHealth()
        )
    try:
        yield store
    finally:
        if store is not None:
            store.close()
