"""Sell-high and buy-low flags (issue #315): the flag rule, its measurement, and the
live Sleeper card (service and route)."""

from __future__ import annotations

import asyncio
import gzip
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.backtest.scoring import league_scoring
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.inseason.store import CaptureStore
from ontheclock.main import create_app
from ontheclock.waivers.knowledge import Estimate, Knowledge, News
from ontheclock.waivers.regression import (
    FLAG_GAP,
    MEASURED,
    MIN_GAMES,
    FlagKind,
    flag,
    regression_flags,
)
from ontheclock.waivers.regression_check import (
    MATCH_WITHIN,
    Priced,
    check_regression,
    flag_edges,
    priced_players,
)
from ontheclock.waivers.regression_service import Prior, RegressionService
from ontheclock.waivers.service import LeagueNotReadyError
from ontheclock.waivers.stats import SeasonStats
from tests.conftest import FakeSleeperAPI

SCORING = league_scoring(0.0)


CARRIES = {"hot": 10.0, "cold": 30.0, "steady": 19.4}
"""Carries a game: what their usage says they should score (about 5, 15.6 and 10 points),
whatever they really scored."""


def _rows(entries: list[tuple[str, str, float]], week: int | None) -> list[SleeperStatRow]:
    def stats(pid: str, pts: float) -> dict[str, float]:
        usage = {} if week is None or pid not in CARRIES else {"rush_att": CARRIES[pid]}
        return {"pts_std": pts, **usage}

    return STAT_ROWS.validate_python(
        [
            {"player_id": pid, "week": week, "stats": stats(pid, pts),
             "player": {"first_name": "F", "last_name": pid, "position": pos, "team": "KC"}}
            for pid, pos, pts in entries
        ]
    )  # fmt: skip


SEASON = _rows(
    [("hot", "RB", 85.0), ("cold", "RB", 340.0), ("steady", "RB", 170.0),
     ("kick", "K", 85.0), ("new", "WR", 85.0)],
    None,
)  # fmt: skip
"""Per game (standard scoring, 17 games): hot 5, cold 20, steady 10, kick 5, new 5."""


def _week(n: int, *, new: bool = True) -> list[SleeperStatRow]:
    entries = [("hot", "RB", 15.0), ("cold", "RB", 8.0), ("steady", "RB", 10.0),
               ("kick", "K", 15.0)]  # fmt: skip
    if new and n >= 2:
        entries.append(("new", "WR", 15.0))  # three games by week 4: too few to flag
    return _rows(entries, n)


WEEKS = [_week(n) for n in range(1, 5)]


def _knowledge(weeks: list[list[SleeperStatRow]] = WEEKS) -> Knowledge:
    stats = SeasonStats.build(weeks, SEASON, SCORING)
    return Knowledge(stats, News.RESULTS, estimate=Estimate.FORM)


# ------------------------------------------------------------------- the flag rule


def test_a_player_scoring_far_above_his_form_is_a_sell_and_far_below_a_buy() -> None:
    k = _knowledge()
    hot = flag(k, "hot", 1, 5, FlagKind.SELL)
    assert hot is not None
    assert hot.games == 4
    assert hot.points_per_game == pytest.approx(15.0)
    assert hot.form_per_game == pytest.approx(k.per_game("hot", 5))
    assert hot.gap <= -FLAG_GAP
    cold = flag(k, "cold", 2, 5, FlagKind.BUY)
    assert cold is not None
    assert cold.gap >= FLAG_GAP
    # Each only the way it leans: a hot player is never a buy, a cold one never a sell.
    assert flag(k, "hot", 1, 5, FlagKind.BUY) is None
    assert flag(k, "cold", 2, 5, FlagKind.SELL) is None


def test_steady_players_kickers_and_short_records_are_not_flagged() -> None:
    k = _knowledge()
    assert abs(k.per_game("steady", 5) - 10.0) < FLAG_GAP
    assert flag(k, "steady", 1, 5, FlagKind.SELL) is None
    assert flag(k, "steady", 1, 5, FlagKind.BUY) is None
    assert flag(k, "kick", 1, 5, FlagKind.SELL) is None  # kickers are streamed
    assert flag(k, "new", 1, 5, FlagKind.SELL) is None  # 3 games < MIN_GAMES
    assert MIN_GAMES == 4
    assert flag(k, "nobody", 1, 5, FlagKind.SELL) is None


