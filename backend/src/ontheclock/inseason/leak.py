"""Are Sleeper's past weekly projections safe to backtest on? (issue 337)

A backtest may only use what was known before each game. Sleeper keeps no old copies,
and a past week's rows carry update stamps from after the games. This compares, player
by player, what the captures held before kickoff (docs/CAPTURES.md) with what Sleeper
answers for the same week after the games. If the values of the players who played are
the same, a past week fetched today can stand for what was shown at the time.

"Before kickoff" is the newest capture taken before :data:`CUTOFF_HOUR` UTC on the day
of the player's game (early enough for every kickoff); a player missing from it had no
projection then. The day is the earlier of the one the captures named and the one Sleeper
names now, so a game moved up never lets a capture from after it count. Sleeper may
rightly move a projection between that capture and kickoff, so the share that moved
between the two newest differing pre-game captures is reported beside the result, as
the ordinary movement.

A projection removed afterwards from players who did not play would tell a backtest who
sat, even with every other value untouched, so those players are judged too.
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
SAT_MARGIN = 0.05
SAT_MIN_MOVED = 5
"""The players who did not play count as rewritten when more of them moved than the
ordinary movement by this margin, and at least this many of them."""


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
    """Players who neither played nor were on the gameday active list."""
    ordinary_moved: int = 0
    ordinary_of: int = 0
    """Of the players in two pre-game captures, how many moved between the newest two."""
    captures_used: int = 0
    left_out: int = 0
    """Projected players with no capture from before their game."""
    days_after: int = 0
    """Full days from the last game's day to the check."""

    @property
    def verdict(self) -> str:
        if self.played.players < MIN_PLAYERS:
            return "cannot tell"
        if self.played.share_same < SAFE_SHARE:
            return "not time-safe"
        return "time-safe for players who played only" if self.sat_rewritten else "time-safe"

    @property
    def ordinary_share(self) -> float:
        return self.ordinary_moved / self.ordinary_of if self.ordinary_of else 0.0

    @property
    def sat_rewritten(self) -> bool:
        moved = self.sat.players - self.sat.same
        return moved >= SAT_MIN_MOVED and moved / self.sat.players > (
            self.ordinary_share + SAT_MARGIN
        )

    def lines(self) -> list[str]:
        return [
            f"{self.season} week {self.week}: {self.captures_used} captures before kickoff",
            self.played.line("played"),
            self.sat.line("did not play"),
            f"ordinary movement between pre-game captures: {self.ordinary_share:.1%} of "
            f"{self.ordinary_of} players",
            f"left out, no capture from before their game: {self.left_out}",
            f"verdict: {self.verdict}",
            f"covers: projected stats only (a row's injury status is as of when it is read), "
            f"days from the last game to this check: {self.days_after}; repeat some weeks "
            "later before trusting old weeks",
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


Payload = dict[str, dict[str, Any]]
"""One capture's rows by player id."""


def _load(store: CaptureStore, captures: Sequence[Capture]) -> list[tuple[Capture, Payload]]:
    loaded: dict[str, Payload] = {}
    for capture in captures:
        if capture.file not in loaded:
            loaded[capture.file] = _rows(store.load(capture), capture.file)
    return [(capture, loaded[capture.file]) for capture in captures]


def _earliest(*cutoffs: datetime | None) -> datetime | None:
    return min((cutoff for cutoff in cutoffs if cutoff is not None), default=None)


def _team_cutoffs(rows: Payload) -> dict[str, datetime]:
    """Each team's cutoff as Sleeper has it now, for players it no longer lists."""
    found: dict[str, datetime] = {}
    for row in rows.values():
        team, cutoff = row.get("team"), _cutoff(row)
        if isinstance(team, str) and cutoff is not None:
            found[team] = min(cutoff, found.get(team, cutoff))
    return found


def _player_cutoff(
    pid: str,
    captured: Sequence[tuple[Capture, Payload]],
    after: Payload,
    teams: Mapping[str, datetime],
) -> datetime | None:
    """The earlier of the cutoff now and the one in the newest capture naming him."""
    then = next((rows[pid] for _, rows in reversed(captured) if pid in rows), None)
    row = after.get(pid) or then
    if row is None:
        return None
    now = _cutoff(after[pid]) if pid in after else teams.get(str(row.get("team")))
    return _earliest(now, _cutoff(then) if then is not None else None)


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

    captured = _load(store, captures)
    days_after = (now - max(kickoffs)).days
    report = Report(season, week, days_after=days_after)
    teams = _team_cutoffs(after)
    used: set[str] = set()
    for pid in set(after).union(*(rows for _, rows in captured)):
        cutoff = _player_cutoff(pid, captured, after, teams)
        pre = [
            (capture, rows)
            for capture, rows in captured
            if cutoff is not None and capture.taken_at < cutoff
        ]
        if not pre:
            later = _projected(after.get(pid))
            report.left_out += later is not None or any(pid in rows for _, rows in captured)
            continue
        used.update(capture.sha256 for capture, _ in pre)
        newest, rows = pre[-1]
        then = _projected(rows.get(pid))
        later = _projected(after.get(pid))
        earlier = next(
            (old for capture, old in reversed(pre) if capture.sha256 != newest.sha256), None
        )
        if earlier is not None:
            old = _projected(earlier.get(pid))
            if old is not None or then is not None:
                report.ordinary_of += 1
                report.ordinary_moved += old is None or then is None or not _same(old, then)
        if then is not None or later is not None:
            _count(report.played if pid in played else report.sat, then, later)
    if not used:
        raise LeakCheckError("no capture was taken before the week's games")
    report.captures_used = len(used)
    return report
