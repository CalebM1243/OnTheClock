"""One NFL game's two clubs (issue #2198). Every player and number is made up."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.projections import league_table, result_points
from ontheclock.api import nfl_box
from ontheclock.backtest.scoring import league_scoring
from ontheclock.lineups import box
from ontheclock.lineups.game_clock import GameClock
from ontheclock.lineups.stat_lines import StatLines
from ontheclock.waivers.espn import EspnSnapshotPlayer
from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _api
from tests.unit.test_nfl_games import _Schedule
from tests.unit.test_trades_api import LEAGUE, league

__all__ = ["league"]  # the Sleeper fixture, used by name

PPR = league_table(league_scoring(1.0))


def _row(pid: str, position: str, team: str = "PHI", /, **stats: float) -> dict[str, Any]:
    return {
        "player_id": pid,
        "team": team,
        "category": "stat",
        "player": {"first_name": "Player", "last_name": pid, "position": position},
        "stats": stats,
    }


ROWS = [
    _row("qb", "QB", pass_att=30, pass_cmp=20, pass_yd=250, pass_td=2, rush_att=3, pts_std=18),
    _row("rb", "RB", rush_att=15, rush_yd=80, rec=2, rec_yd=10, rec_tgt=3, pts_std=9),
    _row("back2", "RB", rush_att=2, rush_yd=5, rec=5, rec_yd=60, rec_tgt=5, pts_std=6.5),
    _row("wr", "WR", rec=7, rec_yd=92, rec_td=1, rec_tgt=9, pts_std=15.2),
    _row("k", "K", fga=2, fgm=2, xpa=1, xpm=1, pts_std=7),
    _row("PHI", "DEF", pts_allow=10, sack=3, pts_std=11),
    _row("idle", "WR", pts_std=0),
    _row("other", "WR", "TB", rec=1, rec_yd=4, rec_tgt=1),
    _row("elsewhere", "WR", "DAL", rec=9, rec_yd=99, rec_tgt=9, pts_std=9.9),
]


def _groups(groups: tuple[box.BoxGroup, ...]) -> dict[str, list[str]]:
    return {g.key: [p.player_id for p in g.players] for g in groups}


def test_each_player_is_listed_once_by_what_he_did_most() -> None:
    groups = box.played(box.stat_rows(ROWS), "PHI", PPR)
    assert _groups(groups) == {
        "passing": ["qb"],
        "rushing": ["rb"],
        "receiving": ["wr", "back2"],
        "kicking": ["k"],
        "defense": ["PHI"],
    }


def test_the_points_are_the_ones_the_player_view_counts() -> None:
    rows = box.stat_rows(ROWS)
    wr = next(r for r in rows if r.player_id == "wr")
    (player,) = [p for g in box.played(rows, "PHI", PPR) for p in g.players if p.player_id == "wr"]
    assert player.points == pytest.approx(result_points(wr, PPR))
    assert player.points == pytest.approx(22.2)
    assert player.line == "7 rec (9 tgt), 92 yds, 1 TD"


def test_a_player_without_a_fantasy_number_still_has_his_name() -> None:
    (group,) = box.played(box.stat_rows(ROWS), "TB", PPR)
    assert (group.players[0].name, group.players[0].points) == ("Player other", None)


def test_a_row_that_cannot_be_read_costs_only_itself() -> None:
    rows = box.stat_rows([{"player_id": ""}, {"player_id": "x", "stats": {}}, ROWS[0]])
    assert [r.player_id for r in rows] == ["x", "qb"]
    assert _groups(box.played(rows, "PHI", PPR)) == {"passing": ["qb"]}


def test_before_kickoff_the_likely_starters_of_a_club_with_their_points() -> None:
    projected = [
        {**_row(f"wr{n}", "WR", pts_std=n, rec=2), "category": "proj"} for n in range(1, 6)
    ] + [
        {**_row("qb", "QB", pts_std=17), "category": "proj"},
        {**_row("qb2", "QB", pts_std=2), "category": "proj"},
        {**_row("none", "RB"), "category": "proj"},
    ]
    (group,) = box.expected(box.stat_rows(projected), "PHI", PPR)
    assert group.key == "starters"
    assert [p.player_id for p in group.players] == ["qb", "wr5", "wr4", "wr3"]
    assert all(p.line is None for p in group.players)
    assert box.expected(box.stat_rows(projected), "TB", PPR) == ()


GAME = {
    "away_team": "PHI",
    "home_team": "TB",
    "date_time": "2026-11-08T18:00:00+00:00",
    "away_score": 17,
    "home_score": 10,
    "is_in_progress": True,
    "quarter": "3",
    "quarter_num": 3,
    "time_remaining": "04:12",
}
LATER = {"away_team": "GB", "home_team": "CHI", "date_time": "2026-11-09T01:00:00+00:00"}


class _Projections(nfl_box.Projections):
    def __init__(self, rows: list[dict[str, Any]] | None) -> None:
        super().__init__()
        self._rows = None if rows is None else box.stat_rows(rows)

    async def week(self, request: object, season: int, week: int) -> Any:
        return self._rows


def _ask(
    path: str = "9/TB",
    *,
    game: dict[str, Any] = GAME,
    stats: list[dict[str, Any]] | Exception | None = None,
    projected: list[dict[str, Any]] | None = None,
    **params: str,
) -> tuple[int, dict[str, Any]]:
    async def scores(season: int, week: int) -> object:
        return [{"status": "in_game", "metadata": game}, {"status": "pre_game", "metadata": LATER}]

    async def week_stats(season: int, week: int) -> object:
        if isinstance(stats, Exception):
            raise stats
        return ROWS if stats is None else stats

    with _api() as api:
        api.app.state.game_clock = GameClock(scores)  # type: ignore[attr-defined]
        api.app.state.game_lines = _Schedule()  # type: ignore[attr-defined]
        api.app.state.stat_lines = StatLines(week_stats)  # type: ignore[attr-defined]
        api.app.state.box_projections = _Projections(projected)  # type: ignore[attr-defined]
        response = api.get(f"/api/v1/nfl/games/{path}", params=params)
    body: dict[str, Any] = response.json()
    return response.status_code, body


def _points(body: dict[str, Any], club: int, player: str) -> float | None:
    for group in body["clubs"][club]["groups"]:
        for one in group["players"]:
            if one["name"] == f"Player {player}":
                return float(one["points"])
    raise AssertionError(player)


def test_a_game_that_is_on(league: FakeSleeperAPI) -> None:
    status, body = _ask()
    assert status == 200, body
    assert (body["week"], body["kind"], body["read"], body["scoring"]) == (9, "played", True, "ppr")
    assert [c["team"] for c in body["clubs"]] == ["PHI", "TB"]
    assert (body["game"]["awayScore"], body["game"]["time"]) == (17, "Q3 4:12")
    assert (body["previous"], body["following"]) == (None, "CHI")
    assert body["asOf"] is not None
    assert _points(body, 0, "wr") == pytest.approx(22.2)


def test_the_next_game_has_the_one_before_it(league: FakeSleeperAPI) -> None:
    status, body = _ask("9/chi", projected=[])
    assert (status, body["previous"], body["following"], body["kind"]) == (
        200,
        "TB",
        None,
        "expected",
    )


def test_the_league_chosen_sets_the_points(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}"] = {
        **league.responses[f"/league/{LEAGUE}"],
        "scoring_settings": {"rec": 0.0, "rec_yd": 0.1, "rec_td": 6.0},
    }
    status, body = _ask(platform="sleeper", league=LEAGUE)
    assert (status, body["scoring"]) == (200, "league")
    assert _points(body, 0, "wr") == pytest.approx(15.2)


@pytest.mark.parametrize("answer", [None, {"scoring_settings": None}])
def test_a_league_without_scoring_gets_the_plain_one(
    league: FakeSleeperAPI, answer: object
) -> None:
    league.responses[f"/league/{LEAGUE}"] = answer
    status, body = _ask(platform="sleeper", league=LEAGUE)
    assert (status, body["scoring"]) == (200, "ppr")


def test_stats_that_cannot_be_read_are_said(league: FakeSleeperAPI) -> None:
    status, body = _ask(stats=OSError("down"))
    assert (status, body["read"], body["clubs"][0]["groups"]) == (200, False, [])


def test_projections_that_cannot_be_read_are_said(league: FakeSleeperAPI) -> None:
    status, body = _ask(game={**GAME, "is_in_progress": False}, projected=None)
    assert (status, body["kind"], body["read"], body["asOf"]) == (200, "expected", False, None)


def test_a_postponed_game_has_no_players(league: FakeSleeperAPI) -> None:
    status, body = _ask(game={**GAME, "is_in_progress": False, "canceled": True})
    assert (status, body["kind"], [c["groups"] for c in body["clubs"]]) == (200, "none", [[], []])


@pytest.mark.parametrize(
    ("path", "status"), [("9/DAL", 404), ("9/XYZ", 404), ("19/TB", 422), ("9/TBXX", 422)]
)
def test_a_game_that_does_not_exist(league: FakeSleeperAPI, path: str, status: int) -> None:
    assert _ask(path)[0] == status


def test_an_espn_league_names_its_own_players_by_its_ids(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Index:
        def by_espn_id(self, espn_id: int) -> Any:
            return SimpleNamespace(player_id="wr") if espn_id == 77 else None

        def by_name(self, *_: object) -> None:
            return None

    class _Players:
        async def index(self) -> _Index:
            return _Index()

    snapshot = SimpleNamespace(
        players=[EspnSnapshotPlayer(id=77, full_name="Player wr", default_position_id=3)],
        scoring_items=[],
    )

    async def kept(request: object, league_id: str) -> tuple[None, object]:
        return None, snapshot

    async def run(request: Any, league_id: str) -> Any:
        request.app.state.advice = SimpleNamespace(players=_Players())
        return await original(request, league_id)

    original = nfl_box._espn_scoring
    monkeypatch.setattr(nfl_box, "_espn_kept", kept)
    monkeypatch.setattr(nfl_box, "_espn_scoring", run)
    status, body = _ask(platform="espn", league="1")
    assert (status, body["scoring"]) == (200, "ppr")
    ids = {p["name"]: p["playerId"] for g in body["clubs"][0]["groups"] for p in g["players"]}
    assert (ids["Player wr"], ids["Player qb"]) == ("77", "")


def test_an_espn_league_that_was_never_read_opens_nobody(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def kept(request: object, league_id: str) -> tuple[None, None]:
        raise HTTPException(404, "not read")

    monkeypatch.setattr(nfl_box, "_espn_kept", kept)
    status, body = _ask(platform="espn", league="1")
    assert (status, body["scoring"]) == (200, "ppr")
    assert {p["playerId"] for g in body["clubs"][0]["groups"] for p in g["players"]} == {""}


async def test_projections_that_cannot_be_read_are_none_and_asked_again() -> None:
    answers: list[Any] = [AdapterError("down"), []]

    async def week(season: str, number: int) -> Any:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    service = SimpleNamespace(client=SimpleNamespace(get_week_projections=week))
    request: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(waivers=service)))
    held = nfl_box.Projections()
    assert await held.week(request, 2026, 3) is None
    assert await held.week(request, 2026, 3) == []
    assert await held.week(request, 2026, 3) == []  # kept: nothing is left to answer it
