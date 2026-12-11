"""How much do two sets of findings about the same players differ?

Judging is not exact: the same notes, judged twice, come back a little different.
Until that is measured, a finding of "3% more" cannot be told from no finding, and a
change of prompt cannot be told from the model's own variation (the second paid pilot
moved one player's role finding from 3% fewer points to 6% more, with new notes and
new prompts at once). This puts two research folders side by side. Judge the same
notes into each (copy a run's ``packs`` folder into an empty one and run again: the
notes are reused and only the judges are paid for) and the differences are the
judges' noise; anything a change of prompt is said to do has to be larger.

It reads two folders and calls nothing.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ontheclock.valuation.findings import SEASON_GAMES, Finding

NO_CHANGE: Mapping[str, float] = {
    "points_pct": 0.0,
    "games_expected": float(SEASON_GAMES),
    "spread_pct": 0.0,
    "upside_pct": 0.0,
}
"""What a finding that leaves an effect out amounts to, so that "nothing" against
"3% more" is a difference of 0.03 and not something uncountable."""
MEASURES = (*NO_CHANGE, "confidence")
SAME = 1e-9
MAX_LISTED = 40
"""Lines of differences in the printed comparison; the JSON has them all."""


@dataclass(frozen=True)
class Difference:
    player_id: str
    criterion: str
    measure: str
    first: float | None
    second: float | None

    @property
    def size(self) -> float:
        return abs(_amount(self.measure, self.first) - _amount(self.measure, self.second))


@dataclass(frozen=True)
class Spread:
    """How far apart one measure was over the findings both folders have."""

    differed: int
    mean: float
    """The mean absolute difference over all of them, those that agree included."""
    largest: float


@dataclass(frozen=True)
class Comparison:
    in_both: int
    only_first: tuple[tuple[str, str], ...]
    """(player, criterion) of findings the second folder does not have."""
    only_second: tuple[tuple[str, str], ...]
    identical: int
    """Findings alike in every measure."""
    spreads: dict[str, Spread]
    differences: tuple[Difference, ...]
    """Every measure that differs, the largest first within a measure."""


def _amount(measure: str, value: float | None) -> float:
    return NO_CHANGE.get(measure, 0.0) if value is None else value


def compare_findings(first: Iterable[Finding], second: Iterable[Finding]) -> Comparison:
    """Findings are matched by player and criterion. A folder that holds two for one
    pair is not a research folder; the later one read stands."""
    ours = {(one.player_id, one.criterion): one for one in first}
    theirs = {(one.player_id, one.criterion): one for one in second}
    shared = sorted(ours.keys() & theirs.keys())
    differences: list[Difference] = []
    identical = 0
    for key in shared:
        found = [
            Difference(*key, measure, getattr(ours[key], measure), getattr(theirs[key], measure))
            for measure in MEASURES
        ]
        found = [one for one in found if one.size > SAME]
        identical += not found
        differences.extend(found)
    spreads: dict[str, Spread] = {}
    for measure in MEASURES:
        sizes = [one.size for one in differences if one.measure == measure]
        spreads[measure] = Spread(
            differed=len(sizes),
            mean=sum(sizes) / len(shared) if shared else 0.0,
            largest=max(sizes, default=0.0),
        )
    differences.sort(key=lambda one: (MEASURES.index(one.measure), -one.size, one.player_id))
    return Comparison(
        in_both=len(shared),
        only_first=tuple(sorted(ours.keys() - theirs.keys())),
        only_second=tuple(sorted(theirs.keys() - ours.keys())),
        identical=identical,
        spreads=spreads,
        differences=tuple(differences),
    )


def _shown(measure: str, value: float | None) -> str:
    if value is None:
        return "none"
    if measure == "games_expected":
        return f"{value:g} games"
    if measure == "points_pct":
        return f"{value:+.0%}"
    return f"{value:.2f}" if measure == "confidence" else f"{value:.0%}"


def describe_comparison(found: Comparison, names: Mapping[str, str] | None = None) -> str:
    """The comparison as text. ``names`` maps player ids to names for the lines."""
    names = names or {}
    lines = [
        f"findings in both folders: {found.in_both} ({found.identical} alike in every number)",
        f"only in the first: {len(found.only_first)}; only in the second: {len(found.only_second)}",
    ]
    if not found.in_both:
        lines.append("nothing to compare: the folders share no finding")
        return "\n".join(lines)
    lines.append("how far apart, over the findings in both:")
    for measure, spread in found.spreads.items():
        unit = " games" if measure == "games_expected" else ""
        lines.append(
            f"  {measure:<15} differs in {spread.differed:>3}; mean difference "
            f"{spread.mean:.3f}{unit}, largest {spread.largest:.3f}{unit}"
        )
    if found.differences:
        lines.append("the differences (first folder, then second):")
    for one in found.differences[:MAX_LISTED]:
        who = names.get(one.player_id, one.player_id)
        lines.append(
            f"  {who}, {one.criterion}, {one.measure}: "
            f"{_shown(one.measure, one.first)} / {_shown(one.measure, one.second)}"
        )
    if len(found.differences) > MAX_LISTED:
        lines.append(f"  and {len(found.differences) - MAX_LISTED} more (--json has them all)")
    return "\n".join(lines)


__all__ = [
    "MAX_LISTED",
    "MEASURES",
    "NO_CHANGE",
    "Comparison",
    "Difference",
    "Spread",
    "compare_findings",
    "describe_comparison",
]
