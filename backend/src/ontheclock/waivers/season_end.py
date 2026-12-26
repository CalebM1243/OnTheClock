"""The last week of a league's fantasy season, playoffs included: no week after it is
worth anything to a roster. One rule for the waiver helper and the trade analyzer."""

from __future__ import annotations

from collections.abc import Mapping

LAST_NFL_WEEK = 18
DEFAULT_REGULAR_WEEKS = 14
DEFAULT_PLAYOFF_TEAMS = 6
"""Where a league doesn't say: the regular season to week 14, then six teams over three
one-week rounds (the common format)."""


def playoff_weeks(playoff_teams: int, round_type: int = 0) -> int:
    """Weeks the playoffs take. ``round_type`` is Sleeper's ``playoff_round_type``: 0
    one week a round, 1 a two-week final, 2 two weeks every round (as the community
    documents it); anything else counts as 0."""
    if playoff_teams < 2:
        return 0
    rounds = (playoff_teams - 1).bit_length()  # log2, rounded up
    if round_type == 2:
        return 2 * rounds
    return rounds + 1 if round_type == 1 else rounds


def final_week(regular_weeks: int, weeks_of_playoffs: int) -> int:
    """The final's last week, never past the NFL season."""
    return min(LAST_NFL_WEEK, regular_weeks + weeks_of_playoffs)


def sleeper_season(settings: Mapping[str, float], teams: int) -> tuple[int, int, int]:
    """``(regular-season weeks, playoff teams, playoff weeks)`` from a Sleeper league's
    (finite) settings and its number of rosters."""
    playoff_teams = max(2, int(settings.get("playoff_teams", DEFAULT_PLAYOFF_TEAMS)))
    start = int(settings.get("playoff_week_start", DEFAULT_REGULAR_WEEKS + 1))
    regular = start - 1 if 2 <= start <= LAST_NFL_WEEK else DEFAULT_REGULAR_WEEKS
    weeks = playoff_weeks(
        min(playoff_teams, teams) or 2, int(settings.get("playoff_round_type", 0))
    )
    return regular, playoff_teams, weeks


def season_over_text(final: int) -> str:
    return f"This league's season ended after week {final}. The pages under More still work."


def sleeper_over(settings: Mapping[str, float], week: int, teams: int) -> str | None:
    """The plain message for a Sleeper league (not a guillotine one) whose last week is
    behind ``week`` (issue #813), else ``None``. A league that doesn't say where its
    playoffs start or how big they are, or one without playoffs (start 0), is never judged over."""
    if "playoff_teams" not in settings and "playoff_week_start" not in settings:
        return None
    if settings.get("playoff_week_start") == 0:  # Sleeper's "no playoffs": it plays on
        return None
    regular, _, playoffs = sleeper_season(settings, teams)
    final = final_week(regular, playoffs)
    return season_over_text(final) if week > final else None


def two_week_matchup(settings: Mapping[str, float], week: int, teams: int) -> bool:
    """Whether ``week`` is in a Sleeper playoff matchup that lasts two weeks (issue #1225).
    ``playoff_round_type`` 2: every round, from ``playoff_week_start``; 1: the last round
    only. A league without playoffs (start 0) or without the settings has none."""
    start = int(settings.get("playoff_week_start", 0))
    round_type = int(settings.get("playoff_round_type", 0))
    if start < 1 or round_type not in (1, 2) or "playoff_teams" not in settings:
        return False
    rounds = (max(2, min(int(settings["playoff_teams"]), teams)) - 1).bit_length()
    first = start if round_type == 2 else start + rounds - 1
    last = start + 2 * rounds - 1 if round_type == 2 else first + 1
    return first <= week <= last


def sleeper_long_matchups(settings: Mapping[str, float], teams: int) -> dict[int, tuple[int, int]]:
    """Each week of a Sleeper matchup that lasts two weeks, with both of its weeks."""
    weeks = [w for w in range(1, LAST_NFL_WEEK + 1) if two_week_matchup(settings, w, teams)]
    return {week: pair for pair in zip(weeks[::2], weeks[1::2], strict=False) for week in pair}
