"""The trade offers a person made or turned down, and what came of them (issue #780).

The trade page used to show the same idea again after it was offered or decided
against, and nobody knows how often offers are accepted. This keeps, per account and
league, each idea the person marked: ``offered``, ``accepted``, ``refused`` or
``not_interested``. The app never sends an offer; the person says what they did.

* SQLite beside the accounts file, like :mod:`ontheclock.board.notes`. Every idea (players
  both sides, the other team, the week, the numbers shown) is one sealed value bound to
  its row; the league and the idea are keyed hashes, so the file names no player, team or
  league. Only for accounts and only with a data key (``ONTHECLOCK_DATA_KEY``): without
  one nothing is kept and the page shows no buttons.
* At most :data:`MAX_PER_LEAGUE` per league and :data:`MAX_PER_ACCOUNT` per account, the
  oldest out first. Deleted with the account (``main._register_trade_offers``).
* A Yahoo league's marks (:data:`YAHOO`) keep players' ids and our own numbers, never a name
  Yahoo sent, and go when the person disconnects Yahoo (:meth:`OfferStore.delete_platform`).
* The same players on both sides are the same idea. The finder skips a marked idea
  (:meth:`OfferStore.blocked`); ``refused`` and ``not_interested`` come back after
  :data:`RETURN_DAYS` days.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path

from ontheclock.damaged import verify
from ontheclock.sealing import DataKey, SealError
from ontheclock.sqlite_erase import erase_deleted, erase_earlier

OFFERS_FILE = "trade_offers.sqlite3"
MAX_PER_LEAGUE = 200
MAX_PER_ACCOUNT = 2000
RETURN_DAYS = 28
"""A ``refused`` or ``not_interested`` idea may be shown again after this long."""
MAX_PLAYERS = 10
YAHOO = "yahoo"
"""The one platform whose marks are written down as its own, so they can go together."""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS offers (
    account TEXT NOT NULL,
    league TEXT NOT NULL,
    idea TEXT NOT NULL,
    status TEXT NOT NULL,
    at REAL NOT NULL,
    data TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (account, league, idea)
);
"""


class Status(StrEnum):
    OFFERED = "offered"
    ACCEPTED = "accepted"
    REFUSED = "refused"
    NOT_INTERESTED = "not_interested"


class OffersOffError(RuntimeError):
    """Nothing is kept: the server has no data key."""


@dataclass(frozen=True)
class Offer:
    idea: str
    """The idea's keyed hash (what the page names it by)."""
    team_id: str
    label: str
    gives: tuple[str, ...]
    gets: tuple[str, ...]
    week: int
    yours: float
    """Planned change for the person's team, points a week, as shown."""
    theirs: float
    status: Status
    at: datetime
    names: Mapping[str, tuple[str, str | None]] = field(default_factory=dict)
    """Each player's name and position as the league had them when the idea was marked,
    for a player the league's data no longer holds."""


Marked = tuple[frozenset[str], frozenset[str]]
"""One idea as the finder compares it: the players the person gives, and gets."""


