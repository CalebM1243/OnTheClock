"""Later weeks on the live waiver and trade pages (issue #459): measured return chances,
this season's form, the fallback when the weekly stats can't be read, and the switch."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.api.waivers import _player as _shown
from ontheclock.backtest.scoring import league_scoring
from ontheclock.config import Settings
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.main import create_app
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.points import PlayerPoints
from ontheclock.waivers import service as service_module
from ontheclock.waivers.live import (
    RETURN_CHANCES,
    STATUS_CHANCE,
    LiveKnowledge,
    LivePlayer,
    advise,
)
from ontheclock.waivers.live_form import LATEST_TTL_SECONDS, LiveForm, live_form
from ontheclock.waivers.reserve import return_chance
from ontheclock.waivers.service import WEEKLY_RETRY_SECONDS, WaiverService
from tests.conftest import FakeSleeperAPI

SCORING = league_scoring(0.0)
RESERVE = [0.07, 0.15, 0.24, 0.33, 0.40, 0.45, 0.49, 0.53, 0.56, 0.56, 0.56]
RULED_OUT = [0.37, 0.61, 0.69, 0.72, 0.72, 0.72, 0.72, 0.72, 0.72, 0.72, 0.72]
TABLES = [
    ("IR", RESERVE),
    ("PUP", RESERVE),
    ("Out", RULED_OUT),
    ("Sus", RULED_OUT),
    ("NA", RULED_OUT),
]


def _rows(
    entries: list[tuple[str, float]], week: int | None, carries: dict[str, float] | None = None
) -> list[SleeperStatRow]:
    return STAT_ROWS.validate_python(
        [
            {"player_id": pid, "week": week,
             "stats": {"pts_std": pts, "rush_att": (carries or {}).get(pid, 0.0)},
             "player": {"first_name": "F", "last_name": pid, "position": "RB", "team": "KC"}}
            for pid, pts in entries
        ]
    )  # fmt: skip


SEASON = _rows([("hot", 170.0), ("cold", 170.0), ("none", 170.0)], None)
"""Each projected 10 points a game."""
CARRIES = {"hot": 30.0, "cold": 2.0}
WEEKS = [_rows([("hot", 24.0), ("cold", 2.0)], week, CARRIES) for week in (1, 2, 3)]


def _player(
    pid: str,
    this_week: float = 9.0,
    per_game: float = 10.0,
    injury: str | None = None,
    plays_next_week: bool | None = None,
) -> LivePlayer:
    return LivePlayer(
        pid, pid, Position.RB, "KC", injury, this_week, per_game, plays_next_week=plays_next_week
    )


def _form(players: dict[str, LivePlayer], week: int = 4) -> LiveForm:
    return live_form(
        week=week, weekly=WEEKS, season=SEASON, players=players, scoring=SCORING,
        sleeper_weight=1.0,
    )  # fmt: skip


def test_every_status_that_cannot_play_has_a_return_table() -> None:
    assert set(RETURN_CHANCES) == {s for s, chance in STATUS_CHANCE.items() if chance == 0.0}


@pytest.mark.parametrize(("tag", "table"), TABLES)
def test_players_who_cannot_play_come_back_as_measured(tag: str, table: list[float]) -> None:
    players = {"hot": _player("hot", 0.0, injury=tag)}
    plain = LiveKnowledge(4, players)
    form = _form(players)
    for ahead, chance in enumerate(table, start=1):
        assert plain.outlook("hot", 4 + ahead, 4) == pytest.approx(chance * 10.0)
        if tag in ("IR", "PUP"):  # this season's stats: he played all three weeks
            chance = return_chance(None, ahead, 0)
        assert form.outlook("hot", 4 + ahead, 4) == pytest.approx(chance * form.per_game("hot", 4))
    assert plain.outlook("hot", 4, 4) == form.outlook("hot", 4, 4) == 0.0


def test_a_bye_next_week_still_gives_nothing_to_an_injured_player() -> None:
    players = {"hot": _player("hot", 0.0, injury="IR", plays_next_week=False)}
    for outlook in (LiveKnowledge(4, players), _form(players)):
        assert outlook.outlook("hot", 5, 4) == 0.0
        assert outlook.outlook("hot", 6, 4) > 0.0


@pytest.mark.parametrize("tag", [None, "Questionable"])
def test_players_who_might_play_keep_the_old_rule_without_form(tag: str | None) -> None:
    player = _player("hot", injury=tag)
    later = LiveKnowledge(4, {"hot": player}).outlook("hot", 6, 4)
    assert later == pytest.approx(min(0.92, player.chance + 0.30) * 10.0)


@pytest.mark.parametrize("tag", [None, "Questionable", "Doubtful", "Out", "IR", "Probable"])
def test_this_week_is_sleepers_number_exactly(tag: str | None) -> None:
    players = {p: _player(p, 7.25, injury=tag) for p in ("hot", "cold", "none", "new")}
    plain, form = LiveKnowledge(4, players), _form(players)
    for pid in (*players, "missing"):
        assert form.expected(pid, 4) == plain.expected(pid, 4)
        assert form.outlook(pid, 4, 4) == plain.outlook(pid, 4, 4)
    assert form.expected("missing", 4) == form.outlook("missing", 7, 4) == 0.0


def test_this_week_stays_sleepers_when_no_team_is_projected() -> None:
    players = {"hot": _player("hot", 3.0)}
    bye = _rows([("hot", 0.0)], 4)
    form = live_form(
        week=4, weekly=WEEKS, season=SEASON, players=players, scoring=SCORING,
        this_week=bye, sleeper_weight=1.0,
    )  # fmt: skip
    assert form.expected("hot", 4) == LiveKnowledge(4, players).expected("hot", 4) == 3.0


def _per_game(points: float | None, carries: float = 0.0) -> float:
    """The form estimate by hand for an RB projected 10 a game who scored ``points`` in
    each of weeks 1-3: the projection x1.2 counts 1.5 games, games decay by 0.8 a week,
    and a quarter of a game is real points, the rest opportunity points (the fit's
    constant, -0.2757, plus 0.5301 a carry)."""
    if points is None:
        return 12.0
    value = 0.25 * points + 0.75 * (-0.2757 + 0.5301 * carries)
    games = [0.8**2, 0.8, 1.0]
    return (1.5 * 12.0 + sum(g * value for g in games)) / (1.5 + sum(games))


@pytest.mark.parametrize(
    ("pid", "points", "streak", "share"),
    [("hot", 24.0, 0, 1.0), ("cold", 2.0, 0, 1.0), ("none", None, 3, 0.0)],
    # "none" is not projected this week below, so his missed games count.
)
def test_later_weeks_come_from_this_seasons_games(
    pid: str, points: float | None, streak: int, share: float
) -> None:
    form = _form({pid: _player(pid, this_week=0.0 if pid == "none" else 9.0)})
    by_hand = _per_game(points, CARRIES.get(pid, 0.0))
    if pid != "none":  # this week's projection (9) counts for .36 of an RB's later weeks
        by_hand = 0.64 * by_hand + 0.36 * 9.0
    assert form.per_game(pid, 4) == pytest.approx(by_hand, abs=1e-6)
    grow = 0.6931471805986  # log(1 + 1 week ahead)
    logit = {0: 1.117 - 0.551 * grow + 0.236 + 1.241, 3: -1.362 + 0.788 * grow}[streak]
    chance = 1.0 / (1.0 + 2.718281828459045**-logit)
    assert form.outlook(pid, 5, 4) == pytest.approx(chance * by_hand, abs=1e-6)


def test_a_hot_start_raises_and_a_cold_start_lowers_later_weeks() -> None:
    players = {p: _player(p) for p in ("hot", "cold")}
    plain, form = LiveKnowledge(4, players), _form(players)
    assert form.outlook("hot", 5, 4) > plain.outlook("hot", 5, 4) > form.outlook("cold", 5, 4)


@pytest.mark.parametrize("week", [1, 2])
def test_the_first_weeks(week: int) -> None:
    players = {"hot": _player("hot")}
    form = _form(players, week)
    assert form.expected("hot", week) == 9.0
    assert form.knowledge.stats.weeks == week - 1
    assert form.outlook("hot", week + 3, week) > 0.0
    if week == 1:
        assert form.per_game("hot", 1) == pytest.approx(0.64 * 12.0 + 0.36 * 9.0)


def test_a_healed_player_is_not_held_to_the_games_he_missed() -> None:
    players = {"none": _player("none", this_week=0.0)}
    form = _form(players)
    hurt = form.outlook("none", 6, 4)
    healed = form.healthy(players, "none")
    assert healed.outlook("none", 6, 4) > 2 * hurt
    assert healed._cache == {}
    assert healed._cache is not form._cache
    assert form.outlook("none", 6, 4) == hurt


def _returning(this_week: float, injury: str | None = None) -> float:
    """Two weeks ahead for "back": played week 1 (share 1/3), missed weeks 2 and 3."""
    weekly = [_rows([("back", 16.0), ("hot", 9.0)], 1), *WEEKS[1:]]
    form = live_form(
        week=4, weekly=weekly, season=[*SEASON, *_rows([("back", 170.0)], None)],
        scoring=SCORING, sleeper_weight=1.0,
        players={"back": _player("back", this_week, injury=injury)},
    )  # fmt: skip
    streak, share = form.knowledge.history("back", 4)
    assert streak == 2
    assert share == pytest.approx(1 / 3)
    return form.outlook("back", 6, 4) / form.per_game("back", 4)


def test_a_player_back_this_week_is_not_held_to_the_games_he_missed() -> None:
    grow = 1.0986122886681  # log(1 + 2 weeks ahead)
    back = 1.117 - 0.551 * grow + (0.236 + 1.241) / 3
    missing = -1.042 + 0.786 * grow + 0.236 / 3
    assert _returning(12.0) == pytest.approx(1 / (1 + 2.718281828459045**-back), abs=1e-6)
    # Untagged but not projected this week, or tagged: today's rule.
    for chance in (_returning(0.0), _returning(12.0, "Questionable")):
        assert chance == pytest.approx(1 / (1 + 2.718281828459045**-missing), abs=1e-6)


def test_byes_are_counted_by_the_team_he_had_that_week() -> None:
    """A player traded since shows his new team in ``player``; that team was on a bye
    in week 2, which must not become a week with a game."""

    class Traded(_Client):
        async def get_week_stats(self, season: str, week: int, *, fresh: bool = False) -> Any:
            stayed = {"player_id": "hot", "week": week, "stats": {"pts_std": 9.0},
                      "team": "KC", "player": {"position": "RB", "team": "KC"}}  # fmt: skip
            moved = {"player_id": "moved", "week": week, "stats": {"pts_std": 5.0},
                     "team": "KC", "player": {"position": "RB", "team": "BUF"}}  # fmt: skip
            return STAT_ROWS.validate_python([stayed, moved])

    outlook = _ask(WaiverService(Traded()))  # type: ignore[arg-type]
    assert isinstance(outlook, LiveForm)
    assert outlook.knowledge.stats.teams_playing == (frozenset({"KC"}),) * 3


def test_a_bye_is_not_a_missed_game() -> None:
    """His team had no game in week 3; his row's ``player.team`` (his team at download,
    which did play) must not turn that bye into a miss."""

    def row(pid: str, week: int, team: str, now: str) -> dict[str, Any]:
        return {"player_id": pid, "week": week, "stats": {"pts_std": 9.0}, "team": team,
                "player": {"position": "RB", "team": now}}  # fmt: skip

    class Bye(_Client):
        async def get_week_stats(self, season: str, week: int, *, fresh: bool = False) -> Any:
            rows = [row("other", week, "BUF", "KC" if week == 3 else "BUF")]
            if week < 3:
                rows.append(row("hot", week, "KC", "KC"))
            return STAT_ROWS.validate_python(rows)

    outlook = _ask(WaiverService(Bye()))  # type: ignore[arg-type]
    assert isinstance(outlook, LiveForm)
    assert outlook.knowledge.history("hot", 4) == (0, 1.0)


def test_a_week_read_again_or_new_projections_rebuild_the_kept_stats() -> None:
    client, now = _Client(), [0.0]
    service = WaiverService(client, monotonic=lambda: now[0])  # type: ignore[arg-type]

    def stats() -> object:
        outlook = _ask(service)
        assert isinstance(outlook, LiveForm)
        return outlook.knowledge.stats

    first = stats()
    assert stats() is first
    now[0] = LATEST_TTL_SECONDS  # the latest week and the projections are read again
    assert stats() is not first
    assert len(service._stats) == 1


# ------------------------------------------------------------ alerts and trades


def _league(players: dict[str, LivePlayer], outlook: LiveForm | None) -> TradeLeague:
    return TradeLeague(
        week=4, regular_weeks=8, playoff_teams=2, playoff_weeks=1, seats=(RosterSlot.RB,),
        roster_cap=3, players=players, teams=(TradeTeam("1", "A", ("hot",)),), free=frozenset(),
        outlook=outlook,
    )  # fmt: skip


def test_trades_read_the_leagues_outlook() -> None:
    players = {"hot": _player("hot")}
    form = _form(players)
    points = PlayerPoints(_league(players, form))
    assert points.knowledge is form
    assert points.weekly("hot") == tuple(form.outlook("hot", w, 4) for w in range(4, 10))
    assert isinstance(PlayerPoints(_league(players, None)).knowledge, LiveKnowledge)


def test_alerts_and_moves_read_the_same_outlook() -> None:
    players = {
        "hot": _player("hot", 0.0, injury="IR"),
        "cold": _player("cold", 5.0),
    }

    def run(knowledge: LiveForm | None) -> float:
        (alert,) = advise(
            week=4, roster_positions=("RB", "BN"), roster=("hot", "cold"),
            rostered=frozenset(players), players=players, budget_left=None,
            projections_at=None, knowledge=knowledge,
        ).alerts  # fmt: skip
        return alert.points_at_stake

    # The hot starter is worth more by form than by the season projection.
    assert run(_form(players)) > run(None) > 0.0


# ------------------------------------------------------------------ the service


class _Client:
    """Only what :meth:`WaiverService.league_players` reads."""

    def __init__(self) -> None:
        self.weeks: list[int] = []
        self.fail: set[int] = set()
        self.empty: set[int] = set()
        self.delay = 0.0

    async def get_week_projections(self, season: str, week: int) -> Any:
        return _rows([("hot", 9.0)], week)

    async def get_season_projections(self, season: str) -> Any:
        return SEASON

    async def get_week_stats(self, season: str, week: int, *, fresh: bool = False) -> Any:
        self.weeks.append(week)
        await asyncio.sleep(self.delay)
        if week in self.fail:
            raise PlatformUnavailableError("down")
        return [] if week in self.empty else WEEKS[0]


def _ask(service: WaiverService) -> object:
    _, _, outlook, *_ = asyncio.run(service.league_players({}, "2026", 4))
    return outlook


def test_only_weeks_before_the_decided_one_are_read() -> None:
    client = _Client()
    assert isinstance(_ask(WaiverService(client)), LiveForm)  # type: ignore[arg-type]
    assert sorted(client.weeks) == [1, 2, 3]


def test_switched_off_nothing_is_read() -> None:
    client = _Client()
    outlook = _ask(WaiverService(client, in_season_form=False))  # type: ignore[arg-type]
    assert isinstance(outlook, LiveKnowledge)
    assert client.weeks == []


@pytest.mark.parametrize("broken", ["fail", "empty"])
def test_a_partial_read_falls_back_and_is_tried_again_later(broken: str) -> None:
    client, now = _Client(), [0.0]
    getattr(client, broken).add(2)
    service = WaiverService(client, monotonic=lambda: now[0])  # type: ignore[arg-type]
    assert isinstance(_ask(service), LiveKnowledge)
    getattr(client, broken).clear()
    client.weeks.clear()
    now[0] = WEEKLY_RETRY_SECONDS - 1
    assert isinstance(_ask(service), LiveKnowledge)
    assert client.weeks == []  # not asked again yet
    now[0] = WEEKLY_RETRY_SECONDS
    assert isinstance(_ask(service), LiveForm)
    assert 2 in client.weeks  # the bad week was not kept


def test_a_slow_read_falls_back_in_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service_module, "WEEKLY_READ_SECONDS", 0.05)
    client = _Client()
    client.delay = 30.0
    started = time.monotonic()
    assert isinstance(_ask(WaiverService(client)), LiveKnowledge)  # type: ignore[arg-type]
    assert time.monotonic() - started < 5.0


# ----------------------------------------------------------------- the two pages

LEAGUE = "1180000000000000459"
ME = "100000000000000001"


def _projection(pid: str, pos: str, pts: float, status: str | None = None) -> dict[str, Any]:
    return {"player_id": pid, "stats": {"pts_std": pts},
            "player": {"first_name": "P", "last_name": pid, "position": pos, "team": "KC",
                       "injury_status": status}}  # fmt: skip


PROJECTED = [
    _projection("q1", "QB", 20), _projection("r1", "RB", 14), _projection("r2", "RB", 0, "IR"),
    _projection("w1", "WR", 12), _projection("fa", "RB", 8), _projection("x", "RB", 11),
]  # fmt: skip


@pytest.fixture
def stats_reads(fake_sleeper: FakeSleeperAPI) -> list[int]:
    fake_sleeper.responses.update({
        f"/league/{LEAGUE}": {
            "league_id": LEAGUE, "season": "2026",
            "roster_positions": ["QB", "RB", "WR", "FLEX", "BN"],
            "scoring_settings": {"rec": 1.0}, "settings": {},
        },
        f"/league/{LEAGUE}/rosters": [
            {"roster_id": 1, "owner_id": ME, "players": ["q1", "r1", "r2", "w1"]},
            {"roster_id": 2, "owner_id": "2", "players": ["x"]},
        ],
        f"/league/{LEAGUE}/users": [],
        "/state/nfl": {"season": "2026", "season_type": "regular", "week": 4},
        "/user/me_user": {"user_id": ME, "username": "me_user"},
    })  # fmt: skip
    season_rows = [{**p, "stats": {"pts_std": 17 * p["stats"]["pts_std"]}} for p in PROJECTED]
    for base, payload in (
        (DEFAULT_WEEKLY_PROJECTIONS_URL, PROJECTED),
        (DEFAULT_PROJECTIONS_URL, season_rows),
    ):
        fake_sleeper.router.get(url__startswith=f"{base}/projections/").mock(
            return_value=httpx.Response(200, json=payload)
        )
    reads: list[int] = []

    def stats(request: httpx.Request) -> httpx.Response:
        week = int(request.url.path.rsplit("/", 1)[1])
        reads.append(week)
        rows = [
            {
                **_projection(pid, "RB", 0),
                "week": week,
                "stats": {"pts_std": pts, "rush_att": carries},
            }
            for pid, pts, carries in (("r1", 30.0, 30.0), ("x", 1.0, 1.0))
        ]
        return httpx.Response(200, json=rows)

    fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/stats/").mock(
        side_effect=stats
    )
    return reads


def _pages(on: bool) -> tuple[dict[str, Any], dict[str, Any]]:
    settings = Settings(environment="test", api_requests_per_minute=100_000, in_season_form=on)
    base = f"/api/v1/sleeper/leagues/{LEAGUE}"
    with TestClient(create_app(settings)) as api:
        waivers = api.get(f"{base}/waivers", params={"user": "me_user"})
        trades = api.get(f"{base}/trade-league", params={"user": "me_user"})
    assert waivers.status_code == trades.status_code == 200, (waivers.text, trades.text)
    return waivers.json(), trades.json()


def _this_week(body: dict[str, Any]) -> dict[str, float]:
    return {p["playerId"]: p["projected"] for p in body["roster"]}


def test_the_pages_with_the_switch_on_and_off(stats_reads: list[int]) -> None:
    off_waivers, off_trades = _pages(False)
    assert stats_reads == []
    on_waivers, on_trades = _pages(True)
    assert sorted(stats_reads) == [1, 2, 3]
    assert _this_week(on_waivers) == _this_week(off_waivers)
    assert on_waivers["starters"] == off_waivers["starters"]

    def ros(body: dict[str, Any]) -> dict[str, float]:
        return {p["playerId"]: p["rosPoints"] for t in body["teams"] for p in t["players"]}

    assert ros(on_trades)["r1"] > ros(off_trades)["r1"]  # hot start
    assert ros(on_trades)["x"] < ros(off_trades)["x"]  # cold start


def test_the_pages_work_when_the_weekly_stats_are_down(
    stats_reads: list[int], fake_sleeper: FakeSleeperAPI
) -> None:
    off = _pages(False)
    fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/stats/").mock(
        side_effect=httpx.ConnectError("down")
    )
    on = _pages(True)
    assert on[0]["moves"] == off[0]["moves"]
    assert on[1]["teams"] == off[1]["teams"]


def test_the_switch_is_on_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ONTHECLOCK_IN_SEASON_FORM", raising=False)
    assert Settings(environment="test").in_season_form
    monkeypatch.setenv("ONTHECLOCK_IN_SEASON_FORM", "false")
    assert not Settings(environment="test").in_season_form


def test_a_rostered_player_the_week_leaves_out_keeps_his_name_and_later_points() -> None:
    """A bye: the Trades and Lineup tabs showed his id and counted him worth nothing."""
    service = WaiverService(_Client())  # type: ignore[arg-type]
    rosters = [{"players": ["hot", "cold"]}, "junk", {"players": None}]
    players, _, outlook, unseated, _ = asyncio.run(service.league_players({}, "2026", 4, rosters))
    cold = players["cold"]
    assert (cold.name, cold.position, cold.this_week) == ("F cold", Position.RB, 0.0)
    assert outlook.outlook("cold", 5, 4) > 0.0
    # Nobody else is filled in: he would be offered as an add.
    assert "none" not in players
    assert unseated == {"none": Position.RB}
    # Rosters that aren't a list are nobody: refused where the league is read.
    players, *_ = asyncio.run(service.league_players({}, "2026", 4, None))
    assert "cold" not in players


@pytest.mark.parametrize(("injury", "shown"), [("IR", 0.0), ("Out", 0.0), ("Questionable", 9.0)])
def test_the_waivers_page_shows_nothing_this_week_for_a_ruled_out_player(
    injury: str, shown: float
) -> None:
    assert _shown(_player("x", injury=injury)).projected == shown
