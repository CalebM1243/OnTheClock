"""Add the saved rows up into the five questions of docs/IN_SEASON_TEST_2026.md. Pass
lines and wording are the plan's; only the verdict weights decide."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from ontheclock.backtest.in_season import ranges as rg
from ontheclock.backtest.in_season.inputs import PAGE, VERDICT
from ontheclock.backtest.in_season.jobs import ODD_POINTS, floor_arm
from ontheclock.domain.enums import Position
from ontheclock.trades.analysis import CONFIDENCE_MIN_WEEKS, CONFIDENCE_SLOPE, SHOWN_SCALE
from ontheclock.trades.backtest import CLEAR_WINNER
from ontheclock.waivers.backtest import SeatResult, WaiverBacktestConfig, WaiverReport
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.replay import SeatSeason

SHUFFLES = 10
"""Shuffles of the gap sizes whose mean multiplier is question 4's yardstick for knowing
nothing: with the lineup change as the forecast they score 0.6 to 0.66, not 0.49."""
VOID = "   VERDICT: VOID. The dummy passed, so this question's test is broken and decides nothing."
"""In place of a verdict and what it calls for, as in question 7."""
NO_DUMMY = "no dummy of its own; question 1's dummy uses the same second look"
TWO_CONDITIONS = 0.95
"""Chance a range around the truth holds it, for the questions with a second condition."""


@dataclass(frozen=True)
class Question:
    number: int
    title: str
    result: rg.Estimate
    page: rg.Estimate
    """The same with the page's own weights: printed, never the verdict."""
    passed: bool
    page_passes: bool
    then: str
    """What the verdict calls for."""
    measure: str
    chance: float
    dummy: rg.Estimate | None = None
    dummy_passes: bool = False
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        # A question whose dummy passes is void: it has not passed, whatever its range.
        if self.dummy_passes:
            object.__setattr__(self, "passed", False)


# ------------------------------------------------------------------ waivers


def _odd(row: Mapping[str, Any]) -> bool:
    return any(sum(s["arms"]["real"].values()) > ODD_POINTS for s in row[VERDICT])


def waiver_report(
    rows: Iterable[Mapping[str, Any]], weights: str, group: str = "active"
) -> WaiverReport:
    """The seats of one ``group`` of managers (``active`` or ``competitive``) as the waiver
    backtest's report, odd leagues out."""
    results: list[SeatResult] = []
    for row in rows:
        seats = row.get(weights)
        if seats is None:
            continue
        if _odd(row):
            continue
        for seat in seats:
            if seat[group]:
                results.append(_seat_result(row["league"], seat))
    return WaiverReport(WaiverBacktestConfig(), (), results)


def _seat_result(league: str, seat: Mapping[str, Any]) -> SeatResult:
    """A saved seat as the backtest's own. ``arms`` holds points a week, so they are
    multiplied back into the season's; the points of each week weren't saved."""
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
    }
    positions = {player: Position(value) for player, value in seat["positions"].items()}
    return SeatResult(league, seat["seat"], seasons, True, positions)


def _difference(report: WaiverReport, first: str, second: str) -> rg.Estimate:
    if not report.results:
        return rg.NOTHING
    return rg.estimate(*report.points_draws(first, second, seed=rg.SEED))


def _above_0(e: rg.Estimate) -> bool:
    return e.low > 0


def question_1(verdict: WaiverReport, page: WaiverReport) -> Question:
    result = _difference(verdict, "helper", "nothing")
    shown = _difference(page, "helper", "nothing")
    simple = _difference(verdict, "helper", "simple")
    dummy = _difference(verdict, "dummy", "nothing")
    notes = [f"mean only, helper minus the simple rule, points a week: {simple.text()}"]
    if simple.value < 0:
        notes.append(
            "  the helper's mean is behind: file an issue to compare them on made-up leagues"
        )
    passed = _above_0(result)
    return Question(
        1,
        "Do the helper's moves beat making none?",
        result,
        shown,
        passed,
        _above_0(shown),
        "the Waivers tab keeps ranking moves"
        if passed
        else "the Waivers tab stops ranking moves and lists free agents by expected points",
        "points a week, helper with the second look minus no moves",
        result.chance_above(0.0),
        dummy,
        _above_0(dummy),
        tuple(notes),
    )


