"""Does knowing a manager's past drafts help? A check on held-out drafts.

:mod:`ontheclock.prediction.priors` starts a manager from a blend of the population
shares and what their earlier drafts point to. Its weights are guesses. This module
measures them on a corpus, where the same (hashed) manager often appears in several
drafts:

1. take held-out drafts: the test split **that training used** (``config.split``, read
   from the training run's ``report.json``), so the model never saw them. The split is
   not planned again from the corpus, because a corpus that grew since training would
   plan a different one;
2. for each manager in one, find their **strictly earlier** drafts in the corpus (an
   earlier season, or an earlier week of the same season);
3. score that manager's picks twice with the same model and the same pick-by-pick
   update: starting from the population shares, and starting from the blend;
4. compare the log-loss, with a 95% interval from resampling drafts in pairs;
5. for managers whose first two picks went against their history, show how fast the
   history start recovers (:mod:`.history_recovery`).

Only picks by managers who have earlier drafts are scored, because the two starts are
identical for everyone else. Gains should show mostly in the first rounds: after that
the picks in the draft itself have moved every manager anyway.

An earlier draft counts as the **same league** when at least half of the held-out
draft's managers were in it (the corpus stores no link between a league's seasons, so
shared managers stand in for it); otherwise it is another league with the same format
(same scoring group and redraft/keeper kind) or a different one.

The corpus is streamed twice. Whole drafts are kept only for the held-out sample; for
every other usable draft the check remembers its date, format and manager keys (about
a hundred bytes a team), which is what finding "earlier drafts by the same manager"
needs.
"""

from __future__ import annotations

import math
import time
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ontheclock.domain.enums import LeagueKind
from ontheclock.prediction.adp import AdpTable
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import (
    AdpBook,
    DatasetConfig,
    hash_uniform,
    is_adp_draft,
    is_usable,
    spec_for,
    universe_for,
)
from ontheclock.prediction.evaluate import bootstrap_interval
from ontheclock.prediction.history_recovery import (
    DraftRecovery,
    apart_for,
    report_lines,
    summarise,
)
from ontheclock.prediction.history_recovery import score_draft as score_recovery
from ontheclock.prediction.models import MAX_SURPRISE, LogitMixture
from ontheclock.prediction.pipeline import PipelineConfig, Source, Split, plan_split
from ontheclock.prediction.priors import (
    EvidenceKind,
    PriorConfig,
    StyleEvidence,
    blend,
    closeness,
    draft_evidence,
)
from ontheclock.prediction.room import corpus_features, shared_belief, sharing
from ontheclock.prediction.training import replay
from ontheclock.sealed import is_sealed

Array = NDArray[np.float64]

NO_HISTORY = "no history"
LEAGUE_ONLY = "same league only"
CURRENT = "all history x1"
"""The configured weights as they are."""
BASELINE = "baseline"
"""Names the fixed weights the current ones are held against (``--baseline``)."""


def weights_info(prior: PriorConfig | None) -> dict[str, float]:
    """A rule's weights, as the report's ``info`` records them."""
    if prior is None:
        return {}
    return {
        "league": prior.league_weight,
        "same_format": prior.same_format_weight,
        "other_format": prior.other_format_weight,
        "season_decay": prior.season_decay,
        "max_weight": prior.max_weight,
    }


def weights_lines(info: Mapping[str, Any]) -> list[str]:
    """Which weights were checked (the "x1" row) and against what, for the report."""

    def says(weights: Mapping[str, float]) -> str:
        return (
            f"league {weights['league']:g}, same format {weights['same_format']:g}, "
            f"other format {weights['other_format']:g}, cap {weights['max_weight']:g}"
        )

    lines = []
    if "weights" in info:
        lines.append(f"weights checked ('{CURRENT}'): {says(info['weights'])}")
    if info.get("baseline"):
        lines.append(f"baseline ('{info['baseline']['name']}'): {says(info['baseline'])}")
    if info.get("skip_targets"):
        lines.append(f"first {info['skip_targets']} held-out drafts passed over")
    return lines


