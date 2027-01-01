"""What each draft round has given: ``python -m ontheclock.seasons_past.rounds`` (from
``backend/``), run by hand once a year after :mod:`.build` has made the new season's file.

Reads the usual draft spot of each player from Fantasy Football Calculator
(https://fantasyfootballcalculator.com), one year at a time and a second or more apart,
finds where he finished that season in :mod:`.build`'s files, and writes ``rounds.json``:
**counts**, and the names of the best and worst picks of each round. Their numbers stay
out of the repository, as :mod:`ontheclock.ffc.snapshot` explains. Shown only; no advice
reads it."""

from __future__ import annotations

import argparse
import json
import re
import time
from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Any

from ontheclock.adapters.sleeper.projections import league_table, played_scorer
from ontheclock.domain.models import ScoringSettings
from ontheclock.ffc.snapshot import BASE_URL, CALL_GAP_SECONDS, Fetch, http_fetch
from ontheclock.seasons_past.last import LAST_SEASON
from ontheclock.seasons_past.leaders import Season, every_season

FIRST = 2015
LAST = LAST_SEASON
TEAMS = 12
ROUNDS = 15
POSITIONS = ("QB", "RB", "WR", "TE")
SCORINGS: Mapping[str, tuple[str, float]] = {
    "ppr": ("ppr", 1.0),
    "half": ("half-ppr", 0.5),
    "std": ("standard", 0.0),
}
"""Ours: theirs, and the points a catch is worth."""
CUTS = (12, 24, 36)
NAMED = 3
"""How many of a round's best and worst picks are named."""
DEEPEST = 60
"""The season files hold this many at a position, so a lower finish is only "lower"."""
MIN_PLAYERS = 50
FILE = Path(__file__).parent / "rounds.json"

# Their spelling, ours: a nickname or a first name the two write differently.
_ALIASES: Mapping[str, str] = {"joshuapalmer": "joshpalmer", "hollywoodbrown": "marquisebrown"}
_SUFFIX = re.compile(r"\b(jr|sr|ii|iii|iv|v)\b\.?")


def plain_name(name: str) -> str:
    """A name with no suffix, dots, spaces or capitals: "A.J. Brown Jr." is "ajbrown"."""
    bare = re.sub(r"[^a-z]", "", _SUFFIX.sub("", name.lower()))
    return _ALIASES.get(bare, bare)


def finishes(
    seasons: Sequence[Season], per_catch: float
) -> Mapping[tuple[str, str], tuple[int, Season]]:
    """By name and position: the place of each player of one season at his position, and
    his season. Two of one name: the better one, who is the one people drafted."""
    scoring = ScoringSettings(points_per_reception=per_catch, passing_td_points=4.0)
    score = played_scorer(league_table(scoring))
    found: dict[tuple[str, str], tuple[int, Season]] = {}
    for position in POSITIONS:
        here = [s for s in seasons if s.position == position]
        here.sort(key=lambda s: (-score(s.stats), s.name, s.player_id))
        for place, season in enumerate(here, start=1):
            found.setdefault((plain_name(season.name), position), (place, season))
    return found


def elsewhere(
    seasons: Sequence[Season], per_catch: float, name: str, position: str
) -> tuple[int, Season] | None:
    """Drafted at one position, filed under another (a receiver the records call a tight
    end): where his points would have placed him at the one he was drafted at."""
    scoring = ScoringSettings(points_per_reception=per_catch, passing_td_points=4.0)
    score = played_scorer(league_table(scoring))
    his = next(
        (s for s in seasons if s.position in POSITIONS and plain_name(s.name) == plain_name(name)),
        None,
    )
    if his is None:
        return None
    ahead = sum(s.position == position and score(s.stats) > score(his.stats) for s in seasons)
    return ahead + 1, his


