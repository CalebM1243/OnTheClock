"""What is new about a player, as far as Sleeper says (the player view's ``latest``): when
its news about him last changed, how often he was added in the last day, and his place on
his club's depth chart."""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sessions.depth_chart import depth_chart
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList
from ontheclock.waivers.player_games import depth_words
from tests import swap_helpers
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import ROUTE, install

USER = {"user": "me_user"}
NEWS_MS = 1_798_326_047_158


def test_a_place_on_the_depth_chart_in_words() -> None:
    assert depth_words("RB", 2) == "2nd RB"
    assert depth_words("SWR", 1) == "1st slot WR"
    assert depth_words("LWR", 3) == "3rd WR (left)"
    assert depth_words("PK", 1) == "1st K"


@pytest.mark.parametrize(
    ("spot", "order"), [(None, 1), ("RB", None), ("LG", 1), ("RB", 0), ("RB", 10)]
)
def test_no_words_for_a_place_that_says_nothing(spot: str | None, order: int | None) -> None:
    assert depth_words(spot, order) is None


def test_the_list_gives_his_spot_and_place_together_or_not_at_all() -> None:
    def read(**entry: Any) -> dict[str, tuple[str, int]]:
        return depth_chart({"7": {"full_name": "A One", "position": "RB", **entry}})

    assert read(depth_chart_position=" rb ", depth_chart_order=2) == {"7": ("RB", 2)}
    assert read(depth_chart_position="SWR", depth_chart_order="1") == {"7": ("SWR", 1)}
    for odd in (
        {"depth_chart_position": "RB"},
        {"depth_chart_order": 2},
        {"depth_chart_position": "RB", "depth_chart_order": 0},
        {"depth_chart_position": "RB", "depth_chart_order": 40},
        {"depth_chart_position": "RB", "depth_chart_order": True},
        {"depth_chart_position": "R2-D2", "depth_chart_order": 1},
        {"depth_chart_position": 5, "depth_chart_order": 1},
    ):
        assert read(**odd) == {}, odd
    assert depth_chart(None) == {}
    assert depth_chart({7: {}, "8": "odd"}) == {}


async def test_the_held_list_has_the_depth_chart_once_it_is_read() -> None:
    entry = {"position": "RB", "team": "KC", "depth_chart_position": "RB"}
    payload = {str(n): {**entry, "full_name": f"P {n}", "depth_chart_order": n} for n in (1, 2)}

    async def fetch() -> Any:
        return payload

    held = SleeperPlayerList(fetch, PlayerListLimits(min_players=1))
    assert held.depth() == {}
    await held.index()
    assert held.depth() == {"1": ("RB", 1), "2": ("RB", 2)}
    await held.close()


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def _view(api: TestClient, player: str) -> dict[str, Any]:
    response = api.get(f"{ROUTE}/players/{player}", params=USER)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_nothing_new_is_left_out_of_the_answer(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper)
    with _api() as api:
        assert "latest" not in _view(api, "fa")


def test_the_view_says_what_sleeper_knows_is_new(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = copy.deepcopy(swap_helpers.PROJECTED)
    next(r for r in rows if r["player_id"] == "fa")["player"]["news_updated"] = NEWS_MS
    monkeypatch.setattr(swap_helpers, "PROJECTED", rows)
    install(fake_sleeper)
    fake_sleeper.responses["/players/nfl/trending/add"] = [
        {"player_id": "fa", "count": 12400},
        {"player_id": "fb", "count": 0},
    ]
    places = {"fa": ("RB", 2), "fb": ("LG", 1)}

    async def none_yet() -> None:
        return None

    with _api() as api:
        api.app.state.sleeper_players = SimpleNamespace(
            positions=dict, index=none_yet, depth=lambda: places
        )  # type: ignore[attr-defined]
        view, other, third = _view(api, "fa"), _view(api, "fb"), _view(api, "theirs")
    news_at = datetime.fromisoformat(view["latest"]["newsAt"])
    assert news_at == datetime.fromtimestamp(NEWS_MS / 1000, UTC)
    assert view["latest"] == {
        "newsAt": view["latest"]["newsAt"],
        "adds": 12400,
        "depth": "2nd RB",
    }
    assert "latest" not in other  # no adds counted, and a spot that says nothing
    assert "latest" not in third