@dataclass(frozen=True)
class HistoryCheckConfig:
    dataset: DatasetConfig = field(default_factory=DatasetConfig)
    prior: PriorConfig = field(default_factory=PriorConfig)
    split: Split | None = None
    """Which drafts are held out: the split the model's training run used
    (:meth:`Split.from_info` on its ``report.json``). ``None`` plans one from the
    corpus as training would today, which is only right for a model that was not
    trained on any draft of this corpus, or was trained on exactly this corpus with the
    default split settings (tests, the demo)."""
    max_targets: int = 200
    """Held-out drafts scored (a sample fixed by draft id)."""
    max_evidence_per_manager: int = 3
    """Most recent earlier drafts used per manager."""
    scales: tuple[float, ...] = (0.5, 1.0, 2.0)
    """Multiples of the configured weights to try."""
    caps: tuple[float, ...] = ()
    """Other caps on the total pull to try, each with every scale (the configured cap
    is always tried). One draft from the same league already reaches the configured
    cap at twice the weights, so larger scales say little without a higher cap."""
    early_rounds: int = 3
    seed: int = 0
    skip_targets: int = 0
    """Held-out drafts passed over before the ones scored (in the same fixed order), so
    a second check can run on drafts the first one never saw."""
    baseline: tuple[float, float] | None = None
    """Other weights fixed in advance, as (scale, cap) of the configured ones, to hold
    the weights as they are against: over every scored draft, paired, with no choosing
    (the previous live weights, when the weights change). Its own row in the table,
    and the recovery breakdown says how the weights as they are compare with it."""
    baseline_start_only: bool = False
    """The baseline uses history the way it was used before a manager's past drafts
    were kept apart from the room (``PriorConfig.apart`` off): for holding the two
    forms against each other on a model that shares beliefs across the room."""

    def __post_init__(self) -> None:
        if self.max_targets < 1 or self.max_evidence_per_manager < 1 or self.early_rounds < 1:
            raise ValueError("max_targets, max_evidence_per_manager, early_rounds must be >= 1")
        if not self.scales or min(self.scales) <= 0:
            raise ValueError("scales must be positive")
        if any(not 0 <= cap < 1 for cap in self.caps):
            raise ValueError("caps must be in [0, 1)")
        if self.skip_targets < 0:
            raise ValueError("skip_targets must be >= 0")
        if self.baseline is not None and not (self.baseline[0] > 0 and 0 <= self.baseline[1] < 1):
            raise ValueError("baseline must be (scale > 0, cap in [0, 1))")
        if self.baseline_start_only and self.baseline is None:
            raise ValueError("baseline_start_only needs a baseline")

    def variants(self) -> dict[str, PriorConfig | None]:
        """Name -> starting-point rule (``None`` = population shares)."""
        out: dict[str, PriorConfig | None] = {
            NO_HISTORY: None,
            LEAGUE_ONLY: replace(self.prior, same_format_weight=0.0, other_format_weight=0.0),
        }
        for scale in self.scales:
            out[f"all history x{scale:g}"] = self.prior.scaled(scale)
        for cap in dict.fromkeys(self.caps):
            if cap == self.prior.max_weight:
                continue
            for scale in self.scales:
                out[f"all history x{scale:g}, cap {cap:g}"] = replace(
                    self.prior.scaled(scale), max_weight=cap
                )
        if self.baseline is not None:
            out[self.baseline_name] = self.baseline_prior
        return out

    @property
    def baseline_name(self) -> str:
        if self.baseline is None:
            return ""
        scale, cap = self.baseline
        form = ", start only" if self.baseline_start_only else ""
        return f"{BASELINE} x{scale:g}, cap {cap:g}{form}"

    @property
    def baseline_prior(self) -> PriorConfig | None:
        if self.baseline is None:
            return None
        scale, cap = self.baseline
        apart = self.prior.apart and not self.baseline_start_only
        return replace(self.prior.scaled(scale), max_weight=cap, apart=apart)

    @property
    def current(self) -> str | None:
        """The variant that is the configured weights as they are, if it is tried."""
        return CURRENT if 1.0 in self.scales else None


