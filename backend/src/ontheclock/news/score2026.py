"""``ontheclock news score-2026``: the early read on 2026 (#429), scored once.

Every rule here is fixed in ``docs/NEWS_TEST_2026.md``, section "The test" (details the
command had to settle are dated amendments there). This module was written and tested on
made-up results only. Its SHA-256 goes into #429 before any real result is read, and the
report it prints starts with that hash and the hash of every input.

``--check`` runs everything that needs no results. ``--results DIR`` reads the season's
weekly stats, and only after the events files match the hashes given, every event has
passed the checks, and the day the plan names has come.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import re
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TextIO

import numpy as np
import numpy.typing as npt

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.adapters.sleeper.snapshots import SnapshotError
from ontheclock.domain.nfl import NFL_TEAMS, normalize_team
from ontheclock.news.batches import read_items, read_roster, roster_records
from ontheclock.news.events import (
    Confidence,
    Event,
    EventClass,
    EventError,
    EvidenceIndex,
    check_evidence,
    parse_events,
)
from ontheclock.news.evidence import EvidenceError, EvidenceStore
from ontheclock.news.gdelt import STALE

SCRIPT_VERSION = "score2026_v2"
SEASON = "2026"
CUTOFF = datetime(2026, 8, 22, tzinfo=UTC)
AUGUST = datetime(2026, 8, 1, tzinfo=UTC)
JULY = datetime(2026, 7, 1, tzinfo=UTC)
RANKS_FIRST = date(2026, 8, 1)
RANKS_LAST = date(2026, 8, 21)
SCORE_FROM = date(2027, 1, 7)
WEEKS = tuple(range(1, 18))
LATE_WEEKS = tuple(range(9, 18))
MIN_PLAYED = 200
"""A real week has several times this many players with a game: fewer is a cut-off file."""

POSITIONS = ("QB", "RB", "WR", "TE")
# how the rank sheets write the teams that our codes don't already cover
RANK_TEAMS = {
    "GBP": "GB",
    "KCC": "KC",
    "LVR": "LV",
    "NEP": "NE",
    "NOS": "NO",
    "SFO": "SF",
    "TBB": "TB",
}
MAX_ADP = 200.0
BAND_EDGES = (60.0, 120.0, MAX_ADP)
BAND_NAMES = ("1-60", "61-120", "121-200")
JOIN_ORDER = ((1, 2), (0, 2), (1, 0))
MIN_COMPARISON = 3
MIN_AFFECTED = 8
DRAWS = 10_000
BOOT_SEED = 429
PLACEBO_SEED = 430
DETECTABLE = 2.8
CHUNK = 2_000
MAX_ROUNDS = 100

# L1 of the projection lead's frozen script: per position, season points (17 games) as a
# quadratic in log(rank + 3), fitted on the positional draft-position rank of Fantasy
# Football Calculator's PPR drafts 2010-2024 and nflverse results. (x^2, x, 1)
L1_CURVE: Mapping[str, tuple[float, float, float]] = {
    "QB": (-9.940211308461853, -23.74495103799345, 380.99143700958496),
    "RB": (-13.52061425549864, 14.637833470720382, 256.49978970936763),
    "WR": (-9.705239506960295, -7.347603099217091, 315.4238631758227),
    "TE": (24.97862224963498, -167.63475102104138, 402.38096994443174),
}

NAMED_DETAILS = frozenset({"out_for_season", "out_long", "out_short"})
"""The injuries whose length the text gives."""
OUT_DETAILS = NAMED_DETAILS | {"length_unknown"}
KINDS = ("injury", "suspension", "lost role")
SIDES = (
    "role_change:up",
    "camp_report:positive",
    "camp_report:negative",
    "rookie_role:expected_starter",
    "rookie_role:rotation",
    "rookie_role:depth",
    "qb_change:new_starter",
    "qb_change:starter_hurt",
    "qb_change:competition",
)

Bools = npt.NDArray[np.bool_]
Floats = npt.NDArray[np.float64]
Ints = npt.NDArray[np.int64]


class ScoreError(Exception):
    """A reason not to score (the text says which)."""


def l1_points(position: str, rank: float) -> float:
    a, b, c = L1_CURVE[position]
    x = float(np.log(rank + 3))
    return max(0.0, a * x * x + b * x + c)


# ------------------------------------------------------------------------- the inputs


def sha256_of(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _open_text(path: Path) -> TextIO:
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", newline="")
    return path.open("r", encoding="utf-8", newline="")


def _rows(path: Path) -> list[SleeperStatRow]:
    with _open_text(path) as handle:
        return STAT_ROWS.validate_python(json.load(handle))


@dataclass(frozen=True)
class Player:
    id: str
    name: str
    position: str
    band: int
    projected: float
    team: str | None = None
    rank: int | None = None


def load_pool(path: Path) -> tuple[list[Player], int]:
    """The pool from the saved season projection, and how many in it have no points."""
    pool: list[Player] = []
    unprojected = 0
    seen: set[str] = set()
    for row in _rows(path):
        if row.season != SEASON or row.week is not None or row.category == "stat":
            raise ScoreError(f"{path.name} is not a {SEASON} season projection")
        position = (row.player.position if row.player else None) or ""
        adp = row.stats.get("adp_ppr")
        if position not in POSITIONS or adp is None or not 0 < adp <= MAX_ADP:
            continue
        if row.player_id in seen:
            raise ScoreError(f"{path.name} lists player {row.player_id} twice")
        seen.add(row.player_id)
        points = row.stats.get("pts_ppr", 0.0)
        if points <= 0:
            unprojected += 1
            continue
        first = row.player.first_name if row.player else None
        last = row.player.last_name if row.player else None
        name = " ".join(part for part in (first, last) if part) or row.player_id
        band = next(i for i, edge in enumerate(BAND_EDGES) if adp <= edge)
        pool.append(Player(row.player_id, name, position, band, points))
    if not pool:
        raise ScoreError(f"{path.name} holds no player of the pool")
    return sorted(pool, key=lambda p: p.id), unprojected


def _fantasypros_ids(path: Path) -> dict[str, str]:
    """FantasyPros id to Sleeper id (DynastyProcess ``db_playerids.csv``)."""
    out: dict[str, str] = {}
    with _open_text(path) as handle:
        for row in csv.DictReader(handle):
            fp = (row.get("fantasypros_id") or "").removesuffix(".0")
            sleeper = (row.get("sleeper_id") or "").removesuffix(".0")
            if re.fullmatch("[0-9]+", fp) and re.fullmatch("[0-9]+", sleeper):
                out[fp] = sleeper
    if not out:
        raise ScoreError(f"{path.name} maps no FantasyPros id to a Sleeper id")
    return out


def _rank_page(position: str) -> str:
    return ("" if position == "QB" else "ppr-") + f"{position.lower()}-cheat"


def load_ranks(
    ranks: Path, playerids: Path
) -> tuple[dict[tuple[str, str], tuple[int, str | None]], dict[str, date]]:
    """(Sleeper id, position) -> (positional consensus rank, team), from the newest
    preseason cheat sheet of each position up to 21 August in DynastyProcess's
    ``db_fpecr`` file; and the day of each sheet used."""
    ids = _fantasypros_ids(playerids)
    newest: dict[str, date] = {}
    sheets: dict[str, list[tuple[float, str, str]]] = {p: [] for p in POSITIONS}
    with _open_text(ranks) as handle:
        for row in csv.DictReader(handle):
            position = row.get("pos") or ""
            page = row.get("fp_page") or ""
            if position not in POSITIONS or row.get("ecr_type") != "rp" or "idp" in page:
                continue
            if _rank_page(position) not in page:
                continue
            try:
                day = date.fromisoformat(row.get("scrape_date") or "")
                ecr = float(row.get("ecr") or "")
            except ValueError:
                continue
            if not RANKS_FIRST <= day <= RANKS_LAST:
                continue
            if day > newest.get(position, date.min):
                newest[position] = day
                sheets[position] = []
            if day == newest[position]:
                sheets[position].append((ecr, row.get("id") or "", row.get("tm") or ""))
    missing = [p for p in POSITIONS if p not in newest]
    if missing:
        raise ScoreError(
            f"{ranks.name} has no {', '.join(missing)} cheat sheet between "
            f"{RANKS_FIRST} and {RANKS_LAST}"
        )
    out: dict[tuple[str, str], tuple[int, str | None]] = {}
    for position, sheet in sheets.items():
        seen: set[str] = set()
        for _, fp, team in sorted(sheet, key=lambda r: r[0]):
            if fp in seen:
                continue
            seen.add(fp)
            code = normalize_team(RANK_TEAMS.get(team, team))
            if code is not None and code not in NFL_TEAMS:
                raise ScoreError(f"{ranks.name}: unknown team {team!r}")
            if fp in ids:
                out[ids[fp], position] = (len(seen), code)
    return out, newest


def with_ranks(
    pool: Sequence[Player], ranks: Mapping[tuple[str, str], tuple[int, str | None]]
) -> list[Player]:
    out = []
    for p in pool:
        rank, team = ranks.get((p.id, p.position), (None, None))
        out.append(Player(p.id, p.name, p.position, p.band, p.projected, team, rank))
    return out


@dataclass(frozen=True)
class Seen:
    """An event with the time its newest cited item was stored."""

    event: Event
    when: datetime
    dated: bool
    """Whether any item it cites had a real publication time."""


@dataclass(frozen=True)
class News:
    august: list[Seen]
    july: list[Seen]
    dropped: dict[str, int]
    late_items: int
    items_by_player: frozenset[str]
    """Sleeper ids named by at least one August item."""
    head: str


def _seen(event: Event, index: EvidenceIndex) -> Seen:
    times: list[datetime] = []
    dated = False
    for cited in event.evidence:
        record = index.records[cited.seq]
        if cited.item is None:
            times.append(record.fetched_at)
            continue
        item = index.items(cited.seq)[cited.item]
        stored = datetime.fromisoformat(item.stored_at)
        if stored.tzinfo is None:
            raise ScoreError(f"seq {cited.seq} item {cited.item}: stored_at has no time zone")
        times.append(stored)
        dated = dated or item.dated
    return Seen(event, max(times), dated)


def load_news(events_files: Sequence[Path], evidence: Path) -> News:
    """Every event, checked against the log. A refused or unsupported event, or one that
    cites an item stored after the cutoff, stops the run."""
    store = EvidenceStore(evidence)
    index = EvidenceIndex(store)
    events: dict[str, Event] = {}
    for path in events_files:
        parsed, rejected = parse_events(path.read_text(encoding="utf-8"))
        if rejected:
            first = rejected[0]
            raise ScoreError(f"{path.name}: event {first.index} is refused: {first.reason}")
        events.update({e.id: e for e in parsed})
    august: list[Seen] = []
    july: list[Seen] = []
    dropped = {"stored before July": 0}
    for event in events.values():
        problems = check_evidence(event, index)
        if problems:
            raise ScoreError(f"event {event.id}: {problems[0]}")
        seen = _seen(event, index)
        if seen.when >= CUTOFF:
            raise ScoreError(f"event {event.id} cites an item stored after the cutoff")
        if seen.when >= AUGUST:
            august.append(seen)
        elif seen.when >= JULY:
            july.append(seen)
        else:
            dropped["stored before July"] += 1
    records = store.records()
    if not records:
        raise ScoreError("the evidence log is empty")
    items, unreadable = read_items(store, records)
    if unreadable:
        raise ScoreError(f"{unreadable} item(s) or day(s) of the log cannot be read")
    roster = read_roster(store, roster_records(records))
    named: set[str] = set()
    for item in items:
        if AUGUST <= item.stored_at < CUTOFF:
            named.update(p.id for gsis in item.players if (p := roster.get(gsis)))
    late = sum(item.stored_at >= CUTOFF for item in items)
    return News(august, july, dropped, late, frozenset(named), records[-1].hash)


def filter_counts(outputs: Iterable[Path]) -> dict[str, int]:
    """The old-story drops ``news collect`` printed for July and August days; a day read
    twice counts once, as last read."""
    days: dict[str, str] = {}
    for path in outputs:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            found = re.search(r"(2026-0[78]-\d\d).*old stories dropped: ([^;]*)", line)
            if found:
                days[found[1]] = found[2]
    totals = dict.fromkeys(STALE, 0)
    for text in days.values():
        for reason in STALE:
            found = re.search(rf"(\d+) {re.escape(reason)}", text)
            totals[reason] += int(found[1]) if found else 0
    return {"days read": len(days), **totals}


@dataclass(frozen=True)
class Week:
    points: dict[str, float]
    played: frozenset[str]


def week_path(folder: Path, week: int) -> Path:
    return folder / f"{SEASON}-w{week:02d}.json"


def load_weeks(folder: Path) -> dict[int, Week]:
    missing = [w for w in WEEKS if not week_path(folder, w).is_file()]
    if missing:
        raise ScoreError(f"weeks {', '.join(map(str, missing))} are missing from {folder}")
    weeks = {}
    for week in WEEKS:
        path = week_path(folder, week)
        points: dict[str, float] = {}
        played = set()
        for row in _rows(path):
            if row.week != week or row.season != SEASON or row.category == "proj":
                raise ScoreError(f"{path.name} is not week {week} of {SEASON}'s results")
            if row.player_id in points:
                raise ScoreError(f"{path.name} lists player {row.player_id} twice")
            points[row.player_id] = row.stats.get("pts_ppr", 0.0)
            if row.stats.get("gp", 0.0) > 0:
                played.add(row.player_id)
        if len(played) < MIN_PLAYED:
            raise ScoreError(f"{path.name} has only {len(played)} players with a game")
        weeks[week] = Week(points, frozenset(played))
    return weeks


# ------------------------------------------------------------------------- the labels


def _sure(event: Event) -> bool:
    return event.confidence.rank >= Confidence.MEDIUM.rank


def kind_of(event: Event) -> str | None:
    """Which of the main question's kinds the event is, if any."""
    if not _sure(event):
        return None
    if event.event_class is EventClass.INJURY and event.detail in OUT_DETAILS:
        return "injury"
    if event.event_class is EventClass.SUSPENSION:
        return "suspension"
    if event.event_class is EventClass.ROLE_CHANGE and event.detail == "down":
        return "lost role"
    return None


