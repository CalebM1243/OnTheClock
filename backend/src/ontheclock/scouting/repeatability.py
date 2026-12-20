"""Which draft habits repeat from one season to the next? The check behind the
scouting report's "no pattern" label.

A scouting report that says "waits on QB" is advice only if the manager does it again.
This check measures it on the crawl corpus, where the same (hashed) manager often
drafts in the same league season after season:

1. every usable draft (finished, snake or linear, redraft or keeper, not a mock) is
   read once; for each team it keeps the measures of :mod:`.measures`, each **minus
   the mean of the other teams in the same draft** (a league where everybody waits on
   QB makes nobody a QB-waiter), and the team's share of picks per NFL team, centred
   the same way;
2. a draft is paired with the **same league's previous season**: a draft of the season
   before that holds at least half of its known managers (the corpus stores no link
   between a league's seasons; shared managers stand in for it, as in
   :mod:`ontheclock.prediction.history_check`). Each manager in both gives one pair;
3. per measure, the Pearson correlation of last season's centred value with this
   season's, over all pairs, with a 95% interval from resampling **league pairs**
   (managers of one league aren't independent).

**The bar was set before the first run** (issue #311): a measure is shown when its
correlation is at least :data:`MIN_R` and its interval's lower end is above zero.
Everything else is labelled "no pattern". Favourite NFL teams are scored the same way
over (pair, NFL team) cells.

Run it with ``python -m ontheclock.scouting.repeatability --corpus DIR --adp FILE``; it
prints the table that ``docs/SCOUTING.md`` and :data:`ontheclock.scouting.report.SHOWN`
come from. Nothing here is used live.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ontheclock.prediction.corpus import CorpusDraft, read_drafts
from ontheclock.prediction.dataset import AdpBook, DatasetConfig, is_usable
from ontheclock.scouting.measures import MEASURES, Measure, habit_measures, nfl_team_shares
from ontheclock.sessions.habits import ManagerDraft, manager_drafts

MIN_R = 0.3
"""The pre-set bar: a habit whose season-to-season correlation is below this is "no
pattern"."""
MIN_OTHERS = 3
"""A value is centred only against at least this many other teams of its draft."""
SAME_LEAGUE_SHARE = 0.5
BOOTSTRAP = 1000
TEAMS_KEY = "nfl_teams"
HISTORY_SEASONS = (1, 2)
"""Seasons of history the table is made for: one, and the average of two."""


@dataclass
class _Seen:
    """What one usable draft leaves behind: per account, centred values."""

    season: int
    week: str
    accounts: frozenset[str]
    values: dict[str, dict[str, float]]
    """Account -> measure key -> centred value (only measures the draft could say)."""
    teams: dict[str, dict[str, float]]
    """Account -> NFL team -> centred share of the account's picks."""


def _centred(raw: dict[str, float | None]) -> dict[str, float]:
    out: dict[str, float] = {}
    said = {k: v for k, v in raw.items() if v is not None}
    total = sum(said.values())
    for key, value in said.items():
        others = len(said) - 1
        if others >= MIN_OTHERS:
            out[key] = value - (total - value) / others
    return out


def summarise_draft(
    draft: CorpusDraft, book: AdpBook | None, measures: Sequence[Measure]
) -> _Seen | None:
    """One draft's centred values per account, or ``None`` if it can't be paired."""
    try:
        season = int(draft.season)
    except ValueError:
        return None
    sides: dict[str, ManagerDraft] = {}
    # The season's whole table: a habit is described, not predicted, so later weeks'
    # ADP is no leak here (and most books keep no weekly tables).
    whole_season = draft.model_copy(update={"start_week": None})
    for slot, side in manager_drafts(whole_season, book).items():
        account = draft.team_managers.get(slot)
        if account:
            sides[account] = side
    if len(sides) <= MIN_OTHERS:
        return None
    keeper_draft = any(side.kept for side in sides.values())
    values: dict[str, dict[str, float]] = defaultdict(dict)
    for measure in measures:
        if measure.keeper_only and not keeper_draft:
            continue
        for account, value in _centred({a: measure.read(s) for a, s in sides.items()}).items():
            values[account][measure.key] = value
    shares = {a: nfl_team_shares(s) for a, s in sides.items()}
    every_team = {t for share in shares.values() for t in share}
    teams: dict[str, dict[str, float]] = defaultdict(dict)
    for team in every_team:
        for account, value in _centred({a: s.get(team, 0.0) for a, s in shares.items()}).items():
            teams[account][team] = value
    return _Seen(season, draft.start_week or "", frozenset(sides), dict(values), dict(teams))


