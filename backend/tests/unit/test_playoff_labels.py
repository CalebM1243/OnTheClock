"""What a playoff week is called: the round, a bye or out (issue #1317)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from ontheclock.alerts_push.decide import saturday_lines
from ontheclock.alerts_push.evening import evening_lines
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import PushStore
from ontheclock.alerts_push.sunday import waiver_lines
from ontheclock.lineups.advice import advise
from ontheclock.lineups.league import Playoffs
from ontheclock.lineups.playoffs import playoffs_of, with_espn_playoffs
from ontheclock.playoffodds.service import OddsReport
from ontheclock.playoffodds.store import KeptOdds
from ontheclock.playoffodds.title import BracketReport, BracketTeam
from tests.conftest import FakeSleeperAPI
from tests.unit.test_alerts_loop import store, week  # noqa: F401  (fixture, by name)
from tests.unit.test_alerts_saturday import SATURDAY, swap_squad, world_at
from tests.unit.test_alerts_sunday import tab
from tests.unit.test_trades_api import LEAGUE, ROUTE, _api, league

__all__ = ["league"]  # the Sleeper fixture, used by name


def _report(*, round_: str = "semifinals", at: int = 15, two_week: bool = False) -> BracketReport:
    teams = (
        BracketTeam(1, 0.5, "in", opponent=2),
        BracketTeam(2, 0.3, "in", opponent=1),
        BracketTeam(3, 0.2, "in"),
        BracketTeam(4, 0.0, "out", "quarterfinals"),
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
    world = world_at(store, Read(found))
    world.run_to(SATURDAY + timedelta(hours=2))
    assert world.bodies == ["Consolation game: Start Player B over Player A (+3.0)."]


@pytest.mark.parametrize(("last", "said"), [(False, "over the next weeks"), (True, "this week")])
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
