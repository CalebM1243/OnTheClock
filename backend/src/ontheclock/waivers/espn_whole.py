"""Whether an ESPN league the extension sent is whole (docs/WAIVERS.md).

The extension copies what ESPN answers and leaves out what isn't there, so an answer with a
field missing or renamed looks like a league whose players are projected 0 points, whose
lineups are empty or whose games are never found: wrong advice, a false alert, or none.
Such a read is refused and the last whole one stays, with its age. Only what a real league
always has is asked for (one real league, December 2026: 179 of 187 rostered players with a
projection, 260 of 287 with a status, 11 to 17 players a team). Pure: no I/O.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from statistics import median

from ontheclock.adapters.sleeper.whole import season_on
from ontheclock.waivers.elimination import is_guillotine
from ontheclock.waivers.espn import EspnSnapshotPlayer, EspnWaiverSnapshot, _starts, season_ended

MIN_TEAMS = 4
"""Smaller leagues than ESPN offers are not judged (tests/conftest.py: made-up ones have a
player or two a team)."""

SINCE_SECONDS = 24 * 3600.0
"""How old the last whole read may be to say that a team had players: a team that really was
emptied is taken after this long."""


class NotWholeLeagueError(ValueError):
    """The read lacks something every real league has; the text names it (no ids)."""


def check(sent: EspnWaiverSnapshot, today: date) -> None:
    """Raise :class:`NotWholeLeagueError` for a read that can't be whole."""
    _opponent(sent)
    if sent.drafted is False or len(sent.teams) < MIN_TEAMS or not (rostered := _rosters(sent)):
        return
    if _share(rostered, lambda p: bool(p.pro_team_id) or p.id < 0) < 0.5:
        raise NotWholeLeagueError("the players have no NFL team")
    if _share(rostered, lambda p: p.full_name not in ("", str(p.id))) < 0.5:
        raise NotWholeLeagueError("the players have no names")
    if season_on(today) != sent.season or season_ended(sent):
        return  # before September the first week's numbers and lineups may not be there
    # In week 1 a league may have drafted elsewhere, with nobody's lineup set yet.
    if sent.period > 1 and all(team.starters == [] for team in sent.teams if team.players):
        raise NotWholeLeagueError("no team has a starter")
    if _share(rostered, lambda p: bool(p.projected)) < 0.25:
        raise NotWholeLeagueError("the players have no projections this week")
    if sent.period <= 16 and _share(rostered, lambda p: bool(p.season_projected)) < 0.25:
        raise NotWholeLeagueError("the players have no season projections")


def emptied(sent: EspnWaiverSnapshot) -> frozenset[int]:
    """The teams without a player in a drafted league that nobody is knocked out of."""
    if sent.drafted is False or is_guillotine(sent) or len(sent.teams) < MIN_TEAMS:
        return frozenset()
    return frozenset(team.id for team in sent.teams if not team.players)


def check_since(sent: EspnWaiverSnapshot, before: EspnWaiverSnapshot) -> None:
    """Raise :class:`NotWholeLeagueError` when a team without players had some in ``before``,
    a read of the last day (the caller asks only then): teams don't empty in mid-season."""
    had = {team.id for team in before.teams if team.players}
    if before.season == sent.season and emptied(sent) & had:
        raise NotWholeLeagueError("a team that had players has none")


def _opponent(sent: EspnWaiverSnapshot) -> None:
    if sent.opponent_team_id not in {None, *(team.id for team in sent.teams)}:
        raise NotWholeLeagueError("the team the person plays isn't in the league")


def _rosters(sent: EspnWaiverSnapshot) -> list[EspnSnapshotPlayer]:
    """Everyone on a team; empty when nobody is and the extension is too old to say whether
    the league has drafted."""
    on_teams = {pid for team in sent.teams for pid in team.players}
    if not on_teams:
        if sent.drafted and sent.period > 1:
            raise NotWholeLeagueError("no team has a player")
        return []
    if not is_guillotine(sent):  # a team that is out there has nobody
        mine = next(team for team in sent.teams if team.id == sent.team_id)
        if not mine.players:
            raise NotWholeLeagueError("the person's own team has no players")
        seats = sum(n for slot, n in sent.lineup_slot_counts.items() if _starts(slot))
        if median(len(t.players) for t in sent.teams) < seats:
            raise NotWholeLeagueError("the teams have fewer players than starters")
    rostered = [player for player in sent.players if player.id in on_teams]
    if len(rostered) < len(on_teams) / 2:
        raise NotWholeLeagueError("most players on the teams are not described")
    return rostered


def _share(players: list[EspnSnapshotPlayer], has: Callable[[EspnSnapshotPlayer], bool]) -> float:
    return sum(map(has, players)) / len(players)


def injuries_known(snapshot: EspnWaiverSnapshot) -> bool:
    """Whether the read says who is hurt: ESPN gives nearly every player a status."""
    on_teams = {pid for team in snapshot.teams for pid in team.players}
    if len(snapshot.teams) < MIN_TEAMS or not on_teams:
        return True
    return any(p.injury_status for p in snapshot.players if p.id in on_teams)


def free_players_known(snapshot: EspnWaiverSnapshot) -> bool:
    """Whether the read has anyone to pick up (ESPN gives them in an answer of their own)."""
    on_teams = {pid for team in snapshot.teams for pid in team.players}
    if len(snapshot.teams) < MIN_TEAMS or not on_teams:
        return True
    return any(p.id not in on_teams for p in snapshot.players)
