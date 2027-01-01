"""The last finished NFL season the past-season pages hold: one number, in
``last_season.json``, which the dashboard's build reads too. :mod:`.turn_over` writes it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Final

FILE: Final = Path(__file__).parent / "last_season.json"
LAST_SEASON: Final[int] = json.loads(FILE.read_text(encoding="utf-8"))["lastSeason"]