def test_a_flag_reads_only_games_before_the_week_decided() -> None:
    later = [*WEEKS, _rows([("hot", "RB", 0.0), ("cold", "RB", 40.0)], 5)]
    now, with_future = _knowledge(), _knowledge(later)
    a = flag(now, "hot", 1, 5, FlagKind.SELL)
    b = flag(with_future, "hot", 1, 5, FlagKind.SELL)
    assert a == b


@pytest.mark.parametrize(("nudge", "flagged"), [(-0.01, True), (0.0, True), (0.01, False)])
def test_the_flag_gap_boundary(
    monkeypatch: pytest.MonkeyPatch, nudge: float, flagged: bool
) -> None:
    k = _knowledge()
    gap = 15.0 - k.per_game("hot", 5)  # how far below his points so far the estimate is
    monkeypatch.setattr("ontheclock.waivers.regression.FLAG_GAP", gap + nudge)
    assert (flag(k, "hot", 1, 5, FlagKind.SELL) is not None) is flagged


def test_sells_come_from_your_roster_and_buys_from_rivals_biggest_gap_first() -> None:
    k = _knowledge()
    rosters = {1: ["hot", "cold", "steady"], 2: ["cold", "hot", "kick"], 3: []}
    flags = regression_flags(k, 5, rosters, own=1)
    assert {(f.kind, f.player_id, f.team) for f in flags} == {
        (FlagKind.SELL, "hot", 1),
        (FlagKind.BUY, "cold", 2),
    }
    assert len(flags) == 2
    assert abs(flags[0].gap) >= abs(flags[1].gap)
    # Your own cold player is not a buy for you; a rival's hot one is not your sell.
    assert {f.kind for f in flags if f.team == 1} == {FlagKind.SELL}
    assert {f.kind for f in flags if f.team == 2} == {FlagKind.BUY}


def test_the_measured_numbers_are_the_shipped_commands() -> None:
    sell, buy = MEASURED[FlagKind.SELL], MEASURED[FlagKind.BUY]
    assert (sell.edge_2025, sell.edge_2026) == (2.56, 2.64)
    assert (buy.edge_2025, buy.edge_2026) == (3.28, 0.77)
    assert sell.hit == pytest.approx(0.837)
    assert buy.hit == pytest.approx(0.6685)
    assert FLAG_GAP == 2.0


# ----------------------------------------------------------------- the measurement


def _p(
    pid: str, so_far: float, form: float, rest: float, pos: Position = Position.RB, cut: int = 8
) -> Priced:
    return Priced(pid, pos, cut, so_far, form, rest)


def test_a_sells_edge_is_the_same_priced_players_rest_minus_his() -> None:
    priced = [
        _p("s", 15.0, 12.0, 11.0),  # flagged sell, fell
        _p("m", 15.5, 15.4, 14.0),  # calm, nearest price
        _p("far", 15.0, 15.0, 30.0, Position.WR),  # other position: never the match
    ]
    edges = flag_edges(priced, rounds=50)
    sell = edges[FlagKind.SELL]
    assert (sell.flags, sell.players) == (1, 1)
    assert sell.mean == pytest.approx(14.0 - 11.0)
    assert sell.hit == 1.0
    assert FlagKind.BUY not in edges


def test_a_buys_edge_is_his_rest_minus_the_same_priced_players() -> None:
    priced = [_p("b", 8.0, 12.0, 9.0), _p("m", 8.2, 8.0, 10.0)]
    buy = flag_edges(priced, rounds=50)[FlagKind.BUY]
    assert buy.mean == pytest.approx(9.0 - 10.0)
    assert buy.hit == 1.0  # rose against his own 8.0


def test_no_match_within_reach_and_no_calm_player_means_no_edge() -> None:
    too_far = [_p("s", 15.0, 12.0, 11.0), _p("m", 15.0 + MATCH_WITHIN + 0.1, 15.0, 14.0)]
    assert flag_edges(too_far, rounds=20) == {}
    # A player the estimate disagrees with by a full flag is never someone's match.
    restless = [_p("s", 15.0, 12.0, 11.0), _p("t", 15.0, 13.0, 14.0)]
    assert flag_edges(restless, rounds=20) == {}


