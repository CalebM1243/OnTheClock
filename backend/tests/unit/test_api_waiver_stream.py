"""The stream on the waiver routes: Sleeper and ESPN, apart from the helper's moves."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.api.waivers import streamed
from ontheclock.domain.enums import Position
from ontheclock.waivers.live import LiveAdvice, LiveMove, LivePlayer, StreamPool, Trending, advise
from ontheclock.waivers.matchup import Game, WeekLines
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import (  # noqa: F401
    LEAGUE,
    PROJECTED,
    ROUTE,
    _api,
    _row,
    _timed,
    league,
)

SUNDAY = datetime(2026, 12, 20, 18, 0, tzinfo=UTC)


class Lines:
    """Stands in for :class:`~ontheclock.waivers.matchup.GameLines`."""

    def __init__(self, week: WeekLines | None) -> None:
        self.answer = week
        self.asked: list[tuple[int, int]] = []

    def now(self) -> datetime:
        return SUNDAY - timedelta(days=2)

    async def byes(self, season: int) -> None:
        return None

    async def week(self, season: int, week: int) -> WeekLines | None:
        self.asked.append((season, week))
        return self.answer


WEEK = WeekLines(
    {"KC": Game(-10, 44, True, SUNDAY), "BUF": Game(10, 44, True, SUNDAY)},
    SUNDAY - timedelta(days=3),
)


def _defense(team: str) -> dict[str, Any]:
    return {**_row(team, "DEF", 7), "player": {"position": "DEF", "team": team}}


def _with_defenses(sleeper: FakeSleeperAPI, mine: list[str]) -> None:
    rows = [*PROJECTED, _defense("KC"), _defense("BUF")]
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        sleeper.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=rows)
        )
    info = sleeper.responses[f"/league/{LEAGUE}"]
    info["roster_positions"] = [*info["roster_positions"], "DEF"]
    rosters = sleeper.responses[f"/league/{LEAGUE}/rosters"]
    rosters[0]["players"] = [*rosters[0]["players"], *mine]


def _get(api: TestClient, lines: Lines) -> dict[str, Any]:
    api.app.state.game_lines = lines  # type: ignore[attr-defined]
    response = api.get(ROUTE, params={"user": "me_user"})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_a_better_free_defense_is_suggested_apart_from_the_moves(league: FakeSleeperAPI) -> None:  # noqa: F811
    _with_defenses(league, ["KC"])
    lines = Lines(WEEK)
    with _api() as api:
        body = _get(api, lines)
        [stream] = body["streams"]
        without = _get(api, Lines(None))
    assert set(lines.asked) == {(2026, 14), (2026, 15)}  # last week's for who is on waivers
    assert (stream["add"]["playerId"], stream["drop"]["playerId"]) == ("BUF", "KC")
    assert stream["current"]["playerId"] == "KC"
    assert stream["addPoints"] > stream["currentPoints"] + 1
    assert stream["bid"] == 0
    assert body["linesAt"] == "2026-12-17T18:00:00Z"
    # The helper's own moves are the same with and without the stream.
    assert without["streams"] == []
    assert without["linesAt"] is None
    assert body["moves"] == without["moves"]
    assert body["starters"] == without["starters"]


def test_a_defense_another_team_holds_is_never_offered(league: FakeSleeperAPI) -> None:  # noqa: F811
    _with_defenses(league, ["KC"])
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[1]["players"] = [*rosters[1]["players"], "BUF"]
    with _api() as api:
        body = _get(api, Lines(WEEK))
    assert body["streams"] == []
    assert body["linesAt"] is not None


def test_a_league_without_the_spots_streams_nothing(league: FakeSleeperAPI) -> None:  # noqa: F811
    lines = Lines(WEEK)
    with _api() as api:
        body = _get(api, lines)
    assert set(lines.asked) == {(2026, 14), (2026, 15)}  # read for the kickoffs
    assert body["streams"] == []
    assert body["linesAt"] is None


def test_an_espn_league_gets_it_when_sent_and_when_shown() -> None:
    def player(pid: int, position: int, team: int) -> dict[str, Any]:
        return {"id": pid, "fullName": f"P{pid}", "defaultPositionId": position,
                "proTeamId": team, "projected": 8, "seasonProjected": 100}  # fmt: skip

    # ESPN's defense ids are -16000 less the pro team (12 is KC, 2 is BUF); 5 is a kicker.
    snapshot = {
        "season": 2026, "period": 15, "teamId": 1,
        "lineupSlotCounts": {"16": 1, "17": 1, "20": 2},
        "teams": [{"id": 1, "players": [-16012, 11]}, {"id": 2, "players": []}],
        "players": [player(-16012, 16, 12), player(-16002, 16, 2),
                    player(11, 5, 12), player(22, 5, 2)],
    }  # fmt: skip
    with _api() as api:
        api.app.state.game_lines = Lines(WEEK)  # type: ignore[attr-defined]
        sent = api.post("/api/v1/espn/leagues/77/waivers", json=snapshot)
        shown = api.get("/api/v1/espn/leagues/77/waivers")
    assert sent.status_code == 200, sent.text
    for body in (sent.json(), shown.json()):
        [stream] = body["streams"]  # the better free kicker is left alone
        assert (stream["add"]["playerId"], stream["drop"]["playerId"]) == ("-16002", "-16012")
        assert stream["bid"] is None


def test_a_sleeper_defense_on_bye_is_still_known(league: FakeSleeperAPI) -> None:  # noqa: F811
    _with_defenses(league, ["NYG"])
    # NYG has no row this week (its bye); only the season projections list it.
    # No free running back, so no move of the helper's drops the defense first.
    others = [r for r in PROJECTED if r["player_id"] != "fa"]
    this_week = [*others, _defense("KC"), _defense("BUF")]
    season = [*this_week, _defense("NYG")]

    def answer(request: httpx.Request) -> httpx.Response:
        weekly = request.url.path.endswith("/15") or request.url.path.endswith("/16")
        return httpx.Response(200, json=this_week if weekly else season)

    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        league.router.get(url__startswith=f"{base}/projections/").mock(side_effect=answer)
    with _api() as api:
        [stream] = _get(api, Lines(WEEK))["streams"]
    assert (stream["current"]["playerId"], stream["currentPoints"]) == ("NYG", 0.0)
    assert stream["drop"]["playerId"] == "NYG"


def _player(pid: str) -> LivePlayer:
    return LivePlayer(pid, pid, Position.DEF, pid, None, 7.0, 7.0)


def _advice(*moves: LiveMove, season: int | None = 2026, full: bool = True) -> LiveAdvice:
    pool = StreamPool(1, full, (_player("KC"),), (_player("BUF"),))
    return LiveAdvice(15, (), (), moves, None, None, season=season, stream_pool=pool)


def test_in_the_final_week_the_betting_line_still_picks_the_defense() -> None:
    """MIA is projected 3.5 points above the team's KC, over the final week's floor for
    any other position; the line prefers BUF, and that is the one shown."""
    sides = {"KC": (-10, 4.0), "BUF": (10, 4.0), "MIA": (0, 7.5)}
    players = {
        "q1": LivePlayer("q1", "q1", Position.QB, "KC", None, 20.0, 20.0),
        **{t: LivePlayer(t, t, Position.DEF, t, None, p, p) for t, (_, p) in sides.items()},
    }
    week = WeekLines(
        {t: Game(line, 44, True, SUNDAY) for t, (line, _) in sides.items()},
        SUNDAY - timedelta(days=3),
    )
    advice = advise(
        week=17, roster_positions=["QB", "DEF"], roster=["q1", "KC"],
        rostered=frozenset(["q1", "KC"]), players=players, budget_left=None,
        projections_at=None, season=2026, season_end=17,
        trending=Trending({"MIA": 9}, None),
    )  # fmt: skip
    assert advice.moves == ()
    assert advice.trending[0].gain == 3.5
    assert not advice.trending[0].worth_claim
    [stream] = asyncio.run(streamed(advice, Lines(week))).streams  # type: ignore[arg-type]
    assert stream.add.player_id == "BUF"
    assert stream.drop is not None
    assert stream.drop.player_id == "KC"


def _answer(advice: LiveAdvice) -> Any:
    return asyncio.run(streamed(advice, Lines(WEEK)))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "move",
    [
        LiveMove(_player("BUF"), None, 12.0, None),
        LiveMove(_player("MIA"), _player("KC"), 12.0, None),
    ],
    ids=["same-add", "same-drop"],
)
def test_a_swap_that_clashes_with_a_move_is_left_out(move: LiveMove) -> None:
    assert _answer(_advice()).streams != []
    assert _answer(_advice(move)).streams == []


def test_without_a_season_nothing_is_streamed() -> None:
    out = _answer(_advice(season=None))
    assert out.streams == []
    assert out.lines_at is None


@pytest.mark.parametrize("full", [True, False])
def test_an_empty_spot_says_whether_someone_must_go(full: bool) -> None:
    advice = _advice(full=full)
    pool = StreamPool(1, full, (), (_player("BUF"),))
    [stream] = _answer(replace(advice, stream_pool=pool)).streams
    assert stream.drop is None
    assert stream.needs_drop is full


class Rested(Lines):
    """Kansas City's seed is settled."""

    def __init__(self) -> None:
        super().__init__(None)

    async def settled_clubs(self, season: int) -> frozenset[str]:
        return frozenset({"KC"})


