"""Who is close to a mark (#2219): a round number of yards, catches or touchdowns in a
season or a career, or one more than his own best season. Also this week's birthdays and
the players who meet a former club.

Every number is the regular season's, from Sleeper's stats of each week. Nothing here
reads or changes advice.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from ontheclock.lineups.milestone_stats import (
    FIRST_SEASON,
    NOTHING,
    STATS,
    Career,
    Counts,
    Game,
    add,
    total,
)

Stat = Literal["rush_yd", "rec_yd", "pass_yd", "td", "pass_td", "rec"]
Kind = Literal["season", "pace", "best", "career"]

SEASON_MARKS: Mapping[Stat, tuple[int, ...]] = {
    "rush_yd": (1000, 1500, 2000),
    "rec_yd": (1000, 1500, 2000),
    "pass_yd": (3000, 4000, 5000),
    "td": (10, 15, 20),
    "pass_td": (30, 40),
    "rec": (100,),
}
CAREER_STEPS: Mapping[Stat, int] = {
    "rush_yd": 5000,
    "rec_yd": 5000,
    "pass_yd": 10_000,
    "td": 50,
    "pass_td": 100,
    "rec": 500,
}
BEST_FROM: Mapping[Stat, int] = {
    "rush_yd": 500,
    "rec_yd": 500,
    "pass_yd": 2000,
    "td": 5,
    "pass_td": 15,
    "rec": 50,
}
"""A best season below this isn't worth a line."""
TOUCHDOWNS: frozenset[Stat] = frozenset({"td", "pass_td"})
NEARLY_OVER_FROM = 12
"""Before this week a season mark is only said as a pace."""
PACE_GAMES = 4
"""Games before a pace means anything."""
MOST = 100
MOST_ALSO = 12
BIRTHDAY_DAYS = 7
PRODUCTIVE_YARDS = 100
"""Scrimmage yards (or twice that passing) this season to be named under this week."""


@dataclass(frozen=True)
class Person:
    """A player on a club, from Sleeper's list."""

    name: str
    position: str
    team: str
    born: date | None = None
    years: int | None = None
    """Seasons before this one."""
    injury: str | None = None


@dataclass(frozen=True)
class Club:
    """One club's season from here."""

    games_left: int
    """Its games of this week and later that aren't over."""
    over: bool
    """This week's game is over."""
    on: bool
    opponent: str | None
    """This week's; ``None`` on a bye."""


@dataclass(frozen=True)
class Mark:
    player_id: str
    stat: Stat
    kind: Kind
    mark: int
    have: int
    missing: int
    """0: reached, this week."""
    average: float
    games_left: int


@dataclass(frozen=True)
class Birthday:
    player_id: str
    on: date
    age: int


@dataclass(frozen=True)
class Former:
    player_id: str
    club: str


def of(counts: Counts, stat: Stat) -> int:
    if stat == "td":
        return counts[STATS.index("rush_td")] + counts[STATS.index("rec_td")]
    return counts[STATS.index(stat)]


@dataclass(frozen=True)
class _Season:
    """One player's season so far."""

    now: Counts
    """With this week's game, on or over."""
    before: Counts
    """Before this week."""
    done: Counts
    """Of finished games: what his average is of."""
    games: int
    """Finished games he played."""


def _season(weeks: Sequence[Mapping[str, Game]], player_id: str, over: bool) -> _Season:
    """``weeks``: every week of this season up to the one being played, which is last."""
    *earlier, this = weeks
    played = [week[player_id].counts for week in earlier if player_id in week]
    before = total(played)
    live = this[player_id].counts if player_id in this else NOTHING
    now = add(before, live)
    if over and player_id in this:
        return _Season(now, before, now, len(played) + 1)
    return _Season(now, before, before, len(played))


def _within(missing: int, average: float, stat: Stat) -> bool:
    return average > 0 and (missing <= 2 * average or (stat in TOUCHDOWNS and missing <= 1))


class _Found:
    """One player's marks in one stat."""

    def __init__(self, player_id: str, stat: Stat, season: _Season, games_left: int) -> None:
        self.player_id, self.stat, self.games_left = player_id, stat, games_left
        self.now = of(season.now, stat)
        self.before = of(season.before, stat)
        self.average = of(season.done, stat) / season.games if season.games else 0.0
        self.games = season.games
        self.marks: list[Mark] = []

    def check(self, kind: Kind, mark: int, ahead: int = 0) -> None:
        """Adds ``mark`` when it was reached this week or is within reach. ``ahead``:
        what he had before this season, for a career number."""
        have = ahead + self.now
        reached = ahead + self.before < mark <= have
        near = have < mark and self.games_left and _within(mark - have, self.average, self.stat)
        if reached or near:
            self._add(kind, mark, have)

    def pace(self) -> None:
        """The highest season mark he is on course for, early in the season."""
        if self.games < PACE_GAMES or not self.games_left:
            return
        end = self.now + self.average * self.games_left
        ahead = [mark for mark in SEASON_MARKS[self.stat] if self.now < mark <= end]
        if ahead:
            self._add("pace", ahead[-1], self.now)

    def _add(self, kind: Kind, mark: int, have: int) -> None:
        missing = max(mark - have, 0)
        average = round(self.average, 1)
        self.marks.append(
            Mark(self.player_id, self.stat, kind, mark, have, missing, average, self.games_left)
        )


