"""``ontheclock news score-2027 combined``: the one combined draft number of 2027 (#871).

The number, its inputs, its measure and its pass rule are fixed in amendment 5 of
``docs/PRESEASON_TEST_2027.md``; where this file and the amendment differ, the amendment
wins. Nothing here is fitted or chosen: every coefficient is read from the packaged
``combined2027.json``, and the run stops if that file is not the one whose SHA-256 the
amendment names. This file was written and tested on made-up values only. Its SHA-256 goes
into the amendment by 30 June 2027, and each report starts with it and the hash of every
input.

``--check`` runs everything that needs no results and never opens a results file.

The number, in one paragraph. A player's *experts' value* is the frozen curve of his expert
rank at his position (and last season's catches a game), moved to the season's average. The
*change* is the gap between the experts and paid drafters (6.366 points a season for each step
of its spread) minus a share of his points above a free agent when his status is Questionable or
reserve. The measure is the *agreement*: the mean of (result - experts' value) x change.
"""

from __future__ import annotations

import csv
import json
import math
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from ontheclock.inseason.store import CaptureStore
from ontheclock.news import ranks, score2027
from ontheclock.news.ranks import MAX_AGE, parquet_rows
from ontheclock.news.score2027 import (
    DRAWS,
    GAMES,
    MIN_GAMES,
    POSITIONS,
    ScoreError,
    load_week,
    sha256_of,
)

SCRIPT_VERSION = "combined2027_v1"
COEFFICIENTS = Path(__file__).with_name("combined2027.json")
COEFFICIENTS_SHA256 = "341cdd0beff9dd71255f89c167f580c91ffb953b77179277c77db520dd6c5473"
"""The hash amendment 5 names. A different file is refused, whatever it holds."""

TOP: Mapping[str, int] = {"QB": 24, "RB": 60, "WR": 75, "TE": 24}
PAGES: Mapping[str, str] = {
    "QB": "qb-cheat",
    "RB": "ppr-rb-cheat",
    "WR": "ppr-wr-cheat",
    "TE": "ppr-te-cheat",
}
ECR_TYPE = "rp"
MISSING_PLUS = 5
"""A player missing from one list gets that list's last rank plus this."""
WEEKS = tuple(range(1, 18))
SHORT_SEASON = 16
"""Games a player can play in weeks 1 to 17 (one bye)."""
BLOCK = 6
"""Dealt versions: changes are dealt inside blocks of this many players of one position."""
SEEDS = (4265, 4266)
"""Resampling of teams, then dealing."""
LEVEL = 0.5
"""The combined number's error rate in percent (a 99% range; better than 99.5% of deals)."""
LEVEL_MAIN_SHOWN = 2.5
"""If the preseason test's main version was shown, its share passes on."""
CHUNK = 1000
FIRST_SEASON = 2027
CUTOFF_MONTH_DAY = (8, 27)
"""The plan's late-August cutoff of 2027 (and, unless told otherwise, of later seasons)."""
STATUS_MAX_AGE = timedelta(days=3)
"""The status copy may be at most this much older than the cutoff (the copies are daily)."""
SEASONS = (2027, 2028)
"""The plan's two seasons, pooled, one look in January 2029; no third."""
MAX_PRICE_ADP = 190.0
"""A priced player above this who can't be matched is not worth naming in the report."""

Floats = npt.NDArray[np.float64]
Ints = npt.NDArray[np.int64]

_ROSTER_RESERVE = frozenset(
    {"Injured Reserve", "Physically Unable to Perform", "Non Football Injury"}
)
_HEALTHY_STATUS = frozenset({"Did Not Report", "Voluntary Opt Out", "Commissioner Exempt List"})
_HEALTHY_INJURY = frozenset({"NA", "DNR"})
_RESERVE_INJURY = frozenset({"PUP", "NFI", "IR"})
_ALIASES = {
    "mitchelltrubisky": "mitchtrubisky",
    "gabrieldavis": "gabedavis",
    "joshuapalmer": "joshpalmer",
    "marquisebrown": "hollywoodbrown",
    "kennygainwell": "kennethgainwell",
    "robbyanderson": "robbieanderson",
    "chosenanderson": "robbieanderson",
    "robbiechosen": "robbieanderson",
    "jeffwilson": "jefferywilson",
    "chigoziemokonkwo": "chigokonkwo",
    "demariodouglas": "popdouglas",
    "kenwalker": "kennethwalker",
    "joshuadobbs": "joshdobbs",
    "scottmiller": "scottymiller",
    "williamfuller": "willfuller",
}
"""Name spellings the study matched by hand; they are copied, not extended."""


# ----------------------------------------------------------------------- coefficients


