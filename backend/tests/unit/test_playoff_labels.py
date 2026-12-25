"""What a playoff week is called: the round, a bye or out (issue #1317)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.alerts_push.decide import saturday_lines
from ontheclock.alerts_push.evening import evening_lines
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import PushStore
from ontheclock.alerts_push.sunday import waiver_lines
from ontheclock.lineups.advice import advise
from ontheclock.lineups.league import Playoffs
from ontheclock.lineups.playoffs import (
    PlayoffWeek,
    playoffs_from_games,
    playoffs_of,
    with_espn_playoffs,
)
from ontheclock.playoffodds.service import OddsReport, OddsService
from ontheclock.playoffodds.store import KeptOdds
from ontheclock.playoffodds.title import BracketReport, BracketTeam
from tests.conftest import FakeSleeperAPI
from tests.sleeper_live import fake_leagues as twin
from tests.sleeper_live.playoffs import CASES, Case, in_playoffs, sleeper_bracket
from tests.unit.test_alerts_loop import store, week  # noqa: F401  (fixture, by name)
from tests.unit.test_alerts_saturday import SATURDAY, swap_squad, world_at
from tests.unit.test_alerts_sunday import tab
from tests.unit.test_trades_api import LEAGUE, ROUTE, _api, league

__all__ = ["league"]  # the Sleeper fixture, used by name


def _report(
    *, round_: str = "semifinals", at: int = 15, two_week: bool = False, lost: str | None = None
) -> BracketReport:
    teams = (
        BracketTeam(1, 0.5, "in", opponent=2),
        BracketTeam(2, 0.3, "in", opponent=1),
        BracketTeam(3, 0.2, "in"),
        BracketTeam(4, 0.0, "out", lost),
        BracketTeam(5, 0.0, "out"),
    )
    return BracketReport(
        round_, at, "points", datetime(2026, 12, 15, tzinfo=UTC), teams, two_week=two_week
    )


@pytest.mark.parametrize(("team", "state"), [(1, "in"), (3, "bye"), (4, "out"), (5, "out")])
def test_where_a_team_stands(team: int, state: str) -> None:
    assert playoffs_of(_report(), team, 15) == Playoffs("semifinals", state, False)  # type: ignore[arg-type]


def test_the_final_is_the_last_week() -> None:
    assert playoffs_of(_report(round_="final"), 1, 15) == Playoffs("final", "in", True)


@pytest.mark.parametrize(
    "report",
    [None, _report(at=16), _report(two_week=True), _report(round_="done")],
    ids=["unread", "another week", "two weeks a round", "over"],
)
def test_no_label_when_it_would_not_be_sure(report: BracketReport | None) -> None:
    assert playoffs_of(report, 1, 15) is None


def _decided(final_week: int | None) -> BracketReport:
    teams = (
        BracketTeam(1, 1.0, "champion"),
        BracketTeam(2, 0.0, "out", "final"),
        BracketTeam(3, 0.0, "out", "semifinals"),
        BracketTeam(4, 0.0, "out"),
    )
    read_at = datetime(2026, 12, 29, tzinfo=UTC)
    return BracketReport("done", None, "points", read_at, teams, final_week=final_week)


def test_a_decided_final_keeps_its_label_in_its_own_week_only() -> None:
    states = {t: playoffs_of(_decided(17), t, 17) for t in range(1, 6)}
    assert states == {
        1: Playoffs("final", "in", True),
        2: Playoffs("final", "in", True),
        3: Playoffs("final", "out", True),
        4: Playoffs("final", "out", True),
        5: None,
    }
    assert playoffs_of(_decided(17), 1, 18) is None
    assert playoffs_of(_decided(None), 1, 17) is None


def test_a_kept_report_with_one_game_decided_changes_no_label() -> None:
    teams = (
        BracketTeam(1, 0.4, "in"),
        BracketTeam(4, 0.3, "in", opponent=5),
        BracketTeam(3, 0.3, "in", opponent=6),
        BracketTeam(5, 0.0, "out", "quarterfinals"),
        BracketTeam(7, 0.0, "out"),
    )
    read_at = datetime(2026, 12, 15, tzinfo=UTC)
    report = BracketReport("quarterfinals", 15, "points", read_at, teams)
    labels = {t.team: playoffs_of(report, t.team, 15) for t in teams}
    states = {1: "bye", 4: "in", 3: "in", 5: "in", 7: "out"}
    assert {t: x and x.state for t, x in labels.items()} == states


def test_no_label_for_a_team_the_bracket_does_not_know() -> None:
    assert playoffs_of(_report(), 9, 15) is None


# ------------------------------------------------------------------- the route


def _playoff_week(fake: FakeSleeperAPI, *, bracket: Any, number: int = 9) -> None:
    """The trades fixture's league, made four teams, with its playoffs under way."""
    r = fake.responses
    r[f"/league/{LEAGUE}"] = {
        **r[f"/league/{LEAGUE}"],
        "settings": {"playoff_teams": 4, "playoff_week_start": number},
    }
    r[f"/league/{LEAGUE}/rosters"] = [
        *r[f"/league/{LEAGUE}/rosters"],
        {"roster_id": 3, "owner_id": "3", "players": [], "settings": {}},
        {"roster_id": 4, "owner_id": "4", "players": [], "settings": {}},
    ]
    for w in range(1, number + 1):
        r[f"/league/{LEAGUE}/matchups/{w}"] = [
            {"roster_id": t, "matchup_id": m, "points": 100.0 - t if w < number else 0.0}
            for m, pair in enumerate(((1, 4), (2, 3)), start=1)
            for t in pair
        ]
    if bracket is not None:
        r[f"/league/{LEAGUE}/winners_bracket"] = bracket


