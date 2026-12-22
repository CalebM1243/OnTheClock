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

With a **baseline** (other weights fixed in advance, such as the previous live
weights), each later pick is also scored from it, and each band says how the weights as
they are compare with it (``gap_vs_baseline``): whether stronger weights hold a manager
who changed strategy back longer than the old ones did. The groups stay as above.

The group is chosen on picks one and two only and scored on the picks after them, so it
is not selected on the picks it is scored on. A gap that is positive in the first
bands and shrinks towards zero is the recovery; a gap that stays positive means history
keeps hurting a manager who changed strategy. Intervals resample whole drafts
(managers of one room are not independent).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.adp import AdpTable
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import spec_for, universe_for
from ontheclock.prediction.evaluate import bootstrap_interval
from ontheclock.prediction.models import MAX_SURPRISE, LogitMixture
from ontheclock.prediction.priors import PriorConfig, StyleEvidence, blend, from_league
from ontheclock.prediction.room import (
    Apart,
    corpus_features,
    shared_belief,
    sharing,
    stand_apart,
)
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
    baseline: float = 0.0
    picks: int = 0


@dataclass
class DraftRecovery:
    """What one held-out draft adds to the breakdown."""

    cells: dict[tuple[str, str], _Cell] = field(default_factory=dict)
    managers: dict[str, int] = field(default_factory=dict)
    with_baseline: bool = False


@dataclass
class _Team:
    history: Array
    none: Array
    baseline: Array | None = None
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
    baseline: PriorConfig | None = None,
) -> DraftRecovery | None:
    """The breakdown's share of one draft; ``None`` without the live weights."""
    if prior is None:
        return None
    universe, spec = universe_for(draft, table), spec_for(draft)
    teams, starts = _teams(model, draft, spec.teams, team_evidence, prior, baseline)
    nones = starts["none"]
    apart = {
        "history": apart_for(model, draft.season, starts["history"], nones, team_evidence, prior),
        "baseline": apart_for(
            model, draft.season, starts.get("baseline", {}), nones, team_evidence, baseline
        ),
    }
    out = DraftRecovery(with_baseline=baseline is not None)
    for step in replay(draft, universe, spec):
        team = teams.get(step.team)
        if team is None or step.pick.is_keeper or step.chosen < 0:
            continue
        per_style = model.component_log_probs(universe, step.state, step.team, step.pick.pick_no)
        seen = per_style[:, 0, step.chosen]
        known = step.pick.picked_by_known
        if step.team in team_evidence:
            log_h, log_n, log_b = (
                _log_p(model, teams, starts, step.team, kind, seen, apart.get(kind))
                if getattr(team, kind) is not None
                else 0.0
                for kind in _KINDS
            )
            _count(out, team, step.pick.round, (log_h, log_n, log_b))
        if team.baseline is not None:
            team.baseline = model.update(team.baseline, seen, account_known=known)
        team.history = model.update(team.history, seen, account_known=known)
        team.none = model.update(team.none, seen, account_known=known)
    return out


_KINDS = ("history", "none", "baseline")


def apart_for(
    model: LogitMixture,
    season: str,
    starts: Mapping[int, Array],
    nones: Mapping[int, Array],
    team_evidence: Mapping[int, Sequence[StyleEvidence]],
    prior: PriorConfig | None,
) -> dict[int, Apart]:
    """How the teams with past drafts stand apart from the room under ``prior``
    (:func:`~ontheclock.prediction.room.stand_apart`): nothing without a rule, or with
    one that only moves the team's own start. ``nones``: every team's start without
    history."""
    if prior is None or not prior.apart or not starts:
        return {}
    league = {t for t, items in team_evidence.items() if from_league(items, season, prior)}
    return stand_apart(model, starts, {t: nones[t] for t in team_evidence}, league)


