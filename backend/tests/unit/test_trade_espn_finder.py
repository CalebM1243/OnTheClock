"""Trade ideas on ESPN leagues (docs/TRADES.md, "Trade ideas on ESPN leagues"): half
ESPN's values, half the form estimate. Every league and number here is made up, except
the route test on the real ESPN league fixture, where Sleeper is the made-up part."""

from __future__ import annotations

import json
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.adapters.espn.mapping import POSITIONS, PRO_TEAMS, defense_team
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.adapters.sleeper.client import DEFAULT_WEEKLY_PROJECTIONS_URL as WEEKLY_URL
from ontheclock.api import trades as trades_api
from ontheclock.api import waivers as waivers_api
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from ontheclock.trades import espn_finder, finder
from ontheclock.trades.analysis import SideResult, trade_sides
from ontheclock.trades.espn import espn_trade_league
from ontheclock.trades.espn_finder import (
    UNMATCHED,
    EspnValue,
    Matches,
    espn_finder_league,
    espn_ideas,
    match_players,
    scoring_of,
)
from ontheclock.trades.finder import Idea, find_trades
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.points import PlayerPoints
from ontheclock.trades.sleeper import TradeService
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.knowledge import Knowledge, Outlook
from ontheclock.waivers.live import LiveKnowledge, LivePlayer
from ontheclock.waivers.live_form import LiveForm
from ontheclock.waivers.matchup import WeekLines
from tests.conftest import FakeSleeperAPI
from tests.unit.test_trade_finder import _any_model, season_league, season_stats

REAL = json.loads(
    (Path(__file__).parent.parent / "fixtures/espn/league/snapshots/waivers.json").read_text(
        encoding="utf-8"
    )
)
AT = datetime(2026, 11, 1, tzinfo=UTC)
ESPN_LEAGUE = "424242"
ROUTE = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"


def _snapshot(**changes: Any) -> dict[str, Any]:
    """The real league, moved back to a week with games left and no deadline."""
    base = {**REAL, "period": 9}
    base.pop("tradeDeadline", None)
    return base | changes


# ------------------------------------------------------------------- the values


class _Fixed:
    """An outlook that gives every player ``points`` a game."""

    def __init__(self, points: float) -> None:
        self.points = points

    def per_game(self, player_id: str, week: int) -> float:
        return self.points

    def expected(self, player_id: str, week: int) -> float:
        return self.points

    def outlook(self, player_id: str, week: int, now: int) -> float:
        return self.points


def _value(players: dict[str, LivePlayer], projected: set[str]) -> EspnValue:
    stats, _ = season_stats(4)
    form = LiveForm(9, Knowledge(stats), players)
    return EspnValue(form, _Fixed(10.0), frozenset(projected))


def _player(pid: str, position: str, per_game: float, injury: str | None = None) -> LivePlayer:
    return LivePlayer(pid, pid, Position(position), "AAA", injury, per_game, per_game)


def test_a_skill_player_is_half_espn_and_half_form() -> None:
    value = _value({"RB1": _player("RB1", "RB", 20.0)}, {"RB1"})
    assert value.per_game("RB1", 9) == pytest.approx(15.0)


@pytest.mark.parametrize("position", ["K", "DEF"])
def test_kickers_and_defenses_keep_espns_number(position: str) -> None:
    value = _value({"x": _player("x", position, 7.0)}, {"x"})
    assert value.per_game("x", 9) == 7.0


def test_without_an_espn_projection_the_form_estimate_stands() -> None:
    value = _value({"RB1": _player("RB1", "RB", 0.0)}, set())
    assert value.per_game("RB1", 9) == 10.0
    value = _value({"RB1": _player("RB1", "RB", 0.0)}, {"RB1"})
    assert value.per_game("RB1", 9) == 5.0  # ESPN projects 0, which counts