class OfferStore:
    """Offers in one SQLite file (``None``: in memory). Safe to call from any thread."""

    def __init__(self, path: Path | None = None, key: DataKey | None = None) -> None:
        self._key = key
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
            columns = {row[1] for row in self._db.execute("PRAGMA table_info(offers)")}
            if "platform" not in columns:  # a file from before #1397
                self._db.execute("ALTER TABLE offers ADD COLUMN platform TEXT NOT NULL DEFAULT ''")
            erase_earlier(self._db)
        except BaseException:
            self._db.close()
            raise

    @property
    def enabled(self) -> bool:
        return self._key is not None

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ------------------------------------------------------------------ names

    def league_tag(self, platform: str, league_id: str) -> str:
        if self._key is None:
            raise OffersOffError("no data key")
        return self._key.tag(f"trade-offers\n{platform}\n{league_id}")

    def idea_tag(self, league: str, gives: Iterable[str], gets: Iterable[str]) -> str:
        if self._key is None:
            raise OffersOffError("no data key")
        text = f"{league}\n{','.join(sorted(gives))}\n{','.join(sorted(gets))}"
        return self._key.tag(text)

    @staticmethod
    def _context(account: str, league: str, idea: str) -> str:
        return f"trade-offer\n{account}\n{league}\n{idea}"

    # ------------------------------------------------------------------ writes

    def mark(
        self,
        account: str,
        league: str,
        *,
        team_id: str,
        label: str,
        gives: Collection[str],
        gets: Collection[str],
        week: int,
        yours: float,
        theirs: float,
        status: Status,
        names: Mapping[str, tuple[str, str | None]] | None = None,
        platform: str = "",
        now: datetime | None = None,
    ) -> Offer:
        """Save (replace) the status of an idea. ``names``: name and position of the
        players, from the league the server holds. ``platform``: :data:`YAHOO` for its
        leagues."""
        if self._key is None:
            raise OffersOffError("no data key")
        if not 1 <= len(gives) + len(gets) <= 2 * MAX_PLAYERS:
            raise ValueError("an idea names between one and twenty players")
        at = now or datetime.now(UTC)
        idea = self.idea_tag(league, gives, gets)
        named = {
            p: (name[:60], None if position is None else position[:8])
            for p, (name, position) in (names or {}).items()
            if p in gives or p in gets
        }
        offer = Offer(
            idea,
            team_id,
            label[:60],
            tuple(sorted(gives)),
            tuple(sorted(gets)),
            week,
            yours,
            theirs,
            status,
            at,
            named,
        )
        blob = json.dumps(
            {
                "team": offer.team_id,
                "label": offer.label,
                "gives": offer.gives,
                "gets": offer.gets,
                "week": week,
                "yours": yours,
                "theirs": theirs,
                "names": named,
            }
        )
        sealed = self._key.seal(blob, self._context(account, league, idea))
        with self._lock:
            self._db.execute(
                "INSERT INTO offers (account, league, idea, status, at, data, platform) "
                "VALUES (?,?,?,?,?,?,?) ON CONFLICT (account, league, idea) DO UPDATE SET "
                "status = excluded.status, at = excluded.at, data = excluded.data",
                (account, league, idea, status.value, at.timestamp(), sealed, platform),
            )
            self._trim(account, league)
        return offer

    def set_status(
        self, account: str, league: str, idea: str, status: Status, now: datetime | None = None
    ) -> bool:
        """Change one saved idea's status; ``False`` when the account has no such idea."""
        at = (now or datetime.now(UTC)).timestamp()
        with self._lock:
            cursor = self._db.execute(
                "UPDATE offers SET status = ?, at = ? "
                "WHERE account = ? AND league = ? AND idea = ?",
                (status.value, at, account, league, idea),
            )
            return cursor.rowcount > 0

    def undo(self, account: str, league: str, idea: str) -> bool:
        """Forget one idea's mark, so it can be shown again."""
        with self._lock:
            cursor = self._db.execute(
                "DELETE FROM offers WHERE account = ? AND league = ? AND idea = ?",
                (account, league, idea),
            )
            return cursor.rowcount > 0

    def _trim(self, account: str, league: str) -> None:
        """The oldest marks past the limits go. The caller holds the lock."""
        self._db.execute(
            "DELETE FROM offers WHERE account = ? AND league = ? AND rowid NOT IN ("
            "SELECT rowid FROM offers WHERE account = ? AND league = ? "
            "ORDER BY at DESC, rowid DESC LIMIT ?)",
            (account, league, account, league, MAX_PER_LEAGUE),
        )
        self._db.execute(
            "DELETE FROM offers WHERE account = ? AND rowid NOT IN ("
            "SELECT rowid FROM offers WHERE account = ? ORDER BY at DESC, rowid DESC LIMIT ?)",
            (account, account, MAX_PER_ACCOUNT),
        )

    # ------------------------------------------------------------------ reads

    def _rows(self, account: str, league: str | None) -> list[tuple[str, str, str, float, str]]:
        where, args = ("", ()) if league is None else (" AND league = ?", (league,))
        with self._lock:
            return list(
                self._db.execute(
                    "SELECT league, idea, status, at, data FROM offers WHERE account = ?"  # noqa: S608
                    + where
                    + " ORDER BY at DESC, rowid DESC",
                    (account, *args),
                )
            )

    def offers(self, account: str, league: str | None = None) -> list[Offer]:
        """The account's marked ideas, newest first (one league's, or every league's). A
        row this server can't open (another key, damage) is left out."""
        if self._key is None:
            return []
        out = []
        for row_league, idea, status, at, data in self._rows(account, league):
            try:
                body = json.loads(self._key.open(data, self._context(account, row_league, idea)))
                out.append(
                    Offer(
                        idea,
                        str(body["team"]),
                        str(body["label"]),
                        tuple(body["gives"]),
                        tuple(body["gets"]),
                        int(body["week"]),
                        float(body["yours"]),
                        float(body["theirs"]),
                        Status(status),
                        datetime.fromtimestamp(at, UTC),
                        {p: (str(n[0]), n[1]) for p, n in body.get("names", {}).items()},
                    )
                )
            except (SealError, ValueError, KeyError, TypeError):
                continue
        return out

    def blocked(self, account: str, league: str, now: datetime | None = None) -> frozenset[Marked]:
        """The ideas the finder must skip now: every marked idea, except a ``refused`` or
        ``not_interested`` one marked :data:`RETURN_DAYS` days ago or earlier."""
        back = (now or datetime.now(UTC)) - timedelta(days=RETURN_DAYS)
        return frozenset(
            (frozenset(o.gives), frozenset(o.gets))
            for o in self.offers(account, league)
            if o.status in (Status.OFFERED, Status.ACCEPTED) or o.at > back
        )

    def count(self, account: str) -> int:
        with self._lock:
            row = self._db.execute("SELECT COUNT(*) FROM offers WHERE account = ?", (account,))
            return int(row.fetchone()[0])

    def count_platform(self, account: str, platform: str) -> int:
        """The account's marks in all its leagues of one platform (:data:`YAHOO`)."""
        with self._lock:
            row = self._db.execute(
                "SELECT COUNT(*) FROM offers WHERE account = ? AND platform = ?",
                (account, platform),
            )
            return int(row.fetchone()[0])

    def delete_account(self, account: str) -> int:
        with self._lock:
            cursor = self._db.execute("DELETE FROM offers WHERE account = ?", (account,))
            return cursor.rowcount

    def delete_platform(self, account: str, platform: str) -> int:
        """Remove the account's marks in all its leagues of one platform (:data:`YAHOO`)."""
        with self._lock:
            cursor = self._db.execute(
                "DELETE FROM offers WHERE account = ? AND platform = ?", (account, platform)
            )
            return cursor.rowcount

    # ------------------------------------------------------------------ reconcile

    def settle(
        self,
        account: str,
        league: str,
        mine: Collection[str],
        theirs_of: Mapping[str, Collection[str]],
        now: datetime | None = None,
    ) -> int:
        """Turn each ``offered`` idea into ``accepted`` once the rosters show it: every
        player the person was to get is on their team, and every player they were to give
        is on the other team. ``mine``: the person's roster; ``theirs_of``: each other
        team's, by team id. Returns how many changed. The rosters can't tell the offer from
        a counter-offer: A for B offered, A for B and C agreed, reads as accepted."""
        changed = 0
        for offer in self.offers(account, league):
            if offer.status is not Status.OFFERED:
                continue
            other = theirs_of.get(offer.team_id)
            if other is None or not offer.gets or not offer.gives:
                continue
            if set(offer.gets) <= set(mine) and set(offer.gives) <= set(other):
                changed += self.set_status(account, league, offer.idea, Status.ACCEPTED, now)
        return changed


