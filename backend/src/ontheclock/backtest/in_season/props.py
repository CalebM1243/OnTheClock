"""Question 6 (issue #715): does Sleeper's weekly number plus sportsbook player props set
better lineups than Sleeper's number alone, under the same lineup rule, on competitive
managers' rosters?

The price rows are private: they are read from a local folder, and nothing here saves or
prints one. The weights come from a file fitted on 2023-2025 and are not refitted.
"""

from __future__ import annotations

import csv
import json
import math
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import linear_sum_assignment
from scipy.stats import norm, poisson

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.backtest.in_season import ranges as rg
from ontheclock.backtest.in_season.inputs import Paths, sha256
from ontheclock.backtest.scoring import league_scoring, week_points
from ontheclock.backtest.whole_attention import COMPETITIVE, behaviour, is_in
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.nfl import normalize_team
from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.sealed import in_tune_part
from ontheclock.trades.finder_backtest import regular_weeks
from ontheclock.waivers.cli import _payload, _StatsCache
from ontheclock.waivers.replay import EMPTY_SLOT, lineup_seats
from ontheclock.waivers.reports import SeasonReports, Status

BOOKS = ("draftkings", "fanduel", "betmgm", "williamhill_us")
"""The books the weights were fitted on."""
SPREAD: dict[str, Callable[[float], float]] = {
    "player_reception_yds": lambda line: 8 + 0.45 * line,
    "player_rush_yds": lambda line: 8 + 0.38 * line,
    "player_pass_yds": lambda line: 68.0,
    "player_receptions": lambda line: 0.7 + 0.33 * line,
}
PASS_TDS = "player_pass_tds"  # noqa: S105 - a market name
ANY_TD = "player_anytime_td"
MARKETS = (*SPREAD, PASS_TDS, ANY_TD)
STATS = {
    "player_reception_yds": ("rec_yd", 0.1),
    "player_receptions": ("rec", 1.0),
    "player_rush_yds": ("rush_yd", 0.1),
    "player_pass_yds": ("pass_yd", 0.04),
    PASS_TDS: ("pass_td", 4.0),
}
"""Each market's Sleeper stat and what one of it is worth in PPR points."""
PRICED = (Position.QB, Position.RB, Position.WR, Position.TE)
EARLY_S = 1800.0
"""A quote counts only this long before the kickoff being decided."""
EASTERN = ZoneInfo("America/New_York")
SAME_LEVEL = 8
"""The dummy deals corrections among this many players of near the same number."""
TYPICAL = {
    Position.QB: 17.0,
    Position.RB: 11.0,
    Position.WR: 11.0,
    Position.TE: 8.0,
    Position.K: 8.0,
    Position.DEF: 7.0,
}
"""A starter's usual points by position. Only what a player scores above this is
resampled with him: a swap of one starter for another otherwise moves all his points at
random, and the range comes out several times too wide."""
OFF_SCORING = 0.15
"""A league whose points we miss by more than this on average is left out."""
MAX_QUOTE_BYTES = 512 * 1024 * 1024
"""A season of quotes by the row is larger than any other payload."""
SMALL = 0.3
"""A range that ends below this closes the lead."""
ARMS = ("own", "sleeper", "props", "sleeper_m1", "props_m1", "dummy")


@dataclass(frozen=True)
class Frozen:
    """The weights as ``frozen-props.json`` gives them."""

    cut: Mapping[Position, float]
    """Books' cut on one-sided touchdown prices."""
    coef: Mapping[Position, tuple[float, float, float, float]]
    """Level, per ten Sleeper points, gap price minus Sleeper, priced."""

    @classmethod
    def read(cls, path: Path) -> Frozen:
        if not path.is_file():
            raise SystemExit(f"--frozen-props: missing {path}")
        raw = json.loads(path.read_text("utf-8"))
        cut = {Position(p): float(v) for p, v in raw["cut"].items()}
        coef = {Position(p): tuple(float(x) for x in v) for p, v in raw["coef"].items()}
        if set(cut) != set(PRICED) or set(coef) != set(PRICED):
            raise SystemExit(f"{path}: weights for QB, RB, WR and TE are needed")
        if any(len(v) != 4 for v in coef.values()):
            raise SystemExit(f"{path}: four weights a position are needed")
        return cls(cut, coef)  # type: ignore[arg-type]


