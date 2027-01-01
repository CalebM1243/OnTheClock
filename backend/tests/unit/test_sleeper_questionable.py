"""What a Questionable Sleeper player counts for (issue #739, docs/WAIVERS.md): the ESPN
rule, on Sleeper's own numbers, until the inactive list is out. No network: the league,
the projections, the clock and the schedule are stood in for."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.alerts_push.decide import alert_for
from ontheclock.alerts_push.store import Told
from ontheclock.api.waivers import counted_if_less, game_lines_of, get_waivers_of
from ontheclock.config import Settings
from ontheclock.lineups.advice import advise
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.sleeper import LineupService
from ontheclock.main import create_app
from ontheclock.trades.sleeper import TradeService
from ontheclock.waivers.knowledge import PLAYED_LAST, RECOVERY_PER_WEEK
from ontheclock.waivers.live import LivePlayer, with_doubt
from ontheclock.waivers.matchup import Game, WeekLines
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.stats import GAMES_PER_SEASON
from tests.unit import test_waiver_stand_in as stand_in_tests

SEASON, WEEK = "2026", 16
KICKOFF = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)
LATE = KICKOFF + timedelta(hours=3, minutes=25)


def _row(pid: str, team: str, points: float, status: str | None = None) -> dict[str, Any]:
    return {
        "player_id": pid,
        "week": WEEK,
        "stats": {"pts_std": points},
        "player": {
            "position": "RB",
            "team": team,
            "injury_status": status,
            "first_name": "P",
            "last_name": pid,
        },
    }


ROWS = [
    _row("q", "ATL", 14.0, "Questionable"),
    _row("h12", "BUF", 12.0),
    _row("h8", "CHI", 8.0),
    _row("zero", "DAL", 0.0, "Questionable"),
    _row("out", "DEN", 9.0, "Out"),
    _row("doubtful", "DET", 9.0, "Doubtful"),
    _row("ir", "GB", 9.0, "IR"),
    _row("free", "HOU", 3.0),
]


class _Client:
    """A two-team Sleeper league with one RB seat, its starter the Questionable player."""

    def __init__(self, rows: list[dict[str, Any]] | None = None, seats: int = 1) -> None:
        self.rows = ROWS if rows is None else rows
        self.seats = seats
        self.starters = ["q", "h12"][:seats]

    async def get_raw(self, path: str) -> Any:
        if path.endswith("/rosters"):
            return [
                {
                    "roster_id": 1,
                    "owner_id": "u1",
                    "players": ["q", "h12", "h8", "zero", "out", "doubtful", "ir"],
                    "starters": self.starters,
                    "settings": {},
                },
                {"roster_id": 2, "owner_id": "u2", "players": [], "starters": [], "settings": {}},
            ]
        if path.endswith("/users"):
            return [{"user_id": "u1", "display_name": "me"}]
        if "/matchups/" in path or "/transactions/" in path:
            return []
        return {
            "season": SEASON,
            "scoring_settings": {},
            "settings": {},
            "roster_positions": ["RB"] * self.seats + ["BN"] * (7 - self.seats),
        }

    async def get_raw_nfl_state(self) -> Any:
        return {"season": SEASON, "week": WEEK, "season_type": "regular"}

    async def get_user(self, username: str) -> Any:
        return SimpleNamespace(user_id="u1")

    async def get_week_projections(self, season: str, week: int) -> list[SleeperStatRow]:
        return [SleeperStatRow.model_validate(r) for r in self.rows]

    async def get_season_projections(self, season: str) -> list[SleeperStatRow]:
        return await self.get_week_projections(season, 0)

    async def get_raw_trending(self, kind: str, *, limit: int) -> Any:
        return []


class _Lines:
    def __init__(self, clock: list[datetime], kickoffs: Mapping[str, datetime]) -> None:
        self.clock = clock
        self.kickoffs = kickoffs
        self.asked = 0

    def now(self) -> datetime:
        return self.clock[0]

    async def week(self, season: int, week: int) -> WeekLines | None:
        self.asked += 1
        if not self.kickoffs:
            return None
        games = {t: Game(None, None, True, k) for t, k in self.kickoffs.items()}
        return WeekLines(games, self.clock[0])

    async def byes(self, season: int) -> Mapping[str, int] | None:
        return None


def _service(
    clock: list[datetime],
    kickoffs: Mapping[str, datetime] | None = None,
    client: _Client | None = None,
    **more: Any,
) -> tuple[WaiverService, _Lines]:
    lines = _Lines(clock, {"ATL": KICKOFF} if kickoffs is None else kickoffs)
    service = WaiverService(
        client or _Client(),  # type: ignore[arg-type]
        in_season_form=False,
        clock=lambda: clock[0],
        lines=lines,  # type: ignore[arg-type]
        **more,
    )
    return service, lines


def _players(service: WaiverService, **kwargs: Any) -> tuple[dict[str, LivePlayer], Any]:
    rosters = asyncio.run(service.client.get_raw("/x/rosters"))
    players, _, outlook, _, _ = asyncio.run(
        service.league_players({}, SEASON, WEEK, rosters, **kwargs)
    )
    return players, outlook


def _lineup_week(service: WaiverService) -> LineupWeek:
    return asyncio.run(LineupService(service).week("1", "me"))


def test_a_questionable_14_counts_8_82_and_still_shows_14() -> None:
    service, _ = _service([KICKOFF - timedelta(days=1)])
    players, outlook = _players(service)
    q = players["q"]
    assert (q.this_week, q.share, q.plays) == (14.0, 0.63, 0.72)
    assert outlook.expected("q", WEEK) == pytest.approx(8.82)
    assert counted_if_less(q) == 8.8
    assert players["zero"].counted == 0.0
    assert outlook.expected("zero", WEEK) == 0.0


def test_it_sits_behind_a_healthy_12_and_starts_over_a_healthy_8() -> None:
    service, _ = _service([KICKOFF - timedelta(days=1)])
    advice = asyncio.run(service.advice("1", "me"))
    assert advice.starters == ("h12",)
    by_id = {p.player_id: p for p in advice.roster}
    assert by_id["q"].this_week == 14.0
    assert by_id["q"].counted == pytest.approx(8.82)
    order = [p.player_id for p in advice.roster]
    assert order.index("h12") < order.index("q") < order.index("h8")


def test_the_alert_stake_uses_his_number_undivided() -> None:
    service, _ = _service([KICKOFF - timedelta(days=1)])
    advice = asyncio.run(service.advice("1", "me"))
    alert = next(a for a in advice.alerts if a.player.player_id == "q")
    # Healthy he is a 14 (not 14 / 0.75) in the one seat, against the 12 who starts
    # now; this week is the only one that differs much from his healthy self.
    assert alert.player.unmarked
    assert alert.points_at_stake == pytest.approx(_stake(14.0, advice.week), rel=1e-9)


def _stake(healthy: float, week: int) -> float:
    """The stake by hand: each week left, the one seat with him healthy less the seat as
    it is. This week: ``healthy`` against the 12. Later weeks, from season points per
    game (these rows' points over 17), times his chance of playing."""
    total = max(0.0, healthy - 12.0)
    for ahead in range(1, 15 - week):
        chance = min(PLAYED_LAST, 0.75 + RECOVERY_PER_WEEK * ahead)
        total += max(0.0, PLAYED_LAST * 14.0 / GAMES_PER_SEASON - chance * 14.0 / GAMES_PER_SEASON)
    return total


@pytest.mark.parametrize(("minutes_before", "share"), [(91, 0.63), (90, 1.0), (30, 1.0)])
def test_the_doubt_ends_when_the_rows_were_read_after_the_inactives(
    minutes_before: int, share: float
) -> None:
    service, _ = _service([KICKOFF - timedelta(minutes=minutes_before)])
    assert _players(service)[0]["q"].share == share


def test_a_copy_read_before_the_inactives_still_has_the_doubt() -> None:
    clock = [KICKOFF - timedelta(minutes=91)]
    service, _ = _service(clock, monotonic=lambda: 0.0)
    assert _players(service)[0]["q"].share == 0.63
    clock[0] = KICKOFF - timedelta(minutes=30)  # the kept copy, asked for later
    assert _players(service)[0]["q"].share == 0.63


def test_an_unknown_kickoff_keeps_the_markdown() -> None:
    for kickoffs in ({}, {"BUF": KICKOFF}):
        service, _ = _service([KICKOFF + timedelta(hours=1)], kickoffs)
        assert _players(service)[0]["q"].share == 0.63


def test_no_questionable_player_means_no_schedule_read_for_the_doubt() -> None:
    client = _Client([_row("q", "ATL", 14.0)])
    service, lines = _service([KICKOFF], client=client)
    _players(service)
    assert lines.asked == 1  # the kickoffs that say how fresh the news must be, no more


def test_everyone_else_is_as_before_and_so_is_an_espn_leagues_board() -> None:
    service, _ = _service([KICKOFF - timedelta(days=1)])
    marked, _ = _players(service)
    plain, _ = _players(service, doubt=False)
    for pid, player in marked.items():
        if player.status != "questionable":
            assert player == plain[pid]
            assert (player.share, player.plays, player.unmarked) == (1.0, 1.0, False)
    assert (plain["q"].share, plain["q"].unmarked) == (1.0, False)


def test_an_espn_leagues_trade_ideas_are_not_marked_down() -> None:
    service, lines = _service([KICKOFF - timedelta(days=1)])
    outlook, _ = asyncio.run(
        TradeService(service, lines).board(  # type: ignore[arg-type]
            2026, WEEK, {}, ["q"], superflex=False
        )
    )
    assert outlook.expected("q", WEEK) == 14.0


def test_trades_count_him_marked_down() -> None:
    service, lines = _service([KICKOFF - timedelta(days=1)])
    league = asyncio.run(TradeService(service, lines).league("1", "me"))  # type: ignore[arg-type]
    assert league.outlook is not None
    assert league.outlook.expected("q", WEEK) == pytest.approx(8.82)


def test_the_lineup_tab_moves_him_to_the_bench_with_win_odds_on_a_72_percent_chance() -> None:
    service, _ = _service([KICKOFF - timedelta(days=1)])
    week = _lineup_week(service)
    assert week.players["q"].plays == 0.72
    advice = advise(week)
    assert [(c.start, c.sit) for c in advice.changes] == [("h12", "q")]
    assert advice.changes[0].points == pytest.approx(12.0 - 8.82)


@pytest.mark.parametrize(("healthy", "fires"), [(12.0, True), (9.5, False)])
def test_a_phone_alert_fires_only_when_the_bench_player_is_a_point_better(
    healthy: float, fires: bool
) -> None:
    # The Questionable starter plays late; the man to take his seat locks at noon.
    rows = [_row("q", "ATL", 14.0, "Questionable"), _row("h12", "BUF", healthy)]
    client = _Client(rows)
    now = KICKOFF - timedelta(minutes=40)
    kickoffs = {"ATL": LATE, "BUF": KICKOFF}
    service, _ = _service([now], kickoffs, client)
    week = _lineup_week(service)
    alert = alert_for(week, advise(week), kickoffs, KICKOFF, 40.0, Told())
    assert (alert is not None) is fires
    if alert is not None:
        assert "P h12" in alert.lines[0]


def test_the_stand_in_forecasts_numbers_are_left_alone(tmp_path: Path) -> None:
    """The stand-in uses the injury report itself, so the rule is not applied to it."""
    client = stand_in_tests._Client()
    client.week_rows = None  # Sleeper's numbers are down
    client.players = {
        pid: entry | {"injury_status": "Questionable"}
        for pid, entry in stand_in_tests.LISTED.items()
    }
    service = stand_in_tests._service(client, stand_in_tests._stand_in(tmp_path, client))
    ask = stand_in_tests.SEASON, stand_in_tests.WEEK
    before = asyncio.run(service.league_players({}, *ask, owner=True, doubt=False))
    after = asyncio.run(service.league_players({}, *ask, owner=True))
    assert after[4] == "own"
    assert any(p.status == "questionable" for p in after[0].values())
    assert after[0] == before[0]
    assert all(p.share == 1.0 for p in after[0].values())


def test_a_number_with_no_read_time_keeps_the_markdown() -> None:
    player = LivePlayer("q", "P q", None, "ATL", "Questionable", 14.0, 14.0)
    assert with_doubt(player, KICKOFF, None).share == 0.63


def _app_service(app: FastAPI, kickoff: datetime) -> WaiverService:
    """The service as the server makes it, with a stand-in Sleeper and schedule."""
    app.state.sleeper_client = _Client()
    app.state.game_lines = _Lines([datetime.now(UTC)], {"ATL": kickoff})
    return get_waivers_of(app)


def test_the_servers_service_has_the_shared_schedule() -> None:
    app = create_app(Settings(_env_file=None))
    app.state.sleeper_client = _Client()
    service = get_waivers_of(app)
    assert service._lines is game_lines_of(app)


@pytest.mark.parametrize(("to_kickoff", "share"), [(180, 0.63), (60, 1.0)])
def test_on_the_server_the_doubt_ends_with_the_inactives(to_kickoff: int, share: float) -> None:
    # The service stamps the rows with the real time, so the kickoff is set from now.
    app = create_app(Settings(_env_file=None))
    service = _app_service(app, datetime.now(UTC) + timedelta(minutes=to_kickoff))
    assert _lineup_week(service).players["q"].share == share