@dataclass(frozen=True)
class Coefficients:
    gap_points: float
    questionable: float
    reserve: float
    free_agent: Mapping[str, float]
    explained_by: Floats
    curve: Floats
    catches_none: Mapping[str, float]
    sha256: str


def load_coefficients(path: Path = COEFFICIENTS) -> Coefficients:
    """The frozen numbers; refused unless the file is the one the amendment names."""
    digest = sha256_of(path)
    if digest != COEFFICIENTS_SHA256:
        raise ScoreError(
            f"{path.name} has SHA-256 {digest}, not the {COEFFICIENTS_SHA256} of amendment 5"
        )
    raw = json.loads(path.read_bytes())
    if not (len(raw["columns"]) == len(raw["gap_explained_by"]) == len(raw["experts_curve"]) == 15):
        raise ScoreError("the coefficients file has the wrong shape")
    return Coefficients(
        float(raw["gap_points_per_spread"]),
        float(raw["questionable_share"]),
        float(raw["reserve_share"]),
        {p: float(v) for p, v in raw["free_agent_points_a_game"].items()},
        np.array(raw["gap_explained_by"], dtype=float),
        np.array(raw["experts_curve"], dtype=float),
        {p: float(v) for p, v in raw["catches_when_none_last_season"].items()},
        digest,
    )


def design(position: Sequence[str], erank: Floats, catches: Floats) -> Floats:
    """The 15 columns of the study: for each position a constant, ln(rank + 3) and its square,
    and for backs, receivers and tight ends last season's catches a game."""
    pos = np.asarray(position)
    ln = np.log(erank + 3.0)
    columns = []
    for p in POSITIONS:
        mask = (pos == p).astype(float)
        columns += [mask, mask * ln, mask * ln * ln]
        if p != "QB":
            columns.append(mask * catches)
    return np.column_stack(columns)


# ----------------------------------------------------------------------- status


def status_group(roster_status: object, injury_status: object) -> int:
    """0 healthy, 1 Questionable, 2 reserve, from Sleeper's ``status`` and ``injury_status``."""
    status = roster_status if isinstance(roster_status, str) else ""
    injury = injury_status if isinstance(injury_status, str) else ""
    if injury in _HEALTHY_INJURY or status in _HEALTHY_STATUS:
        return 0
    if injury in _RESERVE_INJURY or (injury in ("", "Probable") and status in _ROSTER_RESERVE):
        return 2
    return 1 if injury == "Questionable" else 0


# ----------------------------------------------------------------------- inputs


def _normal(name: object) -> str:
    text = re.sub(r"[^a-z ]", "", str(name).lower().replace("-", " ")).strip()
    text = re.sub(r" (jr|sr|ii|iii|iv|v)$", "", text).replace(" ", "")
    return _ALIASES.get(text, text)


@dataclass(frozen=True)
class IdTable:
    """``db_playerids.csv``: ids at other sites to Sleeper's, and names to Sleeper's."""

    fantasypros: Mapping[str, str]
    gsis: Mapping[str, str]
    names: Mapping[tuple[str, str], tuple[str, ...]]
    by_name: Mapping[str, tuple[str, ...]]

    def match(
        self,
        name: str,
        position: str,
        have: Mapping[str, Any],
        prefer: Collection[str] = (),
    ) -> tuple[str | None, int]:
        """A Sleeper id in ``have`` for this name and position (else any position), and how
        many different players fit. With more than one: one on ``prefer`` (the position's
        expert list), else one with a team, else the first."""
        key = _normal(name)
        found = [s for s in self.names.get((key, position), ()) if s in have]
        found = found or [s for s in self.by_name.get(key, ()) if s in have]
        found = list(dict.fromkeys(found))
        if not found:
            return None, 0
        best = next((s for s in found if s in prefer), None)
        best = best or next((s for s in found if have[s].get("team")), None)
        return best or found[0], len(found)


def _clean(value: str | None) -> str | None:
    text = (value or "").strip()
    return None if text in ("", "NA", "NaN", "nan", "None") else text


def read_ids(path: Path) -> IdTable:
    fantasypros: dict[str, str] = {}
    gsis: dict[str, str] = {}
    names: dict[tuple[str, str], list[str]] = {}
    by_name: dict[str, list[str]] = {}
    with path.open(newline="", encoding="utf-8", errors="replace") as handle:
        for count, row in enumerate(csv.DictReader(handle)):
            if count > 500_000:
                raise ScoreError(f"{path.name} has too many rows")
            sleeper = _clean(row.get("sleeper_id"))
            if sleeper is None:
                continue
            if (fp := _clean(row.get("fantasypros_id"))) is not None:
                fantasypros.setdefault(fp, sleeper)
            if (gs := _clean(row.get("gsis_id"))) is not None:
                gsis.setdefault(gs, sleeper)
            name, position = _clean(row.get("name")), _clean(row.get("position"))
            if name is not None:
                key = _normal(name)
                by_name.setdefault(key, []).append(sleeper)
                if position is not None:
                    names.setdefault((key, position), []).append(sleeper)
    if not fantasypros:
        raise ScoreError(f"{path.name} maps no ids")
    return IdTable(
        fantasypros,
        gsis,
        {k: tuple(v) for k, v in names.items()},
        {k: tuple(v) for k, v in by_name.items()},
    )