def test_an_unmatched_player_counts_at_espns_number() -> None:
    pid = UNMATCHED + "77"
    value = _value({pid: _player(pid, "RB", 8.0)}, {pid})
    assert value.per_game(pid, 9) == 8.0
    assert value.per_game("nobody", 9) == 0.0
    assert value.expected("nobody", 9) == 0.0


def test_the_chance_to_play_follows_espns_status() -> None:
    players = {
        "new1": _player("new1", "RB", 20.0),
        "new2": _player("new2", "RB", 20.0, "Out"),
        "new3": _player("new3", "RB", 20.0, "Questionable"),
    }
    value = _value(players, set(players))
    assert value.expected("new2", 9) == 0.0
    assert 0 < value.expected("new3", 9) < value.expected("new1", 9)
    later = value.outlook("new2", 10, 9)  # the return table, not zero for the season
    assert 0 < later < value.outlook("new1", 10, 9)


def test_a_bye_is_worth_nothing() -> None:
    value = _value({"RB1": replace(_player("RB1", "RB", 20.0), bye_week=11)}, {"RB1"})
    assert value.outlook("RB1", 11, 9) == 0.0
    assert value.outlook("RB1", 12, 9) > 0


# ------------------------------------------------------------------- the league


def _made_up() -> tuple[TradeLeague, Matches, Outlook]:
    """:func:`season_league` as if it were ESPN's: same ids, ESPN valuing everyone at
    twice the made-up form level."""
    league, stats = season_league()
    players = {
        p: replace(x, per_game=2 * stats.preseason[p], this_week=2 * stats.preseason[p])
        for p, x in league.players.items()
    }
    espn = replace(league, players=players, outlook=None)
    matches = Matches({p: p for p in players}, frozenset(players))
    board = LiveForm(espn.week, Knowledge(stats), league.players)
    return espn, matches, board


def test_the_look_alike_board_reads_form_and_the_value_reads_half_and_half() -> None:
    espn, matches, board = _made_up()
    found = espn_finder_league(espn, matches, board, {})
    made = found.league
    points = PlayerPoints(made)
    table = finder._table(made, points, Lineups(points), found.board)
    some = "RB1"
    assert table.board.per_game[table.ids.index(some)] == pytest.approx(
        board.per_game(some, made.week)
    )
    assert made.outlook is not None
    wanted = 0.5 * espn.players[some].per_game + 0.5 * board.per_game(some, made.week)
    assert made.outlook.per_game(some, made.week) == pytest.approx(wanted)


def test_an_unmatched_player_is_in_no_idea() -> None:
    league, _ = season_league()
    before = find_trades(league, "1", model=_any_model())
    assert before
    named = frozenset(p for i in before for p in (*i.gives, *i.gets))
    after = find_trades(league, "1", model=_any_model(), untradeable=named)
    assert after
    for idea in after:
        assert named.isdisjoint((*idea.gives, *idea.gets, *idea.sides[0].dropped))


def test_without_the_season_stats_there_are_no_ideas() -> None:
    espn, matches, _ = _made_up()
    found = espn_finder_league(espn, matches, LiveKnowledge(espn.week, espn.players), {})
    assert found.league.outlook is None
    why = finder.unavailable(found.league, found.board)
    assert why is not None
    assert "stats" in why


def test_a_passed_deadline_and_an_early_week_say_so() -> None:
    espn, _, _ = _made_up()
    assert finder.blocked(espn) is None
    gone = replace(espn, deadline_at=datetime.now(UTC) - timedelta(minutes=1))
    assert finder.blocked(gone) == "The trade deadline has passed."
    assert finder.hidden(gone)
    open_still = replace(espn, deadline_at=datetime.now(UTC) + timedelta(days=1))
    assert finder.blocked(open_still) is None
    early = finder.blocked(replace(espn, week=3))
    assert early is not None
    assert "week 4" in early


