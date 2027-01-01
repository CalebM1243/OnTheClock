"""A preview of one fantasy matchup before it is played (issue #2201): fixed sentences filled
with facts the other pages show, as the built-in recap has. No model writes it and it gives
no advice. Team names only, so the text can be sent to the other manager. Pure: no I/O."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

POSITIONS = ("QB", "RB", "WR", "TE", "K", "DEF")
_PLURAL = {
    "QB": "quarterback",
    "RB": "running backs",
    "WR": "receivers",
    "TE": "tight end",
    "K": "kicker",
    "DEF": "defense",
}
EDGE = 2.0
"""A position is worth a sentence once one side is expected this much higher there."""
CLOSE = 0.05
"""A chance this near even is called even."""
CLEAR = 0.15
_MOST_HURT = 2

# Three of each, taken by the week: the same opening never comes two weeks running.
_HEADLINES: dict[str, tuple[str, str, str]] = {
    "favorite": ("{me} is the favorite", "Advantage {me}", "{them} has work to do"),
    "close": (
        "A close one on paper",
        "Little between {me} and {them}",
        "This one could go either way",
    ),
    "underdog": ("{them} is the favorite", "Advantage {them}", "{me} has work to do"),
    "unknown": ("{me} meets {them}", "{me} against {them}", "Next up: {me} and {them}"),
}


@dataclass(frozen=True)
class Starter:
    name: str
    position: str | None
    projected: float
    injury: str | None


@dataclass(frozen=True)
class Series:
    wins: int
    losses: int
    ties: int
    last: tuple[int, float, float] | None
    """The season, and the two scores of the last meeting, mine first."""


@dataclass(frozen=True)
class Matchup:
    season: int
    week: int
    me: str
    them: str
    mine: Sequence[Starter]
    theirs: Sequence[Starter]
    chance: float | None
    """Mine, with both lineups as set; ``None`` where the pages show no odds."""
    series: Series | None = None
    playoffs: float | None = None
    """My chance of making the playoffs."""


@dataclass(frozen=True)
class Position:
    position: str
    mine: float
    theirs: float


@dataclass(frozen=True)
class Preview:
    headline: str
    sentences: tuple[str, ...]
    positions: tuple[Position, ...]


def percent(chance: float) -> int:
    """As the pages say it: never "0%" or "100%" of a game still to be played."""
    return min(99, max(1, round(chance * 100)))


def _situation(chance: float | None) -> str:
    if chance is None:
        return "unknown"
    if abs(chance - 0.5) < CLEAR:
        return "close"
    return "favorite" if chance > 0.5 else "underdog"


def _odds(m: Matchup) -> str | None:
    if m.chance is None:
        return None
    if abs(m.chance - 0.5) < CLOSE:
        return f"It is close to even: {m.me} wins {percent(m.chance)}% of the time."
    return f"{m.me} has a {percent(m.chance)}% chance to win."


def positions(m: Matchup) -> tuple[Position, ...]:
    def total(side: Sequence[Starter], position: str) -> float:
        return round(sum(p.projected for p in side if p.position == position), 1)

    held = {p.position for p in (*m.mine, *m.theirs)}
    return tuple(
        Position(spot, total(m.mine, spot), total(m.theirs, spot))
        for spot in POSITIONS
        if spot in held
    )


def _edge(team: str, spot: Position, by: float) -> str:
    words = _PLURAL[spot.position]
    verb = "are" if words.endswith("s") else "is"
    return f"{team}'s {words} {verb} expected to score {round(by)} more."


def _edges(m: Matchup) -> list[str]:
    """The widest gap each way."""
    spots = positions(m)
    found = []
    best = max(spots, key=lambda s: s.mine - s.theirs, default=None)
    if best is not None and best.mine - best.theirs >= EDGE:
        found.append(_edge(m.me, best, best.mine - best.theirs))
    worst = max(spots, key=lambda s: s.theirs - s.mine, default=None)
    if worst is not None and worst.theirs - worst.mine >= EDGE:
        found.append(_edge(m.them, worst, worst.theirs - worst.mine))
    return found


def _leaders(m: Matchup) -> str | None:
    if not m.mine or not m.theirs:
        return None
    mine, theirs = (max(side, key=lambda p: p.projected) for side in (m.mine, m.theirs))
    return (
        f"{mine.name} leads {m.me} at {mine.projected:.1f} expected points, "
        f"and {theirs.name} leads {m.them} at {theirs.projected:.1f}."
    )


def _hurt(m: Matchup) -> list[str]:
    hurt = [p for p in (*m.mine, *m.theirs) if p.injury]
    hurt.sort(key=lambda p: -p.projected)
    return [f"{p.name} is listed as {p.injury}." for p in hurt[:_MOST_HURT]]


def _series(m: Matchup) -> list[str]:
    series = m.series
    if series is None or series.wins + series.losses + series.ties == 0:
        return [f"{m.me} and {m.them} have not met before."] if series is not None else []
    ties = f", with {series.ties} tied" if series.ties else ""
    if series.wins == series.losses:
        found = [f"The series is level at {series.wins} each{ties}."]
    else:
        ahead = m.me if series.wins > series.losses else m.them
        high, low = max(series.wins, series.losses), min(series.wins, series.losses)
        found = [f"{ahead} leads the series {high} to {low}{ties}."]
    if series.last is not None:
        season, mine, theirs = series.last
        if mine != theirs:
            winner = m.me if mine > theirs else m.them
            high_score, low_score = max(mine, theirs), min(mine, theirs)
            found.append(
                f"{winner} won the last meeting, {high_score:.2f} to {low_score:.2f}, in {season}."
            )
    return found


def preview(m: Matchup) -> Preview:
    """Fewer facts, fewer sentences."""
    opening = _HEADLINES[_situation(m.chance)][(m.season + m.week) % 3]
    sentences = [_odds(m), *_edges(m), _leaders(m), *_hurt(m), *_series(m)]
    if m.playoffs is not None:
        sentences.append(f"{m.me} is at {percent(m.playoffs)}% to make the playoffs.")
    return Preview(
        headline=opening.format(me=m.me, them=m.them),
        sentences=tuple(s for s in sentences if s is not None),
        positions=positions(m),
    )


def other_game(first: str, second: str, chance: float | None) -> str:
    """One sentence on another game of the week; ``chance``: the first side's."""
    if chance is None:
        return f"{first} plays {second}."
    if abs(chance - 0.5) < CLOSE:
        return f"{first} against {second} is close to even."
    favorite, other, odds = (first, second, chance) if chance > 0.5 else (second, first, 1 - chance)
    return f"{favorite} is favored over {other}, {percent(odds)}% to win."
