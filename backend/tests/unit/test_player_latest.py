"""What is new about a player, as far as Sleeper says (the player view's ``latest``): when
its news about him last changed, how often he was added in the last day, and his place on
his club's depth chart."""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import DepthPlayer, SleeperIndex, SleeperPlayer
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from ontheclock.sessions.kept import KeptCopies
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


def _listed(**entry: Any) -> SleeperPlayer:
    payload = {"7": {"full_name": "A One", "position": "RB", "team": "KC", **entry}}
    return SleeperIndex.from_payload(payload).players["7"]


def test_the_list_gives_his_spot_and_place_together_or_not_at_all() -> None:
    both = _listed(depth_chart_position="rb", depth_chart_order=2)
    assert isinstance(both, DepthPlayer)
    assert (both.depth_spot, both.depth_order) == ("RB", 2)
    as_text = _listed(depth_chart_position="SWR", depth_chart_order="1")
    assert isinstance(as_text, DepthPlayer)
    assert (as_text.depth_spot, as_text.depth_order) == ("SWR", 1)
    for odd in (
        {"depth_chart_position": "RB"},
        {"depth_chart_order": 2},
        {"depth_chart_position": "RB", "depth_chart_order": 0},
        {"depth_chart_position": "RB", "depth_chart_order": 40},
        {"depth_chart_position": "RB", "depth_chart_order": True},
        {"depth_chart_position": "R2-D2", "depth_chart_order": 1},
        {"depth_chart_position": 5, "depth_chart_order": 1},
    ):
        assert type(_listed(**odd)) is SleeperPlayer, odd  # the class the matching reads


def test_the_saved_list_keeps_the_depth_chart_and_reads_an_older_copy(tmp_path: Path) -> None:
    copies = KeptCopies(tmp_path)
    now = datetime(2026, 12, 27, tzinfo=UTC)
    player = DepthPlayer("1", "A One", Position.RB, "DET", 4, None, 40001, "RB", 2)
    copies.save_players(SleeperIndex([player]), now)
    loaded = copies.load_players()
    assert loaded is not None
    assert loaded.players["1"] == player
    # A copy written before the depth chart was kept has seven values per player.
    copies._write("players.json.gz", now, [["1", "A One", "RB", "DET", 4, None, 40001]])
    old = copies.load_players()
    assert old is not None
    assert old.players["1"] == SleeperPlayer("1", "A One", Position.RB, "DET", 4, None, 40001)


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
    listed = {
        "fa": DepthPlayer("fa", "Fay Free", Position.RB, "KC", depth_spot="RB", depth_order=2),
        "fb": DepthPlayer("fb", "Fab Free", Position.WR, "KC", depth_spot="LG", depth_order=1),
    }
    with _api() as api:
        api.app.state.sleeper_players = SimpleNamespace(positions=lambda: listed)  # type: ignore[attr-defined]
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