def test_ids_go_to_the_finder_and_come_back() -> None:
    snapshot = EspnWaiverSnapshot.model_validate(_snapshot())
    index = SleeperIndex.from_payload(_player_list(snapshot, unmatched=1))
    matches = match_players(snapshot, index)
    assert len(matches.ids) == len(snapshot.players)
    assert sum(p.startswith(UNMATCHED) for p in matches.ids.values()) == 1
    defense = next(p for p in snapshot.players if defense_team(p.id))
    assert matches.finder(str(defense.id)) == defense_team(defense.id)
    assert matches.finder("999999999") == UNMATCHED + "999999999"

    league = espn_trade_league(snapshot, AT)
    me = league.teams[0]
    mine, theirs = matches.finder(me.players[0]), matches.finder(league.teams[1].players[0])
    ideas = [
        Idea(
            "2",
            "Them",
            (
                _side("1", (mine,), (theirs,)),
                _side("2", (theirs,), (mine,)),
            ),
            6,
        )
    ]
    [back] = espn_ideas(ideas, matches)
    assert back.gives == (me.players[0],)
    assert back.gets == (league.teams[1].players[0],)


def _side(team: str, gives: tuple[str, ...], gets: tuple[str, ...]) -> SideResult:
    return SideResult(
        team_id=team,
        label=team,
        gives=gives,
        gets=gets,
        dropped=(),
        points_given=0,
        points_got=0,
        lineup_before=0,
        lineup_after=0,
    )


def test_the_scoring_is_read_from_the_rules() -> None:
    snapshot = EspnWaiverSnapshot.model_validate(_snapshot())
    scoring = scoring_of(snapshot)
    assert scoring is not None
    assert scoring["pass_td"] > 0
    assert scoring_of(EspnWaiverSnapshot.model_validate(_snapshot(scoringItems=None))) is None


# ------------------------------------------------------------------- the route


def _sid(n: int) -> str:
    return str(100_000 + n)


def _player_list(snapshot: EspnWaiverSnapshot, *, unmatched: int = 0) -> dict[str, Any]:
    """A Sleeper player list naming the snapshot's players but the last ``unmatched``."""
    named = [p for p in snapshot.players if not defense_team(p.id)]
    found = named[: len(named) - unmatched]
    out = {
        _sid(n): {
            "player_id": _sid(n),
            "full_name": p.full_name,
            "position": POSITIONS[p.default_position_id].value,
            "team": PRO_TEAMS.get(p.pro_team_id or 0),
            "espn_id": p.id,
        }
        for n, p in enumerate(found)
    }
    filler = {
        f"f{i}": {"player_id": f"f{i}", "full_name": f"Filler {i}", "position": "WR"}
        for i in range(2100)
    }
    return out | filler


def _rows(snapshot: EspnWaiverSnapshot, week: int | None) -> list[dict[str, Any]]:
    """Made-up Sleeper rows: each player scores about what ESPN projects for him."""
    rows: list[dict[str, Any]] = []
    named = [p for p in snapshot.players if not defense_team(p.id)]
    ids = [(_sid(n), p) for n, p in enumerate(named)]
    ids += [(str(defense_team(p.id)), p) for p in snapshot.players if defense_team(p.id)]
    for sid, p in ids:
        position = POSITIONS[p.default_position_id].value
        points = max(1.0, (p.season_per_game or 4.0) + (week or 0) % 3 - 1)
        rows.append(
            {
                "player_id": sid,
                "week": week,
                "stats": {
                    "gp": 1,
                    "pts_std": points,
                    "rush_yd": points * 5,
                    "rec_yd": points * 3,
                    "rec": points / 4,
                    "adp_ppr": 1 + len(rows),
                },
                "player": {
                    "first_name": "P",
                    "last_name": sid,
                    "position": position,
                    "team": PRO_TEAMS.get(p.pro_team_id or 0) or "KC",
                },
            }
        )
    return rows


