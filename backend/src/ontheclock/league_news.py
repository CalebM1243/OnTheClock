"""What a week of NFL news did to one league (#3046): the saved changes, kept to the players
somebody in the league drafted or had, each with whose he is. Pure: the reading of the
league and of the saved lists is the caller's (api/league_news.py).

Facts only. Nothing here says whether a change is good or bad for anybody.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from ontheclock import club_changes, depth_changes, injury_changes
from ontheclock.adapters.espn.players import SleeperPlayer

Kind = Literal["club", "gone", "starter", "not_starter", "hurt", "back", "rose", "fell", "rookie"]

MOST_ROWS = 100
STOOD_DAYS = 7
"""A depth chart change counts once it has stood this long: charts are noisy before camp."""
LONG_WORDS = frozenset({"IR", "PUP"})
"""Injury words that mean weeks, not one game."""

_ORDER: tuple[Kind, ...] = (
    "club",
    "gone",
    "starter",
    "not_starter",
    "hurt",
    "back",
    "rose",
    "fell",
    "rookie",
)


@dataclass(frozen=True, slots=True)
class Held:
    """Whose a player is in this league."""

    team: int
    """The team that has him, or had him last; the drafting team if nobody does."""
    round: int | None
    """The round ``team`` or ``drafted_by`` took him in; ``None``: undrafted."""
    drafted_by: int | None = None
    """Set when ``team`` is not the one who drafted him."""


@dataclass(frozen=True, slots=True)
class Averages:
    """Average picks, player id to pick, with the day the copy was taken."""

    day: date
    places: Mapping[str, float]


@dataclass(frozen=True, slots=True)
class Saved:
    clubs: Iterable[club_changes.Change] = ()
    depth: Iterable[depth_changes.Change] = ()
    injuries: Iterable[injury_changes.Change] = ()
    now: Averages | None = None
    """The newest copy taken by the week's end, and the one a week before it."""
    before: Averages | None = None
    rookies: Collection[str] = ()
    """Player ids of this year's NFL draft."""


@dataclass(frozen=True, slots=True)
class Row:
    player_id: str
    name: str
    position: str
    club: str | None
    """His club now."""
    kind: Kind
    before: str | None
    after: str | None
    day: str
    held: Held
    beside: str | None = None
    """For a rookie: the league's player at his position on the club that drafted him."""


def held_by(
    drafted: Mapping[str, tuple[int, int]], rosters: Mapping[int, Collection[str]]
) -> dict[str, Held]:
    """``drafted``: player id to (team, round). ``rosters``: each team's players at the end.
    A player on a roster is that team's; one nobody has stays with who drafted him."""
    out = {
        player_id: Held(team=team, round=round_) for player_id, (team, round_) in drafted.items()
    }
    for team, players in rosters.items():
        for player_id in players:
            took = drafted.get(player_id)
            out[player_id] = Held(
                team=team,
                round=None if took is None else took[1],
                drafted_by=None if took is None or took[0] == team else took[0],
            )
    return out


@dataclass(frozen=True, slots=True)
class _Found:
    player_id: str
    kind: Kind
    before: str | None
    after: str | None
    day: str


def _clubs(rows: Iterable[club_changes.Change], first: str, last: str) -> list[_Found]:
    """Two moves in one week are one; there and back is none."""
    moved: dict[str, list[club_changes.Change]] = {}
    for row in rows:
        if first <= row.day <= last:
            moved.setdefault(row.player_id, []).append(row)
    out = []
    for player_id, changes in moved.items():
        changes.sort(key=lambda c: c.day)
        before, after = changes[0].before, changes[-1].after
        if before == after:
            continue
        kind: Kind = "gone" if after is None else "club"
        out.append(_Found(player_id, kind, before, after, changes[-1].day))
    return out


def _depth(rows: Iterable[depth_changes.Change], first: str, last: str) -> list[_Found]:
    """To or from first on the chart, in the week the change had stood long enough. Changes
    a few days apart are one, so a place held for less than that is no change at all."""
    runs: dict[str, list[list[depth_changes.Change]]] = {}
    for row in sorted(rows, key=lambda r: r.day):
        mine = runs.setdefault(row.player_id, [])
        if mine and row.day <= _stood(mine[-1][-1].day):
            mine[-1].append(row)
        else:
            mine.append([row])
    out = []
    for player_id, changes in runs.items():
        for run in changes:
            before, after, stood = run[0].before, run[-1].after, _stood(run[-1].day)
            if not first <= stood <= last or (before == 1) == (after == 1):
                continue
            kind: Kind = "starter" if after == 1 else "not_starter"
            words = (None if before is None else str(before), None if after is None else str(after))
            out.append(_Found(player_id, kind, *words, stood))
    return out


