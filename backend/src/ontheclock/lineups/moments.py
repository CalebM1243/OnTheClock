"""What just happened to a player, from two reads of the week's stats (issue #2007).

Only what the difference between the reads proves is said: one catch added gives that
catch's yards; several plays at once give their sum. A count that goes down is a
correction, and takes the old line with it. The first read of a week is a starting point,
and so is the first one after a gap: nothing is invented for a time nobody was looking.

Held in memory for every league at once, this week and no more than a few others, each
player's last :data:`PER_PLAYER` changes. What they are worth is each league's own to
work out (:func:`worth`). No I/O.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

GAP = timedelta(minutes=5)
"""A longer silence than this between two reads starts over."""
PER_PLAYER = 40
WEEKS_KEPT = 2

Stats = Mapping[str, float]

_BANDED = ("pts_allow", "yds_allow")
"""Paid by the range a total falls in (ESPN), so the total before is kept beside the
change."""
_TAKEN_BACK = {
    "rec_td": "touchdown catch",
    "rush_td": "touchdown run",
    "pass_td": "touchdown pass",
    "def_td": "defensive touchdown",
    "pass_int": "interception",
    "int": "interception",
    "fum_lost": "fumble lost",
    "fum_rec": "fumble recovery",
    "fgm": "field goal",
    "xpm": "extra point",
    "safe": "safety",
}


@dataclass(frozen=True)
class Moment:
    at: datetime
    player_id: str
    """Sleeper's number."""
    words: str
    change: Stats
    """Each stat that moved, by how much."""
    before: Stats
    """The totals in :data:`_BANDED` as they stood."""


@dataclass
class _Week:
    since: datetime
    read_at: datetime
    totals: dict[str, Stats] = field(default_factory=dict)
    found: dict[str, deque[Moment]] = field(default_factory=dict)


class Moments:
    def __init__(self) -> None:
        self._weeks: dict[tuple[int, int], _Week] = {}

    def observe(self, season: int, week: int, rows: Mapping[str, Stats], now: datetime) -> None:
        """A new read of the week's stats: ``rows`` by Sleeper's number. A player missing
        from it keeps what he had."""
        if not rows:
            return
        held = self._weeks.get((season, week))
        if held is None:
            while len(self._weeks) >= WEEKS_KEPT:
                del self._weeks[min(self._weeks, key=lambda k: self._weeks[k].read_at)]
            self._weeks[(season, week)] = _Week(now, now, dict(rows))
            return
        gap = now - held.read_at > GAP
        held.read_at = now
        for player_id, stats in rows.items():
            old = held.totals.get(player_id, {})
            held.totals[player_id] = stats
            if not gap:
                self._note(held, player_id, old, stats, now)

    def _note(self, held: _Week, player_id: str, old: Stats, new: Stats, now: datetime) -> None:
        change = {
            key: moved
            for key in old.keys() | new.keys()
            if (moved := round(new.get(key, 0.0) - old.get(key, 0.0), 2))
        }
        if not change:
            return
        undone = [key for key in _TAKEN_BACK if change.get(key, 0.0) < 0]
        words = f"Taken back: {_TAKEN_BACK[undone[0]]}" if undone else words_of(change)
        if words is None:
            return
        kept = held.found.setdefault(player_id, deque(maxlen=PER_PLAYER))
        if undone:
            gone = next((m for m in reversed(kept) if m.change.get(undone[0], 0.0) > 0), None)
            if gone is not None:
                kept.remove(gone)
        before = {key: old[key] for key in _BANDED if key in old}
        kept.append(Moment(now, player_id, words, change, before))

    def since(self, season: int, week: int) -> datetime | None:
        held = self._weeks.get((season, week))
        return None if held is None else held.since

    def of(self, season: int, week: int, players: Collection[str]) -> list[Moment]:
        """Theirs, newest first."""
        held = self._weeks.get((season, week))
        if held is None:
            return []
        found = [m for p in players for m in held.found.get(p, ())]
        return sorted(found, key=lambda m: m.at, reverse=True)


def worth(moment: Moment, score: Callable[[Stats], float]) -> float:
    """What it changed a player's points by, under a league's ``score`` of his totals."""
    after = dict(moment.before)
    for key, moved in moment.change.items():
        after[key] = after.get(key, 0.0) + moved
    return round(score(after) - score(moment.before), 2)


def _count(change: Stats, key: str) -> int:
    return max(0, round(change.get(key, 0.0)))


def _several(n: int, one: str, many: str) -> str:
    return one if n == 1 else f"{n} {many}"


def _carried(
    change: Stats, count_key: str, stem: str, one: str, many: str, scored: str
) -> str | None:
    """Catches, runs or passes: the yards of a single play only when one was added."""
    n, tds = _count(change, count_key), _count(change, f"{stem}_td")
    yards = round(change.get(f"{stem}_yd", 0.0))
    if n == 1:
        return f"{yards}-yard touchdown {one}" if tds == 1 else f"{yards}-yard {one}"
    if n == 0:
        if tds:
            return _several(tds, f"touchdown {scored}", f"touchdown {many}")
        if not yards:
            return None
        side = {"rec": "receiving", "rush": "rushing", "pass": "passing"}[stem]
        return f"{abs(yards)} {side} yards {'added' if yards > 0 else 'taken off'}"
    said = f"{n} {many}, {yards} yards"
    return said + (f", {_several(tds, 'touchdown', 'touchdowns')}" if tds else "")


def _kicks(change: Stats) -> list[str]:
    said = []
    if made := _count(change, "fgm"):
        distance = round(change.get("fgm_yds", 0.0))
        far = f" from {distance}" if made == 1 and distance > 0 else ""
        said.append(_several(made, f"field goal{far}", "field goals"))
    for key, one, many in (
        ("xpm", "extra point", "extra points"),
        ("fgmiss", "missed field goal", "missed field goals"),
        ("xpmiss", "missed extra point", "missed extra points"),
    ):
        if n := _count(change, key):
            said.append(_several(n, one, many))
    return said


def _turned(change: Stats) -> list[str]:
    said = []
    for key, one, many in (
        ("sack", "sack", "sacks"),
        ("pass_int", "interception", "interceptions"),
        ("int", "interception", "interceptions"),
        ("fum_rec", "fumble recovery", "fumble recoveries"),
        ("fum_lost", "fumble lost", "fumbles lost"),
        ("def_td", "defensive touchdown", "defensive touchdowns"),
        ("safe", "safety", "safeties"),
        ("blk_kick", "blocked kick", "blocked kicks"),
    ):
        if n := _count(change, key):
            said.append(_several(n, one, many))
    if any(_count(change, f"{stem}_2pt") for stem in ("pass", "rush", "rec")):
        said.append("two-point conversion")
    return said


def words_of(change: Stats) -> str | None:
    """``change`` in words; ``None`` when nothing in it is worth a line."""
    plays = [
        _carried(change, "pass_cmp", "pass", "pass", "completions", "pass"),
        _carried(change, "rush_att", "rush", "run", "runs", "run"),
        _carried(change, "rec", "rec", "catch", "catches", "catch"),
    ]
    said = [p for p in plays if p] + _kicks(change) + _turned(change)
    if allowed := _count(change, "pts_allow"):
        said.append(f"gave up {allowed} points")
    if not said and (yards := _count(change, "yds_allow")):
        said.append(f"gave up {yards} yards")
    if not said:
        return None
    line = "; ".join(said)
    return line[0].upper() + line[1:]