@dataclass(frozen=True)
class Ranking:
    scraped: date
    order: Mapping[str, tuple[str, ...]]
    """Per position, Sleeper ids from the best expert rank down."""
    unmatched: tuple[tuple[str, str], ...]
    ambiguous: tuple[str, ...] = ()
    """Names that fit more than one player in the status copy."""


def read_ranking(body: bytes, ids: IdTable, have: Mapping[str, Any], cutoff: datetime) -> Ranking:
    """The newest scrape on or before the cutoff's day, at most 14 days old, that holds all
    four position pages."""
    day = cutoff.astimezone(UTC).date()
    pages = {p: re.compile(r"(?:^|/)" + re.escape(page)) for p, page in PAGES.items()}
    by_day: dict[date, dict[str, list[tuple[float, str, str]]]] = {}
    for row in parquet_rows(body, ECR_TYPE):
        page = str(row.get("fp_page") or "")
        position = next((p for p, rx in pages.items() if rx.search(page)), None)
        if position is None:
            continue
        try:
            scraped = date.fromisoformat(str(row.get("scrape_date"))[:10])
            ecr = float(row["ecr"])
        except (ValueError, TypeError, KeyError):
            continue
        if not math.isfinite(ecr) or ecr <= 0 or scraped > day:
            continue
        by_day.setdefault(scraped, {}).setdefault(position, []).append(
            (ecr, str(row.get("id")), str(row.get("player") or ""))
        )
    whole = [d for d, held in by_day.items() if set(held) == set(PAGES)]
    if not whole:
        raise ScoreError(f"no scrape on or before {day} holds all four position pages")
    scraped = max(whole)
    if day - scraped > MAX_AGE:
        raise ScoreError(f"the newest whole scrape, {scraped}, is more than 14 days before {day}")
    order: dict[str, tuple[str, ...]] = {}
    missed: list[tuple[str, str]] = []
    several: list[str] = []
    for position in PAGES:
        seen: set[str] = set()
        listed: list[str] = []
        taken: set[str] = set()
        for _, player_id, name in sorted(by_day[scraped][position], key=lambda r: (r[0], r[1])):
            if player_id in seen:
                continue
            seen.add(player_id)
            sleeper = ids.fantasypros.get(player_id)
            if sleeper not in have:
                sleeper, fits = ids.match(name, position, have)
                if fits > 1:
                    several.append(name)
            if sleeper is None or sleeper in taken:
                missed.append((position, name))
                continue
            taken.add(sleeper)
            listed.append(sleeper)
        order[position] = tuple(listed)
    return Ranking(scraped, order, tuple(missed), tuple(dict.fromkeys(several)))


@dataclass(frozen=True)
class Price:
    name: str
    position: str
    adp: float


def read_prices(path: Path, season: int) -> list[Price]:
    """``season,name,position,adp,share,rooms`` rows of one season; a season without any is
    refused."""
    if not path.is_file():
        raise ScoreError(f"no prices file for {season}: {path}")
    found: list[Price] = []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = {"season", "name", "position", "adp"} - set(reader.fieldnames or ())
        if missing:
            raise ScoreError(f"{path.name} lacks the columns {', '.join(sorted(missing))}")
        for count, row in enumerate(reader):
            if count > 5_000:
                raise ScoreError(f"{path.name} has too many rows")
            if row["season"].strip() != str(season):
                continue
            try:
                adp = float(row["adp"])
            except ValueError:
                raise ScoreError(f"{path.name}: bad adp {row['adp']!r}") from None
            if not math.isfinite(adp) or adp <= 0:
                raise ScoreError(f"{path.name}: bad adp {row['adp']!r}")
            if row["position"] in TOP:
                found.append(Price(row["name"], row["position"], adp))
    if not found:
        raise ScoreError(f"{path.name} has no prices for {season}")
    return found