@pytest.mark.parametrize(
    ("week", "lines"),
    [(18, ["The Chiefs' seed is settled: their starters may sit."]), (17, [])],
)
def test_week_18_says_whose_seed_is_settled(week: int, lines: list[str]) -> None:
    advice = replace(_advice(), week=week, roster=(_player("KC"), _player("BUF")))
    out = asyncio.run(streamed(advice, Rested()))  # type: ignore[arg-type]
    assert out.resting == lines


@pytest.mark.parametrize(("locked", "dropped"), [(False, "-16022"), (True, "-16012")])
def test_an_espn_defense_with_only_the_flag_is_not_the_one_dropped(
    locked: bool, dropped: str
) -> None:
    def player(pid: int, team: int, **more: Any) -> dict[str, Any]:
        return {"id": pid, "fullName": f"P{pid}", "defaultPositionId": 16,
                "proTeamId": team, "projected": 8, "seasonProjected": 100, **more}  # fmt: skip

    snapshot = {
        "season": 2026, "period": 15, "teamId": 1,
        "lineupSlotCounts": {"16": 1, "20": 1},
        "teams": [{"id": 1, "players": [-16012, -16022]}],
        "players": [player(-16012, 12), player(-16022, 22, rosterLocked=locked),
                    player(-16002, 2)],
    }  # fmt: skip
    with _api() as api:
        api.app.state.game_lines = Lines(WEEK)  # type: ignore[attr-defined]
        assert api.post("/api/v1/espn/leagues/78/waivers", json=snapshot).status_code == 200
        [stream] = api.get("/api/v1/espn/leagues/78/waivers").json()["streams"]
    assert stream["drop"]["playerId"] == dropped


