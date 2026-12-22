"""The as-of dataset: exactly what was knowable at a preseason cutoff.

A projection for season ``S`` may use only what was public at the cutoff, defined once
for every season as the last Friday before ISO week 35 (2025-08-22, 2026-08-21: the same
cutoff the ECR blend work used). Every model and backtest in the projection system reads
past data only through :func:`build_asof`, which:

* keeps weekly stats, schedules and other tables strictly **before** season ``S``;
* keeps season ``S``'s own schedule without scores, results or lines;
* keeps draft picks up to and including season ``S`` (the draft is in April);
* assigns each player a team as of the cutoff by an explicit rule (see
  :class:`TeamMode`), and says which rule gave each assignment;
* records the manifest entry (hash, fetch time) of every file it actually read (every
  read goes through a recording wrapper), so a result can say which copy of the data it
  was built from and :func:`assert_no_future` can reject a read it should not have made.

:func:`assert_no_future` re-checks the finished dataset, so a leak introduced by a later
change fails a test instead of flattering a backtest. Residual leaks that this module
cannot remove are listed in docs/PROJECTIONS.md ("Known residual leaks").
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from ontheclock.nflverse.cache import Cache, Entry

NFL_FIRST_SEASON = 1999
CUTOFF_ISO_WEEK = 35

STAT_COLUMNS: tuple[str, ...] = (
    "completions",
    "attempts",
    "passing_yards",
    "passing_tds",
    "passing_interceptions",
    "sacks_suffered",
    "sack_yards_lost",
    "sack_fumbles_lost",
    "passing_air_yards",
    "passing_epa",
    "passing_2pt_conversions",
    "carries",
    "rushing_yards",
    "rushing_tds",
    "rushing_fumbles_lost",
    "rushing_epa",
    "rushing_2pt_conversions",
    "targets",
    "receptions",
    "receiving_yards",
    "receiving_tds",
    "receiving_fumbles_lost",
    "receiving_air_yards",
    "receiving_epa",
    "receiving_2pt_conversions",
    "target_share",
    "air_yards_share",
    "wopr",
    "special_teams_tds",
    "fg_made",
    "fg_att",
    "fg_made_0_19",
    "fg_made_20_29",
    "fg_made_30_39",
    "fg_made_40_49",
    "fg_made_50_59",
    "fg_made_60_",
    "fg_missed",
    "pat_made",
    "pat_att",
    "pat_missed",
    "fantasy_points",
    "fantasy_points_ppr",
)
"""The stat columns kept per player-week (anything not listed is dropped)."""

COLUMN_ALIASES: Mapping[str, str] = {
    "recent_team": "team",
    "interceptions": "passing_interceptions",
    "sacks": "sacks_suffered",
    "sack_yards": "sack_yards_lost",
}
"""Older nflverse player-stat layouts used other names for some columns."""


TEAM_ALIASES: Mapping[str, str] = {"OAK": "LV", "SD": "LAC", "STL": "LA"}
"""Franchises that moved are kept under one code (their current one) in every table."""


def norm_team(code: str) -> str:
    return TEAM_ALIASES.get(code, code)


class TeamMode(StrEnum):
    PRIOR_TEAM = "prior_team"
    """The team a player last played for, plus the draft team of this year's rookies.
    Misses offseason moves (free agency, trades): that is the news layer's job, so this
    mode is a pure lower bound with no leak at all."""
    WEEK1_ROSTER = "week1_roster"
    """The team on the week-1 roster. Free agency and trades are in, which was public
    before the season; so are final roster cuts, which come after the cutoff. See
    :func:`team_assignment_report` for the measured size of that difference."""


@dataclass(frozen=True)
class PlayerWeek:
    player_id: str
    name: str
    position: str
    season: int
    week: int
    team: str
    opponent: str
    stats: Mapping[str, float]


@dataclass(frozen=True)
class Game:
    """A played regular-season game."""

    game_id: str
    season: int
    week: int
    gameday: str
    away_team: str
    home_team: str
    away_score: int
    home_score: int


@dataclass(frozen=True)
class ScheduledGame:
    """A game on the schedule of the season being projected: no score, no line."""

    game_id: str
    season: int
    week: int
    gameday: str
    away_team: str
    home_team: str


@dataclass(frozen=True)
class DraftPick:
    season: int
    round: int
    pick: int
    team: str
    player_id: str
    position: str
    name: str


@dataclass(frozen=True)
class PlayerId:
    """Ids of one player across sources, from nflverse rosters."""

    player_id: str
    name: str
    position: str
    birth_date: str
    sleeper_id: str
    espn_id: str


@dataclass(frozen=True)
class TeamAssignment:
    team: str
    source: str
    """``prior_season``, ``earlier_season``, ``draft`` or ``week1_roster``."""


@dataclass(frozen=True)
class AsOfData:
    season: int
    cutoff: dt.date
    team_mode: TeamMode
    history: tuple[PlayerWeek, ...]
    games: tuple[Game, ...]
    schedule: tuple[ScheduledGame, ...]
    draft: tuple[DraftPick, ...]
    ids: Mapping[str, PlayerId]
    teams: Mapping[str, TeamAssignment]
    provenance: Mapping[str, str] = field(default_factory=dict)
    """Cache key -> ``sha256 fetched_at`` of every file read."""

    def seasons(self) -> list[int]:
        return sorted({row.season for row in self.history})


class LeakError(AssertionError):
    """The dataset holds something that was not knowable at the cutoff."""


def cutoff_date(season: int) -> dt.date:
    """The last Friday before ISO week 35 of ``season``. Documentation only: nothing is
    filtered by this date. Stats are cut at the season boundary and the draft is in
    April, so the date records the rule the data was cut by."""
    monday = dt.date.fromisocalendar(season, CUTOFF_ISO_WEEK, 1)
    return monday - dt.timedelta(days=3)


def _number(text: str) -> float:
    if not text:
        return 0.0
    try:
        value = float(text)
    except ValueError:
        return 0.0
    return value if value == value and abs(value) != float("inf") else 0.0  # NaN, inf


def _int(text: str) -> int | None:
    text = text.strip()
    if text.isdecimal():
        return int(text)
    return None


def _canonical(row: Mapping[str, str]) -> dict[str, str]:
    out = dict(row)
    for old, new in COLUMN_ALIASES.items():
        if old in row and new not in row:
            out[new] = row[old]
    return out


class _Reads:
    """The only handle the build helpers get on the cache. Every file read through it is
    recorded, and :func:`build_asof` builds ``provenance`` from that record, so a helper
    that reads a table or season it should not shows up in :func:`assert_no_future`."""

    def __init__(self, cache: Cache) -> None:
        self._cache = cache
        self.keys: dict[tuple[str, int | None], None] = {}

    def rows(self, table: str, season: int | None = None) -> Iterator[dict[str, str]]:
        self.keys[(table, season)] = None
        return self._cache.rows(table, season)

    def path(self, table: str, season: int | None = None) -> Path:
        self.keys[(table, season)] = None
        return self._cache.path(table, season)

    def entry(self, table: str, season: int | None = None) -> Entry | None:
        """Existence check only (not recorded: no data leaves the file)."""
        return self._cache.entry(table, season)

    def touch(self, table: str, season: int | None) -> None:
        """Record a read made on this build's behalf (the season store's parse)."""
        self.keys[(table, season)] = None

    def provenance(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for table, season in self.keys:
            entry = self._cache.entry(table, season)
            if entry is not None:
                label = table if season is None else f"{table}/{season}"
                out[label] = f"{entry.sha256} {entry.fetched_at}"
        return out


class SeasonStore:
    """Parsed weekly stats per season, kept in memory so a many-season backtest parses
    each file once. Holds past seasons only as asked: :meth:`weeks` is what
    :func:`build_asof` calls for seasons before the projected one."""

    def __init__(self, cache: Cache) -> None:
        self.cache = cache
        self._weeks: dict[int, tuple[PlayerWeek, ...]] = {}

    def weeks(self, season: int) -> tuple[PlayerWeek, ...]:
        if season not in self._weeks:
            self._weeks[season] = tuple(_parse_season(self.cache, season))
        return self._weeks[season]


def _history(store: SeasonStore, reads: _Reads, season: int, first: int) -> Iterator[PlayerWeek]:
    for past in range(first, season):
        reads.touch("player_stats", past)
        yield from store.weeks(past)


def _parse_season(cache: Cache, past: int) -> Iterator[PlayerWeek]:
    for raw in cache.rows("player_stats", past):
        row = _canonical(raw)
        if row.get("season_type") != "REG":
            continue
        row_season, week = _int(row.get("season", "")), _int(row.get("week", ""))
        if row_season != past or week is None or not row.get("player_id"):
            continue
        yield PlayerWeek(
            player_id=row["player_id"],
            name=row.get("player_display_name") or row.get("player_name", ""),
            position=row.get("position", ""),
            season=past,
            week=week,
            team=norm_team(row.get("team", "")),
            opponent=norm_team(row.get("opponent_team", "")),
            stats={c: _number(row.get(c, "")) for c in STAT_COLUMNS},
        )


def _schedule(cache: _Reads, season: int, first: int) -> tuple[list[Game], list[ScheduledGame]]:
    played: list[Game] = []
    upcoming: list[ScheduledGame] = []
    for row in cache.rows("schedules"):
        if row.get("game_type") != "REG":
            continue
        row_season, week = _int(row.get("season", "")), _int(row.get("week", ""))
        if row_season is None or week is None:
            continue
        if first <= row_season < season:
            away, home = _int(row.get("away_score", "")), _int(row.get("home_score", ""))
            if away is None or home is None:
                continue  # a game never played
            played.append(
                Game(
                    row["game_id"],
                    row_season,
                    week,
                    row.get("gameday", ""),
                    norm_team(row["away_team"]),
                    norm_team(row["home_team"]),
                    away,
                    home,
                )
            )
        elif row_season == season:
            # deliberately drops scores, results, lines and rest days
            upcoming.append(
                ScheduledGame(
                    row["game_id"],
                    row_season,
                    week,
                    row.get("gameday", ""),
                    norm_team(row["away_team"]),
                    norm_team(row["home_team"]),
                )
            )
    return played, upcoming


def _draft(cache: _Reads, season: int) -> list[DraftPick]:
    picks: list[DraftPick] = []
    for row in cache.rows("draft_picks"):
        row_season, rnd, pick = (_int(row.get(k, "")) for k in ("season", "round", "pick"))
        if row_season is None or rnd is None or pick is None or row_season > season:
            continue
        picks.append(
            DraftPick(
                row_season,
                rnd,
                pick,
                norm_team(row.get("team", "")),
                row.get("gsis_id", ""),
                row.get("position", ""),
                row.get("pfr_player_name", ""),
            )
        )
    return picks


def _ids(cache: _Reads, season: int, first: int) -> dict[str, PlayerId]:
    """Id and name rows from rosters up to season ``S`` (ids and birth dates are not
    outcomes; the roster *team* is never read here)."""
    out: dict[str, PlayerId] = {}
    for year in range(first, season + 1):
        if cache.entry("rosters", year) is None:
            continue
        for row in cache.rows("rosters", year):
            gsis = row.get("gsis_id", "")
            if gsis:
                out[gsis] = PlayerId(
                    gsis,
                    row.get("full_name", ""),
                    row.get("position", ""),
                    row.get("birth_date", ""),
                    row.get("sleeper_id", ""),
                    row.get("espn_id", ""),
                )
    return out


def _prior_teams(history: tuple[PlayerWeek, ...], season: int) -> dict[str, TeamAssignment]:
    last: dict[str, PlayerWeek] = {}
    for row in history:
        if not row.team:
            continue
        seen = last.get(row.player_id)
        if seen is None or (row.season, row.week) > (seen.season, seen.week):
            last[row.player_id] = row
    return {
        pid: TeamAssignment(
            row.team, "prior_season" if row.season == season - 1 else "earlier_season"
        )
        for pid, row in last.items()
    }


def _week1_teams(cache: _Reads, season: int) -> dict[str, TeamAssignment]:
    out: dict[str, TeamAssignment] = {}
    for row in cache.rows("weekly_rosters", season):
        if _int(row.get("week", "")) != 1 or row.get("status") == "CUT":
            continue
        if row.get("gsis_id") and row.get("team"):
            out[row["gsis_id"]] = TeamAssignment(norm_team(row["team"]), "week1_roster")
    return out


def build_asof(
    cache: Cache,
    season: int,
    *,
    team_mode: TeamMode = TeamMode.PRIOR_TEAM,
    first_season: int = NFL_FIRST_SEASON,
    store: SeasonStore | None = None,
) -> AsOfData:
    """Everything knowable at ``cutoff_date(season)``, read from the fetched cache.

    Needs ``player_stats`` for every season in ``[first_season, season)``, plus the
    ``schedules`` and ``draft_picks`` tables (``weekly_rosters`` for ``season`` in
    ``WEEK1_ROSTER`` mode, ``rosters`` for ids). A missing table raises
    :class:`ontheclock.nflverse.cache.NflverseError` rather than building a thin dataset.
    """
    if season <= first_season:
        raise ValueError("season must be after first_season: no history to learn from")
    reads = _Reads(cache)
    history = tuple(_history(store or SeasonStore(cache), reads, season, first_season))
    games, upcoming = _schedule(reads, season, first_season)
    draft = _draft(reads, season)
    teams = _prior_teams(history, season)
    if team_mode is TeamMode.WEEK1_ROSTER:
        teams.update(_week1_teams(reads, season))
    for pick in draft:
        if pick.season == season and pick.player_id and team_mode is TeamMode.PRIOR_TEAM:
            teams[pick.player_id] = TeamAssignment(pick.team, "draft")
    ids = _ids(reads, season, first_season)
    data = AsOfData(
        season=season,
        cutoff=cutoff_date(season),
        team_mode=team_mode,
        history=history,
        games=tuple(games),
        schedule=tuple(upcoming),
        draft=tuple(draft),
        ids=ids,
        teams=teams,
        provenance=reads.provenance(),
    )
    assert_no_future(data)
    return data


def assert_no_future(data: AsOfData) -> None:
    """Raise :class:`LeakError` if anything in ``data`` was not knowable at the cutoff."""
    s = data.season
    for week in data.history:
        if week.season >= s:
            raise LeakError(f"history holds a {week.season} week (projecting {s})")
    for game in data.games:
        if game.season >= s:
            raise LeakError(f"played games hold a {game.season} game (projecting {s})")
    for sched in data.schedule:
        if sched.season != s:
            raise LeakError(f"schedule holds a {sched.season} game (projecting {s})")
    for pick in data.draft:
        if pick.season > s:
            raise LeakError(f"draft holds a {pick.season} pick (projecting {s})")
    if data.cutoff != cutoff_date(s):
        raise LeakError(f"cutoff {data.cutoff} is not the rule's {cutoff_date(s)}")
    if data.team_mode is TeamMode.PRIOR_TEAM:
        for pid, assigned in data.teams.items():
            if assigned.source == "week1_roster":
                raise LeakError(f"{pid} has a week-1 team in prior-team mode")
    for label in data.provenance:
        if not _allowed_read(label, s, data.team_mode):
            raise LeakError(f"{label} was read while projecting {s} in {data.team_mode} mode")


def _allowed_read(label: str, season: int, mode: TeamMode) -> bool:
    """Every file a build may read, by mode. Anything else (play by play, injuries,
    snaps, a later season's roster, the wrong season's weekly roster) is a leak."""
    table, _, year = label.partition("/")
    if not year:
        return table in ("schedules", "draft_picks")  # whole-file reads, filtered by content
    if not year.isdecimal():
        return False
    y = int(year)
    if table == "player_stats":
        return y < season
    if table == "rosters":
        return y <= season  # ids and birth dates only; no roster team is read
    if table == "weekly_rosters":
        return mode is TeamMode.WEEK1_ROSTER and y == season
    return False


@dataclass(frozen=True)
class TeamReport:
    season: int
    prior_team_players: int
    week1_players: int
    same_team: int
    moved: int
    new_to_the_league: int
    missing_from_week1: int


def team_assignment_report(
    cache: Cache,
    season: int,
    *,
    first_season: int = NFL_FIRST_SEASON,
    prior: AsOfData | None = None,
) -> TeamReport:
    """How the two team rules differ, over the players who played last season.

    ``moved`` counts players whose week-1 team differs from the prior one (offseason
    moves, which the news layer must find); ``missing_from_week1`` counts those not on a
    week-1 roster (cut, retired or injured reserve). The week-1 roster knows final
    cuts, which come after the cutoff, so a gap here between the two rules measures the
    size of that leak, not a model gain.
    """
    if prior is None:
        prior = build_asof(cache, season, team_mode=TeamMode.PRIOR_TEAM, first_season=first_season)
    week1 = _week1_teams(_Reads(cache), season)
    rookies = {p.player_id for p in prior.draft if p.season == season}
    base = {pid: a for pid, a in prior.teams.items() if a.source == "prior_season"}
    same = moved = missing = 0
    for pid, assigned in base.items():
        now = week1.get(pid)
        if now is None:
            missing += 1
        elif now.team == assigned.team:
            same += 1
        else:
            moved += 1
    new = sum(
        1 for pid in week1 if pid not in base and pid not in rookies
    )  # veterans back or signed
    return TeamReport(season, len(base), len(week1), same, moved, new, missing)
