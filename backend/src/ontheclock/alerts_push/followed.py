"""What an evening waiver message says about the players a person follows (issue #1987,
docs/ALERTS.md). Pure: no I/O.

A followed player is named once each time he comes free. The flag that says he was told
is set when a message names him (or when he was free as he was followed) and cleared when
he is seen on a team.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from ontheclock.alerts_push.names import player_name
from ontheclock.followed import Followed
from ontheclock.waivers.addable import Add

LINES_NAMED = 2
"""Followed players with their own line in one league's part of a message."""


@dataclass(frozen=True)
class Pool:
    """Who has whom in a league, from the read the message is made from."""

    taken: frozenset[str]
    """Everyone on a team, the person's own included."""
    addable: Mapping[str, Add]
    """Whether each free player can be added now or only claimed."""
    runs: Mapping[str, datetime] = field(default_factory=dict)
    """When a claim for him runs, where that is sure."""


State = Literal["taken", "free", "waivers"]


def state(pool: Pool, player_id: str) -> State | None:
    """``None``: it can't be told (which is not "free")."""
    if player_id in pool.taken:
        return "taken"
    found = pool.addable.get(player_id)
    if found == Add.NOW:
        return "free"
    return "waivers" if found == Add.CLAIM else None


@dataclass(frozen=True)
class News:
    lines: tuple[str, ...] = ()
    """What to add below the league's moves."""
    told: tuple[tuple[str, str], ...] = ()
    """``(player id, the line that names him)``: who counts as told if that line goes out."""
    gone: tuple[str, ...] = ()
    """Told before and now on a team: to be told again when next free."""


def followed_news(
    watched: Sequence[tuple[Followed, bool]],
    pool: Pool,
    named: Mapping[str, str],
    clock: Callable[[datetime], str],
) -> News:
    """``watched``: the league's followed players, each with whether he was told.
    ``named``: the players the message already names as a move, with that line.
    ``clock``: a time as the person reads it ("Wed 3 AM")."""
    lines: list[str] = []
    told: list[tuple[str, str]] = []
    gone: list[str] = []
    more = 0
    for player, was_told in watched:
        found = state(pool, player.player_id)
        if found == "taken":
            if was_told:
                gone.append(player.player_id)
        elif found is None or was_told:
            continue
        elif player.player_id in named:
            told.append((player.player_id, named[player.player_id]))
        elif len(lines) < LINES_NAMED:
            line = _line(player, found, pool.runs.get(player.player_id), clock)
            lines.append(line)
            told.append((player.player_id, line))
        else:
            more += 1
    if more:
        lines.append(f"and {more} more you follow.")
    return News(tuple(lines), tuple(told), tuple(gone))


def _line(
    player: Followed, found: State, run: datetime | None, clock: Callable[[datetime], str]
) -> str:
    who = f"{player_name(player)}, whom you follow,"
    if found == "free":
        return f"{who} is free now."
    return f"{who} is on waivers{'' if run is None else f' until {clock(run)}'}."


def moves_named(moves: Collection[tuple[str, str]], lines: Sequence[str]) -> dict[str, str]:
    """Which of ``moves`` (player id, name as written) ``lines`` name, each with its line."""
    found: dict[str, str] = {}
    for player_id, name in moves:
        line = next((ln for ln in lines if name in ln), None)
        if line is not None:
            found.setdefault(player_id, line)
    return found
