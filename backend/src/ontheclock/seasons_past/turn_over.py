"""Turns the past-season pages over to a finished season, once a year:
``python -m ontheclock.seasons_past.turn_over 2026`` (from ``backend/``). When to run it
and what to look at: ``docs/PAST_SEASONS.md``.

Downloads, checks that the season is whole, builds every file aside, and only then writes
them: a run that stops changes nothing. A second run on the same downloads writes nothing.
The daily puzzle's order is left alone, so no day already played changes."""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import shutil
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Final

import httpx

from ontheclock.ffc.snapshot import Fetch, http_fetch
from ontheclock.nflverse.cache import NflverseError
from ontheclock.past_year import data as past_year
from ontheclock.seasons_past import build, last, leaders, rounds

REPO: Final = Path(__file__).parents[4]
SEASONS: Final = Path("backend/src/ontheclock/seasons_past")
WORDS: Final = (
    Path("clients/src/past-year/help.json"),
    Path("clients/src/dashboard/past-year/page.json"),
)
"""Files whose words name the years."""
MIN_WEEKS: Final = 18
MIN_LINES: Final = 1000

Weekly = Callable[[int], Iterable[Mapping[str, str]]]


class StopError(Exception):
    """Why nothing was written."""


def check_season(rows: list[dict[str, str]], weeks: set[int], year: int) -> None:
    """The season's totals and the weeks nflverse has a line for."""
    if len(weeks) < MIN_WEEKS:
        raise StopError(f"{year} has {len(weeks)} of {MIN_WEEKS} weeks: not over, or not all in")
    players = sum(row.get("season_type") == "REG" for row in rows)
    if players < MIN_LINES:
        raise StopError(f"{year} has only {players} players: the file looks cut short")


def say_years(text: str, year: int) -> str:
    """The words of a page with ``year`` as the last one."""
    first = past_year.FIRST
    text = re.sub(rf"\b{first} to \d{{4}}", f"{first} to {year}", text)
    listed = " ".join(str(y) for y in range(first, year + 1))
    return re.sub(rf"\b{first}(?: \d{{4}})+", listed, text)


def _weekly_from(source: Path) -> Weekly:
    def rows(year: int) -> Iterable[Mapping[str, str]]:
        text = (source / f"stats_player_week_{year}.csv").read_text(encoding="utf-8")
        return [r for r in csv.DictReader(io.StringIO(text)) if r["season_type"] == "REG"]

    return rows


def _saved(source: Path) -> Fetch:
    """Their answers from files named as :func:`.rounds.read_year` reads them."""

    def fetch(url: str) -> tuple[int, bytes]:
        found = re.search(r"/([a-z-]+)\?teams=\d+&year=(\d{4})", url)
        path = None if found is None else source / f"{found[1]}-{found[2]}.json"
        return (200, path.read_bytes()) if path and path.exists() else (404, b"")

    return fetch


def _build(year: int, aside: Path, repo: Path, source: Path | None, weekly: Weekly) -> None:
    """Every new file under ``aside``, laid out as in the repository."""
    try:
        rows = build.read_rows(year, source)
        lines = list(weekly(year))
    except (OSError, httpx.HTTPError, NflverseError) as error:
        raise StopError(f"nflverse's file for {year} can't be read: {error}") from None
    check_season(rows, {int(line["week"]) for line in lines}, year)
    fetch = http_fetch if source is None else _saved(source)
    pause = time.sleep if source is None else (lambda _: None)
    try:  # Draft a past year reads the year on the server: see that it can
        picks = past_year.usual_picks(year, fetch, pause)
        past_year.join(year, picks, past_year.played_in(lines))
    except past_year.YearUnavailableError as error:
        raise StopError(f"Draft a past year can't open {year}: {error}") from None
    seasons = aside / SEASONS / "years"
    shutil.copytree(repo / SEASONS / "years", seasons)
    held = build.best_of(year, rows, build.read_born(source))
    (seasons / f"{year}.json").write_text(build.text_of(held), encoding="utf-8", newline="\n")
    build.write_ids(seasons, aside / SEASONS / "sleeper_ids.json", source, year)
    table = rounds.build(source, last=year, seasons=leaders.every_season(seasons))
    without = [s for s, t in table["scorings"].items() if year not in t["years"]]
    if without:
        raise StopError(f"no usual picks of {year} for {', '.join(without)}")
    (aside / SEASONS / "rounds.json").write_text(
        rounds.text_of(table), encoding="utf-8", newline="\n"
    )
    (aside / SEASONS / "last_season.json").write_text(
        json.dumps({"lastSeason": year}) + "\n", encoding="utf-8", newline="\n"
    )
    for name in WORDS:
        (aside / name).parent.mkdir(parents=True, exist_ok=True)
        words = say_years((repo / name).read_text(encoding="utf-8"), year)
        (aside / name).write_text(words, encoding="utf-8", newline="\n")


def turn_over(
    year: int,
    *,
    repo: Path = REPO,
    source: Path | None = None,
    weekly: Weekly | None = None,
    held: int = last.LAST_SEASON,
) -> list[str]:
    """Writes what differs and names it. ``year`` is the season after the one held, or the
    one held, to build it again after nflverse's late corrections."""
    if year not in (held, held + 1):
        raise StopError(f"the pages hold {held}: turn over to {held + 1}, not {year}")
    if weekly is None:
        weekly = past_year.weekly_rows if source is None else _weekly_from(source)
    changed: list[str] = []
    with tempfile.TemporaryDirectory(prefix="turn-over-") as folder:
        aside = Path(folder)
        _build(year, aside, repo, source, weekly)
        for new in sorted(p for p in aside.rglob("*") if p.is_file()):
            name = new.relative_to(aside)
            old = repo / name
            if old.exists() and old.read_bytes() == new.read_bytes():
                continue
            shutil.copyfile(new, old)
            changed.append(name.as_posix())
    return changed


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("year", type=int, help="the season that has just ended")
    parser.add_argument("--from", dest="source", type=Path, help="a folder of the downloads")
    options = parser.parse_args(argv)
    try:
        changed = turn_over(options.year, source=options.source)
    except StopError as error:
        raise SystemExit(f"Nothing was changed: {error}.") from None
    print(*(changed or ["Nothing differs."]), sep="\n")
    if changed:
        print("Next: docs/PAST_SEASONS.md says what to look at.")


if __name__ == "__main__":
    main()
