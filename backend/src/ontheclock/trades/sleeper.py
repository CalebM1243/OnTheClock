"""A live Sleeper league as a :class:`~ontheclock.trades.league.TradeLeague`.

Reads what the waiver helper reads (the league, its rosters and the projections, kept
by :class:`~ontheclock.waivers.service.WaiverService`) plus the league's users for team
names. Read-only.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from ontheclock.adapters.errors import (
    AdapterError,
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.adapters.sleeper.team_names import owner_team_names
from ontheclock.adapters.sleeper.weeks import read_week
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.trades.deadline import closes_at
from ontheclock.trades.keeping import keeping
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.tendency import FIRST_WEEK, sleeper_events, tendencies
from ontheclock.waivers.elimination_sleeper import league_over
from ontheclock.waivers.keeping import keeps_players
from ontheclock.waivers.knowledge import Outlook
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import GameLines
from ontheclock.waivers.replay import NOT_ROSTER, ReplayError, lineup_seats
from ontheclock.waivers.season_end import LAST_NFL_WEEK, final_week, season_over_text
from ontheclock.waivers.service import (
    MAX_WEEK,
    SEASON_IS_OVER,
    LeagueNotReadyError,
    WaiverService,
    season_weeks,
    settled,
    value,
    week_to_advise,
)

MAX_TEAMS = 32
TENDENCY_SECONDS = 3.0
"""How long the page waits for the weeks that say who tends to trade; then it shows no
labels (they only add text)."""


@dataclass(frozen=True)
class Finished:
    """A league whose season is over, to look back at: its rosters as they ended."""

    over: str
    """The sentence every page says about it."""
    final_week: int
    league: Mapping[str, Any]
    teams: tuple[TradeTeam, ...]


class TradeService:
    """Reads a league for the analyzer, on top of the waiver service's projections."""

    def __init__(self, waivers: WaiverService, lines: GameLines | None = None) -> None:
        self._waivers = waivers
        self._lines = lines

    @property
    def waivers(self) -> WaiverService:
        """The service whose projections the trades are worked out from."""
        return self._waivers

    async def league(
        self, league_id: str, username: str | None, *, owner: bool = False
    ) -> TradeLeague:
        client = self._waivers.client

        async def who() -> str | None:
            return None if username is None else (await client.get_user(username)).user_id

        # Side by side; their errors are raised in the order the reads used to run.
        league_r, rosters_r, users_r, state_r, who_r = await settled(
            client.get_raw(f"/league/{league_id}"),
            client.get_raw(f"/league/{league_id}/rosters"),
            client.get_raw(f"/league/{league_id}/users"),
            client.get_raw_nfl_state(),
            who(),
        )
        league, rosters = obj(value(league_r)), value(rosters_r)
        users, state = value(users_r), obj(value(state_r))
        week = state.get("week")
        season = str(league.get("season") or "")
        week = await self._waivers.week_for(
            state, league, rosters, "trades are analyzed in the regular season", lines=self._lines
        )
        if over := league_over(league, rosters, week):
            raise LeagueNotReadyError(over)
        user_id = value(who_r)
        players, read_at, outlook, unseated, source = await self._waivers.league_players(
            league, season, week, rosters, lines=self._lines, owner=owner
        )
        read = sleeper_league(
            league=league, rosters=rosters, users=users, week=week, players=players,
            projections_at=read_at, user_id=user_id, outlook=outlook, unseated=unseated,
        )  # fmt: skip
        scoring = finite_numbers(league.get("scoring_settings"))
        superflex = sum(s in (RosterSlot.QB, RosterSlot.SUPER_FLEX) for s in read.seats) > 1
        rows = await self._waivers.season_rows(season, owner=owner)
        adp = adp_of(rows, ppr=scoring.get("rec", 0.0), superflex=superflex)
        tendency = await self._tendency(league_id, league, state, read)
        read = replace(read, adp=adp, weekly_source=source, tendency=tendency, season=int(season))
        keeps = keeps_players(finite_numbers(league.get("settings")))
        return keeping(read) if keeps else read

    async def finished(self, league_id: str, username: str | None) -> Finished | None:
        """``league_id`` once its season is over (issue #2497), else ``None``: also when
        that can't be told now. A renewed league has a new id, so this stays last
        season's. A league that never drafted has nothing to look back at."""
        client = self._waivers.client

        async def who() -> str | None:
            return None if username is None else (await client.get_user(username)).user_id

        try:
            league_r, rosters_r, users_r, state_r, who_r = await settled(
                client.get_raw(f"/league/{league_id}"),
                client.get_raw(f"/league/{league_id}/rosters"),
                client.get_raw(f"/league/{league_id}/users"),
                client.get_raw_nfl_state(),
                who(),
            )
            league, rosters = obj(value(league_r)), value(rosters_r)
            users, state = value(users_r), obj(value(state_r))
            user_id = value(who_r)
            if not isinstance(rosters, list) or not 2 <= len(rosters) <= MAX_TEAMS:
                return None
            names = owner_team_names(users)
            teams = tuple(_team(r, names, user_id) for r in rosters if isinstance(r, dict))
        except (AdapterError, ValueError):
            return None
        if league.get("status") in ("pre_draft", "drafting") or not any(t.players for t in teams):
            return None
        settings = finite_numbers(league.get("settings"))
        regular, _, playoffs = season_weeks(settings, len(teams))
        final = final_week(regular, playoffs)
        season, week = str(league.get("season") or ""), state.get("week")
        over = None
        if (
            league.get("status") == "complete"
            or week_to_advise(state, season, week, "", league=league)[1] == SEASON_IS_OVER
        ):
            over = season_over_text(final)
        elif (
            state.get("season_type") == "regular"
            and str(state.get("season")) == season
            and isinstance(week, int)
        ):
            over = league_over(league, rosters, week)
        return None if over is None else Finished(over, final, league, teams)

    async def _tendency(
        self,
        league_id: str,
        league: Mapping[str, Any],
        state: Mapping[str, Any],
        read: TradeLeague,
    ) -> Mapping[str, str]:
        """Who tends to trade, from the league's transactions of the weeks before this
        one (:mod:`ontheclock.trades.tendency`). Nothing when they can't be read: the
        page then shows no label, and everything else is as it was."""
        if read.week < FIRST_WEEK:
            return {}
        numbers = range(1, read.week)
        try:
            async with asyncio.timeout(TENDENCY_SECONDS):
                answers = await settled(
                    *(
                        read_week(
                            self._waivers.client, league_id, "transactions", number,
                            league=league, state=state,
                        )
                        for number in numbers
                    )
                )  # fmt: skip
            weeks = dict(zip(numbers, (value(a) for a in answers), strict=True))
        except (NotFoundError, UnexpectedPayloadError, PlatformUnavailableError, TimeoutError):
            return {}
        return tendencies([t.team_id for t in read.teams], sleeper_events(weeks), read.week)

    async def board(
        self,
        season: int,
        week: int,
        scoring: Mapping[str, float],
        players: Sequence[str],
        *,
        superflex: bool,
    ) -> tuple[Outlook, dict[str, float]]:
        """The form outlook and ADP for a league that isn't Sleeper's (ESPN trade
        ideas), read as for a Sleeper league of ``scoring`` (Sleeper's stat keys) that
        rosters ``players``."""
        state = obj(await self._waivers.client.get_raw_nfl_state())
        now = state.get("week")
        if (
            str(state.get("season")) != str(season)
            or state.get("season_type") != "regular"
            or not isinstance(now, int)
            or not 1 <= week <= min(now, MAX_WEEK)
        ):
            raise LeagueNotReadyError("trade ideas are for the current regular season")
        _, _, outlook, _, _ = await self._waivers.league_players(
            {"scoring_settings": dict(scoring)},
            str(season),
            week,
            [{"players": list(players)}],
            lines=self._lines,
            doubt=False,
        )
        rows = await self._waivers.season_rows(str(season))
        return outlook, adp_of(rows, ppr=scoring.get("rec", 0.0), superflex=superflex)


