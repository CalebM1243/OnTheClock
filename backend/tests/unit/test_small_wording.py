"""Three small wording faults of a season (issue #1321): a bye says so, and the league's
draft start reaches the page."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.api import waivers as api
from ontheclock.lineups.advice import _reason


def _player(bye_week: int | None, chance: float = 1.0, injury: str | None = None) -> Any:
    return SimpleNamespace(bye_week=bye_week, chance=chance, injury=injury)


def test_a_starter_on_a_bye_is_said_to_be() -> None:
    assert _reason(_player(bye_week=9), 9) == "on a bye"


def test_a_player_with_a_game_and_nothing_projected_keeps_the_old_words() -> None:
    assert _reason(_player(bye_week=5), 9) == "no game or no points projected"


def test_no_bye_is_claimed_when_the_schedule_was_not_read() -> None:
    assert _reason(_player(bye_week=None), 9) == "no game or no points projected"


def test_an_injury_still_comes_first() -> None:
    assert _reason(_player(bye_week=9, chance=0.0, injury="IR"), 9) == "IR"


@pytest.mark.parametrize(
    ("start", "answered"),
    [(1_819_500_000_000, 1_819_500_000_000), (None, None), (0, None)],
)
async def test_the_draft_start_is_read_with_the_seat(
    monkeypatch: pytest.MonkeyPatch, start: int | None, answered: int | None
) -> None:
    class Client:
        async def get_user(self, name: str) -> Any:
            return SimpleNamespace(user_id="7")

        async def get_draft(self, draft_id: str) -> Any:
            return SimpleNamespace(draft_order={"7": 3}, start_time=start)

    class Places:
        def place(self, key: str) -> Any:
            return self

        async def __aenter__(self) -> None:
            return None

        async def __aexit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr(api, "places_of", lambda app: Places())
    monkeypatch.setattr(api, "_caller_key", lambda request: "me")
    request: Any = SimpleNamespace(app=None)
    service: Any = SimpleNamespace(client=Client())
    assert await api._draft_facts(request, service, "me", "55") == (3, answered)
