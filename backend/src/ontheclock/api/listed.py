"""Names for the players our projections leave out: Sleeper leagues roster defensive
players and players cut from the NFL, who have no projection to read a name from. Sleeper's
player list, held for drafts, knows them. Only what is shown changes: nobody gets a
position or points here, so no advice does either."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from fastapi import FastAPI
from pydantic import BaseModel

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.sessions.espn_players import SleeperPlayerList

UNKNOWN_PLAYER = "A player we don't know yet"
"""Shown for a player neither the projections nor the list can name, never his number."""


def listed_players(app: FastAPI) -> Mapping[str, SleeperPlayer]:
    """Sleeper's player list by id as held now; empty while there is none (never waits)."""
    held: SleeperPlayerList | None = getattr(app.state, "sleeper_players", None)
    return (None if held is None else held.positions()) or {}


DEFENDER = "Defender"
"""What a defender is called until (or unless) Sleeper's list has his name."""


def with_names[T](answer: T, listed: Mapping[str, SleeperPlayer]) -> T:
    """``answer`` with a name and club for every player in it who carries his id for a
    name (:data:`UNKNOWN_PLAYER` for a number nobody knows); the same object when there is
    none."""
    return cast(T, _named(answer, listed))


def _named(value: Any, listed: Mapping[str, SleeperPlayer]) -> Any:
    if isinstance(value, list):
        named = [_named(v, listed) for v in value]
        return named if any(a is not b for a, b in zip(named, value, strict=True)) else value
    if not isinstance(value, BaseModel):
        return value
    changed: dict[str, Any] = {}
    player_id = getattr(value, "player_id", None)
    if isinstance(player_id, str) and getattr(value, "name", None) in (player_id, DEFENDER):
        player = listed.get(player_id)
        if player is not None and player.name:
            changed = {"name": player.name, "team": player.team}
        elif player_id.isdecimal():
            changed = {"name": UNKNOWN_PLAYER}
    for field in type(value).model_fields:
        old = getattr(value, field)
        if (new := _named(old, listed)) is not old:
            changed[field] = new
    return value.model_copy(update=changed) if changed else value