def round_of(adp: float) -> int:
    return int((adp - 1) // TEAMS) + 1


def _known(years: Mapping[int, Sequence[Season]]) -> Mapping[tuple[str, str], str]:
    """Anyone's id by name and position, from whichever year has him: the newest wins."""
    return {
        (plain_name(s.name), s.position): s.player_id for year in sorted(years) for s in years[year]
    }


def picks_of(
    year: int,
    drafted: Sequence[Mapping[str, Any]],
    seasons: Sequence[Season],
    per_catch: float,
    known: Mapping[tuple[str, str], str],
) -> list[dict[str, Any]]:
    """One year's drafted players, each with his round and where he finished (``None``:
    not among the best :data:`DEEPEST`, hurt or poor)."""
    placed = finishes(seasons, per_catch)
    out = []
    for one in drafted:
        position, name, adp = one.get("position"), one.get("name"), one.get("adp")
        if position not in POSITIONS or not isinstance(name, str):
            continue
        if not isinstance(adp, int | float) or not 1 <= adp < TEAMS * ROUNDS + 1:
            continue
        key = (plain_name(name), position)
        found = placed.get(key) or elsewhere(seasons, per_catch, name, position)
        place = None if found is None or found[0] > DEEPEST else found[0]
        out.append(
            {
                "year": year,
                "round": round_of(adp),
                "position": position,
                "adp": adp,
                "name": name if found is None else found[1].name,
                "player_id": known.get(key) if found is None else found[1].player_id,
                "team": None if found is None else found[1].team,
                "place": place,
            }
        )
    return out


def _named(picks: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "playerId": p["player_id"],
            "name": p["name"],
            "team": p["team"],
            "year": p["year"],
            "place": p["place"],
        }
        for p in picks
    ]


def cell_of(position: str, picks: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """One round at one position. The best are the highest finishes, the later pick first
    among equals; the worst the lowest, the earlier pick first among equals."""
    lowest = DEEPEST + 1
    place = {id(p): lowest if p["place"] is None else p["place"] for p in picks}
    best = sorted(picks, key=lambda p: (place[id(p)], -p["adp"], p["year"], p["name"]))[:NAMED]
    named = {id(p) for p in best}
    worst = sorted(
        (p for p in picks if id(p) not in named),
        key=lambda p: (-place[id(p)], p["adp"], -p["year"], p["name"]),
    )[:NAMED]
    return {
        "position": position,
        "drafted": len(picks),
        **{f"top{cut}": sum(place[id(p)] <= cut for p in picks) for cut in CUTS},
        "best": _named(best),
        "worst": _named(worst),
    }


def table_of(picks: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "round": number,
            "cells": [
                cell_of(
                    position,
                    [p for p in picks if p["round"] == number and p["position"] == position],
                )
                for position in POSITIONS
            ],
        }
        for number in sorted({p["round"] for p in picks})
    ]


def read_year(theirs: str, year: int, source: Path | None, fetch: Fetch) -> list[Any] | None:
    """The year's drafted players, or ``None`` when they have no such year."""
    if source is None:
        status, body = fetch(f"{BASE_URL}/{theirs}?teams={TEAMS}&year={year}")
        time.sleep(CALL_GAP_SECONDS)
        if status != 200:
            raise SystemExit(f"{theirs} {year}: HTTP {status}")
    else:
        body = (source / f"{theirs}-{year}.json").read_bytes()
    answer = json.loads(body)
    players = answer.get("players") if isinstance(answer, dict) else None
    if not isinstance(players, list) or len(players) < MIN_PLAYERS:
        return None
    return players


def build(
    source: Path | None = None,
    fetch: Fetch = http_fetch,
    *,
    last: int | None = None,
    seasons: Mapping[int, Sequence[Season]] | None = None,
) -> dict[str, Any]:
    """The whole file. Prints whom it could not find in rounds 1 to 3, to check that each
    was hurt or poor and not spelled another way."""
    last = LAST if last is None else last
    seasons = every_season() if seasons is None else seasons
    known = _known(seasons)
    scorings: dict[str, Any] = {}
    for scoring, (theirs, per_catch) in SCORINGS.items():
        years: list[int] = []
        picks: list[dict[str, Any]] = []
        for year in range(FIRST, last + 1):
            drafted = read_year(theirs, year, source, fetch)
            if drafted is None:
                print(f"{theirs} {year}: none")
                continue
            years.append(year)
            picks += picks_of(year, drafted, seasons[year], per_catch, known)
        missing = [
            f"{p['name']} {p['year']}" for p in picks if p["place"] is None and p["round"] <= 3
        ]
        print(f"{scoring}: not in the best {DEEPEST}, rounds 1 to 3: {', '.join(missing)}")
        scorings[scoring] = {"years": years, "rounds": table_of(picks)}
    return {"teams": TEAMS, "scorings": scorings}


def text_of(held: Mapping[str, Any]) -> str:
    return json.dumps(held, separators=(",", ":"), ensure_ascii=False) + "\n"


@cache
def held(path: Path = FILE) -> Mapping[str, Any]:
    """Read once: the file only changes with the server."""
    loaded: Mapping[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Count what each draft round has given.")
    parser.add_argument("--source", type=Path, help="saved answers, {format}-{year}.json")
    parser.add_argument("--out", type=Path, default=FILE)
    options = parser.parse_args(argv)
    options.out.write_text(text_of(build(options.source)), encoding="utf-8")


if __name__ == "__main__":
    main()
