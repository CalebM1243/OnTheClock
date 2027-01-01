"""Whether a matchup is decided, and the words for its final score (issue #2120,
docs/ALERTS.md). Pure: no I/O.

A matchup is over when no starter on either side has a game left or running. A game is over
once the scores feed says so and it has lasted its usual time, or, with no feed, once a game
could not still be running; then :data:`SETTLE` passes before anything is said.
"""

from __future__ import annotations

import statistics
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from ontheclock.alerts_push.status_news import PLAYING, grade
from ontheclock.domain.enums import RosterSlot
from ontheclock.lineups.advice import DEFENDER_GROUPS
from ontheclock.lineups.league import EMPTY, LineupTeam, LineupWeek
from ontheclock.lineups.live import GAME, OVER

SETTLE = timedelta(minutes=20)
CLOSE = 1.0
"""Within this many points, a correction could still turn it."""


def due_times(kickoffs: Collection[datetime]) -> list[tuple[datetime, datetime]]:
    """When it is worth looking: from the earliest a game's end can be settled until an hour
    after the latest."""
    hour = timedelta(hours=1)
    return [(k + GAME + SETTLE, k + OVER + SETTLE + hour) for k in sorted(set(kickoffs))]


@dataclass(frozen=True)
class Ends:
    """When the games that matter ended, as far as can be told."""

    kickoffs: Mapping[str, datetime]
    """By team, for the week played. A team not listed has a bye."""
    over: Mapping[str, datetime]
    """By team, when the scores feed was first seen to say its game is over."""

    def end(self, team: str, now: datetime) -> datetime | None:
        """When ``team``'s game ended, or ``None`` while it may still be on."""
        kickoff = self.kickoffs[team]
        seen = self.over.get(team)
        if seen is not None:
            return max(seen, kickoff + GAME)
        return kickoff + OVER if now >= kickoff + OVER else None

    def all_settled(self, teams: Collection[str], now: datetime) -> datetime | None:
        """When the last of ``teams``' games ended, once that is :data:`SETTLE` ago;
        ``None`` while one may be on or just ended. With no game at all: the distant past."""
        last = datetime.min.replace(tzinfo=now.tzinfo)
        for team in teams:
            if team not in self.kickoffs:
                continue
            end = self.end(team, now)
            if end is None or now < end + SETTLE:
                return None
            last = max(last, end)
        return last


def _playing_teams(week: LineupWeek, ends: Ends, now: datetime) -> set[str]:
    """The NFL teams whose games the two lineups still hang on. A starter who is out before
    his game (or on a bye, or an empty slot) has none, but a bench player who could still
    take that slot has. A starter nothing is known of holds it to the week's last game."""
    sides: list[LineupTeam] = [week.mine]
    if week.opponent is not None:
        sides.append(week.opponent)
    teams: set[str] = set()
    for side in sides:
        open_slots: list[str | None] = []  # None: any position could fill it
        for pid in side.active if week.best_ball else (side.starters or ()):
            if pid == EMPTY:
                open_slots.append(None)
                continue
            player = week.players.get(pid) or week.defenders.get(pid)
            if player is None:
                teams |= set(ends.kickoffs)
                continue
            team = player.team
            if team is None or team not in ends.kickoffs:
                open_slots.append(player.position)
                continue
            if grade(player.injury) not in (PLAYING, "doubtful") and now < ends.kickoffs[team]:
                open_slots.append(player.position)
                continue
            teams.add(team)
        if open_slots and not week.best_ball:
            teams |= _fill_ins(week, side, open_slots, ends, now)
    return teams


def _fits(want: str, have: str, seats: tuple[RosterSlot, ...]) -> bool:
    """Whether a ``have`` could come in for a ``want``: the same position, or one of the
    league's seats takes both (a flex, a superflex's quarterback, a defender flex)."""
    want, have = DEFENDER_GROUPS.get(want, want), DEFENDER_GROUPS.get(have, have)
    return want == have or any({want, have} <= {p.value for p in s.eligible} for s in seats)


def _fill_ins(
    week: LineupWeek,
    side: LineupTeam,
    open_slots: list[str | None],
    ends: Ends,
    now: datetime,
) -> set[str]:
    """The teams of the bench players who could still be moved into one of ``open_slots``:
    healthy, their game not begun, and of a position that could come in."""
    started = set(side.starters or ())
    teams: set[str] = set()
    for pid in side.active:
        player = week.players.get(pid) or week.defenders.get(pid)
        if pid in started or player is None or grade(player.injury) not in (PLAYING, "doubtful"):
            continue
        team, have = player.team, player.position
        if team is None or team not in ends.kickoffs or now >= ends.kickoffs[team]:
            continue
        if have is not None and any(
            want is None or _fits(want, have, week.seats) for want in open_slots
        ):
            teams.add(team)
    return teams


