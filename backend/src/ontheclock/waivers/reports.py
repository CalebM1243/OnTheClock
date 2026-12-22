"""Official injury reports and weekly roster status, and the chance to play fitted on
them (``reports`` news mode, :mod:`ontheclock.waivers.knowledge`).

nflverse publishes each week's injury report (final status and practice level) and
weekly roster (reserve, practice squad and so on, with Sleeper ids); ``ontheclock
nflverse fetch`` downloads both. What a decision may read:

* Wednesday claims for week ``w``: reports and roster status through week ``w - 1``.
* The second look and the lineup, before kickoff: week ``w``'s too.

The roster file's ``ACT`` / ``INA`` split for a week is the game-day inactive list, which
nobody has at either time, so both are read as :data:`Status.ON` when the file is loaded.

**Byes** come from the schedule here: the team the weekly roster lists (the week before's
on the bye itself, when the file has no rows for it) against the teams that play. The
roster knows a traded or newly signed player's team before he has played for it, which
:meth:`~ontheclock.waivers.stats.SeasonStats.has_game` can't.

The models are logistic, fitted on 2020-2024 only (``ontheclock backtest chance-fit``
prints the constants below; see :mod:`ontheclock.waivers.reports_fit`).
"""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from ontheclock.domain.nfl import NFL_TEAMS, normalize_team
from ontheclock.nflverse.cache import Cache, NflverseError
from ontheclock.waivers.stats import SeasonStats

log = logging.getLogger(__name__)

TABLES = ("injuries", "weekly_rosters", "schedules")
LATE_DAYS = frozenset({"Sunday", "Monday"})
"""A second look (made after Thursday's to Saturday's games) can use these teams."""


class Status(StrEnum):
    ON = "on"
    """On the roster: active or inactive on game day."""
    RESERVE = "reserve"
    OTHER = "other"
    """Practice squad, cut, suspended and the rest."""


_STATUS_CODES = {"ACT": Status.ON, "INA": Status.ON, "RES": Status.RESERVE}
_ROW_RANK = {"ACT": 0, "INA": 1, "RES": 2}
_PRACTICE = {"D": "D", "L": "L", "F": "F"}
_REPORT_STATUS = frozenset({"Out", "Doubtful", "Questionable"})


@dataclass(frozen=True)
class Report:
    status: str
    """``Out``, ``Doubtful``, ``Questionable`` or ``""`` (listed, no game status)."""
    practice: str
    """``D`` (did not), ``L`` (limited), ``F`` (full) or ``""``."""


