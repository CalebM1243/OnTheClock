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
* **Like weeks are compared with like weeks.** ADP moves through the year with every
  injury and depth-chart report, and groups are not drafted at the same time (deep
  leagues tend to draft in spring, ordinary ones in late August). Compared over a whole
  season, a group drafted before a star's injury looks like a different kind of draft
  when it is only an earlier one. Training is not fooled by that, since its ADP goes
  week by week, and the check must not be either. So each week's group drafts are
  compared with the reference drafts of the same week, and the weeks are averaged by how
  many of the group's drafts they hold. Weeks in which the reference has too few drafts
  are left out, and each row says how many of the group's drafts were compared. The
  whole-season gap is printed beside it: where the two differ, timing is the reason.
* A gap means nothing without knowing what chance alone would give, so each row also
  shows the gap **expected by chance** for samples of these sizes from the same kind of
  draft (from the spread of each player's draft position within a week), and each cell
  shows the gap between two random halves of the reference itself, measured the same
  way, which is chance and nothing else.
* Drafts with kept players are left out, as they are from training's ADP: with stars off
  the board everyone else goes earlier, which would read as a different kind of draft.
* The players that differ most are listed by name: whether a gap is "rookies up,
  veterans down" is something a person sees at a glance and a number does not say.

Nothing here decides anything. It prints what is needed to decide.
"""

from __future__ import annotations

import dataclasses
import itertools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from ontheclock.domain.enums import LeagueKind, Position
from ontheclock.prediction.adp import AdpAccumulator, AdpEntry, AdpTable
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import DatasetConfig, hash_uniform, left_out_reason

REFERENCE_KIND = LeagueKind.REDRAFT
SHALLOW, MEDIUM, DEEP = "up to 16 rounds", "17-22 rounds", "23+ rounds"
HALVES = "two random halves of the reference (chance only)"
UNDATED = "no date"
"""Drafts with no start week are compared with each other, as if they shared one."""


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
    dataset: DatasetConfig = field(default_factory=lambda: DatasetConfig(max_rounds=None))
    """No limit on board depth: deep boards are what this check is there to judge."""
    top_players: int = 100
    """Compared over the reference's first this-many players by ADP."""
    min_reference_drafts: int = 60
    min_group_drafts: int = 30
    """Counted in the weeks that can be compared."""
    min_week_drafts: int = 5
    """A week is compared only if the reference has this many drafts in it."""
    movers: int = 6

    def __post_init__(self) -> None:
        if self.top_players < 10:
            raise ValueError("top_players must be >= 10")
        if self.min_reference_drafts < 2 or self.min_group_drafts < 1:
            raise ValueError("need min_reference_drafts >= 2 and min_group_drafts >= 1")
        if self.min_week_drafts < 1:
            raise ValueError("min_week_drafts must be >= 1")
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
    compared: int = 0
    """The group's drafts in weeks the reference covers; the numbers come from these."""
    weeks: int = 0
    season_gap: float = math.nan
    """The gap over the whole season with no regard for when drafts were held. Much
    larger than ``gap``: the group was drafted at a different time of year."""
    span: tuple[str, str, str] | None = None
    """First week, the week by which half the group had drafted, last week."""

    @property
    def times_chance(self) -> float:
        if math.isnan(self.gap) or math.isnan(self.chance_gap):
            return math.nan
        return self.gap / self.chance_gap if self.chance_gap > 0 else math.inf


@dataclass(frozen=True)
class CellCheck:
    key: str
    """Season and scoring format, e.g. ``2026/ppr-sf``."""
    reference_drafts: int
    halves: GroupCheck
    groups: tuple[GroupCheck, ...]
    reference_span: tuple[str, str, str] | None = None
    """When the reference drafted: first week, half of them by, last week."""


@dataclass(frozen=True)
class FormatCheck:
    config: FormatCheckConfig
    cells: tuple[CellCheck, ...]
    skipped: tuple[str, ...]
    """Cells and groups too small to say anything about, with the reason."""
    kept_player_drafts: int = 0
    """Drafts left out because they had kept players."""

    def report(self) -> str:
        top = self.config.top_players
        lines = [
            "Do other kinds of draft pick like the usual one?",
            f"Each group's ADP for the top {top} players is compared with the reference group",
            f"({REFERENCE}) of the same season and scoring format,",
            "week by week: a group's drafts are compared with the reference drafts of the same",
            "week, so that drafting earlier or later in the year does not count as a difference.",
            "  drafts     the group's drafts, and how many fall in weeks the reference covers",
            "  gap        average difference in a player's ADP, in picks of a 12-team draft",
            "  by chance  the gap samples of these sizes from the same kind of draft show",
            "  x chance   gap / by chance (about 1 = no real difference)",
            "  rank       rank correlation of the two ADP orders (1 = same order)",
            "  season     the gap over the whole season, timing ignored (for comparison)",
            "A group with a gap of a few picks is more of the same. A group far above that,",
            "with young players earlier and veterans later, is a different kind of draft.",
        ]
        header = (
            f"  {'group':<49}{'drafts':>11}{'gap':>6}{'by chance':>10}{'x chance':>9}"
            f"{'rank':>6}{'season':>7}"
        )
        for cell in self.cells:
            when = ""
            if cell.reference_span is not None:
                first, half, last = cell.reference_span
                when = f", drafted {first} to {last}, half of them by {half}"
            lines += [
                "",
                f"{cell.key}: reference has {cell.reference_drafts} drafts{when}",
                header,
            ]
            for group in (cell.halves, *cell.groups):
                counts = f"{group.compared}/{group.drafts}"
                lines.append(
                    f"  {group.label:<49}{counts:>11}{group.gap:>6.1f}"
                    f"{group.chance_gap:>10.1f}{group.times_chance:>9.1f}"
                    f"{group.rank_correlation:>6.2f}{group.season_gap:>7.1f}"
                )
                if group.span is not None and group.label != HALVES:
                    first, half, last = group.span
                    lines.append(
                        f"      drafted {first} to {last}, half of them by {half}; "
                        f"{group.weeks} weeks compared"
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
        if self.skipped or self.kept_player_drafts:
            lines += ["", "Not compared:"]
            lines += [f"  {note}" for note in self.skipped]
        if self.kept_player_drafts:
            lines.append(
                f"  {self.kept_player_drafts} drafts with kept players (training takes no ADP "
                "from them either)"
            )
        return "\n".join(lines)


def compare(
    reference: AdpTable, group: AdpTable, label: str, *, top: int, movers: int
) -> GroupCheck:
    """How far ``group``'s ADP is from ``reference``'s, over the reference's top
    players. A player the group never drafted is left out of the averages (and shows in
    ``players`` being below ``top``)."""
    from scipy import stats  # 23 MB of memory: only for this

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


_Weeks = dict[str, AdpAccumulator]
"""One group's drafts, by start week."""


@dataclass(frozen=True)
class _Week:
    drafts: int
    entries: Mapping[str, AdpEntry]


def _by_week(weeks: Mapping[str, AdpAccumulator]) -> dict[str, _Week]:
    return {
        week: _Week(acc.drafts, {e.player_id: e for e in acc.table(min_share=0.0).entries})
        for week, acc in weeks.items()
    }


def _span(weeks: Mapping[str, _Week]) -> tuple[str, str, str] | None:
    dated = sorted((week, w.drafts) for week, w in weeks.items() if week != UNDATED)
    if not dated:
        return None
    total = sum(n for _, n in dated)
    running = itertools.accumulate(n for _, n in dated)
    half = next(week for (week, _), seen in zip(dated, running, strict=True) if 2 * seen >= total)
    return dated[0][0], half, dated[-1][0]


def _pooled_sd(parts: Sequence[tuple[int, float]], fallback: float) -> float:
    """A player's spread of draft position inside a week, from every week's own spread
    (``parts``: drafts and standard deviation per week). Weeks of one draft say nothing
    about spread; if all are like that, the whole-season spread stands in."""
    freedom = sum(n for n, _ in parts) - len(parts)
    if freedom <= 0:
        return fallback
    return math.sqrt(sum(n * sd * sd for n, sd in parts) / freedom)


def compare_same_weeks(
    reference: Mapping[str, _Week],
    group: Mapping[str, _Week],
    top: Sequence[AdpEntry],
    label: str,
    *,
    min_week_drafts: int,
    movers: int,
) -> GroupCheck:
    """How far the group's ADP is from the reference's when each week's group drafts
    are compared with the same week's reference drafts, over the players in ``top``.

    Per player: the difference in every shared week, averaged by the group's drafts in
    that week. So the answer is "the group against reference drafts held when the group
    drafted". A player missing from either side in a week is left out of that week.
    """
    from scipy import stats  # 23 MB of memory: only for this

    total = sum(week.drafts for week in group.values())
    weeks = sorted(
        week for week in group if week in reference and reference[week].drafts >= min_week_drafts
    )
    compared = sum(group[week].drafts for week in weeks)
    rows: list[tuple[AdpEntry, float, float, float]] = []
    for entry in top:
        player = entry.player_id
        used = [
            (group[week], reference[week])
            for week in weeks
            if player in group[week].entries and player in reference[week].entries
        ]
        if not used:
            continue
        weight = sum(g.drafts for g, _ in used)
        ours = sum(g.drafts * r.entries[player].adp for g, r in used) / weight
        theirs = sum(g.drafts * g.entries[player].adp for g, _ in used) / weight
        sd_group = _pooled_sd([(g.drafts, g.entries[player].sd) for g, _ in used], entry.sd)
        sd_reference = _pooled_sd([(r.drafts, r.entries[player].sd) for _, r in used], entry.sd)
        # Each week's difference has the error of two means; the weeks are independent.
        variance = sum(
            (g.drafts / weight) ** 2 * (sd_group**2 / g.drafts + sd_reference**2 / r.drafts)
            for g, r in used
        )
        rows.append((entry, ours, theirs, math.sqrt(variance)))
    span = _span(group)
    if len(rows) < 3:
        return GroupCheck(
            label, total, len(rows), math.nan, math.nan, math.nan,
            compared=compared, weeks=len(weeks), span=span,
        )  # fmt: skip
    ours_all = np.array([row[1] for row in rows])
    theirs_all = np.array([row[2] for row in rows])
    difference = theirs_all - ours_all
    order = np.argsort(-np.abs(difference), kind="stable")[:movers]
    moved = tuple(
        Mover(
            name=rows[i][0].name or rows[i][0].player_id,
            position=rows[i][0].position,
            reference_adp=float(ours_all[i]),
            group_adp=float(theirs_all[i]),
        )
        for i in order
    )
    return GroupCheck(
        label=label,
        drafts=total,
        players=len(rows),
        gap=float(np.mean(np.abs(difference))),
        # The mean absolute value of a normal difference is sqrt(2 / pi) of its sd.
        chance_gap=float(np.mean([row[3] for row in rows]) * math.sqrt(2 / math.pi)),
        rank_correlation=float(stats.spearmanr(ours_all, theirs_all).statistic),
        movers=moved,
        compared=compared,
        weeks=len(weeks),
        span=span,
    )


def _whole(weeks: Mapping[str, AdpAccumulator], key: str = "") -> AdpAccumulator:
    whole = AdpAccumulator(key)
    for acc in weeks.values():
        whole.absorb(acc)
    return whole


def run_format_check(
    drafts: Iterable[CorpusDraft], config: FormatCheckConfig | None = None
) -> FormatCheck:
    """One pass over ``drafts``; memory is one ADP accumulator per group and week."""
    config = config or FormatCheckConfig()
    groups: dict[str, dict[str, _Weeks]] = {}
    halves: dict[str, tuple[_Weeks, _Weeks]] = {}
    kept = 0
    for draft in drafts:
        if left_out_reason(draft, config.dataset) is not None:
            continue
        if any(pick.is_keeper for pick in draft.picks):
            kept += 1
            continue
        cell = f"{draft.season}/{draft.scoring_bucket}"
        label = group_label(draft)
        week = draft.start_week or UNDATED
        by_week = groups.setdefault(cell, {}).setdefault(label, {})
        by_week.setdefault(week, AdpAccumulator()).add(draft)
        if label == REFERENCE:
            pair = halves.setdefault(cell, ({}, {}))
            half = pair[hash_uniform(draft, "format-check") < 0.5]
            half.setdefault(week, AdpAccumulator()).add(draft)

    cells: list[CellCheck] = []
    skipped: list[str] = []
    for cell in sorted(groups):
        by_label = groups[cell]
        others = {label: weeks for label, weeks in by_label.items() if label != REFERENCE}
        reference = _whole(by_label.get(REFERENCE, {}))
        have = reference.drafts
        if have < config.min_reference_drafts:
            waiting = sum(acc.drafts for weeks in others.values() for acc in weeks.values())
            skipped.append(
                f"{cell}: the reference group has {have} drafts (needs "
                f"{config.min_reference_drafts}); {waiting} drafts of other groups"
            )
            continue
        table = reference.table(min_share=0.0)
        top = table.entries[: config.top_players]
        reference_weeks = _by_week(by_label[REFERENCE])
        checks: list[GroupCheck] = []
        for label in sorted(others):
            whole = _whole(others[label])
            if whole.drafts < config.min_group_drafts:
                skipped.append(
                    f"{cell}: {label} has {whole.drafts} drafts (needs {config.min_group_drafts})"
                )
                continue
            check = compare_same_weeks(
                reference_weeks,
                _by_week(others[label]),
                top,
                label,
                min_week_drafts=config.min_week_drafts,
                movers=config.movers,
            )
            if check.compared < config.min_group_drafts:
                skipped.append(
                    f"{cell}: {label} has {check.compared} of its {whole.drafts} drafts in "
                    f"weeks the reference covers (needs {config.min_group_drafts})"
                )
                continue
            season = compare(
                table, whole.table(min_share=0.0), label, top=config.top_players, movers=0
            )
            checks.append(dataclasses.replace(check, season_gap=season.gap))
        first, second = halves[cell]
        # Half against half, over the whole reference's top players, the same way.
        chance = compare_same_weeks(
            _by_week(second),
            _by_week(first),
            top,
            HALVES,
            # Each half has half the drafts of a week.
            min_week_drafts=max(1, config.min_week_drafts // 2),
            movers=0,
        )
        season = compare(
            _top_of(table, _whole(first).table(min_share=0.0)),
            _whole(second).table(min_share=0.0),
            HALVES,
            top=config.top_players,
            movers=0,
        )
        cells.append(
            CellCheck(
                key=cell,
                reference_drafts=have,
                halves=dataclasses.replace(chance, season_gap=season.gap),
                groups=tuple(checks),
                reference_span=_span(reference_weeks),
            )
        )
    return FormatCheck(
        config=config, cells=tuple(cells), skipped=tuple(skipped), kept_player_drafts=kept
    )


def _top_of(whole: AdpTable, half: AdpTable) -> AdpTable:
    """``half``'s entries in the order of ``whole``, so both halves are compared over
    the same players as every other group is."""
    mine = {entry.player_id: entry for entry in half.entries}
    entries = tuple(mine[e.player_id] for e in whole.entries if e.player_id in mine)
    return AdpTable(key=half.key, drafts=half.drafts, entries=entries)