@dataclass(frozen=True)
class Score:
    mine: float
    theirs: float | None
    """``None``: a league with no opponent (a guillotine)."""
    median: float | None
    """Where every team also plays the week's median."""
    settled: datetime
    """When the last game it hangs on ended: an older read of the scores won't do."""


def _points(week: LineupWeek, side: LineupTeam) -> float | None:
    """The team's total as the site has it, else its starters' points added up."""
    around = week.around
    if around is not None:
        everyone = [t for game in around.games for t in game] + list(around.ranked)
        for team in [*everyone, *around.idle]:
            if team.team_id == side.team_id and team.points is not None:
                return team.points
    if week.scored is None or side.starters is None or week.best_ball:
        return None
    return round(sum(week.scored.get(p, 0.0) for p in side.starters), 2)


def _median(week: LineupWeek) -> float | None:
    around = week.around
    if around is None:
        return None
    teams = [t for game in around.games for t in game] + list(around.idle)
    scores = [t.points for t in teams if t.points is not None]
    return statistics.median(scores) if scores and len(scores) == len(teams) else None


def decided(week: LineupWeek, ends: Ends, now: datetime) -> Score | None:
    """The final score, or ``None`` when it isn't certain yet or there is none to tell:
    no matchup, a team that is out."""
    if week.out or (week.opponent is None and week.knockout is None):
        return None
    teams = _playing_teams(week, ends, now)
    if week.median_game:  # the median moves until everybody has played
        teams |= set(ends.kickoffs)
    settled = ends.all_settled(teams, now)
    if settled is None:
        return None
    mine = _points(week, week.mine)
    theirs = None if week.opponent is None else _points(week, week.opponent)
    if mine is None or (week.opponent is not None and theirs is None):
        return None
    median = _median(week) if week.median_game else None
    return Score(mine, theirs, median, settled)


def _shown(a: float, b: float) -> tuple[str, str]:
    """One decimal, two where one would show a win as a tie."""
    places = 2 if a != b and f"{a:.1f}" == f"{b:.1f}" else 1
    return f"{a:.{places}f}", f"{b:.{places}f}"


def _margin(a: float, b: float) -> str:
    gap = abs(a - b)
    return f"{gap:.2f}" if gap < 0.1 else f"{gap:.1f}"


def result(mine: float, theirs: float) -> str:
    """``won``, ``lost`` or ``tied``."""
    return "won" if mine > theirs else "lost" if mine < theirs else "tied"


def words(score: Score, *, round_name: str | None = None) -> str:
    """``round_name``: the playoff round, for a team still after the title."""
    mine = score.mine
    median = ""
    if score.median is not None:
        beat = mine > score.median
        median = f"{'beat' if beat else 'missed'} the median"
    if score.theirs is None:
        return f"You scored {mine:.1f} this week."
    theirs = score.theirs
    got = result(mine, theirs)
    a, b = _shown(mine, theirs)
    if got == "tied":
        text = f"A tie at {a}" + (f", and you {median}." if median else ".")
    else:
        joiner = "and" if (got == "won") == median.startswith("beat") else "but"
        head = "You won" if got == "won" else f"You lost by {_margin(mine, theirs)}"
        if median:
            head = f"{head}, {joiner} {median}"
        text = f"{head}, {a} to {b}."
    if got == "won" and round_name == "semifinals":
        text += " You're in the final."
    if got == "won" and round_name == "final":
        text += " You won the title!"
    if abs(mine - theirs) <= CLOSE:
        text += " Not official until Thursday."
    return text


def first_week_words(mine: float, theirs: float) -> str:
    if mine == theirs:
        return f"Level at {mine:.1f} after the first week."
    lead = "lead" if mine > theirs else "trail"
    return f"You {lead} by {_margin(mine, theirs)} after the first week."


def tally(results: Collection[str]) -> str:
    """ "2 wins, 1 loss" of ``won``, ``lost`` and ``tied``."""
    names = (("won", "win", "wins"), ("lost", "loss", "losses"), ("tied", "tie", "ties"))
    listed = list(results)
    parts = [
        f"{n} {one if n == 1 else many}" for got, one, many in names if (n := listed.count(got))
    ]
    return ", ".join(parts)