@dataclass(frozen=True)
class Quote:
    week: int
    event: str
    book: str
    market: str
    player: str
    """gsis id."""
    value: float
    """What the price says to expect; touchdowns: the chance it prices."""
    fair: bool
    """Touchdown chances only: the books' cut is already out (two-sided price)."""
    snapshot: float
    kickoff: float


def _odds(price: float) -> float:
    return 100 / (price + 100) if price > 0 else -price / (-price + 100)


def price(market: str, line: float, over: float, under: float | None) -> tuple[float, bool] | None:
    """What a quote says to expect, and whether the cut is out. ``None``: unusable."""
    p = None
    if under is not None:
        p = _odds(over) / (_odds(over) + _odds(under))
    if market == ANY_TD:
        return (p, True) if p is not None else (_odds(over), False)
    if p is None:
        return None
    if market == PASS_TDS:
        rates = np.linspace(0.1, 4, 400)
        return float(np.interp(p, poisson.sf(math.floor(line), rates), rates)), True
    if not 0.2 < p < 0.8:
        return None
    return line + float(norm.ppf(p)) * SPREAD[market](line), True


def _when(text: str) -> float:
    found = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if found.tzinfo is None:
        raise ValueError(f"no time zone in {text!r}")
    return found.timestamp()


def read_quotes(folder: Path, year: str, weeks: frozenset[int]) -> list[Quote]:
    """The named weeks' quotes of the frozen books and markets, from every ``*.csv``:
    season, week, event_id, bookmaker, market, player_id (gsis), line, over_odds,
    under_odds, commence_time, snapshot_time."""
    files = sorted(folder.glob("*.csv"))
    if not files:
        raise SystemExit(f"--props: no *.csv in {folder}")
    found: list[Quote] = []
    for path in files:
        if path.stat().st_size > MAX_QUOTE_BYTES:
            raise SystemExit(f"{path} is larger than {MAX_QUOTE_BYTES // 2**20} MB")
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                if (
                    row["season"] != year
                    or int(row["week"]) not in weeks
                    or row["bookmaker"] not in BOOKS
                    or row["market"] not in MARKETS
                    or not row["over_odds"]  # nothing to read a chance from
                ):
                    continue
                priced = price(
                    row["market"],
                    float(row["line"] or 0),
                    float(row["over_odds"]),
                    float(row["under_odds"]) if row["under_odds"] else None,
                )
                if priced is None:
                    continue
                found.append(
                    Quote(
                        int(row["week"]),
                        row["event_id"],
                        row["bookmaker"],
                        row["market"],
                        row["player_id"],
                        *priced,
                        _when(row["snapshot_time"]),
                        _when(row["commence_time"]),
                    )
                )
    missing = sorted(weeks - {q.week for q in found})
    if missing:
        raise SystemExit(f"--props: no {year} quotes for weeks {missing}")
    return found


@dataclass(frozen=True)
class Shown:
    """One player's prices as known at one moment."""

    values: Mapping[str, float]
    fair_td: float | None = None