@dataclass(frozen=True)
class Labels:
    """One flag per player of the pool."""

    affected: Bools
    kinds: dict[str, Bools]
    july: Bools
    """Not affected, but with such an event in July: left out of the comparison."""
    undated: Bools
    newest: Bools
    """Affected when only a player's newest injury report counts."""
    sides: dict[str, Bools]
    named: Bools
    """Affected when an injury of unknown length does not count."""
    july_unknown: Bools
    """In ``july`` only because of an injury of unknown length."""


def _unknown_length(event: Event) -> bool:
    return event.event_class is EventClass.INJURY and event.detail not in NAMED_DETAILS


def labels(pool: Sequence[Player], august: Sequence[Seen], july: Sequence[Seen]) -> Labels:
    mine: dict[str, list[Seen]] = {}
    for seen in august:
        if seen.event.player_id is not None:
            mine.setdefault(seen.event.player_id, []).append(seen)
    july_ids = {s.event.player_id for s in july if kind_of(s.event) is not None}
    july_named = {
        s.event.player_id
        for s in july
        if kind_of(s.event) is not None and not _unknown_length(s.event)
    }
    n = len(pool)

    def flags(test: Callable[[Player], bool]) -> Bools:
        return np.fromiter((test(p) for p in pool), dtype=bool, count=n)

    def main(p: Player) -> list[Seen]:
        return [s for s in mine.get(p.id, []) if kind_of(s.event) is not None]

    affected = flags(lambda p: bool(main(p)))

    def newest(p: Player) -> bool:
        injuries = [
            s
            for s in mine.get(p.id, [])
            if s.event.event_class is EventClass.INJURY and _sure(s.event)
        ]
        other = any(kind_of(s.event) in ("suspension", "lost role") for s in mine.get(p.id, []))
        if not injuries:
            return other
        last = max(s.when for s in injuries)
        return other or any(s.when == last and s.event.detail in OUT_DETAILS for s in injuries)

    def side(name: str) -> Bools:
        event_class, detail = name.split(":")

        def same(s: Seen) -> bool:
            e = s.event
            return e.event_class.value == event_class and e.detail == detail and _sure(e)

        if event_class == "qb_change":
            teams = {s.event.team for s in august if same(s)}
            return flags(lambda p: p.position != "QB" and p.team in teams)
        return flags(lambda p: any(same(s) for s in mine.get(p.id, [])))

    def of_kind(kind: str) -> Bools:
        return flags(lambda p: any(kind_of(s.event) == kind for s in main(p)))

    excluded = flags(lambda p: p.id in july_ids) & ~affected
    return Labels(
        affected,
        {kind: of_kind(kind) for kind in KINDS},
        excluded,
        flags(lambda p: bool(main(p)) and not any(s.dated for s in main(p))),
        flags(newest),
        {name: side(name) for name in SIDES},
        flags(lambda p: any(not _unknown_length(s.event) for s in main(p))),
        excluded & flags(lambda p: p.id not in july_named),
    )