def _lineup() -> dict[str, Any]:
    with _api() as api:
        response = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


SEMIS = [
    {"r": 1, "m": 1, "t1": 1, "t2": 4, "w": None, "l": None},
    {"r": 1, "m": 2, "t1": 2, "t2": 3, "w": None, "l": None},
    {"r": 2, "m": 3, "t1": None, "t2": None, "t1_from": {"w": 1}, "t2_from": {"w": 2},
     "w": None, "l": None, "p": 1},
]  # fmt: skip


def test_the_lineup_names_the_round(league: FakeSleeperAPI) -> None:
    _playoff_week(league, bracket=SEMIS)
    assert _lineup()["playoffs"] == {"round": "semifinals", "state": "in", "lastWeek": False}


@pytest.mark.parametrize("champion", [1, 2])
def test_the_lineup_still_names_the_final_once_it_is_decided(
    league: FakeSleeperAPI, champion: int
) -> None:
    """Won or lost: the page tells the two apart by the scores."""
    games: list[dict[str, Any]] = [*SEMIS]  # type: ignore[list-item]
    first, second, final = games
    bracket = [
        {**first, "w": 1, "l": 4},
        {**second, "w": 2, "l": 3},
        {**final, "t1": 1, "t2": 2, "w": champion, "l": 3 - champion},
    ]
    _playoff_week(league, bracket=bracket)
    league.responses[f"/league/{LEAGUE}"]["settings"]["playoff_week_start"] = 8
    assert _lineup()["playoffs"] == {"round": "final", "state": "in", "lastWeek": True}


def test_the_label_costs_one_call(league: FakeSleeperAPI) -> None:
    """Not every week of the season: on a playoff Sunday each account would wait for 15."""
    _playoff_week(league, bracket=SEMIS)
    assert _lineup()["playoffs"]["round"] == "semifinals"
    assert league.calls.count(f"/league/{LEAGUE}/winners_bracket") == 1
    assert {c for c in league.calls if "/matchups/" in c} == {f"/league/{LEAGUE}/matchups/9"}


@pytest.mark.parametrize("why", ["behind", "empty", "down"])
def test_a_bracket_that_cannot_tell_is_no_reason_to_read_the_season(
    league: FakeSleeperAPI, why: str
) -> None:
    """200 people in five minutes: 116 pages were refused when each read all its weeks."""
    _playoff_week(league, bracket=SEMIS if why == "behind" else [])
    if why == "behind":  # the final's week, and the semifinals still not decided
        league.responses[f"/league/{LEAGUE}"]["settings"]["playoff_week_start"] = 8
    if why == "down":
        league.broken[f"/league/{LEAGUE}/winners_bracket"] = 500
    assert "playoffs" not in _lineup()
    assert {c for c in league.calls if "/matchups/" in c} == {f"/league/{LEAGUE}/matchups/9"}