def _stood(day: str) -> str:
    return (date.fromisoformat(day) + timedelta(days=STOOD_DAYS)).isoformat()


def _injuries(rows: Iterable[injury_changes.Change], first: str, last: str) -> list[_Found]:
    out: dict[str, _Found] = {}
    for row in sorted(rows, key=lambda r: r.day):
        was, now = row.before in LONG_WORDS, row.after in LONG_WORDS
        if first <= row.day <= last and was != now:
            kind: Kind = "hurt" if now else "back"
            out[row.player_id] = _Found(row.player_id, kind, row.before, row.after, row.day)
    return list(out.values())


def _averages(saved: Saved, round_size: int, first: str) -> list[_Found]:
    """Moved a round or more since the week before. Which way, never where to: the numbers
    are Sleeper's and aren't shown on this route."""
    now, before = saved.now, saved.before
    if now is None or before is None or now.day.isoformat() < first or round_size < 1:
        return []
    out = []
    for player_id, place in now.places.items():
        was = before.places.get(player_id)
        if was is None or abs(place - was) < round_size:
            continue
        kind: Kind = "rose" if place < was else "fell"
        out.append(_Found(player_id, kind, None, None, now.day.isoformat()))
    return out


def _row(found: _Found, player: SleeperPlayer, held: Held, beside: str | None = None) -> Row:
    return Row(
        player_id=found.player_id,
        name=player.name,
        position=player.position.value if player.position else "",
        club=player.team,
        kind=found.kind,
        before=found.before,
        after=found.after,
        day=found.day,
        held=held,
        beside=beside,
    )


def _rank(row: Row, mine: int | None) -> tuple[bool, int, int, str]:
    """Yours first, then early rounds, then what changes most."""
    return (
        row.held.team != mine,
        row.held.round if row.held.round is not None else 1000,
        _ORDER.index(row.kind),
        row.name,
    )


def _rookies(
    moved: Iterable[_Found],
    saved: Saved,
    holders: Mapping[str, Held],
    players: Mapping[str, SleeperPlayer],
    mine: int | None,
) -> list[Row]:
    """A rookie who landed on the club of somebody's player at the same position."""
    out = []
    for found in moved:
        rookie = players.get(found.player_id)
        if found.kind != "club" or found.before is not None or rookie is None:
            continue
        if found.player_id not in saved.rookies:
            continue
        there = [
            (other, held)
            for pid, held in holders.items()
            if (other := players.get(pid)) is not None
            and pid not in saved.rookies
            and other.team == found.after
            and other.position == rookie.position
        ]
        if there:
            other, held = min(
                there, key=lambda t: (t[1].team != mine, t[1].round or 1000, t[0].name)
            )
            rookie_row = _Found(found.player_id, "rookie", None, found.after, found.day)
            out.append(_row(rookie_row, rookie, held, other.name))
    return out


def week_of_news(
    saved: Saved,
    holders: Mapping[str, Held],
    players: Mapping[str, SleeperPlayer],
    *,
    end: date,
    mine: int | None,
    round_size: int,
) -> list[Row]:
    """The seven days up to ``end``, most telling first. ``round_size``: teams in the
    league, how far an average pick has to move."""
    first = (end - timedelta(days=6)).isoformat()
    last = end.isoformat()
    moved = _clubs(saved.clubs, first, last)
    found = [
        *moved,
        *_depth(saved.depth, first, last),
        *_injuries(saved.injuries, first, last),
        *_averages(saved, round_size, first),
    ]
    rows = [
        _row(one, player, holders[one.player_id])
        for one in found
        if one.player_id in holders and (player := players.get(one.player_id)) is not None
    ]
    rows.extend(_rookies(moved, saved, holders, players, mine))
    rows.sort(key=lambda r: _rank(r, mine))
    return rows[:MOST_ROWS]
