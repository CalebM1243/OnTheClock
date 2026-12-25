"""A league's name as it may appear in a notification."""

from __future__ import annotations

import unicodedata
from typing import Protocol

JOINER = "\u200d"
"""Joins the parts of one emoji (a family, a flag); kept, though it is a control-like mark."""
TITLE_CHARS = 40
"""A league's name is other people's text: this many characters at most."""


def clean_title(raw: str) -> str:
    """A league name safe to put in a notification: no line breaks or control characters,
    spaces collapsed, cut at :data:`TITLE_CHARS`."""
    kept = "".join(
        " " if (unicodedata.category(c).startswith("C") and c != JOINER) or c.isspace() else c
        for c in raw
    )
    return " ".join(kept.split())[:TITLE_CHARS].strip()


A_PLAYER = "a player we don't know yet"
"""Who a player is called whose name nobody sent, never by his number."""


class Named(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def position(self) -> str | None: ...


def player_name(player: Named) -> str:
    """A player as the app writes him: a team defense is "Patriots D/ST". :data:`A_PLAYER`
    when the read gave his number for a name."""
    if player.name.lstrip("-").isdecimal() and player.position != "DEF":
        return A_PLAYER
    if player.position != "DEF" or player.name.endswith("D/ST"):
        return player.name
    return f"{player.name.split()[-1]} D/ST"
