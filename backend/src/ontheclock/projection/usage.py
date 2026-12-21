"""The usage layer: a player's share of team volume and his efficiency, per game played.

Team volume (pass attempts, carries; targets follow attempts) comes from the team layer.
A player's per-game opportunities are his predicted share times the team's predicted
volume, and each stat is opportunities times an efficiency rate (yards per carry,
touchdowns per target, ...) shrunk toward the position mean. Everything is fitted on
seasons before the projected one and compared per game played with the player's own
last-season rate and the position mean. Games played are a separate layer (#418): these
numbers are stats per game, conditional on playing.

Variants exist only for the ablation table (docs/PROJECTIONS.md): which piece helps.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from ontheclock.nflverse.cache import Cache
from ontheclock.projection.asof import AsOfData, PlayerWeek, SeasonStore, TeamMode, build_asof
from ontheclock.projection.baselines import POSITIONS
from ontheclock.projection.harness import MIN_SEASONS_WON, shuffled_history
from ontheclock.projection.stats import Estimate, cluster_mean_ci
from ontheclock.projection.team import TeamModel

MIN_GAMES = 4
"""Games a season must have to count as an observation (shares and rates of a player
who barely played are noise)."""
CANDIDATE_GAMES = 8
"""Games last season for a player to be scored this season."""
OPP = {"attempts": "attempts", "carries": "carries", "targets": "targets"}
"""Opportunity name -> player stat column."""
RATES: tuple[tuple[str, str, str], ...] = (
    ("completions", "completions", "attempts"),
    ("passing_yards", "passing_yards", "attempts"),
    ("passing_tds", "passing_tds", "attempts"),
    ("interceptions", "passing_interceptions", "attempts"),
    ("rushing_yards", "rushing_yards", "carries"),
    ("rushing_tds", "rushing_tds", "carries"),
    ("receptions", "receptions", "targets"),
    ("receiving_yards", "receiving_yards", "targets"),
    ("receiving_tds", "receiving_tds", "targets"),
)
"""(stat, numerator column, opportunity column)."""
STATS_BY_POSITION: Mapping[str, tuple[str, ...]] = {
    "QB": (
        "attempts", "completions", "passing_yards", "passing_tds", "interceptions",
        "carries", "rushing_yards", "rushing_tds",
    ),
    "RB": (
        "carries", "rushing_yards", "rushing_tds",
        "targets", "receptions", "receiving_yards", "receiving_tds",
    ),
    "WR": ("targets", "receptions", "receiving_yards", "receiving_tds"),
    "TE": ("targets", "receptions", "receiving_yards", "receiving_tds"),
}  # fmt: skip
SHRINK_GRID = (0.0, 10.0, 25.0, 50.0, 100.0, 200.0, 400.0, 800.0, 1600.0)
SHARE_RIDGE = 0.05


@dataclass(frozen=True)
class PlayerSeason:
    player_id: str
    position: str
    season: int
    team: str
    games: int
    totals: Mapping[str, float]

    def per_game(self, column: str) -> float:
        return self.totals.get(column, 0.0) / self.games if self.games else 0.0


def player_seasons(weeks: Sequence[PlayerWeek]) -> dict[tuple[str, int], PlayerSeason]:
    """One line per (player, season): games, totals, the position of his last row and the
    team he spent most weeks with."""
    totals: dict[tuple[str, int], defaultdict[str, float]] = {}
    games: defaultdict[tuple[str, int], int] = defaultdict(int)
    teams: defaultdict[tuple[str, int], defaultdict[str, int]] = defaultdict(
        lambda: defaultdict(int)
    )
    last: dict[tuple[str, int], PlayerWeek] = {}
    for w in weeks:
        key = (w.player_id, w.season)
        games[key] += 1
        bucket = totals.setdefault(key, defaultdict(float))
        for column, value in w.stats.items():
            bucket[column] += value
        if w.team:
            teams[key][w.team] += 1
        if key not in last or w.week > last[key].week:
            last[key] = w
    out: dict[tuple[str, int], PlayerSeason] = {}
    for key, w in last.items():
        held = teams[key]
        team = max(sorted(held), key=lambda t: held[t]) if held else ""
        out[key] = PlayerSeason(key[0], w.position, key[1], team, games[key], dict(totals[key]))
    return out


def team_per_game(weeks: Sequence[PlayerWeek]) -> dict[tuple[str, int], dict[str, float]]:
    """Team volume per game: attempts, carries, targets (a bye week has no rows)."""
    sums: defaultdict[tuple[str, int], defaultdict[str, float]] = defaultdict(
        lambda: defaultdict(float)
    )
    played: defaultdict[tuple[str, int], set[int]] = defaultdict(set)
    for w in weeks:
        if not w.team:
            continue
        key = (w.team, w.season)
        played[key].add(w.week)
        for column in OPP.values():
            sums[key][column] += w.stats.get(column, 0.0)
    return {key: {c: v / len(played[key]) for c, v in total.items()} for key, total in sums.items()}


def _age(asof: AsOfData, pid: str, season: int) -> float | None:
    info = asof.ids.get(pid)
    if info is None or not info.birth_date:
        return None
    try:
        born = date.fromisoformat(info.birth_date)
    except ValueError:
        return None
    return (date(season, 9, 1) - born).days / 365.25


@dataclass(frozen=True)
class Variant:
    """Which pieces of the model are on (the ablation switches)."""

    name: str
    team_layer: bool = True
    share_ridge: bool = True
    shrink: bool = True
    age: bool = False


VARIANTS: tuple[Variant, ...] = (
    Variant("full", age=False),
    Variant("full_age", age=True),
    Variant("no_team_layer", team_layer=False),
    Variant("no_share_ridge", share_ridge=False),
    Variant("no_shrinkage", shrink=False),
)


class UsageModel:
    """Per-game stat predictions for players of one as-of dataset."""

    def __init__(self, variant: Variant) -> None:
        self.variant = variant

    def predict(self, asof: AsOfData, pids: Sequence[str]) -> dict[str, dict[str, float]]:
        """Player -> stat -> predicted per game played (players with no usable history
        are left out)."""
        seasons = player_seasons(asof.history)
        volume = team_per_game(asof.history)
        return self._predict(asof, seasons, volume, pids, self._team_forecast(asof))

    # ---- team volume ----

    def _team_forecast(self, asof: AsOfData) -> dict[str, dict[str, float]]:
        if not self.variant.team_layer:
            return {}
        return TeamModel(level=True).predict(asof)

    @staticmethod
    def _team_volume(
        asof: AsOfData,
        volume: Mapping[tuple[str, int], Mapping[str, float]],
        forecast: Mapping[str, Mapping[str, float]],
        team: str,
        season: int,
    ) -> dict[str, float] | None:
        """Predicted team attempts, carries, targets per game for ``season``."""
        last = volume.get((team, season - 1))
        if last is None:
            return None
        got = forecast.get(team)
        if got is None:
            return dict(last)
        ratio = last["targets"] / last["attempts"] if last["attempts"] else 1.0
        return {
            "attempts": got["pass_attempts"],
            "carries": got["carries"],
            "targets": got["pass_attempts"] * ratio,
        }

    # ---- fit and predict ----

    def _predict(
        self,
        asof: AsOfData,
        seasons: Mapping[tuple[str, int], PlayerSeason],
        volume: Mapping[tuple[str, int], Mapping[str, float]],
        pids: Sequence[str],
        forecast: Mapping[str, Mapping[str, float]],
    ) -> dict[str, dict[str, float]]:
        s = asof.season
        shares = _ShareFit(self.variant, asof, seasons, volume).fit(s)
        rates = _RateFit(self.variant, seasons).fit(s)
        out: dict[str, dict[str, float]] = {}
        for pid in pids:
            last = seasons.get((pid, s - 1))
            if last is None or last.games < MIN_GAMES or last.position not in POSITIONS:
                continue
            assigned = asof.teams.get(pid)
            team = assigned.team if assigned else last.team
            vol = self._team_volume(asof, volume, forecast, team, s)
            if vol is None:
                continue
            pred: dict[str, float] = {}
            for opp, column in OPP.items():
                share = shares.predict(asof, seasons, volume, pid, last.position, opp)
                pred[column] = max(0.0, share * vol[column]) if share is not None else 0.0
            for stat, _num, den in RATES:
                r = rates.predict(seasons, pid, last.position, stat, s)
                pred[stat] = pred[den] * r
            out[pid] = pred
        return out


def _opp_share(ps: PlayerSeason, vol: Mapping[str, float], column: str) -> float | None:
    denominator = vol.get(column, 0.0)
    if ps.games < MIN_GAMES or denominator <= 0:
        return None
    return ps.per_game(column) / denominator


class _ShareFit:
    """Share of team volume per game played: a ridge on the last two seasons' shares
    (and age), one per position and opportunity, fitted on earlier transitions."""

    def __init__(
        self,
        variant: Variant,
        asof: AsOfData,
        seasons: Mapping[tuple[str, int], PlayerSeason],
        volume: Mapping[tuple[str, int], Mapping[str, float]],
    ) -> None:
        self.variant = variant
        self.asof = asof
        self.seasons = seasons
        self.volume = volume
        self.coef: dict[tuple[str, str], np.ndarray] = {}

    def _features(
        self,
        seasons: Mapping[tuple[str, int], PlayerSeason],
        volume: Mapping[tuple[str, int], Mapping[str, float]],
        pid: str,
        position: str,
        opp: str,
        season: int,
        asof: AsOfData,
    ) -> list[float] | None:
        column = OPP[opp]
        one = seasons.get((pid, season - 1))
        if one is None:
            return None
        v1 = volume.get((one.team, season - 1))
        s1 = _opp_share(one, v1, column) if v1 else None
        if s1 is None:
            return None
        two = seasons.get((pid, season - 2))
        v2 = volume.get((two.team, season - 2)) if two else None
        s2 = _opp_share(two, v2, column) if two and v2 else None
        s2 = s1 if s2 is None else s2
        row = [1.0, s1, s2]
        if self.variant.age:
            age = _age(asof, pid, season)
            a = (age if age is not None else 26.0) - 26.0
            row += [a, a * a / 10.0]
        return row

    def fit(self, season: int) -> _ShareFit:
        asof = self.asof
        rows: dict[tuple[str, str], list[list[float]]] = defaultdict(list)
        ys: dict[tuple[str, str], list[float]] = defaultdict(list)
        for (pid, year), ps in self.seasons.items():
            if year >= season or ps.position not in POSITIONS:
                continue
            vol = self.volume.get((ps.team, year))
            if vol is None:
                continue
            for opp, column in OPP.items():
                y = _opp_share(ps, vol, column)
                if y is None:
                    continue
                prev = self.seasons.get((pid, year - 1))
                pos = prev.position if prev else ps.position
                feats = self._features(self.seasons, self.volume, pid, pos, opp, year, asof)
                if feats is not None:
                    rows[(pos, opp)].append(feats)
                    ys[(pos, opp)].append(y)
        for key, xs in rows.items():
            width = len(xs[0])
            if len(xs) < width + 5 or not self.variant.share_ridge:
                continue
            design = np.asarray(xs)
            pen = SHARE_RIDGE * len(xs) * np.eye(width) / 100.0
            pen[0, 0] = 0.0
            self.coef[key] = np.linalg.solve(
                design.T @ design + pen, design.T @ np.asarray(ys[key])
            )
        return self

    def predict(
        self,
        asof: AsOfData,
        seasons: Mapping[tuple[str, int], PlayerSeason],
        volume: Mapping[tuple[str, int], Mapping[str, float]],
        pid: str,
        position: str,
        opp: str,
    ) -> float | None:
        x = self._features(seasons, volume, pid, position, opp, asof.season, asof)
        if x is None:
            return None
        coef = self.coef.get((position, opp))
        if coef is None:
            return x[1]  # no fit: last season's share
        return float(np.dot(coef, x))


class _RateFit:
    """Efficiency per opportunity: the player's pooled last-two-season rate shrunk toward
    the position mean, with the shrinkage constant picked on earlier transitions."""

    def __init__(self, variant: Variant, seasons: Mapping[tuple[str, int], PlayerSeason]) -> None:
        self.variant = variant
        self.seasons = seasons
        self.prior: dict[tuple[str, str], float] = {}
        self.k: dict[tuple[str, str], float] = {}
        self._means: dict[tuple[str, int, str, str], float] = {}

    def _pooled(self, pid: str, season: int, num: str, den: str) -> tuple[float, float]:
        n = d = 0.0
        for year in (season - 1, season - 2):
            ps = self.seasons.get((pid, year))
            if ps is not None and ps.games >= MIN_GAMES:
                n += ps.totals.get(num, 0.0)
                d += ps.totals.get(den, 0.0)
        return n, d

    def _position_mean(self, position: str, season: int, num: str, den: str) -> float:
        key = (position, season, num, den)
        if key not in self._means:
            n = d = 0.0
            for (_pid, year), ps in self.seasons.items():
                if (
                    season - 3 <= year < season
                    and ps.position == position
                    and ps.games >= MIN_GAMES
                ):
                    n += ps.totals.get(num, 0.0)
                    d += ps.totals.get(den, 0.0)
            self._means[key] = n / d if d else 0.0
        return self._means[key]

    def fit(self, season: int) -> _RateFit:
        for position in POSITIONS:
            for stat, num, den in RATES:
                self.prior[(position, stat)] = self._position_mean(position, season, num, den)
                if not self.variant.shrink:
                    continue
                self.k[(position, stat)] = self._pick_k(position, season, num, den)
        return self

    def _pick_k(self, position: str, season: int, num: str, den: str) -> float:
        cases: list[tuple[float, float, float, float, float]] = []
        for (pid, year), ps in self.seasons.items():
            if year >= season or year < season - 6 or ps.position != position:
                continue
            target = ps.totals.get(den, 0.0)
            if ps.games < MIN_GAMES or target < 20:
                continue
            n, d = self._pooled(pid, year, num, den)
            if d <= 0:
                continue
            r0 = self._position_mean(position, year, num, den)
            cases.append((n, d, r0, ps.totals.get(num, 0.0) / target, target))
        if len(cases) < 30:
            return 100.0
        best = min(
            SHRINK_GRID,
            key=lambda k: sum(w * ((n + k * r0) / (d + k) - y) ** 2 for n, d, r0, y, w in cases),
        )
        return best

    def predict(
        self,
        seasons: Mapping[tuple[str, int], PlayerSeason],
        pid: str,
        position: str,
        stat: str,
        season: int,
    ) -> float:
        _, num, den = next(r for r in RATES if r[0] == stat)
        n, d = self._pooled(pid, season, num, den)
        r0 = self.prior[(position, stat)]
        if d <= 0:
            return r0
        if not self.variant.shrink:
            return n / d
        k = self.k.get((position, stat), 100.0)
        return (n + k * r0) / (d + k)


# ------------------------------------------------------------------ backtest

BASELINES = ("last_year", "position_mean", "shrunk_last_year")
"""The bars: the player's own last-season rate, the position mean, and the blend of the two
whose weight is fitted per position and stat on earlier seasons (the strongest bar)."""
STRONGEST = "shrunk_last_year"
SUBSETS = ("all", "stayers", "movers")


@dataclass(frozen=True)
class UsageComparison:
    position: str
    stat: str
    model: str
    baseline: str
    diff: Estimate
    """Mean squared error (per game) of the model minus the baseline's; negative = better."""
    seasons_better: int
    seasons: int
    n: int
    mean_actual: float
    subset: str = "all"

    @property
    def wins(self) -> bool:
        """The acceptance rule, the same as the pass rule of the harness: the interval is
        entirely below zero and the model is better in at least 8 of 11 test seasons
        (scaled for fewer). Otherwise the baseline stands."""
        needed = math.ceil(MIN_SEASONS_WON * self.seasons - 1e-9)
        return self.diff.high < 0 and self.seasons_better >= needed