def question_5(verdict: WaiverReport, page: WaiverReport) -> Question:
    result = _difference(verdict, "helper", "nolook")
    shown = _difference(page, "helper", "nolook")
    passed = _above_0(result)
    return Question(
        5,
        "Is a second look before Sunday worth it?",
        result,
        shown,
        passed,
        _above_0(shown),
        "the page asks you to look again after Friday's injury reports"
        if passed
        else "the page doesn't ask for a second look; nothing else changes",
        "points a week, helper with the second look minus without",
        result.chance_above(0.0),
        notes=(NO_DUMMY,),
    )


# -------------------------------------------------------------------- ideas


def _ideas(
    rows: Iterable[Mapping[str, Any]], weights: str, key: str
) -> tuple[list[str], list[tuple[str, str]], list[float]]:
    leagues, players, mine = [], [], []
    for row in rows:
        for decision in row.get(weights, ()):
            if (trade := decision.get(key)) is not None:
                leagues.append(row["league"])
                players.append((trade["give"], trade["get"]))
                mine.append(trade["mine"])
    return leagues, players, mine


def _gain(
    rows: Sequence[Mapping[str, Any]], weights: str, key: str, *, weigh: str = rg.MEAN
) -> rg.Estimate:
    """The mean gain of one kind of trade. An idea is about one a league and its pair of
    players nearly always its own, so a row is weighed by the mean of its two players'
    draws (issue #1867); ``weigh=rg.PRODUCT`` is the range printed before, kept beside it."""
    leagues, players, mine = _ideas(rows, weights, key)
    return rg.resampled(leagues, players, rg.mean(np.array(mine)), weigh=weigh)


def _over_random(rows: Sequence[Mapping[str, Any]]) -> rg.Estimate:
    ideas, others = _ideas(rows, VERDICT, "idea"), _ideas(rows, VERDICT, "random")
    if not ideas[0] or not others[0]:
        return rg.NOTHING
    values = np.array(ideas[2] + others[2])
    ours = np.arange(len(values)) < len(ideas[2])

    def statistic(w: rg.Floats) -> float:
        a, b = w * ours, w * ~ours
        if not a.sum() or not b.sum():
            return math.nan
        return float(a @ values / a.sum() - b @ values / b.sum())

    return rg.resampled(ideas[0] + others[0], ideas[1] + others[1], statistic, weigh=rg.MEAN)


def question_2(rows: Sequence[Mapping[str, Any]]) -> Question:
    result = _gain(rows, VERDICT, "idea")
    shown = _gain(rows, PAGE, "idea")
    dummy = _gain(rows, VERDICT, "dummy")
    over = _over_random(rows)
    looked = sum(len(r.get(VERDICT, ())) for r in rows)
    offered = len(_ideas(rows, VERDICT, "idea")[0])
    notes = [
        f"team-weeks {looked}, with a suggestion {offered}",
        "the range as printed before 26 December 2026 (a row weighed by the product of its "
        "two players' draws, about twice too wide), deciding nothing: "
        f"{_gain(rows, VERDICT, 'idea', weigh=rg.PRODUCT).text()}",
        "the dummy's range that old way, deciding nothing: "
        f"{_gain(rows, VERDICT, 'dummy', weigh=rg.PRODUCT).text()}",
        f"mean only, your gain over a random trade that looks as real: {over.text()}",
    ]
    if over.value < 0:
        notes.append("  the mean is behind: file an issue to find out what the choosing adds")
    passed = _above_0(result)
    return Question(
        2,
        "Do the suggested trades help you?",
        result,
        shown,
        passed,
        _above_0(shown),
        "the list stays" if passed else '"Trades worth offering" comes off the page',
        "the first idea's real gain for you, points a week",
        result.chance_above(0.0),
        dummy,
        _above_0(dummy),
        tuple(notes),
    )


# ------------------------------------------------------------------- trades