def read_catches(path: Path, ids: IdTable) -> dict[str, float]:
    """Last regular season's catches divided by the weeks with a stat line, by Sleeper id."""
    if not path.is_file():
        raise ScoreError(f"no stats file for last season: {path}")
    catches: dict[str, float] = {}
    weeks: dict[str, set[str]] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row.get("season_type") != "REG":
                continue
            sleeper = ids.gsis.get(row.get("player_id") or "")
            if sleeper is None:
                continue
            try:
                got = float(row.get("receptions") or 0.0)
            except ValueError:
                continue
            catches[sleeper] = catches.get(sleeper, 0.0) + got
            weeks.setdefault(sleeper, set()).add(row.get("week") or "")
    return {k: catches[k] / len(weeks[k]) for k in catches if weeks[k]}


# ----------------------------------------------------------------------- one season


@dataclass(frozen=True)
class Season:
    """One season's players, before any result."""

    season: int
    ids: tuple[str, ...]
    positions: tuple[str, ...]
    erank: Floats
    urank: Floats
    unpriced: int
    group: Ints
    catches: Floats
    team: Ints
    gap: Floats
    """The gap in points: already divided by its spread, less what rank and catches explain,
    centred, times 6.366."""
    lines: tuple[str, ...] = field(default=(), compare=False)


def build_season(
    season: int,
    ranking: Ranking,
    prices: Sequence[Price],
    have: Mapping[str, Mapping[str, Any]],
    ids: IdTable,
    last_catches: Mapping[str, float],
    coef: Coefficients,
) -> Season:
    """The players of the top lists on either list, with ranks, status, catches and gap."""
    paid: dict[str, float] = {}
    paid_at: dict[str, str] = {}
    lost: list[str] = []
    several = list(ranking.ambiguous)
    for price in prices:
        player, fits = ids.match(price.name, price.position, have, ranking.order[price.position])
        if fits > 1:
            several.append(price.name)
        if player is None:
            if price.adp < MAX_PRICE_ADP:
                lost.append(f"{price.name} ({price.position}, {price.adp:.0f})")
            continue
        if price.adp < paid.get(player, math.inf):
            paid[player] = price.adp
            paid_at[player] = price.position
    rows: list[tuple[str, str, float, float, bool]] = []
    home: dict[str, str] = {}
    for position in POSITIONS:
        for player in ranking.order[position]:
            home.setdefault(player, position)  # a player on two expert lists: the first
    for player, position in paid_at.items():
        home.setdefault(player, position)  # priced only: where he is priced
    for position in POSITIONS:
        listed = ranking.order[position]
        if not listed:
            raise ScoreError(f"the {position} list has nobody with a Sleeper id")
        er = {p: i + 1 for i, p in enumerate(listed)}
        priced = sorted(
            (p for p in paid if paid_at[p] == position or p in er), key=lambda p: (paid[p], p)
        )
        ur = {p: i + 1 for i, p in enumerate(priced)}
        last_e, last_u = len(er), len(ur)
        both = dict.fromkeys([*er, *ur])
        for player in both:
            near = min(er.get(player, math.inf), ur.get(player, math.inf))
            if near > TOP[position] or home[player] != position:
                continue
            rows.append(
                (
                    player,
                    position,
                    float(er.get(player, last_e + MISSING_PLUS)),
                    float(ur.get(player, last_u + MISSING_PLUS)),
                    player not in ur,
                )
            )
    if not rows:
        raise ScoreError(f"no players for {season}")
    player_ids = tuple(r[0] for r in rows)
    positions = tuple(r[1] for r in rows)
    erank = np.array([r[2] for r in rows])
    urank = np.array([r[3] for r in rows])
    catches = np.array(
        [
            last_catches.get(i, coef.catches_none[p])
            for i, p in zip(player_ids, positions, strict=True)
        ]
    )
    group = np.array(
        [status_group(have[i].get("status"), have[i].get("injury_status")) for i in player_ids],
        dtype=np.int64,
    )
    teams = [str(have[i].get("team") or "") or f"alone {i}" for i in player_ids]
    team = np.unique(teams, return_inverse=True)[1].astype(np.int64)
    raw_gap = np.log(erank + 3.0) - np.log(urank + 3.0)
    z = raw_gap / np.std(raw_gap, ddof=1)
    e = z - design(positions, erank, catches) @ coef.explained_by
    gap = coef.gap_points * (e - e.mean())
    counts = {p: positions.count(p) for p in POSITIONS}
    lines = (
        f"{season}: {len(player_ids)} players ("
        + ", ".join(f"{n} {p}" for p, n in counts.items())
        + f"), {int(sum(r[4] for r in rows))} without a price, {int((group == 1).sum())} "
        f"Questionable, {int((group == 2).sum())} reserve, ranks of {ranking.scraped}",
        f"{season}: ranked, no Sleeper id: {len(ranking.unmatched)}; priced before pick "
        f"{MAX_PRICE_ADP:.0f} and not matched: {len(lost)}"
        + (f" ({', '.join(lost[:10])})" if lost else ""),
        f"{season}: names that fit more than one player (the one on the list, else with a "
        f"team, else the first was taken): {len(set(several))}"
        + (f" ({', '.join(sorted(set(several))[:10])})" if several else ""),
    )
    return Season(
        season, player_ids, positions, erank, urank, int(sum(r[4] for r in rows)),
        group, catches, team, gap, lines,
    )  # fmt: skip


