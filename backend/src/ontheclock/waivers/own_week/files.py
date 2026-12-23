"""Downloading the public files (a background job) and reading them into records.

:meth:`OwnWeekStore.refresh` does the downloads; it blocks, so run it off the event loop
and never inside a page request. :meth:`OwnWeekStore.load` only reads what is held.
The cache directory holds the preseason ranks, which are for personal use only.
"""

from __future__ import annotations

import json
import logging
import math
import os
import tempfile
from collections.abc import Callable, Iterator
from datetime import date, datetime
from pathlib import Path

from ontheclock.nflverse.cache import Cache, NflverseError, NotPublishedError
from ontheclock.waivers.own_week.data import Game, Injury, Inputs, Line, Roster, Season, Snap
from ontheclock.waivers.own_week.features import EARLIER_SEASONS, UnavailableError
from ontheclock.waivers.own_week.model import POSITIONS

log = logging.getLogger(__name__)

_STATS = ("player_stats", "ep_weekly", "snap_counts")
_CURRENT = (*_STATS, "weekly_rosters", "injuries")
_WHOLE = ("schedules", "player_ids")
_RANKS = "expert_ranks"
_TEAMS = {
    "LA": "LAR", "OAK": "LV", "SD": "LAC", "STL": "LAR", "JAC": "JAX", "WSH": "WAS",
    "ARZ": "ARI", "BLT": "BAL", "CLV": "CLE", "HST": "HOU", "SL": "LAR",
}  # fmt: skip
_POSITION = {"FB": "RB", "HB": "RB"}
_KEEP = 0.9
"""A new copy with under this share of the held rows is taken for a cut-off download."""


def _team(code: str) -> str:
    return _TEAMS.get(code, code)


def _text(value: str | None) -> str:
    value = (value or "").strip()
    return "" if value == "NA" else value


def _number(value: str | None) -> float | None:
    try:
        number = float(value or "")
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _value(value: str | None) -> float:
    return _number(value) or 0.0


def _day(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "")[:10])
    except ValueError:
        return None


def _position(value: str | None) -> str | None:
    position = _POSITION.get(value or "", value or "")
    return position if position in POSITIONS else None


