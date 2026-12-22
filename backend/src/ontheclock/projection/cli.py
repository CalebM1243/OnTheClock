"""``ontheclock projection``: tools for the in-house projection system.

    ontheclock projection teams --data data/nflverse --seasons 2016-2025
        how the prior-team and week-1-roster rules differ each season, for players
        who played the year before (the size of the week-1 roster's late-cut leak), after
        building and auditing each as-of dataset

    ontheclock projection backtest --data data/nflverse --seasons 2015-2025 --out results.json
        score the naive baselines over rolling test seasons (as-of data only), with
        paired, team-clustered intervals; --placebo shows each model shuffled history

    ontheclock projection usage --data data/nflverse --seasons 2015-2025
        score the player usage and efficiency layer (per game played) against last
        year's rate and the position mean, with an ablation of each piece

    ontheclock projection games --data data/nflverse --seasons 2015-2025
        score the games-played distribution (log score and CRPS) against a flat
        position distribution and the player's own history

    ontheclock projection rookies --data data/nflverse --seasons 2015-2025
        score first-year per-game stats from draft slot and team (rookies of rounds 1-3)
        against the position mean and the round mean; --reverse fits later classes

    ontheclock projection team-layer --data data/nflverse --seasons 2015-2025
        score the team volume model (pass attempts and carries per game) against the
        league mean and last year's rate

Reads the cache that ``ontheclock nflverse fetch`` fills (player_stats, schedules,
draft_picks, rosters and weekly_rosters). Free data, no cost. See docs/PROJECTIONS.md.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from ontheclock.nflverse.cache import Cache, NflverseError
from ontheclock.nflverse.cli import DEFAULT_OUT, parse_seasons
from ontheclock.projection.actuals import SCORINGS
from ontheclock.projection.asof import SeasonStore, TeamMode, build_asof, team_assignment_report
from ontheclock.projection.baselines import POSITIONS, baselines
from ontheclock.projection.games import games_backtest
from ontheclock.projection.harness import (
    Backtest,
    Comparison,
    bias_report,
    biased,
    compare,
    passes,
    run_backtest,
    strongest,
    summarize,
)
from ontheclock.projection.rookies import rookie_backtest
from ontheclock.projection.statmodel import PositionMean, StatModel
from ontheclock.projection.stats import MAX_RESAMPLES
from ontheclock.projection.team import team_backtest
from ontheclock.projection.usage import usage_backtest


def _resamples(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from None
    if not 1 <= value <= MAX_RESAMPLES:
        raise argparse.ArgumentTypeError(f"must be between 1 and {MAX_RESAMPLES}")
    return value


def _clean(value: object) -> object:
    """JSON has no NaN or infinity: write null."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def add_parser(platforms: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    proj = platforms.add_parser("projection", help="in-house projection system tools")
    commands = proj.add_subparsers(dest="command", required=True)
    _add_backtest(commands)
    _add_team_layer(commands)
    _add_usage(commands)
    _add_games(commands)
    _add_rookies(commands)
    teams = commands.add_parser("teams", help="compare the two team-assignment rules")
    teams.add_argument("--data", type=Path, default=DEFAULT_OUT, help="nflverse cache directory")
    teams.add_argument("--seasons", type=parse_seasons, required=True)
    teams.add_argument(
        "--first-season", type=int, default=2012, help="oldest season of history to read"
    )