def _previous(seen: _Seen, earlier: Iterable[_Seen]) -> _Seen | None:
    """The same league's draft of the season before, if one is there."""
    best: tuple[int, str] | None = None
    found = None
    for draft in earlier:
        shared = len(seen.accounts & draft.accounts)
        if shared < SAME_LEAGUE_SHARE * len(seen.accounts):
            continue
        rank = (shared, draft.week)
        if best is None or rank > best:
            best, found = rank, draft
    return found


@dataclass
class Pairs:
    """Per measure: (last season, this season) centred values, with the league pair
    each came from."""

    xs: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    ys: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    groups: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    league_pairs: int = 0
    manager_pairs: int = 0

    def add(self, key: str, x: float, y: float, group: int) -> None:
        self.xs[key].append(x)
        self.ys[key].append(y)
        self.groups[key].append(group)


def _earlier_of(
    drafts: Sequence[_Seen], by_account: dict[str, list[int]], seen: _Seen
) -> _Seen | None:
    candidates = {
        index
        for account in seen.accounts
        for index in by_account[account]
        if drafts[index].season == seen.season - 1
    }
    return _previous(seen, (drafts[i] for i in sorted(candidates)))


def _mean(values: Sequence[dict[str, float]], key: str) -> float | None:
    said = [v[key] for v in values if key in v]
    return sum(said) / len(said) if len(said) == len(values) else None


def pair_up(drafts: Sequence[_Seen], seasons: int = 1) -> Pairs:
    """Pairs of the same manager in a league season and the ``seasons`` seasons of the
    same league before it (their values averaged), for managers in all of them."""
    by_account: dict[str, list[int]] = defaultdict(list)
    for index, seen in enumerate(drafts):
        for account in seen.accounts:
            by_account[account].append(index)
    pairs = Pairs()
    for seen in drafts:
        chain: list[_Seen] = []
        current = seen
        while len(chain) < seasons:
            before = _earlier_of(drafts, by_account, current)
            if before is None:
                break
            chain.append(before)
            current = before
        if len(chain) < seasons:
            continue
        group = pairs.league_pairs
        pairs.league_pairs += 1
        shared = set(seen.accounts)
        for before in chain:
            shared &= before.accounts
        for account in sorted(shared):
            pairs.manager_pairs += 1
            now = seen.values.get(account, {})
            then = [b.values.get(account, {}) for b in chain]
            for key in now:
                past = _mean(then, key)
                if past is not None:
                    pairs.add(key, past, now[key], group)
            now_teams = seen.teams.get(account, {})
            then_teams = [b.teams.get(account, {}) for b in chain]
            for team in now_teams:
                past = _mean(then_teams, team)
                if past is not None:
                    pairs.add(TEAMS_KEY, past, now_teams[team], group)
    return pairs


@dataclass(frozen=True)
class Row:
    key: str
    label: str
    pairs: int
    leagues: int
    r: float
    low: float
    high: float

    @property
    def shown(self) -> bool:
        return passes(self.r, self.low)


def passes(r: float, low: float) -> bool:
    """The pre-set bar (see the module's docstring)."""
    return not math.isnan(r) and r >= MIN_R and low > 0


def _pearson(x: np.ndarray, y: np.ndarray) -> float:
    if len(x) < 3 or x.std() == 0 or y.std() == 0:
        return math.nan
    return float(np.corrcoef(x, y)[0, 1])