class OwnWeekStore:
    def __init__(self, root: Path, *, cache: Cache | None = None) -> None:
        self._cache = cache or Cache(root)
        self._root = root
        self._past: dict[tuple[int, str], Season] = {}
        self.unpublished: list[str] = []
        """What the last refresh found not published yet, for a file this season that no
        copy was held of (before week 1 most of them). Not a failure by itself: see
        :meth:`first_day` and the stand-in's rule."""

    # ------------------------------------------------------------ fetching

    def refresh(self, season: int) -> list[str]:
        """Fetch what changes: this season's files daily, earlier seasons once. Run it
        daily from mid-August: the preseason ranks are only online until week 1, and the
        last copy seen before then is kept. A failure keeps the copy held. Returns what
        failed, for the log."""
        failed: list[str] = []
        self.unpublished = []

        def get(table: str, year: int | None, *, force: bool, keep: float = _KEEP) -> None:
            try:
                self._cache.fetch(table, year, force=force, keep_share=keep)
            except (NflverseError, OSError) as error:
                name = table if year is None else f"{table} {year}"
                log.warning("weekly stand-in: %s not fetched: %s", name, error)
                if (
                    isinstance(error, NotPublishedError)
                    and year == season
                    and self._cache.entry(table, year) is None
                ):
                    self.unpublished.append(name)  # not out yet, and none held
                else:
                    failed.append(name)

        for table in _WHOLE:
            get(table, None, force=True)
        for table in _CURRENT:
            get(table, season, force=True)
        for year in range(season - EARLIER_SEASONS, season):
            for table in _STATS:
                get(table, year, force=False)
        get(_RANKS, None, force=True, keep=0.0)  # its size changes with the season
        try:
            self._keep_ranks(season)
        except (NflverseError, UnavailableError, OSError) as error:
            log.warning("weekly stand-in: preseason ranks not saved: %s", error)
            failed.append("preseason ranks")
        return failed

    # ------------------------------------------------------------- reading

    def first_day(self, season: int) -> date | None:
        """The date of the season's first game, from the schedule held (``None`` when it
        can't be read)."""
        from ontheclock.waivers.wednesday.files import read_schedule  # (a cycle at import)

        try:
            return read_schedule(self._cache, season).first_day[1]
        except (NflverseError, OSError, ValueError, KeyError):
            return None

    def fetched_at(self, season: int) -> datetime | None:
        """When the oldest of the files that change weekly was fetched."""
        try:
            held = [self._cache.entry(t, season) for t in _STATS[:2]]
            held.append(self._cache.entry("schedules"))
        except NflverseError:
            return None
        times = [datetime.fromisoformat(e.fetched_at) for e in held if e is not None]
        return min(times, default=None)

    def load(self, season: int) -> Inputs:
        """Everything held for ``season``. Raises :class:`UnavailableError` when a file
        the forecast can't do without is missing or damaged."""
        try:
            sleeper, positions, fantasypros, pfr = self._ids()
            games = self._games(season)
            ranks = self._ranks(season, fantasypros)
            rosters = list(self._optional(self._rosters, season))
            for row in rosters:
                if row.pfr_id:
                    pfr.setdefault(row.player, row.pfr_id)
            earlier = []
            for year in range(season - EARLIER_SEASONS, season):
                key = (year, self._hashes(year))
                if key not in self._past:
                    self._past[key] = self._season(year)
                earlier.append(self._past[key])
            return Inputs(
                season=self._season(season, required=False),
                earlier=earlier,
                games=games,
                rosters=rosters,
                injuries=list(self._optional(self._injuries, season)),
                ranks=ranks,
                sleeper_ids=sleeper,
                positions=positions,
                pfr_ids=pfr,
            )
        except (NflverseError, OSError, KeyError) as error:
            raise UnavailableError(f"weekly stand-in files: {error}") from error

    def _hashes(self, year: int) -> str:
        held = [self._cache.entry(t, year) for t in _STATS]
        return " ".join(e.sha256 if e else "-" for e in held)

    def _optional[T](self, read: Callable[[int], Iterator[T]], season: int) -> Iterator[T]:
        """Rows of a file the forecast can do without."""
        try:
            yield from list(read(season))
        except NflverseError as error:
            log.warning("weekly stand-in: going without a file: %s", error)

    def _season(self, year: int, *, required: bool = True) -> Season:
        def lines(season: int) -> Iterator[Line]:
            for r in self._cache.rows("player_stats", season):
                position = _position(r.get("position"))
                week = _number(r.get("week"))
                if r.get("season_type") != "REG" or position is None or week is None:
                    continue
                yield Line(
                    int(week),
                    r["player_id"],
                    _team(r.get("team") or ""),
                    _team(r.get("opponent_team") or ""),
                    position,
                    ppr=_value(r.get("fantasy_points_ppr")),
                    interceptions=_value(r.get("passing_interceptions")),
                    attempts=_value(r.get("attempts")),
                    carries=_value(r.get("carries")),
                    targets=_value(r.get("targets")),
                    sacks=_value(r.get("sacks_suffered")),
                    epa=_value(r.get("passing_epa")),
                )

        def expected(season: int) -> Iterator[tuple[tuple[int, str], tuple[float, str]]]:
            for r in self._cache.rows("ep_weekly", season):
                week, points = _number(r.get("week")), _number(r.get("total_fantasy_points_exp"))
                if week is not None and points is not None:
                    team = _team(r.get("posteam") or "")
                    yield (int(week), r.get("player_id") or ""), (points, team)

        def snaps(season: int) -> Iterator[Snap]:
            for r in self._cache.rows("snap_counts", season):
                position, week = _position(r.get("position")), _number(r.get("week"))
                if r.get("game_type") != "REG" or position is None or week is None:
                    continue
                yield Snap(
                    int(week),
                    _text(r.get("pfr_player_id")),
                    _team(r.get("team") or ""),
                    position,
                    _value(r.get("offense_snaps")),
                    _number(r.get("offense_pct")),
                )

        def read[T](parse: Callable[[int], Iterator[T]]) -> list[T]:
            if required:
                return list(parse(year))
            # before week 1 the season's files are not published yet
            return list(self._optional(parse, year))

        by_key: dict[tuple[int, str], tuple[float, str]] = {}
        for key, value in read(expected):
            by_key.setdefault(key, value)
        return Season(year, read(lines), by_key, read(snaps))

    def _games(self, season: int) -> list[Game]:
        out: list[Game] = []
        for r in self._cache.rows("schedules"):
            if r.get("game_type") != "REG" or _number(r.get("season")) != season:
                continue
            week, day = _number(r.get("week")), _day(r.get("gameday"))
            if week is None or day is None:
                continue
            spread = _number(r.get("spread_line"))
            for side, other, sign in (("home", "away", 1), ("away", "home", -1)):
                out.append(
                    Game(
                        int(week),
                        _team(r[f"{side}_team"]),
                        _team(r[f"{other}_team"]),
                        day,
                        home=side == "home",
                        spread=None if spread is None else sign * spread,
                        total=_number(r.get("total_line")),
                        dome=r.get("roof") in ("dome", "closed"),
                        wind=_number(r.get("wind")),
                        temp=_number(r.get("temp")),
                        qb=_text(r.get(f"{side}_qb_id")) or None,
                    )
                )
        if not out:
            raise UnavailableError(f"the schedule has no {season} games")
        return out

    def _rosters(self, season: int) -> Iterator[Roster]:
        for r in self._cache.rows("weekly_rosters", season):
            position, week = _position(r.get("position")), _number(r.get("week"))
            player = _text(r.get("gsis_id"))
            if r.get("game_type") != "REG" or position is None or week is None or not player:
                continue
            entry = _number(r.get("entry_year"))
            sleeper = _text(r.get("sleeper_id")).removesuffix(".0")
            yield Roster(
                int(week),
                player,
                _team(r.get("team") or ""),
                position,
                _text(r.get("status")) or "ACT",
                pfr_id=_text(r.get("pfr_id")),
                sleeper_id=sleeper,
                birth_date=_day(r.get("birth_date")),
                entry_year=None if entry is None else int(entry),
                draft_number=_number(r.get("draft_number")),
            )

    def _injuries(self, season: int) -> Iterator[Injury]:
        for r in self._cache.rows("injuries", season):
            position, week = _position(r.get("position")), _number(r.get("week"))
            if r.get("game_type") != "REG" or position is None or week is None:
                continue
            yield Injury(
                int(week),
                _text(r.get("gsis_id")),
                _text(r.get("report_status")),
                _text(r.get("practice_status")),
            )

    def _ids(self) -> tuple[dict[str, str], dict[str, str], dict[str, str], dict[str, str]]:
        """gsis -> Sleeper id, gsis -> position, FantasyPros id -> gsis, gsis -> PFR id."""
        sleeper: dict[str, str] = {}
        positions: dict[str, str] = {}
        fantasypros: dict[str, str] = {}
        pfr: dict[str, str] = {}
        for r in self._cache.rows("player_ids"):
            gsis = _text(r.get("gsis_id"))
            if not gsis:
                continue
            if value := _text(r.get("sleeper_id")):
                sleeper.setdefault(gsis, value)
            if position := _position(r.get("position")):
                positions.setdefault(gsis, position)
            if value := _text(r.get("fantasypros_id")):
                fantasypros.setdefault(value, gsis)
            if value := _text(r.get("pfr_id")):
                pfr.setdefault(gsis, value)
        return sleeper, positions, fantasypros, pfr

    def _ranks_path(self, season: int) -> Path:
        return self._root / f"preseason-ranks-{season}.json"

    def _held_ranks(self, season: int) -> tuple[str, dict[str, list[object]]]:
        """``(date, FantasyPros id -> [position, rank])`` as saved, or empty."""
        try:
            held = json.loads(self._ranks_path(season).read_text(encoding="utf-8"))
            return str(held["date"]), dict(held["ranks"])
        except FileNotFoundError:
            return "", {}
        except (OSError, ValueError, KeyError, TypeError) as error:
            log.warning("weekly stand-in: saved ranks unreadable: %s", error)
            return "", {}

    def _keep_ranks(self, season: int) -> None:
        """Save the rank at each position if the file holds a preseason cheat sheet."""
        if self._cache.entry(_RANKS) is None:
            return
        kickoff = min((g.day for g in self._games(season) if g.week == 1), default=None)
        if kickoff is None:
            return
        first, last = f"{season}-08-15", kickoff.isoformat()
        latest = ""
        rows: list[tuple[float, str, str]] = []
        pages = {"redraft-qb", "redraft-rb", "redraft-wr", "redraft-te", "redraft-offense"}
        for r in self._cache.rows(_RANKS):
            when = r.get("scrape_date") or ""
            if (
                r.get("ecr_type") != "rp"
                or r.get("page_type") not in pages
                or "cheatsheets" not in (r.get("fp_page") or "")
                or not first < when < last
                or when < latest
            ):
                continue
            if when > latest:
                latest = when
                rows = []
            position = "".join(c for c in r.get("pos") or "" if c.isalpha())
            ecr = _number(r.get("ecr"))
            if position in POSITIONS and ecr is not None:
                rows.append((ecr, position, r.get("id") or ""))
        if not rows or latest < self._held_ranks(season)[0]:
            return
        counts = dict.fromkeys(POSITIONS, 0)
        out: dict[str, list[object]] = {}
        for _, position, ident in sorted(rows, key=lambda row: row[0]):
            if ident in out:
                continue
            counts[position] += 1
            out[ident] = [position, counts[position]]
        fd, name = tempfile.mkstemp(dir=self._root, prefix=".ranks-")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"date": latest, "ranks": out}, handle)
        os.replace(name, self._ranks_path(season))

    def _ranks(self, season: int, fantasypros: dict[str, str]) -> dict[str, float]:
        out: dict[str, float] = {}
        for ident, row in self._held_ranks(season)[1].items():
            if gsis := fantasypros.get(ident):
                out.setdefault(gsis, float(str(row[1])))
        return out
