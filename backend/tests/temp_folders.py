"""Where the tests' temporary folders are made.

Many tests make small databases, and each write waits for the disk. On Linux the folders
go in memory (``/dev/shm``) when it has room: a file of account tests took 80 s on the disk
and 43 s there (#2349). Elsewhere, and where ``/dev/shm`` is small (a container's default
is 64 MB), they stay where pytest puts them. The files about the disk itself keep a folder
on it (:data:`ON_DISK`).
"""

from __future__ import annotations

import os
import shutil
from collections.abc import MutableMapping
from pathlib import Path

MEMORY = Path("/dev/shm")  # noqa: S108 (pytest numbers its own folders in it)
ROOM_NEEDED = 2_000_000_000

ON_DISK = frozenset(
    {
        "test_damaged_files.py",
        "test_league_copies.py",
        "test_problems.py",
        "test_saved_draft_limits.py",
        "test_store_copies.py",
        "test_usage_app.py",
    }
)
"""Files about a full disk, a write cut short, a copy put back or how much is free."""


def use_memory(environment: MutableMapping[str, str] = os.environ, memory: Path = MEMORY) -> bool:
    """Point pytest's temporary folders at memory; a place already named is left alone."""
    if "PYTEST_DEBUG_TEMPROOT" in environment or not memory.is_dir():
        return False
    if not os.access(memory, os.W_OK) or shutil.disk_usage(memory).free < ROOM_NEEDED:
        return False
    environment["PYTEST_DEBUG_TEMPROOT"] = str(memory)
    return True
