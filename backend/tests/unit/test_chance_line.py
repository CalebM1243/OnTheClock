"""A person's chance to win over a game day, as kept (issue #2182)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import BackgroundTasks, Request

from ontheclock.alerts_push.store import League
from ontheclock.api import chance_line as api_chance
from ontheclock.api.lineup import LineupOut
from ontheclock.api.security import Caller
from ontheclock.lineups.advice import Scoreboard, advise
from ontheclock.lineups.chance_line import (
    GAP,
    MAX_POINTS,
    Line,
    Reading,
    biggest_turn,
    comeback,
    in_game_window,
    scored_after,
    with_reading,
)
from ontheclock.lineups.chance_store import CHANCE_FILE, ChanceStore
from ontheclock.lineups.league import LineupTeam, LineupWeek
from ontheclock.sealing import DataKey
from ontheclock.waivers.matchup import Game, WeekLines

from .test_alerts_loop import SUNDAY, a_out, week
from .test_lineup_api import Rested

NOW = SUNDAY
TODAY = SUNDAY.date()


def _game(scored: dict[str, float] | None = None, number: int = 4) -> LineupWeek:
    held = week(a_out(), ["A", "C"], number=number)
    theirs = LineupTeam("2", "theirs", ("B",), ("B",))
    return replace(held, opponent=theirs, scored=scored or {})


def _add(line: Line | None, minute: float, mine: float, chance: float, **scored: float) -> Line:
    at = NOW + timedelta(minutes=minute)
    found = with_reading(line, _game(scored), Reading(mine, 0.0, chance), at)
    assert found is not None
    return found


@pytest.fixture
def lines() -> Iterator[ChanceStore]:
    held = ChanceStore()
    yield held
    held.close()


def test_a_sunday_with_a_comeback() -> None:
    line = _add(None, 0, 0.0, 0.38)
    line = _add(line, 5, 6.0, 0.2, A=6.0)
    line = _add(line, 9, 26.0, 0.71, A=6.0, C=20.0)
    assert [p.chance for p in line.points] == [0.38, 0.2, 0.71]
    assert line.points[2].scored == {"C": 20.0}  # only what changed
    assert scored_after(line.points) == {"A": 6.0, "C": 20.0}
    assert line.names["A"] == "Player A"
    assert comeback(line) == pytest.approx(0.51)


def test_at_most_one_a_minute_and_nothing_new_moves_the_end_on() -> None:
    line = _add(None, 0, 1.0, 0.5)
    assert with_reading(line, _game(), Reading(9.0, 0.0, 0.9), NOW + timedelta(seconds=30)) is None
    line = _add(line, 5, 1.0, 0.5)
    assert len(line.points) == 1
    assert line.points[0].until == NOW + timedelta(minutes=5)


def test_after_a_gap_the_same_chance_is_a_new_point() -> None:
    line = _add(None, 0, 1.0, 0.5)
    line = _add(line, GAP.total_seconds() / 60 + 1, 1.0, 0.5)
    assert len(line.points) == 2


def test_another_team_of_the_league_starts_over() -> None:
    line = replace(_add(None, 0, 1.0, 0.5), team_id="9")
    assert len(_add(line, 5, 2.0, 0.6).points) == 1


def test_a_full_line_loses_its_flattest_points_not_its_ends() -> None:
    line = None
    for i in range(MAX_POINTS + 5):
        line = _add(line, i, float(i), 0.5 if i % 2 else 0.6)
    assert line is not None
    assert len(line.points) == MAX_POINTS
    assert line.points[0].mine == 0.0
    assert line.points[-1].mine == float(MAX_POINTS + 4)


def test_the_window_is_around_a_kickoff() -> None:
    assert not in_game_window([NOW], NOW - timedelta(minutes=11))
    assert in_game_window([NOW], NOW - timedelta(minutes=9))
    assert in_game_window([NOW], NOW + timedelta(hours=4))
    assert not in_game_window([NOW], NOW + timedelta(hours=5))


@pytest.mark.parametrize("key", [None, DataKey("k" * 32)], ids=["plain", "sealed"])
def test_it_survives_a_restart_and_is_deleted_with_the_account(
    tmp_path: Path, key: DataKey | None
) -> None:
    path = tmp_path / CHANCE_FILE
    store = ChanceStore(path, key)
    line = _add(None, 0, 1.0, 0.5, A=1.0)
    store.update("a", "sleeper", "9", 2027, 4, lambda _: line, TODAY)
    store.close()
    again = ChanceStore(path, key)
    assert again.line("a", "sleeper", "9", 2027, 4) == line
    assert again.line("a", "espn", "9", 2027, 4) is None
    assert again.line("b", "sleeper", "9", 2027, 4) is None
    if key is not None:
        assert b"Player" not in path.read_bytes()
    assert again.delete_account("a") == 1
    assert again.count("a") == 0
    again.close()


def _always(line: Line) -> Callable[[Line | None], Line]:
    return lambda _: line


def test_the_last_three_weeks_and_the_best_comeback_stay(lines: ChanceStore) -> None:
    flat = _add(None, 0, 1.0, 0.6)
    best = _add(_add(None, 0, 1.0, 0.1), 5, 2.0, 0.9)
    for number in range(1, 9):
        held = best if number == 2 else flat
        lines.update("a", "sleeper", "9", 2027, number, _always(held), TODAY)
    kept = [n for n in range(1, 9) if lines.line("a", "sleeper", "9", 2027, n)]
    assert kept == [2, 6, 7, 8]


def test_an_account_has_a_limit(lines: ChanceStore, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ontheclock.lineups.chance_store.MAX_ROWS_PER_ACCOUNT", 2)
    line = _add(None, 0, 1.0, 0.5)
    for league in ("1", "2", "3"):
        lines.update("a", "sleeper", league, 2027, 4, lambda _: line, TODAY)
    assert lines.count("a") == 2


def test_a_season_far_from_the_servers_is_not_kept(lines: ChanceStore) -> None:
    line = _add(None, 0, 1.0, 0.5)
    lines.update("a", "sleeper", "9", 2027, 4, _always(line), TODAY)
    lines.update("a", "sleeper", "9", 2100, 4, _always(line), TODAY)
    assert lines.count("a") == 1


@pytest.mark.parametrize("limit", ["MAX_BYTES_PER_ACCOUNT", "MAX_BYTES"])
def test_what_is_kept_has_a_limit_in_bytes(
    lines: ChanceStore, monkeypatch: pytest.MonkeyPatch, limit: str
) -> None:
    line = _add(None, 0, 1.0, 0.5)
    lines.update("a", "sleeper", "1", 2027, 4, _always(line), TODAY)
    size = lines._db.execute("SELECT size FROM lines").fetchone()[0]
    monkeypatch.setattr(f"ontheclock.lineups.chance_store.{limit}", size * 2)
    for league in ("2", "3"):
        lines.update("a", "sleeper", league, 2027, 4, _always(line), TODAY)
    assert lines.count("a") == 2


def test_the_alerts_keep_the_chance_they_saw(lines: ChanceStore) -> None:
    app = SimpleNamespace(state=SimpleNamespace(chance_lines=lines))
    keep = api_chance.alert_keeper(app)  # type: ignore[arg-type]
    held = _game({"A": 3.0})
    said = replace(advise(held), odds_set=0.4, scoreboard=Scoreboard(3.0, 1.0, 1, 1, rough=False))
    kickoffs = {"BUF": NOW}
    keep(1, League("sleeper", "9"), held, said, kickoffs, NOW - timedelta(hours=2))
    keep(1, League("yahoo", "9"), held, said, kickoffs, NOW)
    assert lines.count("account:1") == 0
    keep(1, League("sleeper", "9"), held, said, kickoffs, NOW)
    line = lines.line("account:1", "sleeper", "9", 2027, 4)
    assert line is not None
    assert (line.points[0].mine, line.points[0].theirs, line.points[0].chance) == (3.0, 1.0, 0.4)


class Playing(Rested):
    def now(self) -> datetime:
        return NOW

    async def week(self, season: int, week: int) -> Any:
        return WeekLines({"BUF": Game(None, None, True, NOW)}, NOW)


@pytest.mark.parametrize(("account", "user", "rows"), [(None, None, 1), (7, "someone", 0)])
def test_the_lineup_answer_keeps_it_only_for_ones_own_team(
    lines: ChanceStore, account: int | None, user: str | None, rows: int
) -> None:
    caller = Caller(
        key="account:7",
        account=None if account is None else SimpleNamespace(id=account),  # type: ignore[arg-type]
    )
    request = SimpleNamespace(
        state=SimpleNamespace(caller=caller),
        app=SimpleNamespace(state=SimpleNamespace(chance_lines=lines, game_lines=Playing())),
    )
    out = SimpleNamespace(
        odds_set=0.4, live=SimpleNamespace(known=True, points=3.0, opponent_points=1.0)
    )
    background = BackgroundTasks()
    api_chance.chance_after(
        cast("Request", request), background, "sleeper", "9", _game(), cast("LineupOut", out), user
    )
    asyncio.run(background())
    assert lines.count("local" if account is None else "account:7") == rows


def test_the_biggest_turn_is_put_down_to_who_scored_most() -> None:
    line = _add(None, 0, 0.0, 0.5, A=0.0, B=0.0)
    line = _add(line, 5, 2.0, 0.38, A=2.0, B=0.0)
    line = _add(line, 9, 22.0, 0.71, A=4.0, B=18.0)
    turn = biggest_turn(line)
    assert turn is not None
    assert (turn.at, turn.before, turn.after) == (line.points[2].at, 0.38, 0.71)
    assert (turn.player, turn.by, turn.news) == ("Player B", 18.0, False)


def test_a_turn_with_no_points_is_news_and_names_nobody() -> None:
    line = _add(None, 0, 3.0, 0.6, A=3.0)
    line = _add(line, 5, 3.0, 0.31, A=3.0)
    turn = biggest_turn(line)
    assert turn is not None
    assert (turn.news, turn.player) == (True, None)


def test_a_step_nobody_saw_or_hardly_any_is_no_turn() -> None:
    line = _add(None, 0, 0.0, 0.5)
    line = _add(line, 5, 1.0, 0.52, A=1.0)
    line = _add(line, 5 + GAP.total_seconds() / 60 + 1, 30.0, 0.95, A=30.0)
    assert biggest_turn(line) is None
    assert biggest_turn(Line("1")) is None


def test_points_taken_back_are_said_as_lost() -> None:
    line = _add(None, 0, 9.0, 0.6, A=9.0)
    line = _add(line, 5, 3.0, 0.4, A=3.0)
    turn = biggest_turn(line)
    assert turn is not None
    assert (turn.player, turn.by) == ("Player A", -6.0)


def _asking(store: ChanceStore, account: int | None) -> Request:
    caller = Caller(
        key="account:7",
        account=None if account is None else SimpleNamespace(id=account),  # type: ignore[arg-type]
    )
    request = SimpleNamespace(
        state=SimpleNamespace(caller=caller),
        app=SimpleNamespace(state=SimpleNamespace(chance_lines=store, game_lines=Playing())),
    )
    return cast("Request", request)


@pytest.mark.parametrize("platform", ["sleeper", "espn"])
def test_the_line_is_read_back_by_the_one_it_was_kept_for(
    lines: ChanceStore, platform: str
) -> None:
    lines.update("account:7", platform, "9", 2027, 4, _always(_add(None, 0, 1.0, 0.4)), TODAY)
    route = getattr(api_chance, f"{platform}_chance_line")
    clock = cast("Any", Playing())
    out = asyncio.run(route(_asking(lines, 7), "9", 4, clock))
    assert (out.team_id, [p.chance for p in out.points], out.turn) == ("1", [0.4], None)
    assert out.kickoffs == [NOW]
    other = asyncio.run(route(_asking(lines, None), "9", 4, clock))
    assert (other.team_id, other.points) == ("", [])
    assert asyncio.run(route(_asking(lines, 7), "9", 5, clock)).points == []