# ----------------------------------------------------------------------- results


@dataclass(frozen=True)
class Results:
    value: Floats
    """Weeks 1 to 17 on 17 games: points plus the free agent's for each missed game of 16."""
    per_game: Floats
    """17 x points / games played."""
    games: Floats


def load_results(
    folder: Path,
    season: Season,
    coef: Coefficients,
    say: Callable[[str], None],
) -> Results:
    points = dict.fromkeys(season.ids, 0.0)
    games = dict.fromkeys(season.ids, 0)
    for week in WEEKS:
        result = load_week(folder, season.season, week)
        name = f"{season.season}-w{week:02d}.json"
        say(f"input {name} sha256:{sha256_of(folder / name)}")
        for player in season.ids:
            points[player] += result.points.get(player, 0.0)
            games[player] += player in result.played
    pts = np.array([points[i] for i in season.ids])
    played = np.array([games[i] for i in season.ids], dtype=float)
    free = np.array([coef.free_agent[p] for p in season.positions])
    value = (pts + np.clip(SHORT_SEASON - played, 0, None) * free) * GAMES / SHORT_SEASON
    return Results(value, GAMES * pts / np.clip(played, 1, None), played)


# ----------------------------------------------------------------------- the change


@dataclass(frozen=True)
class Changes:
    expert: Floats
    """The experts' value: the frozen curve, moved to the season's average result."""
    gap: Floats
    status: Floats
    """Minus a share of points above a free agent, for Questionable and reserve players."""

    @property
    def both(self) -> Floats:
        total: Floats = self.gap + self.status
        return total


def changes(season: Season, value: Floats, coef: Coefficients) -> Changes:
    curve = design(season.positions, season.erank, season.catches) @ coef.curve
    expert = curve + float((value - curve).mean())
    above = np.maximum(
        0.0, expert - GAMES * np.array([coef.free_agent[p] for p in season.positions])
    )
    share = np.where(
        season.group == 1, coef.questionable, np.where(season.group == 2, coef.reserve, 0.0)
    )
    return Changes(expert, season.gap, -share * above)


def agreement(value: Floats, change: Floats, expert: Floats) -> float:
    """Mean of (result - experts' value) x change."""
    return float(((value - expert) * change).mean())


# ----------------------------------------------------------------------- the verdict


def dealt_index(season: Season, count: int, rng: np.random.Generator) -> Ints:
    """``count`` rows of player indexes: at each position the players in expert order are cut
    into blocks of six from a random offset, and each player takes the index of a player of
    his block."""
    out = np.empty((count, len(season.ids)), dtype=np.int64)
    positions = np.asarray(season.positions)
    for position in POSITIONS:
        inside = np.flatnonzero(positions == position)
        if not len(inside):
            continue
        names = np.array([season.ids[i] for i in inside])
        order = inside[np.lexsort((names, season.erank[inside]))]
        n = len(order)
        offset = rng.integers(0, BLOCK, count)[:, None]
        key = (np.arange(n)[None] + offset) // BLOCK + rng.random((count, n)) * 0.999
        out[:, order] = order[np.argsort(key, axis=1)]
    return out


@dataclass(frozen=True)
class Verdict:
    agreement: float
    low: float
    high: float
    dealt_limit: float
    level: float
    players: int

    @property
    def range_above_zero(self) -> bool:
        return self.low > 0

    @property
    def beats_dealt(self) -> bool:
        return self.agreement > self.dealt_limit

    @property
    def shown(self) -> bool:
        return self.range_above_zero and self.beats_dealt

    def lines(self) -> list[str]:
        return [
            f"agreement {self.agreement:+.2f} points a player ({self.players} players)",
            f"1. {100 - 2 * self.level:g}% range, teams resampled inside each season "
            f"[{self.low:+.2f}, {self.high:+.2f}]: "
            f"{'above 0' if self.range_above_zero else 'not above 0'}",
            f"2. better than {100 - self.level:g}% of dealt versions needs above "
            f"{self.dealt_limit:+.2f}: {'yes' if self.beats_dealt else 'no'}",
        ]