# ------------------------------------------------------------------------- the effect


@dataclass(frozen=True)
class Shape:
    """Where each player sits: his cell, his teammates at the position, his cluster."""

    cells: list[list[Ints]]
    """[position][band] -> player indices."""
    mates: Floats
    """players x (team, position) groups, one-hot."""
    clusters: Ints
    """Each player's bootstrap cluster: his team, or himself."""

    @classmethod
    def of(cls, pool: Sequence[Player]) -> Shape:
        cells = [
            [
                np.array(
                    [i for i, p in enumerate(pool) if p.position == pos and p.band == band],
                    dtype=np.int64,
                )
                for band in range(len(BAND_NAMES))
            ]
            for pos in POSITIONS
        ]
        groups: dict[tuple[str, str], int] = {}
        clusters: dict[str, int] = {}
        group = [groups.setdefault((p.team or p.id, p.position), len(groups)) for p in pool]
        cluster = [clusters.setdefault(p.team or p.id, len(clusters)) for p in pool]
        mates = np.zeros((len(pool), len(groups)))
        mates[np.arange(len(pool)), group] = 1.0
        return cls(cells, mates, np.array(cluster, dtype=np.int64))

    def same_team(self, labelled: Bools) -> Bools:
        """Unlabelled players with a labelled teammate at their position (rows x players)."""
        found: Bools = ((labelled @ self.mates) > 0) @ self.mates.T > 0
        return found & ~labelled


