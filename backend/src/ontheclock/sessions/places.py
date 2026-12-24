"""Places for advice: how many drafts the server advises at once (issue #1108).

Advice for a snake draft costs the server CPU on every pick (docs/CAPACITY.md has what a
server holds). Past that, the 20th draft makes every draft slow. So there is one limit,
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


class AdvicePlaces:
    def __init__(
        self,
        max_drafts: int,
        folder: Path | None = None,
        *,
        idle_seconds: float = 2 * 3600.0,
        retry_seconds: float = 30.0,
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
        self._clock = clock
        self._path = None if folder is None or max_drafts == 0 else folder / FILE_NAME
        self._held: dict[str, float] = {}
        """Draft id -> when advice was last asked for it."""
        self.refused = 0
        """How many asks were refused (for tests and logs)."""
        self._load()

    # ------------------------------------------------------------------ asking

    def claim(self, draft_id: str) -> bool:
        """Is there a place for this draft? True when it already has one or one was free
        (and now it has it). False: every place is taken."""
        if self.max_drafts == 0:
            return True
        now = self._clock()
        self._expire(now)
        if draft_id in self._held:
            self._held[draft_id] = now
            return True
        if len(self._held) >= self.max_drafts:
            self.refused += 1
            return False
        self._held[draft_id] = now
        self._save()
        return True

    def release(self, draft_id: str) -> None:
        """The draft has ended: its place is free."""
        if self._held.pop(draft_id, None) is not None:
            self._save()

    def holds(self, draft_id: str) -> bool:
        return draft_id in self._held

    def __len__(self) -> int:
        return len(self._held)

    # --------------------------------------------------------------- keeping

    def _expire(self, now: float) -> None:
        gone = [key for key, seen in self._held.items() if now - seen >= self.idle_seconds]
        for key in gone:
            del self._held[key]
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