def test_a_player_flagged_at_several_cuts_is_one_bootstrap_unit() -> None:
    priced = [
        Priced("s", Position.RB, 6, 15.0, 12.0, 11.0),
        Priced("m", Position.RB, 6, 15.0, 15.0, 14.0),
        Priced("s", Position.RB, 8, 15.0, 12.0, 13.0),
        Priced("m", Position.RB, 8, 15.0, 15.0, 14.0),
    ]
    sell = flag_edges(priced, rounds=200)[FlagKind.SELL]
    assert (sell.flags, sell.players) == (2, 1)
    assert sell.low == sell.high == pytest.approx(sell.mean)  # one unit: no spread


def test_pricing_reads_only_games_before_each_cut() -> None:
    weeks = [*WEEKS, *(_week(n, new=False) for n in range(5, 9))]
    stats = SeasonStats.build(weeks, SEASON, SCORING)
    priced = priced_players(stats, [4], 8)
    hot = next(p for p in priced if p.player_id == "hot")
    assert hot.so_far == pytest.approx(15.0)
    assert hot.form == pytest.approx(_knowledge().per_game("hot", 5))
    assert hot.rest == pytest.approx(15.0)
    assert {p.player_id for p in priced} == {"hot", "cold", "steady"}  # no K, no short record


@pytest.mark.parametrize(("cuts", "last"), [([], 8), ([8], 8), ([0], 8), ([4], 9)])
def test_bad_cuts_are_refused(cuts: list[int], last: int) -> None:
    stats = SeasonStats.build(WEEKS * 2, SEASON, SCORING)
    with pytest.raises(ValueError, match=r"cut|weeks"):
        priced_players(stats, cuts, last)


def test_the_check_reports_both_prices_errors() -> None:
    weeks = [*WEEKS, *(_week(n, new=False) for n in range(5, 9))]
    report = check_regression(SeasonStats.build(weeks, SEASON, SCORING), cuts=[4], last_week=8)
    assert report.priced == 3
    assert report.rmse_so_far == pytest.approx(0.0)  # everyone kept scoring the same
    assert report.rmse_form > 0.0
    assert json.loads(json.dumps(report.to_json()))["priced"] == 3
    with pytest.raises(ValueError, match="enough games"):
        check_regression(SeasonStats.build(weeks[:5], SEASON, SCORING), cuts=[2], last_week=5)


# ------------------------------------------------------------------- the service

LEAGUE = "1180000000000000777"
ME = "100000000000000001"


def _raw(rows: list[SleeperStatRow]) -> list[dict[str, Any]]:
    return [r.model_dump(mode="json", exclude_none=True) for r in rows]


class _Client:
    def __init__(self, week: int = 5, season_type: str = "regular") -> None:
        self.state = {"season": "2026", "season_type": season_type, "week": week}
        self.season_reads = 0

    async def get_raw(self, path: str) -> Any:
        if path == f"/league/{LEAGUE}":
            return {"season": "2026", "scoring_settings": {},
                    "settings": {"playoff_week_start": 15, "trade_deadline": 11}}  # fmt: skip
        if path == f"/league/{LEAGUE}/rosters":
            return [
                {"roster_id": 1, "owner_id": ME, "players": ["hot", "steady", "hurt"],
                 "reserve": ["hurt"]},
                {"roster_id": 2, "owner_id": "2", "players": ["cold"]},
                "not a roster",
            ]  # fmt: skip
        if path == f"/league/{LEAGUE}/users":
            return [{"user_id": "2", "metadata": {"team_name": "Rivals"}}]
        raise AssertionError(path)

    async def get_raw_nfl_state(self) -> Any:
        return self.state

    async def get_user(self, username: str) -> Any:
        class _User:
            user_id = ME

        return _User()

    async def get_season_projections(self, season: str) -> list[SleeperStatRow]:
        self.season_reads += 1
        return SEASON


class _Weekly:
    def __init__(self) -> None:
        self.asked: list[tuple[str, int]] = []

    async def played(self, season: str, week: int) -> list[list[SleeperStatRow]]:
        self.asked.append((season, week))
        return [*WEEKS, *(_week(n) for n in range(5, 19))][: week - 1]


