"""Who gets the ball close to the goal line (issue #2226): each player's carries and
targets inside the 20, the 10 and the 5, week by week, with his club's totals. Counted from
nflverse's play-by-play (:mod:`ontheclock.lineups.play_reader`).

Left out: plays called back, two-point tries, kneels and sacks. A quarterback's runs are
carries, sneaks included. Regular season only. This is what happened, not advice.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ontheclock.lineups.play_reader import Play, club, download, sleeper_ids

ZONES = (20, 10, 5)
COLUMNS = (
    "season_type",
    "week",
    "posteam",
    "yardline_100",
    "play_type",
    "two_point_attempt",
    "rush_attempt",
    "pass_attempt",
    "sack",
    "complete_pass",
    "rush_touchdown",
    "pass_touchdown",
    "rusher_player_id",
    "receiver_player_id",
)
_KINDS = 4
"""Carries, targets, catches, touchdowns: each in the three zones, in that order."""
_CARRIES, _TARGETS, _CATCHES, _SCORES = range(_KINDS)
_SIZE = _KINDS * len(ZONES)


def _yards(play: Play) -> float | None:
    try:
        return float(play["yardline_100"])
    except ValueError:
        return None


def _yes(play: Play, column: str) -> bool:
    return play[column] == "1"


def _chance(play: Play) -> tuple[str, int, bool, bool] | None:
    """``(player, carry or target, caught, scored)``; ``None`` when the play isn't one."""
    if play["play_type"] not in ("run", "pass") or _yes(play, "two_point_attempt"):
        return None
    if _yes(play, "rush_attempt") and play["rusher_player_id"]:
        return play["rusher_player_id"], _CARRIES, False, _yes(play, "rush_touchdown")
    if _yes(play, "pass_attempt") and not _yes(play, "sack") and play["receiver_player_id"]:
        caught = _yes(play, "complete_pass")
        return play["receiver_player_id"], _TARGETS, caught, _yes(play, "pass_touchdown")
    return None


def count(plays: Iterator[Play], ids: Mapping[str, str]) -> dict[str, Any]:
    """``{"through", "weeks": {week: {"players": {id: [club, *12]}, "clubs": {club: [*12]}}}}``
    with Sleeper's ids (nflverse's own, which no page lists, where Sleeper's is unknown)."""
    weeks: dict[str, dict[str, dict[str, list[Any]]]] = {}
    through = 0
    for play in plays:
        if play["season_type"] != "REG" or not play["week"].isdecimal():
            continue
        through = max(through, int(play["week"]))
        yards, chance = _yards(play), _chance(play)
        if yards is None or yards > ZONES[0] or chance is None:
            continue
        gsis, kind, caught, scored = chance
        week = weeks.setdefault(play["week"], {"players": {}, "clubs": {}})
        team = club(play["posteam"])
        row = week["players"].setdefault(ids.get(gsis, gsis), [team] + [0] * _SIZE)
        total = week["clubs"].setdefault(team, [0] * _SIZE)
        for place, zone in enumerate(ZONES):
            if yards > zone:
                continue
            for tally, happened in ((kind, True), (_CATCHES, caught), (_SCORES, scored)):
                if happened:
                    row[1 + tally * len(ZONES) + place] += 1
                    total[tally * len(ZONES) + place] += 1
    return {"through": through, "weeks": weeks}


def fetch(season: int, seen: str | None) -> dict[str, Any] | None:
    return download(season, COLUMNS, lambda plays, roster: count(plays, sleeper_ids(roster)), seen)


@dataclass(frozen=True)
class Zone:
    carries: int
    targets: int
    catches: int
    touchdowns: int
    club: int
    """His club's carries and targets there, in the same weeks."""


@dataclass(frozen=True)
class Chances:
    player_id: str
    team: str
    """The club of his latest week counted."""
    zones: tuple[Zone, ...]
    """Inside the 20, 10 and 5."""


def summed(kept: Mapping[str, Any], last: int | None) -> Sequence[Chances]:
    """Each player over the season, or over its ``last`` weeks. A man who changed clubs is
    set against the totals of each club he played for, in the weeks he played there."""
    first = 1 if last is None else kept["through"] - last + 1
    totals: dict[str, list[int]] = {}
    clubs: dict[str, list[int]] = {}
    team: dict[str, str] = {}
    for number in sorted(kept["weeks"], key=int):
        if int(number) < first:
            continue
        week = kept["weeks"][number]
        for player, (his, *counts) in week["players"].items():
            mine = totals.setdefault(player, [0] * _SIZE)
            of = clubs.setdefault(player, [0] * len(ZONES))
            theirs = week["clubs"][his]
            for at, value in enumerate(counts):
                mine[at] += value
            for place in range(len(ZONES)):
                of[place] += (
                    theirs[_CARRIES * len(ZONES) + place] + theirs[_TARGETS * len(ZONES) + place]
                )
            team[player] = his
    return [
        Chances(
            player,
            team[player],
            tuple(_zone(mine, place, clubs[player][place]) for place in range(len(ZONES))),
        )
        for player, mine in totals.items()
    ]


def _zone(mine: Sequence[int], place: int, club_total: int) -> Zone:
    carries, targets, catches, touchdowns = (
        mine[kind * len(ZONES) + place] for kind in range(_KINDS)
    )
    return Zone(carries, targets, catches, touchdowns, club_total)