def shown(quotes: Sequence[Quote], at: float) -> dict[str, Shown]:
    """By gsis id, what the prices said :data:`EARLY_S` before ``at``: for each game, book
    and market the last snapshot by then that is older than the game's own kickoff and
    holds that book's market at all, median over books. So a later copy that asked for
    fewer books or markets doesn't hide what an earlier one priced, while a player a book
    left out of its last copy of a market stays unpriced by that book."""
    usable = [q for q in quotes if q.snapshot <= at - EARLY_S and q.snapshot < q.kickoff]
    last: dict[tuple[str, str, str], float] = {}
    for q in usable:
        copy = (q.event, q.book, q.market)
        last[copy] = max(last.get(copy, q.snapshot), q.snapshot)
    by_market: dict[tuple[str, str, bool], list[float]] = defaultdict(list)
    for q in usable:
        if q.snapshot == last[q.event, q.book, q.market]:
            by_market[q.player, q.market, q.market == ANY_TD and q.fair].append(q.value)
    values: dict[str, dict[str, float]] = defaultdict(dict)
    fair: dict[str, float] = {}
    for (player, market, two_sided), found in by_market.items():
        if two_sided:
            fair[player] = float(np.median(found))
        else:
            values[player][market] = float(np.median(found))
    return {p: Shown(values.get(p, {}), fair.get(p)) for p in {*values, *fair}}


def gap(position: Position, price_: Shown, projected: Mapping[str, float], cut: float) -> float:
    """PPR points the prices are above Sleeper's number, part by part; a market that is
    missing keeps Sleeper's own part."""
    total = 0.0
    for market, (stat, points) in STATS.items():
        if market in price_.values:
            total += points * (price_.values[market] - projected.get(stat, 0.0))
    chance = price_.fair_td
    if chance is None and ANY_TD in price_.values:
        chance = cut * price_.values[ANY_TD]
    if chance is not None:
        expected = -math.log(1 - min(0.95, chance))
        own = projected.get("rec_td", 0.0) + projected.get("rush_td", 0.0)
        total += 6 * (expected - own)
    return total


@dataclass(frozen=True)
class Inputs:
    """One season's numbers for question 6."""

    weeks: tuple[int, ...]
    frozen: Frozen
    quotes: Mapping[int, Sequence[Quote]]
    projections: Mapping[int, Sequence[SleeperStatRow]]
    """Sleeper's weekly number, as saved at kickoff."""
    ppr: Mapping[int, Mapping[str, float]]
    kickoffs: Mapping[int, Mapping[str, float]]
    """Week -> NFL team -> kickoff."""
    gsis: Mapping[str, str]
    """gsis id -> Sleeper id."""
    reports: SeasonReports


def parse_weeks(text: str) -> tuple[int, ...]:
    """``"2-15"`` or ``"2-6,9"``."""
    found: set[int] = set()
    for part in text.split(","):
        first, _, last = part.strip().partition("-")
        found.update(range(int(first), int(last or first) + 1))
    if not found or min(found) < 1 or max(found) > 17:
        raise SystemExit(f"--props-weeks {text!r}: weeks 1 to 17")
    return tuple(sorted(found))


def _kickoffs(games: Path, year: str) -> dict[int, dict[str, float]]:
    found: dict[int, dict[str, float]] = defaultdict(dict)
    with games.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row.get("season") != year or row.get("game_type") != "REG":
                continue
            if not row.get("gameday") or not row.get("gametime"):
                continue
            start = datetime.fromisoformat(f"{row['gameday']}T{row['gametime']}")
            at = start.replace(tzinfo=EASTERN).timestamp()
            for code in (row["home_team"], row["away_team"]):
                # the schedule's codes are not all ours (the Rams are "LA" there)
                if team := normalize_team(code):
                    found[int(row["week"])][team] = at
    return dict(found)


def _ids(nflverse: Path, year: str) -> dict[str, str]:
    path = nflverse / "weekly_rosters" / f"roster_weekly_{year}.csv"
    if not path.is_file():
        raise SystemExit(f"missing {path}")
    with path.open(newline="", encoding="utf-8") as handle:
        return {
            r["gsis_id"]: r["sleeper_id"].split(".")[0]
            for r in csv.DictReader(handle)
            if r.get("gsis_id") and r.get("sleeper_id")
        }