def judge(
    seasons: Sequence[Season],
    values: Sequence[Floats],
    change: Sequence[Floats],
    expert: Sequence[Floats],
    level: float,
    draws: int = DRAWS,
) -> Verdict:
    """The two conditions, pooled over the seasons given."""
    total = sum(len(s.ids) for s in seasons)
    mean = (
        sum(float(((v - m) * c).sum()) for v, c, m in zip(values, change, expert, strict=True))
        / total
    )
    teams = np.random.default_rng(SEEDS[0])
    dealing = np.random.default_rng(SEEDS[1])
    numerator = np.zeros(draws)
    denominator = np.zeros(draws)
    for s, v, c, m in zip(seasons, values, change, expert, strict=True):
        product = (v - m) * c
        count = int(s.team.max()) + 1
        sums = np.bincount(s.team, product, count)
        sizes = np.bincount(s.team, minlength=count).astype(float)
        picks = teams.multinomial(count, np.full(count, 1 / count), draws)
        numerator += picks @ sums
        denominator += picks @ sizes
    low, high = np.quantile(numerator / denominator, [level / 100, 1 - level / 100])
    dealt = np.zeros(draws)
    for s, v, c, m in zip(seasons, values, change, expert, strict=True):
        e = v - m
        for start in range(0, draws, CHUNK):
            size = min(CHUNK, draws - start)
            index = dealt_index(s, size, dealing)
            dealt[start : start + size] += (c[index] * e[None, :]).sum(axis=1)
    limit = float(np.quantile(dealt / total, 1 - level / 100))
    return Verdict(mean, float(low), float(high), limit, level, total)


def refer(seasons: Sequence[Season], values: Sequence[Floats], parts: Sequence[Changes]) -> None:
    """Guard: the arrays of each season line up."""
    for s, v, p in zip(seasons, values, parts, strict=True):
        if not (len(s.ids) == len(v) == len(p.expert) == len(p.gap) == len(p.status)):
            raise ScoreError(f"{s.season}: results and players do not line up")


# ----------------------------------------------------------------------- the refit check


def _quadratic_design(table: Mapping[str, Any]) -> Floats:
    return design(table["pos"], np.asarray(table["erank"], float), np.asarray(table["rpg"], float))


def read_table(path: Path) -> dict[str, Any]:
    """A table of past seasons as the study built it, one row a player, as a CSV with the
    columns ``y,pos,erank,urank,tag,rpg,v``."""
    rows: list[dict[str, str]] = []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = {"y", "pos", "erank", "urank", "tag", "rpg", "v"} - set(reader.fieldnames or ())
        if missing:
            raise ScoreError(f"{path.name} lacks the columns {', '.join(sorted(missing))}")
        for count, row in enumerate(reader):
            if count > 100_000:
                raise ScoreError(f"{path.name} has too many rows")
            rows.append(row)
    if not rows:
        raise ScoreError(f"{path.name} is empty")
    if any(int(r["y"]) >= FIRST_SEASON - 2 for r in rows):
        raise ScoreError("the study's table holds 2020 to 2024 only; later seasons stay closed")
    return {
        "y": np.array([r["y"] for r in rows]),
        "pos": np.array([r["pos"] for r in rows]),
        "tag": np.array([r["tag"] for r in rows]),
        **{k: np.array([float(r[k]) for r in rows]) for k in ("erank", "urank", "rpg", "v")},
    }


def refit(table: Mapping[str, Any]) -> dict[str, Any]:
    """The study's fit on a table of seasons: columns ``y`` (season), ``pos``, ``erank``,
    ``urank``, ``tag`` (``""``, ``Q`` or ``R``), ``rpg``, ``v`` (the 17-game result). Returns
    the slope of the gap, the two status shares (shrunk by n/(n+5)) and the part of the gap
    that rank and catches explain. Used to give the study back; never to set coefficients."""
    seasons = np.asarray(table["y"])
    x0 = _quadratic_design(table)
    dummies = np.column_stack([(seasons == s).astype(float) for s in sorted(set(seasons))[1:]])
    a = np.column_stack([x0, dummies]) if dummies.size else x0
    v = np.asarray(table["v"], float)
    pos = np.asarray(table["pos"])
    free = np.array([load_coefficients().free_agent[p] for p in pos])
    b = np.linalg.lstsq(a, v, rcond=None)[0]
    above = np.maximum(0.0, a @ b - GAMES * free)
    raw = np.log(np.asarray(table["erank"], float) + 3) - np.log(
        np.asarray(table["urank"], float) + 3
    )
    z = np.empty(len(raw))
    for s in set(seasons):
        z[seasons == s] = raw[seasons == s] / np.std(raw[seasons == s], ddof=1)
    tag = np.asarray(table["tag"])
    q, r = (tag == "Q").astype(float), (tag == "R").astype(float)
    matrix = np.column_stack([a, z, -q * above, -r * above])
    c = np.linalg.lstsq(matrix, v, rcond=None)[0][-3:]
    explained = np.linalg.lstsq(a, z, rcond=None)[0][: x0.shape[1]]
    nq, nr = q.sum(), r.sum()
    return {
        "gap": float(c[0]),
        "questionable": float(c[1] * nq / (nq + 5)),
        "reserve": float(c[2] * nr / (nr + 5)),
        "explained": explained,
        "curve": np.linalg.lstsq(a, v, rcond=None)[0][: x0.shape[1]],
    }


