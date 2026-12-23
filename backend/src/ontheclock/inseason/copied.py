"""When the operator's PC last finished copying the server's irreplaceable files (#862).

``ontheclock admin captures pull`` posts to ``POST /api/v1/admin/captures/copied`` at the
end of a complete pull; the server keeps only that time, in one small file on the volume
beside the captures folder, and shows it as ``capturesCopiedAt`` on ``/healthz``. The
file also holds when the server first looked (``since``): a server where no copy has ever
finished is late 14 days after that, and not before. A daily workflow reads both
(the check in ``.github/workflows/captures-health.yml``)."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

log = logging.getLogger(__name__)

FILE = "captures-copied.json"


class CopyMarker:
    def __init__(
        self, folder: Path, now: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._path = folder / FILE
        self._now = now

    def _held(self) -> dict[str, str]:
        try:
            held = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(held, dict):
            return {}
        return {k: v for k, v in held.items() if k in ("since", "at") and isinstance(v, str)}

    def _write(self, held: dict[str, str]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=self._path.parent, prefix=".copied-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(held, handle)
            os.replace(name, self._path)
        finally:
            Path(name).unlink(missing_ok=True)

    def read(self) -> tuple[str, str]:
        """``(since, at)``: when the server first looked, and when a copy last finished
        (``""`` if never). Starts the clock on the first read."""
        held = self._held()
        if "since" not in held:
            held["since"] = self._now().isoformat()
            with contextlib.suppress(OSError):
                self._write(held)
        return held["since"], held.get("at", "")

    def mark(self) -> str:
        """A copy has just finished. Raises ``OSError`` if the time can't be kept."""
        held = self._held()
        held.setdefault("since", self._now().isoformat())
        held["at"] = self._now().isoformat()
        self._write(held)
        return held["at"]