def effects(
    shape: Shape, num: Floats, den: Floats, affected: Bools, blocked: Bools, weight: Floats
) -> tuple[Floats, Floats, Floats]:
    """The effect of each draw (a row of ``affected``/``blocked``/``weight``; any may have
    one row for all), the affected players in it and those in dropped cells. A cell's
    value is sum(weight x num) / sum(weight x den): a mean ratio when ``den`` is 1."""
    treated = np.atleast_2d(affected * weight)
    control = np.atleast_2d((~affected & ~blocked) * weight)
    rows = max(len(treated), len(control))
    total, used, lost = np.zeros(rows), np.zeros(rows), np.zeros(rows)

    def sums(matrix: Floats, members: Ints) -> Floats:
        part = matrix[:, members]
        return np.stack([part.sum(1), part @ num[members], part @ den[members]]) * np.ones(
            (1, rows)
        )

    for cells in shape.cells:
        mine = [sums(treated, members) for members in cells]
        theirs = [sums(control, members) for members in cells]
        for band, (count, top, bottom) in enumerate(mine):
            pooled = theirs[band].copy()
            for other in JOIN_ORDER[band]:
                pooled += np.where(pooled[0] < MIN_COMPARISON, theirs[other], 0.0)
            valid = (count > 0) & (pooled[0] >= MIN_COMPARISON)
            with np.errstate(divide="ignore", invalid="ignore"):
                difference = top / bottom - pooled[1] / pooled[2]
            total += np.where(valid, difference * count, 0.0)
            used += np.where(valid, count, 0.0)
            lost += np.where(valid, 0.0, count)
    with np.errstate(divide="ignore", invalid="ignore"):
        return total / used, used, lost


