"""The yardsticks every model must beat, plus the rule that picks who is scored.

Everything here reads only an :class:`~ontheclock.projection.asof.AsOfData`.

Population (who is scored, the same for every model): for each fantasy position, the
top ``K`` veterans by ``0.6 x points(last season) + 0.4 x points(season before)``, plus
every rookie drafted in rounds 1-3. The rule uses nothing a model could game, so it
doesn't favour one model.
"""

from __future__ import annotations

import dataclasses
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from statistics import fmean
from typing import Protocol, cast

from ontheclock.projection.actuals import SCORINGS, SeasonLine, season_lines
from ontheclock.projection.asof import AsOfData

POSITIONS = ("QB", "RB", "WR", "TE")
DEFAULT_QUOTAS: Mapping[str, int] = {"QB": 24, "RB": 60, "WR": 72, "TE": 24}
"""Roughly the players rostered in a 12-team league, with a little depth."""
ROOKIE_ROUNDS = 3
SEASON_GAMES = 17


@dataclass(frozen=True)
class Candidate:
    player_id: str
    name: str
    position: str
    rookie: bool
    draft_round: int


@dataclass(frozen=True)
class Projection:
    points: Mapping[str, float]
    """Season points by scoring (``ppr``, ``half``, ``std``)."""
    games: float


class Projector(Protocol):
    name: str

    def project(self, asof: AsOfData, candidates: Sequence[Candidate]) -> dict[str, Projection]: ...


def team_games(asof: AsOfData, season: int) -> int:
    """Regular-season games a team played that season (17 from 2021, 16 before)."""
    return SEASON_GAMES if season >= 2021 else SEASON_GAMES - 1


def population(asof: AsOfData, quotas: Mapping[str, int] = DEFAULT_QUOTAS) -> list[Candidate]:
    lines = season_lines(asof.history)
    season = asof.season
    scored: dict[str, list[tuple[float, str]]] = defaultdict(list)
    names: dict[str, str] = {}
    for (pid, year), line in lines.items():
        if year not in (season - 1, season - 2) or line.position not in quotas:
            continue
        weight = 0.6 if year == season - 1 else 0.4
        scored[pid].append((weight * line.ppr, line.position))
        names[pid] = asof.ids[pid].name if pid in asof.ids else pid
    totals: dict[str, tuple[float, str]] = {
        pid: (sum(v for v, _ in vals), vals[-1][1]) for pid, vals in scored.items()
    }
    rookies = {
        p.player_id: p
        for p in asof.draft
        if p.season == season and p.round <= ROOKIE_ROUNDS and p.position in quotas and p.player_id
    }
    out: list[Candidate] = []
    for position, quota in quotas.items():
        ranked = sorted(
            (
                (value, pid)
                for pid, (value, pos) in totals.items()
                if pos == position and pid not in rookies
            ),
            key=lambda t: (-t[0], t[1]),
        )
        out += [Candidate(pid, names[pid], position, False, 0) for _, pid in ranked[:quota]]
    out += [Candidate(pid, p.name, p.position, True, p.round) for pid, p in sorted(rookies.items())]
    return out


# --------------------------------------------------------------- shared pieces


def _lines_by_player(asof: AsOfData) -> dict[str, dict[int, SeasonLine]]:
    out: dict[str, dict[int, SeasonLine]] = defaultdict(dict)
    for (pid, year), line in season_lines(asof.history).items():
        out[pid][year] = line
    return out


def games_share(asof: AsOfData, position: str, quotas: Mapping[str, int] = DEFAULT_QUOTAS) -> float:
    """The share of team games played by a position's top scorers over the last three
    seasons: the as-of expectation of how much of a season a fantasy-relevant player
    plays."""
    shares: list[float] = []
    lines = season_lines(asof.history)  # once, not per year
    for year in range(asof.season - 3, asof.season):
        year_lines = [
            line for (pid, y), line in lines.items() if y == year and line.position == position
        ]
        top = sorted(year_lines, key=lambda line: -line.ppr)[: quotas.get(position, 24)]
        if top:
            shares.append(fmean(line.games / team_games(asof, year) for line in top))
    return fmean(shares) if shares else 0.75


