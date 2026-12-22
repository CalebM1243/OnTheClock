"""Step 5 of the plan: can the open leagues be read? Counts and data checks only: no
strategy is replayed and no trade is looked at beyond that it happened."""

from __future__ import annotations

from collections import Counter

from ontheclock.backtest.in_season.inputs import Paths, Season, leagues
from ontheclock.inseason.seasons import LeagueSeason, TransactionStatus, TransactionType
from ontheclock.sealed import TUNE_SHARE
from ontheclock.waivers.checks import LegCheck, ScoringCheck, leg_offset_check, scoring_check
from ontheclock.waivers.cli import _StatsCache
from ontheclock.waivers.replay import ReplayError, ReplayLeague, is_active_manager

SCORING_NEEDED = 0.97
TRADE_LEAGUES_NEEDED = 1900
"""Sealed redraft leagues with a trade the plan asks for."""


def _has_trade(season: LeagueSeason) -> bool:
    return any(
        t.type is TransactionType.TRADE and t.status is TransactionStatus.COMPLETE
        for week in season.weeks
        for t in week.transactions
    )


def data_checks(paths: Paths, season: Season) -> str:
    stats_for = _StatsCache(season.weekly, season.preseason)
    kinds: Counter[str] = Counter()
    sizes: Counter[int] = Counter()
    unusable: Counter[str] = Counter()
    played: Counter[int] = Counter()
    scoring = ScoringCheck(0, 0)
    claims = same = later = 0
    managers = active = trading = total = 0
    for league in leagues(paths, season.year, sealed=False):
        total += 1
        kinds[str(league.kind)] += 1
        sizes[league.teams] += 1
        played[len(league.weeks)] += 1
        trading += league.kind == "redraft" and _has_trade(league)
        legs = leg_offset_check([league])
        claims, same, later = claims + legs.claims, same + legs.same_week, later + legs.next_week
        try:
            stats = stats_for(league)
            scoring += scoring_check(league, stats)
            if league.best_ball:
                unusable["best ball"] += 1
                continue
            replayed = ReplayLeague.build(league, stats)
        except (ReplayError, ValueError) as exc:
            unusable[str(exc).split("'", 1)[0].strip()[:60]] += 1
            continue
        for team in league.rosters:
            if team.owner_hash and team.roster_id in replayed.initial:
                managers += 1
                active += is_active_manager(replayed, team.roster_id)
    if not total:
        raise SystemExit(f"no open {season.year} leagues in {paths.seasons}")
    expected = round(trading * (1 - TUNE_SHARE) / TUNE_SHARE)
    share = scoring.matched / scoring.compared if scoring.compared else 0.0

    def counts(found: Counter[str] | Counter[int]) -> str:
        return ", ".join(f"{k}: {v}" for k, v in sorted(found.items())) or "none"

    return (
        "\n".join(
            [
                f"Data checks on the open part of {season.year} (no points, comparisons or trade "
                "results)",
                f"open leagues: {total}; by kind: {counts(kinds)}",
                f"by teams: {counts(sizes)}",
                f"not usable: {sum(unusable.values())} ({counts(unusable)})",
                f"weeks present (weeks: leagues): {counts(played)}",
                f"active managers: {active} of {managers} seats",
                LegCheck(claims, same, later).summary(),
                scoring.summary(),
                f"scoring check (at least {SCORING_NEEDED:.0%}): "
                + ("PASS" if share >= SCORING_NEEDED else "FAIL"),
                f"redraft leagues with a trade: {trading} open, about {expected} sealed (at least "
                f"{TRADE_LEAGUES_NEEDED}): "
                + ("PASS" if expected >= TRADE_LEAGUES_NEEDED else "FAIL, crawl on"),
            ]
        )
        + "\n"
    )
