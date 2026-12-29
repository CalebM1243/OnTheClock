"""The dates that matter in a league's season (issue #2983). Pure: the callers read the
league and the NFL schedule.

A date a platform doesn't give is left out, and one it gives only as a week says the week,
with the last kickoff of that week where the schedule is known."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ontheclock.adapters.espn.mapping import map_season
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.league_facts import (
    ESPN_KNOCKOUT,
    GUILLOTINE_TYPE,
    claim_day,
)
from ontheclock.playoffodds.convert import sleeper_round_weeks
from ontheclock.trades.deadline import closes_at
from ontheclock.trades.espn import deadline_at
from ontheclock.trades.sleeper import TRADES_OFF, deadline_week
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.matchup import ScheduledGame

LAST_WEEK = 18
MAX_PLAYOFF_TEAMS = 32
_MIN_MS, _MAX_MS = 1_500_000_000_000, 4_100_000_000_000


@dataclass(frozen=True)
class SeasonDate:
    key: str
    """Steady across reads: ``draft``, ``pickups``, ``deadline``, ``regular_end``,
    ``playoffs-1``, ``final``."""
    label: str
    at: datetime | None = None
    """The exact moment, where the platform gives one."""
    first_week: int | None = None
    last_week: int | None = None
    week_ends: datetime | None = None
    """The last kickoff of ``last_week``."""
    note: str | None = None
    """What is said where there is no date."""


def week_ends(games: Iterable[ScheduledGame]) -> dict[int, datetime]:
    """Each regular week's last kickoff."""
    found: dict[int, datetime] = {}
    for game in games:
        if game.week <= LAST_WEEK and (game.week not in found or game.kickoff > found[game.week]):
            found[game.week] = game.kickoff
    return found


def _week(
    key: str, label: str, first: int | None, last: int, ends: Mapping[int, datetime]
) -> SeasonDate:
    return SeasonDate(key, label, first_week=first, last_week=last, week_ends=ends.get(last))


def _playoffs(start: int, lengths: Sequence[int], ends: Mapping[int, datetime]) -> list[SeasonDate]:
    """One line a round, the last the championship; nothing past the NFL's last week."""
    found: list[SeasonDate] = []
    first = start
    for number, length in enumerate(lengths, start=1):
        last = first + length - 1
        if last > LAST_WEEK:
            break
        final = number == len(lengths)
        key = "final" if final else f"playoffs-{number}"
        label = "Championship" if final else f"Playoffs, round {number}"
        found.append(_week(key, label, first, last, ends))
        first = last + 1
    return found


def _rounds(teams: int) -> int:
    return math.ceil(math.log2(teams))


def _draft(ms: object) -> list[SeasonDate]:
    if not isinstance(ms, int) or not _MIN_MS <= ms <= _MAX_MS:
        return []
    return [SeasonDate("draft", "Draft", at=datetime.fromtimestamp(ms / 1000, UTC))]


def _no_playoffs() -> SeasonDate:
    return SeasonDate("playoffs-1", "No playoffs")


# -------------------------------------------------------------------------- Sleeper


def _sleeper_deadline(
    settings: Mapping[str, float], raw: Mapping[str, Any], ends: Mapping[int, datetime]
) -> list[SeasonDate]:
    week = deadline_week(settings)
    if week == TRADES_OFF:
        return [SeasonDate("deadline", "Trades are switched off")]
    if (closes := closes_at(raw)) is not None:
        return [SeasonDate("deadline", "Trade deadline", at=closes)]
    if week is not None:
        return [_week("deadline", "Trade deadline", None, week, ends)]
    return [SeasonDate("deadline", "No trade deadline")] if "trade_deadline" in settings else []


def _sleeper_end(settings: Mapping[str, float], ends: Mapping[int, datetime]) -> list[SeasonDate]:
    if settings.get("type") == GUILLOTINE_TYPE:
        return [_no_playoffs()]
    start = settings.get("playoff_week_start")
    teams = settings.get("playoff_teams")
    if start == 0 or teams == 0:
        return [_no_playoffs()]
    if start is None or start != int(start) or not 2 <= start <= LAST_WEEK:
        return []
    first = int(start)
    found = [_week("regular_end", "Regular season ends", None, first - 1, ends)]
    if teams is None or teams != int(teams) or not 2 <= teams <= MAX_PLAYOFF_TEAMS:
        return found
    rounds = _rounds(int(teams))
    lengths = sleeper_round_weeks(int(settings.get("playoff_round_type", 0)), rounds)
    return found + _playoffs(first, lengths or (1,) * rounds, ends)