@dataclass(frozen=True)
class _Meta:
    """What pass 1 remembers about every usable draft."""

    draft_hash: str
    season: str
    week: str | None
    bucket: str
    league_kind: LeagueKind
    managers: tuple[str | None, ...]
    """Account key per draft slot (index 0 = slot 1)."""
    model_half: bool
    test_draw: float
    sample_draw: float
    sealed: bool
    """In the sealed final-test set (:mod:`ontheclock.sealed`): never scored, and not
    read as anyone's earlier draft either."""

    def earlier_than(self, other: _Meta) -> bool:
        if self.season != other.season:
            return self.season < other.season
        return self.week is not None and other.week is not None and self.week < other.week

    @property
    def recency(self) -> tuple[str, str]:
        return (self.season, self.week or "")


def _meta(draft: CorpusDraft, config: DatasetConfig) -> _Meta:
    return _Meta(
        draft_hash=draft.draft_hash,
        season=draft.season,
        week=draft.start_week,
        bucket=draft.scoring_bucket,
        league_kind=draft.league_kind,
        managers=tuple(draft.team_managers.get(slot) for slot in range(1, draft.teams + 1)),
        model_half=not is_adp_draft(draft, config.adp_share),
        test_draw=hash_uniform(draft, "test"),
        sample_draw=hash_uniform(draft, "history-check"),
        sealed=is_sealed(draft),
    )


def kind_of(target: _Meta, earlier: _Meta) -> EvidenceKind:
    """How close ``earlier`` is to ``target`` (see the module docstring): the same rule
    as the live readers use."""
    same_format = earlier.bucket == target.bucket and earlier.league_kind == target.league_kind
    return closeness(target.managers, earlier.managers, same_format=same_format)


@dataclass
class _Tally:
    nll: float = 0.0
    early_nll: float = 0.0
    per_draft: list[tuple[float, float]] = field(default_factory=list)
    """Per held-out draft: (sum of -log p over all scored picks, over the early ones)."""


def _add_sums(tallies: Mapping[str, _Tally], sums: Mapping[str, tuple[float, float]]) -> None:
    for name, (nll, early_nll) in sums.items():
        tally = tallies[name]
        tally.nll += nll
        tally.early_nll += early_nll
        tally.per_draft.append((nll, early_nll))


