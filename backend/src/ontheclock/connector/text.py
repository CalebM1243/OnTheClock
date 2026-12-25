"""Text written by other people (league, team and manager names), made safe to show."""

from __future__ import annotations

import re
import unicodedata

MAX_NAME = 60
_SPACES = re.compile(r"\s+")


def clean(text: object, limit: int = MAX_NAME) -> str:
    """No control or format characters (line breaks included), blanks collapsed, cut at
    ``limit`` characters."""
    kept = "".join(
        " " if ch.isspace() else ch
        for ch in str(text)
        if not unicodedata.category(ch).startswith(("C", "Z")) or ch.isspace()
    )
    return _SPACES.sub(" ", kept).strip()[:limit]
