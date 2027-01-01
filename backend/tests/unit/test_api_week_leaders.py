"""The best of a week (issue #2205), on the player view's made-up Sleeper league: the same
points as All players and the player view say, the best lineup against trying all, the
week that is on, the season so far and the weeks outside the season."""

from __future__ import annotations

import itertools
import random
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers.week_leaders import SHOWN, Scorer, best_team, leaders, total
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import ROUTE, install
from tests.unit.test_api_player_view import (
    ESPN,
    USER,
    _api,
    _espn_body,
    _Players,
    _view,
    _weeks,
)


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    install(fake_sleeper)
    _weeks(fake_sleeper)
    return fake_sleeper


def _get(api: TestClient, path: str, *, status: int = 200, **query: Any) -> dict[str, Any]:
    response = api.get(path, params=query)
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    return body


def _league(api: TestClient, **query: Any) -> dict[str, Any]:
    asked: dict[str, Any] = {**USER, **query}
    return _get(api, f"{ROUTE}/week-leaders", **asked)


def _points(body: dict[str, Any]) -> dict[str, float]:
    return {p["playerId"]: p["points"] for group in body["positions"] for p in group["players"]}


def test_a_week_says_the_points_the_player_view_says(league: FakeSleeperAPI) -> None:
    with _api() as api:
        week = _league(api, week=3)
        view = _view(api, "fa")
    assert (week["week"], week["soFar"]) == (3, False)
    assert _points(week)["fa"] == view["games"][2]["points"] == 10.0
    fa = next(p for g in week["positions"] for p in g["players"] if p["playerId"] == "fa")
    assert (fa["status"], fa["team"], fa["opponent"]) == ("free", "KC", "BUF")


def test_the_season_adds_up_the_finished_weeks_as_the_player_view_does(
    league: FakeSleeperAPI,
) -> None:
    with _api() as api:
        season = _league(api, week=0)
        view = _view(api, "fa")
    assert (season["week"], season["soFar"], season["yours"]) == (0, False, None)
    assert _points(season)["fa"] == view["season"]["points"]


def test_without_a_league_nobody_is_said_to_have_him(league: FakeSleeperAPI) -> None:
    with _api() as api:
        body = _get(api, "/api/v1/week-leaders", week=3, scoring="std")
    assert {p["status"] for g in body["positions"] for p in g["players"]} == {None}
    assert body["yours"] is None
    assert [s["slot"] for s in body["best"]] == [
        "QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF",
    ]  # fmt: skip


def test_a_week_past_the_latest_is_the_latest(league: FakeSleeperAPI) -> None:
    with _api() as api:
        body = _league(api, week=18)
    assert body["week"] == body["latest"] <= 11


@pytest.mark.parametrize(("kind", "season"), [("pre", 2025), ("off", 2025), ("post", 2026)])
def test_outside_the_season_it_shows_the_last_one(
    league: FakeSleeperAPI, kind: str, season: int
) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": kind, "week": 1}
    with _api() as api:
        body = _get(api, "/api/v1/week-leaders")
    assert (body["season"], body["week"], body["soFar"]) == (season, 18, False)


def test_after_the_season_its_totals_hold_every_week(league: FakeSleeperAPI) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "post", "week": 1}
    with _api() as api:
        body = _league(api, week=0)
        view = _view(api, "fa")
    assert (body["unread"], body["latest"]) == (False, 18)
    assert _points(body)["fa"] == view["season"]["points"]


def test_a_stranger_to_the_league_is_told_so(league: FakeSleeperAPI) -> None:
    with _api() as api:
        _get(api, f"{ROUTE}/week-leaders", status=404, user="nobody_here")


def test_scores_that_cannot_be_read_say_so(league: FakeSleeperAPI) -> None:
    league.responses.pop("/state/nfl", None)
    with _api() as api:
        body = _get(api, "/api/v1/week-leaders")
    assert body["unread"] is True
    assert body["positions"] == []


def test_level_players_past_the_cut_are_all_listed_in_name_order() -> None:
    level = [Scorer(f"p{n}", Position.WR, None, 3.0, f"Name {n:02}") for n in range(SHOWN + 4)]
    found = leaders(level[::-1])[Position.WR]
    assert [s.name for s in found] == [s.name for s in level]


@pytest.mark.parametrize("seed", range(25))
def test_the_best_team_is_the_most_any_choice_could_score(seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311  # made-up players
    spots = [RosterSlot.QB, RosterSlot.RB, RosterSlot.FLEX, RosterSlot.SUPER_FLEX, RosterSlot.WR]
    seats = tuple(rng.choices(spots, k=rng.randint(1, 4)))
    positions = [Position.QB, Position.RB, Position.WR, Position.TE]
    pool = [
        Scorer(f"p{n}", rng.choice(positions), None, round(rng.uniform(0.1, 30), 2))
        for n in range(rng.randint(0, 7))
    ]
    best = 0.0
    padded: list[Scorer | None] = [*pool, *[None] * len(seats)]
    for chosen in itertools.permutations(padded, len(seats)):
        if all(
            s is None or s.position in seat.eligible for seat, s in zip(seats, chosen, strict=True)
        ):
            best = max(best, sum(s.points for s in chosen if s is not None))
    found = best_team(pool, seats)
    assert total(found) == pytest.approx(best, abs=0.011)
    assert [seat for seat, _ in found] == list(seats)
    for seat, scorer in found:
        assert scorer is None or scorer.position in seat.eligible


def test_an_espn_league_uses_its_own_scoring_and_names_who_has_him(
    league: FakeSleeperAPI,
) -> None:
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Players())  # type: ignore[attr-defined]
        assert api.post(f"{ESPN}/waivers", json=_espn_body()).status_code == 200
        body = _get(api, f"{ESPN}/week-leaders", week=3)
    # Two points a catch in this ESPN league, ten catches.
    assert _points(body)["fa"] == 20.0
    fa = next(p for g in body["positions"] for p in g["players"] if p["playerId"] == "fa")
    assert (fa["status"], fa["owner"]) == ("taken", "The Rivals")


def test_an_espn_league_without_scoring_rules_is_told_what_to_do(
    league: FakeSleeperAPI,
) -> None:
    sent = _espn_body()
    del sent["scoringItems"]
    with _api() as api:
        assert api.post(f"{ESPN}/waivers", json=sent).status_code == 200
        body = _get(api, f"{ESPN}/week-leaders", status=409)
    assert "Open your ESPN league once" in body["detail"]