def leave_one_out(table: Mapping[str, Any]) -> dict[str, float]:
    """Each season left out of its own fit: the mean cut in squared error from the gap alone,
    the status alone and both. 28.4, 8.8 and 37.9 on 2020 to 2024."""
    seasons = np.asarray(table["y"])
    free = load_coefficients().free_agent
    cuts: dict[str, list[float]] = {"gap": [], "status": [], "both": []}
    for held in sorted(set(seasons)):
        train = {k: np.asarray(table[k])[seasons != held] for k in table}
        test = {k: np.asarray(table[k])[seasons == held] for k in table}
        fit = refit(train)
        raw = np.log(test["erank"].astype(float) + 3) - np.log(test["urank"].astype(float) + 3)
        z = raw / np.std(raw, ddof=1)
        e = z - _quadratic_design(test) @ fit["explained"]
        gap = fit["gap"] * (e - e.mean())
        value = test["v"].astype(float)
        curve = _quadratic_design(test) @ fit["curve"]
        expert = curve + float((value - curve).mean())
        above = np.maximum(0.0, expert - GAMES * np.array([free[p] for p in test["pos"]]))
        share = np.where(
            test["tag"] == "Q",
            fit["questionable"],
            np.where(test["tag"] == "R", fit["reserve"], 0.0),
        )
        error = value - expert
        for name, change in (
            ("gap", gap),
            ("status", -share * above),
            ("both", gap - share * above),
        ):
            cuts[name].append(float((error**2 - (error - change) ** 2).mean()))
    return {k: float(np.mean(v)) for k, v in cuts.items()}


# ----------------------------------------------------------------------- the run


@dataclass(frozen=True)
class Request:
    seasons: tuple[int, ...]
    ranks: Path
    ids: Path
    captures: Path
    prices: Mapping[int, Path]
    catches: Path
    results: Path
    cutoffs: Mapping[int, datetime] = field(default_factory=dict)
    main_shown: bool = False
    check: bool = False


def cutoff_of(season: int, given: Mapping[int, datetime]) -> datetime:
    if season in given:
        return given[season].astimezone(UTC)
    month, day = CUTOFF_MONTH_DAY
    return datetime(season, month, day, 23, 59, tzinfo=UTC)


def _status_copy(
    store: CaptureStore, cutoff: datetime
) -> tuple[Mapping[str, Mapping[str, Any]], str]:
    capture = store.as_of("players", "nfl", cutoff)
    if capture is None:
        raise ScoreError(f"no player status copy on or before {cutoff.isoformat()}")
    if cutoff - capture.taken_at > STATUS_MAX_AGE:
        raise ScoreError(
            f"the last player status copy, {capture.taken_at.isoformat()}, is more than "
            f"{STATUS_MAX_AGE.days} days before the cutoff {cutoff.isoformat()}"
        )
    raw = store.load(capture)
    if not isinstance(raw, dict):
        raise ScoreError("the player status copy is not a table of players")
    return raw, f"{capture.taken_at.isoformat()} sha256:{capture.sha256}"


def score2027_file() -> Path:
    """``score2027.py`` (``load_week``, ``ScoreError``): this script uses it as is."""
    return Path(score2027.__file__)


def ranks_file() -> Path:
    """``ranks.py`` (``parquet_rows``, ``MAX_AGE``): this script uses it as is."""
    return Path(ranks.__file__)


def _header(say: Callable[[str], None], coef: Coefficients) -> None:
    here = Path(__file__)
    say(f"{SCRIPT_VERSION} sha256:{sha256_of(here)}")
    for borrowed in (score2027_file(), ranks_file()):
        say(f"also frozen: {borrowed.name} sha256:{sha256_of(borrowed)}")
    say(f"coefficients combined2027.json sha256:{coef.sha256}")


