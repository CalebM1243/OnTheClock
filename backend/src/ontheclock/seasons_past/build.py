"""Makes the season files: ``python -m ontheclock.seasons_past.build`` (from ``backend/``).

Downloads nflverse's regular-season totals, keeps the best :data:`KEPT` at each position in
standard, half and full PPR scoring, and writes ``years/{year}.json``, with each player's
birth date from nflverse's player file. The same input makes the same bytes.

``--ids`` then makes ``sleeper_ids.json``: which of those players has which number at
Sleeper, from nflverse's rosters (:data:`ROSTERS`), so that a player still around can be
shown with his face."""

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
from ontheclock.seasons_past.last import LAST_SEASON

FIRST = 1999
LAST = LAST_SEASON
KEPT = 60
POSITIONS = ("QB", "RB", "WR", "TE", "K")
URL = (
    "https://github.com/nflverse/nflverse-data/releases/download/"
    "stats_player/stats_player_reg_{year}.csv"
)
PLAYERS_URL = "https://github.com/nflverse/nflverse-data/releases/download/players/players.csv"
DATA = Path(__file__).parent / "years"
IDS = Path(__file__).parent / "sleeper_ids.json"
ROSTER_URL = "https://github.com/nflverse/nflverse-data/releases/download/rosters/roster_{year}.csv"
FIRST_ROSTER = 2018
"""Rosters with Sleeper's numbers, from here to the season after the last one; whoever is
still around is on one of them."""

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


def ids_of(rows: Iterable[Mapping[str, str]], wanted: Iterable[str]) -> dict[str, str]:
    """nflverse's number to Sleeper's, for the ``wanted``, only where each has one of the
    other across every roster: never by name."""
    theirs: dict[str, set[str]] = {}
    ours: dict[str, set[str]] = {}
    for row in rows:
        gsis, sleeper = row.get("gsis_id") or "", (row.get("sleeper_id") or "").split(".")[0]
        if gsis and sleeper.isdecimal():
            theirs.setdefault(gsis, set()).add(sleeper)
            ours.setdefault(sleeper, set()).add(gsis)
    found: dict[str, str] = {}
    for gsis in sorted(set(wanted) & set(theirs)):
        sleeper = min(theirs[gsis])
        if len(theirs[gsis]) == 1 and len(ours[sleeper]) == 1:
            found[gsis] = sleeper
    return found


def _download(url: str) -> str:
    response = httpx.get(url, follow_redirects=True, timeout=60.0)
    response.raise_for_status()
    return response.text


def _roster(year: int, source: Path | None, optional: bool) -> str:
    """A year's roster file; an ``optional`` one that isn't there yet is empty."""
    try:
        if source is None:
            return _download(ROSTER_URL.format(year=year))
        return (source / f"roster_{year}.csv").read_text(encoding="utf-8")
    except FileNotFoundError:
        if optional:
            return ""
        raise
    except httpx.HTTPStatusError as error:
        if optional and error.response.status_code == 404:
            return ""
        raise


def write_ids(folder: Path, out: Path, source: Path | None, last: int = LAST) -> None:
    wanted = {
        player[0]
        for path in folder.glob("[0-9][0-9][0-9][0-9].json")
        for player in json.loads(path.read_text(encoding="utf-8"))["players"]
    }
    rows: list[dict[str, str]] = []
    for year in range(FIRST_ROSTER, last + 2):
        text = _roster(year, source, optional=year > last)
        rows.extend(csv.DictReader(io.StringIO(text)))
    held = json.dumps(ids_of(rows, wanted), separators=(",", ":"))
    out.write_text(held + "\n", encoding="utf-8", newline="\n")


def read_rows(year: int, source: Path | None) -> list[dict[str, str]]:
    if source is None:
        text = _download(URL.format(year=year))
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
    parser.add_argument("--ids", action="store_true", help="only sleeper_ids.json")
    args = parser.parse_args(argv)
    if args.ids:
        write_ids(args.out, args.out.parent / IDS.name, args.source)
        return
    args.out.mkdir(parents=True, exist_ok=True)
    born = read_born(args.source)
    for year in args.years:
        held = best_of(year, read_rows(year, args.source), born)
        (args.out / f"{year}.json").write_text(text_of(held), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