@dataclass(frozen=True)
class UsageResult:
    comparisons: list[UsageComparison]
    seasons: tuple[int, ...]
    placebo: bool

    def choices(self) -> dict[tuple[str, str], str]:
        """Per position and stat, what the layer uses: ``full`` only where it beats the
        strongest baseline under the acceptance rule, else the baseline itself."""
        out: dict[tuple[str, str], str] = {}
        for c in self.comparisons:
            if c.model == "full" and c.baseline == STRONGEST and c.subset == "all":
                out[(c.position, c.stat)] = "full" if c.wins else STRONGEST
        return out


@dataclass(frozen=True)
class _Obs:
    team: str
    error: float
    actual: float
    mover: bool


_Err = dict[tuple[int, str], _Obs]


def _compare(
    position: str,
    stat: str,
    model: str,
    baseline: str,
    a: _Err,
    b: _Err,
    resamples: int,
    subset: str = "all",
) -> UsageComparison | None:
    keys = sorted(
        k for k in a.keys() & b.keys() if subset == "all" or (a[k].mover == (subset == "movers"))
    )
    if not keys:
        return None
    diffs = [a[k].error ** 2 - b[k].error ** 2 for k in keys]
    by_season: dict[int, list[float]] = defaultdict(list)
    for k, d in zip(keys, diffs, strict=True):
        by_season[k[0]].append(d)
    return UsageComparison(
        position,
        stat,
        model,
        baseline,
        cluster_mean_ci(diffs, [(k[0], a[k].team) for k in keys], resamples=resamples),
        sum(1 for v in by_season.values() if sum(v) / len(v) < 0),
        len(by_season),
        len(keys),
        float(np.mean([a[k].actual for k in keys])),
        subset,
    )


