"""Match the dynasty value's ``weight`` and ``horizon`` to what startup drafts pay.

The value (:mod:`ontheclock.dynasty.value`) has two numbers nothing measures in advance:
how much a later season counts (``weight``) and how many seasons count (``horizon``).
The first guess for both is the pair whose ranking agrees best with the market: the
startup-draft ADP of the same season, over the players the market takes early
(:func:`calibrate`). A fair backtest may move them from there; matching the market is
where they start, not proof that they help.

Agreement is Spearman's rank correlation (:func:`~ontheclock.dynasty.value.rank_agreement`)
over the market's top ``top`` players, overall and within each position. The overall
number also depends on the bars (how positions are traded against each other); the
within-position numbers do not, so a pair that only wins overall is suspect.

Every pair is ranked by :func:`~ontheclock.dynasty.rank.rank_options`, the same call the
backtest makes, so the refusal of curves or a rookie map fitted on the ranked season
holds here too.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from pydantic import TypeAdapter

from ontheclock.adapters.sleeper.projections import SleeperStatRow, season_baselines
from ontheclock.domain.models import ScoringSettings
from ontheclock.dynasty.aging import PlayerSeason, age_on, fit_curves, load_births
from ontheclock.dynasty.rank import Candidate, DynastyModel, bars_for, rank_options
from ontheclock.dynasty.rookies import (
    CAREER_SEASONS,
    RookieMap,
    fit_rookie_map,
    rookie_seasons_played,
)
from ontheclock.dynasty.value import DynastySettings, rank_agreement
from ontheclock.prediction.adp import AdpTable

PROJECTION_ROWS = TypeAdapter(list[SleeperStatRow])

WEIGHTS = tuple(round(0.3 + 0.05 * n, 2) for n in range(15))
"""0.3 to 1.0."""
HORIZONS = tuple(range(1, 9))
MIN_SHARED = 3


@dataclass(frozen=True, slots=True)
class Fit:
    weight: float
    horizon: int
    agreement: float
    """Overall, over the market's top players."""
    by_position: Mapping[str, float]
    """Within each position (positions with fewer than 3 shared players left out)."""
    players: int


def market_order(table: AdpTable, positions: Sequence[str], top: int) -> list[tuple[str, str]]:
    """(player id, position) of the table's first ``top`` players at ``positions``, by
    ADP. Ids lose a ``sleeper:`` prefix so they match the stats and player list."""
    if top < MIN_SHARED:
        raise ValueError(f"top must be at least {MIN_SHARED}")
    out: list[tuple[str, str]] = []
    for entry in sorted(table.entries, key=lambda e: (e.adp, e.player_id)):
        position = None if entry.position is None else str(entry.position)
        if position is not None and position in positions:
            out.append((bare_id(entry.player_id), position))
            if len(out) == top:
                break
    return out


def bare_id(player_id: str) -> str:
    return player_id.removeprefix("sleeper:")


def agreement_of(
    ours: Sequence[str], market: Sequence[tuple[str, str]]
) -> tuple[float, dict[str, float], int]:
    """Overall and per-position agreement of ``ours`` with ``market`` (market players
    only), and how many market players ``ours`` ranked."""
    in_market = {player for player, _ in market}
    kept = [player for player in ours if player in in_market]
    overall = rank_agreement(kept, [player for player, _ in market])
    position_of = dict(market)
    by_position: dict[str, float] = {}
    for position in sorted(set(position_of.values())):
        mine = [player for player in kept if position_of[player] == position]
        theirs = [player for player, at in market if at == position]
        if len(mine) >= MIN_SHARED:
            by_position[position] = rank_agreement(mine, theirs)
    return overall, by_position, len(kept)


def calibrate(
    candidates: Sequence[Candidate],
    market: Sequence[tuple[str, str]],
    model: DynastyModel,
    bars: Mapping[str, float],
    *,
    season: int,
    weights: Sequence[float] = WEIGHTS,
    horizons: Sequence[int] = HORIZONS,
) -> list[Fit]:
    """Every (weight, horizon) pair's agreement with ``market``, best overall first
    (ties: shorter horizon, then lower weight: the plainer pair). ``model.settings``
    is ignored; each pair replaces it. Candidates are ranked over the whole pool, then
    cut to the market's players, so a player the market skipped can still push one it
    took down the order."""
    if not weights or not horizons:
        raise ValueError("give at least one weight and one horizon")
    fits: list[Fit] = []
    for horizon in horizons:
        for weight in weights:
            settings = DynastySettings(horizon=horizon, weight=weight)
            order = rank_options(candidates, replace(model, settings=settings), bars, season=season)
            overall, by_position, players = agreement_of(order, market)
            fits.append(Fit(weight, horizon, overall, by_position, players))
    fits.sort(key=lambda fit: (-fit.agreement, fit.horizon, fit.weight))
    return fits


# --------------------------------------------------------------------------- command

BUCKETS = ("ppr", "ppr-sf")
"""Buckets the command offers: later seasons come from full-PPR stats."""
STARTERS_PER_TEAM = {"QB": 1.0, "RB": 2.5, "WR": 3.5, "TE": 1.0}
"""Starters per team at each position in a common lineup (1 QB, 2 RB, 3 WR, 1 TE and
two flex spots shared by RB and WR); a superflex spot adds a QB."""