@dataclass(frozen=True)
class SeasonReports:
    """One season's reports by week (``[week - 1]``) and Sleeper player id."""

    reports: tuple[Mapping[str, Report], ...]
    status: tuple[Mapping[str, Status], ...]
    """Players on no roster that week are absent."""
    teams: tuple[Mapping[str, str], ...]
    """The NFL team each rostered player is listed with."""
    playing: tuple[frozenset[str], ...]
    """Teams with a game that week."""
    late_teams: tuple[frozenset[str], ...]
    """Teams playing on Sunday or Monday that week."""
    unmatched: int = 0
    """Injury and roster rows without a Sleeper id (left out)."""

    def report(self, player_id: str, week: int) -> Report | None:
        if not 1 <= week <= len(self.reports):
            return None
        return self.reports[week - 1].get(player_id)

    def roster(self, player_id: str, week: int) -> Status | None:
        if not 1 <= week <= len(self.status):
            return None
        return self.status[week - 1].get(player_id)

    def team(self, player_id: str, week: int) -> str | None:
        """His team on the last roster that lists him, at or before ``week``. A team
        defence's id is its team."""
        if player_id in NFL_TEAMS:
            return player_id
        for listed in range(min(week, len(self.teams)), 0, -1):
            if team := self.teams[listed - 1].get(player_id):
                return team
        return None

    def listed(self, player_id: str) -> bool:
        """Whether any week's roster names him: ``False`` mostly means the roster file
        lacks his Sleeper id."""
        return any(player_id in week for week in self.status)

    def on_bye(self, player_id: str, read: int, week: int) -> bool:
        """Whether his team, as the rosters through ``read`` list it, has no game in
        ``week``. ``False`` for a player with no team."""
        team = self.team(player_id, read)
        if team is None or not 1 <= week <= len(self.playing):
            return False
        return team not in self.playing[week - 1]

    def history(self, stats: SeasonStats, player_id: str, now: int) -> tuple[int | None, float]:
        """His team's games before week ``now``, byes aside: how many in a row he has
        just missed (``None``: no game yet) and the share of them he played."""
        games = [
            w
            for w in range(1, now)
            if stats.has_game(player_id, w) and not self.on_bye(player_id, w, w)
        ]
        if not games:
            return None, 0.0
        missed = 0
        for week in reversed(games):
            if player_id in stats.week_points(week):
                break
            missed += 1
        return missed, sum(player_id in stats.week_points(w) for w in games) / len(games)

    @classmethod
    def load(cls, root: Path, season: int) -> SeasonReports:
        """Read the season from the nflverse cache at ``root``."""
        cache = Cache(root)
        fix = (
            f"Run: ontheclock nflverse fetch --out {root} --seasons {season} "
            f"--tables {' '.join(TABLES)}"
        )
        try:
            games = [
                r
                for r in cache.rows("schedules")
                if r["season"] == str(season) and r["game_type"] == "REG"
            ]
            rosters = list(cache.rows("weekly_rosters", season))
            injuries = list(cache.rows("injuries", season))
        except NflverseError as error:
            raise NflverseError(f"{error}. {fix}") from error
        if not games or not rosters or not injuries:
            raise NflverseError(f"no {season} rows in the nflverse tables. {fix}")
        loaded = cls.build(injuries, rosters, games)
        log.info("%s reports: %d rows without a Sleeper id", season, loaded.unmatched)
        return loaded

    @classmethod
    def build(
        cls,
        injuries: Iterable[Mapping[str, str]],
        rosters: Iterable[Mapping[str, str]],
        games: Iterable[Mapping[str, str]],
    ) -> SeasonReports:
        """From one season's rows of the three tables (``games``: regular season)."""
        playing: dict[int, set[str]] = {}
        late: dict[int, set[str]] = {}
        for game in games:
            week = int(game["week"])
            teams = {t for k in ("home_team", "away_team") if (t := normalize_team(game[k]))}
            playing.setdefault(week, set()).update(teams)
            if game["weekday"] in LATE_DAYS:
                late.setdefault(week, set()).update(teams)
        weeks = max(playing, default=0)

        roster_rows = [r for r in rosters if r["game_type"] == "REG"]
        ids: dict[str, str] = {}
        for row in roster_rows:
            if sleeper := _sleeper_id(row):
                ids[row["gsis_id"]] = sleeper
        unmatched = 0
        # (rank of the status, status, team) per week and player; the best row wins
        seen: list[dict[str, tuple[int, Status, str | None]]] = [{} for _ in range(weeks)]
        for row in roster_rows:
            player, week = ids.get(row["gsis_id"]), int(row["week"])
            if player is None:
                unmatched += 1
                continue
            if not 1 <= week <= weeks:
                continue
            code = row["status"]
            rank = _ROW_RANK.get(code, len(_ROW_RANK))
            old = seen[week - 1].get(player)
            if old is None or rank < old[0]:
                seen[week - 1][player] = (
                    rank,
                    _STATUS_CODES.get(code, Status.OTHER),
                    normalize_team(row["team"]),
                )
        # A team on its bye has no roster rows: its players keep the week before's.
        for i in range(1, weeks):
            here = playing.get(i + 1, set())
            for player, entry in seen[i - 1].items():
                if entry[2] is not None and entry[2] not in here:
                    seen[i].setdefault(player, entry)

        reports, missing = _injuries(injuries, ids, weeks)
        unmatched += missing
        return cls(
            tuple(reports),
            tuple({p: entry[1] for p, entry in week.items()} for week in seen),
            tuple({p: entry[2] for p, entry in week.items() if entry[2]} for week in seen),
            tuple(frozenset(playing.get(w, ())) for w in range(1, weeks + 1)),
            tuple(frozenset(late.get(w, ())) for w in range(1, weeks + 1)),
            unmatched,
        )


