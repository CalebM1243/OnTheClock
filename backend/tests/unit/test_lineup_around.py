"""The league's other games beside the lineup ("Around the league", issue #1428)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.lineups.around import (
    Around,
    EspnWeekUpload,
    around_league,
    espn_games,
    sleeper_games,
)
from ontheclock.lineups.league import LineupTeam, LineupWeek, WeekGames, WeekTeam
from ontheclock.waivers.matchup import WeekLines
from tests.conftest import FakeSleeperAPI
from tests.unit.test_league_copies import (
    ROUTES,
    _snapshot,
    accounts,  # noqa: F401
    server,
)
from tests.unit.test_lineup_api import AT, _api, _espn
from tests.unit.test_lineup_live import (
    AFTER,
    GAMES,
    SUNDAY_1,
    SUNDAY_4,
    THURSDAY,
    _games,
    _Lines,
    _player,
)
from tests.unit.test_trades_api import LEAGUE, ROUTE, league
from tests.unit.test_waiver_espn import LEAGUE as ESPN_LEAGUE

__all__ = ["league"]  # the Sleeper fixture, used by name

ROSTERS = [{"roster_id": n, "owner_id": str(n)} for n in range(1, 6)]
USERS = [
    {"user_id": "1", "display_name": "secret_one", "metadata": {"team_name": "Mine"}},
    {"user_id": "2", "display_name": "secret_two", "metadata": {}},
    {"user_id": "3", "display_name": "secret_three", "metadata": {"team_name": "Threes"}},
]


def _entry(n: int, pair: int | None, points: Any = 10.0, **extra: Any) -> dict[str, Any]:
    return {"roster_id": n, "matchup_id": pair, "points": points, "starters": ["a", "0"], **extra}


def _said(found: WeekGames | None) -> tuple[list[tuple[str, str]], list[str], list[str]]:
    assert found is not None
    return (
        [(a.name, b.name) for a, b in found.games],
        [t.name for t in found.ranked],
        [t.name for t in found.idle],
    )


def test_sleeper_pairs_by_matchup_and_never_shows_an_account_name() -> None:
    matchups = [_entry(1, 2), _entry(2, 1), _entry(3, 1), _entry(4, 2), _entry(5, None)]
    found = sleeper_games(matchups, ROSTERS, USERS)
    assert _said(found) == ([("Team 2", "Threes"), ("Mine", "Team 4")], [], ["Team 5"])
    assert "secret" not in repr(found)


def test_a_bye_and_a_broken_pairing_have_no_game() -> None:
    matchups = [_entry(1, 1), _entry(2, 1), _entry(3, 1), _entry(4, 7), _entry(5, None)]
    assert _said(sleeper_games(matchups, ROSTERS, USERS)) == (
        [],
        [],
        ["Team 5", "Mine", "Team 2", "Threes", "Team 4"],
    )


@pytest.mark.parametrize(
    "matchups",
    [None, {"oops": 1}, [], ["x", None], [_entry(99, 1)], [{"roster_id": True}]],
)
def test_nothing_is_made_of_what_does_not_read(matchups: object) -> None:
    assert sleeper_games(matchups, ROSTERS, USERS) is None
    assert sleeper_games([_entry(1, 1)], {"oops": 1}, None) is None


@pytest.mark.parametrize(
    ("entry", "points"),
    [
        (_entry(1, 1, 88.4), 88.4),
        (_entry(1, 1, 88.4, custom_points=90), 90.0),
        (_entry(1, 1, None), None),
        (_entry(1, 1, "88"), None),
        (_entry(1, 1, True), None),
        (_entry(1, 1, float("nan")), None),
        (_entry(1, 1, 10**400), None),
    ],
)
def test_a_team_s_score(entry: dict[str, Any], points: float | None) -> None:
    found = sleeper_games([entry], ROSTERS, USERS)
    assert found is not None
    assert found.idle[0].points == points


def test_a_guillotine_league_ranks_the_teams_still_in() -> None:
    matchups = [_entry(1, 1), _entry(2, 1), _entry(3, 2)]
    found = sleeper_games(matchups, ROSTERS, USERS, alive={"1", "3"})
    assert _said(found) == ([], ["Mine", "Threes"], [])


# ----------------------------------------------------------------------------- the week


def _team(n: str, points: float | None, *starters: str) -> WeekTeam:
    return WeekTeam(n, f"T{n}", points, starters)


def _around(found: WeekGames | None, now: datetime, lines: WeekLines | None = GAMES) -> Any:
    players = [_player("thu", "THU", 9.0), _player("ear", "EAR", 9.0), _player("lat", "LAT", 9.0)]
    players += [_player("bye", "NOT", 9.0), _player("zero", "LAT", 0.0)]
    week = LineupWeek(
        week=9, seats=(), players={p.player_id: p for p in players},
        mine=LineupTeam("1", "Mine", (), ()), opponent=None, around=found,
    )  # fmt: skip
    return around_league(week, lines, now)


PAIRS = WeekGames(
    games=(
        (_team("2", 50.0, "thu", "ear"), _team("3", 40.125, "lat", "bye", "zero", "0")),
        (_team("4", 1.0, "nobody"), _team("1", 2.0, "ear", "lat")),
    ),
    idle=(_team("5", 3.0),),
)


def test_my_game_leads_and_players_left_follow_the_clock() -> None:
    found = _around(PAIRS, SUNDAY_4)
    assert isinstance(found, Around)
    assert [[(t.team_id, t.points, t.left) for t in g] for g in found.games] == [
        [("1", 2.0, 2), ("4", 1.0, None)],  # a player we don't know: left isn't known
        [("2", 50.0, 1), ("3", 40.12, 1)],
    ]
    assert (found.idle, found.as_of) == (("T5",), None)
    over = _around(PAIRS, AFTER)
    assert [t.left for g in over.games for t in g] == [0, None, 0, 0]


def test_nothing_before_the_first_kickoff_or_without_a_schedule() -> None:
    assert _around(PAIRS, THURSDAY - timedelta(minutes=1)) is None
    assert _around(PAIRS, THURSDAY) is not None
    assert _around(PAIRS, SUNDAY_1, None) is None
    assert _around(None, SUNDAY_1) is None


def test_scores_read_before_the_first_kickoff_say_nothing() -> None:
    early = WeekGames(games=PAIRS.games, read_at=THURSDAY - timedelta(hours=1))
    assert _around(early, SUNDAY_4) is None
    later = WeekGames(games=PAIRS.games, read_at=SUNDAY_1 - timedelta(hours=1))
    found = _around(later, AFTER)
    assert found.as_of == later.read_at
    assert found.games[0][0].left == 2  # as old as the scores


def test_my_game_alone_is_not_the_league() -> None:
    assert _around(WeekGames(games=PAIRS.games[1:]), SUNDAY_1) is None


def test_ranked_teams_go_by_score_with_unknown_ones_last() -> None:
    ranked = (_team("1", None), _team("2", 5.0), _team("3", 70.0), _team("4", 0.0))
    found = _around(WeekGames(ranked=ranked), SUNDAY_1)
    assert [t.team_id for t in found.ranked] == ["3", "2", "4", "1"]


# ----------------------------------------------------------------------------- ESPN


def _espn_raw(**extra: Any) -> dict[str, Any]:
    raw = _espn(actuals=True)
    raw["teams"] += [
        {"id": 7, "name": "Sevens", "players": [10], "starters": [10]},
        {"id": 8, "name": " ", "players": []},
    ]
    for player in raw["players"]:
        player["actual"] = 6.5
    return raw | extra


def _espn_said(**extra: Any) -> Any:
    snapshot = EspnWeekUpload.model_validate(_espn_raw(**extra))
    return _said(espn_games(snapshot, AT))


def test_espn_s_games_come_from_what_the_extension_sent() -> None:
    assert _espn_said(games=[[7, 8], [3, 5]]) == (
        [("Sevens", "Team 8"), ("Team 3", "Team 5")],
        [],
        [],
    )
    assert _espn_said(games=[[3, 5]]) == ([("Team 3", "Team 5")], [], ["Sevens", "Team 8"])


def test_an_older_extension_gives_my_game_and_the_others_ranked() -> None:
    assert _espn_said() == ([("Team 3", "Team 5")], ["Sevens", "Team 8"], [])
    _, ranked, _ = _espn_said(opponentTeamId=None)
    assert len(ranked) == 4


def test_odd_espn_games_are_left_out() -> None:
    games, _, idle = _espn_said(games=[[3, 3], [3, 99], [3, 5], [5, 7]])
    assert (games, idle) == ([("Team 3", "Team 5")], ["Sevens", "Team 8"])
    assert espn_games(EspnWeekUpload.model_validate(_espn_raw(actuals=False)), AT) is None


def test_espn_scores_are_the_starters_and_unknown_without_them() -> None:
    found = espn_games(EspnWeekUpload.model_validate(_espn_raw()), AT)
    assert found is not None
    assert [(t.name, t.points) for t in found.ranked] == [("Sevens", 6.5), ("Team 8", None)]
    assert found.read_at == AT


# ----------------------------------------------------------------------------- the routes


def _four(league: FakeSleeperAPI, **change: Any) -> None:
    rosters = f"/league/{LEAGUE}/rosters"
    more: list[dict[str, Any]] = [
        {"roster_id": n, "owner_id": str(n), "players": []} for n in (3, 4)
    ]
    league.responses[rosters] = [*league.responses[rosters], *more]
    league.responses[f"/league/{LEAGUE}"]["settings"] |= change
    league.responses[f"/league/{LEAGUE}/matchups/9"] = [
        _entry(3, 1, 71.0, starters=[]),
        _entry(4, 1, 64.5, starters=[]),
        _entry(1, 2, 31.5, starters=["q1", "r1", "w1", "0"],
               players_points={"q1": 21.5, "r1": 3.0, "w1": 7.0}),
        _entry(2, 2, 11.0, starters=["q2", "r2", "0", "0"], players_points={"q2": 10.0, "r2": 1.0}),
    ]  # fmt: skip


def _lineup(league: FakeSleeperAPI, now: datetime) -> tuple[Any, int]:
    teams = {t: THURSDAY for t in ("KC", "BUF", "SF", "DAL", "PHI", "MIA")}
    with _api() as api:
        api.app.state.game_lines = _Lines(_games(**teams), now)  # type: ignore[attr-defined]
        response = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert response.status_code == 200, response.text
    reads = [c for c in league.router.calls if "/matchups/" in str(c.request.url)]
    return response.json(), len(reads)


def test_the_lineup_brings_the_league_s_scores_with_no_read_of_its_own(
    league: FakeSleeperAPI,
) -> None:
    _four(league)
    body, reads = _lineup(league, AFTER)
    assert reads == 1
    around = body["around"]
    assert [[g[k]["name"] for k in ("first", "second")] for g in around["games"]] == [
        ["Mine", "Team 2"],
        ["Team 3", "Team 4"],
    ]
    mine, theirs = around["games"][0]["first"], around["games"][0]["second"]
    assert (mine["points"], mine["left"]) == (body["live"]["points"], body["live"]["left"])
    assert theirs["points"] == body["live"]["opponentPoints"]
    assert (around["ranked"], around["idle"], around["asOf"]) == ([], [], None)
    assert "Them" not in json.dumps(around)


def test_the_lineup_says_nothing_of_the_league_before_the_first_kickoff(
    league: FakeSleeperAPI,
) -> None:
    _four(league)
    body, _ = _lineup(league, THURSDAY - timedelta(hours=1))
    assert "around" not in body


def test_a_sleeper_guillotine_league_is_ranked(league: FakeSleeperAPI) -> None:
    _four(league, type=3)
    body, _ = _lineup(league, AFTER)
    around = body["around"]
    assert around["games"] == []
    assert [t["points"] for t in around["ranked"]] == sorted(
        (t["points"] for t in around["ranked"]), reverse=True
    )
    assert "Mine" in [t["name"] for t in around["ranked"]]


def test_the_espn_lineup_says_when_its_scores_were_read() -> None:
    raw = _espn_raw(games=[[7, 8], [3, 5]])
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    with _api() as api:
        assert api.post(f"{route}/waivers", content=json.dumps(raw)).status_code == 200
        now = datetime.now().astimezone()
        api.app.state.game_lines = _Lines(  # type: ignore[attr-defined]
            _games(KC=now - timedelta(hours=2)), now
        )
        body = api.get(f"{route}/lineup").json()
        other = api.get("/api/v1/espn/leagues/424242/lineup")
    assert body["around"]["games"][0]["first"]["teamId"] == "3"
    assert [t["name"] for t in body["around"]["games"][1].values()] == ["Sevens", "Team 8"]
    assert body["around"]["asOf"] is not None
    assert other.status_code == 404


class _SeasonLines(_Lines):
    """With the byes a restored league asks for."""

    async def byes(self, season: int) -> dict[str, int]:
        return {}


def test_the_espn_games_are_still_there_after_a_restart(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake, raw = accounts["jake"], _snapshot("waivers")
    ids = [team["id"] for team in raw["teams"]]
    raw["games"] = [[a, b] for a, b in zip(ids[::2], ids[1::2], strict=True)]
    now = datetime.now().astimezone()
    lines = _SeasonLines(_games(KC=now - timedelta(hours=2)), now)
    said = []
    for first in (True, False):
        with server(tmp_path) as api:
            api.app.state.game_lines = lines  # type: ignore[attr-defined]
            if first:
                sent = api.post(ROUTES + "waivers", json=raw, headers=jake)
                assert sent.status_code == 200, sent.text
            said.append(api.get(ROUTES + "lineup", headers=jake).json()["around"]["games"])
    assert len(said[0]) == len(ids) // 2
    assert said[1] == said[0]
