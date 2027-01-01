"""How the asking person's own last week ended, while that is still the news (issue #1475):
from the end of the week's games until the next week's first kickoff. Pure.

Said only when it is certain: the week is the newest finished one, both weeks of a two-week
matchup are in, and an ESPN read is from after the week's last game.

A guillotine league has no result to tell, only that you got through (issue #1628), and only
once the site has marked who went out: scores are corrected after the games, so the lowest
one is not yet the one out."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from ontheclock.story.facts import ChopTeam, StoryBook
from ontheclock.waivers.matchup import WeekLines

GAME_LENGTH = timedelta(hours=4)
"""From a kickoff to a score that is complete, overtime included."""


@dataclass(frozen=True, slots=True)
class LastWeek:
    points: float
    opponent_points: float
    won: bool | None
    """``None``: a tie."""
    until: datetime
    """The next week's first kickoff."""


@dataclass(frozen=True, slots=True)
class GotThrough:
    """A guillotine week you are still in after."""

    points: float
    out_name: str
    """Who the site marks out; the lowest scorer of them when two went."""
    out_points: float
    until: datetime


def got_through(
    out: tuple[ChopTeam, ...], decided: bool, mine: float | None, team: int, until: datetime
) -> GotThrough | None:
    """``mine``: the person's score, ``None`` when they did not play. ``None``: nobody is
    marked out yet, you went out, or the league is decided (the season's end says it)."""
    if not out or decided or mine is None or any(t.team == team for t in out):
        return None
    scored = [(t.points, t.name) for t in out if t.points is not None]
    if len(scored) != len(out):
        return None
    points, name = min(scored)
    return GotThrough(round(mine, 2), name, round(points, 2), until)


def next_kickoff(coming: WeekLines | None) -> datetime | None:
    """The first kickoff of ``coming``, the games of the week after; ``None``: not known."""
    if coming is None or not coming.games:
        return None
    return min(g.kickoff for g in coming.games.values())


def told(scores: tuple[float, float] | None, coming: WeekLines | None) -> LastWeek | None:
    """``scores``: the person's points, then the opponent's."""
    until = next_kickoff(coming)
    if scores is None or until is None:
        return None
    mine, theirs = scores
    return LastWeek(mine, theirs, None if mine == theirs else mine > theirs, until)


def _scores(book: StoryBook, weeks: tuple[int, ...], team: int) -> tuple[float, float] | None:
    """``team``'s points and its opponent's over ``weeks``; ``None`` without a game in each."""
    mine = theirs = 0.0
    for week in weeks:
        facts = book.weeks.get(week)
        games = () if facts is None or facts.guillotine else facts.games
        game = next((g for g in games if team in (g.first.team, g.second.team)), None)
        if game is None:
            return None
        me, other = game.first, game.second
        totals = (game.total_first, game.total_second) if game.unsure else (None, None)
        if me.team != team:
            me, other = other, me
            totals = totals[::-1]
        if totals[0] is not None and totals[1] is not None:
            return totals[0], totals[1]  # the platform's own total of both weeks
        mine += me.points
        theirs += other.points
    return round(mine, 2), round(theirs, 2)


def last_week_of(
    book: StoryBook,
    week: int,
    team: int | None,
    *,
    long_matchups: Mapping[int, tuple[int, int]],
    played: WeekLines | None,
    coming: WeekLines | None,
    read_at: datetime | None,
) -> LastWeek | GotThrough | None:
    """``played``: the games of ``week``; ``coming``: of the week after. ``read_at``: when
    an ESPN history was read (``None``: a Sleeper league, read by the server just now)."""
    if team is None or not book.weeks or week != max(book.weeks):
        return None
    until = next_kickoff(coming)
    if until is None:
        return None
    if read_at is not None and (
        played is None
        or not played.games
        or read_at < max(g.kickoff for g in played.games.values()) + GAME_LENGTH
    ):
        return None
    facts = book.weeks[week]
    if facts.guillotine:
        mine = next((line.points for line in facts.table if line.team == team), None)
        decided = facts.champion is not None or bool(facts.finishes)
        return got_through(facts.knocked_out, decided, mine, team, until)
    span = long_matchups.get(week, (week,))
    scores = None if week != span[-1] else _scores(book, span, team)
    return told(scores, coming)
