"""One finished year for :mod:`ontheclock.past_year`: who was drafted then and what each of
them scored, week by week.

The usual picks are Fantasy Football Calculator's (https://fantasyfootballcalculator.com,
free to use with a mention), the games nflverse's (CC BY 4.0). A year never changes, so each
is read once, when somebody first asks for it, and kept on the volume as one small file.
Their numbers stay out of the repository, as :mod:`ontheclock.ffc.snapshot` explains.

``python -m ontheclock.past_year.data`` reads every year and says who was not found."""

from __future__ import annotations

import gzip
import json
import logging
import math
import os
import tempfile
import threading
import time
from bisect import bisect_left
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Final

from ontheclock.domain.nfl import team_code
from ontheclock.ffc.snapshot import BASE_URL, CALL_GAP_SECONDS, Fetch, http_fetch
from ontheclock.news.gdelt import SUFFIXES, words
from ontheclock.nflverse.cache import Cache, NflverseError
from ontheclock.seasons_past.build import club_then, standard_points, stats_of

log = logging.getLogger(__name__)

FIRST: Final = 2015
LAST: Final = 2025
"""2026 joins once January's test of that season has run (#247)."""
FOLDER: Final = "past_year"
VERSION: Final = 1
"""Part of the file's name: a changed layout is read anew."""
POSITIONS: Final = ("QB", "RB", "WR", "TE")
PER_CATCH: Final[Mapping[str, float]] = {"ppr": 1.0, "half": 0.5, "std": 0.0}
_THEIRS: Final[Mapping[str, str]] = {"ppr": "ppr", "half": "half-ppr", "std": "standard"}
NO_HALF_BEFORE: Final = 2018
MIN_LISTED: Final = 156
"""Twelve teams of thirteen."""
MOST_MISSING: Final = 10
"""More names than this without a single game that year means one of the two files is off
(at most 6 were missing when this was written, every one of them hurt all year)."""
RETRY_SECONDS: Final = 120.0

# Their spelling, nflverse's: a nickname or a first name the two write differently.
_ALIASES: Final[Mapping[str, str]] = {
    "hollywoodbrown": "marquisebrown",
    "joshuapalmer": "joshpalmer",
}


class YearUnavailableError(Exception):
    """A year that can't be read just now."""


@dataclass(frozen=True, slots=True)
class Man:
    id: str
    name: str
    position: str
    club: str | None
    """At the start of that season, under its name then."""
    bye: int | None
    picks: Mapping[str, tuple[float, float]]
    """By scoring: his usual pick in drafts of twelve, and how widely it varied."""
    off: tuple[int, ...]
    """The weeks the club he was at had no game."""
    weeks: Mapping[int, tuple[float, float]]
    """The weeks he has a line: points without catches, and catches."""
    places: Mapping[str, int]
    """By scoring: where the whole season put him at his position. None: no game."""

    def points(self, week: int, scoring: str) -> float | None:
        """``None``: no line that week."""
        line = self.weeks.get(week)
        return None if line is None else round(line[0] + PER_CATCH[scoring] * line[1], 2)


@dataclass(frozen=True, slots=True)
class Year:
    year: int
    men: tuple[Man, ...]

    @property
    def regular_weeks(self) -> int:
        """Weeks before the playoffs. The NFL season was a week shorter before 2021."""
        return 13 if self.year < 2021 else 14

    @property
    def last_week(self) -> int:
        return self.regular_weeks + 2


def name_key(name: str) -> str:
    """ "A.J. Brown Jr." is "ajbrown"."""
    parts = words(name)
    while parts and parts[-1] in SUFFIXES:
        parts.pop()
    bare = "".join(parts)
    return _ALIASES.get(bare, bare)


# ------------------------------------------------------------------- the two sources


def usual_picks(year: int, fetch: Fetch, pause: Callable[[float], None]) -> dict[str, list[Any]]:
    """Their list of each scoring. Half a point a catch has none before 2018."""
    found: dict[str, list[Any]] = {}
    for scoring, theirs in _THEIRS.items():
        if scoring == "half" and year < NO_HALF_BEFORE:
            continue
        if found:
            pause(CALL_GAP_SECONDS)
        status, body = fetch(f"{BASE_URL}/{theirs}?teams=12&year={year}&position=all")
        try:
            raw = json.loads(body)
        except ValueError:
            raw = None
        players = raw.get("players") if status == 200 and isinstance(raw, dict) else None
        if not isinstance(players, list) or not players:
            raise YearUnavailableError(f"no {theirs} picks for {year} (HTTP {status})")
        found[scoring] = players
    return found