TRADES_OFF = 0
"""A league's ``deadline_week`` while its commissioner has trades switched off: every week is
past it, so it gets no trade ideas and no message about a deadline."""


def deadline_week(settings: Mapping[str, float]) -> int | None:
    """The week whose last game closes trades (``settings.trade_deadline``); ``None``
    for 0, 99 or nothing, a league without a deadline; :data:`TRADES_OFF` while trades are
    switched off."""
    if settings.get("disable_trades") == 1:
        return TRADES_OFF
    week = int(settings.get("trade_deadline", 0))
    return week if 1 <= week <= LAST_NFL_WEEK else None


def adp_of(rows: Sequence[SleeperStatRow], *, ppr: float, superflex: bool) -> dict[str, float]:
    """Each player's average draft position in the season projections, for the kind of
    draft closest to the league's."""
    if superflex:
        column = "adp_2qb"
    elif ppr >= 0.75:
        column = "adp_ppr"
    elif ppr >= 0.25:
        column = "adp_half_ppr"
    else:
        column = "adp_std"
    return {r.player_id: r.stats[column] for r in rows if column in r.stats}


def sleeper_league(
    *,
    league: Mapping[str, Any],
    rosters: object,
    users: object,
    week: int,
    players: Mapping[str, LivePlayer],
    projections_at: datetime | None,
    user_id: str | None,
    outlook: Outlook | None = None,
    unseated: Mapping[str, Position] | None = None,
) -> TradeLeague:
    if not isinstance(rosters, list) or not 2 <= len(rosters) <= MAX_TEAMS:
        raise UnexpectedPayloadError("rosters are not a list of 2 to 32 teams")
    positions = [p for p in _list(league.get("roster_positions")) if isinstance(p, str)]
    try:
        seats = lineup_seats(positions)
    except ReplayError as exc:
        raise UnexpectedPayloadError(f"league lineup: {exc}") from None
    settings = finite_numbers(league.get("settings"))
    names = owner_team_names(users)
    teams = tuple(_team(r, names, user_id) for r in rosters if isinstance(r, dict))
    regular, playoff_teams, playoffs = season_weeks(settings, len(teams))
    rostered = frozenset(p for t in teams for p in t.players)
    return TradeLeague(
        redraft=settings.get("type", 0) == 0 and not settings.get("best_ball"),
        week=week,
        regular_weeks=regular,
        playoff_teams=playoff_teams,
        playoff_weeks=playoffs,
        seats=seats,
        roster_cap=sum(1 for p in positions if p not in NOT_ROSTER),
        players=players,
        teams=teams,
        free=frozenset(players) - rostered,
        projections_at=projections_at,
        deadline_at=closes_at(settings),
        deadline_week=deadline_week(settings),
        outlook=outlook,
        unseated=unseated or {},
    )


