"""What stood between a team and another: where the points each could have started came
from (issue #3049). Pure: no I/O. docs/TRANSACTIONS.md.

For the regular season, every week's best legal lineup (in hindsight) is split by how
each player came to the team (:mod:`.built`), kickers and defenses included. The points a
team really started are kept beside it, so the difference between two teams' starting
points is the difference between what they could have started, part by part, plus the
difference in what each left on its bench.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from ontheclock.transactions.built import ADDED, OTHER, BuiltPlayer, built_of
from ontheclock.transactions.draft import DraftPick
from ontheclock.transactions.grade import Move, SeasonData
from ontheclock.transactions.regret import best_lineup


@dataclass(frozen=True)
class GapTeam:
    team: int
    started: float
    """Points the team's starting lineups really scored."""
    could: Mapping[str, float]
    """Source -> points of the best lineups; a move nothing explains counts as picked up."""
    best: Mapping[str, BuiltPlayer]
    """Source -> the player who gave the most of it."""


def gap_of(
    data: SeasonData,
    moves: Sequence[Move],
    draft: Sequence[DraftPick],
    *,
    last_week: int,
    dynasty: bool,
    names: Mapping[str, str],
    about: Callable[[str], tuple[str | None, str | None]],
    first_week: int = 1,
) -> tuple[GapTeam, ...] | None:
    """``None`` without a draft (nothing could be told apart from it) or a lineup."""
    if not draft:
        return None
    started_points: dict[int, float] = {}
    lineups: dict[int, dict[int, frozenset[str]]] = {}
    for week, by_team in data.starters.items():
        if week > last_week or week not in data.rosters:
            continue
        points = data.points.get(week, {})
        for team, started in by_team.items():
            if not started:
                continue
            real = sum(points.get(p, 0.0) for p in started)
            roster = data.rosters[week].get(team, frozenset()) | started
            best, chosen = best_lineup(data, week, roster, started)
            # A starter whose position isn't known can't be in the best lineup but scored.
            lineups.setdefault(week, {})[team] = chosen if best >= real else started
            started_points[team] = started_points.get(team, 0.0) + real
    could = built_of(
        replace(data, starters=lineups),
        moves,
        draft,
        last_week=last_week,
        dynasty=dynasty,
        names=names,
        about=about,
        first_week=first_week,
    )
    if could is None:
        return None
    found = []
    for built in could.teams:
        points = dict(built.all.points)
        top_of = {source: ranked[0] for source, ranked in built.all.best.items()}
        other = points.pop(OTHER, 0.0)
        if other:
            points[ADDED] = round(points.get(ADDED, 0.0) + other, 2)
        stray = top_of.pop(OTHER, None)
        if stray is not None and stray.points > getattr(top_of.get(ADDED), "points", 0.0):
            top_of[ADDED] = stray
        found.append(GapTeam(built.team, round(started_points[built.team], 2), points, top_of))
    return tuple(found)