def weekly_rows(year: int) -> Iterator[dict[str, str]]:
    """nflverse's lines of every player and week, one at a time: 150 columns each, so a
    whole year held at once is some 75 MB."""
    with tempfile.TemporaryDirectory(prefix="past-year-") as folder:
        cache = Cache(Path(folder))
        cache.fetch("player_stats", year)
        for row in cache.rows("player_stats", year):
            if row["season_type"] == "REG":
                yield row


# ----------------------------------------------------------------- joining the two


@dataclass(slots=True)
class _Played:
    name: str
    position: str
    clubs: dict[int, str]
    weeks: dict[int, tuple[float, float]]
    touches: float


def _number(value: object) -> float | None:
    fine = isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
    return float(value) if fine else None  # type: ignore[arg-type]


def played_in(rows: Iterable[Mapping[str, str]]) -> dict[str, _Played]:
    found: dict[str, _Played] = {}
    for row in rows:
        week, stats = int(row["week"]), stats_of(row)
        his = found.setdefault(
            row["player_id"], _Played(row["player_display_name"], row["position"], {}, {}, 0.0)
        )
        his.weeks[week] = (round(standard_points(stats), 2), stats.get("rec", 0.0))
        his.touches += stats.get("rec_tgt", 0.0) + stats.get("rush_att", 0.0)
        his.clubs[week] = team_code(row["team"]) or row["team"]
    return found


def _off_weeks(
    his: Mapping[int, str], played: Mapping[str, set[int]], last: int
) -> tuple[int, ...]:
    """The weeks without a game for the club he was at: the one he last had a line for, or
    before his first line, the one of that line."""
    club, off = his[min(his)], []
    for week in range(1, last + 1):
        club = his.get(week, club)
        if week not in played[club]:
            off.append(week)
    return tuple(off)


def _total(his: _Played, scoring: str) -> float:
    return round(math.fsum(p + PER_CATCH[scoring] * c for p, c in his.weeks.values()), 2)


class _Finishes:
    """Where a man finished at a position over the NFL's whole regular season."""

    def __init__(self, played: Mapping[str, _Played]) -> None:
        self._totals = {
            (position, scoring): sorted(
                -_total(his, scoring) for his in played.values() if his.position == position
            )
            for position in POSITIONS
            for scoring in PER_CATCH
        }

    def of(self, his: _Played, position: str) -> dict[str, int]:
        """By scoring; level men share a place."""
        return {
            scoring: bisect_left(self._totals[position, scoring], -_total(his, scoring)) + 1
            for scoring in PER_CATCH
        }


def _find(
    name: str, position: str, named: Mapping[str, list[str]], played: Mapping[str, _Played]
) -> str | None:
    """His nflverse number. One filed at another position counts when he touched the ball (a
    receiver the records call a corner): not a defender of the same name."""
    same = named.get(name_key(name), [])
    here = [key for key in same if played[key].position == position] or [
        key for key in same if played[key].touches > 0
    ]
    return max(here, key=lambda key: (played[key].touches, key), default=None)


