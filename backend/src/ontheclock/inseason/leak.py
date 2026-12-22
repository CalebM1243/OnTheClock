"""Are Sleeper's past weekly projections safe to backtest on? (issue 337)

A backtest may only use what was known before each game. Sleeper keeps no old copies,
and a past week's rows carry update stamps from after the games. This compares, player
by player, what the captures held before kickoff (docs/CAPTURES.md) with what Sleeper
answers for the same week after the games. If the values of the players who played are
the same, a past week fetched today can stand for what was shown at the time.

"Before kickoff" is the newest capture taken before :data:`CUTOFF_HOUR` UTC on the day
of the player's game (early enough for every kickoff). Sleeper may rightly move a
projection between that capture and kickoff, so the share that moved between the two
newest pre-game captures is reported beside the result, as the ordinary movement.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from ontheclock.inseason.store import Capture, CaptureStore

CUTOFF_HOUR = 13
"""UTC: before the earliest kickoff there is (9:30 in New York, the games abroad)."""
SAME = 0.01
MIN_PLAYERS = 100
"""With fewer players who both played and were projected, there is no verdict."""
SAFE_SHARE = 0.99


class LeakCheckError(Exception):
    """Why the week could not be checked."""


@dataclass
class Group:
    """Players who had a projection before kickoff, after the games, or both."""

    players: int = 0
    same: int = 0
    changed: int = 0
    gone: int = 0
    """Projected before kickoff, not afterwards."""
    added: int = 0
    """Projected afterwards only."""
    points_moved: float = 0.0
    """The sum of the absolute PPR points differences of the changed ones."""

    @property
    def share_same(self) -> float:
        return self.same / self.players if self.players else 0.0

    def line(self, name: str) -> str:
        moved = self.points_moved / self.changed if self.changed else 0.0
        return (
            f"{name}: {self.players} players, {self.share_same:.1%} unchanged; "
            f"{self.changed} changed (by {moved:.2f} PPR points on average), "
            f"{self.gone} lost their projection, {self.added} gained one"
        )


@dataclass
class Report:
    season: str
    week: int
    played: Group = field(default_factory=Group)
    sat: Group = field(default_factory=Group)
    """Players with no snap in the week."""
    ordinary_moved: int = 0
    ordinary_of: int = 0
    """Of the players in two pre-game captures, how many moved between the newest two."""
    captures_used: int = 0

    @property
    def verdict(self) -> str:
        if self.played.players < MIN_PLAYERS:
            return "cannot tell"
        return "time-safe" if self.played.share_same >= SAFE_SHARE else "not time-safe"

    def lines(self) -> list[str]:
        ordinary = self.ordinary_moved / self.ordinary_of if self.ordinary_of else 0.0
        return [
            f"{self.season} week {self.week}: {self.captures_used} captures before kickoff",
            self.played.line("played"),
            self.sat.line("did not play"),
            f"ordinary movement between the two newest pre-game captures: {ordinary:.1%} of "
            f"{self.ordinary_of} players",
            f"verdict: {self.verdict}",
        ]


def _stats(row: Mapping[str, Any]) -> dict[str, float]:
    """The projected stats that score points (draft positions move on their own)."""
    return {
        name: float(value)
        for name, value in row["stats"].items()
        if isinstance(value, int | float)
        and not isinstance(value, bool)
        and not name.startswith(("adp", "pos_adp"))
    }


def _same(before: Mapping[str, Any], after: Mapping[str, Any]) -> bool:
    a, b = _stats(before), _stats(after)
    return all(abs(a.get(name, 0.0) - b.get(name, 0.0)) <= SAME for name in a.keys() | b.keys())


def _points(row: Mapping[str, Any]) -> float:
    return _stats(row).get("pts_ppr", 0.0)


def _rows(raw: Any, what: str) -> dict[str, dict[str, Any]]:
    if not isinstance(raw, list):
        raise LeakCheckError(f"{what} is not a list of rows")
    return {
        row["player_id"]: row
        for row in raw
        if isinstance(row, dict)
        and isinstance(row.get("player_id"), str)
        and isinstance(row.get("stats"), dict)
    }


def _cutoff(row: Mapping[str, Any]) -> datetime | None:
    try:
        day = date.fromisoformat(str(row.get("date")))
    except ValueError:
        return None
    return datetime.combine(day, time(CUTOFF_HOUR), UTC)


def _pre_game(
    store: CaptureStore, captures: Sequence[Capture]
) -> tuple[dict[str, list[dict[str, Any]]], int]:
    """Each player's pre-game rows, oldest first, one per payload that differed; and
    how many different captures gave one."""
    before: dict[str, list[dict[str, Any]]] = {}
    used: set[str] = set()
    loaded: dict[str, dict[str, dict[str, Any]]] = {}
    for capture in captures:
        if capture.file not in loaded:
            loaded[capture.file] = _rows(store.load(capture), capture.file)
        for pid, row in loaded[capture.file].items():
            cutoff = _cutoff(row)
            if cutoff is None or capture.taken_at >= cutoff:
                continue
            used.add(capture.sha256)
            history = before.setdefault(pid, [])
            if capture.status == "saved" or not history:
                history.append(row)
    return before, len(used)


def _count(group: Group, then: Mapping[str, Any] | None, later: Mapping[str, Any] | None) -> None:
    """One player with a projection before (``then``), after (``later``) or both."""
    group.players += 1
    if then is None:
        group.added += 1
    elif later is None:
        group.gone += 1
    elif _same(then, later):
        group.same += 1
    else:
        group.changed += 1
        group.points_moved += abs(_points(later) - _points(then))


def _projected(row: dict[str, Any] | None) -> dict[str, Any] | None:
    return row if row is not None and _points(row) > 0 else None


def compare(
    store: CaptureStore,
    season: str,
    week: int,
    projections: Any,
    stats: Any,
    now: datetime,
) -> Report:
    """``projections`` and ``stats``: what Sleeper answers for the week now."""
    if store.verify():
        raise LeakCheckError("the captures' record is damaged (sleeper captures --list)")
    key = f"{season}/w{week:02d}"
    captures = sorted(store.entries("week-projections", key), key=lambda c: c.taken_at)
    if not captures:
        raise LeakCheckError(f"no captures of {season} week {week} in {store.root}")
    after = _rows(projections, "Sleeper's answer")
    played = {
        pid
        for pid, row in _rows(stats, "Sleeper's stats").items()
        if row["stats"].get("gp", 0) or row["stats"].get("gms_active", 0)
    }
    if not after or not played:
        raise LeakCheckError("Sleeper has no projections or no stats for the week yet")
    kickoffs = [cutoff for row in after.values() if (cutoff := _cutoff(row)) is not None]
    if not kickoffs or now < max(kickoffs) + timedelta(days=1):
        raise LeakCheckError("the week's games are not all over; run it again later")

    before, used = _pre_game(store, captures)
    if not before:
        raise LeakCheckError("no capture was taken before the week's games")

    report = Report(season, week, captures_used=used)
    for pid in before.keys() | after.keys():
        then = _projected(before[pid][-1] if pid in before else None)
        later = _projected(after.get(pid))
        if then is None and later is None:
            continue
        cutoff = _cutoff(after[pid]) if pid in after else None
        if pid not in before and cutoff is not None and cutoff <= captures[0].taken_at:
            continue  # no capture from before this game, so nothing to compare
        _count(report.played if pid in played else report.sat, then, later)
    pairs = [rows for rows in before.values() if len(rows) > 1]
    report.ordinary_of = len(pairs)
    report.ordinary_moved = sum(not _same(rows[-2], rows[-1]) for rows in pairs)
    return report