def run(request: Request, say: Callable[[str], None], draws: int = DRAWS) -> None:
    coef = load_coefficients()
    _header(say, coef)
    seasons = sorted(set(request.seasons))
    if not seasons or not set(seasons) <= set(SEASONS):
        raise ScoreError("the plan covers the seasons 2027 and 2028 only")
    for path in (request.ranks, request.ids):
        say(f"input {path.name} sha256:{sha256_of(path)}")
    ids = read_ids(request.ids)
    body = request.ranks.read_bytes()
    store = CaptureStore(request.captures)
    built: list[Season] = []
    for year in seasons:
        cutoff = cutoff_of(year, request.cutoffs)
        have, copy = _status_copy(store, cutoff)
        say(f"{year}: cutoff {cutoff.isoformat()}")
        say(f"{year}: status copy {copy}")
        price_path = request.prices.get(year)
        if price_path is None:
            raise ScoreError(f"no prices file for {year}")
        say(f"input {price_path.name} sha256:{sha256_of(price_path)}")
        prices = read_prices(price_path, year)
        catches_path = request.catches / f"stats_player_week_{year - 1}.csv"
        say(f"input {catches_path.name} sha256:{sha256_of(catches_path)}")
        ranking = read_ranking(body, ids, have, cutoff)
        season = build_season(
            year, ranking, prices, have, ids, read_catches(catches_path, ids), coef
        )
        for line in season.lines:
            say(line)
        built.append(season)
    if request.check:
        say("--check: no results file was opened")
        return
    results = [load_results(request.results, s, coef, say) for s in built]
    parts = [changes(s, r.value, coef) for s, r in zip(built, results, strict=True)]
    values = [r.value for r in results]
    refer(built, values, parts)
    level = LEVEL_MAIN_SHOWN if request.main_shown else LEVEL
    say(f"error rate {level:g}%" + (" (the main version was shown)" if request.main_shown else ""))
    verdict = judge(built, values, [p.both for p in parts], [p.expert for p in parts], level, draws)
    say(f"combined number, seasons {', '.join(str(s.season) for s in built)}:")
    for line in verdict.lines():
        say(f"  {line}")
    if [b.season for b in built] == list(SEASONS):
        say(f"verdict: {'SHOWN' if verdict.shown else 'not shown'}")
        say(_reading(verdict, values, parts))
    else:
        say("no verdict from one season: this is reported only")
    _side(say, built, results, parts, level, draws)


def _reading(verdict: Verdict, values: Sequence[Floats], parts: Sequence[Changes]) -> str:
    error = _error_cut(values, [p.both for p in parts], [p.expert for p in parts])
    if not verdict.shown:
        return "Not shown: closed. It never switches advice on."
    if error > 0:
        return "Shown, and the squared error fell: next frozen draft version, at this size."
    return "Shown, but the squared error did not fall: next frozen version, sizes refitted."


def _error_cut(
    values: Sequence[Floats], change: Sequence[Floats], expert: Sequence[Floats]
) -> float:
    cuts = [
        ((v - m) ** 2 - (v - m - c) ** 2).mean()
        for v, c, m in zip(values, change, expert, strict=True)
    ]
    return float(np.mean(cuts))


def _side(
    say: Callable[[str], None],
    seasons: Sequence[Season],
    results: Sequence[Results],
    parts: Sequence[Changes],
    level: float,
    draws: int,
) -> None:
    say("side results, no verdict:")
    values = [r.value for r in results]
    expert = [p.expert for p in parts]
    for name, attribute in (
        ("both", "both"),
        ("gap alone (prices)", "gap"),
        ("status alone", "status"),
    ):
        change = [getattr(p, attribute) for p in parts]
        found = judge(seasons, values, change, expert, level, draws)
        say(f"  {name}: agreement {found.agreement:+.2f} [{found.low:+.2f}, {found.high:+.2f}]")
    say(f"  squared error cut: {_error_cut(values, [p.both for p in parts], expert):+.1f}")
    for position in ("RB", "WR", "TE", "QB"):
        top = sum(
            float((((v - m) * c)[np.asarray(s.positions) == position]).sum())
            for s, v, c, m in zip(seasons, values, [p.both for p in parts], expert, strict=True)
        )
        count = sum(int((np.asarray(s.positions) == position).sum()) for s in seasons)
        if count:
            say(f"  {position}: agreement {top / count:+.2f} ({count} players)")
    inside = [r.games >= MIN_GAMES for r in results]
    if all(i.any() for i in inside):
        total = sum(int(i.sum()) for i in inside)
        parts_sum = 0.0
        for r, p, i in zip(results, parts, inside, strict=True):
            shift = float((r.per_game[i] - p.expert[i]).mean())
            parts_sum += float(((r.per_game[i] - p.expert[i] - shift) * p.both[i]).sum())
        say(f"  points per game x 17, players with {MIN_GAMES}+ games: {parts_sum / total:+.2f}")
    for s, r in zip(seasons, results, strict=True):
        say(f"  {s.season}: players who never played {int((r.games == 0).sum())}")
