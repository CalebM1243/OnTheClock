"""Whose part in the offense is growing or shrinking (issue #2139): each back's, wide
receiver's and tight end's last two games against the games before them, in snap share,
targets and carries. The games and snap shares are the player view's own
(:func:`~ontheclock.waivers.usage_line.usage_weeks`). Sleeper leaves a count of zero out of
a row, so here a game he got into without targets or carries counts as none of them: an
average over several games needs every one of them. Facts only: nothing here is advice
(usage shares were tested as a way to find pickups early and gained nothing)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import Literal

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.domain.enums import Position
from ontheclock.waivers.usage_line import WeekUsage, usage_weeks

LAST_GAMES = 2
MIN_GAMES = 4
SNAP_CHANGE = 15.0
"""Points of snap share that count as a change."""
TOUCH_CHANGE = 4.0
"""Targets and carries together, a game, that count as a change."""
HURT_AFTER = 50
HURT_UNDER = 10
"""A game under this share after one over :data:`HURT_AFTER` is one he left."""
REST_WEEK = 18
STALE_WEEKS = 2
"""Listed only when his last game is this close to the last week read: a bye and a week
missed, not a man who has been out for a month."""

POSITIONS = {p.value: p for p in (Position.RB, Position.WR, Position.TE)}


@dataclass(frozen=True)
class Role:
    player_id: str
    position: str
    team: str
    way: Literal["up", "down"]
    size: float
    """The bigger change in units of its bar: what the list is sorted by."""
    weeks: tuple[int, ...]
    """The two games being compared."""
    snaps_before: int | None
    snaps_now: int | None
    targets_before: float | None
    targets_now: float | None
    carries_before: float | None
    carries_now: float | None
    left_early: tuple[int, ...]


@dataclass(frozen=True)
class NewTeam:
    player_id: str
    position: str
    team: str
    games: int
    """Games for the club he is with now."""


@dataclass(frozen=True)
class Roles:
    through: int
    """The last week read."""
    rows: tuple[Role, ...]
    new_team: tuple[NewTeam, ...]


@dataclass
class _Player:
    position: str
    lines: dict[int, Mapping[str, float]]
    teams: dict[int, str]


def _gather(weeks: Sequence[Sequence[SleeperStatRow]]) -> dict[str, _Player]:
    found: dict[str, _Player] = {}
    for number, rows in enumerate(weeks, start=1):
        for row in rows:
            listed = row.player
            position = None if listed is None else listed.position
            if listed is None or position is None or position not in POSITIONS:
                continue
            one = found.setdefault(row.player_id, _Player(position, {}, {}))
            one.lines.setdefault(number, row.stats)
            if team := row.team or listed.team:
                one.teams.setdefault(number, team)
    return found


def left_early_weeks(games: Sequence[WeekUsage]) -> tuple[int, ...]:
    return tuple(
        game.week
        for before, game in pairwise(games)
        if game.snaps is not None
        and before.snaps is not None
        and game.snaps < HURT_UNDER
        and before.snaps > HURT_AFTER
    )


def _mean(values: Sequence[int | None]) -> float | None:
    """The mean, when every game says; a missing field is never counted as 0."""
    known = [v for v in values if v is not None]
    return None if len(known) < len(values) or not known else sum(known) / len(known)


def _compare(
    player_id: str, one: _Player, team: str, games: Sequence[WeekUsage], left: tuple[int, ...]
) -> Role | None:
    now, before = games[-LAST_GAMES:], games[:-LAST_GAMES]
    pairs = {
        name: (
            _mean([getattr(g, name) for g in before]),
            _mean([getattr(g, name) for g in now]),
        )
        for name in ("snaps", "targets", "carries")
    }
    changes = []
    snaps = pairs["snaps"]
    if snaps[0] is not None and snaps[1] is not None:
        changes.append((snaps[1] - snaps[0]) / SNAP_CHANGE)
    touches = [_mean([(g.targets or 0) + (g.carries or 0) for g in side]) for side in (before, now)]
    if touches[0] is not None and touches[1] is not None:
        changes.append((touches[1] - touches[0]) / TOUCH_CHANGE)
    biggest = max(changes, key=abs, default=0.0)
    if abs(biggest) < 1.0:
        return None

    def shown(value: float | None) -> float | None:
        return None if value is None else round(value, 1)

    return Role(
        player_id,
        one.position,
        team,
        "up" if biggest > 0 else "down",
        round(abs(biggest), 3),
        tuple(g.week for g in now),
        None if snaps[0] is None else round(snaps[0]),
        None if snaps[1] is None else round(snaps[1]),
        shown(pairs["targets"][0]),
        shown(pairs["targets"][1]),
        shown(pairs["carries"][0]),
        shown(pairs["carries"][1]),
        left,
    )


def roles(
    weeks: Sequence[Sequence[SleeperStatRow]], clubs: Mapping[str, str | None] | None = None
) -> Roles:
    """``weeks``: the season's rows, week 1 first. ``clubs``: each player's club now
    (left out: the one of his last game; ``None``: he has none)."""
    rows: list[Role] = []
    moved: list[NewTeam] = []
    for player_id, one in _gather(weeks).items():
        played = [
            replace(g, targets=g.targets or 0, carries=g.carries or 0)
            for g in usage_weeks(one.lines, POSITIONS[one.position])
        ]
        if not played:
            continue
        team = one.teams.get(played[-1].week)
        if clubs is not None and player_id in clubs:
            team = clubs[player_id]
        if not team:
            continue
        here = [g for g in played if one.teams.get(g.week) == team]
        if here and here[-1].week < len(weeks) - STALE_WEEKS:
            continue
        left = left_early_weeks(here)
        games = [g for g in here if g.week not in left]
        if len(games) < MIN_GAMES:
            if games and len(played) >= MIN_GAMES and len(games) < len(played) - len(left):
                moved.append(NewTeam(player_id, one.position, team, len(games)))
            continue
        role = _compare(player_id, one, team, games, left)
        if role is not None:
            rows.append(role)
    rows.sort(key=lambda r: (-r.size, r.player_id))
    moved.sort(key=lambda r: r.player_id)
    return Roles(len(weeks), tuple(rows), tuple(moved))
