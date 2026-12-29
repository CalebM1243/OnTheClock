"""What the one player left has to score, and how often he has (issue #2873)."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from types import SimpleNamespace
from typing import Any, cast

from ontheclock.api import need as route
from ontheclock.api import player as player_view
from ontheclock.api import waivers
from ontheclock.api.lineup import LineupLiveOut, LineupNameOut, LineupOut
from ontheclock.lineups.need import at_least, reached, step


def test_the_step_follows_the_scores() -> None:
    assert step([88.4, 101.9, 0.0]) == 0.1
    assert step([88.4, 101.92]) == 0.01


def test_what_he_needs() -> None:
    assert at_least(80.0, 93.5, 6.1, 0.1, ours=True) == 19.7
    # A tie takes one step more; so does theirs from behind.
    assert at_least(90.0, 90.0, 0.0, 0.1, ours=True) == 0.1
    assert at_least(99.3, 90.0, 2.0, 0.01, ours=False) == 11.31
    assert at_least(99.0, 90.0, 0.0, 0.1, ours=True) is None
    assert at_least(80.0, 90.0, 0.0, 0.1, ours=False) is None


def _asked(games: route.Games, player_id: str) -> list[float]:
    async def ask() -> list[float]:
        return list(await games(player_id))

    return asyncio.run(ask())


def test_games_reaching_it() -> None:
    assert reached([13.6, 13.5, 20.0, -1.0], 13.6) == 2


def _out(left: int, theirs: int | None, **live: object) -> LineupOut:
    one = LineupNameOut(name="A. Quarles", position="WR", player_id="7", team="BUF")
    # Built without checks: only the fields read here are given.
    board = cast("Any", LineupLiveOut).model_construct(
        points=80.0,
        opponent_points=93.5,
        left=left,
        opponent_left=theirs,
        left_names=[one] * left,
        opponent_left_names=[one] * (theirs or 0),
        known=True,
        **live,
    )
    return cast("LineupOut", cast("Any", LineupOut).model_construct(live=board, survive=None))


def _season(*points: float) -> route.Games:
    async def games(player_id: str) -> Sequence[float]:
        assert player_id == "7"
        return points

    return games


def test_the_one_player_left_is_counted() -> None:
    out = asyncio.run(route.needed(_out(1, 0), _season(14.0, 13.5, 21.0)))
    assert out.live is not None
    assert out.live.left_names is not None
    assert (out.live.left_names[0].reached, out.live.left_names[0].games) == (2, 3)


def test_nobody_is_counted_with_two_left_or_no_games() -> None:
    for out, games in ((_out(1, 1), _season(1.0)), (_out(1, None), _season(1.0))):
        assert asyncio.run(route.needed(out, games)) is out
    out = _out(1, 0)
    assert asyncio.run(route.needed(out, _season())) is out


def test_games_that_cannot_be_read_change_nothing() -> None:
    async def broken(player_id: str) -> Sequence[float]:
        raise ValueError(player_id)

    out = _out(1, 0)
    assert asyncio.run(route.needed(out, broken)) is out


def test_an_espn_leagues_games_come_from_the_callers_own_read(monkeypatch: Any) -> None:
    async def past(*args: object) -> tuple[object, None]:
        weeks = [SimpleNamespace(points=p) for p in (12.0, None, 3.5)]
        return SimpleNamespace(games=weeks), None

    held = {("me", "55"): object()}
    monkeypatch.setattr(player_view, "_espn_past", past)
    monkeypatch.setattr(waivers, "_caller_key", lambda request: "me")
    monkeypatch.setattr(
        waivers,
        "get_espn_store_of",
        lambda app: SimpleNamespace(get=lambda *key: held.get(key)),
    )
    request: Any = SimpleNamespace(app=None)
    service: Any = None
    assert _asked(route.espn_games(request, service, "55"), "7") == [12.0, 3.5]
    assert _asked(route.espn_games(request, service, "56"), "7") == []


def test_a_sleeper_leagues_games_are_the_weeks_he_scored(monkeypatch: Any) -> None:
    async def stats(service: object, league_id: str) -> tuple[int, object, bool]:
        return 2027, object() if league_id == "1" else None, False

    weeks = [SimpleNamespace(points=p) for p in (None, 8.0)]
    monkeypatch.setattr(player_view, "_sleeper_stats", stats)
    monkeypatch.setattr(route, "played_weeks", lambda stats, player_id: weeks)
    service: Any = None
    assert _asked(route.sleeper_games(service, "1"), "7") == [8.0]
    assert _asked(route.sleeper_games(service, "2"), "7") == []