def load_inputs(
    paths: Paths,
    year: str,
    reports: SeasonReports,
    *,
    props: Path,
    projections: Path,
    frozen: Path,
    weeks: str,
) -> Inputs:
    named = parse_weeks(weeks)
    weights = Frozen.read(frozen)
    weekly = {}
    for week in range(1, max(named) + 1):
        rows = _payload(projections / f"{year}-w{week:02d}.json")
        if any(r.season != year or r.category != "proj" or r.week != week for r in rows):
            raise SystemExit(f"--weekly-projections: week {week} holds other rows")
        weekly[week] = rows
    quotes: dict[int, list[Quote]] = defaultdict(list)
    for q in read_quotes(props, year, frozenset(named)):
        quotes[q.week].append(q)
    return Inputs(
        named,
        weights,
        dict(quotes),
        weekly,
        {w: week_points(rows, ppr=1.0) for w, rows in weekly.items()},
        _kickoffs(paths.games, year),
        _ids(paths.nflverse, year),
        reports,
    )


def manifest(props: Path, projections: Path, frozen: Path, weeks: str) -> dict[str, object]:
    """Names and content hashes, so a run is only gone on from over the same files."""
    return {
        "props": [(p.name, sha256(p)) for p in sorted(props.glob("*.csv"))],
        "weekly_projections": [(p.name, sha256(p)) for p in sorted(projections.glob("*.json"))],
        "frozen": sha256(frozen),
        "weeks": list(parse_weeks(weeks)),
    }


# ------------------------------------------------------------------- the numbers


class Numbers:
    """Each week's numbers in one league's scoring: Sleeper's alone and with props."""

    def __init__(self, data: Inputs, league: LeagueSeason, stats: _StatsCache) -> None:
        self.data = data
        self.positions = stats(league).positions
        scoring = league_scoring(
            league.scoring.get("rec", 0.0),
            league.scoring.get("bonus_rec_te", 0.0),
            table=league.scoring,
        )
        self.league = {
            w: week_points(rows, ppr=0.0, scoring=scoring) for w, rows in data.projections.items()
        }
        self.projected = {
            w: {r.player_id: r.stats for r in rows} for w, rows in data.projections.items()
        }
        self._memo: dict[tuple[int, float], dict[str, float]] = {}

    def sleeper(self, week: int) -> Mapping[str, float]:
        return self.league.get(week, {})

    def priced(self, week: int, at: float) -> dict[str, float]:
        """The number with props, for players of a game that has a price by ``at``; a
        game without one keeps Sleeper's number."""
        if (week, at) in self._memo:
            return self._memo[week, at]
        data = self.data
        known = {data.gsis[g]: s for g, s in shown(data.quotes.get(week, ()), at).items()
                 if g in data.gsis}  # fmt: skip
        games = {data.reports.team(p, week) for p in known} - {None}
        out = dict(self.sleeper(week))
        for player, base in out.items():
            position = self.positions.get(player)
            ppr = data.ppr[week].get(player, 0.0)
            if position not in PRICED or base <= 0 or ppr <= 0:
                continue
            if data.reports.team(player, week) not in games:
                continue
            seen = known.get(player)
            level, per_ten, per_gap, flag = data.frozen.coef[position]
            price_gap = (
                gap(position, seen, self.projected[week].get(player, {}), data.frozen.cut[position])
                if seen is not None
                else 0.0
            )
            move = level + per_ten * ppr / 10 + per_gap * price_gap + flag * (seen is not None)
            scale = min(2.0, max(0.5, base / ppr)) if ppr >= 1 else 1.0
            out[player] = max(base + move * scale, 0.05)
        self._memo[week, at] = out
        return out

    def dealt(self, week: int, at: float) -> dict[str, float]:
        """The dummy: each correction goes to another player of the same position and
        near the same number."""
        base, priced = self.sleeper(week), self.priced(week, at)
        rng = np.random.default_rng(1000 + week)
        out = dict(base)
        for position in PRICED:
            found = sorted(
                (p for p, v in base.items() if v > 0 and self.positions.get(p) is position),
                key=lambda p: (-base[p], p),
            )
            for start in range(0, len(found), SAME_LEVEL):
                block = found[start : start + SAME_LEVEL]
                for player, other in zip(block, rng.permutation(block), strict=True):
                    out[player] = max(base[player] + priced[other] - base[other], 0.05)
        return out


