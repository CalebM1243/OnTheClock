"""Bounds of the ESPN rivalry snapshot and of the per-person rivalry store, each
pinned on both sides of the line."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from ontheclock.rivalry import store as store_module
from ontheclock.rivalry.compute import Game, rivalries
from ontheclock.rivalry.espn import (
    MAX_GAMES,
    MAX_TEAMS,
    MAX_WEEKS,
    EspnRivalrySnapshot,
    espn_rivalries,
)
from ontheclock.rivalry.service import LeagueRivalries
from ontheclock.rivalry.sleeper import MAX_SEASONS
from ontheclock.rivalry.store import (
    KEEP_SECONDS,
    MAX_LEAGUES_PER_CALLER,
    RivalryStore,
)

READ_AT = datetime(2026, 12, 1, tzinfo=UTC)


def _game(**over: Any) -> dict[str, Any]:
    return {"week": 1, "home": 1, "away": 2, "homeScore": 100.0, "awayScore": 90.0} | over


def _body(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "teams": [1, 2],
        "seasons": [{"season": 2026, "games": [_game()]}],
    }
    return body | over


def _ok(body: dict[str, Any]) -> EspnRivalrySnapshot:
    return EspnRivalrySnapshot.model_validate(body)


def _bad(body: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        EspnRivalrySnapshot.model_validate(body)


def test_teams_take_one_to_thirty_two() -> None:
    assert MAX_TEAMS == 32
    _ok(_body(teams=list(range(1, 33))))
    _bad(_body(teams=list(range(1, 34))))
    _ok(_body(teams=[1]))
    _bad(_body(teams=[]))


@pytest.mark.parametrize(("team", "fine"), [(-1, False), (0, True), (1000, True), (1001, False)])
def test_team_numbers_run_zero_to_a_thousand(team: int, fine: bool) -> None:
    bodies = [
        _body(teams=[team]),
        _body(myTeam=team),
        _body(seasons=[{"season": 2026, "games": [_game(home=team)]}]),
        _body(seasons=[{"season": 2026, "games": [_game(away=team)]}]),
    ]
    for body in bodies:
        if fine:
            _ok(body)
        else:
            _bad(body)


@pytest.mark.parametrize(
    ("season", "fine"), [(1999, False), (2000, True), (2100, True), (2101, False)]
)
def test_seasons_run_2000_to_2100(season: int, fine: bool) -> None:
    body = _body(seasons=[{"season": season, "games": [_game()]}])
    if fine:
        _ok(body)
    else:
        _bad(body)


def test_one_to_six_seasons_are_taken() -> None:
    assert MAX_SEASONS == 6
    one = {"season": 2026, "games": [_game()]}
    _ok(_body(seasons=[one] * 6))
    _bad(_body(seasons=[one] * 7))
    _bad(_body(seasons=[]))


@pytest.mark.parametrize(("week", "fine"), [(0, False), (1, True), (22, True), (23, False)])
def test_weeks_run_one_to_twenty_two(week: int, fine: bool) -> None:
    assert MAX_WEEKS == 22
    body = _body(seasons=[{"season": 2026, "games": [_game(week=week)]}])
    if fine:
        _ok(body)
    else:
        _bad(body)


def test_a_season_holds_at_most_a_full_schedule_of_games() -> None:
    assert MAX_GAMES == 352
    _ok(_body(seasons=[{"season": 2026, "games": [_game()] * 352}]))
    _bad(_body(seasons=[{"season": 2026, "games": [_game()] * 353}]))


@pytest.mark.parametrize(
    ("score", "fine"),
    [
        (-100.0, True),
        (-100.5, False),
        (1000.0, True),
        (1000.5, False),
        ("NaN", False),
        ("Infinity", False),
    ],
)
def test_scores_run_minus_100_to_1000_and_are_finite(score: float | str, fine: bool) -> None:
    for side in ("homeScore", "awayScore"):
        body = _body(seasons=[{"season": 2026, "games": [_game(**{side: score})]}])
        if fine:
            _ok(body)
        else:
            _bad(body)


def test_left_out_runs_zero_to_every_game_of_six_seasons() -> None:
    top = MAX_GAMES * MAX_SEASONS
    assert _ok(_body()).left_out == 0
    assert _ok(_body(leftOut=0)).left_out == 0
    assert _ok(_body(leftOut=top)).left_out == top
    _bad(_body(leftOut=-1))
    _bad(_body(leftOut=top + 1))


def test_a_one_sided_zero_counts_and_only_seasons_with_games_are_counted() -> None:
    snap = _ok(
        _body(
            seasons=[
                {"season": 2026, "games": [_game(homeScore=0.0, awayScore=12.0)]},
                {"season": 2025, "games": [_game(homeScore=0.0, awayScore=0.0)]},
                {"season": 2024, "games": []},
            ],
            leftOut=3,
        )
    )
    result = espn_rivalries(snap)
    assert result.rivalries.games == 1
    assert result.seasons_read == 2
    assert result.left_out == 3
    assert result.teams == (1, 2)
    assert result.my_team is None


def test_my_team_in_the_league_is_kept() -> None:
    assert espn_rivalries(_ok(_body(myTeam=2))).my_team == 2


# --- store -----------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _value(team: int = 1) -> LeagueRivalries:
    games = [Game(2026, 1, team, team + 1, 10.0, 5.0)]
    return LeagueRivalries(rivalries(games), (team, team + 1), 1, 0)


def test_one_person_keeps_the_newest_ten_leagues() -> None:
    assert MAX_LEAGUES_PER_CALLER == 10
    store = RivalryStore(Clock())
    for n in range(11):
        store.put("me", f"L{n}", _value(), READ_AT)
    assert store.count("me") == 10
    assert store.get("me", "L0") is None
    assert store.get("me", "L1") is not None
    assert store.get("me", "L10") is not None


def test_putting_a_league_again_makes_it_the_newest() -> None:
    store = RivalryStore(Clock())
    for n in range(10):
        store.put("me", f"L{n}", _value(), READ_AT)
    store.put("me", "L0", _value(5), READ_AT)
    store.put("me", "L10", _value(), READ_AT)
    kept = store.get("me", "L0")
    assert kept is not None
    assert kept.value.teams == (5, 6)
    assert store.get("me", "L1") is None


def test_past_the_caller_cap_the_longest_idle_person_goes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store_module, "MAX_CALLERS", 2)
    store = RivalryStore(Clock())
    store.put("a", "L", _value(), READ_AT)
    store.put("b", "L", _value(), READ_AT)
    store.put("a", "M", _value(), READ_AT)
    store.put("c", "L", _value(), READ_AT)
    assert store.count("b") == 0
    assert store.count("a") == 2
    assert store.count("c") == 1


def test_a_league_lasts_exactly_seven_days() -> None:
    assert KEEP_SECONDS == 7 * 24 * 3600.0
    clock = Clock()
    store = RivalryStore(clock)
    store.put("me", "L", _value(), READ_AT)
    clock.now = KEEP_SECONDS - 0.001
    kept = store.get("me", "L")
    assert kept is not None
    assert kept.read_at == READ_AT
    assert store.count("me") == 1
    clock.now = KEEP_SECONDS
    assert store.get("me", "L") is None
    assert store.count("me") == 0
    assert store.forget("me") == 0


def test_only_the_stale_league_expires() -> None:
    clock = Clock()
    store = RivalryStore(clock)
    store.put("me", "old", _value(), READ_AT)
    clock.now = 100.0
    store.put("me", "new", _value(), READ_AT)
    clock.now = KEEP_SECONDS
    assert store.count("me") == 1
    assert store.get("me", "new") is not None


def test_forget_counts_and_drops_only_that_person() -> None:
    store = RivalryStore(Clock())
    store.put("me", "L", _value(), READ_AT)
    store.put("me", "M", _value(), READ_AT)
    store.put("you", "L", _value(), READ_AT)
    assert store.forget("me") == 2
    assert store.count("me") == 0
    assert store.get("you", "L") is not None
    assert store.get("nobody", "L") is None


def test_fields_a_newer_extension_adds_are_ignored_not_refused() -> None:
    body = _body(extra=1, seasons=[{"season": 2026, "extra": 2, "games": [_game(extra=3)]}])
    assert espn_rivalries(_ok(body)).rivalries.games == 1
    _bad(_body(teams="nope"))