@pytest.fixture
def sleeper(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    snapshot = EspnWaiverSnapshot.model_validate(_snapshot())
    fake_sleeper.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 9}
    fake_sleeper.responses["/players/nfl"] = _player_list(snapshot, unmatched=2)

    def projections(request: httpx.Request) -> httpx.Response:
        tail = request.url.path.rsplit("/", 1)[-1]
        week = int(tail) if len(tail) <= 2 else None
        return httpx.Response(200, json=_rows(snapshot, week))

    def stats(request: httpx.Request) -> httpx.Response:
        if "/stats/nfl/2026/" in request.url.path and "/stats/nfl" in fake_sleeper.broken:
            return httpx.Response(500)
        return httpx.Response(200, json=_rows(snapshot, int(request.url.path.rsplit("/", 1)[-1])))

    for base in (DEFAULT_PROJECTIONS_URL, WEEKLY_URL):
        fake_sleeper.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=projections
        )
    fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/stats/").mock(
        side_effect=stats
    )
    return fake_sleeper


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def _ask(api: TestClient, snapshot: dict[str, Any], team: str = "4") -> Any:
    posted = api.post(f"{ROUTE}/waivers", json=snapshot)
    assert posted.status_code == 200, posted.text
    return api.post(f"{ROUTE}/trade-ideas", json={"team": team})


def test_ideas_for_the_real_league_come_quickly(sleeper: FakeSleeperAPI) -> None:
    snapshot = _snapshot()
    with _api() as api:
        started = time.monotonic()
        answer = _ask(api, snapshot)
        took = time.monotonic() - started
        assert answer.status_code == 200, answer.text
        body = answer.json()
        assert took < 10, f"{took:.1f} s"
        assert body["unavailable"] is None
        assert body["hidden"] is False
        ids = {str(p["id"]) for p in snapshot["players"]}
        assert body["ideas"]
        for idea in body["ideas"]:
            assert {p["playerId"] for p in idea["gives"] + idea["gets"]} <= ids
        again = api.post(f"{ROUTE}/trade-ideas", json={"team": "4"})
        assert again.json() == body


def test_a_position_and_players_to_keep_narrow_the_ideas(sleeper: FakeSleeperAPI) -> None:
    snapshot = _snapshot()
    with _api() as api:
        usual = _ask(api, snapshot).json()["ideas"]
        kept = [p["playerId"] for p in usual[0]["gives"]]
        route = f"{ROUTE}/trade-ideas"
        body = api.post(route, json={"team": "4", "wants": "RB", "keep": kept}).json()
        for idea in body["ideas"]:
            assert "RB" in {p["position"] for p in idea["gets"]}
            assert not set(kept) & {p["playerId"] for p in idea["gives"]}
        assert api.post(route, json={"team": "4", "wants": "K"}).status_code == 422
        assert api.post(route, json={"team": "4", "keep": ["1"] * 6}).status_code == 422


def test_the_leagues_scoring_reaches_the_form_estimate(
    sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[np.ndarray] = []

    def found(
        league: TradeLeague,
        team: str,
        *,
        until: float,
        board: Outlook,
        untradeable: frozenset[str],
    ) -> list[Idea]:
        points = PlayerPoints(league)
        seen.append(finder._table(league, points, Lineups(points), board).board.per_game)
        return []

    monkeypatch.setattr(trades_api, "find_trades", found)
    richer = [
        item | {"points": item["points"] * 3} if item["statId"] == 24 else item
        for item in REAL["scoringItems"]  # 24: rushing yards
    ]
    assert richer != REAL["scoringItems"]
    with _api() as api:
        assert _ask(api, _snapshot()).json()["unavailable"] is None
        assert _ask(api, _snapshot(scoringItems=richer)).json()["unavailable"] is None
    first, second = seen
    assert second.sum() > first.sum()


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        ({"scoringItems": None}, "newest extension"),
        ({"period": 3}, "start in week 4"),
        ({"tradeDeadline": 1_000_000_000_000}, "deadline has passed"),
    ],
)
def test_why_there_are_no_ideas(
    sleeper: FakeSleeperAPI, changes: dict[str, Any], says: str
) -> None:
    with _api() as api:
        body = _ask(api, _snapshot(**changes)).json()
    assert body["ideas"] == []
    assert says in body["unavailable"]


