"""How good are the scouting report's predicted round 1-2 picks? A check on held-out
seasons.

The report shows, before the draft, the players each leaguemate is likeliest to take
with each pick of rounds 1-2 (:meth:`ontheclock.prediction.live.LivePredictor.
early_picks`), starting each manager from the league's past drafts. This scores those
pre-draft shares against what was really picked:

* drafts of the model's **test season** (``report.json``'s ``test_season``: the model
  never saw it), only the half not used for ADP tables, that have the **same league's
  previous season** in the corpus (the drafts a report would be made for);
* per pick of rounds 1-2, the multi-class Brier score of the simulated shares (sum over
  players of (share - taken)^2) and whether the pick was among the three shown;
* three versions: the pick model with history (what the report shows), the same
  without history, and the ADP-only model (``baseline.json``);
* a 95% interval for each difference from resampling drafts.

Run: ``python -m ontheclock.scouting.early_check --corpus DIR --models DIR``.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path

import numpy as np

from ontheclock.backtest.replay import context_for
from ontheclock.domain.enums import DraftType
from ontheclock.domain.models import DraftContext
from ontheclock.engine.state import DraftEngine
from ontheclock.prediction.corpus import CorpusDraft, read_drafts
from ontheclock.prediction.dataset import AdpBook, DatasetConfig, is_adp_draft, is_usable
from ontheclock.prediction.live import (
    LivePredictor,
    PredictionUnavailableError,
    adp_for,
    load_book,
)
from ontheclock.prediction.models import PickModel, load_model
from ontheclock.prediction.pipeline import trained_max_rounds
from ontheclock.prediction.priors import PastDraft, starting_points
from ontheclock.prediction.simulate import simulate_availability

ROUNDS = 2
SHOWN = 3
SAME_LEAGUE_SHARE = 0.5
BOOTSTRAP = 2000


@dataclass
class Scores:
    brier: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    """Per version: one Brier sum per draft (over its scored picks)."""
    top3: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    picks: list[int] = field(default_factory=list)
    """Scored picks per draft."""
    bins: dict[str, list[tuple[float, float]]] = field(default_factory=lambda: defaultdict(list))
    """Per version: (shown share, 1 if taken) for every shown player."""


def _with_accounts(draft: CorpusDraft) -> DraftContext:
    context = context_for(draft)
    managers = tuple(
        m.model_copy(update={"user_id": draft.team_managers.get(m.draft_slot or 0)})
        for m in context.managers
    )
    return context.model_copy(update={"managers": managers})


def _shares(
    predictor: LivePredictor,
    engine: DraftEngine,
    priors: Mapping[str, np.ndarray] | None,
    seed: int,
) -> tuple[np.ndarray, Mapping[str, int]]:
    live = predictor.rebuild(engine, priors)
    context = engine.context
    last = min(ROUNDS * context.settings.teams, context.settings.total_picks)
    ahead = [(live.teams[context.owner_of_pick(n)], n) for n in range(1, last + 1)]
    result = simulate_availability(
        live.model,
        live.universe,
        live.state,
        ahead,
        runs=predictor.runs,
        rng=np.random.default_rng(seed),
        log_posteriors=live.beliefs(),
        offsets=live.offsets,
        count_picks=len(ahead),
    )
    if result.picked is None:  # pragma: no cover - asked for above
        raise RuntimeError("no pick shares")
    return result.picked, live.universe.index


def _score(
    scores: Scores, name: str, shares: np.ndarray, index: Mapping[str, int], draft: CorpusDraft
) -> None:
    total, hits = 0.0, 0.0
    for row, pick in zip(shares, draft.picks[: len(shares)], strict=True):
        j = index.get(pick.player_id, -1)
        brier = float((row**2).sum())
        if j >= 0:
            brier += 1 - 2 * float(row[j])
        else:
            brier += 1
        total += brier
        top = np.argsort(-row, kind="stable")[:SHOWN]
        hits += float(j in set(top.tolist()))
        for k in top:
            scores.bins[name].append((float(row[k]), float(k == j)))
    scores.brier[name].append(total)
    scores.top3[name].append(hits)


def _previous(draft: CorpusDraft, earlier: Sequence[CorpusDraft]) -> CorpusDraft | None:
    mine = {a for a in draft.team_managers.values() if a}
    best = None
    for past in earlier:
        shared = len(mine & {a for a in past.team_managers.values() if a})
        if shared >= SAME_LEAGUE_SHARE * len(mine) and (best is None or shared > best[0]):
            best = (shared, past)
    return None if best is None else best[1]


def _interval(
    a: list[float], b: list[float], counts: list[int], seed: int
) -> tuple[float, float, float]:
    da, db, n = np.asarray(a), np.asarray(b), np.asarray(counts, float)
    mean = float((da - db).sum() / n.sum())
    rng = np.random.default_rng(seed)
    idx = rng.integers(len(da), size=(BOOTSTRAP, len(da)))
    boot = (da[idx] - db[idx]).sum(axis=1) / n[idx].sum(axis=1)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    return mean, float(lo), float(hi)


def _calibration(pairs: list[tuple[float, float]]) -> str:
    edges = [0, 0.1, 0.2, 0.35, 0.5, 0.75, 1.01]
    parts = []
    for lo, hi in pairwise(edges):
        cell = [(p, y) for p, y in pairs if lo <= p < hi]
        if cell:
            said = sum(p for p, _ in cell) / len(cell)
            real = sum(y for _, y in cell) / len(cell)
            parts.append(f"{said:.0%} -> {real:.0%} (n={len(cell)})")
    return ", ".join(parts)


def run(corpus: Path, models: Path, max_drafts: int, runs: int) -> list[str]:
    started = time.monotonic()
    info = json.loads((models / "report.json").read_text())["info"]
    test_season = str(info["test_season"])
    previous_season = str(int(test_season) - 1)
    max_rounds = trained_max_rounds(models)
    config = DatasetConfig(max_rounds=max_rounds)
    book: AdpBook = load_book(models)
    archetypes: PickModel = load_model(models / "archetypes.json")
    baseline: PickModel = load_model(models / "baseline.json")
    before: dict[str, list[CorpusDraft]] = defaultdict(list)
    tests: list[CorpusDraft] = []
    for draft in read_drafts(corpus):
        if not is_usable(draft, config) or draft.draft_type is not DraftType.SNAKE:
            continue
        if any(p.is_keeper for p in draft.picks):
            continue
        if draft.season == previous_season:
            for account in {a for a in draft.team_managers.values() if a}:
                before[account].append(draft)
        elif draft.season == test_season and not is_adp_draft(draft, 0.5):
            tests.append(draft)
    tests.sort(key=lambda d: d.draft_hash)
    scores = Scores()
    used = skipped = 0
    for draft in tests:
        if used >= max_drafts:
            break
        earlier = {id(d): d for a in draft.team_managers.values() if a for d in before.get(a, [])}
        past = _previous(draft, list(earlier.values()))
        if past is None:
            continue
        context = _with_accounts(draft)
        try:
            table = adp_for(book, context)
        except PredictionUnavailableError:
            skipped += 1  # no ADP table for its format
            continue
        priors, _ = starting_points(archetypes, context, [PastDraft(past)], book, dataset=config)
        engine = DraftEngine(context)
        seed = used
        versions = {
            "model + history": (archetypes, priors),
            "model, no history": (archetypes, None),
            "ADP only": (baseline, None),
        }
        for name, (model, start) in versions.items():
            predictor = LivePredictor(model, table, runs=runs, max_rounds=max_rounds)
            shares, index = _shares(predictor, engine, start, seed)
            _score(scores, name, shares, index, draft)
        scores.picks.append(min(ROUNDS * draft.teams, len(draft.picks)))
        used += 1
    if used == 0:
        return [f"Test season {test_season}: no draft with last season's league draft to score"]
    header = (
        f"Test season {test_season}: {used} drafts with last season's league draft, "
        f"{sum(scores.picks)} picks of rounds 1-{ROUNDS} ({skipped} without an ADP table); "
        f"{runs} runs each; {time.monotonic() - started:.0f} s"
    )
    return _lines(header, scores)


def _lines(header: str, scores: Scores) -> list[str]:
    lines = [
        header,
        "",
        "| Version | Brier per pick | Actual pick in the 3 shown |",
        "|---|---|---|",
    ]
    total = sum(scores.picks)
    for name in scores.brier:
        lines.append(
            f"| {name} | {sum(scores.brier[name]) / total:.4f} "
            f"| {sum(scores.top3[name]) / total:.1%} |"
        )
    lines.append("")
    for a, b in (("model + history", "ADP only"), ("model + history", "model, no history")):
        mean, lo, hi = _interval(scores.brier[a], scores.brier[b], scores.picks, 0)
        lines.append(f"Brier {a} - {b}: {mean:+.4f} [{lo:+.4f}, {hi:+.4f}]")
    lines.append("")
    for name, pairs in scores.bins.items():
        lines.append(f"Shown shares, said -> real, {name}: {_calibration(pairs)}")
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score pre-draft round 1-2 predictions.")
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--max-drafts", type=int, default=200)
    parser.add_argument("--runs", type=int, default=2000)
    args = parser.parse_args(argv)
    for line in run(args.corpus, args.models, args.max_drafts, args.runs):
        print(line)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