# ----------------------------------------------------------------------- lineups


def _best(
    eligible: NDArray[np.float64],
    values: NDArray[np.float64],
    force: NDArray[np.bool_],
    gone: NDArray[np.bool_],
) -> list[int]:
    worth = np.where(force, 1e5 + eligible, eligible + values)
    worth = np.where(gone, -1e6, worth)
    rows, cols = linear_sum_assignment(-worth)
    return [int(j) for i, j in zip(rows, cols, strict=True) if worth[i, j] > 0]


def walk(
    seats: Sequence[RosterSlot],
    positions: Sequence[Position | None],
    kickoffs: Sequence[float],
    value: Callable[[float], Sequence[float]],
) -> list[bool]:
    """Who starts when the lineup is set again before every kickoff: a player who has
    started stays, one who has played on the bench can't come in. ``value(at)``: each
    player's number as known before the kickoff at ``at``."""
    eligible = np.array([[0.0 if p in s.eligible else -1e6 for p in positions] for s in seats])
    kick = np.array(kickoffs)
    started = np.zeros(len(positions), bool)
    gone = np.zeros(len(positions), bool)
    for at in sorted({k for k in kickoffs if k > 0}):
        chosen = np.zeros(len(positions), bool)
        chosen[_best(eligible, np.array(value(at)), started, gone)] = True
        now = kick == at
        started |= chosen & now
        gone |= now & ~chosen
    return list(started)


def _out(player: str, week: int, reports: SeasonReports) -> bool:
    """Known before the week's games not to play."""
    if reports.on_bye(player, week, week) or reports.roster(player, week) is Status.RESERVE:
        return True
    listed = reports.report(player, week)
    return listed is not None and listed.status in ("Out", "Doubtful")


@dataclass(frozen=True)
class _Week:
    """One team's players in one week."""

    roster: Sequence[str]
    kick: Sequence[float]
    out: Sequence[bool]
    last: Mapping[str, float]
    """Each player's latest number before this week."""
    own: set[str]
    """Whom the manager really started."""


def _valued(
    number: Callable[[float], Mapping[str, float]], margin: float, week: _Week
) -> Callable[[float], list[float]]:
    def at(time: float) -> list[float]:
        found = number(time)
        values = []
        for i, p in enumerate(week.roster):
            v = found.get(p, 0.0)
            # A kickoff copy zeroes a late scratch nobody knew of yet.
            if v <= 0 and week.kick[i] > time and not week.out[i]:
                v = week.last[p]
            values.append(v + margin if p in week.own and v > 0 else v)
        return values

    return at


