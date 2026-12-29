"""Places for advice: how many drafts the server advises at once (issue #1108).

Advice for a snake draft costs the server CPU on every pick (docs/CAPACITY.md has what a
server holds). Past that, one draft more makes every draft slow. So there is one limit,
``ONTHECLOCK_MAX_ADVISED_DRAFTS``: a draft takes a *place* the first time someone
following it asks for advice, and keeps it until the draft ends. A draft that finds
every place taken is told so at once (the live channel sends ``busy``), keeps its
board, and asks again every ``retry_seconds``; it gets advice when a place is free.

* A place belongs to a draft, not to a connection: a reload, a second device or a
  reconnect keeps it.
* The places in use are saved in a small file, so a server restart does not hand a
  running draft's place to someone else (the draft would come back and be told it is
  busy in the middle of its own draft).
* A place is also let go after ``idle_seconds`` without anyone asking for advice (a
  draft nobody follows any more must not hold one for ever), and when the draft ends.
* No one person can hold them all: an account has at most ``per_account`` places (one
  more takes its own least recently used), and when every place is taken an account
  with fewer gets the least recently used place of the account with the most.
* ``max_drafts=0`` means no limit (nothing is saved then).
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

FILE_NAME = "advice-places.json"
BUSY_TEXT = "Busy right now: the board works, advice is waiting for a free place."
"""What the panel says while a draft waits for a place."""
PER_ACCOUNT = 5
"""Three followed drafts and two practice drafts: what an account may have open at once."""


class AdvicePlaces:
    def __init__(
        self,
        max_drafts: int,
        folder: Path | None = None,
        *,
        idle_seconds: float = 2 * 3600.0,
        retry_seconds: float = 30.0,
        per_account: int = PER_ACCOUNT,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """``max_drafts`` places (0: no limit). ``folder``: where the places in use are
        kept across restarts (``None``: not kept). ``clock`` is wall time (the saved
        file outlives the process)."""
        if max_drafts < 0:
            raise ValueError("max_drafts must not be negative")
        if idle_seconds <= 0 or retry_seconds <= 0:
            raise ValueError("idle_seconds and retry_seconds must be more than 0")
        self.max_drafts = max_drafts
        self.idle_seconds = idle_seconds
        self.retry_seconds = retry_seconds
        self.per_account = per_account
        self._clock = clock
        self._path = None if folder is None or max_drafts == 0 else folder / FILE_NAME
        self._held: dict[str, float] = {}
        """Draft id -> when advice was last asked for it."""
        self._owner: dict[str, str] = {}
        """Draft id -> who took its place (not saved: after a restart, the first to ask)."""
        self.refused = 0
        """How many asks were refused (for tests and logs)."""
        self._load()

    # ------------------------------------------------------------------ asking

    def claim(self, draft_id: str, client: str = "") -> bool:
        """Is there a place for this draft of ``client``'s? True when it already has one or
        one was free, or could be taken from someone with more (and now it has it). False:
        every place is taken."""
        if self.max_drafts == 0:
            return True
        now = self._clock()
        self._expire(now)
        if draft_id in self._held:
            self._held[draft_id] = now
            self._owner.setdefault(draft_id, client)
            return True
        victim = self._gives_way(client)
        if victim is not None:
            self._drop(victim)
        elif len(self._held) >= self.max_drafts:
            self.refused += 1
            return False
        self._held[draft_id] = now
        self._owner[draft_id] = client
        self._save()
        return True

    def release(self, draft_id: str) -> None:
        """The draft has ended: its place is free."""
        if draft_id in self._held:
            self._drop(draft_id)
            self._save()

    def _drop(self, draft_id: str) -> None:
        del self._held[draft_id]
        self._owner.pop(draft_id, None)

    def _gives_way(self, client: str) -> str | None:
        """The draft that loses its place for a new one of ``client``'s, if any: their own
        at their limit; else, when all are taken, one of the account with the most, which
        must still have as many as ``client`` afterwards (so two never trade places)."""
        by_owner: dict[str, list[str]] = {}
        for draft_id, owner in self._owner.items():
            by_owner.setdefault(owner, []).append(draft_id)
        mine = by_owner.get(client, [])
        if client and len(mine) >= self.per_account:
            return min(mine, key=self._held.__getitem__)
        if len(self._held) < self.max_drafts or not by_owner:
            return None
        most = max(by_owner.values(), key=len)
        if len(most) - 1 < len(mine) + 1:
            return None
        return min(most, key=self._held.__getitem__)

    def holds(self, draft_id: str) -> bool:
        return draft_id in self._held

    def __len__(self) -> int:
        return len(self._held)

    # --------------------------------------------------------------- keeping

    def _expire(self, now: float) -> None:
        gone = [key for key, seen in self._held.items() if now - seen >= self.idle_seconds]
        for key in gone:
            self._drop(key)
        if gone:
            self._save()

    def _load(self) -> None:
        """Take the places a former run kept. Each starts its idle time afresh: the
        draft may be back at any moment, and one that never is lets go by itself."""
        path = self._path
        if path is None:
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            ids = data["drafts"]
            if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
                raise ValueError("drafts is not a list of ids")
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError) as exc:
            log.warning("the kept advice places were not read (%s)", type(exc).__name__)
            return
        now = self._clock()
        for draft_id in ids[: self.max_drafts]:
            self._held[draft_id] = now

    def _save(self) -> None:
        path = self._path
        if path is None:
            return
        part = path.with_name(path.name + ".part")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            part.write_text(json.dumps({"drafts": sorted(self._held)}), encoding="utf-8")
            os.replace(part, path)
        except OSError as exc:  # a full disk must not stop advice
            log.warning("the advice places were not kept (%s)", type(exc).__name__)