def correlation(
    xs: Sequence[float], ys: Sequence[float], groups: Sequence[int], seed: int = 0
) -> tuple[float, float, float]:
    """Pearson r with a 95% interval from resampling groups."""
    x, y, g = np.asarray(xs, float), np.asarray(ys, float), np.asarray(groups)
    r = _pearson(x, y)
    if math.isnan(r):
        return (r, math.nan, math.nan)
    unique, inverse = np.unique(g, return_inverse=True)
    members = [np.flatnonzero(inverse == i) for i in range(len(unique))]
    rng = np.random.default_rng(seed)
    rs = []
    for _ in range(BOOTSTRAP):
        chosen = rng.integers(len(members), size=len(members))
        idx = np.concatenate([members[i] for i in chosen])
        sample = _pearson(x[idx], y[idx])
        if not math.isnan(sample):
            rs.append(sample)
    if not rs:
        return (r, math.nan, math.nan)
    low, high = np.percentile(rs, [2.5, 97.5])
    return (r, float(low), float(high))


def table(pairs: Pairs, measures: Sequence[Measure]) -> list[Row]:
    labels = {m.key: m.label for m in measures} | {TEAMS_KEY: "Favourite NFL teams (share)"}
    rows = []
    for key, label in labels.items():
        xs = pairs.xs.get(key, [])
        r, low, high = correlation(xs, pairs.ys.get(key, []), pairs.groups.get(key, []))
        leagues = len(set(pairs.groups.get(key, [])))
        rows.append(Row(key, label, len(xs), leagues, r, low, high))
    return rows


def format_table(rows: Sequence[Row]) -> list[str]:
    lines = [
        f"| Habit | r | 95% interval | Pairs | League pairs | Shown (r >= {MIN_R}, low > 0) |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        verdict = "yes" if row.shown else "no pattern"
        lines.append(
            f"| {row.label} | {row.r:.3f} | [{row.low:.3f}, {row.high:.3f}] | {row.pairs} "
            f"| {row.leagues} | {verdict} |"
        )
    return lines


def run(
    corpus: Path, book: AdpBook | None, max_drafts: int | None = None
) -> tuple[list[str], dict[int, list[Row]]]:
    """The printed tables, and the rows per number of history seasons."""
    measures = (*MEASURES, *habit_measures())
    config = DatasetConfig()
    started = time.monotonic()
    seen: list[_Seen] = []
    read = 0
    for draft in read_drafts(corpus):
        if max_drafts is not None and read >= max_drafts:
            break
        read += 1
        if not is_usable(draft, config):
            continue
        summary = summarise_draft(draft, book, measures)
        if summary is not None:
            seen.append(summary)
    seasons = sorted({s.season for s in seen})
    lines = [f"Drafts read {read}, usable {len(seen)} (seasons {seasons})"]
    by_history: dict[int, list[Row]] = {}
    for history in HISTORY_SEASONS:
        pairs = pair_up(seen, history)
        by_history[history] = table(pairs, measures)
        noun = "season" if history == 1 else "seasons (averaged)"
        lines += [
            "",
            f"History: {history} {noun}. League pairs {pairs.league_pairs}, "
            f"managers {pairs.manager_pairs}",
            "",
            *format_table(by_history[history]),
        ]
    lines.append(f"\n{time.monotonic() - started:.0f} s")
    return lines, by_history


def to_json(by_history: dict[int, list[Row]], source: str) -> dict[str, object]:
    """The file :mod:`ontheclock.scouting.report` reads (``repeatability.json``)."""
    return {
        "source": source,
        "min_r": MIN_R,
        "tables": {
            str(history): [
                {
                    "key": r.key,
                    "r": round(r.r, 4),
                    "low": round(r.low, 4),
                    "high": round(r.high, 4),
                    "pairs": r.pairs,
                    "leagues": r.leagues,
                }
                for r in rows
            ]
            for history, rows in by_history.items()
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "")
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--adp", type=Path, help="an adp.json of a model folder")
    parser.add_argument("--max-drafts", type=int)
    parser.add_argument("--json", type=Path, help="also write the table here")
    parser.add_argument("--source", default="", help="a note on the corpus, for --json")
    args = parser.parse_args(argv)
    book = None
    if args.adp is not None:
        book = AdpBook.from_dict(json.loads(args.adp.read_text(encoding="utf-8")))
    lines, by_history = run(args.corpus, book, args.max_drafts)
    for line in lines:
        print(line)
    if args.json is not None:
        text = json.dumps(to_json(by_history, args.source), indent=1)
        args.json.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