def _injuries(
    rows: Iterable[Mapping[str, str]], ids: Mapping[str, str], weeks: int
) -> tuple[list[dict[str, Report]], int]:
    """Each week's reports by Sleeper id, and how many rows had no id."""
    reports: list[dict[str, Report]] = [{} for _ in range(weeks)]
    unmatched = 0
    for row in rows:
        if row["game_type"] != "REG":
            continue
        player, week = ids.get(row["gsis_id"]), int(row["week"])
        if player is None:
            unmatched += 1
        elif 1 <= week <= weeks:
            status = row["report_status"]
            practice = row["practice_status"].strip()[:1]
            reports[week - 1][player] = Report(
                status if status in _REPORT_STATUS else "", _PRACTICE.get(practice, "")
            )
    return reports, unmatched


def _sleeper_id(row: Mapping[str, str]) -> str:
    return row["sleeper_id"].split(".")[0]


# ------------------------------------------------------------------ features

Features = dict[str, float]


@dataclass(frozen=True)
class State:
    """What is known about a player's health at some week, for weeks after it."""

    code: str
    streak: str
    share: float
    reserve_weeks: int = 0


def _streak(missed: int | None) -> str:
    return "x" if missed is None else str(min(missed, 3))


def this_week_features(
    reports: SeasonReports, player_id: str, week: int, missed: int | None, share: float
) -> Features:
    """For playing ``week`` as known before its kickoff. ``missed``: team games in a
    row he missed before it (``None``: none yet); ``share``: of its games he played."""
    status = reports.roster(player_id, week)
    if status is not Status.ON:
        return {f"roster_{status.value if status else 'none'}": 1.0}
    report = reports.report(player_id, week)
    if report is not None and report.status in ("Out", "Doubtful"):
        return {f"status_{report.status}": 1.0}
    if report is None:
        code = "none"
    elif report.status == "Questionable":
        code = f"questionable_{report.practice or 'L'}"
    else:
        code = "listed"
    streak = _streak(missed)
    features = {f"{code}_{'missed' if streak in '123' else 'played'}": 1.0}
    if streak in "123":
        features[f"streak_{streak}"] = 1.0
    if missed is not None:
        features["share"] = share
    return features


def state(
    reports: SeasonReports, player_id: str, week: int, missed: int | None, share: float
) -> State:
    """What week ``week``'s report and roster say, for the weeks after it. ``missed``
    and ``share`` cover the games already played when it is read (through ``week`` on
    Wednesday of the next week, before ``week`` otherwise)."""
    status = reports.roster(player_id, week)
    reserve = 0
    if status is Status.RESERVE:
        x = week
        while x > 0 and reports.roster(player_id, x) is Status.RESERVE:
            reserve, x = reserve + 1, x - 1
        code = f"reserve_{min(reserve, 5)}"
    elif status is not Status.ON:
        code = f"roster_{status.value if status else 'none'}"
    else:
        report = reports.report(player_id, week)
        if report is None:
            code = "none"
        elif report.status in ("Out", "Doubtful"):
            before = reports.report(player_id, week - 1)
            again = before is not None and before.status in ("Out", "Doubtful")
            code = "out_again" if again else "out"
        elif report.status == "Questionable":
            code = "questionable"
        else:
            code = "listed"
        if missed and not code.startswith("out"):
            code += "_missed"
    return State(code, _streak(missed), share, reserve)


RESERVE_MINIMUM = 4
"""Weeks a player placed on injured reserve must sit out."""


def ahead_features(known: State, ahead: int) -> Features:
    """For a week ``ahead`` weeks after the one ``known`` was read in."""
    log_ahead = math.log(ahead)
    features = {
        f"state_{known.code}": 1.0,
        f"ahead_{known.code}": log_ahead,
        f"streak_{known.streak}": 1.0,
    }
    if known.streak != "x":
        features["share"] = known.share
    if known.reserve_weeks and ahead + known.reserve_weeks <= RESERVE_MINIMUM:
        features["reserve_minimum"] = 1.0
    return features


