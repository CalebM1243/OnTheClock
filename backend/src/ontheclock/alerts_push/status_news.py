"""Which of a person's players changed status, and what to say (issue #2106,
docs/ALERTS.md). Pure: no I/O.

A player is told of when he becomes doubtful, out, on injured reserve, on the PUP list or
suspended, and when he comes back from one of those. "Questionable" by itself changes most
days and is not news. "Doubtful" and "out" are about one week's game: a tag still there once
that game is over says nothing about the next one, so it is carried without a word until the
next kickoff is near. What has been told is remembered by player, status and week, and a
player is spoken of at most once a day.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

PLAYING = ""
AWAY = "away"
"""Not playing, for a reason nobody is told of: never "back", and no news by itself."""
_GRADES = {
    "DOUBTFUL": "doubtful",
    "OUT": "out",
    "IR": "ir",
    "INJURY_RESERVE": "ir",
    "PUP": "pup",
    "SUS": "suspended",
    "SUSPENDED": "suspended",
    "SUSPENSION": "suspended",
    "NA": AWAY,
    "DNR": AWAY,
}
_WORDS = {
    "doubtful": "doubtful",
    "out": "out",
    "ir": "on IR",
    "pup": "on the PUP list",
    "suspended": "suspended",
}
FOR_THE_GAME = frozenset({"doubtful", "out"})
"""Statuses about this week's game, so the line says which day that is."""
_CARRIED = "~"
"""Before a status that may be left over from a game already played."""
SAID_SECONDS = 3 * 3600.0
"""A message this new that already named the change is enough."""
MAX_KEPT = 1000
"""Players remembered for one account: far more than any real set of leagues holds."""
MAX_KEY = 80
"""A player's key is cut here: the names come from the platforms."""


def grade(injury: str | None) -> str:
    """The status that matters, :data:`PLAYING` for healthy, questionable and the rest."""
    return _GRADES.get((injury or "").strip().upper(), PLAYING)


@dataclass(frozen=True)
class Sighting:
    """One of the person's players as a league's read has him now."""

    key: str
    """The same player in two leagues has the same key."""
    grade: str
    injury: str = ""
    """The platform's word, for a player who is back but still questionable."""


