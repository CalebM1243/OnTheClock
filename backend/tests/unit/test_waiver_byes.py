"""Byes beyond next week on the live pages, from the season's schedule (#505)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from ontheclock.adapters.espn.mapping import PRO_TEAMS, defense_team, nfl_team
from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.api import waivers as waiver_api
from ontheclock.backtest.scoring import league_scoring
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import NFL_TEAMS, normalize_team
from ontheclock.league_copies import Copy, Kind
from ontheclock.main import create_app
from ontheclock.trades.analysis import analyze_trade
from ontheclock.trades.espn import espn_trade_league
from ontheclock.trades.points import PlayerPoints
from ontheclock.trades.store import get_trade_store_of
from ontheclock.waivers import elimination, matchup
from ontheclock.waivers.espn import (
    EspnSnapshotPlayer,
    EspnWaiverSnapshot,
    espn_advice,
    live_player,
)
from ontheclock.waivers.live import LiveKnowledge, LiveOutlook, LivePlayer, advise, with_byes
from ontheclock.waivers.live_form import form_outlook, form_stats
from ontheclock.waivers.matchup import Game, GameLines, WeekLines, parse_byes
from tests.conftest import (
    FakeSleeperAPI,
)
from tests.trade_helpers import make_league
from tests.unit.test_api_waivers import (  # noqa: F401
    LEAGUE,
    PROJECTED,
    ROUTE,
    _api,
    _row,
    league,
)

SNAPSHOT = Path(__file__).parent.parent / "fixtures/espn/league/snapshots/waivers.json"
AT = datetime(2026, 12, 15, 12, tzinfo=UTC)
TEAMS = sorted(NFL_TEAMS)
COLUMNS = (
    "season", "week", "gameday", "gametime", "away_team", "home_team", "spread_line",
    "total_line",
)  # fmt: skip


def _byes(first: int = 6) -> dict[str, int]:
    """Four teams off in each of eight weeks from ``first``."""
    return {team: first + i // 4 for i, team in enumerate(TEAMS)}


def _schedule(byes: Mapping[str, int], season: int = 2026) -> list[dict[str, str]]:
    rows = []
    for week in range(1, 19):
        playing = [t for t in TEAMS if byes[t] != week]
        for home, away in zip(playing[::2], playing[1::2], strict=True):
            rows.append(
                {"season": str(season), "week": str(week), "gameday": "2026-09-13",
                 "gametime": "13:00", "away_team": away, "home_team": home,
                 "spread_line": "", "total_line": ""}
            )  # fmt: skip
    return rows


def _lines(rows: list[dict[str, str]], *, age: timedelta = timedelta(hours=1)) -> GameLines:
    body = "\n".join([",".join(COLUMNS), *(",".join(r[c] for c in COLUMNS) for r in rows)])
    headers = {"last-modified": format_datetime(AT - age, usegmt=True)}

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=body, headers=headers)

    client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    return GameLines(client=client, clock=lambda: AT)


def test_every_team_gets_its_bye() -> None:
    assert parse_byes(_schedule(_byes()), 2026) == _byes()


def test_the_playoffs_and_other_seasons_are_left_out() -> None:
    rows = _schedule(_byes())
    extra = [dict(rows[0], week="19"), dict(rows[0], season="2025", week="6")]
    assert parse_byes(rows + extra, 2026) == _byes()
    assert parse_byes(rows, 2027) == {}


@pytest.mark.parametrize(
    "cut",
    [
        lambda rows: rows[:-1],  # one game missing
        lambda rows: [r for r in rows if int(r["week"]) < 18],  # cut short
        lambda rows: [*rows[1:], dict(rows[0], home_team="???")],  # a team we don't know
        lambda rows: [],
        # a team with a game in all 18 weeks
        lambda rows: [*rows, dict(rows[0], week=str(_byes()[rows[0]["home_team"]]))],
    ],
)
def test_a_schedule_that_is_not_all_there_gives_no_byes(cut: object) -> None:
    assert parse_byes(cut(_schedule(_byes())), 2026) == {}  # type: ignore[operator]


def test_byes_from_the_source_or_none() -> None:
    rows = _schedule(_byes())
    assert asyncio.run(_lines(rows).byes(2026)) == _byes()
    assert asyncio.run(_lines(rows[:-1]).byes(2026)) is None
    stale = matchup.MAX_FILE_AGE + timedelta(hours=1)
    assert asyncio.run(_lines(rows, age=stale).byes(2026)) is None
    assert asyncio.run(GameLines().byes(2026)) is None  # tests can't download it


def test_all_32_teams_match_between_the_schedule_sleeper_and_espn() -> None:
    nflverse = {"LAR": "LA"}  # the schedule file's own code where it differs
    rows = _schedule(_byes())
    for row in rows:
        for side in ("home_team", "away_team"):
            row[side] = nflverse.get(row[side], row[side])
    assert set(parse_byes(rows, 2026)) == NFL_TEAMS
    assert {nfl_team(i) for i in PRO_TEAMS} - {None} == NFL_TEAMS
    assert {defense_team(-16000 - i) for i in PRO_TEAMS} - {None} == NFL_TEAMS
    assert {normalize_team(t) for t in TEAMS} == NFL_TEAMS  # Sleeper's codes


def _player(pid: str, bye: int | None = None, **kwargs: object) -> LivePlayer:
    return LivePlayer(pid, pid, Position.RB, "KC", None, 12.0, 12.0, bye_week=bye, **kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize("ahead", [1, 2, 3, 4])
@pytest.mark.parametrize("form", [False, True])
def test_a_later_bye_costs_exactly_that_week(ahead: int, form: bool) -> None:
    def outlooks(player: LivePlayer) -> list[float]:
        players = {"p": player}
        outlook: LiveOutlook
        if form:
            outlook = form_outlook(
                8, form_stats(8, [], [], league_scoring(0.0)), players, sleeper_weight=1.0
            )
        else:
            outlook = LiveKnowledge(8, players)
        return [outlook.outlook("p", week, 8) for week in range(8, 14)]

    with_bye, without = outlooks(_player("p", 8 + ahead)), outlooks(_player("p"))
    assert with_bye[ahead] == 0.0 < without[ahead]
    assert with_bye[:ahead] + with_bye[ahead + 1 :] == without[:ahead] + without[ahead + 1 :]


def test_this_week_is_unchanged_and_the_schedule_outranks_next_weeks_rows() -> None:
    players = {"p": _player("p", 8, plays_next_week=False)}
    knowledge = LiveKnowledge(8, players)
    assert knowledge.expected("p", 8) == 12.0
    assert knowledge.outlook("p", 9, 8) > 0  # the schedule says he plays week 9
    assert LiveKnowledge(8, {"p": _player("p", plays_next_week=False)}).outlook("p", 9, 8) == 0


def test_byes_are_given_by_team() -> None:
    players = {"a": _player("a"), "fa": LivePlayer("fa", "fa", Position.RB, None, None, 1, 1)}
    given = with_byes(players, {"KC": 10})
    assert (given["a"].bye_week, given["fa"].bye_week) == (10, None)
    assert with_byes(players, None) == players


def test_a_bye_lowers_what_a_move_and_an_alert_are_worth() -> None:
    def moves(bye: int | None) -> tuple[float, float]:
        players = {
            "mine": LivePlayer("mine", "mine", Position.RB, "KC", "Out", 0.0, 10.0),
            "fa": _player("fa", bye),
        }
        advice = advise(
            week=8, roster_positions=["RB", "BN"], roster=["mine"],
            rostered=frozenset({"mine"}), players=players, budget_left=100,
            projections_at=None,
        )  # fmt: skip
        return advice.moves[0].gain, advice.alerts[0].points_at_stake

    gain, _ = moves(None)
    bye_gain, _ = moves(10)
    assert bye_gain < gain

    def stake(bye: int | None) -> float:
        players = {
            "mine": LivePlayer("mine", "m", Position.RB, "KC", "Out", 0.0, 10.0, bye_week=bye)
        }
        advice = advise(
            week=8, roster_positions=["RB"], roster=["mine"], rostered=frozenset({"mine"}),
            players=players, budget_left=100, projections_at=None,
        )  # fmt: skip
        return advice.alerts[0].points_at_stake

    assert stake(10) < stake(None)


def test_a_week_8_trade_favours_the_player_whose_bye_is_past() -> None:
    past, to_come = _player("past", 6), _player("tocome", 10)
    traded = make_league(
        week=8,
        extra={"past": past, "tocome": to_come},
        rosters={"1": ("q1", "tocome"), "2": ("q2", "past"), "3": ("q3",), "4": ("q4",)},
    )
    result = analyze_trade(traded, "1", "2", ["tocome"], ["past"])
    points = PlayerPoints(traded)
    one_game = points.of("past") - points.of("tocome")
    assert 0.5 * 12.0 < one_game <= 12.0
    assert result.favoured.team_id == "1"
    assert result.sides[0].points_delta == pytest.approx(one_game)


def _snapshot() -> EspnWaiverSnapshot:
    return EspnWaiverSnapshot.model_validate(
        json.loads(SNAPSHOT.read_text(encoding="utf-8")) | {"period": 8}
    )


def test_an_espn_league_knows_every_later_bye() -> None:
    byes = _byes(9)
    plain = espn_trade_league(_snapshot(), AT)
    given = espn_trade_league(_snapshot(), AT, byes=byes)
    before, after = PlayerPoints(plain), PlayerPoints(given)
    checked = 0
    for pid, player in given.players.items():
        if player.team is None or not before.of(pid):
            continue
        bye = byes[player.team]
        assert player.bye_week == bye
        changed = [
            w
            for w, a, b in zip(before.weeks, after.weekly(pid), before.weekly(pid), strict=True)
            if a != b
        ]
        if player.per_game != plain.players[pid].per_game:
            # A total over the weeks left: with the bye still to come, more per game.
            assert player.per_game > plain.players[pid].per_game
            assert bye >= given.week
            continue
        assert changed == ([bye] if bye in before.weeks else [])
        checked += 1
    assert checked > 20
    # Waivers: same numbers, and this week's lineup is what it was.
    assert espn_advice(_snapshot(), AT, byes=byes).starters == espn_advice(_snapshot(), AT).starters


@pytest.mark.parametrize("league_type", [None, elimination.KNOCKOUT_TYPE])
def test_byes_reach_the_advice_in_either_kind_of_espn_league(
    monkeypatch: pytest.MonkeyPatch, league_type: int | None
) -> None:
    given: list[object] = []

    def advice(*args: object, **kwargs: object) -> object:
        given.append(args[-1])
        return espn_advice(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(elimination, "espn_advice", advice)
    byes = _byes()
    snapshot = _snapshot().model_copy(update={"league_type": league_type})
    elimination.league_advice(snapshot, AT, byes=byes)
    assert given == [byes]


def _defense(total: float) -> EspnSnapshotPlayer:
    return EspnSnapshotPlayer.model_validate(
        {
            "id": -16012,
            "fullName": "Chiefs D/ST",
            "defaultPositionId": 16,
            "proTeamId": 12,
            "seasonProjected": total,
        }
    )


@pytest.mark.parametrize(
    ("bye", "per_game"),
    [(10, 7.0), (8, 7.0), (6, 70 / 11), (None, 70 / 11)],
)
def test_a_total_over_the_weeks_left_is_not_charged_the_bye_twice(
    bye: int | None, per_game: float
) -> None:
    byes = None if bye is None else {"KC": bye}
    player = live_player(_defense(70.0), 8, byes=byes)
    assert player.team == "KC"
    assert player.per_game == pytest.approx(per_game)
    if bye is not None and bye >= 8:
        games = [week for week in range(8, 19) if not player.no_game(week, 8)]
        assert len(games) * player.per_game == pytest.approx(70.0)


class _Schedule:
    """A schedule with byes, where every team has or hasn't kicked off."""

    def __init__(self, byes: Mapping[str, int]) -> None:
        self.answer = byes
        self.at = AT

    def now(self) -> datetime:
        return self.at

    async def byes(self, season: int) -> Mapping[str, int]:
        return self.answer

    async def week(self, season: int, week: int) -> WeekLines:
        kickoff = AT + timedelta(days=1)
        return WeekLines({team: Game(None, None, True, kickoff) for team in NFL_TEAMS}, kickoff)


