"""Whose part is growing (issue #2139). All rows are made up."""

from __future__ import annotations

import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.domain.enums import Position
from ontheclock.waivers import roles
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.usage_line import usage_weeks
from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _api, league


def row(
    player: str,
    snaps: int | None = 50,
    targets: int | None = 4,
    carries: int | None = 0,
    team: str = "SEA",
    position: str = "WR",
) -> SleeperStatRow:
    stats: dict[str, float] = {}
    if snaps is not None:
        stats |= {"off_snp": snaps, "tm_off_snp": 100}
    if targets is not None:
        stats["rec_tgt"] = targets
    if carries is not None:
        stats["rush_att"] = carries
    return SleeperStatRow.model_validate(
        {"player_id": player, "team": team, "stats": stats, "player": {"position": position}}
    )


def season(*players: Sequence[SleeperStatRow | None]) -> list[list[SleeperStatRow]]:
    """One list per player, week 1 first (``None``: a week he has no row, a bye)."""
    weeks = max(len(p) for p in players)
    return [[p[w] for p in players if w < len(p) and p[w] is not None] for w in range(weeks)]  # type: ignore[misc]


def only(rows: Sequence[SleeperStatRow | None], **more: Any) -> roles.Role:
    (found,) = roles.roles(season(rows), **more).rows
    return found


def test_a_rise_in_snaps_and_targets() -> None:
    found = only([row("a", 38, 3), row("a", 38, 3), row("a", 71, 8), row("a", 71, 8)])
    assert (found.way, found.weeks) == ("up", (3, 4))
    assert (found.snaps_before, found.snaps_now) == (38, 71)
    assert (found.targets_before, found.targets_now) == (3.0, 8.0)


def test_a_fall_and_a_change_too_small_to_list() -> None:
    fall = only([row("a", 70), row("a", 70), row("a", 40), row("a", 40)])
    assert fall.way == "down"
    assert not roles.roles(season([row("a", 50, 4)] * 2 + [row("a", 64, 7)] * 2)).rows
    assert roles.roles(season([row("a", 50, 4)] * 2 + [row("a", 65, 4)] * 2)).rows
    assert roles.roles(season([row("a", 50, 4)] * 2 + [row("a", 50, 8)] * 2)).rows


def test_a_bye_is_not_one_of_his_last_two_games() -> None:
    found = only([row("a", 30), row("a", 30), row("a", 60), None, row("a", 60)])
    assert found.weeks == (3, 5)


def test_a_game_he_left_hurt_is_left_out_and_said() -> None:
    games = [row("a", 30), row("a", 30), row("a", 60), row("a", 5, 0), row("a", 60)]
    found = only(games)
    assert (found.left_early, found.weeks, found.snaps_now) == ((4,), (3, 5), 60)


def test_three_games_are_not_enough() -> None:
    assert not roles.roles(season([row("a", 10), row("a", 80), row("a", 80)])).rows


def test_a_new_club_counts_only_its_games() -> None:
    games = [row("a", 30, team="DAL")] * 3 + [row("a", 80, team="NYG")] * 2
    out = roles.roles(season(games), {"a": "NYG"})
    assert not out.rows
    assert [(p.player_id, p.team, p.games) for p in out.new_team] == [("a", "NYG", 2)]
    assert not roles.roles(season(games), {"a": None}).rows


def test_a_missing_snap_count_is_not_counted_as_nothing() -> None:
    games = [row("a", None, 3)] * 2 + [row("a", None, 9)] * 2
    found = only(games)
    assert (found.snaps_before, found.snaps_now, found.way) == (None, None, "up")


def test_a_count_sleeper_leaves_out_is_zero() -> None:
    # Sleeper writes no zeros: a game on the field without a target has no field for it.
    found = only([row("a", 60, 4, None)] * 2 + [row("a", 60, None, None)] * 2)
    assert (found.targets_before, found.targets_now) == (4.0, 0.0)
    assert (found.carries_before, found.carries_now) == (0.0, 0.0)


def test_a_man_out_for_weeks_is_not_listed() -> None:
    other: list[SleeperStatRow | None] = [row("b", 50)] * 7
    games = [row("a", 20), row("a", 20), row("a", 80), row("a", 80)]
    assert roles.roles(season(games + [None] * 2, other[:6])).rows
    assert not roles.roles(season(games + [None] * 3, other)).rows


def test_a_new_club_he_has_not_played_for_is_not_listed() -> None:
    out = roles.roles(season([row("a", 40, team="DAL")] * 4), {"a": "NYG"})
    assert not out.rows
    assert not out.new_team


