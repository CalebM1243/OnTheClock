"""What happened to players (#2875): the changes the server already saves, joined into one
list, newest day first. Each row is one player on one day with its facts; no text from
anywhere else, and no cause or return date nobody gave. No league in it."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from ontheclock import club_changes, depth_changes, injury_changes
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.domain.enums import Position

MOST_ROWS = 200
MOST_ADDED = 5
_FANTASY = frozenset({Position.QB, Position.RB, Position.WR, Position.TE, Position.K})

Kind = Literal["injury", "club", "depth", "snaps", "adds"]


@dataclass(frozen=True, slots=True)
class Fact:
    kind: Kind
    before: str | None
    """The injury word, club, place on the depth chart or snap share before;
    ``None``: none, or not this kind."""
    after: str | None
    """For ``adds``: his place among the most added, ``"1"`` first."""


@dataclass(frozen=True, slots=True)
class Seen:
    player_id: str
    day: str
    fact: Fact


@dataclass(frozen=True, slots=True)
class Row:
    day: str
    player: SleeperPlayer
    facts: tuple[Fact, ...]
    known: bool
    """Somebody a fantasy manager would know: ``False`` shows only for one's own players."""


def injuries(rows: Iterable[injury_changes.Change]) -> list[Seen]:
    return [Seen(r.player_id, r.day, Fact("injury", r.before, r.after)) for r in rows]


def moves(rows: Iterable[club_changes.Change]) -> list[Seen]:
    return [Seen(r.player_id, r.day, Fact("club", r.before, r.after)) for r in rows]


def depth(rows: Iterable[depth_changes.Change]) -> list[Seen]:
    """Places on the club's chart at his position, 1 first; ``None``: not on it."""
    return [
        Seen(
            r.player_id,
            r.day,
            Fact(
                "depth",
                None if r.before is None else str(r.before),
                None if r.after is None else str(r.after),
            ),
        )
        for r in rows
    ]


def snaps(shares: Iterable[tuple[str, int, int]], day: str, least: float) -> list[Seen]:
    """``shares``: (player id, share before, share now) for the week read on ``day``."""
    return [
        Seen(player_id, day, Fact("snaps", str(before), str(now)))
        for player_id, before, now in shares
        if abs(now - before) >= least
    ]


def added(player_ids: Iterable[str], day: str) -> list[Seen]:
    """The most added today, in Sleeper's order."""
    return [
        Seen(player_id, day, Fact("adds", None, str(place)))
        for place, player_id in enumerate(list(player_ids)[:MOST_ADDED], start=1)
    ]


def news(
    seen: Iterable[Seen],
    players: Mapping[str, SleeperPlayer],
    known: Collection[str],
    today: date,
    days: int,
) -> list[Row]:
    """The last ``days`` days, today included; two changes to one man on one day are one
    row. A player the list doesn't have, or at no fantasy position, is left out."""
    first = (today - timedelta(days=days - 1)).isoformat()
    facts: dict[tuple[str, str], list[Fact]] = {}
    for one in seen:
        if first <= one.day <= today.isoformat():
            facts.setdefault((one.day, one.player_id), []).append(one.fact)
    rows = [
        Row(day, player, tuple(found), player_id in known or any(f.kind == "adds" for f in found))
        for (day, player_id), found in facts.items()
        if (player := players.get(player_id)) is not None and player.position in _FANTASY
    ]
    rows.sort(key=lambda r: r.player.name)
    rows.sort(key=lambda r: (r.day, r.known), reverse=True)
    return rows[:MOST_ROWS]