def _age(asof: AsOfData, pid: str) -> float | None:
    info = asof.ids.get(pid)
    if info is None or not info.birth_date:
        return None
    try:
        born = date.fromisoformat(info.birth_date)
    except ValueError:
        return None
    return (date(asof.season, 9, 1) - born).days / 365.25


def _points(line: SeasonLine, scoring: str) -> float:
    return line.points(scoring)


class _Rookies:
    """Mean first-year points and games by position and draft round, from earlier
    classes inside the history (as-of data only; a drafted player of such a class with no
    stat line counts as 0)."""

    def __init__(self, asof: AsOfData) -> None:
        by_player = _lines_by_player(asof)
        seasons = asof.seasons()
        first = seasons[0] if seasons else asof.season
        buckets: dict[tuple[str, int], list[tuple[dict[str, float], int]]] = defaultdict(list)
        for pick in asof.draft:
            # classes from before the history have no first-year line to look up; counting
            # them as zero points would drag every rookie mean toward zero
            if pick.season >= asof.season or pick.season < first:
                continue
            if pick.round > ROOKIE_ROUNDS or not pick.player_id:
                continue
            line = by_player.get(pick.player_id, {}).get(pick.season)
            points = (
                {s: _points(line, s) for s in SCORINGS} if line else dict.fromkeys(SCORINGS, 0.0)
            )
            buckets[(pick.position, pick.round)].append((points, line.games if line else 0))
        self.mean: dict[tuple[str, int], Projection] = {
            key: Projection(
                {s: fmean(p[s] for p, _ in rows) for s in SCORINGS}, fmean(g for _, g in rows)
            )
            for key, rows in buckets.items()
        }

    def project(self, c: Candidate) -> Projection | None:
        return self.mean.get((c.position, c.draft_round))


def _ppg(
    lines: Mapping[int, SeasonLine],
    years: Sequence[int],
    weights: Sequence[float],
    scoring: str,
    min_games: int,
) -> float | None:
    num = den = 0.0
    for year, weight in zip(years, weights, strict=True):
        line = lines.get(year)
        if line is None or line.games < min_games:
            continue
        num += weight * _points(line, scoring)
        den += weight * line.games
    return num / den if den else None


def _fallback(asof: AsOfData, c: Candidate, rookies: _Rookies) -> Projection:
    """A veteran with no usable history, or a rookie of a class with no data: the
    round-3 rookie mean for the position, else zero."""
    for rnd in (c.draft_round or ROOKIE_ROUNDS, ROOKIE_ROUNDS):
        found = rookies.mean.get((c.position, rnd))
        if found is not None:
            return found
    return Projection(dict.fromkeys(SCORINGS, 0.0), 0.0)


class _PerGameBaseline:
    """Points per game from past seasons times the as-of expected games."""

    name = "per_game"
    years_back: tuple[int, ...] = (1,)
    weights: tuple[float, ...] = (1.0,)
    min_games = 4

    def _prepare(self, asof: AsOfData) -> object:
        """Anything fitted from the as-of data, returned (never kept on ``self``)."""
        return None

    def _rate_adjust(self, asof: AsOfData, pid: str, position: str, state: object) -> float:
        return 1.0

    def project(self, asof: AsOfData, candidates: Sequence[Candidate]) -> dict[str, Projection]:
        lines = _lines_by_player(asof)
        rookies = _Rookies(asof)
        state = self._prepare(asof)
        shares = {pos: games_share(asof, pos) for pos in POSITIONS}
        out: dict[str, Projection] = {}
        for c in candidates:
            if c.rookie:
                out[c.player_id] = rookies.project(c) or _fallback(asof, c, rookies)
                continue
            years = [asof.season - k for k in self.years_back]
            rates = {
                s: _ppg(lines.get(c.player_id, {}), years, self.weights, s, self.min_games)
                for s in SCORINGS
            }
            if any(r is None for r in rates.values()):
                out[c.player_id] = _fallback(asof, c, rookies)
                continue
            games = shares.get(c.position, 0.75) * team_games(asof, asof.season)
            adjust = self._rate_adjust(asof, c.player_id, c.position, state)
            out[c.player_id] = Projection(
                {s: float(r) * adjust * games for s, r in rates.items() if r is not None},
                games,
            )
        return out


