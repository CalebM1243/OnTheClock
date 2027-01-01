"""A preview of one fantasy matchup (issue #2201). Every team and player is made up."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from itertools import pairwise
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.api import playoff_odds
from ontheclock.api.preview import series_of
from ontheclock.rivalry.compute import Game
from ontheclock.story import preview as words
from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _api, _matchups
from tests.unit.test_trades_api import LEAGUE, PROJECTED, ROUTE, league

__all__ = ["league"]  # the Sleeper fixture, used by name


def _man(name: str, position: str, points: float, injury: str | None = None) -> words.Starter:
    return words.Starter(name, position, points, injury)


def _matchup(**changes: Any) -> words.Matchup:
    values: dict[str, Any] = {
        "season": 2026,
        "week": 9,
        "me": "Mine",
        "them": "Theirs",
        "mine": [_man("Ann", "RB", 18), _man("Bo", "RB", 14), _man("Cy", "WR", 8)],
        "theirs": [_man("Di", "RB", 11), _man("Ed", "WR", 19, "Questionable")],
        "chance": 0.62,
        "series": words.Series(3, 1, 0, (2025, 120.5, 99.0)),
        "playoffs": 0.71,
    }
    return words.Matchup(**{**values, **changes})


def test_every_fact_has_its_sentence() -> None:
    told = words.preview(_matchup())
    assert told.sentences == (
        "Mine has a 62% chance to win.",
        "Mine's running backs are expected to score 21 more.",
        "Theirs's receivers are expected to score 11 more.",
        "Ann leads Mine at 18.0 expected points, and Ed leads Theirs at 19.0.",
        "Ed is listed as Questionable.",
        "Mine leads the series 3 to 1.",
        "Mine won the last meeting, 120.50 to 99.00, in 2025.",
        "Mine is at 71% to make the playoffs.",
    )
    assert told.positions[0] == words.Position("RB", 32, 11)


def test_fewer_facts_make_fewer_sentences() -> None:
    told = words.preview(_matchup(mine=[], theirs=[], chance=None, series=None, playoffs=None))
    assert told.sentences == ()
    assert "Mine" in told.headline or "Theirs" in told.headline


@pytest.mark.parametrize(
    ("series", "sentence"),
    [
        (words.Series(0, 0, 0, None), "Mine and Theirs have not met before."),
        (words.Series(2, 2, 1, None), "The series is level at 2 each, with 1 tied."),
        (words.Series(1, 3, 0, None), "Theirs leads the series 3 to 1."),
    ],
)
def test_the_series(series: words.Series, sentence: str) -> None:
    assert sentence in words.preview(_matchup(series=series)).sentences


@pytest.mark.parametrize("chance", [0.1, 0.5, 0.9, None])
def test_the_same_opening_never_comes_two_weeks_running(chance: float | None) -> None:
    said = [words.preview(_matchup(week=week, chance=chance)).headline for week in range(1, 8)]
    assert all(a != b for a, b in pairwise(said))


def test_a_game_near_even_is_called_even() -> None:
    assert words.preview(_matchup(chance=0.52)).sentences[0] == (
        "It is close to even: Mine wins 52% of the time."
    )


def test_one_sentence_for_another_game() -> None:
    assert words.other_game("A", "B", 0.3) == "B is favored over A, 70% to win."
    assert words.other_game("A", "B", 0.51) == "A against B is close to even."
    assert words.other_game("A", "B", None) == "A plays B."


def test_the_series_is_read_from_my_side() -> None:
    games = [
        Game(2025, 3, 2, 1, 90.0, 100.0),
        Game(2024, 5, 1, 2, 80.0, 85.0),
        Game(2024, 6, 1, 3, 80.0, 85.0),
    ]
    assert series_of(games, 1, 2) == words.Series(1, 1, 0, (2025, 100.0, 90.0))


def _read(user: str = "me_user") -> tuple[int, dict[str, Any]]:
    with _api() as api:
        response = api.get(f"{ROUTE}/preview", params={"user": user})
    return response.status_code, response.json()


def test_the_route_tells_my_matchup(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}/matchups/9"] = _matchups(
        ["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"]
    )
    status, body = _read()
    assert status == 200, body
    assert (body["week"], body["me"], body["them"]) == (9, "Mine", "Team 2")
    assert body["state"] in ("preview", "over")
    assert body["sentences"][0].startswith(("Mine has", "It is close"))
    assert [p["position"] for p in body["positions"]][:2] == ["QB", "RB"]
    assert body["swapOpen"] is True


def test_a_doubtful_starter_counts_as_on_the_lineup_page(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The preview's expected score is the one its win chance was made from."""
    monkeypatch.setitem(next(r for r in PROJECTED if r["player_id"] == "r1")["player"],
                        "injury_status", "Questionable")  # fmt: skip
    league.responses[f"/league/{LEAGUE}/matchups/9"] = _matchups(
        ["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"]
    )
    _, body = _read()
    with _api() as api:
        lineup = api.get(f"{ROUTE}/lineup", params={"user": "me_user"}).json()
    (back,) = [s["player"] for s in lineup["best"] if s["slot"] == "RB"]
    assert back["counted"] < back["projected"]
    assert sum(p["mine"] for p in body["positions"]) == pytest.approx(lineup["pointsSet"], abs=0.11)


