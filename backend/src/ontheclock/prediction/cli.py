"""``ontheclock predict ...``: train and check the pick-prediction models.

    ontheclock predict stats --corpus data/sleeper
        what a crawled corpus holds and how much of it the models can use
    ontheclock predict train --corpus data/sleeper --out models/
        ADP -> baseline -> choice model -> archetypes, scored on held-out drafts
    ontheclock predict history --corpus data/sleeper --models models/
        does starting a manager from their earlier drafts beat starting from the
        population? Scored on held-out drafts
    ontheclock predict demo
        the same pipeline on made-up drafts, to check the machinery works

Training is plain statistics on the local machine: no API calls and no cost.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from dataclasses import replace
from pathlib import Path

import numpy as np

from ontheclock.prediction.auction_export import export_auctions, summary
from ontheclock.prediction.corpus import read_drafts, shard_files
from ontheclock.prediction.dataset import (
    MAX_ROUNDS,
    DatasetConfig,
    is_adp_draft,
    left_out_reason,
    position_limit_status,
)
from ontheclock.prediction.evaluate import EvalConfig
from ontheclock.prediction.formats import FormatCheckConfig, rounds_bucket, run_format_check
from ontheclock.prediction.history_check import HistoryCheckConfig, run_history_check
from ontheclock.prediction.leans import LeanWeights
from ontheclock.prediction.models import LogitMixture, load_model, save_model
from ontheclock.prediction.pipeline import (
    MAX_WORKERS,
    PipelineConfig,
    PipelineResult,
    Split,
    corpus_source,
    run_pipeline,
    trained_adp_decay,
    trained_max_rounds,
)
from ontheclock.prediction.priors import PriorConfig
from ontheclock.prediction.synthetic import generate_drafts, make_world

SYNTHETIC_NOTICE = (
    "SYNTHETIC DRAFTS: these numbers only show the pipeline runs. "
    "They say nothing about real drafts."
)


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be >= 1")
    return value


def _ks(text: str) -> tuple[int, ...]:
    try:
        ks = tuple(int(part) for part in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("expected numbers like 3,5,7") from None
    if not ks or min(ks) < 1:
        raise argparse.ArgumentTypeError("each K must be >= 1")
    return ks


MAX_TRIED = 8
"""Most scales, or caps, one history check takes (each is a pass over every pick)."""


def _floats(text: str) -> tuple[float, ...]:
    try:
        values = tuple(float(part) for part in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("expected numbers like 0.5,1,2") from None
    if len(values) > MAX_TRIED:
        raise argparse.ArgumentTypeError(f"at most {MAX_TRIED} numbers")
    return values


def _scales(text: str) -> tuple[float, ...]:
    values = _floats(text)
    if not all(math.isfinite(value) and value > 0 for value in values):
        raise argparse.ArgumentTypeError("each scale must be above 0")
    return values


def _caps(text: str) -> tuple[float, ...]:
    values = _floats(text)
    if not all(0 <= value < 1 for value in values):
        raise argparse.ArgumentTypeError("each cap must be at least 0 and below 1")
    return values


def _baseline(text: str) -> tuple[float, float]:
    values = _floats(text)
    if len(values) != 2 or not (math.isfinite(values[0]) and values[0] > 0):
        raise argparse.ArgumentTypeError("give SCALE,CAP with a scale above 0")
    if not 0 <= values[1] < 1:
        raise argparse.ArgumentTypeError("the cap must be at least 0 and below 1")
    return values[0], values[1]


def _weights(given: tuple[float, float] | None) -> PriorConfig:
    """The live weights, or ``given`` (scale, cap) of them."""
    live = PriorConfig()
    if given is None:
        return live
    return replace(live.scaled(given[0]), max_weight=given[1])


def _count(text: str) -> int:
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return value


def _workers(text: str) -> int:
    value = int(text)
    if not 0 <= value <= MAX_WORKERS:
        raise argparse.ArgumentTypeError(f"must be between 0 and {MAX_WORKERS}")
    return value


def _add_pipeline_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--out", type=Path, help="directory for models, ADP and the report")
    parser.add_argument("--archetypes", type=_ks, default=(3, 5, 7), help="Ks to try, e.g. 3,5,7")
    parser.add_argument("--max-train-drafts", type=_positive, default=1500)
    parser.add_argument("--max-train-examples", type=_positive, default=200_000)
    parser.add_argument("--max-eval-drafts", type=_positive, default=300)
    parser.add_argument("--sim-runs", type=_positive, default=1000)
    parser.add_argument("--em-rounds", type=_positive, default=25)
    parser.add_argument(
        "--calibration-drafts",
        type=_count,
        default=150,
        help="training drafts set aside to correct the availability odds (0: no correction)",
    )
    parser.add_argument("--no-autopick", action="store_true")
    parser.add_argument(
        "--no-switching",
        action="store_true",
        help="keep one style per manager for the whole draft (no pick-by-pick autopick)",
    )
    parser.add_argument(
        "--no-empty-seats",
        action="store_true",
        help="start seats no account holds like every other seat",
    )
    parser.add_argument(
        "--no-stacks",
        action="store_true",
        help="fit no same-team stack offsets (QB with his receivers, and so on)",
    )
    parser.add_argument(
        "--no-room-share",
        action="store_true",
        help="share no style beliefs across a draft room, and fit no start by format",
    )
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--workers",
        type=_workers,
        default=0,
        help="processes that score the held-out drafts (0: this one); the results are "
        "the same for any number",
    )


def add_parser(groups: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    predict = groups.add_parser("predict", help="train and check the pick-prediction models")
    commands = predict.add_subparsers(dest="command", required=True)

    stats = commands.add_parser("stats", help="summarize a crawled corpus")
    stats.add_argument("--corpus", type=Path, required=True)

    auctions = commands.add_parser(
        "auctions", help="write a corpus's auction drafts and their prices to a JSON file"
    )
    auctions.add_argument("--corpus", type=Path, required=True)
    auctions.add_argument("--out", type=Path, required=True, help="new JSON file")

    formats = commands.add_parser(
        "formats",
        help="compare how different kinds of draft in a corpus pick (before training on it)",
    )
    formats.add_argument("--corpus", type=Path, required=True)
    formats.add_argument(
        "--top", type=_positive, default=FormatCheckConfig().top_players, help="players compared"
    )
    formats.add_argument(
        "--min-drafts",
        type=_positive,
        default=FormatCheckConfig().min_group_drafts,
        help="drafts a group needs to be compared",
    )
    formats.add_argument(
        "--min-week-drafts",
        type=_positive,
        default=FormatCheckConfig().min_week_drafts,
        help="reference drafts a week needs for the group's drafts of that week to be compared",
    )
    formats.add_argument("--include-mocks", action="store_true")

    train = commands.add_parser("train", help="fit the models on a corpus and score them")
    train.add_argument("--corpus", type=Path, required=True)
    train.add_argument("--test-season", help="season to hold out (default: the latest)")
    train.add_argument(
        "--fit-latest-season",
        action="store_true",
        help="fit on the test season too, holding out a fifth of it by draft id (the "
        "model for next season's drafts; its scores are not comparable with a run "
        "that held the season out, and the backtest must not replay that season)",
    )
    train.add_argument("--include-mocks", action="store_true")
    train.add_argument(
        "--min-adp-drafts",
        type=_positive,
        default=DatasetConfig().min_adp_drafts,
        help="drafts an ADP table needs; a draft with no table before its week is left out",
    )
    train.add_argument(
        "--adp-week-decay",
        type=float,
        default=DatasetConfig().adp_week_decay,
        help="weight of a week's ADP drafts per week of age (1: every draft of the season alike)",
    )
    train.add_argument(
        "--max-rounds",
        type=int,
        default=MAX_ROUNDS,
        help="deeper boards are left out (they draft differently, see `predict formats`); "
        "0 for no limit",
    )
    _add_pipeline_options(train)

    history = commands.add_parser(
        "history", help="check on held-out drafts whether managers' earlier drafts help"
    )
    history.add_argument("--corpus", type=Path, required=True)
    history.add_argument(
        "--models", type=Path, required=True, help="folder written by `predict train --out`"
    )
    history.add_argument("--include-mocks", action="store_true")
    history.add_argument("--min-adp-drafts", type=_positive, default=DatasetConfig().min_adp_drafts)
    history.add_argument("--max-drafts", type=_positive, default=200, help="held-out drafts")
    history.add_argument(
        "--scales",
        type=_scales,
        default=HistoryCheckConfig().scales,
        help="multiples of the weights to try, e.g. 0.5,1,2,3,4",
    )
    history.add_argument(
        "--caps",
        type=_caps,
        default=(),
        help="other caps on history's total pull to try with every scale, e.g. 0.75,0.9",
    )
    history.add_argument(
        "--skip-drafts",
        type=_count,
        default=0,
        help="held-out drafts to pass over first (to check on drafts an earlier run did not see)",
    )
    history.add_argument(
        "--weights",
        type=_baseline,
        default=None,
        help="check these weights as the current ones, as SCALE,CAP of the live weights "
        "(to try new weights before they go live)",
    )
    history.add_argument(
        "--baseline",
        type=_baseline,
        default=None,
        help="fixed weights to hold the current ones against, as SCALE,CAP of the current "
        "ones (e.g. the previous live weights)",
    )
    history.add_argument(
        "--baseline-start-only",
        action="store_true",
        help="the baseline uses history as before it was kept apart from the room "
        "(needs --baseline; for a model that shares beliefs across the room)",
    )
    history.add_argument("--out", type=Path, help="write the numbers to this JSON file")
    history.add_argument("--seed", type=int, default=0)

    leans = commands.add_parser(
        "leans",
        help="write own-guys weights into a model folder's archetypes.json, or take them out",
    )
    leans.add_argument("--models", type=Path, required=True, help="folder with archetypes.json")
    switch = leans.add_mutually_exclusive_group(required=True)
    switch.add_argument(
        "--weights",
        type=float,
        nargs=3,
        metavar=("TAKEN", "PASSED", "CLUB"),
        help="turn them on with these weights",
    )
    switch.add_argument("--off", action="store_true", help="take the weights out again")

    demo = commands.add_parser("demo", help="run the pipeline on synthetic drafts")
    demo.add_argument("--drafts", type=_positive, default=120)
    _add_pipeline_options(demo)


def _config(args: argparse.Namespace, dataset: DatasetConfig) -> PipelineConfig:
    return PipelineConfig(
        test_season=getattr(args, "test_season", None),
        fit_latest=getattr(args, "fit_latest_season", False),
        dataset=dataset,
        max_train_drafts=args.max_train_drafts,
        max_train_examples=args.max_train_examples,
        max_eval_drafts=args.max_eval_drafts,
        archetype_ks=args.archetypes,
        em_max_iter=args.em_rounds,
        calibration_drafts=args.calibration_drafts,
        autopick=not args.no_autopick,
        switching=not args.no_switching,
        empty_seats=not args.no_empty_seats,
        stacks=not getattr(args, "no_stacks", False),
        room_share=not getattr(args, "no_room_share", False),
        eval=EvalConfig(sim_runs=args.sim_runs, seed=args.seed),
        seed=args.seed,
        workers=args.workers,
    )


def _finish(result: PipelineResult, out: Path | None) -> None:
    print(result.report())
    print(json.dumps(result.info, indent=1))
    if out is not None:
        result.save(out)
        print(f"wrote models, adp.json and report to {out}")


def _require_corpus(path: Path) -> None:
    if not shard_files(path):
        raise SystemExit(f"no corpus shards (*.jsonl.gz) found at {path}")


def _counts(counter: Counter[str]) -> str:
    return ", ".join(f"{key}: {n}" for key, n in sorted(counter.items())) or "none"


def _auctions(corpus: Path, out: Path) -> int:
    _require_corpus(corpus)
    if out.exists():
        raise SystemExit(f"{out} already exists; give a new file")
    kept, total = export_auctions(read_drafts(corpus))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"corpus": corpus.name, "drafts": kept}), encoding="utf-8")
    print(f"wrote {out}")
    print("\n".join(summary(kept, total)))
    return 0


def _stats(path: Path) -> None:
    """What is in the corpus, what of it is used, and why the rest is not. The format
    table is there to catch a corpus that is not what it should be (a crawl that picked
    up mostly one kind of league, or drafts labelled as something they are not)."""
    _require_corpus(path)
    config = DatasetConfig()
    total = usable = adp_half = dated = with_keepers = 0
    by: dict[str, Counter[str]] = {
        "season": Counter(),
        "draft type": Counter(),
        "league kind": Counter(),
        "teams": Counter(),
        "scoring": Counter(),
        "scoring label": Counter(),
        "league type number": Counter(),
        "rounds": Counter(),
        "best ball": Counter(),
        "position limits": Counter(),
    }
    left_out: Counter[str] = Counter()
    usable_by_season: Counter[str] = Counter()
    formats: Counter[tuple[str, str, str]] = Counter()
    best_ball_in: Counter[tuple[str, str, str]] = Counter()
    for draft in read_drafts(path):
        total += 1
        by["season"][draft.season] += 1
        by["draft type"][draft.draft_type.value] += 1
        by["league kind"][draft.league_kind.value] += 1
        by["teams"][str(draft.teams)] += 1
        by["scoring"][draft.scoring_bucket] += 1
        by["scoring label"][draft.scoring_type or "none"] += 1
        league_type = draft.platform_league_type
        by["league type number"]["not recorded" if league_type is None else str(league_type)] += 1
        by["rounds"][rounds_bucket(draft.rounds)] += 1
        best_ball = {None: "not recorded", True: "yes", False: "no"}[draft.best_ball]
        by["best ball"][best_ball] += 1
        by["position limits"][position_limit_status(draft)] += 1
        reason = left_out_reason(draft, config)
        if reason is not None:
            left_out[reason] += 1
            continue
        usable += 1
        usable_by_season[draft.season] += 1
        adp_half += is_adp_draft(draft, config.adp_share)
        dated += draft.start_week is not None
        with_keepers += any(pick.is_keeper for pick in draft.picks)
        key = (
            draft.league_kind.value,
            "superflex" if draft.superflex else "1 QB",
            rounds_bucket(draft.rounds),
        )
        formats[key] += 1
        best_ball_in[key] += bool(draft.best_ball)
    print(f"{total} drafts in {len(shard_files(path))} shard(s)")
    for label, counter in by.items():
        print(f"  by {label}: {_counts(counter)}")
    print(f"  left out: {_counts(left_out)}")
    print(
        f"{usable} usable for training (complete snake/linear redraft or keeper, "
        f"{config.min_teams}-{config.max_teams} teams, up to {config.max_rounds} rounds, "
        f"no dynasty rankings or IDP): "
        f"{adp_half} for ADP, {usable - adp_half} for fitting and testing"
    )
    print(f"  usable by season: {_counts(usable_by_season)}")
    print(
        f"  usable with a start week: {dated} of {usable} "
        "(the rest are scored with whole-season ADP, which knows later drafts)"
    )
    print(f"  usable with kept players: {with_keepers} (they give no ADP)")
    print("  usable by format:")
    for key, n in sorted(formats.items()):
        kind, quarterbacks, rounds = key
        share = f"{n / usable:.0%}"
        best = f", {best_ball_in[key]} best ball" if best_ball_in[key] else ""
        print(f"    {kind:<8}{quarterbacks:<11}{rounds:<16}{n:>7} ({share}{best})")


def _training_split(models_dir: Path) -> Split:
    """The held-out split of the training run that wrote ``models_dir``. The check must
    score the drafts that run held out, whatever the corpus looks like now."""
    path = models_dir / "report.json"
    try:
        info = json.loads(path.read_text()).get("info")
        if not isinstance(info, dict):
            raise ValueError("no info block")
        return Split.from_info(info)
    except (OSError, ValueError, AttributeError) as exc:
        reason = "is missing" if isinstance(exc, FileNotFoundError) else "can't be used"
        raise ValueError(
            f"{path} {reason}, so the drafts this model was trained on are not known "
            "(run `ontheclock predict train --out` again, then this check)"
        ) from None


def _history(args: argparse.Namespace) -> None:
    _require_corpus(args.corpus)
    path = args.models / "archetypes.json"
    if not path.is_file():
        raise SystemExit(f"missing {path} (run `ontheclock predict train --out` first)")
    model = load_model(path)
    try:
        if not isinstance(model, LogitMixture):
            raise ValueError("the saved model has no draft styles")
        config = HistoryCheckConfig(
            dataset=DatasetConfig(
                include_mocks=args.include_mocks,
                min_adp_drafts=args.min_adp_drafts,
                adp_week_decay=trained_adp_decay(args.models),
                # The same boards the model was fitted on.
                max_rounds=trained_max_rounds(args.models),
            ),
            split=_training_split(args.models),
            prior=_weights(args.weights),
            max_targets=args.max_drafts,
            scales=args.scales,
            caps=args.caps,
            seed=args.seed,
            skip_targets=args.skip_drafts,
            baseline=args.baseline,
            baseline_start_only=args.baseline_start_only,
        )
        result = run_history_check(corpus_source(args.corpus), model, config)
    except ValueError as exc:
        raise SystemExit(f"cannot check history: {exc}") from None
    print(result.report())
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result.to_dict(), indent=1))
        print(f"wrote {args.out}")


def _leans(args: argparse.Namespace) -> int:
    """Set or clear the own-guys weights of a model folder (a copy of the file is kept
    next to it as ``archetypes.json.before-leans`` the first time)."""
    path = args.models / "archetypes.json"
    if not path.is_file():
        raise SystemExit(f"no archetypes.json in {args.models}")
    model = load_model(path)
    if not isinstance(model, LogitMixture):
        raise SystemExit("this model has no draft styles to carry the weights")
    try:
        weights = None if args.off else LeanWeights(np.asarray(args.weights, dtype=np.float64))
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    backup = path.with_name(path.name + ".before-leans")
    if not backup.exists():
        backup.write_bytes(path.read_bytes())
    # Write beside the file and rename, so a crash leaves the live model whole.
    staged = path.with_name(path.name + ".tmp")
    save_model(replace(model, leans=weights), staged)
    staged.replace(path)
    print("own-guys weights off" if weights is None else f"own-guys weights {weights.weights}")
    return 0


def run(args: argparse.Namespace) -> int:
    if args.command == "auctions":
        return _auctions(args.corpus, args.out)
    if args.command == "stats":
        _stats(args.corpus)
        return 0
    if args.command == "history":
        _history(args)
        return 0
    if args.command == "leans":
        return _leans(args)
    if args.command == "formats":
        _require_corpus(args.corpus)
        try:
            config = FormatCheckConfig(
                dataset=DatasetConfig(include_mocks=args.include_mocks, max_rounds=None),
                top_players=args.top,
                min_group_drafts=args.min_drafts,
                min_week_drafts=args.min_week_drafts,
            )
        except ValueError as exc:
            raise SystemExit(f"cannot compare formats: {exc}") from None
        print(run_format_check(read_drafts(args.corpus), config).report())
        return 0
    if args.command == "train":
        _require_corpus(args.corpus)
        try:
            dataset = DatasetConfig(
                include_mocks=args.include_mocks,
                min_adp_drafts=args.min_adp_drafts,
                max_rounds=args.max_rounds or None,
                adp_week_decay=args.adp_week_decay,
            )
            result = run_pipeline(corpus_source(args.corpus), _config(args, dataset))
        except ValueError as exc:
            raise SystemExit(f"cannot train: {exc}") from None
        _finish(result, args.out)
        return 0
    world = make_world(seed=args.seed)
    drafts = generate_drafts(world, drafts=args.drafts, seed=args.seed + 1)
    print(SYNTHETIC_NOTICE)
    try:
        result = run_pipeline(lambda: drafts, _config(args, DatasetConfig(min_adp_drafts=3)))
    except ValueError as exc:
        raise SystemExit(f"cannot run the demo: {exc} (try more --drafts)") from None
    result.info["data"] = "synthetic"
    _finish(result, args.out)
    archetypes = result.models["archetypes"]
    if isinstance(archetypes, LogitMixture) and archetypes.n_components > 1:
        print()
        try:
            check = run_history_check(
                lambda: drafts,
                archetypes,
                HistoryCheckConfig(
                    dataset=DatasetConfig(min_adp_drafts=3),
                    split=Split.from_info(result.info),
                    seed=args.seed,
                ),
            )
            print(check.report())
        except ValueError as exc:
            print(f"history check skipped: {exc}")
    print(SYNTHETIC_NOTICE)
    return 0