def seat_row(
    league: LeagueSeason, seat: int, numbers: Numbers, stats: _StatsCache
) -> dict[str, Any] | None:
    """One competitive manager's points a week by player, for each arm, and the props
    lineup's gain over Sleeper's alone week by week."""
    data = numbers.data
    scored = stats(league)
    seats = lineup_seats(league.roster_positions)
    teams = {(w.week, t.roster_id): t for w in league.weeks for t in w.teams}
    started: dict[str, dict[str, float]] = {arm: defaultdict(float) for arm in ARMS}
    starts_of: dict[str, dict[str, int]] = {arm: defaultdict(int) for arm in ARMS}
    held: dict[str, str] = {}
    weekly: list[tuple[int, float]] = []
    for week in data.weeks:
        team = teams.get((week, seat))
        if week > regular_weeks(league) or team is None:
            continue
        own = {p for p in team.starters if p != EMPTY_SLOT}
        if not own:
            continue
        roster = sorted(set(team.players) | own)
        positions = [numbers.positions.get(p) for p in roster]
        games = data.kickoffs.get(week, {})
        kick = [games.get(data.reports.team(p, week) or "", 0.0) for p in roster]
        out = [_out(p, week, data.reports) for p in roster]
        last = {
            p: next(
                (v for w in range(week - 1, 0, -1) if (v := numbers.sleeper(w).get(p, 0.0)) > 0),
                0.0,
            )
            for p in roster
        }

        def sleeper(_: float, w: int = week) -> Mapping[str, float]:
            return numbers.sleeper(w)

        def priced(time: float, w: int = week) -> Mapping[str, float]:
            return numbers.priced(w, time)

        def dealt(time: float, w: int = week) -> Mapping[str, float]:
            return numbers.dealt(w, time)

        arms = {
            "sleeper": (sleeper, 0.0),
            "props": (priced, 0.0),
            "sleeper_m1": (sleeper, 1.0),
            "props_m1": (priced, 1.0),
            "dummy": (dealt, 0.0),
        }
        week_of = _Week(roster, kick, out, last, own)
        points = scored.week_points(week)
        chosen = {"own": [p in own for p in roster]}
        for arm, (number, margin) in arms.items():
            chosen[arm] = walk(seats, positions, kick, _valued(number, margin, week_of))
        totals = {}
        for arm, picks in chosen.items():
            totals[arm] = 0.0
            for player, starts in zip(roster, picks, strict=True):
                if starts:
                    started[arm][player] += points.get(player, 0.0)
                    starts_of[arm][player] += 1
                    if position := numbers.positions.get(player):
                        held[player] = position.value
                    totals[arm] += points.get(player, 0.0)
        weekly.append((week, totals["props"] - totals["sleeper"]))
    if not weekly:
        return None
    return {
        "seat": seat,
        "weekly": weekly,
        "arms": {
            a: {p: x / len(weekly) for p, x in sorted(found.items())}
            for a, found in started.items()
        },
        "starts": {
            a: {p: x / len(weekly) for p, x in sorted(found.items())}
            for a, found in starts_of.items()
        },
        "positions": dict(sorted(held.items())),
    }


def _misses(league: LeagueSeason, stats: _StatsCache) -> float:
    scored = stats(league)
    found = [
        abs(scored.week_points(w.week).get(p, 0.0) - x)
        for w in league.weeks
        if w.week <= regular_weeks(league)
        for t in w.teams
        for p, x in t.player_points.items()
        if p in scored.positions
    ]
    return sum(found) / len(found) if found else math.inf


def usable(league: LeagueSeason) -> bool:
    return league.kind == "redraft" and not league.best_ball


def league_rows(league: LeagueSeason, data: Inputs, stats: _StatsCache) -> dict[str, Any]:
    scored = stats(league)
    if _misses(league, stats) > OFF_SCORING:
        return {"skipped": "scoring we can't rebuild"}
    seats = [
        r.roster_id
        for r in league.rosters
        if r.owner_hash
        and is_in(
            behaviour(league, r.roster_id, data.reports, scored.positions, regular_weeks(league)),
            COMPETITIVE,
        )
    ]
    if not seats:
        return {"skipped": "no competitive manager"}
    numbers = Numbers(data, league, stats)
    found = [row for s in seats if (row := seat_row(league, s, numbers, stats)) is not None]
    return {"seats": found} if found else {"skipped": "no week played"}


def tune(league_hash: str) -> bool:
    return in_tune_part(_Key(league_hash))


@dataclass(frozen=True)
class _Key:
    draft_hash: str


# ------------------------------------------------------------------------ report