def _candidates(
    last: Mapping[tuple[str, int], PlayerSeason],
    cur: Mapping[tuple[str, int], PlayerSeason],
    season: int,
) -> list[tuple[PlayerSeason, PlayerSeason]]:
    """(last season, this season) of every player the layer is scored on: at least
    ``CANDIDATE_GAMES`` last season, at least ``MIN_GAMES`` this season."""
    out: list[tuple[PlayerSeason, PlayerSeason]] = []
    for (pid, year), ps in last.items():
        if year != season - 1 or ps.games < CANDIDATE_GAMES or ps.position not in POSITIONS:
            continue
        now = cur.get((pid, season))
        if now is not None and now.games >= MIN_GAMES:
            out.append((ps, now))
    return out


def blend_weight(
    by_year: Mapping[int, Mapping[tuple[str, int], PlayerSeason]],
    position: str,
    column: str,
    season: int,
    first_season: int,
) -> float:
    """The weight on last season's rate in ``w * last + (1 - w) * position mean``, by
    least squares over the transitions ``Y-1 -> Y`` for ``first_season + 2 <= Y < season``
    (clipped to 0..1; 1 when there is nothing to fit)."""
    num = den = 0.0
    for year in range(first_season + 2, season):
        last, cur = by_year.get(year - 1), by_year.get(year)
        if last is None or cur is None:
            continue
        mean = _position_means(last, year).get((position, column), 0.0)
        for before, now in _candidates(last, cur, year):
            if before.position != position:
                continue
            gap = before.per_game(column) - mean
            num += gap * (now.per_game(column) - mean)
            den += gap * gap
    return min(1.0, max(0.0, num / den)) if den > 0 else 1.0


