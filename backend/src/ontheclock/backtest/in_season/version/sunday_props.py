"""The reported-only row of issue #731: player props choosing the Sunday pickup as well as
the lineup, less props choosing the lineup alone. Both sides are question 7's version
(``SUN+both``) with question 6's corrected numbers; it decides nothing.

As in the research code: a player Sleeper shows a number for gets the props' correction on
top of it, in the pickup at Sunday noon and in the lineup before each kickoff. Wednesday's
look is the same on both sides."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import fields
from typing import Any

from ontheclock.backtest.in_season import props, ranges
from ontheclock.backtest.in_season.version import league as lg
from ontheclock.backtest.in_season.version import report
from ontheclock.backtest.in_season.version.knowledge import AtLook
from ontheclock.backtest.in_season.version.replay import Seat, Version
from ontheclock.inseason.seasons import LeagueSeason

LINEUP, BOTH = "props in the lineup", "props in pickup and lineup"
FLOOR = 0.05
"""A corrected number never falls to none: he would read as not playing."""

Correction = Callable[[str, int, int], float]
"""``(player, week, minute)`` -> points the props add, as known then."""


def correction(numbers: props.Numbers) -> Correction:
    weeks = frozenset(numbers.data.weeks)

    def add(player: str, week: int, minute: int) -> float:
        if week not in weeks:
            return 0.0
        base = numbers.sleeper(week).get(player, 0.0)
        return numbers.priced(week, minute * 60.0).get(player, base) - base

    return add


class PricedLook(AtLook):
    """A Sunday look whose number carries the props' correction."""

    add: Correction

    @classmethod
    def over(cls, look: AtLook, add: Correction) -> PricedLook:
        out = cls(**{f.name: getattr(look, f.name) for f in fields(look)})
        out.add = add
        return out

    def number(self, player: str, week: int) -> float | None:
        value = super().number(player, week)
        if not value:
            return value
        moved = self.add(player, week, self.at(week))
        return max(FLOOR, value + moved) if moved else value


class PricedSeat(Seat):
    """A seat whose lineup is set from corrected numbers."""

    add: Correction

    def _number(self, player: str, week: int, minute: int) -> float:
        value = super()._number(player, week, minute)
        if self.number[week].get(player, 0.0) <= 0:
            return value
        moved = self.add(player, week, minute)
        return max(FLOOR, value + moved) if moved else value


def league_rows(
    league: LeagueSeason, season: lg.Season, scorings: lg.Scorings, data: props.Inputs
) -> dict[str, Any]:
    """:func:`~.league.league_rows` with the two arms of the row in place of question 7's."""

    def plan(found: lg.Scoring) -> tuple[Callable[..., Seat], list[Version]]:
        numbers = props.Numbers(data, league, lambda _: found.stats)  # type: ignore[arg-type]
        add = correction(numbers)

        def seat(*args: Any, **kwargs: Any) -> Seat:
            out = PricedSeat(*args, **kwargs)
            out.add = add
            return out

        return seat, [
            Version(LINEUP, lg.NEW, found.new, found.sun),
            Version(BOTH, lg.NEW, found.new, PricedLook.over(found.sun, add)),
        ]

    return lg.league_rows(league, season, scorings, plan)


def text(rows: Sequence[Mapping[str, Any]], *, sealed: bool) -> str:
    found = report.seats(rows)
    head = "Reported only (#731): player props choosing the Sunday pickup as well as the lineup"
    if not found.results:
        raise SystemExit("#731: no league had a competitive seat: no row")
    gain = report.difference(found, BOTH, LINEUP)
    leagues = len({r.league for r in found.results})
    spread = (
        "no range" if gain is ranges.NOTHING else f"{gain.text()}; a result below 0 closes the lead"
    )
    return (
        f"{head}\n   {len(found.results)} competitive seats in {leagues} "
        f"{'sealed' if sealed else 'tune'} leagues; props in pickup and lineup minus props in the"
        f" lineup only, points a week: {spread}\n"
        "   the replay behind this row was not compared with the research's own\n"
    )
