"""Puts what each player has done in his game on his row of a lineup answer
(:mod:`ontheclock.lineups.stat_lines`). Sleeper leagues only: the lines are by Sleeper's
player numbers, and an ESPN league's points are from the last visit there."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from fastapi import FastAPI, Request
from pydantic import BaseModel

from ontheclock.features import STAT_LINES, feature_on
from ontheclock.lineups.stat_lines import StatLines


def stat_lines_of(app: FastAPI) -> StatLines:
    lines: StatLines | None = getattr(app.state, "stat_lines", None)
    if lines is None:
        # The client is looked up at each read, as for the game clock.
        async def feed(season: int, week: int) -> object:
            return await app.state.sleeper_client.get_raw_week_stats(str(season), week, fresh=True)

        lines = StatLines(feed)
        app.state.stat_lines = lines
    return lines


def _has_points(value: Any) -> bool:
    return isinstance(getattr(value, "player_id", None), str) and (
        getattr(value, "scored", None) is not None
    )


def any_scored(value: Any) -> bool:
    """Whether a player anywhere in an answer has points of this week."""
    if isinstance(value, list):
        return any(any_scored(v) for v in value)
    if not isinstance(value, BaseModel):
        return False
    return _has_points(value) or any(
        any_scored(getattr(value, f)) for f in type(value).model_fields
    )


def with_lines[T](answer: T, lines: Mapping[str, str]) -> T:
    """``answer`` with the line of every player in it who has points and a line; the same
    object when there is none."""
    return answer if not lines else cast(T, _lined(answer, lines))


def _lined(value: Any, lines: Mapping[str, str]) -> Any:
    if isinstance(value, list):
        lined = [_lined(v, lines) for v in value]
        return lined if any(a is not b for a, b in zip(lined, value, strict=True)) else value
    if not isinstance(value, BaseModel):
        return value
    changed: dict[str, Any] = {}
    if _has_points(value) and "line" in type(value).model_fields:
        line = lines.get(value.player_id)  # type: ignore[attr-defined]
        if line is not None:
            changed["line"] = line
    for field in type(value).model_fields:
        old = getattr(value, field)
        if (new := _lined(old, lines)) is not old:
            changed[field] = new
    return value.model_copy(update=changed) if changed else value


async def lined[T: BaseModel](request: Request, answer: T, season: int, week: int) -> T:
    """``answer`` for a Sleeper league with the lines of the week being played, read only
    once somebody in it has points."""
    if not feature_on(request, STAT_LINES) or not any_scored(answer):
        return answer
    return with_lines(answer, await stat_lines_of(request.app).week(season, week))
