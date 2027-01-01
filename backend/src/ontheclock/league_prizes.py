"""Who has won which of a league's prizes (issue #2207). Pure: no I/O.

The prizes and who has paid are what the person who collects typed; the results come from
the league's finished weeks and its finish. No money is held or moved here.

Ties share a prize. A prize that isn't decided yet names who leads it now.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

CHAMPION = "champion"
SECOND = "second"
THIRD = "third"
MOST_POINTS = "most_points"
BEST_RECORD = "best_record"
WEEKLY = "weekly"
LAST_PLACE = "last_place"
"""The last place pays this in: money into the pot, not a prize."""
KINDS = (CHAMPION, SECOND, THIRD, MOST_POINTS, BEST_RECORD, WEEKLY, LAST_PLACE)
FINISH = (CHAMPION, SECOND, THIRD)
TIE = 0.001
DEFAULT_REGULAR_WEEKS = 14


@dataclass(frozen=True)
class Prize:
    kind: str
    amount: int


@dataclass(frozen=True)
class Week:
    week: int
    playoff: bool
    scores: Mapping[int, float]


@dataclass(frozen=True)
class Standing:
    team: int
    wins: int = 0
    losses: int = 0
    ties: int = 0
    points_for: float = 0.0


@dataclass(frozen=True)
class Season:
    """What the league's finished weeks say."""

    weeks: Sequence[Week] = ()
    standings: Sequence[Standing] = ()
    """After the last finished regular-season week."""
    regular_weeks: int = DEFAULT_REGULAR_WEEKS
    finish: Mapping[str, int] = field(default_factory=dict)
    """:data:`FINISH` -> team, for the places that are decided."""
    provisional_week: int | None = None
    """A week whose scores the platform may still correct."""

    @property
    def regular_over(self) -> bool:
        return any(w.week >= self.regular_weeks for w in self.weeks)


@dataclass(frozen=True)
class Row:
    kind: str
    amount: int
    winners: tuple[int, ...] = ()
    """Who won it, or while ``open`` who leads now."""
    week: int | None = None
    open: bool = False
    value: float | None = None
    """The winning score or point total."""
    margin: float | None = None
    """``most_points`` while open: how far the leader is ahead."""
    record: tuple[int, int, int] | None = None
    provisional: bool = False


def _top(values: Mapping[int, float], *, lowest: bool = False) -> tuple[tuple[int, ...], float]:
    best = (min if lowest else max)(values.values())
    return tuple(sorted(t for t, v in values.items() if abs(v - best) <= TIE)), best


def _share_of_wins(s: Standing) -> float:
    played = s.wins + s.losses + s.ties
    return (s.wins + s.ties / 2) / played if played else 0.0


def _season_row(prize: Prize, season: Season) -> Row:
    """Most points, best record or last place, from the standings."""
    standings = season.standings
    open_ = not season.regular_over
    if not standings:
        return Row(prize.kind, prize.amount, open=True)
    if prize.kind == MOST_POINTS:
        totals = {s.team: s.points_for for s in standings}
        winners, best = _top(totals)
        behind = [v for t, v in totals.items() if t not in winners]
        margin = round(best - max(behind), 2) if open_ and behind else None
        return Row(prize.kind, prize.amount, winners, open=open_, value=best, margin=margin)
    if not any(s.wins + s.losses + s.ties for s in standings):
        return Row(prize.kind, prize.amount, open=True)  # no games: no record to have
    shares = {s.team: _share_of_wins(s) for s in standings}
    winners, _ = _top(shares, lowest=prize.kind == LAST_PLACE)
    held = next(s for s in standings if s.team == winners[0])
    record = (held.wins, held.losses, held.ties)
    return Row(prize.kind, prize.amount, winners, open=open_, record=record)


def _weekly_rows(prize: Prize, season: Season, playoff_weeks: bool) -> list[Row]:
    rows = []
    for week in sorted(season.weeks, key=lambda w: w.week):
        if (week.playoff and not playoff_weeks) or not week.scores:
            continue
        winners, best = _top(week.scores)
        rows.append(
            Row(
                prize.kind,
                prize.amount,
                winners,
                week=week.week,
                value=best,
                provisional=week.week == season.provisional_week,
            )
        )
    return rows


def rows_of(prizes: Sequence[Prize], season: Season, *, playoff_weeks: bool) -> list[Row]:
    """One row a prize, and one a finished week for the weekly prize."""
    rows: list[Row] = []
    for prize in prizes:
        if prize.kind == WEEKLY:
            rows += _weekly_rows(prize, season, playoff_weeks)
        elif prize.kind in FINISH:
            team = season.finish.get(prize.kind)
            winners = () if team is None else (team,)
            rows.append(Row(prize.kind, prize.amount, winners, open=team is None))
        else:
            rows.append(_season_row(prize, season))
    return rows


def totals_of(rows: Sequence[Row]) -> dict[int, float]:
    """What each team has won so far: decided prizes only, a shared one split."""
    totals: dict[int, float] = {}
    for row in rows:
        if row.open or row.kind == LAST_PLACE:
            continue
        for team in row.winners:
            totals[team] = totals.get(team, 0.0) + row.amount / len(row.winners)
    return {team: round(value, 2) for team, value in totals.items()}


def offered(prizes: Sequence[Prize], season: Season, *, playoff_weeks: bool, playoffs: int) -> int:
    """What the prizes add up to over the season. ``playoffs``: how many playoff weeks."""
    weeks = season.regular_weeks + (playoffs if playoff_weeks else 0)
    return sum(
        p.amount * (weeks if p.kind == WEEKLY else 1) for p in prizes if p.kind != LAST_PLACE
    )
