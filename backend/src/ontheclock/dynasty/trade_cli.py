"""``ontheclock dynasty trade-fit``: fit the trade value chart's curves on dynasty ADP
tables (from ``dynasty adp``) and season stats, print the held-out checks, and save the
curves the server reads (``dynasty/trade_chart.json``)::

    ontheclock dynasty trade-fit --adp data/dynasty-adp --stats data/stats-history \\
        --games 2026=13 --out backend/src/ontheclock/dynasty/trade_chart.json

Only startups (players) and rookie drafts (picks) whose three seasons have all been
played are used; ``--games`` stretches a season still being played to 17 games, as for
``dynasty curves``. Points are full PPR, so the 1QB chart is fitted on the PPR tables and
the superflex chart on the PPR superflex ones.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from ontheclock.dynasty.aging import PlayerSeason
from ontheclock.dynasty.trade_fit import (
    HORIZON,
    PICK_PLACES,
    PLAYER_PLACES,
    Followed,
    fit_picks,
    fit_players,
    follow,
    held_out_players,
    package_check,
    picks_left_out,
)
from ontheclock.dynasty.trade_value import (
    BUCKET,
    ChartFile,
    FormatCurves,
    MarginRow,
    TradeFormat,
)
from ontheclock.prediction.adp import AdpTable

MIN_TRAIN_SEASONS = 2
"""Seasons a held-out check needs before the one it scores."""


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = commands.add_parser(
        "trade-fit", help="fit the dynasty trade value chart on dynasty drafts and stats"
    )
    parser.add_argument("--adp", type=Path, required=True, help="tables from `dynasty adp`")
    parser.add_argument("--stats", type=Path, required=True, help="folder of stats-<season>.json")
    parser.add_argument("--games", action="append", default=[], help="SEASON=WEEKS, as for curves")
    parser.add_argument("--out", type=Path, required=True, help="chart file to write")


def _tables(folder: Path, kind: str, bucket: str) -> dict[int, AdpTable]:
    tables: dict[int, AdpTable] = {}
    for path in sorted(folder.glob(f"{kind}-*-{bucket}.json")):
        season = path.name[len(kind) + 1 : len(kind) + 5]
        if season.isdecimal() and path.name == f"{kind}-{season}-{bucket}.json":
            tables[int(season)] = AdpTable.load(path)
    return tables


def followed(
    tables: Mapping[int, AdpTable],
    seasons: Mapping[int, Mapping[str, PlayerSeason]],
    *,
    superflex: bool,
    places: int,
) -> dict[int, list[Followed]]:
    out = {}
    for season, table in sorted(tables.items()):
        rows = follow(table, season, seasons, superflex=superflex, places=places)
        if rows:
            out[season] = rows
    return out


def fit_format(
    fmt: TradeFormat,
    adp: Path,
    seasons: Mapping[int, Mapping[str, PlayerSeason]],
    report: list[str],
) -> tuple[FormatCurves, str]:
    bucket = BUCKET[fmt]
    superflex = fmt is TradeFormat.SUPERFLEX
    startups = followed(
        _tables(adp, "startup", bucket), seasons, superflex=superflex, places=PLAYER_PLACES
    )
    rookies = followed(
        _tables(adp, "rookie", bucket), seasons, superflex=superflex, places=PICK_PLACES
    )
    if len(startups) < MIN_TRAIN_SEASONS + 1 or len(rookies) < 2:
        raise SystemExit(f"{fmt}: too few seasons with all {HORIZON} seasons played")
    players = fit_players([r for rows in startups.values() for r in rows])
    picks = fit_picks([r for rows in rookies.values() for r in rows])
    report.append(
        f"{fmt} ({bucket}): startups {min(startups)}-{max(startups)}, rookie classes "
        f"{min(rookies)}-{max(rookies)}"
    )
    report.append(f"  players: {players.scale:.1f} x exp(-place / {players.decay:g})")
    report.append(
        f"  picks: {picks.fast_scale:.1f} x exp(-place / {picks.fast_decay:g}) + "
        f"{picks.slow_scale:.1f} x exp(-place / {picks.slow_decay:g})"
    )
    tests = sorted(startups)[MIN_TRAIN_SEASONS:]
    totals: dict[float, list[int]] = {}
    for test in tests:
        held = held_out_players(startups, test)
        report.append(
            f"  held out {test}: {held.players} players, error {held.curve_error:.1f} vs "
            f"{held.flat_error:.1f} for one flat value"
        )
        check = package_check(startups, test)
        share = check.chart_right / check.disagreements if check.disagreements else 0.0
        report.append(
            f"    made-up trades: {check.trades}; chart vs straight line disagree on "
            f"{check.disagreements}, chart right on {share:.1%}"
        )
        for edge, n, ok in check.margins:
            totals.setdefault(edge, [0, 0])
            totals[edge][0] += n
            totals[edge][1] += ok
    margins = _cumulative(totals)
    for row in margins:
        report.append(
            f"  lead >= {row.lead:.0%}: {row.trades} trades, favored side right {row.right:.1%}"
        )
    for pick in picks_left_out(rookies):
        predicted = " ".join(f"{v:.0f}" for v in pick.predicted)
        real = " ".join(f"{v:.0f}" for v in pick.real)
        report.append(
            f"  rookie class {pick.season} left out, per round: {predicted} vs {real} real"
        )
    fitted_on = (
        f"{bucket} startups {min(startups)}-{max(startups)}, rookie classes "
        f"{min(rookies)}-{max(rookies)}"
    )
    return FormatCurves(players=players, picks=picks, margins=margins), fitted_on


def _cumulative(totals: Mapping[float, Sequence[int]]) -> tuple[MarginRow, ...]:
    """Bucket counts -> 'lead at least this much' rows."""
    rows = []
    for edge in sorted(totals):
        n = sum(totals[e][0] for e in totals if e >= edge)
        ok = sum(totals[e][1] for e in totals if e >= edge)
        rows.append(MarginRow(lead=edge, trades=n, right=round(ok / n, 3) if n else 0.0))
    return tuple(rows)


def run(args: argparse.Namespace, seasons: Mapping[int, Mapping[str, PlayerSeason]]) -> int:
    if not args.adp.is_dir():
        raise SystemExit(f"--adp {args.adp} is not a folder")
    report: list[str] = []
    formats: dict[TradeFormat, FormatCurves] = {}
    fitted: list[str] = []
    for fmt in TradeFormat:
        formats[fmt], on = fit_format(fmt, args.adp, seasons, report)
        fitted.append(on)
    chart = ChartFile(horizon=HORIZON, fitted_on="; ".join(fitted), formats=formats)
    args.out.write_text(
        json.dumps(chart.model_dump(mode="json"), indent=1) + "\n", encoding="utf-8"
    )
    print("\n".join(report))
    print(f"wrote {args.out}")
    return 0