def _add_backtest(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    bt = commands.add_parser("backtest", help="score the baselines over test seasons")
    bt.add_argument("--data", type=Path, default=DEFAULT_OUT, help="nflverse cache directory")
    bt.add_argument("--seasons", type=parse_seasons, required=True, help="test seasons")
    bt.add_argument("--first-season", type=int, default=2012, help="oldest history season")
    bt.add_argument("--scoring", choices=SCORINGS, default="ppr")
    bt.add_argument("--team-mode", choices=[m.value for m in TeamMode], default="prior_team")
    bt.add_argument("--placebo", action="store_true", help="show models shuffled history")
    bt.add_argument("--stat-model", action="store_true", help="also score the stat model")
    bt.add_argument("--resamples", type=_resamples, default=2000)
    bt.add_argument("--out", type=Path, help="write the summary as JSON")


def _add_team_layer(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    tl = commands.add_parser("team-layer", help="score the team volume model")
    tl.add_argument("--data", type=Path, default=DEFAULT_OUT, help="nflverse cache directory")
    tl.add_argument("--seasons", type=parse_seasons, required=True, help="test seasons")
    tl.add_argument("--first-season", type=int, default=2012, help="oldest history season")
    tl.add_argument("--resamples", type=_resamples, default=2000)
    tl.add_argument("--placebo", action="store_true", help="shuffle which team owns which history")


def _add_usage(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    ul = commands.add_parser("usage", help="score the player usage and efficiency layer")
    ul.add_argument("--data", type=Path, default=DEFAULT_OUT, help="nflverse cache directory")
    ul.add_argument("--seasons", type=parse_seasons, required=True, help="test seasons")
    ul.add_argument("--first-season", type=int, default=2012, help="oldest history season")
    ul.add_argument("--resamples", type=_resamples, default=2000)
    ul.add_argument("--team-mode", choices=[m.value for m in TeamMode], default="prior_team")
    ul.add_argument("--placebo", action="store_true", help="show models shuffled history")
    ul.add_argument("--out", type=Path, help="write the comparisons as JSON")


def _usage(args: argparse.Namespace) -> int:
    if args.out is not None:
        folder = args.out.resolve().parent
        if not folder.is_dir() or not os.access(folder, os.W_OK):
            print(f"failed: cannot write to {folder}", file=sys.stderr)
            return 1
    try:
        result = usage_backtest(
            Cache(args.data),
            args.seasons,
            first_season=args.first_season,
            resamples=args.resamples,
            placebo=args.placebo,
            team_mode=TeamMode(args.team_mode),
        )
    except (NflverseError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    if args.placebo:
        print("PLACEBO: player histories shuffled between players")
    print("MSE difference per game played (negative = first is better); * = interval below 0")
    print(
        "pos stat             model         vs            subset  diff [interval]            "
        "seasons    n"
    )
    for c in result.comparisons:
        print(
            f"{c.position:3} {c.stat:16} {c.model:13} {c.baseline:13} {c.subset:8} "
            f"{c.diff.mean:9.3f} "
            f"[{c.diff.low:8.3f}, {c.diff.high:8.3f}]{'*' if c.wins else ' '} "
            f"{c.seasons_better:2}/{c.seasons:<2} {c.n:5}"
        )
    if args.out:
        rows = [
            {
                "position": c.position, "stat": c.stat, "model": c.model,
                "baseline": c.baseline, "subset": c.subset,
                "mean": c.diff.mean, "low": c.diff.low, "high": c.diff.high,
                "better": c.seasons_better, "seasons": c.seasons, "n": c.n, "wins": c.wins,
            }
            for c in result.comparisons
        ]  # fmt: skip
        uses = {f"{p}/{st}": ch for (p, st), ch in sorted(result.choices().items())}
        report = {
            "seasons": list(result.seasons),
            "placebo": args.placebo,
            "uses": uses,
            "comparisons": rows,
        }
        args.out.write_text(json.dumps(_clean(report), indent=1, allow_nan=False) + "\n")
    return 0


def _add_games(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    gl = commands.add_parser("games", help="score the games-played distribution")
    gl.add_argument("--data", type=Path, default=DEFAULT_OUT, help="nflverse cache directory")
    gl.add_argument("--seasons", type=parse_seasons, required=True, help="test seasons")
    gl.add_argument("--first-season", type=int, default=2012, help="oldest history season")
    gl.add_argument("--resamples", type=_resamples, default=2000)
    gl.add_argument("--placebo", action="store_true", help="shuffle players' histories")


def _add_rookies(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    rk = commands.add_parser("rookies", help="score first-year stats from draft slot and team")
    rk.add_argument("--data", type=Path, default=DEFAULT_OUT, help="nflverse cache directory")
    rk.add_argument("--seasons", type=parse_seasons, required=True, help="test classes")
    rk.add_argument(
        "--first-season", type=int, default=2002, help="oldest history season (more classes)"
    )
    rk.add_argument("--resamples", type=_resamples, default=2000)
    rk.add_argument("--placebo", action="store_true", help="rotate draft slots between rookies")
    rk.add_argument("--reverse", action="store_true", help="fit later classes (not causal)")


def _rookies(args: argparse.Namespace) -> int:
    try:
        result = rookie_backtest(
            Cache(args.data),
            args.seasons,
            first_season=args.first_season,
            resamples=args.resamples,
            placebo=args.placebo,
            direction="reverse" if args.reverse else "forward",
        )
    except (NflverseError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    if args.placebo:
        print("PLACEBO: draft slots and team features rotated between rookies")
    if args.reverse:
        print("REVERSE: fitted on LATER classes (a diagnostic, not a causal test)")
    print("model minus baseline, squared error per game (negative = model better)")
    for c in result.comparisons:
        print(
            f"{c.position:3} {c.stat:16} {c.challenger:13} vs {c.baseline:13} rd {c.round:3} "
            f"{c.diff.mean:9.3f} "
            f"[{c.diff.low:8.3f}, {c.diff.high:8.3f}]{'*' if c.wins else ' '} "
            f"{c.seasons_better:2}/{c.seasons:<2} n={c.n}"
        )
    return 0


def _games(args: argparse.Namespace) -> int:
    try:
        result = games_backtest(
            Cache(args.data),
            args.seasons,
            first_season=args.first_season,
            resamples=args.resamples,
            placebo=args.placebo,
        )
    except (NflverseError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    if args.placebo:
        print("PLACEBO: player histories shuffled between players")
    print("pooled scores (log score: higher is better; crps: lower is better)")
    for name, scores in result.scores.items():
        print(f"{name:8} log_score {scores['log_score']:8.4f}  crps {scores['crps']:7.4f}")
    print("\nmodel minus baseline (positive = model better)")
    for c in result.comparisons:
        print(
            f"{c.metric:9} vs {c.baseline:8} {c.position or 'all':3} {c.diff.mean:8.4f} "
            f"[{c.diff.low:8.4f}, {c.diff.high:8.4f}]{'*' if c.wins else ' '} "
            f"{c.seasons_better:2}/{c.seasons:<2} n={c.n}"
        )
    print("\nreliability of the model (bin, mean predicted, observed frequency, rows)")
    for b, predicted, observed, n in result.reliability:
        print(f"{b}  {predicted:6.3f}  {observed:6.3f}  {n}")
    return 0


def _team_layer(args: argparse.Namespace) -> int:
    try:
        result = team_backtest(
            Cache(args.data),
            args.seasons,
            first_season=args.first_season,
            resamples=args.resamples,
            placebo=args.placebo,
        )
    except (NflverseError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    if args.placebo:
        print("PLACEBO: team histories shuffled between teams")
    print("target         model        vs           mse diff [interval]        seasons better  mae")
    for c in result.comparisons:
        print(
            f"{c.target:14} {c.model:12} {c.baseline:12} {c.diff.mean:8.2f} "
            f"[{c.diff.low:7.2f}, {c.diff.high:7.2f}]  {c.seasons_better:2}/{c.seasons:<2}  "
            f"{c.model_mae:.2f} vs {c.baseline_mae:.2f}"
        )
    print("\nbias (mean predicted minus actual, per game)")
    for b in result.pooled_bias:
        print(
            f"{b.position:28} n={b.n:4} mean actual {b.mean_actual:6.2f}  bias {b.mean_error:+6.2f}"
        )
    print("\nbias by season")
    keys = sorted({(sb.model, sb.target) for sb in result.season_bias})
    for model, target in keys:
        cells = " ".join(
            f"{sb.season}:{sb.mean_error:+.2f}"
            for sb in result.season_bias
            if (sb.model, sb.target) == (model, target)
        )
        print(f"{model}/{target}: {cells}")
    return 0


OWN_MODELS = ("stat_model", "position_mean")
"""Not yardsticks: a model's own bias is a finding, so it never fails the run, and it is
never the strongest baseline the pass rule is judged against."""


def _print_summaries(result: Backtest, models: Mapping[str, object]) -> dict[str, dict[str, float]]:
    summaries: dict[str, dict[str, float]] = {}
    print("model        pos    n     mse    mae  spearman  top_hit")
    for name in models:
        for pos in (None, *POSITIONS):
            s = summarize(result, name, pos)
            print(
                f"{name:12} {pos or 'all':4} {s.n:5} {s.mse:7.1f} {s.mae:6.2f} "
                f"{s.spearman:8.3f} {s.top_hit:8.3f}"
            )
            summaries[f"{name}/{pos or 'all'}"] = {k: float(v) for k, v in vars(s).items()}
    return summaries


def _print_bias(result: Backtest, models: Mapping[str, object], placebo: bool) -> tuple[int, int]:
    """Print the bias table; return (biased yardstick groups, biased groups of the models)."""
    flagged = model_flagged = 0
    print("\nbias (mean predicted minus actual) by position and rookie/veteran")
    for name in models:
        levels = bias_report(result, name)
        bad = {(b.position, b.rookie) for b in biased(levels)}
        for b in levels:
            mark = "  <-- BIASED" if (b.position, b.rookie) in bad and not placebo else ""
            print(
                f"{name:12} {b.position:3} {'rookie' if b.rookie else 'vet':6} n={b.n:4} "
                f"mean actual {b.mean_actual:6.1f}  bias {b.mean_error:+7.1f}{mark}"
            )
        if placebo:
            continue
        # the gate vouches for the yardsticks; a model's own bias is a finding, not a failure
        if name in OWN_MODELS:
            model_flagged += len(bad)
        else:
            flagged += len(bad)
    return flagged, model_flagged


def _pairs(best: str, stat_model: bool) -> list[tuple[str, str]]:
    pairs = [
        ("three_year", "last_year"),
        ("age_curve", "three_year"),
        ("age_curve", "last_year"),
        ("shrunk", "last_year"),
        ("age_curve", "shrunk"),
        ("three_year", "shrunk"),
    ]
    if stat_model:
        pairs += [("stat_model", name) for name in ("last_year", "age_curve", "shrunk", best)]
        pairs += [("stat_model", "position_mean"), ("shrunk", "position_mean")]
    return list(dict.fromkeys(pairs))  # the strongest can be age_curve: print each pair once


def _comparison_row(c: Comparison, pos: str | None) -> dict[str, object]:
    return {
        "model": c.model,
        "baseline": c.baseline,
        "position": pos or "all",
        "rookie": c.rookie,
        "mean": c.diff.mean,
        "low": c.diff.low,
        "high": c.diff.high,
        "better": c.seasons_better,
        "seasons": c.seasons,
        "passes": pos is None and c.rookie is None and passes(c),
    }


def _print_comparisons(
    result: Backtest, pairs: Sequence[tuple[str, str]], resamples: int
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    print("\npaired squared-error difference (negative = first is better)")
    for model, base in pairs:
        for pos in (None, *POSITIONS):
            c = compare(result, model, base, position=pos, resamples=resamples)
            print(
                f"{model} vs {base} {pos or 'all':4} {c.diff.mean:8.1f} "
                f"[{c.diff.low:8.1f}, {c.diff.high:8.1f}] better in {c.seasons_better}/{c.seasons} "
                f"{'PASS' if pos is None and passes(c) else ''}"
            )
            rows.append(_comparison_row(c, pos))
    return rows


def _print_splits(result: Backtest, best: str, resamples: int) -> list[dict[str, object]]:
    """The stat model against ``shrunk`` (the bar on real history) and the strongest
    baseline, for veterans and for rookies alone, so a gain is seen to come from the players
    it was fitted on (or not)."""
    rows: list[dict[str, object]] = []
    for base in dict.fromkeys(("shrunk", best)):
        print(f"\nstat_model vs {base}, veterans and rookies apart")
        for rookie in (False, True):
            for pos in (None, *POSITIONS):
                c = compare(
                    result, "stat_model", base, position=pos, rookie=rookie, resamples=resamples
                )
                print(
                    f"{'rookies' if rookie else 'veterans'} {pos or 'all':4} {c.diff.mean:8.1f} "
                    f"[{c.diff.low:8.1f}, {c.diff.high:8.1f}] "
                    f"better in {c.seasons_better}/{c.seasons}"
                )
                rows.append(_comparison_row(c, pos))
    return rows


def _backtest(args: argparse.Namespace) -> int:
    if args.out is not None:
        folder = args.out.resolve().parent
        if not folder.is_dir() or not os.access(folder, os.W_OK):
            print(f"failed: cannot write to {folder}", file=sys.stderr)
            return 1  # before the run, not after minutes of work
    cache = Cache(args.data)
    models = baselines()
    if args.stat_model:
        models["stat_model"] = StatModel()
        models["position_mean"] = PositionMean()
    try:
        result = run_backtest(
            cache,
            args.seasons,
            models,
            first_season=args.first_season,
            scoring=args.scoring,
            team_mode=TeamMode(args.team_mode),
            placebo=args.placebo,
            store=SeasonStore(cache),
        )
    except (NflverseError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    print(
        f"{args.scoring} points, test seasons {result.seasons[0]}-{result.seasons[-1]}"
        f"{', PLACEBO' if args.placebo else ''}"
    )
    summaries = _print_summaries(result, models)
    flagged, model_flagged = _print_bias(result, models, args.placebo)
    best = strongest(result, [n for n in models if n not in OWN_MODELS])
    print(f"\nstrongest baseline (lowest MSE on the first half of the test seasons): {best}")
    comparisons = _print_comparisons(result, _pairs(best, args.stat_model), args.resamples)
    if args.stat_model:
        comparisons += _print_splits(result, best, args.resamples)
    if model_flagged:
        print(f"note: {model_flagged} biased group(s) in the models themselves (not a failure)")
    if args.out:
        report = {
            "scoring": args.scoring,
            "seasons": list(result.seasons),
            "team_mode": args.team_mode,
            "placebo": args.placebo,
            "strongest_baseline": best,
            "models": summaries,
            "comparisons": comparisons,
        }
        args.out.write_text(json.dumps(_clean(report), indent=1, allow_nan=False) + "\n")
    if flagged:
        print(f"failed: {flagged} biased group(s); the yardstick is off", file=sys.stderr)
        return 1
    return 0


def run(args: argparse.Namespace) -> int:
    if args.command == "backtest":
        return _backtest(args)
    if args.command == "team-layer":
        return _team_layer(args)
    if args.command == "usage":
        return _usage(args)
    if args.command == "games":
        return _games(args)
    if args.command == "rookies":
        return _rookies(args)
    cache = Cache(args.data)
    print("season  played_last_year  week1  same  moved  new  missing_from_week1")
    try:
        for season in args.seasons:
            # the audited builds first: a leak here must stop the report
            prior = build_asof(cache, season, first_season=args.first_season)
            build_asof(
                cache, season, team_mode=TeamMode.WEEK1_ROSTER, first_season=args.first_season
            )
            r = team_assignment_report(cache, season, first_season=args.first_season, prior=prior)
            print(
                f"{r.season}  {r.prior_team_players:16}  {r.week1_players:5}  {r.same_team:4}  "
                f"{r.moved:5}  {r.new_to_the_league:3}  {r.missing_from_week1:18}"
            )
    except (NflverseError, ValueError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    return 0
