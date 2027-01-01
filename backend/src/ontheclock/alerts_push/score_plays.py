"""What a phone alert says about a touchdown, and which there are to tell (issue #2276,
docs/ALERTS.md). Pure: no I/O.

A player's touchdowns are counted from the week's stats and set against what was last told,
so nothing is said twice, whatever the server did in between.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field, replace
from datetime import timedelta

from ontheclock.alerts_push.names import player_name
from ontheclock.lineups.league import EMPTY, LineupTeam, LineupWeek

Stats = Mapping[str, float]
Scorer = Callable[[str, Stats], float]
"""``(sleeper id, his totals)``: what they count for in one league."""

_SCORED = ("rush_td", "rec_td", "pass_td", "st_td")
_DEFENSE_SCORED = ("def_td", "def_st_td")
FLAP = timedelta(minutes=5)
"""A touchdown taken off and back within this is the same one (a review, a late
correction): not told again."""
TEN = 10


def touchdowns(stats: Stats, *, defense: bool) -> int:
    keys = _DEFENSE_SCORED if defense else _SCORED
    return sum(max(0, round(stats.get(key, 0.0))) for key in keys)


@dataclass(frozen=True)
class Starter:
    player_id: str
    """The league's own id."""
    sleeper_id: str
    """Whose stats are his."""
    name: str
    team: str | None
    """His NFL team."""
    defense: bool
    mine: bool


@dataclass(frozen=True)
class Side:
    """One league's two lineups as they stood at kickoff."""

    key: tuple[str, str]
    """Platform and league id."""
    starters: tuple[Starter, ...]
    """Both teams' in turn: mine, then the opponent's."""
    score: Scorer | None = None
    """``None``: the league's rules aren't known, so no points are said."""
    opponent: bool = True
    """``False``: a league with no opponent."""


def sides_of(
    week: LineupWeek,
    key: tuple[str, str],
    ids: Mapping[str, str] | None,
    score: Scorer | None,
) -> Side | None:
    """The starters of a read week. ``ids``: Sleeper's id by the league's own (``None``:
    the league's ids are Sleeper's). ``None`` where nobody sets a lineup."""
    if week.best_ball or week.out or week.mine.starters is None:
        return None

    def of(team: LineupTeam | None, mine: bool) -> list[Starter]:
        found = []
        for pid in (team.starters or ()) if team is not None else ():
            sleeper = pid if ids is None else ids.get(pid)
            if pid == EMPTY or sleeper is None:
                continue
            player = week.players.get(pid)
            if player is not None:
                name, nfl, position = player_name(player), player.team, str(player.position)
            elif (other := week.defenders.get(pid)) is not None:
                name, nfl, position = player_name(other), other.team, str(other.position)
            else:
                continue
            found.append(Starter(pid, sleeper, name, nfl, position == "DEF", mine))
        return found

    starters = of(week.mine, True) + of(week.opponent, False)
    return Side(key, tuple(starters), score, week.opponent is not None)


@dataclass(frozen=True)
class Told:
    """What has been said of a player this week."""

    touchdowns: int
    tens: int
    """The highest multiple of ten points told or passed over."""
    high: int = 0
    lowered: float = 0.0
    """When a touchdown was last taken off him."""

    def kept(self) -> list[float]:
        return [self.touchdowns, self.tens, self.high, self.lowered]

    @staticmethod
    def of(raw: object) -> Told | None:
        if not isinstance(raw, list) or len(raw) != 4:
            return None
        if not all(isinstance(x, int | float) for x in raw):
            return None
        return Told(int(raw[0]), int(raw[1]), int(raw[2]), float(raw[3]))


def step(old: Told | None, count: int, tens: int, now: float) -> tuple[Told, bool, bool]:
    """What to keep of him now, whether a touchdown is news, and whether a new ten is.
    Seen for the first time, he is only noted: nothing before is told."""
    if old is None:
        return Told(count, tens, count), False, False
    high = max(old.high, count)
    lowered = now if count < old.touchdowns else old.lowered
    flap = count <= old.high and now - old.lowered < FLAP.total_seconds()
    scored = count > old.touchdowns and not flap
    passed = tens > old.tens
    return (
        replace(old, touchdowns=count, tens=max(old.tens, tens), high=high, lowered=lowered),
        (scored),
        passed,
    )


def tens_of(points: float) -> int:
    return max(0, math.floor(points / TEN)) * TEN


@dataclass
class Play:
    """A thing to tell: a touchdown, or ten more points, for one player or a passer and
    his catcher."""

    touchdown: bool
    who: list[Starter] = field(default_factory=list)
    """One :class:`Starter` for each player, as the first league has him."""
    mark: int = 0
    """With ``touchdown`` false: the points passed."""


def paired(plays: list[Play], passed: Collection[str], caught: Collection[str]) -> list[Play]:
    """A passer and a catcher of the same club who scored in the same read are one play."""
    out = list(plays)
    for throw in [p for p in out if p.touchdown and p.who[0].sleeper_id in passed]:
        thrower = throw.who[0]
        catches = [
            p
            for p in out
            if p is not throw
            and p.touchdown
            and len(p.who) == 1
            and p.who[0].sleeper_id in caught
            and p.who[0].team == thrower.team
        ]
        if thrower.team is not None and len(catches) == 1:
            throw.who.append(catches[0].who[0])
            out.remove(catches[0])
    return out


def _named(play: Play) -> str:
    return " to ".join(x.name for x in play.who)


def title(play: Play, leagues: int) -> str:
    text = f"Touchdown, {_named(play)}" if play.touchdown else ""
    if not play.touchdown:
        text = f"{_named(play)} passed {play.mark} points"
    return f"{text} (in {leagues} leagues)" if leagues > 1 else text


def standing(mine: float, theirs: float) -> str:
    if round(mine, 1) == round(theirs, 1):
        return f"Level at {mine:.1f}."
    lead = "lead" if mine > theirs else "trail"
    return f"You {lead} {mine:.1f} to {theirs:.1f}."


def line(
    side: Side,
    play: Play,
    gained: Callable[[Starter], float | None],
    totals: tuple[float, float] | None,
) -> str:
    """What the play means in one league: what it added, and how the matchup stands."""
    ids = {x.sleeper_id for x in play.who}
    said = []
    for mine, owner in ((True, "you"), (False, "your opponent")):
        here = [x for x in side.starters if x.sleeper_id in ids and x.mine is mine]
        if not here:
            continue
        gains = [gained(x) for x in here]
        known = [g for g in gains if g is not None]
        total = sum(known)
        if len(known) == len(gains) and total > 0 and play.touchdown:
            said.append(f"+{total:.1f} for {owner}.")
        else:
            said.append(f"A starter of {'yours' if mine else 'your opponent'}.")
    if totals is not None and side.opponent:
        said.append(standing(*totals))
    return " ".join(said)