@dataclass(frozen=True)
class Memory:
    """What an account's check knew last time."""

    season: int = 0
    at: float = 0.0
    """When it was last looked (epoch seconds)."""
    known: dict[str, str] = field(default_factory=dict)
    """By player, the status last accounted for."""
    told: dict[str, tuple[int, str, str]] = field(default_factory=dict)
    """By player, ``(week, status, day)`` of the last message about him."""
    weeks: dict[str, int] = field(default_factory=dict)
    """By player, the week he was last looked at in."""

    def to_json(self) -> dict[str, Any]:
        return {
            "season": self.season,
            "at": self.at,
            "known": self.known,
            "told": {key: list(value) for key, value in self.told.items()},
            "weeks": self.weeks,
        }

    @staticmethod
    def from_json(data: object) -> Memory:
        """What :meth:`to_json` wrote; anything else is no memory at all."""
        if not isinstance(data, dict):
            return Memory()
        try:
            return Memory(
                int(data["season"]),
                float(data["at"]),
                {str(k): str(v) for k, v in data["known"].items()},
                {str(k): (int(w), str(g), str(d)) for k, (w, g, d) in data["told"].items()},
                {str(k): int(v) for k, v in data.get("weeks", {}).items()},
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            return Memory()


Hold = Literal["tell", "accept", "wait", "carry"]
"""``accept``: taken as known, without a message. ``wait``: looked at again next time.
``carry``: the status may be left over from his last game; kept without a word. A status
already carried is asked about with ``True``."""


def _before(known: str | None, last_week: int | None, player: Sighting, week: int) -> str | None:
    """What he was known as, for this week: ``None`` if never seen. A doubtful or out tag
    from an earlier week's game is over, and one still shown in a new week is carried."""
    if known is None or last_week in (None, week):
        return known
    if player.grade in FOR_THE_GAME:
        return _CARRIED + player.grade
    return PLAYING if known.removeprefix(_CARRIED) in FOR_THE_GAME else known


def _settled(
    was: str | None, player: Sighting, hold: Callable[[Sighting, bool], Hold]
) -> str | None:
    """What to remember him as when there is nothing to weigh up; ``None``: there may be
    news."""
    if was is None:  # the starting point
        left_over = player.grade in FOR_THE_GAME and hold(player, False) == "carry"
        return _CARRIED + player.grade if left_over else player.grade
    if was == player.grade or player.grade == AWAY:
        return player.grade
    if was.startswith(_CARRIED) and player.grade == PLAYING:
        return PLAYING  # last game's tag cleared: nothing happened
    return None


def look(
    memory: Memory,
    seen: Sequence[Sighting],
    week: int,
    day: str,
    hold: Callable[[Sighting, bool], Hold],
) -> tuple[Memory, list[Sighting]]:
    """The new memory and the players to tell of. A player not seen before only sets the
    starting point."""
    known, told, weeks = dict(memory.known), dict(memory.told), dict(memory.weeks)
    news: list[Sighting] = []
    for player in seen:
        was = _before(known.get(player.key), weeks.get(player.key), player, week)
        weeks[player.key] = week
        if was is not None:
            known[player.key] = was
        settled = _settled(was, player, hold)
        if settled is not None:
            known[player.key] = settled
            continue
        last = told.get(player.key)
        if last is not None and last[:2] == (week, player.grade):
            known[player.key] = player.grade
            continue
        if last is not None and last[2] == day:
            continue  # spoken of today: whatever holds tomorrow is told then
        verdict = hold(player, was is not None and was.startswith(_CARRIED))
        if verdict == "carry":
            known[player.key] = _CARRIED + player.grade
        if verdict in ("wait", "carry"):
            continue
        known[player.key] = player.grade
        if verdict == "tell":
            told[player.key] = (week, player.grade, day)
            news.append(player)
    # An earlier week's message no longer holds anything back.
    told = {key: was for key, was in told.items() if was[0] == week or was[2] == day}
    here = [player.key for player in seen]
    return Memory(
        memory.season, memory.at, _capped(known, here), _capped(told, here), _capped(weeks, here)
    ), news


def _capped[Value](kept: dict[str, Value], first: Sequence[str]) -> dict[str, Value]:
    """At most :data:`MAX_KEPT` entries, the players seen just now before the rest."""
    if len(kept) <= MAX_KEPT:
        return kept
    order = dict.fromkeys(key for key in (*first, *kept) if key in kept)
    return {key: kept[key] for key in list(order)[:MAX_KEPT]}


NO_FILL = "See free agents."


def line(name: str, player: Sighting, day: str, *, unsure: bool, fill: str | None) -> str:
    """``day``: the weekday of his game, "" when not known. ``unsure``: the roster was read
    long ago. ``fill``: the bench player to start instead, :data:`NO_FILL` with nobody to,
    ``None`` to say nothing of it."""
    if player.grade == PLAYING:
        now = "questionable now" if player.injury.strip().lower() == "questionable" else "back"
        text = f"{name} is {now}"
    else:
        text = f"{name} is {_WORDS[player.grade]}"
        if player.grade in FOR_THE_GAME and day:
            text += f" for {day}"
    if unsure:
        text += ", if you still have him"
    text += "."
    if fill == NO_FILL:
        return f"{text} {NO_FILL}"
    return text if fill is None else f"{text} Your best fill-in: {fill} on your bench."


def already_said(bodies: Sequence[str], name: str, status: str) -> bool:
    """Whether one of ``bodies`` has a line naming the player with this status."""
    word = _WORDS.get(status)
    if word is None:
        return False
    return any(name in one and word in one for body in bodies for one in body.splitlines())


def readable(memory: Memory) -> list[dict[str, Any]]:
    """The memory in words, for the copy a person downloads of what is kept about them."""
    found = []
    for key in sorted({*memory.known, *memory.told}):
        name, _, team = key.partition("|")
        last = memory.told.get(key)
        status = memory.known.get(key)
        found.append(
            {
                "player": name,
                "team": team,
                "lastSeen": None if status is None else status.removeprefix(_CARRIED),
                "lastMessage": None
                if last is None
                else {"week": last[0], "status": last[1], "day": last[2]},
            }
        )
    return found