@dataclass(frozen=True)
class Trades:
    leagues: list[str]
    players: list[tuple[str, str]]
    weeks: rg.Floats
    size: rg.Floats
    """Players who changed teams."""
    lineup: rg.Floats
    total: rg.Floats
    """The players' points added up."""
    blend: rg.Floats
    real: rg.Floats
    card: rg.Floats
    """The old report card's real gap (hindsight lineups); reported only."""

    def only(self, keep: np.ndarray[Any, np.dtype[np.bool_]]) -> Trades:
        index = np.flatnonzero(keep)
        return Trades(
            [self.leagues[i] for i in index],
            [self.players[i] for i in index],
            *(
                x[index]
                for x in (
                    self.weeks,
                    self.size,
                    self.lineup,
                    self.total,
                    self.blend,
                    self.real,
                    self.card,
                )
            ),
        )


def trades_of(rows: Iterable[Mapping[str, Any]], weights: str, *, every: bool = False) -> Trades:
    """Redraft trades without draft picks; ``every``: all of them."""
    leagues: list[str] = []
    players: list[tuple[str, str]] = []
    numbers: list[list[float]] = []
    for row in rows:
        if row.get("odd") or (not every and row.get("kind") != "redraft"):
            continue
        for t in row.get(weights, ()):
            if every or not t["picks"]:
                leagues.append(row["league"])
                players.append((t["a"], t["b"]))
                numbers.append(
                    [t[k] for k in ("weeks", "players", "lineup", "sum", "blend", "real")]
                    + [t.get("card", t["real"])]
                )
    columns = np.array(numbers, dtype=float).reshape(-1, 7).T
    return Trades(leagues, players, *columns)


def _clear(trades: Trades) -> Trades:
    return trades.only(np.abs(trades.real) >= CLEAR_WINNER)


def _shuffled(values: rg.Floats) -> rg.Floats:
    return np.random.default_rng(rg.SEED).permutation(values)


def _slope(trades: Trades, *, shuffled: bool = False) -> rg.Estimate:
    forecast, real = trades.lineup / trades.weeks, trades.real / trades.weeks
    if shuffled:
        forecast = _shuffled(forecast)
    return rg.resampled(trades.leagues, trades.players, rg.slope(forecast, real))


def _strength_inputs(trades: Trades) -> tuple[Trades, rg.Floats, rg.Floats]:
    clear = _clear(trades)
    spread = np.maximum(clear.weeks, CONFIDENCE_MIN_WEEKS) * np.sqrt(np.maximum(clear.size, 1))
    z = CONFIDENCE_SLOPE * np.abs(clear.lineup) / spread
    right = (clear.lineup * clear.real > 0).astype(float)
    return clear, z, right


def _strength(trades: Trades, *, shuffled: bool = False) -> rg.Estimate:
    """The multiplier; ``shuffled``: of gap sizes shuffled between trades, the mean of
    :data:`SHUFFLES` shuffles in every draw."""
    clear, z, right = _strength_inputs(trades)
    if not shuffled:
        return rg.resampled(clear.leagues, clear.players, rg.strength(z, right))
    fits = [rg.strength(x, right) for x in _shuffles(z)]
    return rg.resampled(
        clear.leagues, clear.players, lambda w: float(np.nanmean([fit(w) for fit in fits]))
    )


def _over_shuffled(trades: Trades, *, dummy: bool = False) -> rg.Estimate:
    """The multiplier less that of shuffled gap sizes, on the same draws. ``dummy``: the
    multiplier of one more shuffle in place of the real one, which has to fail."""
    clear, z, right = _strength_inputs(trades)
    if dummy:
        z = np.random.default_rng(rg.SEED + 1).permutation(z)
    real = rg.strength(z, right)
    fits = [rg.strength(x, right) for x in _shuffles(z)]
    return rg.resampled(
        clear.leagues,
        clear.players,
        lambda w: real(w) - float(np.nanmean([fit(w) for fit in fits])),
    )


def _shuffles(values: rg.Floats) -> list[rg.Floats]:
    rng = np.random.default_rng(rg.SEED)
    return [rng.permutation(values) for _ in range(SHUFFLES)]


def _scale_passes(e: rg.Estimate) -> bool:
    """Below 1, above 0 (a slope of nothing must not pass) and holding the code's scale."""
    return e.high < 1 and e.low > 0 and e.low <= SHOWN_SCALE <= e.high


def _honest(e: rg.Estimate, over_shuffled: rg.Estimate) -> bool:
    """The multiplier's range holds 1, and it beats shuffled gap sizes (the same draws,
    the mean of :data:`SHUFFLES` shuffles): the range of the difference is above 0."""
    return e.low <= 1 <= e.high and over_shuffled.low > 0


