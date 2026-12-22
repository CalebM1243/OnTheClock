"""Byes beyond next week on the live pages, from the season's schedule (#505)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import httpx
import pytest

from ontheclock.adapters.espn.mapping import PRO_TEAMS, defense_team, nfl_team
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
from ontheclock.waivers.espn import EspnWaiverSnapshot, espn_advice
from ontheclock.waivers.live import LiveKnowledge, LiveOutlook, LivePlayer, advise, with_byes
from ontheclock.waivers.live_form import form_outlook, form_stats
from ontheclock.waivers.matchup import GameLines, parse_byes
from tests.conftest import FakeSleeperAPI
from tests.trade_helpers import make_league
from tests.unit.test_api_waivers import LEAGUE, ROUTE, _api, league  # noqa: F401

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
    given = espn_trade_league(_snapshot(), AT, byes)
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

    def advice(*args: object) -> object:
        given.append(args[-1])
        return espn_advice(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(elimination, "espn_advice", advice)
    byes = _byes()
    snapshot = _snapshot().model_copy(update={"league_type": league_type})
    elimination.league_advice(snapshot, AT, byes=byes)
    assert given == [byes]


def test_a_read_restored_after_a_restart_knows_later_byes() -> None:
    byes = _byes(9)

    class Lines:
        async def byes(self, season: int) -> Mapping[str, int]:
            return byes

    app = create_app(Settings(environment="test"))
    app.state.game_lines = Lines()
    copy = Copy(Kind.WAIVERS, "11111111", AT, _snapshot().model_dump_json(by_alias=True).encode())

    async def restore() -> None:
        (await waiver_api.restore_waivers(app, "me", copy, 0.0))()

    asyncio.run(restore())
    kept = get_trade_store_of(app).get("me", "11111111")
    assert kept is not None
    assert all(p.bye_week == byes[p.team] for p in kept.players.values() if p.team)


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
