"""A person's own notes and tags on players, kept per account, and the order they put
their list in.

Free text the person wrote, so it is bounded, sealed with the server's data key when
there is one (like imported drafts), listed and deleted by its owner, and dropped with
the account (registered in :mod:`ontheclock.account_data`). A server with no accounts
file keeps notes in memory for the shared key's caller only.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ontheclock.board.mates import read as read_mates
from ontheclock.damaged import verify
from ontheclock.sealing import DataKey, SealError, is_sealed
from ontheclock.sqlite_erase import erase_deleted, erase_earlier

TAGS = ("target", "avoid", "sleeper", "watch")
LIST_TAGS = ("target", "sleeper", "watch")
"""The tags that put a player on "My list"."""
MAX_NOTE = 500
MAX_NOTES_PER_ACCOUNT = 400
MAX_PLANS_PER_ACCOUNT = 5
"""The most leagues one account keeps a draft plan for (the plan itself: api/plan.py)."""
MAX_MATE_LEAGUES_PER_ACCOUNT = 12
"""The most leagues one account keeps notes on leaguemates for (the notes: board/mates.py)."""
MAX_EMPTIED_MATE_LEAGUES = 24
"""The most leagues remembered as emptied, so last season's notes don't come back; the
oldest is forgotten first."""
MAX_PREP_PER_ACCOUNT = 10
"""The most leagues whose finished practice and printed sheet are kept, the newest
(api/prep_done.py)."""
NOTES_FILE = "notes.sqlite3"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    account TEXT NOT NULL,
    player TEXT NOT NULL,
    tag TEXT,
    note TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (account, player)
);
CREATE TABLE IF NOT EXISTS list_order (
    account TEXT PRIMARY KEY,
    players TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS looks (
    account TEXT PRIMARY KEY,
    got_it TEXT,
    visit TEXT,
    earlier TEXT
);
CREATE TABLE IF NOT EXISTS plans (
    account TEXT NOT NULL,
    league TEXT NOT NULL,
    body TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (account, league)
);
CREATE TABLE IF NOT EXISTS goals (
    account TEXT NOT NULL,
    league TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (account, league)
);
CREATE TABLE IF NOT EXISTS mates (
    account TEXT NOT NULL,
    league TEXT NOT NULL,
    body TEXT NOT NULL,
    emptied INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (account, league)
);
CREATE TABLE IF NOT EXISTS own_calls (
    account TEXT PRIMARY KEY,
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS prep_done (
    account TEXT NOT NULL,
    league TEXT NOT NULL,
    body TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (account, league)
);
"""


class NoteLimitError(ValueError):
    """The account holds as many notes as it may."""


@dataclass(frozen=True)
class Note:
    player_id: str
    tag: str | None
    note: str
    updated_at: datetime


class MateLimitError(ValueError):
    """The account keeps notes on leaguemates for as many leagues as it may."""


class PlanLimitError(ValueError):
    """The account keeps plans for as many leagues as it may."""


@dataclass(frozen=True)
class Look:
    """When the person last looked at "Since you last looked" (issue #2708). Days only."""

    got_it: str | None
    """The day they last pressed Got it."""
    visit: str | None
    """The day of their newest visit."""
    earlier: str | None
    """The day of their last visit before that one."""


@dataclass(frozen=True)
class SavedPlan:
    league: str
    body: str
    """The plan as JSON text."""
    updated_at: datetime