@dataclass
class HistoryCheckResult:
    info: dict[str, Any]
    variants: dict[str, dict[str, Any]]
    verdict: str
    recovery: dict[str, Any] = field(default_factory=dict)
    """Managers whose first picks went against their history, and how fast the
    prediction recovered (:mod:`.history_recovery`); empty without the x1 weights."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "info": self.info,
            "variants": self.variants,
            "verdict": self.verdict,
            "recovery": self.recovery,
        }

    def report(self) -> str:
        info = self.info
        early = f"rounds 1-{info['early_rounds']}"
        lines = [
            f"History check: {info['drafts_scored']} held-out drafts of season "
            f"{info['test_season']}, model {info['model']}",
            f"held-out split: {info['split']} ({info['split_source']})",
            f"managers with earlier drafts: {info['managers_with_history']} of "
            f"{info['managers_in_scored_drafts']}; picks scored: {info['picks_scored']} "
            f"({info['early_picks_scored']} in {early})",
            "earlier drafts used: "
            + ", ".join(f"{n} {kind.replace('_', ' ')}" for kind, n in info["evidence"].items()),
            *weights_lines(info),
            "",
            f"{'start from':<28} {'log-loss':>9} {'vs none':>9} {'95% interval':>20}"
            f" {early:>12} {'vs none':>9} {'95% interval':>20}",
        ]

        def interval(pair: list[float]) -> str:
            if any(math.isnan(x) for x in pair):
                return "n/a"
            return f"[{pair[0]:+.4f}, {pair[1]:+.4f}]"

        for name, row in self.variants.items():
            if name == NO_HISTORY:
                lines.append(f"{name:<28} {row['log_loss']:>9.4f} {'':>9} {'':>20}"
                             f" {row['early_log_loss']:>12.4f}")  # fmt: skip
                continue
            lines.append(
                f"{name:<28} {row['log_loss']:>9.4f} {row['delta']:>+9.4f} "
                f"{interval(row['delta_ci95']):>20} {row['early_log_loss']:>12.4f} "
                f"{row['early_delta']:>+9.4f} {interval(row['early_delta_ci95']):>20}"
            )
        lines += [*report_lines(self.recovery), "", self.verdict]
        return "\n".join(lines)


def run_history_check(
    source: Source, model: LogitMixture, config: HistoryCheckConfig | None = None
) -> HistoryCheckResult:
    """``source`` is called once per pass over the corpus (it is streamed twice)."""
    config = config or HistoryCheckConfig()
    ds = config.dataset
    started = time.monotonic()
    if model.n_components < 2:
        raise ValueError("this model has one draft style, so there is nothing to start from")

    # Pass 1: ADP from the ADP half (as in training); remember every usable draft's
    # managers and date.
    metas: dict[str, _Meta] = {}
    seasons: Counter[str] = Counter()

    def adp_half() -> Iterator[CorpusDraft]:
        for draft in source():
            if not is_usable(draft, ds) or draft.draft_hash in metas:
                continue
            meta = metas[draft.draft_hash] = _meta(draft, ds)
            if meta.model_half:
                seasons[draft.season] += 1
            else:
                yield draft

    book = AdpBook.build(adp_half(), ds)
    split = config.split or plan_split(seasons, PipelineConfig())
    if seasons[split.test_season] == 0:
        raise ValueError(f"no held-out drafts in season {split.test_season}")
    by_manager: dict[str, list[_Meta]] = {}
    for meta in metas.values():
        for account in {m for m in meta.managers if m}:
            by_manager.setdefault(account, []).append(meta)

    # Held-out drafts with at least one manager who drafted earlier, and which earlier
    # drafts to read for whom.
    def earlier_drafts(target: _Meta, account: str) -> list[_Meta]:
        found = [m for m in by_manager.get(account, []) if m.earlier_than(target) and not m.sealed]
        found.sort(key=lambda m: (m.recency, m.draft_hash), reverse=True)
        return found[: config.max_evidence_per_manager]

    candidates = sorted(
        (
            meta
            for meta in metas.values()
            if meta.model_half
            and not meta.sealed
            and split.role_of(meta.season, meta.test_draw) == "test"
            and book.lookup(meta.season, meta.bucket, meta.week) is not None
            and any(account and earlier_drafts(meta, account) for account in meta.managers)
        ),
        key=lambda meta: (meta.sample_draw, meta.draft_hash),
    )
    targets = {
        meta.draft_hash: meta
        for meta in candidates[config.skip_targets : config.skip_targets + config.max_targets]
    }
    if not targets:
        raise ValueError(
            f"no held-out draft of season {split.test_season} has a manager with an earlier "
            "draft in the corpus"
        )
    plan: dict[str, dict[int, list[_Meta]]] = {}  # target -> team index -> earlier drafts
    wanted: dict[str, set[str]] = {}  # earlier draft -> accounts to read from it
    for target in targets.values():
        teams: dict[int, list[_Meta]] = {}
        for team, manager in enumerate(target.managers):
            if not manager:
                continue
            found = earlier_drafts(target, manager)
            if found:
                teams[team] = found
                for earlier in found:
                    wanted.setdefault(earlier.draft_hash, set()).add(manager)
        plan[target.draft_hash] = teams

    # Pass 2: read the evidence, keep the held-out drafts.
    evidence: dict[tuple[str, str], StyleEvidence] = {}
    held_out: dict[str, CorpusDraft] = {}
    without_adp = 0
    done: set[str] = set()
    for draft in source():
        key = draft.draft_hash
        if key in done or not is_usable(draft, ds):
            continue
        if key in targets:
            held_out[key] = draft
        if key in wanted:
            done.add(key)
            table = book.table_for(draft)
            if table is None or not table.entries:
                without_adp += 1
                continue
            found_evidence = draft_evidence(model, draft, table, accounts=wanted[key], dataset=ds)
            for account, item in found_evidence.items():
                evidence[(key, account)] = item

    variants = config.variants()
    tallies = {name: _Tally() for name in variants}
    used: Counter[str] = Counter()
    picks_scored = early_scored = managers_with_history = managers_total = 0
    counts: list[tuple[float, float]] = []
    confirming: list[bool] = []
    recovery: list[DraftRecovery | None] = []
    for target_hash, target in targets.items():
        scored = held_out.get(target_hash)
        table = book.table_for(scored) if scored is not None else None
        if scored is None or table is None:  # pragma: no cover - chosen from the same passes
            continue
        team_evidence: dict[int, list[StyleEvidence]] = {}
        for team, earlier_list in plan[target_hash].items():
            who = target.managers[team] or ""
            items = [
                replace(evidence[(e.draft_hash, who)], kind=kind_of(target, e))
                for e in earlier_list
                if (e.draft_hash, who) in evidence
            ]
            if items:
                team_evidence[team] = items
        if not team_evidence:
            continue
        managers_total += sum(1 for m in target.managers if m)
        managers_with_history += len(team_evidence)
        for items in team_evidence.values():
            used.update(item.kind.value for item in items)
        n, n_early, sums = _score_draft(model, scored, table, team_evidence, variants, config)
        if n == 0:
            continue
        picks_scored += n
        early_scored += n_early
        counts.append((float(n), float(n_early)))
        confirming.append(hash_uniform(scored, "history-confirm") >= 0.5)
        _add_sums(tallies, sums)
        recovery.append(
            score_recovery(
                model, scored, table, team_evidence, variants.get(CURRENT), config.baseline_prior
            )
        )
    if picks_scored == 0:
        raise ValueError(
            "no picks to score: the earlier drafts of the held-out managers have no ADP "
            f"table (need {ds.min_adp_drafts} ADP drafts before each)"
        )

    n_all = np.asarray([c[0] for c in counts])
    n_early_all = np.asarray([c[1] for c in counts])
    base = tallies[NO_HISTORY]
    base_all = np.asarray([d[0] for d in base.per_draft])
    base_early = np.asarray([d[1] for d in base.per_draft])
    rows: dict[str, dict[str, Any]] = {}
    for i, (name, tally) in enumerate(tallies.items()):
        row: dict[str, Any] = {
            "log_loss": tally.nll / picks_scored,
            "early_log_loss": tally.early_nll / early_scored if early_scored else math.nan,
        }
        if name != NO_HISTORY:
            mine_all = np.asarray([d[0] for d in tally.per_draft])
            mine_early = np.asarray([d[1] for d in tally.per_draft])
            row["delta"] = row["log_loss"] - base.nll / picks_scored
            row["delta_ci95"] = list(
                bootstrap_interval(mine_all - base_all, n_all, n_all, config.seed + i)
            )
            row["early_delta"] = (
                row["early_log_loss"] - base.early_nll / early_scored if early_scored else math.nan
            )
            row["early_delta_ci95"] = list(
                bootstrap_interval(
                    mine_early - base_early, n_early_all, n_early_all, config.seed + 100 + i
                )
            )
            high = row["delta_ci95"][1]
            row["helps"] = bool(row["delta"] < 0 and (math.isnan(high) or high < 0))
        rows[name] = row

    verdict = _verdict(tallies, rows, n_all, np.asarray(confirming, dtype=bool), config)
    info: dict[str, Any] = {
        "model": model.name,
        "test_season": split.test_season,
        "split": split.description,
        "split_source": "the training run"
        if config.split is not None
        else "planned from this corpus",
        "usable_drafts": len(metas),
        "sealed_drafts_left_out": sum(meta.sealed for meta in metas.values()),
        "held_out_drafts_with_history": len(candidates),
        "drafts_scored": len(counts),
        "managers_in_scored_drafts": managers_total,
        "managers_with_history": managers_with_history,
        "picks_scored": picks_scored,
        "early_rounds": config.early_rounds,
        "early_picks_scored": early_scored,
        "evidence": {kind.value: used.get(kind.value, 0) for kind in EvidenceKind},
        "earlier_drafts_without_adp": without_adp,
        "weights": weights_info(config.prior),
        "baseline": None
        if config.baseline is None
        else {
            "name": config.baseline_name,
            "scale": config.baseline[0],
            "cap": config.baseline[1],
            **weights_info(config.baseline_prior),
        },
        "skip_targets": config.skip_targets,
        "seconds": round(time.monotonic() - started, 1),
    }
    return HistoryCheckResult(
        info=info, variants=rows, verdict=verdict, recovery=summarise(recovery, config.seed)
    )


def _verdict(
    tallies: Mapping[str, _Tally],
    rows: dict[str, dict[str, Any]],
    picks: Array,
    confirming: NDArray[np.bool_],
    config: HistoryCheckConfig,
) -> str:
    helping = {name: row for name, row in rows.items() if row.get("helps")}
    if not helping:
        return (
            "No reliable gain from history on these drafts: keep starting every manager "
            "from the population shares, or collect more drafts and check again."
            + _against_baseline(tallies, rows, picks, config)
        )
    best = min(helping, key=lambda name: helping[name]["log_loss"])
    return (
        f"History helps: '{best}' has the lowest log-loss, and its whole 95% interval "
        "is below zero."
        + _against_current(tallies, rows, picks, confirming, config)
        + _against_baseline(tallies, rows, picks, config)
    )


def _against_baseline(
    tallies: Mapping[str, _Tally],
    rows: dict[str, dict[str, Any]],
    picks: Array,
    config: HistoryCheckConfig,
) -> str:
    """The weights as they are against the baseline fixed in advance, as a sentence
    ("" without a baseline or the weights as they are). Nothing is chosen here, so
    every scored draft counts; paired draft by draft, written on the current row."""
    current, baseline = config.current, config.baseline_name
    if current is None or not baseline:
        return ""
    mine = np.asarray([d[0] for d in tallies[current].per_draft])
    theirs = np.asarray([d[0] for d in tallies[baseline].per_draft])
    diff = mine - theirs
    delta = float(diff.sum() / picks.sum())
    low, high = bootstrap_interval(diff, picks, picks, config.seed + 2000)
    rows[current]["vs_baseline"] = delta
    rows[current]["vs_baseline_ci95"] = [low, high]
    better = delta < 0 and not math.isnan(high) and high < 0
    return (
        f" Against '{baseline}' on all {len(diff)} drafts, '{current}' is {delta:+.4f}, "
        f"95% interval {low:+.4f} to {high:+.4f}: "
        + ("a reliable gain." if better else "not a reliable gain.")
    )


MIN_HALF = 2
"""Drafts each half needs for the best variant to be held against the current weights."""


def _against_current(
    tallies: Mapping[str, _Tally],
    rows: dict[str, dict[str, Any]],
    picks: Array,
    confirming: NDArray[np.bool_],
    config: HistoryCheckConfig,
) -> str:
    """Whether other weights would beat the weights as they are, as a sentence for the
    verdict ("" if the weights as they are were not tried).

    The best of many variants looks better than it is on the drafts it was chosen on.
    So the drafts are in two halves (by draft id): the variant with the lowest log-loss
    on the choosing half is held against the current weights on the confirming half
    only, the same picks under both, paired draft by draft. The result is written on
    the chosen variant's row."""
    current = config.current
    if current is None:
        return ""
    choosing = ~confirming
    if min(int(choosing.sum()), int(confirming.sum())) < MIN_HALF:
        return " Too few drafts to hold other weights against the weights as they are."
    sums = {
        name: np.asarray([d[0] for d in tally.per_draft])
        for name, tally in tallies.items()
        if name != NO_HISTORY
    }
    chosen = min(sums, key=lambda name: float(sums[name][choosing].sum()))
    how = (
        f"On {int(choosing.sum())} of the drafts, the best of the {len(sums)} ways to use "
        f"history is '{chosen}'"
    )
    if chosen == current:
        return f" {how}, the weights as they are: keep them."
    diff, n = (sums[chosen] - sums[current])[confirming], picks[confirming]
    delta = float(diff.sum() / n.sum())
    low, high = bootstrap_interval(diff, n, n, config.seed + 1000)
    rows[chosen]["vs_current"] = delta
    rows[chosen]["vs_current_ci95"] = [low, high]
    rows[chosen]["vs_current_drafts"] = int(confirming.sum())
    better = delta < 0 and not math.isnan(high) and high < 0
    return (
        f" {how}. On the other {int(confirming.sum())} drafts it is {delta:+.4f} against "
        f"the weights as they are ('{current}'), 95% interval {low:+.4f} to {high:+.4f}: "
        + ("a reliable gain." if better else "not a reliable gain, keep the weights.")
    )


