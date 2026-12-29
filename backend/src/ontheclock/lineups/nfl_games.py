"""Every NFL game of a week, from the raw answer of Sleeper's scores feed (issue #2035).

Shown only: no projection, chance or advice reads it. The feed isn't in Sleeper's public
documentation, so every field is checked and a game that can't be placed is left out. Its
betting lines are not read.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from ontheclock.domain.nfl import team_code

State = Literal["before", "on", "over", "postponed", "canceled"]
TimeOf = Callable[[dict[str, object]], str | None]

_POSTPONED = frozenset({"postponed", "suspended"})
_DELAYED = "delayed"
"""Held up for now, such as by lightning, and played the same day: before its kickoff or in
the middle of it."""
_CANCELED = frozenset({"canceled", "cancelled"})
_MOST_POINTS = 200
_LONGEST_CHANNEL = 40
_CHANNELS = {"AMZN": "Prime Video", "PEAK": "Peacock", "NFLN": "NFL Network"}
"""The feed's codes as people know them; any other channel is shown as sent."""


@dataclass(frozen=True)
class NflGame:
    away: str
    home: str
    kickoff: datetime | None
    state: State
    channel: str | None = None
    away_score: int | None = None
    home_score: int | None = None
    time: str | None = None
    """While it is on: "Q3 4:12", "Half" or "OT 6:20"."""
    ball: str | None = None
    """The club that has it."""
    red_zone: bool = False
    away_record: str | None = None
    home_record: str | None = None


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _score(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= _MOST_POINTS:
        return value
    return None


def _kickoff(value: object) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return at if at.tzinfo is not None else None


def _record(value: object) -> str | None:
    """``"5-9-0"`` as ``"5-9"``; ties are said only when there are some."""
    parts = str(value or "").split("-")
    if len(parts) != 3 or not all(part.isdecimal() and len(part) <= 2 for part in parts):
        return None
    return "-".join(parts if int(parts[2]) else parts[:2])


def _state(row: dict[str, object], game: dict[str, object]) -> State:
    words = {str(row.get("status") or "").lower(), str(game.get("status") or "").lower()}
    if words & _POSTPONED:
        return "postponed"
    if game.get("canceled") is True or words & _CANCELED:
        return "canceled"
    if game.get("is_over") is True:
        return "over"
    if _DELAYED in words and isinstance(number := game.get("quarter_num"), int) and number >= 1:
        return "on"
    return "on" if game.get("is_in_progress") is True else "before"


def _game(row: object, time_of: TimeOf) -> NflGame | None:
    game = row.get("metadata") if isinstance(row, dict) else None
    if not isinstance(row, dict) or not isinstance(game, dict):
        return None
    away, home = (team_code(_text(game.get(k))) for k in ("away_team", "home_team"))
    if away is None or home is None or away == home:
        return None
    state = _state(row, game)
    played = state in ("on", "over")
    time = time_of(game) if state == "on" else None
    # Nobody has it at the half, whatever the feed still says.
    playing = state == "on" and time != "Half"
    ball = team_code(_text(game.get("possession"))) if playing else None
    channel = _text(game.get("channel"))
    return NflGame(
        away=away,
        home=home,
        kickoff=_kickoff(game.get("date_time")),
        state=state,
        channel=None if channel is None else _CHANNELS.get(channel, channel[:_LONGEST_CHANNEL]),
        away_score=_score(game.get("away_score")) if played else None,
        home_score=_score(game.get("home_score")) if played else None,
        time=time,
        ball=ball if ball in (away, home) else None,
        red_zone=playing and team_code(_text(game.get("red_zone"))) in (away, home),
        away_record=_record(game.get("away_record")),
        home_record=_record(game.get("home_record")),
    )


def parse_games(raw: object, time_of: TimeOf) -> list[NflGame]:
    """Every game that can be placed, in the feed's order. ``time_of``: where a game in
    progress stands, from its fields."""
    rows = raw if isinstance(raw, list) else []
    return [game for row in rows if (game := _game(row, time_of)) is not None]