class LastYear(_PerGameBaseline):
    """Last season's points per game times the usual share of games."""

    name = "last_year"


SHRINK_YEARS = 3


class Shrunk(LastYear):
    """``last_year`` times the factor that, over the seasons before the one projected,
    turned last-year projections of the then-veterans into their real points (one
    factor per position, pooled over up to three earlier seasons, each season's
    population picked from history cut before it). The population is picked on last
    year's points, so the unshrunk projection over-shoots by about 30%; this baseline
    already collects that, so a model cannot pass by regressing to the mean alone."""

    name = "shrunk"

    def _prepare(self, asof: AsOfData) -> object:
        return self.factors(asof)

    def factors(self, asof: AsOfData) -> dict[str, float]:
        """Position -> actual / projected points, fitted on seasons before ``asof.season``."""
        lines = season_lines(asof.history)
        seasons = asof.seasons()
        actual: dict[str, float] = defaultdict(float)
        projected: dict[str, float] = defaultdict(float)
        for year in range(asof.season - SHRINK_YEARS, asof.season):
            if not seasons or year - 1 < seasons[0]:
                continue  # no history to project that season from
            past = dataclasses.replace(
                asof,
                season=year,
                history=tuple(w for w in asof.history if w.season < year),
                draft=tuple(p for p in asof.draft if p.season <= year),
            )
            veterans = [c for c in population(past) if not c.rookie]
            position_of = {v.player_id: v.position for v in veterans}
            for c, proj in LastYear().project(past, veterans).items():
                line = lines.get((c, year))
                position = position_of[c]
                projected[position] += proj.points["ppr"]
                actual[position] += line.ppr if line else 0.0
        return {pos: actual[pos] / projected[pos] for pos in projected if projected[pos] > 0}

    def _rate_adjust(self, asof: AsOfData, pid: str, position: str, state: object) -> float:
        return cast("dict[str, float]", state).get(position, 1.0)


class ThreeYear(_PerGameBaseline):
    """Points per game over three seasons, weighted 3-2-1 toward the latest."""

    name = "three_year"
    years_back = (1, 2, 3)
    weights = (3.0, 2.0, 1.0)


class AgeCurve(ThreeYear):
    """Three-year rate times an age factor fitted on earlier seasons: pooled points per
    game at age ``a`` over points per game the same players scored a year earlier."""

    name = "age_curve"

    def _prepare(self, asof: AsOfData) -> object:
        return self._fit(asof)

    def _fit(self, asof: AsOfData) -> dict[tuple[str, int], float]:
        by_player = _lines_by_player(asof)
        num: dict[tuple[str, int], float] = defaultdict(float)
        den: dict[tuple[str, int], float] = defaultdict(float)
        for pid, years in by_player.items():
            for year, line in years.items():
                before = years.get(year - 1)
                if before is None or line.games < 6 or before.games < 6:
                    continue
                age = _age_in(asof, pid, year)
                if age is None:
                    continue
                key = (line.position, _bucket(age))
                num[key] += line.ppr / line.games
                den[key] += before.ppr / before.games
        return {k: num[k] / den[k] for k in num if den[k] > 0 and k[0] in POSITIONS}

    def _rate_adjust(self, asof: AsOfData, pid: str, position: str, state: object) -> float:
        factors = cast("dict[tuple[str, int], float]", state)
        age = _age(asof, pid)
        if age is None:
            return 1.0
        return factors.get((position, _bucket(age)), 1.0)


def _age_in(asof: AsOfData, pid: str, year: int) -> float | None:
    info = asof.ids.get(pid)
    if info is None or not info.birth_date:
        return None
    try:
        born = date.fromisoformat(info.birth_date)
    except ValueError:
        return None
    return (date(year, 9, 1) - born).days / 365.25


def _bucket(age: float) -> int:
    return int(min(max(age, 22.0), 32.0))


def baselines() -> dict[str, Projector]:
    return {b.name: b for b in (LastYear(), Shrunk(), ThreeYear(), AgeCurve())}