def chance(model: Mapping[str, float], features: Features) -> float:
    x = sum(model.get(name, 0.0) * value for name, value in features.items())
    return 1.0 / (1.0 + math.exp(-x))


# --------------------------------------------------------------------- models

THIS_WEEK: Mapping[str, float] = {
    "listed_missed": 1.760,
    "listed_played": 3.487,
    "none_missed": -0.275,
    "none_played": 3.553,
    "questionable_D_missed": -1.799,
    "questionable_D_played": -1.037,
    "questionable_F_missed": 1.153,
    "questionable_F_played": 1.018,
    "questionable_L_missed": -0.434,
    "questionable_L_played": 0.336,
    "roster_none": -3.724,
    "roster_other": -4.017,
    "roster_reserve": -5.196,
    "share": 1.246,
    "status_Doubtful": -3.269,
    "status_Out": -4.816,
    "streak_1": 0.206,
    "streak_2": -0.176,
    "streak_3": 0.375,
}
"""This week, as known before kickoff."""
AHEAD_WEDNESDAY: Mapping[str, float] = {
    "ahead_listed": -0.540,
    "ahead_listed_missed": 0.207,
    "ahead_none": -0.590,
    "ahead_none_missed": 0.566,
    "ahead_out": 1.009,
    "ahead_out_again": 0.767,
    "ahead_questionable": -0.408,
    "ahead_questionable_missed": 0.537,
    "ahead_reserve_1": 0.356,
    "ahead_reserve_2": 1.295,
    "ahead_reserve_3": 1.017,
    "ahead_reserve_4": 0.806,
    "ahead_reserve_5": 0.863,
    "ahead_roster_none": 0.890,
    "ahead_roster_other": 0.449,
    "reserve_minimum": -0.695,
    "share": 0.758,
    "state_listed": 1.078,
    "state_listed_missed": 0.488,
    "state_none": 1.389,
    "state_none_missed": 0.215,
    "state_out": -0.030,
    "state_out_again": 0.261,
    "state_questionable": 0.866,
    "state_questionable_missed": 0.945,
    "state_reserve_1": -0.431,
    "state_reserve_2": -1.654,
    "state_reserve_3": -1.117,
    "state_reserve_4": -0.739,
    "state_reserve_5": -1.396,
    "state_roster_none": -1.571,
    "state_roster_other": -0.781,
    "streak_0": 0.584,
    "streak_1": -0.918,
    "streak_2": -0.942,
    "streak_3": -0.900,
    "streak_x": -0.301,
}
"""Weeks ahead, from last week's report with its games played (Wednesday claims)."""
AHEAD_KICKOFF: Mapping[str, float] = {
    "ahead_listed": -0.500,
    "ahead_listed_missed": -0.384,
    "ahead_none": -0.542,
    "ahead_none_missed": 0.122,
    "ahead_out": 0.948,
    "ahead_out_again": 0.820,
    "ahead_questionable": -0.121,
    "ahead_questionable_missed": 0.049,
    "ahead_reserve_1": 0.260,
    "ahead_reserve_2": 1.165,
    "ahead_reserve_3": 1.035,
    "ahead_reserve_4": 0.787,
    "ahead_reserve_5": 0.890,
    "ahead_roster_none": 0.857,
    "ahead_roster_other": 0.436,
    "reserve_minimum": -0.734,
    "share": 0.729,
    "state_listed": 2.152,
    "state_listed_missed": 1.958,
    "state_none": 2.453,
    "state_none_missed": 0.609,
    "state_out": -0.526,
    "state_out_again": -0.223,
    "state_questionable": 1.442,
    "state_questionable_missed": 1.401,
    "state_reserve_1": -0.913,
    "state_reserve_2": -2.080,
    "state_reserve_3": -1.462,
    "state_reserve_4": -1.216,
    "state_reserve_5": -1.988,
    "state_roster_none": -1.970,
    "state_roster_other": -1.235,
    "streak_0": -0.513,
    "streak_1": -0.486,
    "streak_2": -0.548,
    "streak_3": -0.406,
    "streak_x": 0.355,
}
"""Weeks ahead, from this week's report, before its games."""
