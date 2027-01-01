"""The ESPN lineup changes a person asked for (issue #2010), and that they agreed to the
words shown before the first one, kept per account.

Handled as the prizes are (:mod:`ontheclock.prize_store`): sealed with the server's data
key when there is one, deleted with the account (registered in
:mod:`ontheclock.account_data`), and kept in memory on a server with no accounts file.

An order is used once. ``waiting`` -> ``sending`` happens in one step under the lock, and
only the extension that got it may send, so a second tap, a reload or another tab can't
make the change twice, also over a restart.

An order sent from a phone (issue #2011) also waits for a computer: :meth:`send` gives it an
end, :meth:`take` hands it to the first computer that asks, and only that one may start and
end it. Every time in it is the server's. One that ran out is dead: nothing starts it.
"""

from __future__ import annotations

import secrets
import sqlite3
import threading
import time
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from ontheclock.damaged import verify
from ontheclock.domain.models import DomainModel
from ontheclock.sealing import DataKey, SealError, is_sealed
from ontheclock.sqlite_erase import erase_deleted, erase_earlier

ORDERS_FILE = "lineup_orders.sqlite3"
MAX_PER_ACCOUNT = 200
"""The oldest go first."""
LIVE_SECONDS = 600.0
"""How long an order may wait for the tap that sends it."""
PHONE_SECONDS = 900.0
"""How long an order sent from a phone waits for a computer."""
BEFORE_KICKOFF_SECONDS = 120.0
"""It ends this long before the first kickoff of a player in it, if that is sooner."""
LEASE_SECONDS = 90.0
"""A computer that took an order and hasn't started it by now may have gone to sleep: another
may take it, and the first can't start it any more."""
RUN_SECONDS = 240.0
"""A change that was started and has no result by now: nobody knows what became of it."""

State = Literal["waiting", "sending", "done", "refused", "unknown"]
Reason = Literal[
    "changed",
    "started",
    "not_yours",
    "signed_out",
    "no_answer",
    "not_shown",
    "refused",
    "late",
    "off",
    "no_leave",
    "no_computer",
    "replaced",
    "cancelled",
]
"""Why a change was not made, or can't be told. ``changed``: the team was not as the page
showed it. ``not_shown``: ESPN took it and the lineup read afterwards isn't it. The last
three are for one sent from a phone: no computer came for it in time, a newer one took its
place, or the person took it back."""


class OrderMove(DomainModel):
    player_id: int
    name: str
    from_slot: int
    to_slot: int


class KeptOrder(DomainModel):
    id: str
    league_id: str
    season: int
    week: int
    team_id: int
    made_at: float
    before: dict[int, int]
    moves: list[OrderMove]
    state: State = "waiting"
    reason: Reason | None = None
    started_at: float | None = None
    ended_at: float | None = None
    undo_of: str | None = None
    until: float | None = None
    """Sent from a phone: when it is dead. ``None``: only the browser that asked makes it."""
    taker: str | None = None
    """The secret of the computer that took it last."""
    taken_at: float | None = None


class OrderStateError(ValueError):
    """The order was used already, has waited too long, or isn't this account's."""


_SCHEMA = """
CREATE TABLE IF NOT EXISTS lineup_orders (
    account TEXT NOT NULL,
    id TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (account, id)
);
CREATE TABLE IF NOT EXISTS lineup_agreements (
    account TEXT PRIMARY KEY,
    version TEXT NOT NULL,
    at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS phone_orders (
    account TEXT NOT NULL,
    id TEXT NOT NULL,
    due REAL NOT NULL,
    PRIMARY KEY (account, id)
);
CREATE TABLE IF NOT EXISTS lineup_computers (
    account TEXT PRIMARY KEY,
    seen REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS order_totals (
    outcome TEXT PRIMARY KEY,
    number INTEGER NOT NULL
);
"""