def _collect(draw: Callable[[int], Floats], draws: int) -> tuple[Floats, int]:
    """``draws`` usable results of ``draw``, and how many draws had to be redone."""
    kept: list[Floats] = []
    have = redrawn = 0
    for _ in range(MAX_ROUNDS * (draws // CHUNK + 1)):
        found = draw(min(CHUNK, draws - have))
        good = found[np.isfinite(found)]
        redrawn += len(found) - len(good)
        kept.append(good)
        have += len(good)
        if have >= draws:
            return np.concatenate(kept), redrawn
    raise ScoreError("too many draws have no affected player with a comparison")


@dataclass(frozen=True)
class Variant:
    """One way of running the measure."""

    affected: Bools
    num: Floats
    den: Floats
    blocked: Bools
    """Never in the comparison."""
    drop: Bools
    """Out of the calculation altogether."""


@dataclass(frozen=True)
class Result:
    affected: int
    dropped: int
    effect: float
    low: float
    high: float
    se: float
    redrawn: int


def measure(shape: Shape, v: Variant, draws: int = DRAWS, seed: int = BOOT_SEED) -> Result:
    """The effect and its interval from draws of whole teams."""
    keep = (~v.drop).astype(float)
    affected = v.affected & ~v.drop
    effect, used, lost = effects(shape, v.num, v.den, affected, v.blocked, keep)
    if not used[0]:
        nan = float("nan")
        return Result(0, int(lost[0]), nan, nan, nan, nan, 0)
    rng = np.random.default_rng(seed)
    count = int(shape.clusters.max()) + 1

    def draw(n: int) -> Floats:
        times = rng.multinomial(count, np.full(count, 1.0 / count), size=n)
        weight = times[:, shape.clusters] * keep
        return effects(shape, v.num, v.den, affected, v.blocked, weight)[0]

    found, redrawn = _collect(draw, draws)
    low, high = np.percentile(found, [2.5, 97.5])
    return Result(
        int(used[0]),
        int(lost[0]),
        float(effect[0]),
        float(low),
        float(high),
        float(found.std(ddof=1)),
        redrawn,
    )


def placebo(
    shape: Shape,
    v: Variant,
    july: Bools,
    draws: int = DRAWS,
    seed: int = PLACEBO_SEED,
    *,
    same_team: bool = True,
) -> Floats:
    """The effect with the affected label moved to random players of the same position
    and band."""
    rng = np.random.default_rng(seed)
    keep = (~v.drop).astype(float)
    affected = v.affected & ~v.drop
    takers = [
        (members[~(july | v.drop)[members]], int(affected[members].sum()))
        for cells in shape.cells
        for members in cells
    ]

    def draw(n: int) -> Floats:
        labelled = np.zeros((n, len(keep)), dtype=bool)
        for members, k in takers:
            if k:
                order = np.argsort(rng.random((n, len(members))), axis=1)[:, :k]
                labelled[np.arange(n)[:, None], members[order]] = True
        blocked = july[None, :] | (shape.same_team(labelled) if same_team else False)
        return effects(shape, v.num, v.den, labelled, blocked, keep)[0]

    return _collect(draw, draws)[0]


# ------------------------------------------------------------------------- the reading


def verdict(main: Result, placebo_low: float, baseline: float) -> str:
    """The plan's table, one row."""
    if main.affected < MIN_AFFECTED:
        return f"NO VERDICT: too small ({main.affected} affected players, {MIN_AFFECTED} needed)."
    if main.low > 0:
        return (
            "WRONG WAY: the interval is entirely above 0. #426 has to explain that before it "
            "uses these classes."
        )
    if main.high < 0 and main.effect < placebo_low:
        if baseline < 0:
            return "SHOWN: the news layer keeps its 2027 slot; the size goes into #426."
        return (
            "DEPENDS ON THE BASELINE: not below 0 against the cutoff-date baseline. Both "
            "numbers are given, and #426 may not use the size."
        )
    return (
        f"NOT SHOWN: the smallest effect this test could have detected is about "
        f"{DETECTABLE * main.se:.3f}."
    )


def _line(name: str, r: Result) -> str:
    if not r.affected:
        return f"  {name}: no affected player with a comparison ({r.dropped} dropped)"
    extra = f", {r.dropped} dropped" if r.dropped else ""
    extra += f", {r.redrawn} draws redone" if r.redrawn else ""
    return f"  {name}: {r.effect:+.4f} [{r.low:+.4f}, {r.high:+.4f}], {r.affected} affected{extra}"


@dataclass(frozen=True)
class Totals:
    """What the players scored, in pool order."""

    season: Floats
    late: Floats
    out_week1: Bools


def totals(pool: Sequence[Player], weeks: Mapping[int, Week]) -> Totals:
    def total(span: Sequence[int]) -> Floats:
        return np.array([sum(weeks[w].points.get(p.id, 0.0) for w in span) for p in pool])

    out = np.array([p.id not in weeks[1].played for p in pool])
    return Totals(total(WEEKS), total(LATE_WEEKS), out)


def score(pool: Sequence[Player], found: Labels, scored: Totals, draws: int = DRAWS) -> list[str]:
    """The verdict and every side result of the plan."""
    shape = Shape.of(pool)
    n = len(pool)
    nothing = np.zeros(n, dtype=bool)
    ones = np.ones(n)
    projected = np.array([p.projected for p in pool])
    ratio = scored.season / projected
    blocked = found.july | shape.same_team(found.affected)

    def variant(
        affected: Bools,
        num: Floats = ratio,
        den: Floats = ones,
        *,
        out: Bools = blocked,
        drop: Bools = nothing,
    ) -> Variant:
        return Variant(affected, num, den, out, drop)

    main = measure(shape, variant(found.affected), draws)
    lines = []
    if main.affected:
        moved = placebo(shape, variant(found.affected), found.july, draws)
        low = float(np.percentile(moved, 2.5))
        share = float(np.mean(moved <= main.effect))
    else:
        low = share = float("nan")
    curve = np.array([l1_points(p.position, p.rank) if p.rank else 0.0 for p in pool])
    unranked = curve <= 0
    with np.errstate(divide="ignore", invalid="ignore"):
        against = np.where(unranked, 0.0, scored.season / np.where(unranked, 1.0, curve))
    baseline = measure(shape, variant(found.affected, against, drop=unranked), draws)
    lines += [
        "",
        f"VERDICT: {verdict(main, low, baseline.effect)}",
        "",
        "Main question (actual / projected points, affected minus comparison)",
        _line("effect", main),
        f"  placebo: 2.5th percentile {low:+.4f}; share of draws at or below the effect "
        f"{share:.4f}",
        _line(f"against the cutoff-date baseline ({int(unranked.sum())} without a rank)", baseline),
        "",
        "Side results (never used to claim a win)",
    ]
    for name, group in found.sides.items():
        sided = variant(
            group,
            out=found.july | shape.same_team(group),
            drop=found.affected & ~group,
        )
        lines.append(_line(name, measure(shape, sided, draws)))
    for kind, group in found.kinds.items():
        only = variant(group, drop=found.affected & ~group)
        lines.append(_line(f"{kind} only", measure(shape, only, draws)))
    without = variant(found.affected & ~found.undated, drop=found.undated)
    lines.append(f"  affected resting only on undated evidence: {int(found.undated.sum())}")
    lines.append(_line("without them", measure(shape, without, draws)))
    healthy = variant(found.affected, drop=scored.out_week1)
    lines.append(
        _line(
            f"without players out in week 1 ({int(scored.out_week1.sum())})",
            measure(shape, healthy, draws),
        )
    )
    newest = variant(
        found.newest,
        out=found.july | shape.same_team(found.newest),
        drop=found.affected & ~found.newest,
    )
    lines.append(_line("newest injury report only", measure(shape, newest, draws)))
    named = variant(
        found.named,
        out=found.july | shape.same_team(found.named),
        drop=found.affected & ~found.named,
    )
    lines.append(_line("injuries with a named length only", measure(shape, named, draws)))
    back = variant(found.affected, out=found.july)
    lines.append(_line("same-team players back in comparison", measure(shape, back, draws)))
    late = variant(found.affected, scored.late / (projected * len(LATE_WEEKS) / 17))
    lines.append(_line("weeks 9-17 only", measure(shape, late, draws)))
    summed = variant(found.affected, scored.season, projected)
    lines.append(_line("ratio of summed points", measure(shape, summed, draws)))
    return lines


# ------------------------------------------------------------------------- the command


def describe(pool: Sequence[Player], found: Labels, news: News, unprojected: int) -> list[str]:
    """What can be said before any result is read."""
    shape = Shape.of(pool)
    blocked = found.july | shape.same_team(found.affected)
    by_position = ", ".join(f"{sum(p.position == q for p in pool)} {q}" for q in POSITIONS)
    keep = np.ones(len(pool))
    zero = np.zeros(len(pool))
    _, used, lost = effects(shape, zero, keep, found.affected, blocked, keep)
    teammates = shape.same_team(found.affected) & ~found.july
    lines = [
        f"pool: {len(pool)} players ({by_position}); {unprojected} without projected points",
        f"without a consensus rank: {', '.join(p.name for p in pool if p.rank is None) or 'none'}",
        f"affected: {int(found.affected.sum())} "
        f"({', '.join(f'{int(v.sum())} {k}' for k, v in found.kinds.items())}); "
        f"{int(used[0])} in the effect, {int(lost[0])} in dropped cells",
        "affected players: "
        + (", ".join(p.name for p, a in zip(pool, found.affected, strict=True) if a) or "none"),
        f"left out of the comparison: {int(teammates.sum())} same-team, "
        f"{int(found.july.sum())} for July news",
        f"left out for July news only because of an injury of unknown length: "
        f"{int(found.july_unknown.sum())}",
    ]
    for pos, cells in zip(POSITIONS, shape.cells, strict=True):
        for band, members in zip(BAND_NAMES, cells, strict=True):
            a = int(found.affected[members].sum())
            c = int((~found.affected & ~blocked)[members].sum())
            if a:
                joined = " (joined with other bands)" if c < MIN_COMPARISON else ""
                lines.append(f"  {pos} {band}: {a} affected, {c} comparison{joined}")
    for name, values in (
        ("named in an August item", [p.id in news.items_by_player for p in pool]),
        (
            "with an August event",
            [any(s.event.player_id == p.id for s in news.august) for p in pool],
        ),
    ):
        bands = ", ".join(
            f"{sum(v for p, v in zip(pool, values, strict=True) if p.band == i)} in {band}"
            for i, band in enumerate(BAND_NAMES)
        )
        lines.append(f"players {name}: {bands}")
    lines.append(
        f"events: {len(news.august)} August, {len(news.july)} July, "
        + ", ".join(f"{n} {reason}" for reason, n in news.dropped.items())
        + f"; {sum(s.event.confidence is Confidence.LOW for s in news.august)} August at low "
        "confidence (not counted)"
    )
    lines.append(f"items in the log stored after the cutoff (not used): {news.late_items}")
    return lines


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser], out: Path) -> None:
    cmd = commands.add_parser("score-2026", help="the early read on 2026, scored once")
    cmd.add_argument("--events", type=Path, nargs="+", required=True, help="events.json file(s)")
    cmd.add_argument("--events-sha256", nargs="+", help="one per events file, in order")
    cmd.add_argument("--out", type=Path, default=out, help="the evidence log")
    cmd.add_argument("--projections", type=Path, required=True, help="the saved 2026 projection")
    cmd.add_argument("--ranks", type=Path, required=True, help="db_fpecr.csv(.gz)")
    cmd.add_argument("--playerids", type=Path, required=True, help="db_playerids.csv")
    cmd.add_argument(
        "--collect-output", type=Path, nargs="+", default=[], help="what `news collect` printed"
    )
    what = cmd.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true", help="everything that needs no results")
    what.add_argument("--results", type=Path, metavar="DIR", help="weekly stats 2026-w01.json ...")


