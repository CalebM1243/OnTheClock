"""Whom each player's club plays in the week a page shows (issue #2947), put on every row of
an answer that has a ``meets`` field. From the schedule the pages already read for kickoffs:
no new outside read. A bye, or a week whose schedule can't be had, leaves it out."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from pydantic import BaseModel, Field

from ontheclock.domain.models import DomainModel
from ontheclock.waivers.matchup import WeekLines


class MeetsOut(DomainModel):
    opponent: str
    home: bool
    """His club is at home, or the game is on neither club's ground."""


def meets_field() -> Any:
    """The ``meets`` of a row: left out of the answer when there is no game to name."""
    return Field(
        default=None,
        exclude_if=lambda v: v is None,
        json_schema_extra={"x-omitted": True},
    )


def meets_of(games: WeekLines | None) -> dict[str, MeetsOut]:
    """By club, the game it has that week; empty when the week's games aren't known."""
    found: dict[str, MeetsOut] = {}
    for club, game in ({} if games is None else games.games).items():
        if game.opponent is None:
            continue
        venue = game.venue
        neutral = venue is not None and venue.location.lower() == "neutral"
        found[club] = MeetsOut(opponent=game.opponent, home=game.home or neutral)
    return found


def with_meets[T](answer: T, meets: Mapping[str, MeetsOut]) -> T:
    """``answer`` with the game of every row in it that has a club that plays; the same
    object when there is none."""
    return answer if not meets else cast(T, _met(answer, meets))


def _met(value: Any, meets: Mapping[str, MeetsOut]) -> Any:
    if isinstance(value, list):
        met = [_met(v, meets) for v in value]
        return met if any(a is not b for a, b in zip(met, value, strict=True)) else value
    if not isinstance(value, BaseModel):
        return value
    fields = type(value).model_fields
    changed: dict[str, Any] = {}
    if "meets" in fields:
        # A free player's row names him one level down.
        player = getattr(value, "player", value)
        found = meets.get(getattr(player, "team", None) or "")
        if found is not None:
            changed["meets"] = found
    for field in fields:
        if field != "meets" and (new := _met(old := getattr(value, field), meets)) is not old:
            changed[field] = new
    return value.model_copy(update=changed) if changed else value