def _spy(monkeypatch: pytest.MonkeyPatch, module: object, name: str) -> list[object]:
    """The byes (the last argument) each call of ``module.name`` was given."""
    given: list[object] = []
    real = getattr(module, name)

    def spy(*args: object, **kwargs: object) -> object:
        given.append(args[-1])
        return real(*args, **kwargs)

    monkeypatch.setattr(module, name, spy)
    return given


def test_the_espn_routes_pass_the_byes_on(monkeypatch: pytest.MonkeyPatch) -> None:
    byes = _byes(9)
    advised = _spy(monkeypatch, elimination, "espn_advice")
    traded = _spy(monkeypatch, waiver_api, "espn_trade_league")
    lines = _Schedule(byes)
    route = "/api/v1/espn/leagues/11111111/waivers"
    with _api() as api:
        api.app.state.game_lines = lines  # type: ignore[attr-defined]
        sent = api.post(route, json=_snapshot().model_dump(mode="json", by_alias=True))
        assert sent.status_code == 200, sent.text
        assert (advised, traded) == ([byes], [byes])
        lines.at = AT + timedelta(days=2)  # kicked off: the kept answer is worked out again
        assert api.get(route).status_code == 200
    assert advised == [byes, byes]


def test_a_read_restored_after_a_restart_knows_later_byes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    byes = _byes(9)
    advised = _spy(monkeypatch, elimination, "espn_advice")
    app = create_app(Settings(environment="test"))
    app.state.game_lines = _Schedule(byes)
    copy = Copy(Kind.WAIVERS, "11111111", AT, _snapshot().model_dump_json(by_alias=True).encode())

    async def restore() -> None:
        (await waiver_api.restore_waivers(app, "me", copy, 0.0))()

    asyncio.run(restore())
    assert advised == [byes]
    kept = get_trade_store_of(app).get("me", "11111111")
    assert kept is not None
    assert all(p.bye_week == byes[p.team] for p in kept.players.values() if p.team)


