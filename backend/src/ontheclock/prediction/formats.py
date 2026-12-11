"""Do other kinds of draft pick like the usual one?

A snowball crawl is not a random sample. The first real one came back with 30% of its
usable drafts being superflex boards of 23 rounds or more in leagues that call
themselves redraft. Before training on a group like that (or throwing it away), find out
whether it drafts the same players in the same order as the ordinary drafts of its
season and scoring format. If it does, it is more of the same data. If it does not (a
startup draft takes rookies rounds earlier and veterans rounds later), its drafts bend
the ADP and the models for everyone else, and it should be left out or given its own
tables.

The check needs nothing but the corpus:

* Drafts are grouped by season and scoring format (the ADP "cell" they would share), and
  inside a cell by league kind and board depth.
* The **reference** group of a cell is redraft with up to 16 rounds: the ordinary draft.
* Every other group's ADP is compared with the reference's, over the reference's top
  players (all of whom are drafted in every draft, so board depth itself changes
  nothing): the **gap** is the average difference in a player's ADP, in picks of a
  12-team draft.
* A gap means nothing without knowing what chance alone would give, so each row also
  shows the gap **expected by chance** for two samples of these sizes from the same kind
  of draft (from the spread of each player's draft position), and each cell shows the
  gap between two random halves of the reference itself, which is chance and nothing
  else.
* The players that differ most are listed by name: whether a gap is "rookies up,
  veterans down" is something a person sees at a glance and a number does not say.

Nothing here decides anything. It prints what is needed to decide.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field

import numpy as np
from scipy import stats

from ontheclock.domain.enums import LeagueKind, Position
from ontheclock.prediction.adp import AdpAccumulator, AdpTable
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import DatasetConfig, hash_uniform, left_out_reason

REFERENCE_KIND = LeagueKind.REDRAFT
SHALLOW, MEDIUM, DEEP = "up to 16 rounds", "17-22 rounds", "23+ rounds"
HALVES = "two random halves of the reference (chance only)"


def rounds_bucket(rounds: int) -> str:
    """Redraft boards are mostly 14 to 16 rounds; much deeper ones are best ball, deep
    keeper leagues, or dynasty startups that got through."""
    if rounds <= 16:
        return SHALLOW
    return MEDIUM if rounds <= 22 else DEEP


def group_label(draft: CorpusDraft) -> str:
    return f"{draft.league_kind.value}, {rounds_bucket(draft.rounds)}"


REFERENCE = f"{REFERENCE_KIND.value}, {SHALLOW}"


@dataclass(frozen=True)
class FormatCheckConfig:
    dataset: DatasetConfig = field(default_factory=DatasetConfig)
    top_players: int = 100
    """Compared over the reference's first this-many players by ADP."""
    min_reference_drafts: int = 60
    min_group_drafts: int = 30
    movers: int = 6

    def __post_init__(self) -> None:
        if self.top_players < 10:
            raise ValueError("top_players must be >= 10")
        if self.min_reference_drafts < 2 or self.min_group_drafts < 1:
            raise ValueError("need min_reference_drafts >= 2 and min_group_drafts >= 1")
        if self.movers < 0:
            raise ValueError("movers must be >= 0")


@dataclass(frozen=True)
class Mover:
    name: str
    position: Position | None
    reference_adp: float
    group_adp: float

    @property
    def change(self) -> float:
        """Negative: the group takes the player earlier than the reference does."""
        return self.group_adp - self.reference_adp


@dataclass(frozen=True)
class GroupCheck:
    label: str
    drafts: int
    players: int
    """How many of the reference's top players the group drafted at all."""
    gap: float
    chance_gap: float
    rank_correlation: float
    movers: tuple[Mover, ...] = ()

    @property
    def times_chance(self) -> float:
        return self.gap / self.chance_gap if self.chance_gap > 0 else math.inf


@dataclass(frozen=True)
class CellCheck:
    key: str
    """Season and scoring format, e.g. ``2026/ppr-sf``."""
    reference_drafts: int
    halves: GroupCheck
    groups: tuple[GroupCheck, ...]


@dataclass(frozen=True)
class FormatCheck:
    config: FormatCheckConfig
    cells: tuple[CellCheck, ...]
    skipped: tuple[str, ...]
    """Cells and groups too small to say anything about, with the reason."""

    def report(self) -> str:
        top = self.config.top_players
        lines = [
            "Do other kinds of draft pick like the usual one?",
            f"Each group's ADP for the top {top} players is compared with the reference group",
            f"({REFERENCE}) of the same season and scoring format.",
            "  gap        average difference in a player's ADP, in picks of a 12-team draft",
            "  by chance  the gap two samples of these sizes from the same kind of draft show",
            "  x chance   gap / by chance (about 1 = no real difference)",
            "  rank       rank correlation of the two ADP orders (1 = same order)",
            "A group with a gap of a few picks is more of the same. A group far above that,",
            "with young players earlier and veterans later, is a different kind of draft.",
        ]
        header = (
            f"  {'group':<50}{'drafts':>7}{'gap':>7}{'by chance':>11}{'x chance':>10}{'rank':>7}"
        )
        for cell in self.cells:
            lines += ["", f"{cell.key}: reference has {cell.reference_drafts} drafts", header]
            for group in (cell.halves, *cell.groups):
                lines.append(
                    f"  {group.label:<50}{group.drafts:>7}{group.gap:>7.1f}"
                    f"{group.chance_gap:>11.1f}{group.times_chance:>10.1f}"
                    f"{group.rank_correlation:>7.2f}"
                )
                if group.movers:
                    moved = "; ".join(
                        f"{m.name} ({m.position.value if m.position else '?'}) "
                        f"{m.reference_adp:.0f} to {m.group_adp:.0f}"
                        for m in group.movers
                    )
                    lines.append(f"      differs most: {moved}")
        if not self.cells:
            lines += ["", "No season and scoring format has a large enough reference group."]
        if self.skipped:
            lines += ["", "Not compared:"]
            lines += [f"  {note}" for note in self.skipped]
        return "\n".join(lines)