def _score_season(
    errors: dict[tuple[str, str, str], _Err],
    season: int,
    pids: Sequence[str],
    real_last: Mapping[tuple[str, int], PlayerSeason],
    shown_last: Mapping[tuple[str, int], PlayerSeason],
    predictions: Mapping[str, Mapping[str, Mapping[str, float]]],
    truth: Mapping[tuple[str, int], PlayerSeason],
    asof: AsOfData,
    by_year: Mapping[int, Mapping[tuple[str, int], PlayerSeason]],
    first_season: int,
) -> None:
    """Record one test season's errors of every model and baseline."""
    means = _position_means(shown_last, season)
    weights: dict[tuple[str, str], float] = {}
    for pid in pids:
        actual = truth.get((pid, season))
        last = real_last[(pid, season - 1)]
        if actual is None or actual.games < MIN_GAMES:
            continue
        mover = actual.team != last.team  # changed team since last season, known or not
        for stat in STATS_BY_POSITION[last.position]:
            column = _stat_column(stat)
            truth_value = actual.per_game(column)
            row: dict[str, float | None] = {
                v: p[pid][stat] if pid in p else None for v, p in predictions.items()
            }
            shown_ps = shown_last.get((pid, season - 1))
            last_rate = shown_ps.per_game(column) if shown_ps else None
            mean = means.get((last.position, column))
            row["last_year"] = last_rate
            row["position_mean"] = mean
            if last_rate is not None and mean is not None:
                key = (last.position, column)
                if key not in weights:
                    weights[key] = blend_weight(
                        by_year, last.position, column, season, first_season
                    )
                row[STRONGEST] = weights[key] * last_rate + (1 - weights[key]) * mean
            for name, value in row.items():
                if value is not None:
                    errors[(last.position, stat, name)][(season, pid)] = _Obs(
                        actual.team, value - truth_value, truth_value, mover
                    )