def _scale_verdict(e: rg.Estimate) -> str:
    """What question 3 calls for. A range under ``payoff`` is wide, so one holding both 1
    and the scale says nothing against it, and one reaching 0 says nothing at all."""
    if _scale_passes(e):
        return f"shown points are scaled by {SHOWN_SCALE}"
    if math.isnan(e.value):
        return "nothing changes"
    holds_scale = e.low <= SHOWN_SCALE <= e.high
    if e.high >= 1 and not holds_scale and e.low > 0:
        return "the scale is taken out"
    if e.high < 1 and e.low > 0 and not holds_scale:
        return "the scale becomes the average of the two seasons' slopes"
    return "not shown in 2026, and the scale stays as it is"


def question_3(rows: Sequence[Mapping[str, Any]]) -> Question:
    trades, page = trades_of(rows, VERDICT), trades_of(rows, PAGE)
    result, shown = _slope(trades), _slope(page)
    dummy = _slope(trades, shuffled=True)
    passed = _scale_passes(result)
    then = _scale_verdict(result)
    below = 1 - result.value
    chance = rg.Estimate(below, below, below, result.spread).chance_above(0.0) * TWO_CONDITIONS
    return Question(
        3,
        "Are shown trade points too big?",
        result,
        shown,
        passed,
        _scale_passes(shown),
        then,
        f"share of the forecast lineup gap that came true ({len(trades.leagues)} trades)",
        chance,
        dummy,
        _scale_passes(dummy),
    )


def question_4(rows: Sequence[Mapping[str, Any]]) -> Question:
    trades, page = trades_of(rows, VERDICT), trades_of(rows, PAGE)
    result, shown = _strength(trades), _strength(page)
    dummy = _strength(trades, shuffled=True)
    over, page_over = _over_shuffled(trades), _over_shuffled(page)
    dummy_over = _over_shuffled(trades, dummy=True)
    clear = _clear(trades)
    right = (clear.lineup * clear.real > 0).astype(float)
    favoured = rg.resampled(clear.leagues, clear.players, rg.mean(right))
    passed = _honest(result, over)
    return Question(
        4,
        "Is the trade confidence honest?",
        result,
        shown,
        passed,
        _honest(shown, page_over),
        "the confidence shown stays"
        if passed
        else "the page shows the average winner rate of both seasons instead of a rate per trade",
        f"best multiplier of the confidence formula's strength ({len(clear.leagues)} clear trades)",
        over.chance_above(0.0) * TWO_CONDITIONS,
        dummy,
        _honest(dummy, dummy_over),
        (
            f"multiplier less shuffled gap sizes: {over.text()}",
            f"the favoured side won {favoured.value:.1%} [{favoured.low:.1%}, {favoured.high:.1%}]",
        ),
    )


# ------------------------------------------------------------ reported only