def compare(
    reference: AdpTable, group: AdpTable, label: str, *, top: int, movers: int
) -> GroupCheck:
    """How far ``group``'s ADP is from ``reference``'s, over the reference's top
    players. A player the group never drafted is left out of the averages (and shows in
    ``players`` being below ``top``)."""
    theirs = {entry.player_id: entry for entry in group.entries}
    pairs = [(e, theirs[e.player_id]) for e in reference.entries[:top] if e.player_id in theirs]
    if len(pairs) < 3 or reference.drafts == 0 or group.drafts == 0:
        return GroupCheck(label, group.drafts, len(pairs), math.nan, math.nan, math.nan)
    ours = np.array([a.adp for a, _ in pairs])
    other = np.array([b.adp for _, b in pairs])
    # What two samples of the same population would show: each mean has its own
    # standard error, and the mean absolute value of a normal difference is
    # sqrt(2 / pi) of its standard deviation.
    error = np.sqrt(
        np.array([a.sd**2 for a, _ in pairs]) / reference.drafts
        + np.array([b.sd**2 for _, b in pairs]) / group.drafts
    )
    difference = other - ours
    correlation = float(stats.spearmanr(ours, other).statistic)
    order = np.argsort(-np.abs(difference), kind="stable")[:movers]
    moved = tuple(
        Mover(
            name=pairs[i][0].name or pairs[i][0].player_id,
            position=pairs[i][0].position,
            reference_adp=float(ours[i]),
            group_adp=float(other[i]),
        )
        for i in order
    )
    return GroupCheck(
        label=label,
        drafts=group.drafts,
        players=len(pairs),
        gap=float(np.mean(np.abs(difference))),
        chance_gap=float(np.mean(error) * math.sqrt(2 / math.pi)),
        rank_correlation=correlation,
        movers=moved,
    )


def run_format_check(
    drafts: Iterable[CorpusDraft], config: FormatCheckConfig | None = None
) -> FormatCheck:
    """One pass over ``drafts``; memory is one ADP accumulator per group."""
    config = config or FormatCheckConfig()
    groups: dict[str, dict[str, AdpAccumulator]] = {}
    halves: dict[str, tuple[AdpAccumulator, AdpAccumulator]] = {}
    for draft in drafts:
        if left_out_reason(draft, config.dataset) is not None:
            continue
        cell = f"{draft.season}/{draft.scoring_bucket}"
        label = group_label(draft)
        groups.setdefault(cell, {}).setdefault(label, AdpAccumulator(label)).add(draft)
        if label == REFERENCE:
            pair = halves.setdefault(cell, (AdpAccumulator(), AdpAccumulator()))
            pair[hash_uniform(draft, "format-check") < 0.5].add(draft)

    cells: list[CellCheck] = []
    skipped: list[str] = []
    for cell in sorted(groups):
        by_label = groups[cell]
        reference = by_label.get(REFERENCE)
        others = {label: acc for label, acc in by_label.items() if label != REFERENCE}
        have = reference.drafts if reference is not None else 0
        if reference is None or have < config.min_reference_drafts:
            waiting = sum(acc.drafts for acc in others.values())
            skipped.append(
                f"{cell}: the reference group has {have} drafts (needs "
                f"{config.min_reference_drafts}); {waiting} drafts of other groups"
            )
            continue
        table = reference.table(min_share=0.0)
        first, second = (half.table(min_share=0.0) for half in halves[cell])
        checks: list[GroupCheck] = []
        for label in sorted(others):
            acc = others[label]
            if acc.drafts < config.min_group_drafts:
                skipped.append(
                    f"{cell}: {label} has {acc.drafts} drafts (needs {config.min_group_drafts})"
                )
                continue
            checks.append(
                compare(
                    table,
                    acc.table(min_share=0.0),
                    label,
                    top=config.top_players,
                    movers=config.movers,
                )
            )
        cells.append(
            CellCheck(
                key=cell,
                reference_drafts=have,
                # Half against half, over the whole reference's top players.
                halves=compare(
                    _top_of(table, first), second, HALVES, top=config.top_players, movers=0
                ),
                groups=tuple(checks),
            )
        )
    return FormatCheck(config=config, cells=tuple(cells), skipped=tuple(skipped))


def _top_of(whole: AdpTable, half: AdpTable) -> AdpTable:
    """``half``'s entries in the order of ``whole``, so both halves are compared over
    the same players as every other group is."""
    mine = {entry.player_id: entry for entry in half.entries}
    entries = tuple(mine[e.player_id] for e in whole.entries if e.player_id in mine)
    return AdpTable(key=half.key, drafts=half.drafts, entries=entries)