def usage_backtest(
    cache: Cache,
    seasons: Sequence[int],
    *,
    first_season: int,
    resamples: int = 2000,
    placebo: bool = False,
    seed: int = 0,
    variants: Sequence[Variant] = VARIANTS,
    team_mode: TeamMode = TeamMode.PRIOR_TEAM,
    store: SeasonStore | None = None,
) -> UsageResult:
    """Per-game stat error of every variant and baseline, per position and stat.

    ``team_mode`` is how each player's team is assigned: ``prior_team`` (last year's, so
    movers are unknown) or ``week1_roster`` (the week-1 roster, which knows most moves but
    leaks late cuts: an upper bound for what a dated preseason roster could give)."""
    store = store or SeasonStore(cache)
    by_year: dict[int, dict[tuple[str, int], PlayerSeason]] = {}

    def lines_of(year: int) -> dict[tuple[str, int], PlayerSeason]:
        if year not in by_year:
            by_year[year] = player_seasons(store.weeks(year))
        return by_year[year]

    errors: dict[tuple[str, str, str], _Err] = defaultdict(dict)
    for season in sorted(seasons):
        asof = build_asof(
            cache, season, team_mode=team_mode, first_season=first_season, store=store
        )
        for year in range(first_season, season):  # history only: never the test season
            lines_of(year)
        shown = shuffled_history(asof, random.Random(f"{seed}/{season}")) if placebo else asof  # noqa: S311
        real_last = player_seasons(asof.history)
        shown_last = player_seasons(shown.history)
        pids = sorted(
            pid
            for (pid, year), ps in real_last.items()
            if year == season - 1 and ps.games >= CANDIDATE_GAMES and ps.position in POSITIONS
        )
        predictions = {v.name: UsageModel(v).predict(shown, pids) for v in variants}
        # the real season is read only after every prediction is made
        truth = lines_of(season)
        _score_season(
            errors, season, pids, real_last, shown_last, predictions, truth, asof,
            by_year, first_season,
        )  # fmt: skip
    return UsageResult(_assemble(errors, variants, resamples), tuple(sorted(seasons)), placebo)