# ----------------------------------------------------------------------- the report

LOSS_BANDS = (
    (-0.5, "other team loses under 0.5 a week"),
    (-1.0, "loses 0.5 to 1"),
    (-2.0, "loses 1 to 2"),
)
"""Bands of the planned change for the other team, mildest first (points a week)."""


def _band(theirs: float) -> int:
    if theirs >= 0:
        return -1
    for i, (edge, _) in enumerate(LOSS_BANDS):
        if theirs > edge:
            return i
    return len(LOSS_BANDS)


def report(offers: Iterable[Offer]) -> str:
    """What came of an account's offers, by how much the plan cost the other team: for
    each band the offers made, how many were accepted, refused, and still unanswered,
    and the ideas the person was not interested in. The owner reads it on the server."""
    labels = ["other team gains", *(label for _, label in LOSS_BANDS), "loses over 2"]
    rows = [[0, 0, 0, 0, 0] for _ in labels]  # offers, accepted, refused, unanswered, passed
    for offer in offers:
        row = rows[_band(offer.theirs) + 1]
        if offer.status is Status.NOT_INTERESTED:
            row[4] += 1
            continue
        row[0] += 1
        row[{Status.ACCEPTED: 1, Status.REFUSED: 2, Status.OFFERED: 3}[offer.status]] += 1
    lines = [
        f"{'planned for the other team':<36} offers accepted refused unanswered not interested"
    ]
    for label, row in zip(labels, rows, strict=True):
        lines.append(
            f"{label:<36} "
            + " ".join(f"{n:>{w}}" for n, w in zip(row, (6, 8, 7, 10, 14), strict=True))
        )
    made = sum(r[0] for r in rows)
    answered = sum(r[1] + r[2] for r in rows)
    lines.append(f"{made} offers; {answered} answered, {sum(r[1] for r in rows)} accepted.")
    lines.append(
        "Accepted includes trades agreed with other players added (the rosters can't tell "
        "an offer from a counter-offer)."
    )
    return "\n".join(lines)