class NoteStore:
    """Notes in one SQLite file (``None``: in memory). Safe to call from any thread."""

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
            erase_deleted(self._db)  # a deleted or replaced note leaves no bytes behind
            self._db.executescript(_SCHEMA)
            erase_earlier(self._db)
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _seal(self, account: str, player: str, text: str) -> str:
        return text if self._key is None else self._key.seal(text, f"note:{account}:{player}")

    def _open(self, account: str, player: str, text: str) -> str | None:
        """The note's text; ``None`` when it is sealed and this server can't open it."""
        return self._open_as(text, f"note:{account}:{player}")

    def _open_as(self, text: str, context: str) -> str | None:
        if not is_sealed(text):
            return text
        if self._key is None:
            return None
        try:
            return self._key.open(text, context)
        except SealError:
            return None

    def put(self, account: str, player: str, tag: str | None, note: str | None) -> Note:
        """Save (replace) the tag and note on a player; a ``note`` of None keeps the one
        stored. Both empty deletes it instead."""
        if tag is not None and tag not in TAGS:
            raise ValueError(f"tag must be one of {', '.join(TAGS)}")
        if note is not None:
            note = note.strip()
            if len(note) > MAX_NOTE:
                raise ValueError(f"a note is at most {MAX_NOTE} characters")
        now = datetime.now(UTC)
        with self._lock:
            if note is None:
                note = self._note(account, player)
            if tag not in LIST_TAGS:
                self._unplace(account, player)  # coming back, he goes to the end
            if tag is None and not note:
                self._db.execute(
                    "DELETE FROM notes WHERE account = ? AND player = ?", (account, player)
                )
                return Note(player, None, "", now)
            exists = self._db.execute(
                "SELECT 1 FROM notes WHERE account = ? AND player = ?", (account, player)
            ).fetchone()
            if exists is None and self._count(account) >= MAX_NOTES_PER_ACCOUNT:
                raise NoteLimitError(f"at most {MAX_NOTES_PER_ACCOUNT} players can have notes")
            self._db.execute(
                "INSERT INTO notes (account, player, tag, note, updated_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT (account, player) DO UPDATE SET tag = excluded.tag, "
                "note = excluded.note, updated_at = excluded.updated_at",
                (account, player, tag, self._seal(account, player, note), now.isoformat()),
            )
        return Note(player, tag, note, now)

    def _note(self, account: str, player: str) -> str:
        """The note kept on a player; empty when there is none or it can't be opened."""
        row = self._db.execute(
            "SELECT note FROM notes WHERE account = ? AND player = ?", (account, player)
        ).fetchone()
        return "" if row is None else self._open(account, player, row[0]) or ""

    def all(self, account: str) -> list[Note]:
        with self._lock:
            rows = self._db.execute(
                "SELECT player, tag, note, updated_at FROM notes WHERE account = ? "
                "ORDER BY updated_at DESC",
                (account,),
            ).fetchall()
        notes = []
        for player, tag, sealed, at in rows:
            text = self._open(account, player, sealed)
            if text is not None:
                notes.append(Note(player, tag, text, datetime.fromisoformat(at)))
        return notes

    def order(self, account: str) -> list[str]:
        """The person's list in their own order; empty when they set none."""
        with self._lock:
            return self._order(account)

    def set_order(self, account: str, players: Sequence[str]) -> list[str]:
        """Replace the order. No player twice, at most as many as can have notes."""
        players = list(players)
        if len(players) > MAX_NOTES_PER_ACCOUNT:
            raise ValueError(f"at most {MAX_NOTES_PER_ACCOUNT} players can be ordered")
        if len(set(players)) != len(players):
            raise ValueError("a player is in the order twice")
        with self._lock:
            self._write_order(account, players)
        return players

    def _order(self, account: str) -> list[str]:
        row = self._db.execute(
            "SELECT players FROM list_order WHERE account = ?", (account,)
        ).fetchone()
        return [] if row is None else list(json.loads(row[0]))

    def _write_order(self, account: str, players: list[str]) -> None:
        if not players:
            self._db.execute("DELETE FROM list_order WHERE account = ?", (account,))
            return
        self._db.execute(
            "INSERT INTO list_order (account, players, updated_at) VALUES (?,?,?) "
            "ON CONFLICT (account) DO UPDATE SET players = excluded.players, "
            "updated_at = excluded.updated_at",
            (account, json.dumps(players), datetime.now(UTC).isoformat()),
        )

    def _unplace(self, account: str, player: str) -> None:
        players = self._order(account)
        if player in players:
            self._write_order(account, [p for p in players if p != player])

    def _count(self, account: str) -> int:
        row = self._db.execute("SELECT COUNT(*) FROM notes WHERE account = ?", (account,))
        return int(row.fetchone()[0])

    def look(self, account: str) -> Look:
        with self._lock:
            return self._look(account)

    def _look(self, account: str) -> Look:
        row = self._db.execute(
            "SELECT got_it, visit, earlier FROM looks WHERE account = ?", (account,)
        ).fetchone()
        return Look(None, None, None) if row is None else Look(*row)

    def visit(self, account: str, today: str) -> Look:
        """Note that the person visited on ``today``; the look as it then stands."""
        with self._lock:
            found = self._look(account)
            if found.visit == today:
                return found
            found = Look(found.got_it, today, found.visit)
            self._write_look(account, found)
            return found

    def got_it(self, account: str, today: str) -> None:
        with self._lock:
            found = self._look(account)
            self._write_look(account, Look(today, found.visit, found.earlier))

    def _write_look(self, account: str, look: Look) -> None:
        self._db.execute(
            "INSERT INTO looks (account, got_it, visit, earlier) VALUES (?,?,?,?) "
            "ON CONFLICT (account) DO UPDATE SET got_it = excluded.got_it, "
            "visit = excluded.visit, earlier = excluded.earlier",
            (account, look.got_it, look.visit, look.earlier),
        )

    def plan(self, account: str, league: str) -> SavedPlan | None:
        """The draft plan for a league, or ``None``."""
        with self._lock:
            row = self._db.execute(
                "SELECT body, updated_at FROM plans WHERE account = ? AND league = ?",
                (account, league),
            ).fetchone()
        return None if row is None else self._saved_plan(account, league, row[0], row[1])

    def plans(self, account: str) -> list[SavedPlan]:
        with self._lock:
            rows = self._db.execute(
                "SELECT league, body, updated_at FROM plans WHERE account = ? ORDER BY league",
                (account,),
            ).fetchall()
        found = (self._saved_plan(account, *row) for row in rows)
        return [plan for plan in found if plan is not None]

    def _saved_plan(self, account: str, league: str, sealed: str, at: str) -> SavedPlan | None:
        text = self._open_as(sealed, f"plan:{account}:{league}")
        return None if text is None else SavedPlan(league, text, datetime.fromisoformat(at))

    def put_plan(self, account: str, league: str, body: str | None) -> SavedPlan | None:
        """Save (replace) a league's plan; ``None`` removes it."""
        with self._lock:
            if body is None:
                self._db.execute(
                    "DELETE FROM plans WHERE account = ? AND league = ?", (account, league)
                )
                return None
            others = self._db.execute(
                "SELECT COUNT(*) FROM plans WHERE account = ? AND league != ?", (account, league)
            ).fetchone()[0]
            if others >= MAX_PLANS_PER_ACCOUNT:
                raise PlanLimitError(f"at most {MAX_PLANS_PER_ACCOUNT} leagues can have a plan")
            now = datetime.now(UTC)
            sealed = body if self._key is None else self._key.seal(body, f"plan:{account}:{league}")
            self._db.execute(
                "INSERT INTO plans (account, league, body, updated_at) VALUES (?,?,?,?) "
                "ON CONFLICT (account, league) DO UPDATE SET body = excluded.body, "
                "updated_at = excluded.updated_at",
                (account, league, sealed, now.isoformat()),
            )
        return SavedPlan(league, body, now)

    def goals(self, account: str, league: str) -> str | None:
        """A league's goals as JSON text (api/goals.py), or ``None``."""
        with self._lock:
            row = self._db.execute(
                "SELECT body FROM goals WHERE account = ? AND league = ?", (account, league)
            ).fetchone()
        return None if row is None else self._open_as(row[0], f"goals:{account}:{league}")

    def all_goals(self, account: str) -> list[tuple[str, str]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT league, body FROM goals WHERE account = ? ORDER BY league", (account,)
            ).fetchall()
        found = ((lg, self._open_as(body, f"goals:{account}:{lg}")) for lg, body in rows)
        return [(league, body) for league, body in found if body is not None]

    def put_goals(self, account: str, league: str, body: str | None) -> None:
        """Save (replace) a league's goals; ``None`` removes them."""
        with self._lock:
            if body is None:
                self._db.execute(
                    "DELETE FROM goals WHERE account = ? AND league = ?", (account, league)
                )
                return
            others = self._db.execute(
                "SELECT COUNT(*) FROM goals WHERE account = ? AND league != ?", (account, league)
            ).fetchone()[0]
            if others >= MAX_PLANS_PER_ACCOUNT:
                raise PlanLimitError(f"at most {MAX_PLANS_PER_ACCOUNT} leagues can have goals")
            context = f"goals:{account}:{league}"
            sealed = body if self._key is None else self._key.seal(body, context)
            self._db.execute(
                "INSERT INTO goals (account, league, body) VALUES (?,?,?) "
                "ON CONFLICT (account, league) DO UPDATE SET body = excluded.body",
                (account, league, sealed),
            )

    def mates(self, account: str, league: str) -> str | None:
        """The notes on a league's teams, as JSON text; ``None`` when none were ever kept."""
        with self._lock:
            return self._mates(account, league)

    def _mates(self, account: str, league: str) -> str | None:
        row = self._db.execute(
            "SELECT body FROM mates WHERE account = ? AND league = ?", (account, league)
        ).fetchone()
        return None if row is None else self._open_as(row[0], f"mates:{account}:{league}")

    def mate_leagues(self, account: str, *, emptied: bool = True) -> list[str]:
        """The leagues with notes on leaguemates, the last changed first; with ``emptied``,
        those whose notes were all removed too."""
        with self._lock:
            rows = self._db.execute(
                "SELECT league FROM mates WHERE account = ? AND emptied <= ? "
                "ORDER BY updated_at DESC",
                (account, int(emptied)),
            ).fetchall()
        return [row[0] for row in rows]

    def change_mates(
        self,
        account: str,
        league: str,
        change: Callable[[str | None], str | None],
        *,
        in_place_of: str | None = None,
    ) -> str | None:
        """Replace a league's notes with what ``change`` makes of them, with no other change
        in between; ``None`` removes them. With no room for one more league, the notes of
        ``in_place_of`` make way. All of it is done or, whatever is raised, none of it."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                body = self._change_mates(account, league, change, in_place_of)
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return body

    def _change_mates(
        self,
        account: str,
        league: str,
        change: Callable[[str | None], str | None],
        in_place_of: str | None,
    ) -> str | None:
        now = self._mates(account, league)
        body = change(now)
        if body == now:
            return now
        if body is None:
            self._forget_mates(account, league)
            return None
        emptied = read_mates(body).held == 0
        if not emptied and self._other_mates(account, league) >= MAX_MATE_LEAGUES_PER_ACCOUNT:
            if in_place_of is not None and in_place_of != league:
                self._forget_mates(account, in_place_of)
            if self._other_mates(account, league) >= MAX_MATE_LEAGUES_PER_ACCOUNT:
                raise MateLimitError(
                    f"at most {MAX_MATE_LEAGUES_PER_ACCOUNT} leagues can have notes on leaguemates"
                )
        context = f"mates:{account}:{league}"
        sealed = body if self._key is None else self._key.seal(body, context)
        self._db.execute(
            "INSERT INTO mates (account, league, body, emptied, updated_at) VALUES (?,?,?,?,?) "
            "ON CONFLICT (account, league) DO UPDATE SET body = excluded.body, "
            "emptied = excluded.emptied, updated_at = excluded.updated_at",
            (account, league, sealed, int(emptied), datetime.now(UTC).isoformat()),
        )
        self._db.execute(
            "DELETE FROM mates WHERE account = ? AND emptied = 1 AND league NOT IN (SELECT league "
            "FROM mates WHERE account = ? AND emptied = 1 ORDER BY updated_at DESC LIMIT ?)",
            (account, account, MAX_EMPTIED_MATE_LEAGUES),
        )
        return body

    def _forget_mates(self, account: str, league: str) -> None:
        self._db.execute("DELETE FROM mates WHERE account = ? AND league = ?", (account, league))

    def _other_mates(self, account: str, league: str) -> int:
        """How many other leagues have notes on leaguemates."""
        query = "SELECT COUNT(*) FROM mates WHERE account = ? AND league != ? AND emptied = 0"
        return int(self._db.execute(query, (account, league)).fetchone()[0])

    def own_calls(self, account: str) -> str | None:
        """The person's own calls on players (board/own_calls.py), as JSON text."""
        with self._lock:
            return self._own_calls(account)

    def _own_calls(self, account: str) -> str | None:
        row = self._db.execute(
            "SELECT body FROM own_calls WHERE account = ?", (account,)
        ).fetchone()
        return None if row is None else self._open_as(row[0], f"calls:{account}")

    def change_own_calls(
        self, account: str, change: Callable[[str | None], str | None]
    ) -> str | None:
        """Replace them with what ``change`` makes of them, with no other change in between;
        ``None`` removes them."""
        with self._lock:
            body = change(self._own_calls(account))
            if body is None:
                self._db.execute("DELETE FROM own_calls WHERE account = ?", (account,))
                return None
            sealed = body if self._key is None else self._key.seal(body, f"calls:{account}")
            self._db.execute(
                "INSERT INTO own_calls (account, body) VALUES (?,?) "
                "ON CONFLICT (account) DO UPDATE SET body = excluded.body",
                (account, sealed),
            )
        return body

    def prep_done(self, account: str, league: str) -> str | None:
        """What was done to prepare for a league's draft, as JSON text."""
        with self._lock:
            return self._prep_done(account, league)

    def _prep_done(self, account: str, league: str) -> str | None:
        row = self._db.execute(
            "SELECT body FROM prep_done WHERE account = ? AND league = ?", (account, league)
        ).fetchone()
        return None if row is None else self._open_as(row[0], f"prep:{account}:{league}")

    def preps_done(self, account: str) -> list[SavedPlan]:
        with self._lock:
            rows = self._db.execute(
                "SELECT league, body, updated_at FROM prep_done WHERE account = ? ORDER BY league",
                (account,),
            ).fetchall()
        found = []
        for league, sealed, at in rows:
            text = self._open_as(sealed, f"prep:{account}:{league}")
            if text is not None:
                found.append(SavedPlan(league, text, datetime.fromisoformat(at)))
        return found

    def merge_prep_done(self, account: str, league: str, merge: Callable[[str | None], str]) -> str:
        """Replace a league's row with ``merge`` of what is kept, in one step, so that two
        devices saving at once lose nothing. Past the most leagues, the oldest goes."""
        with self._lock:
            body = merge(self._prep_done(account, league))
            context = f"prep:{account}:{league}"
            sealed = body if self._key is None else self._key.seal(body, context)
            self._db.execute(
                "INSERT INTO prep_done (account, league, body, updated_at) VALUES (?,?,?,?) "
                "ON CONFLICT (account, league) DO UPDATE SET body = excluded.body, "
                "updated_at = excluded.updated_at",
                (account, league, sealed, datetime.now(UTC).isoformat()),
            )
            self._db.execute(
                "DELETE FROM prep_done WHERE account = ? AND league NOT IN ("
                "SELECT league FROM prep_done WHERE account = ? "
                "ORDER BY updated_at DESC LIMIT ?)",
                (account, account, MAX_PREP_PER_ACCOUNT),
            )
        return body

    def count(self, account: str) -> int:
        """Players with notes, leagues with a plan or goals, notes on leaguemates or finished
        preparation, and one for the person's own calls."""
        with self._lock:
            return self._count(account) + sum(
                int(self._db.execute(query, (account,)).fetchone()[0])
                for query in (
                    "SELECT COUNT(*) FROM (SELECT league FROM plans WHERE account = ?1 "
                    "UNION SELECT league FROM goals WHERE account = ?1)",
                    "SELECT COUNT(*) FROM mates WHERE account = ? AND emptied = 0",
                    "SELECT COUNT(*) FROM prep_done WHERE account = ?",
                    "SELECT COUNT(*) FROM own_calls WHERE account = ?",
                )
            )

    def delete_account(self, account: str) -> int:
        with self._lock:
            self._db.execute("DELETE FROM list_order WHERE account = ?", (account,))
            self._db.execute("DELETE FROM looks WHERE account = ?", (account,))
            plans = self._db.execute("DELETE FROM plans WHERE account = ?", (account,))
            goals = self._db.execute("DELETE FROM goals WHERE account = ?", (account,))
            mates = self._db.execute("DELETE FROM mates WHERE account = ?", (account,))
            done = self._db.execute("DELETE FROM prep_done WHERE account = ?", (account,))
            calls = self._db.execute("DELETE FROM own_calls WHERE account = ?", (account,))
            cursor = self._db.execute("DELETE FROM notes WHERE account = ?", (account,))
            removed = (plans, goals, mates, done, calls, cursor)
            return sum(query.rowcount for query in removed)