def test_a_week_without_an_opponent(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}/matchups/9"] = [{"roster_id": 1, "starters": ["q1"]}]
    status, body = _read()
    assert (status, body["state"], body["them"], body["sentences"]) == (200, "none", None, [])


class _Lines:
    """The week's games with one clock the test moves."""

    def __init__(self, inner: Any, at: list[datetime]) -> None:
        self._inner, self._at = inner, at

    def now(self) -> datetime:
        return self._at[0]

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def test_after_kickoff_it_reads_as_it_did_before(league: FakeSleeperAPI) -> None:
    from ontheclock.api.waivers import game_lines_of
    from ontheclock.waivers.matchup import Game as NflGame
    from ontheclock.waivers.matchup import WeekLines

    kickoff = datetime(2026, 11, 8, 18, tzinfo=UTC)
    at = [kickoff - timedelta(days=2)]

    class _Week(_Lines):
        async def week(self, season: int, week: int) -> WeekLines:
            teams = ("BUF", "KC", "SF", "DAL", "PHI", "NYG", "MIA", "DET", "GB", "CHI")
            return WeekLines(
                {t: NflGame(None, None, n % 2 == 0, kickoff) for n, t in enumerate(teams)},
                kickoff,
            )

    matchups = _matchups(["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"])
    league.responses[f"/league/{LEAGUE}/matchups/9"] = matchups
    with _api() as api:
        api.app.state.game_lines = _Week(game_lines_of(api.app), at)  # type: ignore[attr-defined, arg-type]
        before = api.get(f"{ROUTE}/preview", params={"user": "me_user"}).json()
        at[0] = kickoff + timedelta(hours=1)
        after = api.get(f"{ROUTE}/preview", params={"user": "me_user"}).json()
    assert (before["started"], before["late"]) == (False, False)
    assert (after["started"], after["madeAt"]) == (True, before["madeAt"])
    assert after["sentences"] == before["sentences"]


@pytest.mark.parametrize(("regular", "said"), [(9, True), (8, False)])
def test_the_playoff_chance_only_while_the_regular_season_is_on(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch, regular: int, said: bool
) -> None:
    """In a playoff week the places are settled: there is no chance left to tell."""

    class _Odds:
        async def report(self, league_id: str, user: str) -> tuple[Any, None]:
            team = SimpleNamespace(team=1, playoffs=[0.99])
            return SimpleNamespace(teams=[team], regular_weeks=regular), None

    monkeypatch.setattr(playoff_odds, "get_service", lambda request: _Odds())
    league.responses[f"/league/{LEAGUE}/matchups/9"] = _matchups(
        ["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"]
    )
    status, body = _read()
    assert status == 200, body
    assert ("Mine is at 99% to make the playoffs." in body["sentences"]) is said
