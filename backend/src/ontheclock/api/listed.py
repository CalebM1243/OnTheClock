"""Names for the players our projections leave out: Sleeper leagues roster defensive
players and players cut from the NFL, who have no projection to read a name from. Sleeper's
player list, held for drafts, knows them. Only what is shown changes: nobody gets a
position or points here, so no advice does either."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.sessions.depth_chart import Depth
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.waivers.defenders import Defender

UNKNOWN_PLAYER = "A player we don't know yet"
"""Shown for a player neither the projections nor the list can name, never his number."""


def listed_players(app: FastAPI) -> Mapping[str, SleeperPlayer]:
    """Sleeper's player list by id as held now; empty while there is none (never waits)."""
    held: SleeperPlayerList | None = getattr(app.state, "sleeper_players", None)
    return (None if held is None else held.positions()) or {}


async def read_players(app: FastAPI) -> Mapping[str, SleeperPlayer]:
    """As :func:`listed_players`, but reading the list if none is held: for an answer
    that has no other source of names."""
    if found := listed_players(app):
        return found
    held = getattr(app.state, "sleeper_players", None)
    index = None if held is None else await held.index()
    return {} if index is None else index.players


def list_missing(app: FastAPI) -> bool:
    """No list is held although one can be had, so not finding a player in it says nothing
    about him: answer :func:`not_read`, never that there is no such player."""
    held = getattr(app.state, "sleeper_players", None)
    return bool(getattr(held, "can_arrive", False)) and not listed_players(app)


def not_read() -> HTTPException:
    return HTTPException(
        status_code=503,
        detail="The player list isn't read yet. Try again.",
        headers={"Retry-After": "60"},
    )


def listed_depth(app: FastAPI, player_id: str) -> Depth | None:
    """His spot and place on his club's depth chart, by Sleeper's list as held now."""
    held = getattr(app.state, "sleeper_players", None)
    read = getattr(held, "depth", None)
    return None if read is None else read().get(player_id)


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
    name = getattr(value, "name", None)
    if isinstance(player_id, str) and name in (player_id, DEFENDER):
        player = listed.get(player_id)
        if player is not None and player.name:
            changed = {"name": player.name, "team": player.team}
        elif name == player_id and player_id.isdecimal():
            changed = {"name": UNKNOWN_PLAYER}
    for field in type(value).model_fields:
        old = getattr(value, field)
        if (new := _named(old, listed)) is not old:
            changed[field] = new
    return value.model_copy(update=changed) if changed else value


def with_defenders[T](answer: T, defenders: Mapping[str, Defender]) -> T:
    """``answer`` with the position and club of every defender in it who has no position
    (we don't rate him); the same object when there is none."""
    return answer if not defenders else _placed(answer, defenders)


def _placed(value: Any, defenders: Mapping[str, Defender]) -> Any:
    if isinstance(value, list):
        placed = [_placed(v, defenders) for v in value]
        return placed if any(a is not b for a, b in zip(placed, value, strict=True)) else value
    if not isinstance(value, BaseModel):
        return value
    changed: dict[str, Any] = {}
    player_id = getattr(value, "player_id", None)
    known = defenders.get(player_id) if isinstance(player_id, str) else None
    if known is not None and getattr(value, "position", "") is None:
        changed = {"position": known.position, "team": known.team, "injury": known.injury}
        if getattr(value, "name", None) in (player_id, DEFENDER):
            changed["name"] = known.name
    for field in type(value).model_fields:
        old = getattr(value, field)
        if (new := _placed(old, defenders)) is not old:
            changed[field] = new
    return value.model_copy(update=changed) if changed else value
