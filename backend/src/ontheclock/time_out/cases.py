"""One season's injury absences, from nflverse rosters, snap counts and injury reports.

An absence starts with the first game a regular (30% or more of his team's offensive snaps
in his games before it) missed while listed on the injury report or on reserve, and ends
with the next game in which he took an offensive snap. Its length is the number of weeks
from the one to the other, so a bye on the way counts. Still out when his team's regular
season ends is not "back": it is kept as not back after that many weeks (censored).
Quarterbacks, backs, receivers and tight ends, regular season only.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from ontheclock.domain.nfl import normalize_team
from ontheclock.time_out.parts import part_of

POSITIONS = ("QB", "RB", "WR", "TE")
MIN_SHARE = 0.3
AGAIN_WEEKS = 4
RECENT_REPORT = 2
"""A player who goes on reserve often drops off the report: the last one this many weeks
back still names what he hurt."""

Rows = Iterable[Mapping[str, str]]


@dataclass(frozen=True)
class Case:
    season: int
    player: str
    position: str
    part: str
    weeks: int
    """Weeks from the first game missed to the game he played, or to the season's last."""
    back: bool
    reserve: bool
    again: bool | None
    """Missed a game hurt again within four weeks of coming back (``None``: no later game)."""


@dataclass
class _Player:
    position: str = ""
    teams: dict[int, str] = field(default_factory=dict)
    reserve: set[int] = field(default_factory=set)
    reports: dict[int, str] = field(default_factory=dict)
    shares: dict[int, float] = field(default_factory=dict)

    def team_at(self, week: int) -> str:
        seen = [w for w in self.teams if w <= week]
        return self.teams[max(seen) if seen else min(self.teams)]

    def part_at(self, week: int) -> str | None:
        """What kept him out in ``week``, or ``None`` when nothing says he was hurt."""
        if week in self.reports:
            return part_of(self.reports[week])
        if week not in self.reserve:
            return None
        earlier = [w for w in self.reports if week - RECENT_REPORT <= w < week]
        return part_of(self.reports[max(earlier)]) if earlier else None


def _read(
    rosters: Rows, snaps: Rows, injuries: Rows
) -> tuple[dict[str, _Player], dict[str, set[int]]]:
    players: dict[str, _Player] = {}
    ids: dict[str, str] = {}
    for row in rosters:
        position = "RB" if row["position"] == "FB" else row["position"]
        if row["game_type"] != "REG" or position not in POSITIONS or not row["gsis_id"]:
            continue
        found = players.setdefault(row["gsis_id"], _Player())
        found.position = position
        week = int(row["week"])
        found.teams[week] = normalize_team(row["team"]) or row["team"]
        if row["status"] == "RES":
            found.reserve.add(week)
        if row["pfr_id"]:
            ids[row["pfr_id"]] = row["gsis_id"]
    team_weeks: dict[str, set[int]] = {}
    for row in snaps:
        if row["game_type"] != "REG":
            continue
        week = int(row["week"])
        team_weeks.setdefault(normalize_team(row["team"]) or row["team"], set()).add(week)
        player = players.get(ids.get(row["pfr_player_id"], ""))
        if player is not None and float(row["offense_snaps"] or 0) > 0:
            player.shares[week] = float(row["offense_pct"] or 0)
    for row in injuries:
        player = players.get(row["gsis_id"])
        words = row["report_primary_injury"] or row["practice_primary_injury"]
        if player is not None and words and row.get("game_type", "REG") == "REG":
            player.reports[int(row["week"])] = words
    return players, team_weeks


def _weeks_of(player: _Player, team_weeks: Mapping[str, set[int]]) -> list[int]:
    """The weeks his team (the one he was on that week) played, in order."""
    last = max((max(w) for w in team_weeks.values() if w), default=0)
    return [w for w in range(1, last + 1) if w in team_weeks.get(player.team_at(w), ())]


def _cases_of(
    season: int,
    name: str,
    player: _Player,
    weeks: list[int],
    last_share: float,
) -> list[Case]:
    found: list[Case] = []
    at = 0
    while at < len(weeks):
        first = weeks[at]
        part = None if first in player.shares else player.part_at(first)
        before = [s for w, s in player.shares.items() if w < first]
        share = sum(before) / len(before) if before else last_share
        if part is None or share < MIN_SHARE:
            at += 1
            continue
        end = next((i for i in range(at + 1, len(weeks)) if weeks[i] in player.shares), None)
        last = weeks[-1] if end is None else weeks[end]
        reserve = any(first <= w < last or (end is None and w == last) for w in player.reserve)
        after = [] if end is None else weeks[end + 1 : end + 1 + AGAIN_WEEKS]
        again = any(w not in player.shares and player.part_at(w) for w in after) if after else None
        found.append(
            Case(season, name, player.position, part, last - first, end is not None, reserve, again)
        )
        at = len(weeks) if end is None else end
    return found


def season_cases(
    season: int,
    rosters: Rows,
    snaps: Rows,
    injuries: Rows,
    last_share: Mapping[str, float],
) -> tuple[list[Case], dict[str, float]]:
    """``season``'s absences, and each player's mean snap share for the next season's."""
    players, team_weeks = _read(rosters, snaps, injuries)
    found: list[Case] = []
    means: dict[str, float] = {}
    for name in sorted(players):
        player = players[name]
        weeks = _weeks_of(player, team_weeks)
        found += _cases_of(season, name, player, weeks, last_share.get(name, 0.0))
        if player.shares:
            means[name] = sum(player.shares.values()) / len(player.shares)
    return found, means
