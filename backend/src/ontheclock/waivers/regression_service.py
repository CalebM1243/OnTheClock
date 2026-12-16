"""Reads a live Sleeper league and answers its sell-high and buy-low flags (issue #315).

The flags (:mod:`ontheclock.waivers.regression`) compare each player's points per game
so far with the form estimate built from this season's real weekly stats
(:class:`~ontheclock.waivers.live_form.WeeklyStatsStore`, about 17 reads a season,
shared by every league).

**The prior.** The measurement used the *preseason* season projection. The server's
captures (docs/CAPTURES.md) keep the season projections from the preseason on, so the
copy taken last while the NFL calendar said preseason is used where there is one
(``prior: "preseason"``). Where there is none (the 2026 season: captures began in week
15), Sleeper's season projection as it stands now is used instead (``prior:
"current"``) and the page says the numbers were not measured that way.

Read-only, like the rest of the League page.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from ontheclock.adapters.errors import AdapterError, UnexpectedPayloadError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.backtest.scoring import league_scoring
from ontheclock.inseason.capture import NflState
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.inseason.store import CaptureError, CaptureStore
from ontheclock.powerrank.service import weeks_from_sleeper
from ontheclock.waivers.knowledge import Estimate, Knowledge, News
from ontheclock.waivers.live_form import WeeklyStatsStore
from ontheclock.waivers.regression import MIN_GAMES, Flag, regression_flags
from ontheclock.waivers.service import LeagueNotReadyError, _active, _team_of
from ontheclock.waivers.stats import SeasonStats

MAX_WEEK = 18
SEASON_TTL_SECONDS = 6 * 3600.0
"""Sleeper's current season projection (the fallback prior) is read again after this
long: it moves slowly and is 3 MB."""
_SEASON = re.compile(r"\d{4}")


class Prior(StrEnum):
    PRESEASON = "preseason"
    """The season projection captured before week 1: what was measured."""
    CURRENT = "current"
    """Sleeper's season projection now: a stand-in, not measured."""


@dataclass(frozen=True)
class Named:
    name: str
    team: str | None
    """His NFL team (``None``: a free agent or not known)."""


@dataclass(frozen=True)
class RegressionCard:
    week: int
    """The week being decided: flags read the games before it."""
    weeks_left: int
    """Regular-season weeks left, this one included."""
    trade_deadline: int | None
    """The league's last week for trades (``None``: Sleeper did not say)."""
    prior: Prior
    flags: Sequence[Flag]
    players: Mapping[str, Named]
    teams: Mapping[int, str]
    """Team number -> the name its manager gave it (missing: "Team N")."""
    own: int
    read_at: datetime