def _teams(
    model: LogitMixture,
    draft: CorpusDraft,
    count: int,
    team_evidence: dict[int, list[StyleEvidence]],
    prior: PriorConfig,
    baseline: PriorConfig | None,
) -> tuple[dict[int, _Team], dict[str, dict[int, Array]]]:
    """Every team that is followed (with sharing, all of them: the others' beliefs
    count) and where each kind of its belief starts."""
    features = corpus_features(draft)
    teams: dict[int, _Team] = {}
    for t in range(count) if sharing(model) else list(team_evidence):
        items = team_evidence.get(t)
        none = model.start(
            empty_seat=items is None and draft.team_managers.get(t + 1) is None,
            format_features=features,
        )
        history = baseline_start = none
        if items is not None:
            history = model.start(blend(model, items, draft.season, prior)[0])
            if baseline is not None:
                baseline_start = model.start(blend(model, items, draft.season, baseline)[0])
        teams[t] = _Team(
            history=history,
            none=none,
            baseline=None if baseline is None else baseline_start,
        )
    starts = {
        kind: {t: getattr(team, kind) for t, team in teams.items()}
        for kind in _KINDS
        if baseline is not None or kind != "baseline"
    }
    return teams, starts


def _log_p(
    model: LogitMixture,
    teams: dict[int, _Team],
    starts: dict[str, dict[int, Array]],
    team: int,
    kind: str,
    seen: Array,
    apart: Mapping[int, Apart] | None = None,
) -> float:
    """The log-probability of the pick made, from one kind of belief."""
    beliefs = {t: getattr(state, kind) for t, state in teams.items()}
    shared = shared_belief(model, beliefs, starts[kind], team, apart)
    return max(float(np.logaddexp.reduce(seen + model.weights(shared))), -MAX_SURPRISE)


def _count(
    out: DraftRecovery, team: _Team, round_no: int, logs: tuple[float, float, float]
) -> None:
    """``logs``: log p of the pick from history, from none, and from the baseline."""
    log_h, log_n, log_b = logs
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
    cell.baseline -= log_b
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
            if all(d.with_baseline for d in present):
                bands[band].update(_vs_baseline(cells, picks, seed + 500 + 10 * g + b))
        out[group] = {"managers": sum(d.managers.get(group, 0) for d in present), "bands": bands}
    return out


def _vs_baseline(cells: Sequence[_Cell], picks: NDArray[np.float64], seed: int) -> dict[str, Any]:
    diff = np.asarray([c.history - c.baseline for c in cells])
    low, high = bootstrap_interval(diff, picks, picks, seed)
    return {
        "log_loss_baseline": sum(c.baseline for c in cells) / picks.sum(),
        "gap_vs_baseline": float(diff.sum() / picks.sum()),
        "gap_vs_baseline_ci95": [low, high],
    }


def _interval(low: float, high: float) -> str:
    return "n/a" if math.isnan(low) or math.isnan(high) else f"[{low:+.4f}, {high:+.4f}]"


def report_lines(recovery: dict[str, Any]) -> list[str]:
    """The breakdown as lines for the check's report ([] when it was not run)."""
    if not recovery:
        return []
    baseline = any(
        "gap_vs_baseline" in row for data in recovery.values() for row in data["bands"].values()
    )
    header = f"{'group':<18} {'rounds':<11} {'picks':>7} {'gap':>9} {'95% interval':>20}"
    lines = [
        "",
        "Managers whose first two picks went against / with their history (weights x1),",
        "their later picks: log-loss with history minus without (negative = history helps)",
    ]
    if baseline:
        lines.append("and, last two columns, the weights x1 minus the baseline weights")
        header += f" {'vs base':>9} {'95% interval':>20}"
    lines.append(header)
    for group, data in recovery.items():
        lines.append(f"{group} ({data['managers']} managers)")
        for band, row in data["bands"].items():
            line = (
                f"{'':<18} {band:<11} {row['picks']:>7} {row['gap']:>+9.4f} "
                f"{_interval(*row['gap_ci95']):>20}"
            )
            if "gap_vs_baseline" in row:
                line += (
                    f" {row['gap_vs_baseline']:>+9.4f} "
                    f"{_interval(*row['gap_vs_baseline_ci95']):>20}"
                )
            lines.append(line)
    return lines