def starters_for(teams: int, superflex: bool) -> dict[str, int]:
    per_team = dict(STARTERS_PER_TEAM)
    if superflex:
        per_team["QB"] += 1
    return {position: round(teams * count) for position, count in per_team.items()}


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = commands.add_parser(
        "calibrate", help="match the value's weight and horizon to a season's startup ADP"
    )
    parser.add_argument("--adp", type=Path, required=True, help="tables from `dynasty adp`")
    parser.add_argument("--season", type=int, required=True, help="season of the startups")
    parser.add_argument("--bucket", choices=BUCKETS, default="ppr")
    parser.add_argument(
        "--projections", type=Path, required=True, help="the season's preseason projections"
    )
    parser.add_argument("--stats", type=Path, required=True, help="folder of stats-<season>.json")
    parser.add_argument("--players", type=Path, required=True, help="Sleeper's player list")
    parser.add_argument("--games", action="append", default=[], help="SEASON=WEEKS, as for curves")
    parser.add_argument("--top", type=int, default=150, help="market players compared")
    parser.add_argument("--teams", type=int, default=12, help="teams, for the bars")
    parser.add_argument(
        "--veterans", action="store_true", help="use veterans-only startups (no rookies)"
    )
    parser.add_argument("--no-rookie-map", action="store_true", help="rookies age like anyone")
    parser.add_argument(
        "--no-spread", action="store_true", help="later seasons taken as sure (no spread)"
    )
    parser.add_argument("--show", type=int, default=10, help="pairs printed (best first)")


def _table(folder: Path, label: str, season: int, bucket: str) -> AdpTable | None:
    path = folder / f"{label}-{season}-{bucket}.json"
    return AdpTable.load(path) if path.is_file() else None


def _rookie_map(
    args: argparse.Namespace, stats: Mapping[int, Mapping[str, PlayerSeason]]
) -> RookieMap | None:
    if args.no_rookie_map:
        return None
    tables = {
        season: table
        for season in range(args.season - CAREER_SEASONS, args.season)
        if (table := _table(args.adp, "rookie", season, args.bucket)) is not None
    }
    if not tables:
        print("no earlier rookie-draft tables: rookies age like everyone else")
        return None
    rows = rookie_seasons_played(tables, stats, until=args.season - 1)
    return fit_rookie_map(rows, until=args.season - 1)


def candidates_from(
    rows: Sequence[SleeperStatRow],
    scoring: ScoringSettings,
    births: Mapping[str, date],
    rookie_adp: Mapping[str, float],
    season: int,
) -> list[Candidate]:
    board = season_baselines(rows, scoring)
    out: list[Candidate] = []
    for baseline in board.baselines:
        position = None if baseline.position is None else str(baseline.position)
        if position not in STARTERS_PER_TEAM:
            continue
        player_id = bare_id(baseline.player_id)
        born = births.get(player_id)
        out.append(
            Candidate(
                player_id=player_id,
                position=position,
                points=baseline.points,
                age=None if born is None else age_on(born, season),
                rookie_adp=rookie_adp.get(player_id),
            )
        )
    return out


def run(args: argparse.Namespace, stats: Mapping[int, Mapping[str, PlayerSeason]]) -> int:
    if args.top < MIN_SHARED or args.teams < 2 or args.show < 1:
        raise SystemExit(f"--top must be at least {MIN_SHARED}, --teams 2, --show 1")
    label = "startup-veterans" if args.veterans else "startup"
    market_table = _table(args.adp, label, args.season, args.bucket)
    if market_table is None:
        raise SystemExit(f"no {label} table for {args.season} {args.bucket} in {args.adp}")
    births = load_births(args.players)
    curves = fit_curves(stats, births, until=args.season - 1)
    if args.no_spread:
        curves = replace(curves, spread={})
    rookie_map = None if args.veterans else _rookie_map(args, stats)
    rookie_table = (
        None if rookie_map is None else _table(args.adp, "rookie", args.season, args.bucket)
    )
    rookie_adp = (
        {} if rookie_table is None else {bare_id(e.player_id): e.adp for e in rookie_table.entries}
    )
    rows = PROJECTION_ROWS.validate_python(json.loads(args.projections.read_text("utf-8")))
    superflex = args.bucket.endswith("-sf")
    scoring = ScoringSettings(points_per_reception=1.0)
    candidates = candidates_from(rows, scoring, births, rookie_adp, args.season)
    bars = bars_for(candidates, starters_for(args.teams, superflex))
    market = market_order(market_table, tuple(STARTERS_PER_TEAM), args.top)
    model = DynastyModel(curves=curves, rookie_map=rookie_map)
    fits = calibrate(candidates, market, model, bars, season=args.season)
    print(
        f"{market_table.key}: {market_table.drafts} drafts; top {len(market)} market players, "
        f"{fits[0].players} projected; curves to {curves.until}; "
        f"rookie map {'off' if rookie_map is None else f'to {rookie_map.until}'}; spread "
        + (", ".join(f"{p} {v:.0f}" for p, v in sorted(curves.spread.items())) or "off")
        + "; "
        "bars " + ", ".join(f"{p} {b:.0f}" for p, b in sorted(bars.items()))
    )
    one_season = min(
        (fit for fit in fits if fit.horizon == 1), key=lambda fit: fit.weight, default=None
    )
    for fit in [*fits[: args.show], *([one_season] if one_season is not None else [])]:
        positions = " ".join(f"{p} {a:.3f}" for p, a in sorted(fit.by_position.items()))
        print(
            f"  weight {fit.weight:.2f} horizon {fit.horizon}: {fit.agreement:.3f} "
            f"({positions})" + ("  <- this season only" if fit is one_season else "")
        )
    return 0