def sleeper_dates(
    league: Mapping[str, Any], draft_ms: object, ends: Mapping[int, datetime]
) -> list[SeasonDate]:
    """``league``: as ``/league/{id}`` sends it; ``draft_ms``: its draft's start time."""
    raw = league.get("settings")
    settings = finite_numbers(raw)
    found = _draft(draft_ms)
    if (day := claim_day(settings)) is not None:
        found.append(SeasonDate("pickups", "Pickups are decided", note=day))
    found += _sleeper_deadline(settings, raw if isinstance(raw, Mapping) else {}, ends)
    return found + _sleeper_end(settings, ends)


# ----------------------------------------------------------------------------- ESPN


def _espn_pickups(snapshot: EspnWaiverSnapshot, now: datetime) -> list[SeasonDate]:
    after = now.timestamp() * 1000
    runs = [
        p.waiver_process_date
        for p in snapshot.players
        if p.waiver_process_date is not None and after < p.waiver_process_date <= _MAX_MS
    ]
    if not runs:
        return []
    at = datetime.fromtimestamp(min(runs) / 1000, UTC)
    return [SeasonDate("pickups", "Next pickups are decided", at=at)]


def _espn_deadline(snapshot: EspnWaiverSnapshot) -> list[SeasonDate]:
    if (at := deadline_at(snapshot)) is not None:
        return [SeasonDate("deadline", "Trade deadline", at=at)]
    return [SeasonDate("deadline", "No trade deadline")] if snapshot.trade_deadline == 0 else []


def _espn_lengths(
    snapshot: EspnWaiverSnapshot, page: EspnLeague | None, regular: int, teams: int
) -> tuple[int, ...] | None:
    """The weeks of each playoff round, as the playoff odds take them from the league
    page; else from the last scoring period, where it splits evenly. ``None``: not
    known."""
    rounds = _rounds(teams)
    season = None if page is None else map_season(page)
    if season is not None and season.regular_weeks == regular and season.playoff_teams == teams:
        return season.round_weeks or (1,) * rounds
    final = snapshot.final_scoring_period
    total = None if final is None else final - regular
    return next(((n,) * rounds for n in (1, 2) if total == n * rounds), None)


def _espn_end(
    snapshot: EspnWaiverSnapshot, page: EspnLeague | None, ends: Mapping[int, datetime]
) -> list[SeasonDate]:
    if snapshot.league_type == ESPN_KNOCKOUT or snapshot.playoff_teams == 0:
        return [_no_playoffs()]
    regular = snapshot.regular_weeks
    # A regular matchup of more than a week: the count of matchups is no week number.
    if regular is None or (
        page is not None and (page.settings.schedule_settings.matchup_period_length or 1) != 1
    ):
        return []
    found = [_week("regular_end", "Regular season ends", None, regular, ends)]
    teams = snapshot.playoff_teams
    if teams is None or not 2 <= teams <= MAX_PLAYOFF_TEAMS:
        return found
    if (lengths := _espn_lengths(snapshot, page, regular, teams)) is not None:
        return found + _playoffs(regular + 1, lengths, ends)
    final = snapshot.final_scoring_period
    if final is not None and regular < final <= LAST_WEEK:
        found.append(_week("final", "Championship", None, final, ends))
    return found


def espn_dates(
    snapshot: EspnWaiverSnapshot,
    page: EspnLeague | None,
    draft_ms: int | None,
    ends: Mapping[int, datetime],
    now: datetime,
) -> list[SeasonDate]:
    """``page``: the league page's copy of the same season, when the extension sent one."""
    found = _draft(draft_ms) + _espn_pickups(snapshot, now) + _espn_deadline(snapshot)
    return found + _espn_end(snapshot, page, ends)