@pytest.mark.parametrize(("locked", "hold"), [(False, ""), (True, "drops")])
def test_the_espn_tab_says_when_the_locks_are_why_there_is_no_move(locked: bool, hold: str) -> None:
    def player(pid: int, points: float, **more: Any) -> dict[str, Any]:
        return {"id": pid, "fullName": f"P{pid}", "defaultPositionId": 2, "proTeamId": 12,
                "projected": points, "seasonProjected": points * 10, **more}  # fmt: skip

    snapshot = {
        "season": 2026, "period": 4, "teamId": 1, "lineupSlotCounts": {"2": 1},
        "teams": [{"id": 1, "players": [1]}],
        "players": [player(1, 5, rosterLocked=locked), player(9, 40, status="FREEAGENT")],
    }  # fmt: skip
    with _api() as api:
        api.app.state.game_lines = Lines(WEEK)  # type: ignore[attr-defined]
        assert api.post("/api/v1/espn/leagues/79/waivers", json=snapshot).status_code == 200
        body = api.get("/api/v1/espn/leagues/79/waivers").json()
    assert body["lockHold"] == hold
    assert (body["moves"] == []) is locked


def test_the_week_before_the_opener_names_no_game_day_and_no_sunday(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    """Friday noon Eastern; the week's first game is the Sunday after next."""
    friday = datetime(2026, 12, 18, 17, 0, tzinfo=UTC)
    opener = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)
    later = WeekLines({"KC": Game(-3, 44, True, opener)}, friday)

    class Friday(Lines):
        def now(self) -> datetime:
            return friday

    with _api() as api:
        _timed(api, friday, [0.0])
        body = _get(api, Friday(later))
        assert body["newsWindow"] is None
        assert body["lookAgain"] is None
        # With no readable schedule the weekday decides, as before.
        body = _get(api, Friday(None))
        assert body["newsWindow"] == "game day"
        assert body["lookAgain"] is not None
