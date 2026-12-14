"""``ontheclock dynasty curves``: fit age curves on saved season stats and check them on
the seasons after.

    ontheclock dynasty curves --stats data/stats-history --players players.json \\
        --until 2022 --games 2026=13

``--stats`` is a folder of ``stats-<season>.json`` files (``sleeper stats`` saves them);
``--players`` is Sleeper's player list (birth dates). Every season is stretched to 17
games: seasons before 2021 had 16, and ``--games SEASON=N`` gives a season still being
played (or any other) its number of weeks so far.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from ontheclock.dynasty.aging import (
    POSITIONS,
    PlayerSeason,
    fit_curves,
    fit_flat,
    held_out,
    load_births,
    load_season,
)

GAMES = 17
FIRST_17_GAME_SEASON = 2021
STATS_FILE = re.compile(r"stats-(\d{4})\.json")
MAX_SEASONS = 40


def add_parser(groups: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    dynasty = groups.add_parser("dynasty", help="dynasty leagues: multi-season player value")
    commands = dynasty.add_subparsers(dest="command", required=True)
    curves = commands.add_parser("curves", help="fit age curves and check them on later seasons")
    curves.add_argument("--stats", type=Path, required=True, help="folder of stats-<season>.json")
    curves.add_argument("--players", type=Path, required=True, help="Sleeper's player list")
    curves.add_argument("--until", type=int, required=True, help="last season the fit may see")
    curves.add_argument(
        "--games",
        action="append",
        default=[],
        help="SEASON=WEEKS for a season in progress (default: 16 before 2021, else 17)",
    )
    curves.add_argument(
        "--gap", type=int, action="append", help="seasons ahead to check (default 1, 2, 3)"
    )


def _games(values: list[str]) -> dict[int, int]:
    games: dict[int, int] = {}
    for value in values:
        match = re.fullmatch(r"(\d{4})=(\d{1,2})", value)
        if match is None or not 1 <= int(match[2]) <= GAMES:
            raise SystemExit(f"--games {value!r}: give SEASON=WEEKS, weeks 1 to {GAMES}")
        games[int(match[1])] = int(match[2])
    return games


def season_scale(season: int, games: dict[int, int]) -> float:
    """What stretches ``season``'s totals to 17 games."""
    played = games.get(season, GAMES if season >= FIRST_17_GAME_SEASON else GAMES - 1)
    return GAMES / played


def load_folder(folder: Path, games: dict[int, int]) -> dict[int, dict[str, PlayerSeason]]:
    if not folder.is_dir():
        raise SystemExit(f"--stats {folder} is not a folder")
    found = sorted(
        (int(m[1]), path)
        for path in folder.iterdir()
        if (m := STATS_FILE.fullmatch(path.name)) is not None
    )
    if not found or len(found) > MAX_SEASONS:
        raise SystemExit(f"--stats needs 1 to {MAX_SEASONS} stats-<season>.json files")
    return {season: load_season(path, scale=season_scale(season, games)) for season, path in found}


def run(args: argparse.Namespace) -> int:
    seasons = load_folder(args.stats, _games(args.games))
    births = load_births(args.players)
    curves = fit_curves(seasons, births, until=args.until)
    flat = fit_flat(seasons, births, until=args.until)
    print(
        f"seasons {min(seasons)}-{max(seasons)}, "
        f"fitted up to {args.until} on {curves.pairs} players"
    )
    for position in POSITIONS:
        c = curves.curves[position]
        steps = " ".join(f"{age}:{c.one_season(age):.2f}" for age in range(22, 35, 2))
        print(
            f"  {position}: peak {c.peak:g}, rise {c.rise:+.3f}, fall {c.fall:+.3f} a year; "
            f"one season ahead at age {steps}"
        )
    for gap in args.gap or [1, 2, 3]:
        try:
            check = held_out(curves, flat, seasons, births, gap=gap)
        except ValueError:
            print(f"  {gap} season(s) ahead: no later seasons to check")
            continue
        print(
            f"  {gap} season(s) ahead, {check.players} pairs ({check.distinct_players} "
            f"players): error {check.curve_error:.1f} "
            f"vs {check.flat_error:.1f} without age; squared-error gain "
            f"{check.gain:.0f} +- {check.gain_se:.0f} (clustered by player)"
        )
    return 0
