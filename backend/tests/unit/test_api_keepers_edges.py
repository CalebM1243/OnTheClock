"""The keeper calculator routes' limits, defaults and error answers, on made-up
projections (no real league)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from ontheclock.adapters.errors import PlatformUnavailableError, UnexpectedPayloadError
from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.api import keepers as keepers_api
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceNotSetUpError,
    ProjectionsUnavailableError,
)
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_keepers import LEAGUE, LEAGUE_ID, _league_setup, _rows, in_2027

__all__ = ["in_2027"]  # the autouse fixture: every test here runs in August 2027

URL = "/api/v1/keepers"


def _api(fake: FakeSleeperAPI, rows: Callable[[], list[dict[str, Any]]] = _rows) -> TestClient:
    fake.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        side_effect=lambda request: httpx.Response(200, json=rows())
    )
    settings = Settings(
        environment="test", advice_projections="sleeper", api_requests_per_minute=100_000
    )
    return TestClient(create_app(settings))


def _post(api: TestClient, league: dict[str, Any], candidates: list[dict[str, Any]]) -> Any:
    return api.post(URL, json={"league": league, "candidates": candidates})


ONE = [{"playerId": "9005", "round": 9}]


# ------------------------------------------------------------- the league's form


def test_an_empty_league_form_is_the_default_league(fake_sleeper: FakeSleeperAPI) -> None:
    # Five keepers worth keeping, each a round apart: the default keeps three.
    good = [{"playerId": f"{9000 + n}", "round": 8 + n} for n in (1, 2, 3, 5, 6)]
    explicit = {
        "teams": 12,
        "lineup": "1qb",
        "scoring": "ppr",
        "bench": 6,
        "flex": 1,
        "tePremium": 0.0,
        "kicker": True,
        "draftType": "snake",
        "reversalRound": 0,
        "maxKeepers": 3,
    }
    with _api(fake_sleeper) as api:
        default = _post(api, {}, good)
        assert default.status_code == 200, default.text
        assert default.json() == _post(api, explicit, good).json()
        plan = default.json()
        assert len(plan["best"]["players"]) == 3
        # Twelve teams, no slot: the middle of the round (9001 costs round 9: 96 + 6).
        by_id = {o["playerId"]: o for o in plan["options"]}
        assert by_id["9001"]["pickNo"] == 8 * 12 + 6
        # A lineup of QB, 2 RB, 2 WR, TE, FLEX, K and six on the bench.
        assert plan["rounds"] == 15
        no_kicker = _post(api, {"kicker": False}, good).json()
        assert no_kicker["rounds"] == 14
        auction = [{"playerId": "9001", "price": 5}]
        assert (
            _post(api, {"draftType": "auction"}, auction).json()
            == _post(api, {"draftType": "auction", "budget": 200}, auction).json()
        )
        assert (
            _post(api, {"draftType": "auction"}, auction).json()
            != _post(api, {"draftType": "auction", "budget": 201}, auction).json()
        )


@pytest.mark.parametrize(
    ("field", "good", "bad"),
    [
        ("teams", [2, 16], [1, 21]),
        ("bench", [0, 30], [-1, 31]),
        ("flex", [0, 3], [-1, 4]),
        ("tePremium", [0.5, 2.0], [-0.5, 2.5]),
        ("reversalRound", [0, 40], [-1, 41]),
        ("budget", [1, 1000], [0, 1001]),
        ("maxKeepers", [1, 6], [0, 7]),
    ],
)
def test_league_form_limits(
    fake_sleeper: FakeSleeperAPI, field: str, good: list[float], bad: list[float]
) -> None:
    with _api(fake_sleeper) as api:
        for value in good:
            answer = _post(api, {**LEAGUE, "slot": None, field: value}, ONE)
            assert answer.status_code == 200, (field, value, answer.text)
        for value in bad:
            assert _post(api, {**LEAGUE, "slot": None, field: value}, ONE).status_code == 422, (
                field,
                value,
            )


def test_draft_slot_limits(fake_sleeper: FakeSleeperAPI) -> None:
    with _api(fake_sleeper) as api:
        league = {**LEAGUE, "teams": 16}
        assert _post(api, {**league, "slot": 1}, ONE).json()["options"][0]["pickNo"] == 9 * 16 - 15
        assert _post(api, {**league, "slot": 16}, ONE).status_code == 200
        assert _post(api, {**league, "slot": 0}, ONE).status_code == 422
        assert _post(api, {**league, "slot": 21}, ONE).status_code == 422
        # A slot past the league's teams: the calculator refuses it.
        answer = _post(api, {**league, "slot": 17}, ONE)
        assert answer.status_code == 422
        assert "draft slot must be 1..16" in answer.text


def test_up_to_thirty_two_candidates(fake_sleeper: FakeSleeperAPI) -> None:
    many = [{"playerId": f"{9000 + n}", "round": 2 + n % 12} for n in range(33)]
    with _api(fake_sleeper) as api:
        plan = _post(api, LEAGUE, many[:32])
        assert plan.status_code == 200, plan.text
        assert len(plan.json()["options"]) == 16
        assert len(plan.json()["leftOut"]) == 16
        assert _post(api, LEAGUE, many).status_code == 422


def test_a_league_the_board_cannot_seat_is_refused_with_the_reason(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    # A league the advice can't build is a 422 with the League's own reason. Today
    # that is 17-20 teams: the form takes up to 20, the League up to 16 (reported as a
    # bug; when the limits agree, this needs another unbuildable league or goes).
    with _api(fake_sleeper) as api:
        answer = _post(api, {**LEAGUE, "teams": 17, "slot": None}, ONE)
        assert answer.status_code == 422
        assert answer.json()["detail"] == "teams must be in 2..16"


def test_the_plan_says_it_is_for_the_coming_season(fake_sleeper: FakeSleeperAPI) -> None:
    with _api(fake_sleeper) as api:
        plan = _post(api, LEAGUE, ONE).json()
        assert plan["season"] == "2028"
        assert plan["standsInFor"] is None
        assert plan["research"] is False


def test_no_projections_to_compare_on(fake_sleeper: FakeSleeperAPI) -> None:
    with _api(fake_sleeper) as api:
        advice = api.app.state.advice  # type: ignore[attr-defined]
        real = advice.season_inputs

        class Empty:
            def __init__(self, store: Any) -> None:
                self.store = store

            def board(self, payload: Any, scoring: Any) -> Any:
                return self.store.board(payload, scoring).model_copy(update={"baselines": ()})

        async def empty(season: str | None = None) -> Any:
            inputs = await real(season)
            return inputs._replace(store=Empty(inputs.store))

        advice.season_inputs = empty
        answer = _post(api, LEAGUE, ONE)
        assert answer.status_code == 409
        assert answer.json()["detail"] == "there are no projections to compare on yet"


@pytest.mark.parametrize(
    ("error", "status", "retry"),
    [
        (AdviceNotSetUpError("no source"), 503, None),
        (AdviceUnavailableError("not now"), 409, None),
        (ProjectionsUnavailableError("could not read"), 503, "60"),
        (AdviceBusyError("busy"), 503, "2"),
    ],
)
def test_advice_errors_become_answers(
    fake_sleeper: FakeSleeperAPI, error: Exception, status: int, retry: str | None
) -> None:
    async def fail(season: str | None = None) -> None:
        raise error

    with _api(fake_sleeper) as api:
        advice = api.app.state.advice  # type: ignore[attr-defined]
        advice.season_inputs = fail
        answer = _post(api, LEAGUE, ONE)
        assert answer.status_code == status
        assert answer.json()["detail"] == str(error)
        assert answer.headers.get("Retry-After") == retry
        found = api.get(f"{URL}/players", params={"q": "up"})
        assert found.status_code == status


# ------------------------------------------------------------------ the players


def test_player_search_takes_two_to_forty_letters(fake_sleeper: FakeSleeperAPI) -> None:
    with _api(fake_sleeper) as api:
        two = api.get(f"{URL}/players", params={"q": "up"})
        assert two.status_code == 200
        assert len(two.json()) == 12
        assert api.get(f"{URL}/players", params={"q": "u" * 40}).status_code == 200
        assert api.get(f"{URL}/players", params={"q": "u" * 41}).status_code == 422


def test_two_calculations_run_at_once() -> None:
    state = SimpleNamespace()
    request = cast("Request", SimpleNamespace(app=SimpleNamespace(state=state)))

    async def take() -> list[bool]:
        slot = keepers_api._semaphore(request)
        assert keepers_api._semaphore(request) is slot
        got = []
        for _ in range(3):
            try:
                await asyncio.wait_for(slot.acquire(), timeout=0.01)
                got.append(True)
            except TimeoutError:
                got.append(False)
        return got

    assert asyncio.run(take()) == [True, True, False]


# ------------------------------------------------------------- the league read


def _fractional() -> list[dict[str, Any]]:
    rows = _rows()
    for row in rows:
        row["stats"] = {**row["stats"], "pts_std": row["stats"]["pts_std"] + 0.37}
    return rows


def test_league_read_points_are_to_a_tenth(fake_sleeper: FakeSleeperAPI) -> None:
    _league_setup(fake_sleeper)
    with _api(fake_sleeper, _fractional) as api:
        read = api.get(f"{URL}/sleeper/{LEAGUE_ID}", params={"user": "tacotuesday"}).json()
    points = [p["points"] for p in read["players"] if p["points"] is not None]
    assert points
    assert all(p == round(p, 1) and p != round(p) for p in points)


def test_league_read_rounds_earlier_is_zero_to_five(fake_sleeper: FakeSleeperAPI) -> None:
    _league_setup(fake_sleeper)
    url = f"{URL}/sleeper/{LEAGUE_ID}"
    with _api(fake_sleeper) as api:
        plain = api.get(url, params={"user": "tacotuesday"}).json()
        assert plain["roundsEarlier"] == 0
        # 5002 went third last season: round 1.
        assert {p["playerId"]: p["round"] for p in plain["players"]}["5002"] == 1
        zero = api.get(url, params={"user": "tacotuesday", "roundsEarlier": 0})
        assert zero.json() == plain
        five = api.get(url, params={"user": "tacotuesday", "roundsEarlier": 5})
        assert five.status_code == 200
        assert five.json()["roundsEarlier"] == 5
        for bad in (-1, 6):
            answer = api.get(url, params={"user": "tacotuesday", "roundsEarlier": bad})
            assert answer.status_code == 422
        assert api.get(url, params={"user": "a"}).status_code == 404
        assert api.get(url, params={"user": "a" * 40}).status_code == 404
        assert api.get(url, params={"user": "a" * 41}).status_code == 422
        assert api.get(url, params={"user": ""}).status_code == 422


def test_league_read_sends_back_at_most_thirty_two_players(fake_sleeper: FakeSleeperAPI) -> None:
    _league_setup(fake_sleeper)
    rosters = fake_sleeper.responses[f"/league/{LEAGUE_ID}/rosters"]
    for roster in rosters:
        if roster["owner_id"] == "800000000000000003":
            roster["players"] = [f"{9000 + n}" for n in range(40)]
    with _api(fake_sleeper) as api:
        read = api.get(f"{URL}/sleeper/{LEAGUE_ID}", params={"user": "tacotuesday"}).json()
    assert keepers_api.MAX_READ == 32
    assert [p["playerId"] for p in read["players"]] == [f"{9000 + n}" for n in range(32)]


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        (UnexpectedPayloadError("odd"), 502, "Unexpected data from Sleeper: odd"),
        (PlatformUnavailableError("down"), 503, "Sleeper is unavailable: down"),
    ],
)
def test_league_read_sleeper_errors(
    fake_sleeper: FakeSleeperAPI,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    status: int,
    detail: str,
) -> None:
    async def fail(*args: object) -> None:
        raise error

    monkeypatch.setattr(keepers_api, "read_league", fail)
    with _api(fake_sleeper) as api:
        answer = api.get(f"{URL}/sleeper/{LEAGUE_ID}", params={"user": "tacotuesday"})
    assert answer.status_code == status
    assert answer.json()["detail"] == detail
