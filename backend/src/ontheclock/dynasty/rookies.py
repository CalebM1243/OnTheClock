"""Rookie value: what a rookie taken at a given place has really scored, by season of
his career.

The age curves (:mod:`ontheclock.dynasty.aging`) were fitted on players who already
were starters, so they say nothing about how a rookie grows. Instead, past rookie
classes are followed: for each rookie in a season's rookie-draft ADP table, his points
in his first, second, ... season. By position and career season, a line is fitted to
those points against the log of the rookie-draft ADP (early picks score much more than
late ones, and the gap closes slowly):

    expected points in career season y  =  a + b x log(ADP)        (floored at 0)

**Time-safety.** A class drafted in season S has its career season y (0 = rookie year)
in S + y. :func:`fit_rookie_map` takes ``until``, the last season whose points it may
see, and uses a class's season y only if S + y <= until.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from ontheclock.dynasty.aging import POSITIONS, PlayerSeason
from ontheclock.prediction.adp import AdpTable

CAREER_SEASONS = 4
MIN_ROOKIES = 8
"""A position and career season needs at least this many rookies to fit a line."""


@dataclass(frozen=True, slots=True)
class RookieSeason:
    """One rookie in one season of his career."""

    player_id: str
    position: str
    drafted: int
    """The season of his rookie draft (his rookie season)."""
    adp: float
    """Rookie-draft ADP, 12-team pick units."""
    career_season: int
    """0: the rookie season."""
    points: float


@dataclass(frozen=True, slots=True)
class Line:
    level: float
    slope: float
    """Points per unit of log(ADP); below 0 when earlier picks score more."""
    rookies: int
    first: float = 1.0
    """The earliest rookie-draft ADP the line was fitted on. An earlier pick is read
    at this one: a line is never carried past the picks it was measured on (a
    quarterback taken first in a one-quarterback rookie draft would otherwise be
    expected to score 470 points)."""

    def at(self, adp: float) -> float:
        place = max(adp, self.first, 1.0)
        return max(0.0, self.level + self.slope * math.log(place))


@dataclass(frozen=True)
class RookieMap:
    lines: Mapping[tuple[str, int], Line]
    """(position, career season) -> line."""
    until: int

    def expected(self, position: str, adp: float, career_season: int) -> float | None:
        """Expected points; ``None`` where no line was fitted."""
        line = self.lines.get((position, career_season))
        return None if line is None else line.at(adp)


def rookie_seasons_played(
    tables: Mapping[int, AdpTable],
    stats: Mapping[int, Mapping[str, PlayerSeason]],
    *,
    until: int,
    career_seasons: int = CAREER_SEASONS,
) -> list[RookieSeason]:
    """Every rookie of every class in ``tables`` (rookie draft season -> rookie-draft ADP)
    in each career season up to ``until`` that ``stats`` holds. A rookie missing from a
    season's stats scored 0 in it (cut, hurt, buried on the depth chart). Only the
    positions the stats hold (QB, RB, WR, TE) are followed."""
    out: list[RookieSeason] = []
    for drafted, table in sorted(tables.items()):
        for entry in table.entries:
            if entry.position is None or str(entry.position) not in POSITIONS:
                continue  # no position, or a defender (the stats hold none: 0 points)
            for career in range(career_seasons):
                season = drafted + career
                if season > until or season not in stats:
                    break
                played = stats[season].get(entry.player_id)
                out.append(
                    RookieSeason(
                        player_id=entry.player_id,
                        position=str(entry.position),
                        drafted=drafted,
                        adp=entry.adp,
                        career_season=career,
                        points=played.points if played is not None else 0.0,
                    )
                )
    return out


def _fit_line(rows: Sequence[RookieSeason]) -> Line:
    xs = [math.log(max(row.adp, 1.0)) for row in rows]
    ys = [row.points for row in rows]
    n = len(rows)
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    spread = sum((x - mean_x) ** 2 for x in xs)
    slope = (
        0.0
        if spread == 0
        else sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)) / spread
    )
    return Line(
        level=mean_y - slope * mean_x, slope=slope, rookies=n, first=min(r.adp for r in rows)
    )


def fit_rookie_map(rows: Iterable[RookieSeason], *, until: int) -> RookieMap:
    """Lines by position and career season, from rookie seasons played up to ``until``."""
    groups: dict[tuple[str, int], list[RookieSeason]] = {}
    for row in rows:
        if row.drafted + row.career_season > until:
            continue
        groups.setdefault((row.position, row.career_season), []).append(row)
    lines = {key: _fit_line(group) for key, group in groups.items() if len(group) >= MIN_ROOKIES}
    return RookieMap(lines=lines, until=until)


@dataclass(frozen=True, slots=True)
class RookieCheck:
    rookies: int
    map_error: float
    """Root mean squared error of the map's expected points."""
    flat_error: float
    """The same for the mean of the position and career season (no ADP)."""


def check_class(rows: Sequence[RookieSeason], drafted: int, career_season: int) -> RookieCheck:
    """Fit on what was known before class ``drafted``'s season ``career_season`` was
    played, and score that season of that class: the map against the position's mean."""
    season = drafted + career_season
    known = [row for row in rows if row.drafted + row.career_season < season]
    fitted = fit_rookie_map(known, until=season - 1)
    means: dict[str, list[float]] = {}
    for row in known:
        if row.career_season == career_season:
            means.setdefault(row.position, []).append(row.points)
    target = [row for row in rows if row.drafted == drafted and row.career_season == career_season]
    map_sq = flat_sq = 0.0
    scored = 0
    for row in target:
        expected = fitted.expected(row.position, row.adp, career_season)
        history = means.get(row.position)
        if expected is None or not history:
            continue
        scored += 1
        map_sq += (row.points - expected) ** 2
        flat_sq += (row.points - sum(history) / len(history)) ** 2
    if scored == 0:
        raise ValueError(f"nothing to check for class {drafted}, career season {career_season}")
    return RookieCheck(
        rookies=scored,
        map_error=math.sqrt(map_sq / scored),
        flat_error=math.sqrt(flat_sq / scored),
    )