def reported(
    waivers: WaiverReport,
    waiver_rows: Sequence[Mapping[str, Any]],
    trade_rows: Sequence[Mapping[str, Any]],
) -> list[str]:
    floor = floor_arm()[0]
    code = Helper().min_gain
    low, high = sorted((floor, code))
    first, second = ("floor", "helper") if floor < code else ("helper", "floor")
    found = [
        "Reported only (one season can't show these; points a week, active managers)",
        f"helper minus the real managers: {_difference(waivers, 'helper', 'real').text()}",
        f"claim floor {low:g} minus {high:g} (#506): {_difference(waivers, first, second).text()}",
        f"kicker and defense fix (#605): {_difference(waivers, 'helper', 'nofix').text()}",
        f"defense stream: {_difference(waivers, 'stream', 'helper').text()}",
        f"whom to drop (PR 546): {_difference(waivers, 'helper', 'olddrop').text()}",
    ]
    clear = _clear(trades_of(trade_rows, VERDICT))
    value = (clear.lineup * clear.real > 0).astype(float)
    total = (clear.total * clear.real > 0).astype(float)
    gap = rg.resampled(clear.leagues, clear.players, rg.mean((value - total) * 100))
    found.append(f"trade value minus adding up points, winner rate points: {gap.text(1)}")
    hindsight = trades_of(trade_rows, VERDICT)
    hindsight = hindsight.only(np.abs(hindsight.card) >= CLEAR_WINNER)
    old = (hindsight.lineup * hindsight.card > 0).astype(float)
    judged = rg.resampled(hindsight.leagues, hindsight.players, rg.mean(old * 100))
    found.append(
        f"trade value's winner rate judged by the old report card's hindsight lineups "
        f"(percent, {len(hindsight.leagues)} trades; lower than by `real`): {judged.text(1)}"
    )
    everything = _clear(trades_of(trade_rows, VERDICT, every=True))
    rate = (everything.lineup * everything.real > 0).astype(float)
    wide = rg.resampled(everything.leagues, everything.players, rg.mean(rate * 100))
    found.append(
        f"winner named over all trades, any league kind, with or without picks (percent, "
        f"{len(everything.leagues)} trades): {wide.text(1)}"
    )
    skipped = sum(1 for r in waiver_rows if "skipped" in r)
    best = waiver_report(waiver_rows, VERDICT, "competitive")
    found += [
        "competitive managers, the headline group of whole_attention.py (no dead starts, a move "
        f"in 9 of the first 11 weeks, no early kicker or defense; {len(best.results)} seats):",
        f"  helper minus their own moves: {_against(best, 'real')}",
        f"  helper minus no moves: {_against(best, 'nothing')}",
        f"  weeks 12 on only, which nobody was picked by (mean): their own moves "
        f"{_late(waiver_rows, 'real')}, no moves {_late(waiver_rows, 'nothing')}",
        "  their weeks 1 to 11 are scored and picked them, which leans against the helper; "
        'this can\'t take "not proven" off',
    ]
    found.append(f"waiver leagues used {len(waiver_rows) - skipped}, skipped {skipped}")
    return found


def _against(best: WaiverReport, other: str) -> str:
    e = _difference(best, "helper", other)
    return f"{e.text()}, smallest effect {e.smallest_effect:.2f}"


def _late(rows: Sequence[Mapping[str, Any]], other: str) -> str:
    """Helper minus ``other`` for the competitive seats, weeks 12 on: points a week."""
    found = [
        seat["late"]["helper"] - seat["late"][other]
        for row in rows
        for seat in row.get(VERDICT, ())
        if seat["competitive"] and seat["late"] and not _odd(row)
    ]
    return f"{sum(found) / len(found):+.2f}" if found else "none"


# --------------------------------------------------------------------- text


def _lines(q: Question, *, chance: bool) -> list[str]:
    found = [
        f"{q.number}. {q.title}",
        f"   {q.measure}",
        f"   result (weights fitted on 2025): {q.result.text()}",
        f"   smallest effect seen four times in five: {q.result.smallest_effect:.2f}"
        + (f"; chance to pass on a season like this: {q.chance:.0%}" if chance else ""),
        VOID
        if q.dummy_passes
        else f"   VERDICT: {'PASS' if q.passed else 'NOT SHOWN'}. So {q.then}.",
        f"   page's own weights: {q.page.text()} ({'passes' if q.page_passes else 'misses'})",
    ]
    if q.passed and not q.page_passes:
        found.append(
            "   passes on the 2025-only weights and not on the page's: counted as passed, "
            "and the page changes to the 2025-only weights"
        )
    if q.dummy is not None:
        found.append(
            f"   dummy: {q.dummy.text()}: "
            + (
                "PASSES, so this question's test is broken"
                if q.dummy_passes
                else "fails, as it must"
            )
        )
    found += [f"   {note}" for note in q.notes]
    return found


def text(
    waiver: Sequence[Mapping[str, Any]],
    ideas: Sequence[Mapping[str, Any]],
    trades: Sequence[Mapping[str, Any]],
    *,
    header: list[str],
    sealed: bool,
) -> str:
    verdict, page = waiver_report(waiver, VERDICT), waiver_report(waiver, PAGE)
    questions = [
        question_1(verdict, page),
        question_2(ideas),
        question_3(trades),
        question_4(trades),
        question_5(verdict, page),
    ]
    lines = list(header)
    for q in questions:
        lines += ["", *_lines(q, chance=not sealed)]
    lines += ["", *reported(verdict, waiver, trades)]
    return "\n".join(lines) + "\n"
