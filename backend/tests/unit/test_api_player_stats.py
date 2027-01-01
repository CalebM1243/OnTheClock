"""The stats table (issue #2879), on the player view's made-up Sleeper league: sums by hand
over some weeks, the same points as the player view says, finished seasons, and the sums
on their own."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.domain.enums import Position
from ontheclock.seasons_past import build, leaders
from ontheclock.waivers.stat_table import SHOWN, Line, per_game, summed, table, weekly_rows
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import install
from tests.unit.test_api_player_view import _api, _view, _weeks
from tests.unit.test_past_seasons import _row, _season

ROUTE = "/api/v1/stats/players"


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    install(fake_sleeper)
    _weeks(fake_sleeper)
    return fake_sleeper


def _named(api: TestClient) -> None:
    listed = {
        "fa": SleeperPlayer("fa", "Theo Theirs", Position.RB, "KC"),
        "q1": SleeperPlayer("q1", "Quin One", Position.QB, "KC"),
        "theirs": SleeperPlayer("theirs", "Bo Buffalo", Position.RB, "BUF"),
    }
    api.app.state.sleeper_players = SimpleNamespace(positions=lambda: listed)  # type: ignore[attr-defined]


def _get(api: TestClient, status: int = 200, **query: Any) -> dict[str, Any]:
    response = api.get(ROUTE, params=query)
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    return body


def _by_id(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {p["playerId"]: p for p in body["players"]}


def test_three_weeks_add_up_by_hand(league: FakeSleeperAPI) -> None:
    with _api() as api:
        _named(api)
        body = _get(api, **{"from": 4, "to": 6})
    fa = _by_id(body)["fa"]
    # Weeks 4 and 6 of 10 catches each; his team is off in week 5.
    assert (fa["games"], fa["points"], fa["catches"]) == (2, 20.0, 20)
    assert (body["source"], body["firstWeek"], body["endWeek"], body["latestWeek"]) == (
        "weeks", 4, 6, 10,
    )  # fmt: skip
    # What no row says is not 0.
    assert (fa["passYards"], fa["snaps"], fa["nearGoal"]) == (None, None, None)


def test_the_whole_season_is_what_the_player_view_says(league: FakeSleeperAPI) -> None:
    with _api() as api:
        _named(api)
        body = _get(api)
        view = _view(api, "fa")
    fa = _by_id(body)["fa"]
    assert (fa["games"], fa["points"]) == (view["season"]["games"], view["season"]["points"])
    assert [p["playerId"] for p in body["players"]] == ["theirs", "fa", "q1"]


def test_a_week_not_played_yet_is_the_latest(league: FakeSleeperAPI) -> None:
    with _api() as api:
        _named(api)
        body = _get(api, **{"from": 15, "to": 18})
    assert (body["firstWeek"], body["endWeek"]) == (10, 10)


def test_after_the_season_every_week_counts(league: FakeSleeperAPI) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "post", "week": 1}
    with _api() as api:
        _named(api)
        body = _get(api)
        view = _view(api, "fa")  # the read before it must not stop the next page's
    assert body["source"] == "weeks"
    assert (body["latestWeek"], body["endWeek"]) == (18, 18)
    fa = _by_id(body)["fa"]
    assert (fa["games"], fa["points"]) == (view["season"]["games"], view["season"]["points"])


def test_a_game_average_leaves_out_who_played_too_little(league: FakeSleeperAPI) -> None:
    with _api() as api:
        _named(api)
        body = _get(api, per="game")
        whole = _get(api)
    assert _by_id(body)["fa"]["points"] == 10.0
    assert _by_id(body)["fa"]["catches"] == 10.0
    assert body["hidden"] == 0
    assert _by_id(whole)["fa"]["catches"] == 80


def test_a_position_shows_that_position_only(league: FakeSleeperAPI) -> None:
    with _api() as api:
        _named(api)
        assert [p["playerId"] for p in _get(api, position="QB")["players"]] == ["q1"]


def test_before_week_one_is_over_it_shows_the_season_before(league: FakeSleeperAPI) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "off", "week": 1}
    with _api() as api:
        _named(api)
        api.app.state.past_seasons._held = {  # type: ignore[attr-defined]
            2025: _season(2025, _row("fa", 20), _row("q1", 5, pos="QB"))
        }
        body = _get(api, **{"from": 3, "to": 4})
    assert (body["season"], body["source"], body["lastSeason"]) == (2025, "season", 2025)
    assert [(p["playerId"], p["games"], p["catches"]) for p in body["players"]] == [
        ("fa", 10, 20),
        ("q1", 10, 5),
    ]


@pytest.mark.parametrize("year", [1999, 2023])
def test_older_seasons_come_from_the_files(league: FakeSleeperAPI, year: int) -> None:
    with _api() as api:
        body = _get(api, season=year, position="RB")
    assert (body["source"], body["season"], body["firstSeason"]) == ("best", year, 1999)
    every = {s.player_id: s for s in leaders.every_season()[year] if s.position == "RB"}
    assert 0 < len(body["players"]) <= SHOWN
    top = body["players"][0]
    assert top["carries"] == every[top["playerId"]].stats["rush_att"]
    points = [p["points"] for p in body["players"]]
    assert points == sorted(points, reverse=True)


def test_one_answer_is_kept_and_only_eight(league: FakeSleeperAPI) -> None:
    with _api() as api:
        _named(api)
        for year in range(2000, 2012):
            _get(api, season=year)
        store = api.app.state.player_stats  # type: ignore[attr-defined]
        assert len(store.kept) == 8
        assert _get(api, season=2011) == _get(api, season=2011)


def test_scores_that_cannot_be_read_say_so(league: FakeSleeperAPI) -> None:
    league.responses.pop("/state/nfl", None)
    with _api() as api:
        _get(api, 503)


@pytest.mark.parametrize(
    "query", [{"season": 1998}, {"from": 0}, {"to": 19}, {"position": "K"}, {"per": "week"}]
)
def test_a_bad_question_is_refused(league: FakeSleeperAPI, query: dict[str, Any]) -> None:
    with _api() as api:
        _get(api, 422, **query)


def test_the_route_is_signed_in_only(league: FakeSleeperAPI) -> None:
    with _api() as api:
        api.app.state.settings.api_token = "secret"  # type: ignore[attr-defined]
        _get(api, 401)


def _line(pid: str, games: int = 10, points: float = 50.0, position: str = "WR") -> Line:
    return Line(pid, pid, position, "KC", ("KC",), games, points, summed([{"rec": 30}]))


def test_sums_keep_the_unknown_apart_from_none() -> None:
    found = summed(
        [
            {"rec": 2, "rec_rz_tgt": 1, "off_snp": 30, "tm_off_snp": 60},
            {"rec": 3, "rush_rz_att": 2, "off_snp": 50, "tm_off_snp": 60},
            {"rush_yd": -4},
        ]
    )
    assert (found["catches"], found["near_goal"], found["snaps"]) == (5, 3, 67)
    assert (found["rush_yards"], found["pass_yards"]) == (-4, None)


def test_a_traded_player_is_read_once_a_week_with_both_clubs() -> None:
    def row(team: str, catches: float) -> Any:
        return SimpleNamespace(player_id="a", team=team, keys=("rec",), values=(catches,))

    weeks = [[row("NYJ", 1), row("BUF", 9)], [row("DAL", 2)]]
    found = weekly_rows(weeks, 1, 2)["a"]
    assert [(week, r.team) for week, r in found] == [(1, "NYJ"), (2, "DAL")]
    assert weekly_rows(weeks, 2, 9)["a"][0][0] == 2


def test_a_third_of_the_weeks_is_enough_for_an_average() -> None:
    lines = [_line("few", games=1), _line("enough", games=2), _line("none", games=0)]
    found, hidden = table(lines, "all", "game", 6)
    assert ([line.player_id for line in found], hidden) == (["enough"], 1)
    assert per_game(_line("a", games=4)).numbers["catches"] == 7.5


def test_no_more_than_the_best_are_listed() -> None:
    lines = [_line(f"p{n:03}", points=n) for n in range(SHOWN + 5)]
    found, _ = table(lines, "FLEX", "total", 17)
    assert (len(found), found[0].points) == (SHOWN, SHOWN + 4)
    assert table(lines, "QB", "total", 17)[0] == []


def test_a_player_still_around_goes_by_his_sleeper_number(league: FakeSleeperAPI) -> None:
    held = {s.player_id for s in leaders.every_season()[2019] if s.position == "RB"}
    ids = leaders.sleeper_ids()
    around, gone = sorted(held & set(ids))[:2]
    with _api() as api:
        listed = {ids[around]: SleeperPlayer(ids[around], "Still Here", Position.RB, "KC")}
        api.app.state.sleeper_players = SimpleNamespace(positions=lambda: listed)  # type: ignore[attr-defined]
        found = _by_id(_get(api, season=2019, position="RB"))
    assert ids[around] in found
    assert around not in found
    # One who is not on today's list keeps the files' number.
    assert gone in found
    assert ids[gone] not in found


def test_numbers_are_matched_only_one_to_one() -> None:
    def row(gsis: str, sleeper: str) -> dict[str, str]:
        return {"gsis_id": gsis, "sleeper_id": sleeper}

    rows = [
        row("a", "1.0"),
        row("a", "1"),
        row("two", "2"),
        row("two", "3"),
        row("x", "4"),
        row("y", "4"),
        row("none", ""),
        row("unasked", "5"),
    ]
    assert build.ids_of(rows, ["a", "two", "x", "y", "none"]) == {"a": "1"}


def test_the_ids_file_is_one_to_one() -> None:
    ids = leaders.sleeper_ids()
    assert len(set(ids.values())) == len(ids) > 500
    assert all(value.isdecimal() for value in ids.values())


def test_more_is_sent_only_when_asked(league: FakeSleeperAPI) -> None:
    with _api() as api:
        _named(api)
        api.app.state.past_seasons._held = {  # type: ignore[attr-defined]
            2024: _season(2024, _row("fa", 20))
        }
        plain = _get(api)
        more = _get(api, more=1)
    assert "moreFrom" not in plain
    assert all("more" not in p for p in plain["players"])
    fa = _by_id(more)["fa"]
    assert more["moreFrom"] == 2024
    # His 80 catches with no other Chiefs target in the rows: all of the club's none.
    assert (fa["catches"], fa["more"]["targetShare"], fa["more"]["drops"]) == (80, None, None)
    assert fa["more"]["few"] == ["targets", "carries", "passes"]


def test_a_past_season_has_rates_and_no_shares(league: FakeSleeperAPI) -> None:
    with _api() as api:
        _named(api)
        api.app.state.past_seasons._held = {  # type: ignore[attr-defined]
            2024: _season(2024, _row("fa", 20, rec_tgt=40, rec_yd=300, rec_drop=2))
        }
        body = _get(api, season=2024, more=1)
    more = _by_id(body)["fa"]["more"]
    assert (more["yardsTarget"], more["drops"], more["targetShare"]) == (7.5, 2, None)