def _listed(picks: Mapping[str, Sequence[Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    """Everyone on any of the lists, by name and position."""
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for scoring, players in picks.items():
        for one in players:
            name, position = one.get("name"), one.get("position")
            pick, spread = _number(one.get("adp")), _number(one.get("stdev"))
            if not isinstance(name, str) or position not in POSITIONS or pick is None:
                continue
            if "deleted" in name.lower():  # a player they took off their own list
                continue
            his = found.setdefault(
                (name_key(name), position), {"name": name, "club": one.get("team"), "picks": {}}
            )
            his["picks"].setdefault(scoring, (pick, max(spread or 0.0, 0.3)))
    return found


def join(year: int, picks: Mapping[str, Sequence[Any]], played: Mapping[str, _Played]) -> Year:
    """The two sources as one year. A man of only one list keeps that pick in the other
    scorings too: 2022's half-PPR list alone is too short for twelve teams."""
    named: dict[str, list[str]] = {}
    club_weeks: dict[str, set[int]] = {}
    for key, his in played.items():
        named.setdefault(name_key(his.name), []).append(key)
        for week, club in his.clubs.items():
            club_weeks.setdefault(club, set()).add(week)
    last = max((week for weeks in club_weeks.values() for week in weeks), default=0)
    finishes = _Finishes(played)

    def without_game(club: str | None) -> tuple[int, ...]:
        held = club_weeks.get(club or "")
        return () if held is None else tuple(w for w in range(1, last + 1) if w not in held)

    men: dict[str, Man] = {}
    missing: list[str] = []
    for (bare, position), one in _listed(picks).items():
        found = _find(one["name"], position, named, played)
        if found in men:  # listed at two positions
            continue
        player = None if found is None else played[found]
        if player is None:
            missing.append(one["name"])
        whose = (
            team_code(str(one["club"] or "")) if player is None else player.clubs[min(player.clubs)]
        )
        off = without_game(whose)
        man = Man(
            id=found or f"{position}-{bare}",
            name=one["name"] if player is None else player.name,
            position=position,
            club=None if whose is None else club_then(whose, year),
            bye=off[0] if off else None,
            picks={s: one["picks"].get(s) or _nearest(one["picks"], s) for s in picks},
            off=off if player is None else _off_weeks(player.clubs, club_weeks, last),
            weeks={} if player is None else dict(player.weeks),
            places={} if player is None else finishes.of(player, position),
        )
        men[man.id] = man
    if len(missing) > MOST_MISSING or len(men) < MIN_LISTED:
        raise YearUnavailableError(f"{year}: {len(men)} listed, {len(missing)} without a game")
    log.info("past year %s: %s listed, without a game: %s", year, len(men), missing)
    return Year(year, tuple(sorted(men.values(), key=lambda m: m.id)))


def _nearest(picks: Mapping[str, tuple[float, float]], scoring: str) -> tuple[float, float]:
    """The list closest in what a catch is worth."""
    near = min(picks, key=lambda s: (abs(PER_CATCH[s] - PER_CATCH[scoring]), s))
    return picks[near]


# ------------------------------------------------------------------------- keeping


def _text(year: Year) -> bytes:
    return json.dumps(asdict(year), separators=(",", ":")).encode()


def _read(body: bytes) -> Year:
    raw = json.loads(body)
    men = tuple(
        Man(
            id=m["id"],
            name=m["name"],
            position=m["position"],
            club=m["club"],
            bye=m["bye"],
            picks={s: (float(p[0]), float(p[1])) for s, p in m["picks"].items()},
            off=tuple(m["off"]),
            weeks={int(w): (float(line[0]), float(line[1])) for w, line in m["weeks"].items()},
            places=m["places"],
        )
        for m in raw["men"]
    )
    return Year(int(raw["year"]), men)


class Years:
    """The years, each read once and then kept: in memory, and in ``folder`` when there is
    one. Safe from any thread; blocks while a year is read, so call it off the event loop."""

    def __init__(
        self,
        folder: Path | None,
        *,
        fetch: Fetch = http_fetch,
        rows: Callable[[int], Iterable[Mapping[str, str]]] = weekly_rows,
        pause: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._folder = folder
        self._fetch = fetch
        self._rows = rows
        self._pause = pause
        self._clock = clock
        self._held: dict[int, Year] = {}
        self._failed: dict[int, float] = {}
        self._reading = {year: threading.Lock() for year in range(FIRST, LAST + 1)}

    def held(self, year: int) -> Year | None:
        """The year when it is in memory; never blocks."""
        return self._held.get(year)

    def get(self, year: int) -> Year:
        """Raises :class:`YearUnavailableError`; one that failed is not asked for again
        for two minutes."""
        if (held := self._held.get(year)) is not None:
            return held
        with self._reading[year]:
            if (held := self._held.get(year) or self._kept(year)) is not None:
                self._held[year] = held
                return held
            failed = self._failed.get(year)
            if failed is not None and self._clock() - failed < RETRY_SECONDS:
                raise YearUnavailableError(f"{year} could not be read a moment ago")
            try:
                found = self._make(year)
            except Exception as error:
                self._failed[year] = self._clock()
                if isinstance(error, YearUnavailableError):
                    raise
                log.warning("past year %s could not be read: %s", year, error)
                raise YearUnavailableError(str(year)) from error
            self._held[year] = found
            self._keep(found)
            return found

    def _make(self, year: int) -> Year:
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="past-year") as other:
            picks = other.submit(usual_picks, year, self._fetch, self._pause)
            played = played_in(self._rows(year))
            return join(year, picks.result(), played)

    def _path(self, year: int) -> Path | None:
        return None if self._folder is None else self._folder / f"{year}.v{VERSION}.json.gz"

    def _kept(self, year: int) -> Year | None:
        path = self._path(year)
        try:
            return None if path is None else _read(gzip.decompress(path.read_bytes()))
        except FileNotFoundError:
            return None
        except (OSError, EOFError, ValueError, KeyError, TypeError, IndexError):
            log.warning("the kept copy of %s can't be read; reading it again", year)
            return None

    def _keep(self, year: Year) -> None:
        path = self._path(year.year)
        if path is None:
            return
        spare = path.with_name(f"{path.name}.part")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            spare.write_bytes(gzip.compress(_text(year), mtime=0))
            os.replace(spare, path)
        except OSError as error:
            log.warning("could not keep the past year %s: %s", year.year, error)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    years = Years(None)
    for year in range(FIRST, LAST + 1):
        try:
            found = years.get(year)
        except (YearUnavailableError, NflverseError) as error:
            print(f"{year}: {error}")
            continue
        counted = Counter(man.position for man in found.men)
        print(year, len(found.men), dict(counted))


if __name__ == "__main__":
    main()
