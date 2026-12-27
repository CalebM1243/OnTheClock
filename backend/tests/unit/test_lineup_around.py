"""The league's other games beside the lineup ("Around the league", issue #1428)."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.domain.enums import Position
from ontheclock.lineups.around import (
    Around,
    EspnWeekUpload,
    around_league,
    espn_games,
    sleeper_games,
)
from ontheclock.lineups.league import LONG_MATCHUP, LineupTeam, LineupWeek, WeekGames, WeekTeam
from ontheclock.lineups.live import Remaining
from ontheclock.lineups.odds import Spread, doubtful_spread, player_spread, win_chance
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


# ----------------------------------------------------------------------------- forecasts


def _told(found: Any) -> list[list[tuple[Any, Any]]]:
    return [[(t.projected, t.chance) for t in g] for g in found.games]


def test_each_other_game_says_where_it_is_headed_and_who_is_likelier_to_win() -> None:
    # Sunday's late games kick off: THU is over, EAR nearly (3% of 9 left), LAT has all 9.
    found = _around(PAIRS, SUNDAY_4)
    (mine, other), (two, three) = _told(found)
    assert (two[0], three[0]) == (50.3, 49.1)  # the man without a game adds nothing
    assert two[1] + three[1] == pytest.approx(1.0)
    assert 0.5 < two[1] < 0.7
    # A starter we don't rate counts as nothing left, as in my own game.
    assert (mine[0], other[0]) == (11.3, 1.0)
    assert mine[1] > 0.99


def test_a_game_that_is_over_is_settled_and_a_tie_is_even() -> None:
    assert _told(_around(PAIRS, AFTER)) == [
        [(2.0, 1.0), (1.0, 0.0)],
        [(50.0, 1.0), (40.1, 0.0)],
    ]
    level = WeekGames(games=((_team("2", 7.0), _team("3", 7.0)), PAIRS.games[1]))
    assert _told(_around(level, AFTER))[1] == [(7.0, 0.5), (7.0, 0.5)]


def test_the_forecast_is_as_old_as_the_scores_it_stands_on() -> None:
    read = WeekGames(games=PAIRS.games, read_at=SUNDAY_1 - timedelta(hours=1))
    fresh, stale = _around(PAIRS, AFTER), _around(read, AFTER)
    assert _told(fresh)[1][1] == (40.1, 0.0)
    assert _told(stale)[1][0][0] == 59.0  # EAR hadn't kicked off at the read
    assert _told(stale)[1][1][0] == 49.1


def test_many_players_left_use_the_bell_curve_and_few_each_player_s_own() -> None:
    names = [f"p{i}" for i in range(8)]
    players = {n: _player(n, "LAT", 10.0) for n in names}
    week = LineupWeek(
        week=9, seats=(), players=players, mine=LineupTeam("1", "Mine", (), ()), opponent=None,
        around=WeekGames(
            games=(
                (_team("2", 0.0, *names[:4]), _team("3", 12.0, *names[4:])),
                (_team("4", 30.0, "p0"), _team("5", 20.0, "p1", "p2")),
            )
        ),
    )  # fmt: skip
    found = around_league(week, GAMES, SUNDAY_1)
    assert found is not None
    many, few = _told(found)
    spread = Spread(40.0, 4 * player_spread(Position.WR, 10.0).variance)
    assert many[0] == (40.0, round(win_chance(spread, Spread(52.0, spread.variance)), 4))
    assert (few[0][0], few[1][0]) == (40.0, 40.0)
    assert 0.45 < few[0][1] < 0.55  # level on points, not on shape
    assert few[0][1] != 0.5
    assert few[0][1] + few[1][1] == pytest.approx(1.0)


def test_a_starter_who_cannot_play_or_is_in_doubt_counts_as_my_own_game_counts_him() -> None:
    out = replace(_player("out", "LAT", 9.0), injury="Out")
    doubt = replace(_player("doubt", "LAT", 10.0), share=0.6, plays=0.6)
    week = LineupWeek(
        week=9, seats=(), players={"out": out, "doubt": doubt, "ear": _player("ear", "EAR", 9.0)},
        mine=LineupTeam("1", "Mine", (), ()), opponent=None,
        around=WeekGames(
            games=((_team("2", 5.0, "out"), _team("3", 5.0, "doubt")), PAIRS.games[1])
        ),
    )  # fmt: skip
    found = around_league(week, GAMES, SUNDAY_1)
    assert found is not None
    left = doubtful_spread(Position.WR, 6.0, 0.6)  # the doubt stays in his curve
    own = Remaining().chance([], [(Position.WR, left)], 0.0)
    assert _told(found)[1] == [(5.0, round(own, 4)), (11.0, round(1.0 - own, 4))]


@pytest.mark.parametrize(
    "change",
    [{"best_ball": True}, {"no_odds": LONG_MATCHUP}],
)
def test_no_forecast_where_the_set_lineups_or_one_week_do_not_decide(change: Any) -> None:
    players = {"lat": _player("lat", "LAT", 9.0), "ear": _player("ear", "EAR", 9.0)}
    week = LineupWeek(
        week=9, seats=(), players=players, mine=LineupTeam("1", "Mine", (), ()),
        opponent=None, around=PAIRS, **change,
    )  # fmt: skip
    found = around_league(week, GAMES, SUNDAY_4)
    assert found is not None
    assert {t for g in _told(found) for t in g} == {(None, None)}


def test_no_forecast_without_a_score_or_a_lineup_and_none_for_ranked_teams() -> None:
    games = (
        (_team("2", None, "lat"), _team("3", 4.0, "lat")),
        (WeekTeam("4", "T4", 3.0, None), _team("5", 4.0, "lat")),
    )
    found = _around(WeekGames(games=games, ranked=(_team("6", 9.0, "lat"),)), SUNDAY_1)
    assert {t for g in _told(found) for t in g} == {(None, None)}
    assert (found.ranked[0].projected, found.ranked[0].chance) == (None, None)


def test_before_the_first_kickoff_the_games_have_forecasts_and_no_scores() -> None:
    early = _around(PAIRS, THURSDAY - timedelta(minutes=1))
    assert early.before
    assert early.ranked == ()
    assert early.idle == ("T5",)
    assert [[(t.team_id, t.points, t.left) for t in g] for g in early.games] == [
        [("1", None, None), ("4", None, None)],
        [("2", None, None), ("3", None, None)],
    ]
    # Whatever the platform sends as points so far (Sleeper: 0) plus every starter's week.
    assert [[t.projected for t in g] for g in early.games] == [[20.0, 1.0], [68.0, 49.1]]
    assert all(a.chance > 0.9 and a.chance + b.chance == pytest.approx(1.0) for a, b in early.games)
    assert not _around(PAIRS, THURSDAY).before


def test_before_the_first_kickoff_only_games_with_a_forecast_are_listed() -> None:
    at = THURSDAY - timedelta(hours=2)
    no_score = (_team("2", None, "lat"), _team("3", 0.0, "lat"))
    assert _around(WeekGames(games=(no_score, PAIRS.games[1])), at) is None  # my game alone
    assert _around(WeekGames(ranked=PAIRS.games[0]), at) is None  # nothing to rank yet
    found = _around(WeekGames(games=(no_score, *PAIRS.games)), at)
    assert [g[0].team_id for g in found.games] == ["1", "2"]


def test_nothing_without_a_schedule() -> None:
    assert _around(PAIRS, SUNDAY_1, None) is None
    assert _around(None, SUNDAY_1) is None


def test_scores_read_before_the_first_kickoff_say_nothing() -> None:
    early = WeekGames(games=PAIRS.games, read_at=THURSDAY - timedelta(hours=1))
    assert _around(early, SUNDAY_4) is None
    assert _around(early, THURSDAY - timedelta(minutes=5)).before  # still before it now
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
    # My game's forecast is the matchup card's; the other game is over, so it is settled.
    assert (mine["projected"], mine["chance"]) == (body["pointsSet"], body["oddsSet"])
    assert (theirs["projected"], theirs["chance"]) == (
        body["opponentPoints"],
        round(1.0 - body["oddsSet"], 4),
    )
    other = around["games"][1]
    assert [(t["projected"], t["chance"]) for t in other.values()] == [(71.0, 1.0), (64.5, 0.0)]
    assert (around["ranked"], around["idle"], around["asOf"]) == ([], [], None)
    assert "Them" not in json.dumps(around)


def test_before_the_first_kickoff_the_lineup_brings_the_league_s_forecasts(
    league: FakeSleeperAPI,
) -> None:
    _four(league)
    matchups = league.responses[f"/league/{LEAGUE}/matchups/9"]
    matchups[0] |= {"points": 0.0, "starters": ["q1"]}
    matchups[1] |= {"points": 0.0, "starters": ["q2"]}
    body, reads = _lineup(league, THURSDAY - timedelta(hours=1))
    assert reads == 1
    around = body["around"]
    assert around["before"] is True
    mine, other = around["games"]
    assert [t["name"] for t in other.values()] == ["Team 3", "Team 4"]
    assert {(t["points"], t["left"]) for g in around["games"] for t in g.values()} == {(None, None)}
    assert sum(t["chance"] for t in other.values()) == pytest.approx(1.0)
    assert all(t["projected"] > 0 for t in other.values())
    assert (mine["first"]["projected"], mine["first"]["chance"]) == (
        body["pointsSet"],
        body["oddsSet"],
    )


def test_a_guillotine_league_has_no_forecast_before_the_first_kickoff(
    league: FakeSleeperAPI,
) -> None:
    _four(league, type=3)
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