class RegressionService:
    def __init__(
        self,
        client: SleeperClient,
        weekly: WeeklyStatsStore,
        captures: Callable[[], CaptureStore | None] = lambda: None,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """``captures``: the server's capture store, if it keeps one (asked each time:
        the capture loop starts after the app)."""
        self._client = client
        self._weekly = weekly
        self._captures = captures
        self._monotonic = monotonic
        self._clock = clock
        self._season: tuple[str, list[SleeperStatRow], float] | None = None
        self._season_lock = asyncio.Lock()

    async def card(self, league_id: str, username: str) -> RegressionCard:
        league = obj(await self._client.get_raw(f"/league/{league_id}"))
        rosters = await self._client.get_raw(f"/league/{league_id}/rosters")
        state = obj(await self._client.get_raw_nfl_state())
        season, week = str(league.get("season") or ""), state.get("week")
        if not _SEASON.fullmatch(season):
            raise UnexpectedPayloadError(f"not a season: {season!r}")
        if state.get("season_type") != "regular" or not isinstance(week, int):
            raise LeagueNotReadyError("sell-high and buy-low flags are for the regular season")
        if str(state.get("season")) != season or not 1 <= week <= MAX_WEEK:
            raise LeagueNotReadyError("this league is not playing this season")
        if week <= MIN_GAMES:
            raise LeagueNotReadyError(
                f"flags start once {MIN_GAMES} weeks have been played (week {MIN_GAMES + 1})"
            )
        if not isinstance(rosters, list):
            raise UnexpectedPayloadError("rosters are not a list")
        user = await self._client.get_user(username)
        team = _team_of(rosters, user.user_id)
        own = team.get("roster_id")
        if not isinstance(own, int):
            raise UnexpectedPayloadError("the team has no roster number")
        users = await self._client.get_raw(f"/league/{league_id}/users")
        played = await self._weekly.played(season, week)
        prior, rows = await self._prior(season)
        settings = finite_numbers(league.get("settings"))
        scoring = finite_numbers(league.get("scoring_settings"))
        table = league_scoring(
            scoring.get("rec", 0.0), scoring.get("bonus_rec_te", 0.0), table=scoring
        )
        flags = await asyncio.to_thread(_flags, played, rows, table, week, rosters, own)
        last = int(settings.get("playoff_week_start", 15)) - 1
        deadline = settings.get("trade_deadline")
        return RegressionCard(
            week=week,
            weeks_left=max(0, last - week + 1),
            trade_deadline=int(deadline) if deadline is not None and deadline > 0 else None,
            prior=prior,
            flags=flags,
            players=_named(played, {f.player_id for f in flags}),
            teams=dict(weeks_from_sleeper({}, users, rosters).names),
            own=own,
            read_at=self._clock(),
        )

    async def _prior(self, season: str) -> tuple[Prior, list[SleeperStatRow]]:
        preseason = await asyncio.to_thread(self._preseason, season)
        if preseason is not None:
            return Prior.PRESEASON, preseason
        async with self._season_lock:
            kept = self._season
            if (
                kept is not None
                and kept[0] == season
                and self._monotonic() - kept[2] < SEASON_TTL_SECONDS
            ):
                return Prior.CURRENT, kept[1]
            rows = await self._client.get_season_projections(season)
            self._season = (season, rows, self._monotonic())
            return Prior.CURRENT, rows

    def _preseason(self, season: str) -> list[SleeperStatRow] | None:
        """The season projection captured last during ``season``'s preseason, if any.
        A damaged capture counts as none (the current projection stands in)."""
        store = self._captures()
        if store is None:
            return None
        try:
            found = [
                c
                for c in store.entries("season-projections", season)
                if (s := NflState.from_info(c.info)) is not None
                and s.season == season
                and s.season_type == "pre"
            ]
            if not found:
                return None
            raw = store.load(max(found, key=lambda c: c.taken_at))
            return STAT_ROWS.validate_python(raw)
        except (CaptureError, OSError, ValueError, AdapterError):
            return None


def _flags(
    played: Sequence[Sequence[SleeperStatRow]],
    prior: Sequence[SleeperStatRow],
    scoring: Any,
    week: int,
    rosters: Sequence[Any],
    own: int,
) -> list[Flag]:
    stats = SeasonStats.build(played, prior, scoring)
    knowledge = Knowledge(stats, News.RESULTS, estimate=Estimate.FORM)
    teams = {
        r["roster_id"]: _active(r)
        for r in rosters
        if isinstance(r, dict) and isinstance(r.get("roster_id"), int)
    }
    return regression_flags(knowledge, week, teams, own)


def _named(played: Sequence[Sequence[SleeperStatRow]], wanted: set[str]) -> dict[str, Named]:
    """Names and NFL teams from the latest week each player appears in."""
    out: dict[str, Named] = {}
    for rows in reversed(played):
        for row in rows:
            if row.player_id not in wanted or row.player_id in out or row.player is None:
                continue
            p = row.player
            name = " ".join(x for x in (p.first_name, p.last_name) if x) or row.player_id
            out[row.player_id] = Named(name, p.team)
    for player_id in wanted - out.keys():
        out[player_id] = Named(player_id, None)
    return out