def _service(
    client: _Client, captures: CaptureStore | None = None, now: list[float] | None = None
) -> RegressionService:
    clock = now or [0.0]
    return RegressionService(
        client,  # type: ignore[arg-type]
        _Weekly(),  # type: ignore[arg-type]
        lambda: captures,
        monotonic=lambda: clock[0],
    )


def test_the_card_flags_your_sells_and_rivals_buys_with_the_current_prior() -> None:
    client = _Client()
    card = asyncio.run(_service(client).card(LEAGUE, "me"))
    assert card.week == 5
    assert card.own == 1
    assert card.prior is Prior.CURRENT
    # "hurt" (IR) is neither flagged nor read as active.
    assert {(f.kind, f.player_id) for f in card.flags} == {
        (FlagKind.SELL, "hot"),
        (FlagKind.BUY, "cold"),
    }
    assert card.players["hot"].name == "F hot"
    assert card.players["hot"].team == "KC"
    assert card.teams == {2: "Rivals"}
    assert (card.weeks_left, card.trade_deadline) == (10, 11)


def test_the_current_season_projection_is_kept_six_hours() -> None:
    client, now = _Client(), [0.0]
    service = _service(client, now=now)
    asyncio.run(service.card(LEAGUE, "me"))
    now[0] = 6 * 3600.0 - 1
    asyncio.run(service.card(LEAGUE, "me"))
    assert client.season_reads == 1
    now[0] = 6 * 3600.0
    asyncio.run(service.card(LEAGUE, "me"))
    assert client.season_reads == 2


def _store(tmp_path: Path, info: str, rows: list[SleeperStatRow]) -> CaptureStore:
    store = CaptureStore(tmp_path)
    store.record(
        "season-projections",
        "2026",
        _raw(rows),
        datetime(2026, 8, 30, tzinfo=UTC),
        rows=len(rows),
        info=info,
    )
    return store


def test_the_preseason_capture_is_the_prior_when_kept(tmp_path: Path) -> None:
    # A preseason copy that projects "hot" at 25 a game: no longer a sell.
    pre = _rows([("hot", "RB", 425.0), ("cold", "RB", 340.0), ("steady", "RB", 170.0)], None)
    client = _Client()
    card = asyncio.run(_service(client, _store(tmp_path, "2026 pre 0", pre)).card(LEAGUE, "me"))
    assert card.prior is Prior.PRESEASON
    assert client.season_reads == 0
    assert {f.player_id for f in card.flags} == {"cold"}


@pytest.mark.parametrize("info", ["2026 regular 3", "2025 pre 0", "nonsense"])
def test_a_capture_from_the_season_itself_or_another_year_is_not_the_prior(
    tmp_path: Path, info: str
) -> None:
    client = _Client()
    card = asyncio.run(_service(client, _store(tmp_path, info, SEASON)).card(LEAGUE, "me"))
    assert card.prior is Prior.CURRENT
    assert client.season_reads == 1


def test_a_damaged_preseason_capture_falls_back_to_the_current_prior(tmp_path: Path) -> None:
    store = _store(tmp_path, "2026 pre 0", SEASON)
    (capture,) = store.entries("season-projections", "2026")
    with gzip.open(store.path_of(capture.file), "wt") as handle:
        handle.write(json.dumps([{"player_id": "changed"}]))
    card = asyncio.run(_service(_Client(), store).card(LEAGUE, "me"))
    assert card.prior is Prior.CURRENT


@pytest.mark.parametrize(
    ("week", "season_type"), [(MIN_GAMES, "regular"), (1, "regular"), (5, "post"), (19, "regular")]
)
def test_too_early_or_out_of_season_is_not_ready(week: int, season_type: str) -> None:
    with pytest.raises(LeagueNotReadyError):
        asyncio.run(_service(_Client(week, season_type)).card(LEAGUE, "me"))