class LineupOrderStore:
    """One SQLite file (``None``: in memory). Safe from any thread."""

    def __init__(
        self,
        path: Path | None = None,
        key: DataKey | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._key = key
        self._clock = clock
        self._lock = threading.Lock()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(
            str(path) if path is not None else ":memory:",
            check_same_thread=False,
            isolation_level=None,
        )
        try:
            verify(self._db)  # junk or a cut-short file raises sqlite3.DatabaseError here
            erase_deleted(self._db)
            self._db.executescript(_SCHEMA)
            erase_earlier(self._db)
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @property
    def now(self) -> float:
        return self._clock()

    @staticmethod
    def new_id() -> str:
        return secrets.token_urlsafe(24)

    # ------------------------------------------------------------------- orders

    def _seal(self, account: str, order: KeptOrder) -> str:
        text = order.model_dump_json()
        return text if self._key is None else self._key.seal(text, f"order:{account}:{order.id}")

    def _open(self, account: str, order_id: str, data: str) -> KeptOrder | None:
        try:
            if is_sealed(data):
                if self._key is None:
                    return None
                data = self._key.open(data, f"order:{account}:{order_id}")
            return KeptOrder.model_validate_json(data)
        except (SealError, ValidationError):
            return None

    def _get(self, account: str, order_id: str) -> KeptOrder | None:
        row = self._db.execute(
            "SELECT data FROM lineup_orders WHERE account = ? AND id = ?", (account, order_id)
        ).fetchone()
        return None if row is None else self._open(account, order_id, str(row[0]))

    def get(self, account: str, order_id: str) -> KeptOrder | None:
        with self._lock:
            order = self._get(account, order_id)
            return None if order is None else self._lapsed(account, order)

    def add(self, account: str, order: KeptOrder) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO lineup_orders (account, id, data) VALUES (?,?,?)",
                (account, order.id, self._seal(account, order)),
            )
            self._db.execute(
                "DELETE FROM lineup_orders WHERE account = ? AND rowid NOT IN "
                "(SELECT rowid FROM lineup_orders WHERE account = ? ORDER BY rowid DESC LIMIT ?)",
                (account, account, MAX_PER_ACCOUNT),
            )

    def start(self, account: str, order_id: str, taker: str | None = None) -> KeptOrder:
        """The one leave to send this order. Raises :class:`OrderStateError`."""
        with self._lock:
            order = self._get(account, order_id)
            if order is not None:
                order = self._lapsed(account, order)
            if order is None or order.state != "waiting" or order.taker != taker:
                raise OrderStateError("This change was already used.")
            if order.until is None:
                if not 0 <= self.now - order.made_at <= LIVE_SECONDS:
                    raise OrderStateError("This change waited too long. Tap the button again.")
            elif taker is None:
                raise OrderStateError("This change was sent to your computer.")
            else:
                self._watch(account, order_id, self.now + RUN_SECONDS)
            return self._put(account, order, state="sending", started_at=self.now)

    def end(
        self,
        account: str,
        order_id: str,
        state: State,
        reason: Reason | None,
        taker: str | None = None,
    ) -> KeptOrder:
        """How it went, said once. Only a change that had its leave can be ``done`` or
        ``unknown``; one can be ``refused`` before that too."""
        may: set[State] = {"sending"}
        if state == "refused":
            may.add("waiting")
        with self._lock:
            order = self._get(account, order_id)
            if order is not None:
                order = self._lapsed(account, order)
            if order is None or order.state not in may or order.taker != taker:
                raise OrderStateError("This change has already ended.")
            return self._ended(account, order, state, reason)

    def _ended(
        self, account: str, order: KeptOrder, state: State, reason: Reason | None
    ) -> KeptOrder:
        """Ends an order. A failed one that came from a phone is left for :meth:`failed`."""
        ended = self._put(account, order, state=state, reason=reason, ended_at=self.now)
        self._db.execute(
            "INSERT INTO order_totals (outcome, number) VALUES (?, 1) "
            "ON CONFLICT (outcome) DO UPDATE SET number = number + 1",
            (state if reason is None else f"{state}:{reason}",),
        )
        if order.until is not None:
            if state == "done" or reason in ("replaced", "cancelled"):
                self._unwatch(account, order.id)
            else:
                self._watch(account, order.id, self.now)
        return ended

    # ------------------------------------------------------------- from a phone

    def _watch(self, account: str, order_id: str, due: float) -> None:
        self._db.execute(
            "INSERT INTO phone_orders (account, id, due) VALUES (?,?,?) "
            "ON CONFLICT (account, id) DO UPDATE SET due = excluded.due",
            (account, order_id, due),
        )

    def _unwatch(self, account: str, order_id: str) -> None:
        self._db.execute(
            "DELETE FROM phone_orders WHERE account = ? AND id = ?", (account, order_id)
        )

    def _lapsed(self, account: str, order: KeptOrder) -> KeptOrder:
        """The order as it stands now: one from a phone ends by itself when its time is up."""
        if order.until is None:
            return order
        if order.state == "waiting" and self.now > order.until:
            reason: Reason = "no_computer" if order.taker is None else "late"
            return self._ended(account, order, "refused", reason)
        if order.state == "sending" and self.now > (order.started_at or 0) + RUN_SECONDS:
            return self._ended(account, order, "unknown", "no_answer")
        return order

    def _from_phone(self, account: str) -> list[KeptOrder]:
        """The account's orders sent from a phone that haven't ended, oldest first."""
        rows = self._db.execute(
            "SELECT id FROM phone_orders WHERE account = ? ORDER BY rowid", (account,)
        ).fetchall()
        found = [self._get(account, str(row[0])) for row in rows]
        now = [self._lapsed(account, order) for order in found if order is not None]
        return [order for order in now if order.state in ("waiting", "sending")]

    def send(self, account: str, order_id: str, kickoff: float | None) -> KeptOrder:
        """The person said yes on a phone: a computer may take it until its time is up.
        ``kickoff``: the first one among the players who move. A waiting order for the same
        league makes way; one being carried out doesn't."""
        with self._lock:
            order = self._get(account, order_id)
            if order is None or order.state != "waiting" or order.until is not None:
                raise OrderStateError("This change was already used.")
            if not 0 <= self.now - order.made_at <= LIVE_SECONDS:
                raise OrderStateError("This change waited too long. Tap the button again.")
            until = self.now + PHONE_SECONDS
            if kickoff is not None:
                until = min(until, kickoff - BEFORE_KICKOFF_SECONDS)
            if until <= self.now:
                raise OrderStateError("A game is about to start. Set your lineup on ESPN.")
            others = [x for x in self._from_phone(account) if x.league_id == order.league_id]
            if any(x.state == "sending" for x in others):
                raise OrderStateError("Your computer is changing this lineup right now.")
            for other in others:
                self._ended(account, other, "refused", "replaced")
            self._watch(account, order_id, until)
            return self._put(account, order, until=until)

    def take(self, account: str, leagues: Collection[str]) -> KeptOrder | None:
        """A computer asks for work: the oldest order it can do, now its own (``taker``)."""
        with self._lock:
            for order in self._from_phone(account):
                held = order.taken_at is not None and self.now < order.taken_at + LEASE_SECONDS
                if order.state != "waiting" or held or order.league_id not in leagues:
                    continue
                return self._put(account, order, taker=self.new_id(), taken_at=self.now)
        return None

    def cancel(self, account: str, order_id: str) -> KeptOrder:
        """The person takes back one that no computer has started."""
        with self._lock:
            order = self._get(account, order_id)
            if order is not None:
                order = self._lapsed(account, order)
            if order is None or order.until is None or order.state != "waiting":
                raise OrderStateError("It is too late to take this back. Check your lineup.")
            return self._ended(account, order, "refused", "cancelled")

    def waits(self, account: str) -> bool:
        """An order of this account waits for a computer."""
        with self._lock:
            return any(order.state == "waiting" for order in self._from_phone(account))

    def failed(self) -> list[tuple[str, KeptOrder]]:
        """Orders from phones that ended badly since the last call, each given once."""
        with self._lock:
            rows = self._db.execute(
                "SELECT account, id FROM phone_orders WHERE due <= ? ORDER BY rowid", (self.now,)
            ).fetchall()
            out: list[tuple[str, KeptOrder]] = []
            for account, order_id in ((str(a), str(i)) for a, i in rows):
                order = self._get(account, order_id)
                if order is not None:
                    order = self._lapsed(account, order)
                    if order.state in ("waiting", "sending"):
                        continue  # due to the second: the next call has it
                    out.append((account, order))
                self._unwatch(account, order_id)
            return out

    def computer_seen(self, account: str) -> None:
        """A computer that may set this account's lineups asked for work just now."""
        with self._lock:
            self._db.execute(
                "INSERT INTO lineup_computers (account, seen) VALUES (?,?) "
                "ON CONFLICT (account) DO UPDATE SET seen = excluded.seen",
                (account, self.now),
            )

    def last_seen(self, account: str) -> float | None:
        with self._lock:
            row = self._db.execute(
                "SELECT seen FROM lineup_computers WHERE account = ?", (account,)
            ).fetchone()
        return None if row is None else float(row[0])

    def _put(self, account: str, order: KeptOrder, **update: object) -> KeptOrder:
        order = order.model_copy(update=update)
        self._db.execute(
            "UPDATE lineup_orders SET data = ? WHERE account = ? AND id = ?",
            (self._seal(account, order), account, order.id),
        )
        return order

    def everything(self, account: str) -> list[KeptOrder]:
        """Oldest first."""
        with self._lock:
            rows = self._db.execute(
                "SELECT id, data FROM lineup_orders WHERE account = ? ORDER BY rowid", (account,)
            ).fetchall()
        found = (self._open(account, str(i), str(data)) for i, data in rows)
        return [order for order in found if order is not None]

    def totals(self) -> dict[str, int]:
        """How many ended each way, for the operator. No account or league is in it."""
        with self._lock:
            rows = self._db.execute("SELECT outcome, number FROM order_totals ORDER BY outcome")
            return {str(outcome): int(number) for outcome, number in rows}

    # ---------------------------------------------------------------- agreement

    def agree(self, account: str, version: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO lineup_agreements (account, version, at) VALUES (?,?,?) "
                "ON CONFLICT (account) DO UPDATE SET version = excluded.version, at = excluded.at",
                (account, version, self.now),
            )

    def agreed(self, account: str) -> tuple[str, float] | None:
        """The version of the words agreed to last, and when."""
        with self._lock:
            row = self._db.execute(
                "SELECT version, at FROM lineup_agreements WHERE account = ?", (account,)
            ).fetchone()
        return None if row is None else (str(row[0]), float(row[1]))

    # ------------------------------------------------------------------ account

    def count(self, account: str) -> int:
        with self._lock:
            return sum(
                int(self._db.execute(query, (account,)).fetchone()[0])
                for query in (
                    "SELECT COUNT(*) FROM lineup_orders WHERE account = ?",
                    "SELECT COUNT(*) FROM lineup_agreements WHERE account = ?",
                )
            )

    def delete_account(self, account: str) -> int:
        with self._lock:
            return sum(
                self._db.execute(query, (account,)).rowcount
                for query in (
                    "DELETE FROM phone_orders WHERE account = ?",
                    "DELETE FROM lineup_computers WHERE account = ?",
                    "DELETE FROM lineup_orders WHERE account = ?",
                    "DELETE FROM lineup_agreements WHERE account = ?",
                )
            )