def _check_hashes(events: Sequence[Path], given: Sequence[str] | None, needed: bool) -> None:
    if given is None:
        if needed:
            raise ScoreError("--results needs --events-sha256")
        return
    if len(given) != len(events):
        raise ScoreError("give one --events-sha256 per events file")
    for path, expected in zip(events, given, strict=True):
        if sha256_of(path) != expected.strip().lower():
            raise ScoreError(f"{path.name} does not match its --events-sha256")


def _report(args: argparse.Namespace, today: date) -> Iterator[str]:
    scoring = args.results is not None
    _check_hashes(args.events, args.events_sha256, scoring)
    if scoring and today < SCORE_FROM:
        raise ScoreError(f"the plan scores on or after {SCORE_FROM}; today is {today}")
    pool, unprojected = load_pool(args.projections)
    ranks, days = load_ranks(args.ranks, args.playerids)
    pool = with_ranks(pool, ranks)
    news = load_news(args.events, args.out)
    found = labels(pool, news.august, news.july)
    yield f"{SCRIPT_VERSION}, sha256 {sha256_of(Path(__file__))}"
    for path in (*args.events, args.projections, args.ranks, args.playerids, *args.collect_output):
        yield f"input {path.name}: sha256 {sha256_of(path)}"
    yield f"evidence log head: {news.head}"
    yield "rank sheets: " + ", ".join(f"{p} {days[p]}" for p in POSITIONS)
    yield from describe(pool, found, news, unprojected)
    if args.collect_output:
        counts = filter_counts(args.collect_output)
        yield "old stories dropped by `news collect` (July and August): " + ", ".join(
            f"{reason}: {n}" for reason, n in counts.items()
        )
    else:
        yield "old stories dropped by `news collect`: not given (--collect-output)"
    if not scoring:
        yield "check only: no results file was opened"
        return
    weeks = load_weeks(args.results)
    for week in WEEKS:
        path = week_path(args.results, week)
        yield f"input {path.name}: sha256 {sha256_of(path)}"
    yield from score(pool, found, totals(pool, weeks))


def run(args: argparse.Namespace, now: Callable[[], datetime]) -> int:
    try:
        lines = list(_report(args, now().date()))
    except (
        ScoreError,
        EventError,
        EvidenceError,
        SnapshotError,
        OSError,
        ValueError,
    ) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    return 0