# --------------------------------------------------------------------- the route

ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}/regression"


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    fake_sleeper.responses.update({
        f"/league/{LEAGUE}": {
            "league_id": LEAGUE, "season": "2026", "roster_positions": ["RB", "BN"],
            "scoring_settings": {}, "settings": {"playoff_week_start": 15, "trade_deadline": 4},
        },
        f"/league/{LEAGUE}/rosters": [
            {"roster_id": 1, "owner_id": ME, "players": ["hot", "steady"]},
            {"roster_id": 2, "owner_id": "2", "players": ["cold"]},
        ],
        f"/league/{LEAGUE}/users": [],
        "/state/nfl": {"season": "2026", "season_type": "regular", "week": 5},
        "/user/me_user": {"user_id": ME, "username": "me_user"},
    })  # fmt: skip

    def answer(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/projections/nfl/2026"):
            return httpx.Response(200, json=_raw(SEASON))
        if path.startswith("/stats/nfl/2026/"):
            week = int(path.rsplit("/", 1)[1])
            return httpx.Response(200, json=_raw(WEEKS[week - 1]))
        return httpx.Response(404)

    fake_sleeper.router.get(url__startswith=DEFAULT_PROJECTIONS_URL).mock(side_effect=answer)
    return fake_sleeper


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def test_the_route_answers_the_card(league: FakeSleeperAPI) -> None:
    with _api() as api:
        response = api.get(ROUTE, params={"user": "me_user"})
        assert response.status_code == 200, response.text
        body = response.json()
    assert body["week"] == 5
    assert body["weeksLeft"] == 10
    assert body["tradeDeadline"] == 4
    assert body["pastDeadline"] is True
    assert body["prior"] == "current"
    assert body["gap"] == FLAG_GAP
    (sell,) = body["sell"]
    assert sell["playerId"] == "hot"
    assert sell["teamName"] == "Team 1"
    assert sell["pointsPerGame"] == 15.0
    assert sell["formPerGame"] < 13.0
    assert sell["restOfSeason"] == pytest.approx(
        round((sell["formPerGame"] - 15.0) * 10, 1), abs=1.0
    )
    (buy,) = body["buy"]
    assert buy["playerId"] == "cold"
    assert buy["team"] == 2
    assert body["measured"]["sell"] == {"edgeLow": 2.56, "edgeHigh": 2.64, "hit": 0.84}


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"/state/nfl": {"season": "2026", "season_type": "regular", "week": 3}}, 409),
        ({"/state/nfl": {"season": "2026", "season_type": "post", "week": 1}}, 409),
        ({"/user/me_user": {"user_id": "999", "username": "me_user"}}, 404),
        ({f"/league/{LEAGUE}/rosters": {"not": "a list"}}, 502),
    ],
)
def test_the_route_errors(league: FakeSleeperAPI, change: dict[str, Any], status: int) -> None:
    league.responses.update(change)
    with _api() as api:
        assert api.get(ROUTE, params={"user": "me_user"}).status_code == status


