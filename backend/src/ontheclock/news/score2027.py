"""``ontheclock news score-2027``: the two tests of 2027 (#653), written before any result.

Every rule is fixed in ``docs/PRESEASON_TEST_2027.md``, sections "The weekly test", "The
preseason test" and "Decisions for 2028" (what the command had to settle is a dated
amendment there). This file was written and tested on made-up values only. Its SHA-256 goes
into #428 before 7 September 2027, and each report starts with it and the hash of every
input. The same inputs give the same report.

``--check`` runs everything that needs no results and never opens a results file.
"""

from __future__ import annotations

import csv
import hashlib
import itertools
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import numpy.typing as npt

from ontheclock.adapters import consensus
from ontheclock.adapters.sleeper.projections import STAT_ROWS, position_of
from ontheclock.domain.nfl import normalize_team
from ontheclock.inseason.store import CaptureStore
from ontheclock.news.anchor import Authority
from ontheclock.news.events import parse_events
from ontheclock.news.evidence import EvidenceStore
from ontheclock.news.ranks import parquet_rows
from ontheclock.news.seal import SOURCE, Manifest, verify_seals

SCRIPT_VERSION = "score2027_v1"
POSITIONS = ("QB", "RB", "WR", "TE")
RANK_SHARE = 0.25
DRAWS = 10_000
WEEKLY_SEEDS = (4261, 4262)
SEASON_SEEDS = (4263, 4264)
NEIGHBOURS = 6
LEVEL = 2.5
"""The weekly test's error rate, in percent: a 95% range, and better than 97.5% of the dealt
versions."""
PRESEASON_LEVEL = 2.0
"""The preseason test's, after amendment 5 gave the combined number 0.5%: a 96% range, and
better than 98% of the dealt versions."""
RANGE_GAIN = 0.3
"""A weekly gain this size still inside the range means a second look in 2028."""

FIRST_SEASON = 2027
WEEKS = tuple(range(2, 18))
MIN_WEEKS = 12
TOP: Mapping[str, int] = {"QB": 36, "RB": 90, "WR": 110, "TE": 40}
RANK_PAGES: Mapping[str, str] = {
    "QB": "/qb.php",
    "RB": "/ppr-rb.php",
    "WR": "/ppr-wr.php",
    "TE": "/ppr-te.php",
}

SEASON_WEEKS = tuple(range(1, 19))
MAX_ADP = 200.0
BANDS = (60.0, 120.0)
MIN_GAMES = 4
GAMES = 17
MIN_PLAYED = 200
"""A real week has several times this many players with a game: fewer is a cut-off file."""
MAIN_ORDER = ("sleeper-news-ranks", "sleeper-ranks", "sleeper-news")
"""The main version is the first of these in the late-August seal: the plan's fallbacks."""

EASTERN = ZoneInfo("America/New_York")


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


PLAN: Mapping[datetime, datetime] = {
    _utc("2027-07-16T23:59:00+00:00"): _utc("2027-07-23T00:00:00+00:00"),
    _utc("2027-08-13T23:59:00+00:00"): _utc("2027-08-20T00:00:00+00:00"),
    _utc("2027-08-27T23:59:00+00:00"): _utc("2027-09-07T00:00:00+00:00"),
}
"""The plan's cutoffs and deadlines of 2027; the last is the preseason test."""

Floats = npt.NDArray[np.float64]
Ints = npt.NDArray[np.int64]


class ScoreError(Exception):
    """A reason not to score (the text says which)."""


