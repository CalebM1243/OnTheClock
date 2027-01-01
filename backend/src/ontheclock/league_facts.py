"""What Sleeper and ESPN say about a league, as :class:`ontheclock.league_rules.Facts`.

A setting is read only where its meaning is known; the rest is left out."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from ontheclock.adapters.espn.mapping import DEFENSE_SLOT
from ontheclock.adapters.sleeper.projections import league_table
from ontheclock.backtest.scoring import league_scoring
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.league_rules import Facts, Row, counted
from ontheclock.trades.sleeper import TRADES_OFF, deadline_week
from ontheclock.waivers.espn import EspnWaiverSnapshot, roster_positions
from ontheclock.waivers.espn_form import league_scoring_of

EASTERN = ZoneInfo("America/New_York")
"""The NFL's clock, for a date the platform sends as a moment."""

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
"""Sleeper's ``waiver_day_of_week``, Monday first, as :mod:`~ontheclock.waivers.addable`
reads it."""

FAAB = 2
GUILLOTINE_TYPE = 3
ESPN_KNOCKOUT = 6
KNOCKOUT_ROW = Row("Playoffs", "None: the lowest score goes out each week.")

# ESPN's own bands for points allowed, which are cut elsewhere than Sleeper's
# (:data:`~ontheclock.adapters.espn.mapping.SCORING`).
ESPN_BANDS = (
    (89, "0"),
    (90, "1 to 6"),
    (91, "7 to 13"),
    (92, "14 to 17"),
    (122, "22 to 27"),
    (123, "28 to 34"),
    (124, "35 to 45"),
    (125, "46 or more"),
)


def _whole(settings: Mapping[str, float], key: str) -> int | None:
    value = settings.get(key)
    return None if value is None or value != int(value) else int(value)


def _date(moment: datetime) -> str:
    local = moment.astimezone(EASTERN)
    return f"{local:%a, %b} {local.day}, {local.year}"


# -------------------------------------------------------------------------- Sleeper


def claim_day(settings: Mapping[str, float]) -> str | None:
    """When Sleeper says claims are decided."""
    if settings.get("daily_waivers"):
        return "Daily"
    day = _whole(settings, "waiver_day_of_week")
    if day is None or not 0 <= day < len(WEEKDAYS):
        return None
    return f"{WEEKDAYS[day]}s, early in the morning"


def _sleeper_pickups(settings: Mapping[str, float]) -> list[Row]:
    rows: list[Row] = []
    kind = _whole(settings, "waiver_type")
    if kind == FAAB:
        rows.append(Row("Claims go to", "The highest bid"))
        if (budget := _whole(settings, "waiver_budget")) is not None:
            rows.append(Row("Bidding money for the season", f"${budget}"))
        if least := _whole(settings, "waiver_bid_min"):
            rows.append(Row("Smallest bid", f"${least}"))
    elif kind in (0, 1):
        rows.append(Row("Claims go to", "Whoever is first in the waiver order"))
    if (runs := claim_day(settings)) is not None:
        rows.append(Row("Claims run", runs))
    return rows


def _sleeper_trades(settings: Mapping[str, float]) -> list[Row]:
    week = deadline_week(settings)
    if week == TRADES_OFF:
        return [Row("Trades", "Switched off")]
    rows: list[Row] = []
    if week is not None:
        rows.append(Row("Trade deadline", f"After week {week}'s last game"))
    elif "trade_deadline" in settings:
        rows.append(Row("Trade deadline", "None"))
    days = _whole(settings, "trade_review_days")
    if days is not None and days >= 0:
        rows.append(Row("Time to review a trade", counted(days, "day") if days else "None"))
    return rows


_ROUNDS = {0: "One week each", 1: "One week each, two for the final", 2: "Two weeks each"}