def test_odd_input_never_reaches_sleeper(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.get(ROUTE, params={"user": "no spaces"}).status_code == 422
        assert api.get("/api/v1/sleeper/leagues/abc/regression?user=me").status_code == 422
    assert league.calls == []


# ----------------------------------------------------------------------- the CLI


def test_regression_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from ontheclock import cli

    folder = tmp_path / "weekly"
    folder.mkdir()
    weeks = [*WEEKS, *(_week(n, new=False) for n in range(5, 9))]
    for n, rows in enumerate(weeks, start=1):
        (folder / f"2025-w{n:02d}.json").write_text(json.dumps(_raw(rows)))
    pre = tmp_path / "pre.json"
    pre.write_text(json.dumps(_raw(SEASON)))
    out = tmp_path / "report.json"
    base = ["backtest", "regression", "--season", "2025", "--weekly-stats", str(folder),
            "--projections", str(pre), "--ppr", "0"]  # fmt: skip
    code = cli.main([*base, "--last-week", "8", "--cuts", "4", "--out", str(out)])
    assert code == 0
    assert "3 player-cuts" in capsys.readouterr().out
    assert json.loads(out.read_text())["priced"] == 3
    for bad in (["--cuts", "x"], ["--cuts", "9"], ["--ppr", "9"], ["--gap", "0"],
                ["--last-week", "1"]):  # fmt: skip
        with pytest.raises(SystemExit):
            cli.main([*base, *bad])


# ------------------------------------------------- pins from the PR 389 mutation review


def _season(
    per_game: dict[str, float], games: dict[str, list[float]], pos: str = "RB"
) -> SeasonStats:
    """Stats where each player scores exactly ``games[pid]`` in weeks 1.. and has a
    season projection of ``per_game[pid]`` points a game (standard scoring)."""
    prior = _rows([(p, pos, v * 17) for p, v in per_game.items()], None)
    weeks = [
        _rows([(p, pos, pts[n]) for p, pts in games.items() if n < len(pts)], n + 1)
        for n in range(max(len(g) for g in games.values()))
    ]
    return SeasonStats.build(weeks, prior, SCORING)


def test_pricing_ignores_the_week_after_the_cut_for_so_far_and_counts_it_once_in_the_rest() -> None:
    # Weeks 1-4 steady at 10; week 5 (cut + 1) is huge; weeks 6-7 are 10.
    games = {"p": [10.0] * 4 + [100.0] + [10.0] * 2}
    stats = _season({"p": 10.0}, games)
    (priced,) = priced_players(stats, [4], 7)
    assert priced.so_far == pytest.approx(10.0)  # week 5 not seen
    assert priced.rest == pytest.approx((100.0 + 10.0 + 10.0) / 3)  # week 5 counted once
    assert priced.form == pytest.approx(
        Knowledge(stats, News.RESULTS, estimate=Estimate.FORM).per_game("p", 5)
    )


def test_a_cut_at_the_last_week_has_no_rest_games_and_is_refused() -> None:
    stats = _season({"p": 10.0}, {"p": [10.0] * 6})
    with pytest.raises(ValueError, match="cut"):
        priced_players(stats, [6], 6)
    (ok,) = priced_players(_season({"p": 10.0}, {"p": [10.0] * 7}), [4], 7)
    assert ok.player_id == "p"


def test_three_games_after_the_cut_are_enough_and_two_are_not() -> None:
    enough = _season({"p": 10.0}, {"p": [10.0] * 7})  # weeks 5-7 = 3 games
    assert len(priced_players(enough, [4], 7)) == 1
    too_few = _season({"p": 10.0}, {"p": [10.0] * 7})
    assert priced_players(too_few, [4], 6) == []  # weeks 5-6 = 2 games


def test_four_games_before_the_cut_are_enough_and_three_are_not() -> None:
    stats = _season({"p": 10.0}, {"p": [10.0] * 8})
    assert len(priced_players(stats, [4], 8)) == 1
    assert priced_players(stats, [3], 8) == []


def _flagged(so_far: float, form: float) -> Priced:
    return _p("x", so_far, form, so_far)


@pytest.mark.parametrize(
    ("form", "kind"),
    [(10.0 - FLAG_GAP, FlagKind.SELL), (10.0 + FLAG_GAP, FlagKind.BUY)],
)
def test_a_gap_of_exactly_two_flags_and_just_inside_does_not(form: float, kind: FlagKind) -> None:
    calm = _p("calm", 10.0, 10.0, 10.0)
    assert kind in flag_edges([_flagged(10.0, form), calm], rounds=10)
    inside = 10.0 - 1.99 if kind is FlagKind.SELL else 10.0 + 1.99
    assert kind not in flag_edges([_flagged(10.0, inside), calm], rounds=10)


def test_the_live_flag_is_made_at_exactly_two_and_not_just_inside(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    k = _knowledge()
    sell_gap = 15.0 - k.per_game("hot", 5)
    buy_gap = k.per_game("cold", 5) - 8.0
    monkeypatch.setattr("ontheclock.waivers.regression.FLAG_GAP", sell_gap)
    assert flag(k, "hot", 1, 5, FlagKind.SELL) is not None
    monkeypatch.setattr("ontheclock.waivers.regression.FLAG_GAP", sell_gap + 1e-6)
    assert flag(k, "hot", 1, 5, FlagKind.SELL) is None
    monkeypatch.setattr("ontheclock.waivers.regression.FLAG_GAP", buy_gap)
    assert flag(k, "cold", 2, 5, FlagKind.BUY) is not None
    monkeypatch.setattr("ontheclock.waivers.regression.FLAG_GAP", buy_gap + 1e-6)
    assert flag(k, "cold", 2, 5, FlagKind.BUY) is None


def test_a_match_must_be_within_reach_and_calm_inclusive_of_the_limits() -> None:
    sell = _p("s", 15.0, 12.0, 11.0)
    # Exactly MATCH_WITHIN away is still a match; just beyond is not.
    assert FlagKind.SELL in flag_edges(
        [sell, _p("m", 15.0 + MATCH_WITHIN, 15.0 + MATCH_WITHIN, 14.0)], rounds=10
    )
    assert (
        flag_edges(
            [sell, _p("m", 15.0 + MATCH_WITHIN + 0.01, 15.0 + MATCH_WITHIN + 0.01, 14.0)], rounds=10
        )
        == {}
    )
    # Calm means the estimate is within half a flag gap of his points so far.
    just_calm = _p("m", 15.0, 15.0 - (FLAG_GAP / 2 - 0.01), 14.0)
    just_restless = _p("m", 15.0, 15.0 - FLAG_GAP / 2, 14.0)
    assert FlagKind.SELL in flag_edges([sell, just_calm], rounds=10)
    assert flag_edges([sell, just_restless], rounds=10) == {}


def test_hit_rates_count_the_flagged_way_for_each_kind() -> None:
    calm = _p("calm", 10.0, 10.0, 10.0)
    rows = [
        _p("sold_fell", 15.0, 12.0, 11.0),  # sell, fell: a hit
        _p("sold_rose", 15.0, 12.0, 16.0),  # sell, rose: a miss
        _p("bought_rose", 8.0, 11.0, 9.0),  # buy, rose: a hit
        _p("bought_fell", 8.0, 11.0, 7.0),  # buy, fell: a miss
    ]
    edges = flag_edges(
        [*rows, _p("c1", 15.0, 15.0, 14.0), _p("c2", 8.0, 8.0, 8.0), calm], rounds=10
    )
    assert edges[FlagKind.SELL].hit == 0.5
    assert edges[FlagKind.BUY].hit == 0.5
    only_hits = flag_edges(
        [rows[0], rows[2], _p("c1", 15.0, 15.0, 14.0), _p("c2", 8.0, 8.0, 8.0)], rounds=10
    )
    assert only_hits[FlagKind.SELL].hit == 1.0
    assert only_hits[FlagKind.BUY].hit == 1.0


def test_the_errors_and_the_bootstrap_interval_on_a_hand_computed_case() -> None:
    # Two priced players: errors vs rest are (so_far 1, form 3) and (so_far 2, form 0).
    priced = [_p("a", 9.0, 7.0, 10.0), _p("b", 9.0, 9.0, 7.0)]
    n = len(priced)
    rmse_so_far = (sum((p.rest - p.so_far) ** 2 for p in priced) / n) ** 0.5
    assert rmse_so_far == pytest.approx(((1**2 + 2**2) / 2) ** 0.5)
    # Four sells with edges 1, 2, 3, 4 (one player each): mean 2.5, and the interval is
    # inside [1, 4] and brackets the mean.
    rows = []
    for i, edge in enumerate((1.0, 2.0, 3.0, 4.0)):
        rows += [
            _p(f"s{i}", 15.0, 12.0, 11.0, cut=i),
            _p(f"m{i}", 15.0, 15.0, 11.0 + edge, cut=i),
        ]
    sell = flag_edges(rows, rounds=500)[FlagKind.SELL]
    assert (sell.flags, sell.players) == (4, 4)
    assert sell.mean == pytest.approx(2.5)
    assert 1.0 <= sell.low < 2.5 < sell.high <= 4.0


def test_the_interval_is_the_2_5_and_97_5_percentiles_of_the_bootstrap() -> None:
    # Edges 0..99 (one player each): the 2.5% and 97.5% points of the means are narrow
    # around 49.5, and low < high.
    rows = []
    for i in range(100):
        rows += [_p(f"s{i}", 15.0, 12.0, 11.0, cut=i), _p(f"m{i}", 15.0, 15.0, 11.0 + i, cut=i)]
    sell = flag_edges(rows, rounds=1000)[FlagKind.SELL]
    assert sell.mean == pytest.approx(49.5)
    assert 40.0 < sell.low < 49.5 < sell.high < 59.0
    # Same seed, same answer.
    assert flag_edges(rows, rounds=1000)[FlagKind.SELL] == sell