def test_stats_that_cannot_be_read_are_never_replaced_by_espns_numbers(
    sleeper: FakeSleeperAPI,
) -> None:
    sleeper.broken["/stats/nfl"] = 500
    with _api() as api:
        body = _ask(api, _snapshot()).json()
    assert body["ideas"] == []
    assert "game stats" in body["unavailable"]


def test_without_the_player_list_it_says_so(sleeper: FakeSleeperAPI) -> None:
    sleeper.broken["/players/nfl"] = 500
    with _api() as api:
        body = _ask(api, _snapshot()).json()
    assert "player list" in body["unavailable"]


def test_a_league_of_another_week_or_season_is_refused(sleeper: FakeSleeperAPI) -> None:
    sleeper.responses["/state/nfl"] = {"season": "2027", "season_type": "regular", "week": 9}
    with _api() as api:
        assert _ask(api, _snapshot()).status_code == 409


def test_bad_requests(sleeper: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.post(f"{ROUTE}/trade-ideas", json={"team": "4"}).status_code == 404
        assert _ask(api, _snapshot(), team="99").status_code == 422
        assert api.post(f"{ROUTE}/trade-ideas", json={"team": "x"}).status_code == 422


# ------------------------------------------------------------- the glue, pinned


def test_the_finders_league_carries_everything_over() -> None:
    espn, matches, board = _made_up()
    first = espn.teams[0]
    ir = first.players[0]
    unmatched = first.players[1]
    espn = replace(espn, teams=(replace(first, reserve=(ir,)), *espn.teams[1:]))
    ids = {p: UNMATCHED + p if p == unmatched else p for p in matches.ids}
    assert isinstance(board, LiveForm)
    board = replace(board, playing=frozenset({"AAA"}))
    found = espn_finder_league(espn, Matches(ids, matches.projected), board, {"RB1": 3.0})
    assert found.league.free == espn.free
    assert found.league.free
    assert found.league.teams[0].reserve == (ir,)
    assert found.league.adp == {"RB1": 3.0}
    assert found.untradeable == {UNMATCHED + unmatched}
    assert isinstance(found.league.outlook, EspnValue)
    assert found.league.outlook.chance.playing == frozenset({"AAA"})


def test_a_rostered_player_the_snapshot_does_not_describe() -> None:
    espn, matches, board = _made_up()
    first = espn.teams[0]
    espn = replace(
        espn, teams=(replace(first, players=(*first.players, "9000000")), *espn.teams[1:])
    )
    found = espn_finder_league(espn, matches, board, {})
    ghost = UNMATCHED + "9000000"
    assert ghost in found.untradeable
    side = replace(_side("1", (), ()), dropped=(ghost,))
    [back] = espn_ideas([Idea("2", "Them", (side, _side("2", (), ())), 6)], matches)
    assert back.sides[0].dropped == ("9000000",)


def test_drops_are_turned_back_into_espns_ids() -> None:
    matches = Matches({"11": "a", "12": "b"}, frozenset())
    mine = replace(_side("1", ("a",), ()), dropped=("b",))
    theirs = replace(_side("2", (), ("a",)), dropped=("a",))
    [back] = espn_ideas([Idea("2", "Them", (mine, theirs), 6)], matches)
    assert back.sides[0].dropped == ("12",)
    assert back.sides[1].dropped == ("11",)


@pytest.mark.parametrize("whose", ["mine", "theirs"])
def test_nobody_untradeable_moves_either_way(whose: str) -> None:
    league, _ = season_league()
    teams = [t for t in league.teams if (t.team_id == "1") == (whose == "mine")]
    named = frozenset(p for t in teams for p in t.players)
    assert find_trades(league, "1", model=_any_model(), untradeable=named) == []


def test_an_idea_that_drops_an_untradeable_player_is_left_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    league, _ = season_league()
    real = trade_sides

    def dropping(*args: Any) -> tuple[SideResult, SideResult]:
        mine, theirs = real(*args)
        return replace(mine, dropped=("ghost",)), theirs

    monkeypatch.setattr(finder, "trade_sides", dropping)
    assert find_trades(league, "1", model=_any_model())
    assert find_trades(league, "1", model=_any_model(), untradeable=frozenset({"ghost"})) == []


class _ByWeek(_Fixed):
    def per_game(self, player_id: str, week: int) -> float:
        return float(week)


def test_values_are_as_known_now_and_an_unmatched_player_takes_the_larger_number() -> None:
    pid = UNMATCHED + "7"
    players = {
        pid: replace(_player(pid, "RB", 8.0), this_week=11.0),
        "new1": _player("new1", "RB", 0.0),
        "new2": _player("new2", "RB", 0.0, "Questionable"),
    }
    value = replace(_value(players, set()), form=_ByWeek(0.0))
    assert value.per_game(pid, 9) == 11.0
    assert value.outlook("new2", 9, 9) == value.expected("new2", 9)  # this week's tag
    assert value.expected("new2", 9) != value.chance.later_chance("new2", 9, 9) * 9
    later = value.chance.later_chance("new1", 12, 9)
    assert value.outlook("new1", 12, 9) == pytest.approx(later * 9)


def _named_teams() -> dict[str, Any]:
    teams = [{**t, "name": f"Club {t['id']}"} for t in REAL["teams"]]
    return _snapshot(teams=teams)


def test_ideas_and_the_trades_tab_give_a_team_the_same_name(sleeper: FakeSleeperAPI) -> None:
    """Ideas are worked out from a copy of the read that keeps no names."""
    with _api() as api:
        answer = _ask(api, _named_teams())
        assert answer.status_code == 200, answer.text
        ideas = answer.json()["ideas"]
        assert ideas
        assert [i["label"] for i in ideas] == [f"Club {i['teamId']}" for i in ideas]
        teams = api.get(f"{ROUTE}/trade-league").json()["teams"]
        assert {i["teamId"]: i["label"] for i in ideas}.items() <= {
            t["teamId"]: t["label"] for t in teams
        }.items()
    with _api() as api:
        plain = _ask(api, _snapshot()).json()["ideas"]
    # Only the names differ: the same trades, points and drops.
    assert [i | {"label": ""} for i in ideas] == [i | {"label": ""} for i in plain]


def test_two_espn_players_on_one_sleeper_player_and_who_is_projected() -> None:
    raw = _snapshot()
    snapshot = EspnWaiverSnapshot.model_validate(raw)
    named = next(p for p in snapshot.players if not defense_team(p.id))
    twin = named.model_copy(
        update={"id": 888888, "season_projected": None, "season_per_game": None}
    )
    listed = SleeperIndex.from_payload(_player_list(snapshot))  # the twin isn't on it
    snapshot = snapshot.model_copy(update={"players": [*snapshot.players, twin]})
    matches = match_players(snapshot, listed)
    assert matches.finder(str(twin.id)) == UNMATCHED + "888888"
    assert not matches.finder(str(named.id)).startswith(UNMATCHED)
    assert matches.finder(str(named.id)) in matches.projected
    assert matches.finder("888888") not in matches.projected


WEEKS_GAMES = WeekLines({}, datetime(2026, 9, 1, tzinfo=UTC))


class _Byes:
    async def week(self, season: int, week: int) -> WeekLines:
        return WEEKS_GAMES

    async def byes(self, season: int) -> dict[str, int]:
        return {"KC": 10}


def test_the_route_passes_on_news_byes_and_the_account(
    sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    real = espn_trade_league

    def watched(*args: Any, **kwargs: Any) -> TradeLeague:
        seen.append((args, kwargs))
        return real(*args, **kwargs)

    monkeypatch.setattr(trades_api, "as_trade_league", watched)
    monkeypatch.setattr(trades_api, "get_game_lines", lambda _: _Byes())
    for module in (trades_api, waivers_api):
        monkeypatch.setattr(module, "_caller_key", lambda _: "someone")
    with _api() as api:
        assert _ask(api, _snapshot()).json()["ideas"]
        [key] = api.app.state.trade_ideas  # type: ignore[attr-defined]
    assert key[0] == "someone"  # one person's kept ideas are never another's
    [((_, _, statuses, byes), named)] = seen
    assert statuses is not None
    assert byes == {"KC": 10}
    assert set(named) == {"games", "sleeper"}
    assert named["games"] is WEEKS_GAMES


def test_ideas_made_without_sleepers_numbers_go_once_they_are_in(sleeper: FakeSleeperAPI) -> None:
    with _api() as api:
        assert _ask(api, _snapshot()).json()["ideas"]
        store = waivers_api.get_espn_store_of(api.app)  # type: ignore[arg-type]
        (leagues,) = store._by_caller.values()
        [(league_id, kept)] = leagues.items()
        assert not kept.inputs.sleeper
        numbers = {p.id: 30.0 for p in kept.snapshot.players} if kept.snapshot else {}
        leagues[league_id] = replace(kept, inputs=replace(kept.inputs, sleeper=numbers))
        assert api.post(f"{ROUTE}/trade-ideas", json={"team": "4"}).status_code == 200
        assert len(api.app.state.trade_ideas) == 2  # type: ignore[attr-defined]


@pytest.mark.parametrize(("slots", "superflex"), [({}, False), ({"7": 1}, True)])
def test_a_superflex_league_reads_superflex_adp(
    sleeper: FakeSleeperAPI,
    monkeypatch: pytest.MonkeyPatch,
    slots: dict[str, int],
    superflex: bool,
) -> None:
    seen: list[bool] = []
    real = TradeService.board

    async def watched(self: TradeService, *args: Any, **kwargs: Any) -> Any:
        seen.append(kwargs["superflex"])
        return await real(self, *args, **kwargs)

    monkeypatch.setattr(TradeService, "board", watched)
    snapshot = _snapshot(lineupSlotCounts=REAL["lineupSlotCounts"] | slots)
    with _api() as api:
        assert _ask(api, snapshot).status_code == 200
    assert seen == [superflex]


def test_a_week_the_nfl_has_not_reached_is_refused(sleeper: FakeSleeperAPI) -> None:
    with _api() as api:
        assert _ask(api, _snapshot(period=10)).status_code == 409


def test_a_marked_idea_is_skipped_on_an_espn_league_by_espns_own_ids(
    sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    """The marks hold ESPN's player ids; the finder works on its own, so they are
    turned over before it skips them."""
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        headers = {"Authorization": f"Bearer {store.create('jake')[1]}"}
    settings = Settings(
        environment="production",
        accounts_db=path,
        admin_token="a" * 40,  # type: ignore[arg-type]
        data_key="d" * 43,  # type: ignore[arg-type]
        api_requests_per_minute=100_000,
    )
    with TestClient(create_app(settings)) as api:
        posted = api.post(f"{ROUTE}/waivers", json=_snapshot(), headers=headers)
        assert posted.status_code == 200, posted.text
        first = api.post(f"{ROUTE}/trade-ideas", json={"team": "4"}, headers=headers).json()
        assert first["offers"] == {"available": True, "offers": []}
        top = first["ideas"][0]
        mark = {
            "teamId": top["teamId"],
            "label": top["label"],
            "gives": [p["playerId"] for p in top["gives"]],
            "gets": [p["playerId"] for p in top["gets"]],
            "week": first["week"],
            "yourWeekly": top["yourWeekly"],
            "theirWeekly": top["theirWeekly"],
            "status": "refused",
        }
        assert api.put(f"{ROUTE}/trade-offers", json=mark, headers=headers).status_code == 200
        after = api.post(f"{ROUTE}/trade-ideas", json={"team": "4"}, headers=headers).json()
        seen = [
            (sorted(p["playerId"] for p in i["gives"]), sorted(p["playerId"] for p in i["gets"]))
            for i in after["ideas"]
        ]
        assert (sorted(mark["gives"]), sorted(mark["gets"])) not in seen
        [offer] = after["offers"]["offers"]
        assert offer["status"] == "refused"
        assert [p["playerId"] for p in offer["gives"]] == mark["gives"]
        listed = api.get(f"{ROUTE}/trade-offers", params={"team": "4"}, headers=headers).json()
        assert listed["offers"][0]["id"] == offer["id"]


def test_the_offers_come_with_the_answer_when_an_espn_league_has_no_ideas(
    sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        headers = {"Authorization": f"Bearer {store.create('jake')[1]}"}
    settings = Settings(
        environment="production",
        accounts_db=path,
        admin_token="a" * 40,  # type: ignore[arg-type]
        data_key="d" * 43,  # type: ignore[arg-type]
        api_requests_per_minute=100_000,
    )
    mark = {
        "teamId": "2", "label": "Them", "gives": ["1"], "gets": ["2"], "week": 9,
        "yourWeekly": 1.0, "theirWeekly": -1.0, "status": "offered",
    }  # fmt: skip
    with TestClient(create_app(settings)) as api:
        posted = api.post(f"{ROUTE}/waivers", json=_snapshot(scoringItems=None), headers=headers)
        assert posted.status_code == 200, posted.text
        assert api.put(f"{ROUTE}/trade-offers", json=mark, headers=headers).status_code == 200
        body = api.post(f"{ROUTE}/trade-ideas", json={"team": "4"}, headers=headers).json()
    assert body["ideas"] == []
    assert "newest extension" in body["unavailable"]
    assert [o["status"] for o in body["offers"]["offers"]] == ["offered"]


def test_a_named_player_on_an_espn_league_is_named_by_espns_own_id(
    sleeper: FakeSleeperAPI,
) -> None:
    snapshot = _snapshot()
    with _api() as api:
        first = _ask(api, snapshot).json()
        top = first["ideas"][0]
        wanted, offered = top["gets"][0]["playerId"], top["gives"][0]["playerId"]
        got = api.post(f"{ROUTE}/trade-ideas", json={"team": "4", "get": wanted}).json()
        assert got["ideas"]
        for idea in got["ideas"]:
            assert wanted in [p["playerId"] for p in idea["gets"]]
        gave = api.post(f"{ROUTE}/trade-ideas", json={"team": "4", "give": offered}).json()
        assert gave["ideas"]
        for idea in gave["ideas"]:
            assert offered in [p["playerId"] for p in idea["gives"]]
        own = api.post(f"{ROUTE}/trade-ideas", json={"team": "4", "get": offered})
        assert own.status_code == 422
        both = {"team": "4", "get": wanted, "give": offered}
        assert api.post(f"{ROUTE}/trade-ideas", json=both).status_code == 422


def test_a_named_player_espn_cannot_match_gets_a_plain_message(
    sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = espn_finder.match_players
    lost: list[str] = []

    def without(snapshot: Any, index: Any) -> Any:
        made = real(snapshot, index)
        ids = {k: v for k, v in made.ids.items() if k not in lost}
        return replace(made, ids=ids)

    monkeypatch.setattr(trades_api, "match_players", without)
    with _api() as api:
        top = _ask(api, _snapshot()).json()["ideas"][0]
        wanted = top["gets"][0]["playerId"]
        lost.append(wanted)
        body = api.post(f"{ROUTE}/trade-ideas", json={"team": "4", "get": wanted}).json()
    assert body["ideas"] == []
    assert "couldn't be matched" in body["unavailable"]
