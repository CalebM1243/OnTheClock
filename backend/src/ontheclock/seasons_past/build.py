"""Makes the season files: ``python -m ontheclock.seasons_past.build`` (from ``backend/``).

Downloads nflverse's regular-season totals, keeps the best :data:`KEPT` at each position in
standard, half and full PPR scoring, and writes ``years/{year}.json``, with each player's
birth date from nflverse's player file. The same input makes the same bytes."""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from ontheclock.adapters.sleeper.projections import STANDARD
from ontheclock.domain.nfl import team_code

FIRST = 1999
LAST = 2025
KEPT = 60
POSITIONS = ("QB", "RB", "WR", "TE", "K")
URL = (
    "https://github.com/nflverse/nflverse-data/releases/download/"
    "stats_player/stats_player_reg_{year}.csv"
)
PLAYERS_URL = "https://github.com/nflverse/nflverse-data/releases/download/players/players.csv"
DATA = Path(__file__).parent / "years"

# Sleeper's key for a stat, and the columns of nflverse's file that add up to it.
_COLUMNS: Mapping[str, tuple[str, ...]] = {
    "pass_cmp": ("completions",),
    "pass_att": ("attempts",),
    "pass_yd": ("passing_yards",),
    "pass_td": ("passing_tds",),
    "pass_int": ("passing_interceptions",),
    "pass_2pt": ("passing_2pt_conversions",),
    "pass_fd": ("passing_first_downs",),
    "rush_att": ("carries",),
    "rush_yd": ("rushing_yards",),
    "rush_td": ("rushing_tds",),
    "rush_2pt": ("rushing_2pt_conversions",),
    "rush_fd": ("rushing_first_downs",),
    "rec": ("receptions",),
    "rec_tgt": ("targets",),
    "rec_yd": ("receiving_yards",),
    "rec_td": ("receiving_tds",),
    "rec_2pt": ("receiving_2pt_conversions",),
    "rec_fd": ("receiving_first_downs",),
    "fum_lost": ("fumbles_lost_total",),
    "fum_rec_td": ("fumble_recovery_tds",),
    "st_td": ("special_teams_tds",),
    "fgm_0_19": ("fg_made_0_19",),
    "fgm_20_29": ("fg_made_20_29",),
    "fgm_30_39": ("fg_made_30_39",),
    "fgm_40_49": ("fg_made_40_49",),
    "fgm_50_59": ("fg_made_50_59",),
    "fgm_60p": ("fg_made_60_",),
    "fgmiss": ("fg_missed", "fg_blocked"),
    "xpm": ("pat_made",),
    "xpmiss": ("pat_missed", "pat_blocked"),
}
KEYS = (*_COLUMNS, "fgm_50p")
# Clubs that have moved since, under the name of the year (before the season given).
_MOVED = {"LAR": (2016, "STL"), "LAC": (2017, "SD"), "LV": (2020, "OAK")}


def _number(text: str | None) -> float:
    try:
        value = float(text or 0)
    except ValueError:
        return 0.0
    return value if math.isfinite(value) else 0.0


def stats_of(row: Mapping[str, str]) -> dict[str, float]:
    """A row's stats by Sleeper's keys; zeros left out."""
    stats = {
        key: sum(_number(row.get(column)) for column in columns)
        for key, columns in _COLUMNS.items()
    }
    stats["fgm_50p"] = stats["fgm_50_59"] + stats["fgm_60p"]
    return {key: value for key, value in stats.items() if value}


def standard_points(stats: Mapping[str, float]) -> float:
    return math.fsum(STANDARD.get(key, 0.0) * value for key, value in stats.items())


def club_then(raw: str, year: int) -> str | None:
    club = team_code(raw)
    moved = None if club is None else _MOVED.get(club)
    return moved[1] if moved and year < moved[0] else club


def best_of(
    year: int, rows: Iterable[Mapping[str, str]], born: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """The season's file: everyone among the best :data:`KEPT` of a position in any of
    the three usual scorings, as ``[id, name, position, club, games, stats, birth date]``."""
    by_position: dict[str, list[tuple[str, list[Any], dict[str, float]]]] = {}
    for row in rows:
        position = row.get("position", "")
        games = int(_number(row.get("games")))
        if position not in POSITIONS or games < 1 or row.get("season_type") != "REG":
            continue
        stats = stats_of(row)
        entry = [
            row["player_id"],
            row["player_display_name"],
            position,
            club_then(row.get("recent_team", ""), year),
            games,
        ]
        by_position.setdefault(position, []).append((row["player_id"], entry, stats))
    players: list[list[Any]] = []
    for position in POSITIONS:
        found = by_position.get(position, [])
        keep: set[str] = set()
        for per_catch in (0.0, 0.5, 1.0):
            ranked = sorted(
                found,
                key=lambda p: (-(standard_points(p[2]) + per_catch * p[2].get("rec", 0.0)), p[0]),
            )
            keep.update(player_id for player_id, _, _ in ranked[:KEPT])
        for player_id, entry, stats in sorted(found, key=lambda p: p[0]):
            if player_id in keep:
                values = [_whole(stats.get(key, 0.0)) for key in KEYS]
                while values and not values[-1]:
                    values.pop()
                players.append([*entry, values, (born or {}).get(player_id) or None])
    return {"year": year, "keys": list(KEYS), "players": players}


def _whole(value: float) -> float | int:
    return int(value) if value == int(value) else value


def text_of(held: Mapping[str, Any]) -> str:
    """One player a line, so a change to the file can be read."""
    pack = json.JSONEncoder(separators=(",", ":"), ensure_ascii=False).encode
    players = ",\n".join(pack(player) for player in held["players"])
    return f'{{"year":{held["year"]},"keys":{pack(held["keys"])},"players":[\n{players}\n]}}\n'


def read_rows(year: int, source: Path | None) -> list[dict[str, str]]:
    if source is None:
        response = httpx.get(URL.format(year=year), follow_redirects=True, timeout=60.0)
        response.raise_for_status()
        text = response.text
    else:
        text = (source / f"stats_player_reg_{year}.csv").read_text(encoding="utf-8")
    return list(csv.DictReader(io.StringIO(text)))


def read_born(source: Path | None) -> dict[str, str]:
    """Birth dates by nflverse's id; a player with none or an odd one is left out."""
    if source is None:
        response = httpx.get(PLAYERS_URL, follow_redirects=True, timeout=120.0)
        response.raise_for_status()
        text = response.text
    else:
        text = (source / "players.csv").read_text(encoding="utf-8")
    born = {}
    for row in csv.DictReader(io.StringIO(text)):
        try:
            born[row["gsis_id"]] = date.fromisoformat(row["birth_date"]).isoformat()
        except (KeyError, ValueError):
            continue
    born.pop("", None)
    return born


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="source", type=Path, help="a folder of the downloads")
    parser.add_argument("--out", type=Path, default=DATA)
    parser.add_argument("--years", type=int, nargs="*", default=list(range(FIRST, LAST + 1)))
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    born = read_born(args.source)
    for year in args.years:
        held = best_of(year, read_rows(year, args.source), born)
        (args.out / f"{year}.json").write_text(text_of(held), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