def test_sleeper_advice_knows_later_byes_of_listed_and_unlisted_players(
    league: FakeSleeperAPI,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        weekly = request.url.path.rstrip("/").rsplit("/", 1)[-1] in {"15", "16"}
        rows = PROJECTED if weekly else [*PROJECTED, _row("w2", "WR", 170)]
        return httpx.Response(200, json=rows)

    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        league.router.get(url__startswith=f"{base}/projections/").mock(side_effect=answer)
    seen: dict[str, Any] = {}
    real = advise

    def spy(**kwargs: Any) -> Any:
        seen.update(kwargs)
        return real(**kwargs)

    monkeypatch.setattr("ontheclock.waivers.service.advise", spy)
    with _api() as api:
        api.app.state.game_lines = _Schedule({"KC": 17})  # type: ignore[attr-defined]
        response = api.get(ROUTE, params={"user": "me_user"})
        assert response.status_code == 200, response.text
    for name in ("players", "unlisted"):
        assert seen[name]["w2"].bye_week == 17, name
    assert seen["players"]["q1"].bye_week == 17


def test_a_sleeper_league_read_for_trades_knows_later_byes(league: FakeSleeperAPI) -> None:  # noqa: F811
    byes = _byes()
    other = next(t for t, week in byes.items() if week == 11)
    byes[other], byes["KC"] = byes["KC"], 11  # every player in the fake league is KC
    lines = _lines(_schedule(byes))
    league.responses[f"/league/{LEAGUE}/users"] = []
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 9}
    with _api() as api:
        api.app.state.game_lines = lines  # type: ignore[attr-defined]
        response = api.get(
            f"/api/v1/sleeper/leagues/{LEAGUE}/trade-league", params={"user": "me_user"}
        )
        assert response.status_code == 200, response.text
        with_bye = response.json()
        assert api.get(ROUTE, params={"user": "me_user"}).status_code == 200
    with _api() as api:
        response = api.get(
            f"/api/v1/sleeper/leagues/{LEAGUE}/trade-league", params={"user": "me_user"}
        )
        plain = response.json()
    assert with_bye["week"] == 9
    assert _points(with_bye)
    assert all(value < _points(plain)[pid] for pid, value in _points(with_bye).items() if value)


def _points(body: dict[str, object]) -> dict[str, float]:
    return {p["playerId"]: p["rosPoints"] for team in body["teams"] for p in team["players"]}  # type: ignore[attr-defined]


def test_the_guillotine_guillotine_bids_get_the_byes(monkeypatch: pytest.MonkeyPatch) -> None:
    given = _spy(monkeypatch, elimination, "guillotine_bids")
    byes = _byes()
    snapshot = _snapshot().model_copy(update={"league_type": elimination.KNOCKOUT_TYPE})
    elimination.league_advice(snapshot, AT, byes=byes)
    assert given == [byes]