def _list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _ids(roster: Mapping[str, Any], key: str) -> tuple[str, ...]:
    return tuple(str(p) for p in _list(roster.get(key)) if isinstance(p, str | int))


def _team(roster: Mapping[str, Any], names: Mapping[str, str], user_id: str | None) -> TradeTeam:
    number = roster.get("roster_id")
    if type(number) is not int:
        raise UnexpectedPayloadError("a roster has no number")
    owners = [str(o) for o in (roster.get("owner_id"), *_list(roster.get("co_owners"))) if o]
    label = next((names[o] for o in owners if o in names), f"Team {number}")
    stats = finite_numbers(roster.get("settings"))
    points = stats.get("fpts", 0.0) + stats.get("fpts_decimal", 0.0) / 100
    return TradeTeam(
        team_id=str(number),
        label=label,
        players=_ids(roster, "players"),
        reserve=tuple({*_ids(roster, "reserve"), *_ids(roster, "taxi")}),
        wins=stats.get("wins", 0.0) + 0.5 * stats.get("ties", 0.0),
        losses=stats.get("losses", 0.0) + 0.5 * stats.get("ties", 0.0),
        points_for=points,
        ties=stats.get("ties", 0.0),
        mine=user_id is not None and user_id in owners,
    )


__all__: Sequence[str] = ["TradeService", "sleeper_league"]