def _score_draft(
    model: LogitMixture,
    draft: CorpusDraft,
    table: AdpTable,
    team_evidence: dict[int, list[StyleEvidence]],
    variants: dict[str, PriorConfig | None],
    config: HistoryCheckConfig,
) -> tuple[int, int, dict[str, tuple[float, float]]]:
    """Score the picks of the teams in ``team_evidence`` under every variant. Returns
    (picks, early picks, variant -> (sum of -log p, the same over early rounds))."""
    universe, spec = universe_for(draft, table), spec_for(draft)
    # Sharing needs every team's belief, not only those of the scored teams.
    features = corpus_features(draft)
    followed = range(spec.teams) if sharing(model) else list(team_evidence)
    starts: dict[str, dict[int, Array]] = {
        name: {
            team: model.start(
                None
                if prior is None or team not in team_evidence
                else blend(model, team_evidence[team], draft.season, prior)[0],
                empty_seat=team not in team_evidence and draft.team_managers.get(team + 1) is None,
                format_features=features,
            )
            for team in followed
        }
        for name, prior in variants.items()
    }
    posteriors = {name: dict(by_team) for name, by_team in starts.items()}
    nones = {
        t: model.start(
            empty_seat=t not in team_evidence and draft.team_managers.get(t + 1) is None,
            format_features=features,
        )
        for t in followed
    }
    apart = {
        name: apart_for(model, draft.season, starts[name], nones, team_evidence, prior)
        for name, prior in variants.items()
    }
    sums = {name: [0.0, 0.0] for name in variants}
    picks = early = 0
    for step in replay(draft, universe, spec):
        if step.team not in followed or step.pick.is_keeper or step.chosen < 0:
            continue
        per_style = model.component_log_probs(universe, step.state, step.team, step.pick.pick_no)
        seen = per_style[:, 0, step.chosen]
        is_early = step.pick.round <= config.early_rounds
        scored = step.team in team_evidence
        picks += int(scored)
        early += int(scored and is_early)
        for name, by_team in posteriors.items():
            belief = by_team[step.team]
            if scored:
                shared = shared_belief(model, by_team, starts[name], step.team, apart[name])
                log_p = float(np.logaddexp.reduce(seen + model.weights(shared)))
                loss = -max(log_p, -MAX_SURPRISE)
                sums[name][0] += loss
                if is_early:
                    sums[name][1] += loss
            by_team[step.team] = model.update(belief, seen, account_known=step.pick.picked_by_known)
    return picks, early, {name: (total[0], total[1]) for name, total in sums.items()}