def sha256_of(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


# ------------------------------------------------------------------------- the statistics


def slot_numbers(keys: Sequence[str], points: Floats, ecr: Floats, group: Ints) -> Floats:
    """Each player's rank number: in his group, the player the experts rank k-th gets the
    k-th highest Sleeper points. Equal ranks: the higher projection, then the lower id."""
    numbers = np.empty_like(points)
    for g in np.unique(group):
        inside = np.flatnonzero(group == g)
        order = sorted(inside.tolist(), key=lambda i: (ecr[i], -points[i], len(keys[i]), keys[i]))
        numbers[order] = np.sort(points[inside])[::-1]
    return numbers


def reshaped(base: Floats, version: Floats, group: Ints) -> Floats:
    """The control: the version's own numbers, handed out in each group in Sleeper's order."""
    by_version = np.lexsort((version, group))
    by_sleeper = np.lexsort((version, base, group))
    out = np.empty_like(version)
    out[by_sleeper] = version[by_version]
    return out


def error_change(base: Floats, version: Floats, y: Floats) -> Floats:
    """The version's squared error minus Sleeper's, player by player. Below 0 is better."""
    change: Floats = (version - y) ** 2 - (base - y) ** 2
    return change


def resampled_range(
    change: Floats,
    weight: Floats,
    cluster: Ints,
    rng: np.random.Generator,
    draws: int = DRAWS,
    level: float = LEVEL,
) -> tuple[float, float]:
    """The ``100 - 2 * level`` % range (95% by default) of the weighted mean change when whole
    clusters are resampled."""
    _, index = np.unique(cluster, return_inverse=True)
    totals = np.c_[
        np.bincount(index, change * weight),
        np.bincount(index, weight),
    ]
    count = len(totals)
    drawn = rng.multinomial(count, np.full(count, 1 / count), draws) @ totals
    low, high = np.percentile(drawn[:, 0] / drawn[:, 1], [level, 100 - level])
    return float(low), float(high)


def dealt_changes(
    base: Floats,
    version: Floats,
    y: Floats,
    cell: Ints,
    rng: np.random.Generator,
    draws: int = DRAWS,
    chunk: int = 500,
) -> Floats:
    """The mean change in error of ``draws`` versions that move Sleeper by the same amounts,
    dealt at random inside each cell."""
    shift = version - base
    home = np.argsort(cell, kind="stable")
    before = (base - y) ** 2
    out = []
    for start in range(0, draws, chunk):
        size = min(chunk, draws - start)
        order = np.argsort(cell + rng.random((size, len(base))), axis=1)
        dealt = np.empty((size, len(base)))
        dealt[:, home] = shift[order]
        out.append(((base + dealt - y) ** 2 - before).mean(axis=1))
    return np.concatenate(out)


@dataclass(frozen=True)
class Verdict:
    change: float
    """Mean squared error of the version minus Sleeper's."""
    sleeper: float
    ranges: tuple[tuple[float, float], ...]
    against_reshaped: float
    dealt_limit: float
    """The ``level`` point of the dealt versions."""
    level: float = LEVEL
    """The error rate in percent that the range and the dealt limit were made at."""

    @property
    def range_below_zero(self) -> bool:
        return all(high < 0 for _, high in self.ranges)

    @property
    def shown(self) -> bool:
        return (
            self.range_below_zero
            and self.against_reshaped < -1e-9
            and self.change < self.dealt_limit
        )

    def lines(self, names: Sequence[str]) -> list[str]:
        ranges = "; ".join(
            f"by {n} [{low:+.2f}, {high:+.2f}]"
            for n, (low, high) in zip(names, self.ranges, strict=True)
        )
        return [
            f"Sleeper's squared error {self.sleeper:.2f}, change {self.change:+.2f}",
            f"1. {100 - 2 * self.level:g}% range {ranges}: "
            f"{'below 0' if self.range_below_zero else 'not below 0'}",
            f"2. against the reshaped control {self.against_reshaped:+.2f}",
            f"3. better than {100 - self.level:g}% of dealt versions needs below "
            f"{self.dealt_limit:+.2f}",
            f"verdict: {'SHOWN' if self.shown else 'not shown'}",
        ]


def judge(
    base: Floats,
    version: Floats,
    y: Floats,
    *,
    clusters: Sequence[Ints],
    group: Ints,
    cell: Ints,
    seeds: tuple[int, int],
    draws: int = DRAWS,
    level: float = LEVEL,
) -> Verdict:
    """The plan's three conditions for version ``A`` against Sleeper's ``S``, at an error
    rate of ``level`` percent."""
    change = error_change(base, version, y)
    rng = np.random.default_rng(seeds[0])
    one = np.ones_like(change)
    ranges = tuple(resampled_range(change, one, c, rng, draws, level) for c in clusters)
    control = reshaped(base, version, group)
    dealt = dealt_changes(base, version, y, cell, np.random.default_rng(seeds[1]), draws)
    return Verdict(
        float(change.mean()),
        float(((base - y) ** 2).mean()),
        ranges,
        float(((version - y) ** 2 - (control - y) ** 2).mean()),
        float(np.percentile(dealt, level)),
        level,
    )


def weekly_reading(verdict: Verdict, second: bool) -> str:
    """The row of "Decisions for 2028" that a weekly verdict lands in. ``second``: this is
    the look of 2028, after which there is no other."""
    if verdict.shown:
        return "Weekly shown: the mix becomes the weekly number (personal setup only)."
    if all(low > 0 for low, _ in verdict.ranges):
        return "Weekly range all above 0: closed for good."
    if second:
        return "Weekly not shown in the 2028 look: Sleeper's number stays. Closed."
    # both ranges have to leave room for the gain
    if all(low <= -RANGE_GAIN for low, _ in verdict.ranges):
        return (
            "Weekly not shown, the range still allows a gain of 0.3: Sleeper stays; tested "
            "once more in 2028, both seasons pooled."
        )
    return "Weekly not shown: Sleeper's number stays. Closed."


def preseason_reading(
    verdict: Verdict, main: str, halves: Mapping[str, float], second: bool
) -> str:
    """The row of "Decisions for 2028" for the verdict of the ``main`` version. ``halves``
    maps each other sealed arm to its change in error. ``second``: this is the look of 2028,
    pooled or 2028 alone."""
    halves = halves if main == MAIN_ORDER[0] else {}
    lowered = sorted(name for name, change in halves.items() if change < 0)
    raised = sorted(name for name, change in halves.items() if change > 0)
    if verdict.shown:
        left = f" Left out, it made the error bigger: {', '.join(raised)}." if raised else ""
        return (
            "Preseason shown: if the draft replay's range is not all below 0, the main version "
            "feeds the next season's draft advice; if it is, it stays off until that is explained."
            + left
        )
    if second:
        return (
            "2028 look not shown: no third season. The news is kept only as text to read, "
            "and the ranks mix is dropped from the draft."
        )
    if verdict.change < 0:
        return (
            "Preseason not shown, error lower than Sleeper's: stays off; the same versions are "
            "sealed again in August 2028 and both seasons pooled."
        )
    if main != MAIN_ORDER[0]:
        return (
            f"Preseason not shown, error higher than Sleeper's: {main} stays off and is not "
            "sealed again. What was not in it is not judged."
        )
    if lowered:
        return (
            "Preseason not shown, error higher than Sleeper's: stays off; only "
            f"{', '.join(lowered)} is sealed again in 2028 and judged on 2028 alone."
        )
    return (
        "Preseason not shown, error higher than Sleeper's and neither half lowered it: "
        "the news agents stop and the ranks mix is closed."
    )


# ------------------------------------------------------------------------- results


@dataclass(frozen=True)
class Week:
    points: dict[str, float]
    played: frozenset[str]


def load_week(folder: Path, season: int, week: int) -> Week:
    """One week of ``sleeper weekly --kind stats``."""
    path = folder / f"{season}-w{week:02d}.json"
    if not path.is_file():
        raise ScoreError(f"week {week} of {season} is missing from the results")
    rows = STAT_ROWS.validate_python(json.loads(path.read_bytes()))
    points: dict[str, float] = {}
    played = set()
    for row in rows:
        if row.week != week or row.season != str(season) or row.category == "proj":
            raise ScoreError(f"{path.name} is not week {week} of {season}'s results")
        if row.player_id in points:
            raise ScoreError(f"{path.name} lists player {row.player_id} twice")
        points[row.player_id] = row.stats.get("pts_ppr", 0.0)
        if row.stats.get("gp", 0.0) > 0:
            played.add(row.player_id)
    if len(played) < MIN_PLAYED:
        raise ScoreError(f"{path.name} has only {len(played)} players with a game")
    return Week(points, frozenset(played))


# ------------------------------------------------------------------------- the weekly test


@dataclass(frozen=True)
class Game:
    week: int
    day: date
    kickoff: datetime
    teams: tuple[str, str]


def load_schedule(path: Path, season: int) -> list[Game]:
    """nflverse's ``schedules/games.csv``. A game with no time counts from the start of
    its day, so its teams are left out rather than let through."""
    games = []
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("season") != str(season) or row.get("game_type") != "REG":
                continue
            home = normalize_team(row.get("home_team"))
            away = normalize_team(row.get("away_team"))
            day = date.fromisoformat(row["gameday"])
            clock = time.fromisoformat(row.get("gametime") or "00:00")
            kickoff = datetime.combine(day, clock, EASTERN).astimezone(UTC)
            if home is None or away is None:
                raise ScoreError(f"{path.name}: a game without two teams")
            games.append(Game(int(row["week"]), day, kickoff, (home, away)))
    if not games:
        raise ScoreError(f"{path.name} holds no {season} regular season")
    return games


def rank_scrapes(
    rows: Sequence[Mapping[str, object]], ids: Mapping[str, str]
) -> dict[date, dict[str, list[tuple[float, str]]]]:
    """The weekly rankings (``ecr_type`` ``wp``) by scrape date and position: each ranked
    player as (consensus rank, Sleeper id or "" when he has none)."""
    out: dict[date, dict[str, list[tuple[float, str]]]] = {}
    for row in rows:
        position = str(row.get("pos"))
        page = RANK_PAGES.get(position)
        if str(row.get("ecr_type")) != "wp" or page is None:
            continue
        if not str(row.get("fp_page")).endswith(page):
            continue
        try:
            scraped = date.fromisoformat(str(row.get("scrape_date"))[:10])
            ecr = float(str(row.get("ecr")))
        except ValueError:
            continue
        if not 0 < ecr < 10_000:
            continue
        player = ids.get(str(row.get("id")), "")
        out.setdefault(scraped, {}).setdefault(position, []).append((ecr, player))
    return out


def week_scrape(games: Sequence[Game], week: int, days: Sequence[date]) -> date | None:
    """The week's scrape: the newest one dated after the last game day of the week before
    and no later than the week's main game day (the one with most games, the Sunday)."""
    before = max(g.day for g in games if g.week == week - 1)
    own = [g.day for g in games if g.week == week]
    main = max(sorted(set(own)), key=own.count)
    return max((d for d in days if before < d <= main), default=None)


@dataclass(frozen=True)
class WeekPlayers:
    """One week's players, before anything is known of the games."""

    week: int
    scraped: date
    taken_at: datetime
    """When the Sleeper copy used was saved."""
    ids: tuple[str, ...]
    positions: tuple[str, ...]
    sleeper: tuple[float, ...]
    ecr: tuple[float, ...]
    listed: tuple[bool, ...]
    """Whether the copy gave him an injury status."""


def week_players(
    season: int,
    week: int,
    games: Sequence[Game],
    scrapes: Mapping[date, Mapping[str, Sequence[tuple[float, str]]]],
    captures: CaptureStore,
) -> WeekPlayers | str:
    """The week's players, or why the week does not count."""
    if not any(g.week == week for g in games):
        return "no games in the schedule"
    whole = [d for d, by_position in scrapes.items() if set(by_position) == set(POSITIONS)]
    scraped = week_scrape(games, week, whole)
    if scraped is None:
        return "no rank scrape in time"
    cutoff = datetime.combine(scraped + timedelta(days=1), time(), UTC)
    copy = captures.as_of(
        "week-projections", f"{season}/w{week:02d}", cutoff - timedelta(microseconds=1)
    )
    if copy is None:
        return f"no Sleeper copy before {cutoff.isoformat()}"
    raw = captures.load(copy)
    playing = {t for g in games if g.week == week and g.kickoff > cutoff for t in g.teams}
    sleeper: dict[str, float] = {}
    injured = set()
    for row, sent in zip(STAT_ROWS.validate_python(raw), raw, strict=True):
        team = normalize_team(sent.get("team") or (sent.get("player") or {}).get("team"))
        points = row.stats.get("pts_ppr", 0.0)
        if team in playing and points > 0 and position_of(row) is not None:
            sleeper[row.player_id] = points
            if row.player is not None and row.player.injury_status:
                injured.add(row.player_id)
    ids, positions, numbers, ranks = [], [], [], []
    for position in POSITIONS:
        ranked = sorted(scrapes[scraped][position], key=lambda r: (r[0], len(r[1]), r[1]))
        for ecr, player in ranked[: TOP[position]]:
            if player in sleeper:
                ids.append(player)
                positions.append(position)
                numbers.append(sleeper[player])
                ranks.append(ecr)
    return WeekPlayers(
        week,
        scraped,
        copy.taken_at,
        tuple(ids),
        tuple(positions),
        tuple(numbers),
        tuple(ranks),
        tuple(p in injured for p in ids),
    )


@dataclass(frozen=True)
class Scored:
    """The player-weeks of a weekly test, one entry each."""

    base: Floats
    version: Floats
    y: Floats
    player: Ints
    week: Ints
    position: Ints
    listed: Ints

    @property
    def group(self) -> Ints:
        return self.week * len(POSITIONS) + self.position

    @property
    def cell(self) -> Ints:
        """Six neighbours by Sleeper's number inside a week and position."""
        rank = np.zeros(len(self.base), dtype=np.int64)
        for g in np.unique(self.group):
            inside = np.flatnonzero(self.group == g)
            rank[inside[np.argsort(-self.base[inside], kind="stable")]] = np.arange(len(inside))
        return self.group * 1000 + rank // NEIGHBOURS


def score_weeks(weeks: Sequence[tuple[int, WeekPlayers, Week]]) -> Scored:
    """Each week's players who played, with the 75/25 mix made among them."""
    keys: list[str] = []
    base: list[float] = []
    ecr: list[float] = []
    y: list[float] = []
    when: list[int] = []
    position: list[int] = []
    listed: list[int] = []
    for number, (_, players, result) in enumerate(weeks):
        for i, player in enumerate(players.ids):
            if player in result.played:
                keys.append(player)
                base.append(players.sleeper[i])
                ecr.append(players.ecr[i])
                y.append(result.points.get(player, 0.0))
                when.append(number)
                position.append(POSITIONS.index(players.positions[i]))
                listed.append(players.listed[i])
    if not keys:
        raise ScoreError("no player of the test played")
    sleeper = np.array(base)
    group = np.array(when) * len(POSITIONS) + np.array(position)
    numbers = slot_numbers(keys, sleeper, np.array(ecr), group)
    _, index = np.unique(np.array(keys), return_inverse=True)
    return Scored(
        sleeper,
        (1 - RANK_SHARE) * sleeper + RANK_SHARE * numbers,
        np.array(y),
        index.astype(np.int64),
        np.array(when, dtype=np.int64),
        np.array(position, dtype=np.int64),
        np.array(listed, dtype=np.int64),
    )


def judge_weekly(scored: Scored, draws: int = DRAWS) -> Verdict:
    return judge(
        scored.base,
        scored.version,
        scored.y,
        clusters=(scored.player, scored.week),
        group=scored.group,
        cell=scored.cell,
        seeds=WEEKLY_SEEDS,
        draws=draws,
    )


@dataclass(frozen=True)
class WeeklyRequest:
    captures: Path
    ranks: Path
    ids: Path
    results: Path
    schedule: Path
    seasons: tuple[int, ...] = (2027,)
    check: bool = False


def _find_weeks(
    request: WeeklyRequest,
    scrapes: Mapping[date, Mapping[str, Sequence[tuple[float, str]]]],
    captures: CaptureStore,
    say: Callable[[str], None],
) -> list[tuple[int, WeekPlayers]]:
    """Each season's counted weeks, saying for every week what it holds or why not."""
    found: list[tuple[int, WeekPlayers]] = []
    for season in request.seasons:
        games = load_schedule(request.schedule, season)
        for week in WEEKS:
            players = week_players(season, week, games, scrapes, captures)
            if isinstance(players, str):
                say(f"{season} week {week}: does not count: {players}")
                continue
            found.append((season, players))
            counts = ", ".join(f"{players.positions.count(p)} {p}" for p in POSITIONS)
            say(
                f"{season} week {week}: ranks of {players.scraped}, Sleeper saved "
                f"{players.taken_at.isoformat()}, {counts}"
            )
    return found


def weekly(request: WeeklyRequest, say: Callable[[str], None], draws: int = DRAWS) -> None:
    captures = CaptureStore(request.captures)
    if not captures.manifest.is_file():
        raise ScoreError(f"{request.captures} has no manifest.jsonl")
    problems = captures.verify()
    if problems:
        raise ScoreError(f"the captures: {problems[0]}")
    ids = consensus.sleeper_ids(request.ids.read_bytes())
    scrapes = rank_scrapes(parquet_rows(request.ranks.read_bytes(), "wp"), ids)
    _header(say)
    for path in (request.ranks, request.ids, request.schedule, captures.manifest):
        say(f"input {path.name} sha256:{sha256_of(path)}")
    found = _find_weeks(request, scrapes, captures, say)
    for season in request.seasons:
        count = sum(1 for s, _ in found if s == season)
        if count < MIN_WEEKS:
            say(f"{season}: {count} weeks count, {MIN_WEEKS} are needed: no verdict")
            return
    if request.check:
        say("--check: no results file was opened")
        return
    scored_weeks = []
    for season, players in found:
        result = load_week(request.results, season, players.week)
        name = f"{season}-w{players.week:02d}.json"
        say(f"input {name} sha256:{sha256_of(request.results / name)}")
        scored_weeks.append((season, players, result))
    scored = score_weeks(scored_weeks)
    say(f"{len(scored.base)} player-weeks")
    verdict = judge_weekly(scored, draws)
    for line in verdict.lines(("players", "weeks")):
        say(line)
    say(weekly_reading(verdict, max(request.seasons) > FIRST_SEASON))
    say("side results (no verdict), change in squared error:")
    change = error_change(scored.base, scored.version, scored.y)
    for number, position in enumerate(POSITIONS):
        inside = scored.position == number
        if inside.any():
            say(f"  {position}: {change[inside].mean():+.2f} ({inside.sum()} player-weeks)")
    for value, name in ((1, "with an injury status"), (0, "without one")):
        inside = scored.listed == value
        if inside.any():
            say(f"  {name}: {change[inside].mean():+.2f} ({inside.sum()} player-weeks)")


# ------------------------------------------------------------------------- the preseason test


def _header(say: Callable[[str], None]) -> None:
    say(f"{SCRIPT_VERSION} sha256:{sha256_of(Path(__file__))}")


@dataclass(frozen=True)
class Seal:
    cutoff: datetime
    files: Mapping[str, bytes]
    arms: tuple[str, ...]
    digests: Mapping[str, str]


def read_seals(
    folder: Path,
    protocol: Mapping[datetime, datetime],
    authorities: Sequence[Authority],
    now: datetime,
    say: Callable[[str], None],
) -> dict[datetime, Seal]:
    """The seals of the folder that pass ``seal --verify``: no problem and nothing unproven.

    A broken log, or anything wrong with the late-August seal (the protocol's last cutoff),
    stops the run. An earlier cutoff whose own seal fails is a side result: it is left out
    and said. A cutoff of the protocol with no seal is left out too."""
    store = EvidenceStore(folder)
    sealed = [(r, Manifest.parse(store.load(r))) for r in store.records() if r.source == SOURCE]
    cutoffs = {m.cutoff for _, m in sealed}
    present = {c: d for c, d in protocol.items() if c in cutoffs}
    report = verify_seals(
        store, required=("sleeper",), protocol=present, authorities=authorities, now=now
    )
    late = max(protocol)
    # verify names a seal's own faults by its place in the log
    own = {f"seal at seq {r.seq}: ": m.cutoff for r, m in sealed if m.cutoff != late}
    left_out: dict[datetime, str] = {}
    for fault in [*report.problems, *report.unproven]:
        cutoff = next((c for name, c in own.items() if fault.startswith(name)), None)
        if cutoff is None:
            raise ScoreError(f"seal --verify does not pass: {fault}")
        left_out.setdefault(cutoff, fault)
    for cutoff, fault in sorted(left_out.items()):
        say(f"the seal of {cutoff.date()} is left out: {fault}")
    out = {}
    for _, manifest in sealed:
        if manifest.cutoff in left_out:
            continue
        files = {
            f.name: (store.root / manifest.folder() / f.name).read_bytes() for f in manifest.files
        }
        out[manifest.cutoff] = Seal(
            manifest.cutoff,
            files,
            tuple(f.name for f in manifest.arms),
            {f.name: f.sha256 for f in manifest.files},
        )
    return out


@dataclass(frozen=True)
class Pool:
    """The players scored from one season's late-August seal."""

    season: int
    ids: tuple[str, ...]
    positions: tuple[str, ...]
    teams: tuple[str, ...]
    bands: tuple[int, ...]
    points: Mapping[str, Floats]
    """Arm name to each player's projected season points."""


def _arm_rows(body: bytes) -> dict[str, dict[str, Any]]:
    return {row["player_id"]: row for row in json.loads(body)}


def _projected(row: Mapping[str, Any]) -> float:
    """A row's projected PPR points. Sleeper leaves them out when it projects nothing."""
    return float(row["stats"].get("pts_ppr") or 0.0)


def seal_pool(seal: Seal) -> Pool:
    """QB, RB, WR and TE with a draft position up to 200 in the sealed ``sleeper`` file."""
    base = _arm_rows(seal.files["sleeper"])
    parsed = STAT_ROWS.validate_python([base[p] for p in sorted(base)])
    ids, positions, teams, bands = [], [], [], []
    for row in parsed:
        sent = base[row.player_id]
        position = position_of(row)
        adp = row.stats.get("adp_ppr", 999.0)
        if position is None or position.value not in POSITIONS or not 0 < adp <= MAX_ADP:
            continue
        team = normalize_team(sent.get("team") or (sent.get("player") or {}).get("team"))
        ids.append(row.player_id)
        positions.append(position.value)
        teams.append(team or f"none-{row.player_id}")
        bands.append(sum(adp > edge for edge in BANDS))
    if not ids:
        raise ScoreError("the sealed sleeper file holds no player of the test")
    points = {}
    for arm in seal.arms:
        rows = _arm_rows(seal.files[arm])
        missing = [p for p in ids if p not in rows]
        if missing:
            raise ScoreError(f"arm {arm} lacks player {missing[0]}")
        points[arm] = np.array([_projected(rows[p]) for p in ids])
    return Pool(seal.cutoff.year, tuple(ids), tuple(positions), tuple(teams), tuple(bands), points)


@dataclass(frozen=True)
class SeasonResults:
    points: dict[str, float]
    games: dict[str, int]


def load_season(folder: Path, season: int, say: Callable[[str], None]) -> SeasonResults:
    """Weeks 1 to 18. A player who never played scores 0."""
    points: dict[str, float] = {}
    games: dict[str, int] = {}
    for week in SEASON_WEEKS:
        result = load_week(folder, season, week)
        name = f"{season}-w{week:02d}.json"
        say(f"input {name} sha256:{sha256_of(folder / name)}")
        for player, value in result.points.items():
            points[player] = points.get(player, 0.0) + value
        for player in result.played:
            games[player] = games.get(player, 0) + 1
    return SeasonResults(points, games)


@dataclass(frozen=True)
class Preseason:
    """The pools of one or two seasons with their results, as arrays."""

    pools: tuple[Pool, ...]
    y: Floats
    games: Floats
    team: Ints
    position: Ints
    cell: Ints

    def arm(self, name: str) -> Floats:
        return np.concatenate([p.points[name] for p in self.pools])


def assemble(pools: Sequence[Pool], results: Sequence[SeasonResults]) -> Preseason:
    y, games, teams, groups, cells = [], [], [], [], []
    for pool, result in zip(pools, results, strict=True):
        for i, player in enumerate(pool.ids):
            y.append(result.points.get(player, 0.0))
            games.append(result.games.get(player, 0))
            teams.append(f"{pool.season} {pool.teams[i]}")
            groups.append(f"{pool.season} {pool.positions[i]}")
            cells.append(f"{pool.season} {pool.positions[i]} {pool.bands[i]}")
    codes = [
        np.unique(values, return_inverse=True)[1].astype(np.int64)
        for values in (teams, groups, cells)
    ]
    return Preseason(tuple(pools), np.array(y), np.array(games, dtype=float), *codes)


def judge_preseason(data: Preseason, arm: str, draws: int = DRAWS) -> Verdict:
    return judge(
        data.arm("sleeper"),
        data.arm(arm),
        data.y,
        clusters=(data.team,),
        group=data.position,
        cell=data.cell,
        seeds=SEASON_SEEDS,
        draws=draws,
        level=PRESEASON_LEVEL,
    )


def per_game(data: Preseason, arm: str, draws: int = DRAWS) -> tuple[float, float, float, int]:
    """(change, low, high, players): squared error of points per game x 17, players with 4
    or more games, weighted by games."""
    inside = data.games >= MIN_GAMES
    actual = data.y[inside] / data.games[inside] * GAMES
    change = error_change(data.arm("sleeper")[inside], data.arm(arm)[inside], actual)
    weight = data.games[inside]
    if not inside.any():
        raise ScoreError("no player with 4 or more games")
    rng = np.random.default_rng(SEASON_SEEDS[0])
    low, high = resampled_range(change, weight, data.team[inside], rng, draws)
    return float(np.average(change, weights=weight)), low, high, int(inside.sum())


def main_arm(seal: Seal) -> str | None:
    return next((arm for arm in MAIN_ORDER if arm in seal.arms), None)


def _events(seal: Seal) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """The sealed report's events, and each usable event's kind (class and detail)."""
    if "report" not in seal.files or "events" not in seal.files:
        return [], {}
    usable, _ = parse_events(seal.files["events"].decode("utf-8"))
    kinds = {e.id: e.event_class.value + (f":{e.detail}" if e.detail else "") for e in usable}
    return json.loads(seal.files["report"])["events"], kinds


def _news_lines(seal: Seal, result: SeasonResults) -> list[str]:
    """Each applied or unpriced kind of news against what happened."""
    events, kinds = _events(seal)
    if not events:
        return ["no sealed report and events: the news can't be split by kind"]
    sleeper = _arm_rows(seal.files["sleeper"])
    news = _arm_rows(seal.files["sleeper-news"]) if "sleeper-news" in seal.arms else {}
    found: dict[tuple[str, str], list[str]] = {}
    for event in events:
        kind = kinds.get(event["id"], event["class"])
        if event["status"] in ("applied", "unpriced") and event["playerId"] in sleeper:
            found.setdefault((event["status"], kind), []).append(event["playerId"])
    lines = []
    ordered = sorted(found, key=lambda k: (k[0], k[1] != "injury:out_long", k[1]))
    for status, kind in ordered:
        players = sorted(set(found[status, kind]))
        actual = np.array([result.points.get(p, 0.0) for p in players])
        before = np.array([_projected(sleeper[p]) for p in players])
        line = f"  {status} {kind}: {len(players)} players, actual minus Sleeper "
        line += f"{(actual - before).mean():+.1f}"
        if status == "applied" and news:
            after = np.array([_projected(news[p]) for p in players])
            line += f", actual minus sleeper-news {(actual - after).mean():+.1f}"
        lines.append(line)
    statuses: dict[str, int] = {}
    for event in events:
        statuses[event["status"]] = statuses.get(event["status"], 0) + 1
    lines.append("  events: " + ", ".join(f"{n} {s}" for s, n in sorted(statuses.items())))
    return lines


def _taken_in(seals: Sequence[Seal]) -> list[str]:
    """How much of each applied cut Sleeper had taken in by the next cutoff."""
    lines = []
    for now, later in itertools.pairwise(seals):
        if "sleeper-news" not in now.arms:
            continue
        base, cut = _arm_rows(now.files["sleeper"]), _arm_rows(now.files["sleeper-news"])
        after = _arm_rows(later.files["sleeper"])
        for player in sorted(set(base) & set(cut) & set(after)):
            s0 = _projected(base[player])
            s1 = _projected(cut[player])
            if s0 - s1 > 0.05:
                share = (s0 - _projected(after[player])) / (s0 - s1)
                lines.append(
                    f"  {now.cutoff.date()} player {player}: Sleeper had taken in {share:.0%} "
                    f"by {later.cutoff.date()}"
                )
    return lines


@dataclass(frozen=True)
class PreseasonRequest:
    evidence: Path
    results: Path
    protocol: Mapping[datetime, datetime]
    pool: Path | None = None
    pool_protocol: Mapping[datetime, datetime] | None = None
    alone: bool = False
    check: bool = False


def _late(seals: Mapping[datetime, Seal], protocol: Mapping[datetime, datetime]) -> Seal | None:
    """The seal of the protocol's last cutoff, if it was made."""
    return seals.get(max(protocol))


def preseason(
    request: PreseasonRequest,
    say: Callable[[str], None],
    authorities: Sequence[Authority],
    now: datetime,
    draws: int = DRAWS,
) -> None:
    _header(say)
    seals = read_seals(request.evidence, request.protocol, authorities, now, say)
    say(f"input evidence.jsonl sha256:{sha256_of(request.evidence / 'evidence.jsonl')}")
    for cutoff, seal in sorted(seals.items()):
        for name, digest in sorted(seal.digests.items()):
            say(f"input seal {cutoff.date()} {name} sha256:{digest}")
    late = _late(seals, request.protocol)
    if late is None:
        say("no valid late-August seal: no preseason verdict; the others are side results")
    seasons = [late] if late else []
    main = main_arm(late) if late else None
    if request.pool is not None:
        if not request.pool_protocol:
            raise ScoreError("give the 2028 seal's cutoff and deadline")
        second_seals = read_seals(request.pool, request.pool_protocol, authorities, now, say)
        second = _late(second_seals, request.pool_protocol)
        if second is None:
            raise ScoreError("no late-August seal in the pool folder")
        say(f"input pool evidence.jsonl sha256:{sha256_of(request.pool / 'evidence.jsonl')}")
        if late is not None and main_arm(second) == main and not request.alone:
            seasons = [late, second]
            say("both seasons pooled")
        else:
            say("not pooled: 2028 is scored alone")
            seasons, main = [second], main_arm(second)
    pools = [seal_pool(seal) for seal in seasons]
    for seal, pool in zip(seasons, pools, strict=True):
        say(f"{pool.season}: {len(pool.ids)} players, arms {', '.join(seal.arms)}")
        for arm in seal.arms:
            moved = int((np.abs(pool.points[arm] - pool.points["sleeper"]) > 1e-9).sum())
            say(f"  {arm}: differs from sleeper for {moved}")
    if main is not None:
        say(f"main version: {main}")
    if request.check:
        say("--check: no results file was opened")
        return
    results = [load_season(request.results, pool.season, say) for pool in pools]
    if main is not None:
        _score_main(say, assemble(pools, results), main, request.pool is not None, draws)
        say("news by kind:")
        for seal, result in zip(seasons, results, strict=True):
            for line in _news_lines(seal, result):
                say(line)
    _score_others(
        say, seals, late, request, {p.season: r for p, r in zip(pools, results, strict=True)}, draws
    )


def _score_main(
    say: Callable[[str], None], data: Preseason, main: str, second: bool, draws: int
) -> None:
    say(f"main comparison: {main} minus sleeper, season points")
    verdict = judge_preseason(data, main, draws)
    for line in verdict.lines(("teams",)):
        say(line)
    # every other sealed version, the ones the plan added as side results included
    common = set.intersection(*(set(p.points) for p in data.pools)) - {"sleeper", main}
    arms = sorted(common, key=lambda a: (a not in MAIN_ORDER, a))
    halves = {}
    say("side results, never a win:")
    change, low, high, count = per_game(data, main, draws)
    say(f"  {main}, points per game x 17: {change:+.2f} [{low:+.2f}, {high:+.2f}] ({count})")
    for arm in arms:
        side = judge_preseason(data, arm, draws)
        (low, high) = side.ranges[0]
        say(f"  {arm}, season points: {side.change:+.2f} [{low:+.2f}, {high:+.2f}]")
        change, low, high, count = per_game(data, arm, draws)
        say(f"  {arm}, points per game x 17: {change:+.2f} [{low:+.2f}, {high:+.2f}] ({count})")
        if arm in MAIN_ORDER:
            halves[arm] = side.change
    moved = error_change(data.arm("sleeper"), data.arm(main), data.y)
    for position in POSITIONS:
        inside = np.concatenate([[q == position for q in p.positions] for p in data.pools])
        if inside.any():
            say(f"  {main}, {position}: {moved[inside].mean():+.2f} ({int(inside.sum())})")
    say(preseason_reading(verdict, main, halves, second))


def _score_others(
    say: Callable[[str], None],
    seals: Mapping[datetime, Seal],
    late: Seal | None,
    request: PreseasonRequest,
    results: Mapping[int, SeasonResults],
    draws: int,
) -> None:
    """The mid-July and mid-August versions of the first season."""
    earlier = [s for c, s in sorted(seals.items()) if late is None or c != late.cutoff]
    if not earlier:
        return
    season = earlier[0].cutoff.year
    result = results.get(season) or load_season(request.results, season, say)
    say("other cutoffs, side results:")
    for seal in earlier:
        arm = main_arm(seal)
        if arm is None:
            continue
        data = assemble([seal_pool(seal)], [result])
        side = judge_preseason(data, arm, draws)
        low, high = side.ranges[0]
        say(f"  {seal.cutoff.date()} {arm}: {side.change:+.2f} [{low:+.2f}, {high:+.2f}]")
    for line in _taken_in([s for _, s in sorted(seals.items())]):
        say(line)