def _sleeper_season(settings: Mapping[str, float], median: bool) -> list[Row]:
    if _whole(settings, "type") == GUILLOTINE_TYPE:
        return [KNOCKOUT_ROW]
    rows: list[Row] = []
    start = _whole(settings, "playoff_week_start")
    teams = _whole(settings, "playoff_teams")
    if start == 0 or teams == 0:
        rows.append(Row("Playoffs", "None"))
    else:
        if start is not None and start > 1:
            first = _whole(settings, "start_week") or 1
            rows.append(Row("Regular season", f"Weeks {first} to {start - 1}"))
            rows.append(Row("Playoffs start", f"Week {start}"))
        if teams is not None and teams > 0:
            rows.append(Row("Playoff teams", str(teams)))
        kind = _whole(settings, "playoff_round_type")
        if kind is not None and (rounds := _ROUNDS.get(kind)) is not None:
            rows.append(Row("Playoff rounds", rounds))
        if (seed := _whole(settings, "playoff_seed_type")) in (0, 1):
            text = "Seeds are set again after each round" if seed else "The bracket stays as drawn"
            rows.append(Row("Matchups", text))
    if median:
        rows.append(Row("Middle score", "A second game each week against it"))
    return rows


def sleeper_facts(league: Mapping[str, Any]) -> Facts:
    """``league``: as ``/league/{id}`` sends it."""
    settings = finite_numbers(league.get("settings"))
    scoring = finite_numbers(league.get("scoring_settings"))
    positions = league.get("roster_positions")
    slots = [str(p) for p in positions] if isinstance(positions, list) else []
    reserve = _whole(settings, "reserve_slots") or 0
    if "IR" not in slots:
        slots += ["IR"] * max(0, min(reserve, 30))
    median = settings.get("league_average_match") == 1
    table = (
        league_table(
            league_scoring(scoring.get("rec", 0.0), scoring.get("bonus_rec_te", 0.0), table=scoring)
        )
        if scoring
        else {}
    )
    return Facts(
        slots=slots,
        taxi=_whole(settings, "taxi_slots"),
        scoring=table,
        pickups=_sleeper_pickups(settings),
        trades=_sleeper_trades(settings),
        season=_sleeper_season(settings, median),
        median=median,
        best_ball=settings.get("best_ball") == 1,
    )


# ----------------------------------------------------------------------------- ESPN


def _espn_allowed(snapshot: EspnWaiverSnapshot) -> list[tuple[str, float]]:
    paid = {
        item.stat_id: item.points_overrides.get(DEFENSE_SLOT, item.points)
        for item in snapshot.scoring_items or []
    }
    return [(band, paid[stat]) for stat, band in ESPN_BANDS if stat in paid]


def _espn_pickups(snapshot: EspnWaiverSnapshot, read_at: datetime) -> list[Row]:
    rows: list[Row] = []
    if snapshot.faab_budget is not None:
        rows.append(Row("Claims go to", "The highest bid"))
        rows.append(Row("Bidding money for the season", f"${snapshot.faab_budget}"))
    elif any(team.waiver_rank is not None for team in snapshot.teams):
        rows.append(Row("Claims go to", "Whoever is first in the waiver order"))
    after = read_at.timestamp() * 1000
    runs = [
        p.waiver_process_date
        for p in snapshot.players
        if p.waiver_process_date is not None and p.waiver_process_date > after
    ]
    if runs:
        rows.append(Row("Next claims run", _date(datetime.fromtimestamp(min(runs) / 1000, UTC))))
    return rows


def _espn_season(snapshot: EspnWaiverSnapshot) -> list[Row]:
    if snapshot.league_type == ESPN_KNOCKOUT:
        return [KNOCKOUT_ROW]
    rows: list[Row] = []
    regular = snapshot.regular_weeks
    if regular is not None:
        rows.append(Row("Regular season", counted(regular, "matchup")))
    if snapshot.playoff_teams is not None:
        teams = snapshot.playoff_teams
        rows.append(Row("Playoff teams" if teams else "Playoffs", str(teams) if teams else "None"))
    final = snapshot.final_scoring_period
    if regular is not None and final is not None and final > regular and snapshot.playoff_teams:
        rows.append(Row("Playoffs", f"Weeks {regular + 1} to {final}"))
    return rows


def espn_facts(snapshot: EspnWaiverSnapshot, read_at: datetime) -> Facts:
    scoring = league_scoring_of(snapshot)
    deadline = snapshot.trade_deadline
    trades = (
        [Row("Trade deadline", _date(datetime.fromtimestamp(deadline / 1000, UTC)))]
        if deadline
        else []
    )
    return Facts(
        slots=roster_positions(snapshot.lineup_slot_counts),
        scoring={} if scoring is None else league_table(scoring),
        points_allowed=_espn_allowed(snapshot),
        pickups=_espn_pickups(snapshot, read_at),
        trades=trades,
        season=_espn_season(snapshot),
    )