@pytest.mark.parametrize("position", ["QB", "K"])
def test_only_backs_receivers_and_tight_ends(position: str) -> None:
    games = [row("a", 20, position=position)] * 2 + [row("a", 90, position=position)] * 2
    assert not roles.roles(season(games)).rows


def test_the_figures_are_the_player_views() -> None:
    games = [row("a", 33, 2, 1), row("a", 41, 3, 2), row("a", 70, 7, 5), row("a", 74, 9, 6)]
    shown = usage_weeks({w: r.stats for w, r in enumerate(games, 1)}, Position.WR)
    found = only(games)
    assert found.snaps_now == round((shown[2].snaps + shown[3].snaps) / 2)  # type: ignore[operator]
    assert found.carries_before == 1.5


def test_the_biggest_change_is_first() -> None:
    small = [row("a", 40)] * 2 + [row("a", 60)] * 2
    big = [row("b", 20)] * 2 + [row("b", 80)] * 2
    assert [r.player_id for r in roles.roles(season(small, big)).rows] == ["b", "a"]


__all__ = ["league"]  # the Sleeper fixture, used by name

LISTED = {
    "a": SimpleNamespace(player_id="a", name="Alan Up", team="SEA", espn_id=11),
    "b": SimpleNamespace(player_id="b", name="Ben Down", team="SEA", espn_id=None),
}


def _ask(monkeypatch: pytest.MonkeyPatch, listed: Any = LISTED, **params: str) -> dict[str, Any]:
    weeks = season(
        [row("a", 30)] * 2 + [row("a", 70)] * 2,
        [row("b", 80, position="RB")] * 2 + [row("b", 30, position="RB")] * 2,
    )
    asked: list[tuple[str, int]] = []

    async def played(self: WaiverService, year: str, week: int) -> Any:
        asked.append((year, week))
        return lambda: weeks, 1

    monkeypatch.setattr(WaiverService, "played_rows", played)
    with _api() as api:
        api.app.state.sleeper_players = SimpleNamespace(positions=lambda: listed)  # type: ignore[attr-defined]
        response = api.get("/api/v1/nfl/roles", params=params)
    assert response.status_code == (200 if listed else 503), response.text
    body: dict[str, Any] = response.json()
    return body


@pytest.mark.parametrize(
    ("params", "names"),
    [
        ({}, ["Ben Down", "Alan Up"]),
        ({"way": "up"}, ["Alan Up"]),
        ({"position": "RB"}, ["Ben Down"]),
    ],
)
def test_the_route_names_who_changed(
    league: FakeSleeperAPI,
    monkeypatch: pytest.MonkeyPatch,
    params: dict[str, str],
    names: list[str],
) -> None:
    body = _ask(monkeypatch, LISTED, **params)
    assert [r["name"] for r in body["rows"]] == names
    assert (body["through"], body["enough"], body["startersRest"]) == (4, True, False)


def test_outside_the_season_there_is_nothing(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    league.responses["/state/nfl"] = {"season": "2027", "season_type": "pre", "week": 1}
    body = _ask(monkeypatch)
    assert (body["through"], body["rows"]) == (None, [])


def test_before_the_player_list_is_in_it_says_to_try_again(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert "Try again" in _ask(monkeypatch, {})["detail"]


def test_the_weeks_are_unpacked_once_until_one_is_read_again(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    weeks = season([row("a", 30)] * 2 + [row("a", 70)] * 2)
    unpacked: list[bool] = []
    generation = [1]

    def unpack() -> Any:
        unpacked.append(threading.current_thread() is loop_thread[0])
        time.sleep(0.2)
        return weeks

    async def played(self: WaiverService, year: str, week: int) -> Any:
        loop_thread[0] = threading.current_thread()
        return unpack, generation[0]

    loop_thread: list[threading.Thread | None] = [None]
    monkeypatch.setattr(WaiverService, "played_rows", played)
    with _api() as api, ThreadPoolExecutor(4) as people:
        api.app.state.sleeper_players = SimpleNamespace(positions=lambda: LISTED)  # type: ignore[attr-defined]

        def ask(_: int) -> int:
            return api.get("/api/v1/nfl/roles").status_code

        assert list(people.map(ask, range(4))) == [200] * 4  # all at once: one build
        assert ask(0) == 200
        assert unpacked == [False], "once, and never on the thread everyone waits for"
        generation[0] = 2
        assert ask(0) == 200
        assert len(unpacked) == 2