def test_a_two_week_round_reads_no_bracket(league: FakeSleeperAPI) -> None:
    _playoff_week(league, bracket=SEMIS)
    league.responses[f"/league/{LEAGUE}"]["settings"]["playoff_round_type"] = 2
    assert "playoffs" not in _lineup()
    assert not any("winners_bracket" in c for c in league.calls)


@pytest.mark.parametrize("case", CASES, ids=str)
async def test_the_bracket_alone_says_what_the_whole_season_says(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every team of every kind of league, byes, reseeding and long finals included."""
    in_playoffs(case, monkeypatch)
    async with httpx.AsyncClient(transport=twin.sleeper()) as http:
        client = SleeperClient(http=http)
        report, _ = await OddsService(client, sims=1).report(twin.LEAGUES[0], None)
    assert report.bracket is not None
    settings = {
        "playoff_week_start": case.start,
        "playoff_teams": case.teams,
        "playoff_round_type": int(case.two_week_final),
    }
    teams = [t.team for t in report.bracket.teams]
    at = PlayoffWeek(settings, teams, case.week)
    raw = sleeper_bracket(case)
    for team in teams:
        alone = None if at.two_week else playoffs_from_games(raw, team, at)
        assert alone == playoffs_of(report.bracket, team, case.week)


@pytest.mark.parametrize(
    "case", [c for c in CASES if not c.two_week_final and c.week < c.start + c.rounds], ids=str
)
def test_a_week_keeps_its_label_once_its_games_are_decided(case: Case) -> None:
    """Sleeper names the winners before its week moves on: the final stays the final, or a
    title win would look like any other win from that moment."""
    settings = {"playoff_week_start": case.start, "playoff_teams": case.teams}
    at = PlayoffWeek(settings, range(1, twin.TEAMS + 1), case.week)
    during = sleeper_bracket(case)
    decided = sleeper_bracket(replace(case, week=case.week + 1))
    assert decided != during
    for team in at.teams:
        assert playoffs_from_games(decided, team, at) == playoffs_from_games(during, team, at)


def test_a_game_decided_before_the_others_changes_no_label() -> None:
    """Six teams, one game of the first round already decided: its loser still played it."""
    raw = [
        {"r": 1, "m": 1, "t1": 4, "t2": 5, "w": 4, "l": 5},
        {"r": 1, "m": 2, "t1": 3, "t2": 6, "w": None, "l": None},
        {"r": 2, "m": 3, "t1": 1, "t2": 4, "t2_from": {"w": 1}, "w": None, "l": None},
        {"r": 2, "m": 4, "t1": 2, "t2": None, "t2_from": {"w": 2}, "w": None, "l": None},
        {"r": 3, "m": 5, "t1": None, "t2": None, "t1_from": {"w": 3}, "t2_from": {"w": 4},
         "w": None, "l": None, "p": 1},
    ]  # fmt: skip
    at = PlayoffWeek({"playoff_week_start": 15, "playoff_teams": 6}, range(1, 9), 15)
    states = {}
    for team in range(1, 9):
        label = playoffs_from_games(raw, team, at)
        assert label is not None
        assert label.round == "quarterfinals"
        states[team] = label.state
    assert states == {1: "bye", 2: "bye", 3: "in", 4: "in", 5: "in", 6: "in", 7: "out", 8: "out"}


def _semifinals(*seconds: int | None) -> list[dict[str, Any]]:
    """Six teams that reseed: the semifinals, whose second teams Sleeper fills in once the
    first round is over, carry no link to it."""
    games: list[dict[str, Any]] = [
        {"r": 1, "m": 1, "t1": 4, "t2": 5, "w": 4, "l": 5},
        {"r": 1, "m": 2, "t1": 3, "t2": 6, "w": 3, "l": 6},
    ]
    games += [
        {"r": 2, "m": 3 + i, "t1": i + 1, "t2": t, "w": None, "l": None}
        for i, t in enumerate(seconds)
    ]
    final = {"r": 3, "m": 5, "t1": None, "t2": None, "t1_from": {"w": 3}, "t2_from": {"w": 4},
             "w": None, "l": None, "p": 1}  # fmt: skip
    return [*games, final]


@pytest.mark.parametrize("seconds", [(None, None), (4, None), (None, 3)])
def test_a_round_that_is_not_drawn_yet_has_no_label_for_anybody(
    seconds: tuple[int | None, int | None],
) -> None:
    """Seeds 1 and 2 play a semifinal: a "bye" would keep their phone silent."""
    at = PlayoffWeek({"playoff_week_start": 15, "playoff_teams": 6}, range(1, 11), 16)
    raw = _semifinals(*seconds)
    assert [playoffs_from_games(raw, team, at) for team in range(1, 11)] == [None] * 10


def test_the_same_round_once_it_is_drawn() -> None:
    at = PlayoffWeek({"playoff_week_start": 15, "playoff_teams": 6}, range(1, 11), 16)
    labels = [playoffs_from_games(_semifinals(4, 3), team, at) for team in range(1, 11)]
    assert [x and x.state for x in labels] == ["in"] * 4 + ["out"] * 6


def test_an_espn_team_without_an_opponent_after_the_first_round_has_no_label() -> None:
    late = _report(lost="quarterfinals")
    assert playoffs_of(late, 3, 15) is None
    assert playoffs_of(late, 1, 15) == Playoffs("semifinals", "in", False)


def test_the_regular_season_has_no_label_and_reads_no_bracket(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}/matchups/9"] = []
    body = _lineup()
    assert "playoffs" not in body


def test_an_unreadable_league_leaves_the_lineup_as_it_was(league: FakeSleeperAPI) -> None:
    _playoff_week(league, bracket=None)
    for w in range(1, 9):  # the odds can't be worked out: no weeks to seed from
        del league.responses[f"/league/{LEAGUE}/matchups/{w}"]
    body = _lineup()
    assert "playoffs" not in body
    assert body["week"] == 9


# ------------------------------------------------------------------- the phone


def test_no_lineup_message_on_a_bye(store: PushStore) -> None:  # noqa: F811
    found = replace(week(swap_squad(3.0), ["A"]), playoffs=Playoffs("semifinals", "bye", False))
    world = world_at(store, Read(found))
    world.run_to(SATURDAY + timedelta(hours=30))
    assert world.sent == []
    assert saturday_lines(found, advise(found), {}) == []


def test_a_knocked_out_team_is_told_it_is_a_consolation_game(
    store: PushStore,  # noqa: F811
) -> None:
    found = replace(week(swap_squad(3.0), ["A"]), playoffs=Playoffs("final", "out", True))
    found = replace(found, opponent=replace(found.mine, team_id="2"))
    world = world_at(store, Read(found))
    world.run_to(SATURDAY + timedelta(hours=2))
    assert world.bodies == ["Consolation game: Start Player B over Player A (+3.0)."]


@pytest.mark.parametrize(("last", "said"), [(False, "over the next 4 weeks"), (True, "this week")])
def test_the_last_week_has_no_next_weeks_in_either_message(last: bool, said: str) -> None:
    advice = tab().model_copy(update={"last_week": last, "streams": []})
    assert said in waiver_lines(advice)[0]
    claim = advice.moves[0].model_copy(update={"addable": "claim"})
    assert said in evening_lines(advice.model_copy(update={"moves": [claim]}))[0]


# ------------------------------------------------------------------- ESPN


def _kept(season: int) -> KeptOdds:
    report = OddsReport(
        weeks=(), teams=(), playoff_teams=4, regular_weeks=3, in_season=False,
        swings=(), read_at=datetime(2026, 12, 15, tzinfo=UTC), bracket=_report(at=4),
    )  # fmt: skip
    return KeptOdds("1", season, report, 0.0)


def test_an_espn_week_takes_its_label_from_the_kept_history() -> None:
    mine = week(swap_squad(3.0), ["A"])  # season 2027, week 4, team 1
    assert with_espn_playoffs(mine, _kept(2027)).playoffs == Playoffs("semifinals", "in", False)
    assert with_espn_playoffs(mine, _kept(2026)).playoffs is None
    assert with_espn_playoffs(mine, None).playoffs is None