def _assemble(
    errors: Mapping[tuple[str, str, str], _Err], variants: Sequence[Variant], resamples: int
) -> list[UsageComparison]:
    """Every model-versus-baseline and ablation comparison, per position and stat."""
    empty: _Err = {}
    out: list[UsageComparison] = []
    for position in POSITIONS:
        for stat in STATS_BY_POSITION[position]:
            pairs = [(v.name, b) for v in variants for b in BASELINES]
            pairs += [(v.name, "full") for v in variants if v.name != "full"]
            for model, baseline in pairs:
                for subset in SUBSETS if model == "full" and baseline in BASELINES else ("all",):
                    found = _compare(
                        position,
                        stat,
                        model,
                        baseline,
                        errors.get((position, stat, model), empty),
                        errors.get((position, stat, baseline), empty),
                        resamples,
                        subset,
                    )
                    if found is not None:
                        out.append(found)
    return out


def _stat_column(stat: str) -> str:
    return {"interceptions": "passing_interceptions"}.get(stat, stat)


def _position_means(
    seasons: Mapping[tuple[str, int], PlayerSeason], season: int
) -> dict[tuple[str, str], float]:
    """Position mean per game played of every stat column, last season, players with at
    least ``MIN_GAMES`` games."""
    sums: defaultdict[tuple[str, str], float] = defaultdict(float)
    games: defaultdict[str, int] = defaultdict(int)
    for (_pid, year), ps in seasons.items():
        if year != season - 1 or ps.games < MIN_GAMES:
            continue
        games[ps.position] += ps.games
        for column, value in ps.totals.items():
            sums[(ps.position, column)] += value
    return {key: v / games[key[0]] for key, v in sums.items() if games[key[0]]}
