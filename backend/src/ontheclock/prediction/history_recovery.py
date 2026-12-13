"""When a manager's first picks go against their history: does the prediction recover?

People change strategy between seasons. History only sets a manager's starting style
(:mod:`ontheclock.prediction.priors`), and every pick of the draft updates it, so a
manager who drafts differently this year should pull the prediction away from their
past within a few picks. This measures how fast, as a breakdown of the held-out history
check (:mod:`ontheclock.prediction.history_check`):

1. for every manager with history, score their **first two picks** twice: starting from
   the population shares, and from their history at the weights as they are (``all
   history x1``, the live weights; never the best variant, which was chosen on these
   same drafts). If history predicted those two picks worse, the manager's draft starts
   **against** their history; otherwise **with** it;
2. score that manager's **later picks** (from their third on) both ways, and report
   the log-loss gap (history minus none) by round band, for each group.

The group is chosen on picks one and two only and scored on the picks after them, so it
is not selected on the picks it is scored on. A gap that is positive in the first
bands and shrinks towards zero is the recovery; a gap that stays positive means history
keeps hurting a manager who changed strategy. Intervals resample whole drafts
(managers of one room are not independent).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.adp import AdpTable
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import spec_for, universe_for
from ontheclock.prediction.evaluate import bootstrap_interval
from ontheclock.prediction.models import MAX_SURPRISE, LogitMixture
from ontheclock.prediction.priors import PriorConfig, StyleEvidence, blend
from ontheclock.prediction.training import replay

Array = NDArray[np.float64]

GROUPS = ("against history", "with history")
JUDGED_PICKS = 2
"""A manager's first picks that decide their group (and are not scored)."""
BANDS: tuple[tuple[str, int, int], ...] = (
    ("rounds 3-4", 3, 4),
    ("rounds 5-8", 5, 8),
    ("rounds 9+", 9, 10_000),
)


def band_of(round_no: int) -> str | None:
    for name, low, high in BANDS:
        if low <= round_no <= high:
            return name
    return None


@dataclass
class _Cell:
    """One draft's picks in one group and band: summed -log p both ways, and how many."""

    history: float = 0.0
    none: float = 0.0
    picks: int = 0


@dataclass
class DraftRecovery:
    """What one held-out draft adds to the breakdown."""

    cells: dict[tuple[str, str], _Cell] = field(default_factory=dict)
    managers: dict[str, int] = field(default_factory=dict)


@dataclass
class _Team:
    history: Array
    none: Array
    judged: list[float] = field(default_factory=lambda: [0.0, 0.0])
    """Summed log p of the judged picks: (from history, from none)."""
    seen: int = 0
    group: str | None = None


def score_draft(
    model: LogitMixture,
    draft: CorpusDraft,
    table: AdpTable,
    team_evidence: dict[int, list[StyleEvidence]],
    prior: PriorConfig | None,
) -> DraftRecovery | None:
    """The breakdown's share of one draft; ``None`` without the live weights."""
    if prior is None:
        return None
    teams = {
        team: _Team(
            history=model.start(blend(model, items, draft.season, prior)[0]),
            none=model.start(None),
        )
        for team, items in team_evidence.items()
    }
    out = DraftRecovery()
    universe, spec = universe_for(draft, table), spec_for(draft)
    for step in replay(draft, universe, spec):
        team = teams.get(step.team)
        if team is None or step.pick.is_keeper or step.chosen < 0:
            continue
        per_style = model.component_log_probs(universe, step.state, step.team, step.pick.pick_no)
        seen = per_style[:, 0, step.chosen]
        log_h = max(float(np.logaddexp.reduce(seen + model.weights(team.history))), -MAX_SURPRISE)
        log_n = max(float(np.logaddexp.reduce(seen + model.weights(team.none))), -MAX_SURPRISE)
        _count(out, team, step.pick.round, log_h, log_n)
        known = step.pick.picked_by_known
        team.history = model.update(team.history, seen, account_known=known)
        team.none = model.update(team.none, seen, account_known=known)
    return out


def _count(out: DraftRecovery, team: _Team, round_no: int, log_h: float, log_n: float) -> None:
    team.seen += 1
    if team.seen <= JUDGED_PICKS:
        team.judged[0] += log_h
        team.judged[1] += log_n
        if team.seen == JUDGED_PICKS:
            team.group = GROUPS[0] if team.judged[0] < team.judged[1] else GROUPS[1]
            out.managers[team.group] = out.managers.get(team.group, 0) + 1
        return
    band = band_of(round_no)
    if team.group is None or band is None:  # pragma: no cover
        # Unreachable: a team is judged on its first two picks, so before round 3.
        return
    cell = out.cells.setdefault((team.group, band), _Cell())
    cell.history -= log_h
    cell.none -= log_n
    cell.picks += 1


def summarise(drafts: Sequence[DraftRecovery | None], seed: int = 0) -> dict[str, Any]:
    """Per group: managers, and per band the picks, both log-losses, the gap (history
    minus none) and its 95% interval over drafts. Empty without the live weights."""
    present = [d for d in drafts if d is not None]
    if not present:
        return {}
    out: dict[str, Any] = {}
    for g, group in enumerate(GROUPS):
        bands: dict[str, Any] = {}
        for b, (band, _, _) in enumerate(BANDS):
            cells = [d.cells[(group, band)] for d in present if (group, band) in d.cells]
            picks = np.asarray([c.picks for c in cells], dtype=float)
            if picks.sum() == 0:
                continue
            diff = np.asarray([c.history - c.none for c in cells])
            low, high = bootstrap_interval(diff, picks, picks, seed + 10 * g + b)
            history = sum(c.history for c in cells) / picks.sum()
            none = sum(c.none for c in cells) / picks.sum()
            bands[band] = {
                "picks": int(picks.sum()),
                "drafts": len(cells),
                "log_loss_history": history,
                "log_loss_none": none,
                "gap": history - none,
                "gap_ci95": [low, high],
            }
        out[group] = {"managers": sum(d.managers.get(group, 0) for d in present), "bands": bands}
    return out


def report_lines(recovery: dict[str, Any]) -> list[str]:
    """The breakdown as lines for the check's report ([] when it was not run)."""
    if not recovery:
        return []
    lines = [
        "",
        "Managers whose first two picks went against / with their history (weights x1),",
        "their later picks: log-loss with history minus without (negative = history helps)",
        f"{'group':<18} {'rounds':<11} {'picks':>7} {'gap':>9} {'95% interval':>20}",
    ]
    for group, data in recovery.items():
        lines.append(f"{group} ({data['managers']} managers)")
        for band, row in data["bands"].items():
            low, high = row["gap_ci95"]
            interval = (
                "n/a" if math.isnan(low) or math.isnan(high) else f"[{low:+.4f}, {high:+.4f}]"
            )
            lines.append(
                f"{'':<18} {band:<11} {row['picks']:>7} {row['gap']:>+9.4f} {interval:>20}"
            )
    return lines