def _whole(person: Person, season: int, career: Career) -> bool:
    """Whether the kept seasons are all of his career."""
    if person.years is None or career.through != season - 1:
        return False
    return season - person.years >= FIRST_SEASON


def _player_marks(found: _Found, week: int, past: Sequence[Counts] | None) -> list[Mark]:
    """``past``: his earlier seasons, or ``None`` when they aren't all known."""
    stat = found.stat
    if week < NEARLY_OVER_FROM:
        found.pace()
    else:
        for mark in SEASON_MARKS[stat]:
            found.check("season", mark)
    if past is not None:
        earlier = sum(of(counts, stat) for counts in past)
        step = CAREER_STEPS[stat]
        # The next one above what he had before this week, so one just passed is said.
        found.check("career", ((earlier + found.before) // step + 1) * step, ahead=earlier)
        best = max((of(counts, stat) for counts in past), default=0)
        if week >= NEARLY_OVER_FROM and best >= BEST_FROM[stat]:
            found.check("best", best + 1)
    return found.marks


def _share(mark: Mark) -> tuple[bool, float, int, str]:
    """Reached first, then the nearest in games' worth."""
    reached = mark.missing == 0 and mark.kind != "pace"
    games = mark.missing / mark.average if mark.average else float("inf")
    return (not reached, games, -mark.mark, mark.player_id)


def marks(
    people: Mapping[str, Person],
    clubs: Mapping[str, Club],
    weeks: Sequence[Mapping[str, Game]],
    career: Career,
    season: int,
) -> list[Mark]:
    """Every mark reached this week or within reach, nearest first. ``weeks``: this
    season's, ending with the one being played."""
    week = len(weeks)
    found: list[Mark] = []
    for player_id, person in people.items():
        club = clubs.get(person.team)
        if club is None:
            continue
        so_far = _season(weeks, player_id, club.over)
        if so_far.now == NOTHING:
            continue
        kept = career.players.get(player_id)
        past = None
        if _whole(person, season, career):
            past = list(kept.seasons.values()) if kept else []
        for stat in SEASON_MARKS:
            found += _player_marks(_Found(player_id, stat, so_far, club.games_left), week, past)
    return sorted(found, key=_share)[:MOST]


def _produced(weeks: Sequence[Mapping[str, Game]], player_id: str) -> int:
    counts = total(week[player_id].counts for week in weeks if player_id in week)
    return of(counts, "rush_yd") + of(counts, "rec_yd") + of(counts, "pass_yd") // 2


def _birthday(born: date, today: date) -> date | None:
    """His birthday within the next days; 29 February falls on the 28th."""
    for ahead in range(BIRTHDAY_DAYS):
        day = today + timedelta(days=ahead)
        leap_missed = (born.month, born.day) == (2, 29) and (day.month, day.day) == (2, 28)
        if (born.month, born.day) == (day.month, day.day) or (
            leap_missed and (day + timedelta(days=1)).month == 3
        ):
            return day
    return None


def _best_first(weeks: Sequence[Mapping[str, Game]], people: Mapping[str, Person]) -> list[str]:
    made = {player_id: _produced(weeks, player_id) for player_id in people}
    return sorted(
        (p for p, yards in made.items() if yards >= PRODUCTIVE_YARDS), key=lambda p: -made[p]
    )


def birthdays(
    people: Mapping[str, Person], weeks: Sequence[Mapping[str, Game]], today: date
) -> list[Birthday]:
    found: list[Birthday] = []
    for player_id in _best_first(weeks, people):
        born = people[player_id].born
        day = _birthday(born, today) if born else None
        if born and day:
            found.append(Birthday(player_id, day, day.year - born.year))
    return sorted(found[:MOST_ALSO], key=lambda b: (b.on, b.player_id))


def former_clubs(
    people: Mapping[str, Person],
    clubs: Mapping[str, Club],
    weeks: Sequence[Mapping[str, Game]],
    career: Career,
) -> list[Former]:
    """Who plays, this week, a club he has played a game for."""
    found: list[Former] = []
    for player_id in _best_first(weeks, people):
        person = people[player_id]
        club = clubs.get(person.team)
        if club is None or club.over or club.opponent is None:
            continue
        kept = career.players.get(player_id)
        played = set(kept.clubs) if kept else set()
        played |= {team for w in weeks if player_id in w and (team := w[player_id].team)}
        if club.opponent != person.team and club.opponent in played:
            found.append(Former(player_id, club.opponent))
    return found[:MOST_ALSO]
