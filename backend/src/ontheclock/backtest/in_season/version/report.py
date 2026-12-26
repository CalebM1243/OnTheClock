"""Add question 7's saved rows up, by the rule in docs/IN_SEASON_TEST_2026.md."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ontheclock.backtest.in_season import ranges as rg
from ontheclock.backtest.in_season.version import league as lg
from ontheclock.domain.enums import Position
from ontheclock.waivers.backtest import SeatResult, WaiverBacktestConfig, WaiverReport
from ontheclock.waivers.replay import SeatSeason

KEEP_ABOVE = 1.6
"""A miss whose range tops out below this, half of what the version showed before, takes
those leagues back to the floor of 6, 2 moves and no forecast."""
FIRST_STEP_ABOVE = 0.5
"""The first step passes only if its range is above this many points a week: the replay
leaves players the real manager added between Wednesday and Sunday open to our side (issue
#834). Measured on this replay (issue #1868), that lean was worth 0.30 [0.10, 0.53] to the
first step on 2025 and 0.16 on average over 2022 to 2025. It was 0.3 until 26 December 2026,
and 0 before #834."""
SECOND_STEP_ABOVE = 0.2
"""The second step passes only above this: the lean was worth 0.12 [-0.06, 0.30] to it on
2025, 0.06 on average over four seasons. It was 0.1, and 0 before #834."""
REAL_MANAGER_ABOVE = 0.5
"""An issue about the real manager is filed only if that range is above this: that row
carries the first step's lean. It was 0.3, and 0 before #834."""
DUMMY_ABOVE = 0.0
"""The dummy keeps its line at 0, which is stricter for us."""


@dataclass(frozen=True)
class Verdict:
    arm: str
    """The arm that carries the verdict: the version, or its own-numbers form."""
    first: rg.Estimate
    second: rg.Estimate
    dummy: rg.Estimate

    @property
    def passed(self) -> bool:
        return self.first.low > FIRST_STEP_ABOVE and not self.dummy_passes

    @property
    def second_judged(self) -> bool:
        return self.passed and self.arm == lg.VERSION

    @property
    def dummy_passes(self) -> bool:
        return self.dummy.low > DUMMY_ABOVE


def _seasons(league: str, seat: Mapping[str, Any], leave_out: str | None) -> SeatResult:
    weeks = seat["weeks"]
    seasons = {
        name: SeatSeason(
            name,
            (0.0,) * weeks,
            0.0,
            0.0,
            False,
            started={player: points * weeks for player, points in started.items()},
            starts=seat["starts"][name],
        )
        for name, started in seat["arms"].items()
        if name != leave_out
    }
    held = {player for season in seasons.values() for player in season.starts}
    only_its = set(seat["starts"].get(leave_out, ())) - held if leave_out else set()
    positions = {
        player: Position(value)
        for player, value in seat["positions"].items()
        if player not in only_its
    }
    return SeatResult(league, seat["seat"], seasons, True, positions)


def seats(rows: Iterable[Mapping[str, Any]], *, leave_out: str | None = None) -> WaiverReport:
    """Every competitive seat. ``leave_out``: an arm, and the players only it started, as
    if it had never been replayed, so that an arm that decides nothing moves no range."""
    results = [
        _seasons(row["league"], seat, leave_out) for row in rows for seat in row.get("seats", ())
    ]
    return WaiverReport(WaiverBacktestConfig(), (), results)


def difference(report: WaiverReport, first: str, second: str) -> rg.Estimate:
    if not report.results or not all({first, second} <= r.seasons.keys() for r in report.results):
        return rg.NOTHING
    return rg.estimate(*report.points_draws(first, second, seed=rg.SEED))


def judge(report: WaiverReport, *, own_numbers: bool) -> Verdict:
    arm = lg.OWN if own_numbers else lg.VERSION
    return Verdict(
        arm,
        difference(report, arm, lg.WED),
        difference(report, arm, lg.SUN),
        difference(report, lg.DUMMY, lg.WED),
    )


def _moves(rows: Sequence[Mapping[str, Any]], arm: str) -> str:
    found = [s["moves"][arm] for row in rows for s in row.get("seats", ()) if arm in s["moves"]]
    return f"{sum(found) / len(found):.1f}" if found else "none"


def text(rows: Sequence[Mapping[str, Any]], *, own_numbers: bool, sealed: bool) -> str:
    report = seats(rows, leave_out=lg.NO_FORECAST)  # the reported-only arm moves no other line
    if not report.results:
        raise SystemExit("question 7: no league had a competitive seat: no report")
    found = judge(report, own_numbers=own_numbers)
    first, second = found.first, found.second
    leagues = len({r.league for r in report.results})
    out = [
        "7. Does the new waiver version beat advice read only on Wednesday?",
        f"   {len(report.results)} competitive seats in {leagues} {'sealed' if sealed else 'tune'}"
        " leagues; points a week over the regular season",
        f"   moves a season: Wednesday only {_moves(rows, lg.WED)}, the version"
        f" {_moves(rows, found.arm)}",
    ]
    if own_numbers:
        out.append(
            "   the weekly numbers are not cleared: the version WITHOUT Sleeper's number carries"
            " the verdict"
        )
    out += [
        f"   first step, {found.arm} minus Wednesday only: {first.text()}",
        f"   smallest effect seen four times in five: {first.smallest_effect:.2f};"
        f" chance to pass on a season like this: {first.chance_above(FIRST_STEP_ABOVE):.0%}",
    ]
    if found.dummy_passes:
        out.append(
            "   VERDICT: VOID. The dummy passed, so this question's test is broken and decides"
            " nothing."
        )
    elif found.passed:
        out.append(
            "   VERDICT: PASS. So the docs may say the whole version held in a season it wasn't "
            "built on (nothing about ESPN leagues, one part of it alone, or managers)."
        )
    elif first.high < KEEP_ABOVE:
        out.append(
            f"   VERDICT: NOT SHOWN, and the top of the range is below +{KEEP_ABOVE}. So"
            " 'confirmed' comes out of the docs and the page, and those leagues go back to the"
            " floor of 6, 2 moves and no forecast."
        )
    else:
        out.append(
            "   VERDICT: NOT SHOWN. So 'confirmed' comes out of the docs and the page; the "
            "version stays on until 2027's check (#646)."
        )
    dealt = (
        "PASSES, so this question's test is broken" if found.dummy_passes else "fails, as it must"
    )
    out.append(f"   dummy: {found.dummy.text()}: {dealt}")
    if found.second_judged:
        verdict = (
            "PASS: the lower floor and the forecast together held (the forecast alone is not"
            " judged)"
        )
        if not second.low > SECOND_STEP_ABOVE:
            verdict = "not shown, and nothing changes"
        out.append(f"   second step, the version minus the plain Sunday look: {second.text()}")
        out.append(f"   smallest effect {second.smallest_effect:.2f}; VERDICT: {verdict}")
    elif found.passed:
        out.append(f"   reported only, {found.arm} minus the plain Sunday look: {second.text()}")
    else:
        out.append(f"   not judged, {found.arm} minus the plain Sunday look: {second.text()}")

    out.append("   reported beside it, deciding nothing:")
    real = difference(report, found.arm, lg.REAL)
    out.append(f"   {found.arm} minus the real manager: {real.text()}")
    if real.low > REAL_MANAGER_ABOVE:
        out.append(
            f"   its whole range is above +{REAL_MANAGER_ABOVE}: file an issue (this can't take"
            " 'not proven' off)"
        )
    out.append(f"   {found.arm} minus no moves: {difference(report, found.arm, lg.NOTHING).text()}")
    out.append(
        f"   without any Sleeper number, minus Wednesday only: "
        f"{difference(report, lg.OWN, lg.WED).text()}"
    )
    if not own_numbers:
        out.append(
            f"   the version minus Wednesday only: {difference(report, lg.VERSION, lg.WED).text()}"
        )
    live = difference(report, lg.LIVE, lg.WED)
    out.append(
        f"   live forecast (page's weights), minus Wednesday only: {live.text()}"
        if live is not rg.NOTHING
        else "   live forecast (page's weights): not given"
    )
    alone = difference(seats(rows), lg.VERSION, lg.NO_FORECAST)
    out.append(
        f"   the version minus the same without the forecast: {alone.text()}"
        if alone is not rg.NOTHING
        else "   the version minus the same without the forecast: not given"
    )
    return "\n".join(out) + "\n"
