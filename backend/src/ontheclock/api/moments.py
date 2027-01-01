"""Puts "Just now" (:mod:`ontheclock.lineups.moments`) on my own matchup answer: what
changed for a starter of either side since someone began to look, in the league's points."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Literal

from fastapi import Request

from ontheclock.api.stat_lines import any_scored, stat_lines_of
from ontheclock.domain.models import DomainModel
from ontheclock.features import STAT_LINES, feature_on
from ontheclock.lineups.moments import Stats, worth

LEAST_POINTS = 2.0
MOST_SHOWN = 20


class MomentOut(DomainModel):
    at: datetime
    """When the change was seen."""
    player_id: str
    side: Literal["mine", "theirs"]
    words: str
    points: float
    """What it added to his score, or took off, in the league's scoring."""


async def moments_of(
    request: Request,
    season: int,
    week: int,
    sides: Mapping[str, tuple[str, Literal["mine", "theirs"]]],
    score: Callable[[str], Callable[[Stats], float]],
    answer: object,
) -> tuple[list[MomentOut], datetime] | None:
    """``sides``: by Sleeper's number, the id and side the answer has for a starter.
    ``score``: how the league scores that player. ``None`` while there is nothing to tell
    from: nobody has points yet, or the stats were never read."""
    if not feature_on(request, STAT_LINES) or not any_scored(answer):
        return None
    lines = stat_lines_of(request.app)
    await lines.stats(season, week)
    since = lines.moments.since(season, week)
    if since is None:
        return None
    found = []
    for moment in lines.moments.of(season, week, sides.keys()):
        points = worth(moment, score(moment.player_id))
        if abs(points) < LEAST_POINTS:
            continue
        player_id, side = sides[moment.player_id]
        found.append(
            MomentOut(
                at=moment.at, player_id=player_id, side=side, words=moment.words, points=points
            )
        )
        if len(found) == MOST_SHOWN:
            break
    return found, since
