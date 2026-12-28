"""What has been read of a person's career, kept per account so a finished season is read
once. League names and records, sealed with the data key when the server has one; one file
an account under ``kept_dir/career``, or in memory where the server keeps no files."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from ontheclock.sealing import DataKey, SealError

_LOG = logging.getLogger(__name__)

OWNER = 0
"""The operator's own key, which is no account."""


class CareerStore:
    def __init__(self, directory: Path | None, key: DataKey | None) -> None:
        self._dir = directory
        self._key = key
        self._memory: dict[int, str] = {}

    def _path(self, account_id: int) -> Path | None:
        return None if self._dir is None else self._dir / f"{int(account_id)}.json"

    def _text(self, account_id: int) -> str | None:
        path = self._path(account_id)
        if path is None:
            return self._memory.get(account_id)
        try:
            return path.read_text()
        except FileNotFoundError:
            return None

    def get(self, account_id: int) -> dict[str, Any] | None:
        text = self._text(account_id)
        if text is None:
            return None
        try:
            if self._key is not None:
                text = self._key.open(text, f"career:{account_id}")
            found = json.loads(text)
        except (ValueError, SealError):
            _LOG.warning("career: a kept file can't be read; it is read again from Sleeper")
            return None
        return found if isinstance(found, dict) else None

    def save(self, account_id: int, value: dict[str, Any]) -> None:
        text = json.dumps(value, separators=(",", ":"))
        if self._key is not None:
            text = self._key.seal(text, f"career:{account_id}")
        path = self._path(account_id)
        if path is None:
            self._memory[account_id] = text
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.tmp")
        tmp.write_text(text)
        os.replace(tmp, path)

    def count(self, account_id: int) -> int:
        return 0 if self._text(account_id) is None else 1

    def forget(self, account_id: int) -> int:
        held = self.count(account_id)
        self._memory.pop(account_id, None)
        path = self._path(account_id)
        if path is not None:
            path.unlink(missing_ok=True)
        return held