def _difference(rows: Sequence[Mapping[str, Any]], first: str, second: str) -> rg.Estimate:
    """``first - second`` in points a week a seat, over draws of leagues and, separately,
    of players (for what each scores above :data:`TYPICAL`)."""
    leagues: dict[str, int] = {}
    players: dict[str, int] = {}
    cells: dict[tuple[int, int], float] = defaultdict(float)
    seats: list[int] = []
    for row in rows:
        for seat in row.get("seats", ()):
            league = leagues.setdefault(row["league"], len(leagues))
            if league == len(seats):
                seats.append(0)
            seats[league] += 1
            for arm, sign in ((first, 1.0), (second, -1.0)):
                for player, share in seat["starts"][arm].items():
                    position = seat["positions"].get(player)
                    usual = TYPICAL[Position(position)] if position else 0.0
                    column = players.setdefault(player, len(players) + 1)
                    cells[league, 0] += sign * usual * share
                    cells[league, column] += sign * (seat["arms"][arm][player] - usual * share)
    if not leagues:
        return rg.NOTHING
    table = np.zeros((len(leagues), len(players) + 1))
    for cell, value in cells.items():
        table[cell] = value
    counts = np.array(seats, dtype=float)
    rng = np.random.default_rng(rg.SEED)
    by_league = rng.multinomial(len(seats), np.full(len(seats), 1 / len(seats)), rg.DRAWS)
    by_player = rng.exponential(size=(rg.DRAWS, table.shape[1]))
    by_player[:, 0] = 1.0  # the usual points are not any one player's
    draws = ((by_league @ table) * by_player).sum(1) / (by_league @ counts)
    return rg.estimate(float(table.sum() / counts.sum()), draws)


def _weeks_resampled(rows: Sequence[Mapping[str, Any]]) -> rg.Estimate:
    """The same gain with whole weeks resampled in place of leagues and players."""
    by_week: dict[int, list[float]] = defaultdict(list)
    for row in rows:
        for seat in row.get("seats", ()):
            for week, gain in seat["weekly"]:
                by_week[week].append(gain)
    if not by_week:
        return rg.NOTHING
    sums = np.array([sum(v) for _, v in sorted(by_week.items())])
    counts = np.array([len(v) for _, v in sorted(by_week.items())], dtype=float)
    picks = np.random.default_rng(rg.SEED).integers(0, len(sums), (rg.DRAWS, len(sums)))
    draws = sums[picks].sum(1) / counts[picks].sum(1)
    return rg.estimate(float(sums.sum() / counts.sum()), draws)


def text(rows: Sequence[Mapping[str, Any]], data_weeks: Sequence[int], *, sealed: bool) -> str:
    seats = sum(len(row.get("seats", ())) for row in rows)
    if not seats:
        raise SystemExit("no league gave question 6 anything: no verdict")
    result = _difference(rows, "props", "sleeper")
    dummy = _difference(rows, "dummy", "sleeper")
    passed = result.low > 0
    if passed:
        then = "issue #707 may be built"
    elif result.high < SMALL:
        then = f"the lead is closed (the range ends below +{SMALL})"
    else:
        then = "not shown, which does not disprove it; it stays a lead for 2027"
    weeks = ", ".join(str(w) for w in data_weeks)
    chance = (
        "" if sealed else f"; chance to pass on a season like this: {result.chance_above(0):.0%}"
    )
    void = dummy.low > 0
    verdict = f"   VERDICT: {'PASS' if passed else 'NOT SHOWN'}. So {then}."
    if void:
        verdict = (
            "   VERDICT: VOID. The dummy passed, so this question's test is broken and decides"
            " nothing."
        )
    lines = [
        "6. Do player props set better lineups than Sleeper's number alone?",
        f"   points a week, competitive managers' rosters ({seats} seats), weeks {weeks}",
        f"   result: {result.text()}",
        f"   smallest effect seen four times in five: {result.smallest_effect:.2f}{chance}",
        verdict,
        f"   dummy (corrections dealt among like players): {dummy.text()}: "
        + ("PASSES, so this question's test is broken" if void else "fails, as it must"),
        "   beside it, deciding nothing:",
        f"   weeks resampled: {_weeks_resampled(rows).text()}",
        "   props minus the managers' own lineups, their rosters and moves kept: "
        f"{_difference(rows, 'props', 'own').text()}",
        f"   Sleeper alone minus their own: {_difference(rows, 'sleeper', 'own').text()}",
        "   a change only where worth 1+ point, props minus Sleeper: "
        f"{_difference(rows, 'props_m1', 'sleeper_m1').text()}",
    ]
    return "\n".join(lines) + "\n"
