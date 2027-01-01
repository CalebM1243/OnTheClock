"""What stands out about a player (issue #2539): each fact comes from its page's code."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api import nfl_roles, standsout, touchdowns
from ontheclock.domain.enums import Position
from ontheclock.waivers.stats import SeasonStats

NOW = datetime(2026, 10, 20, tzinfo=UTC)
YEAR = datetime.now(UTC).year
SEASON = YEAR if datetime.now(UTC).month >= 9 else YEAR - 1

LISTED = {
    "wr": SleeperPlayer("wr", "Wide One", Position.WR, "KC", espn_id=1),
    "qb": SleeperPlayer("qb", "Quarter One", Position.QB, "KC", espn_id=2),
    "k": SleeperPlayer("k", "Kick One", Position.K, "KC", espn_id=3),
}
REQUEST: Any = SimpleNamespace(
    app=SimpleNamespace(
        state=SimpleNamespace(sleeper_players=SimpleNamespace(positions=lambda: LISTED))
    )
)


def _line(player: str) -> touchdowns.TouchdownLineOut:
    return touchdowns.TouchdownLineOut(
        player_id=player, name="n", position="WR", team="KC", games=6, touchdowns=9,
        expected=6.0, difference=3.0, points=90, expected_points=70,
    )  # fmt: skip


ROW = nfl_roles.RoleOut(
    player_id="wr", espn_id=1, name="Wide One", position="WR", team="KC", way="up",
    weeks=[5, 6], snaps_before=55, snaps_now=78, targets_before=4.0, targets_now=8.0,
    carries_before=0, carries_now=0, left_early=[],
)  # fmt: skip


def _pages(
    monkeypatch: pytest.MonkeyPatch,
    *,
    listed: tuple[str, ...] = (),
    role: bool = False,
    season: int = SEASON,
) -> list[str]:
    """The two pages' answers; returns the Touchdown luck groups asked for."""
    asked: list[str] = []

    async def luck(request: Any, position: str, weeks: str) -> touchdowns.TouchdownLuckOut:
        asked.append(position)
        more = [_line(p) for p in listed]
        return touchdowns.TouchdownLuckOut(season=season, through_week=6, more=more, fewer=[])

    async def roles(request: Any, position: Any, way: Any) -> nfl_roles.NflRolesOut:
        return nfl_roles.NflRolesOut(
            through=6, enough=True, starters_rest=False,
            rows=[ROW] if role else [], new_team=[],
        )  # fmt: skip

    monkeypatch.setattr(touchdowns, "touchdown_luck", luck)
    monkeypatch.setattr(nfl_roles, "nfl_roles", roles)
    return asked


class Lines:
    """Weeks 1 and 2 are over, KC beating BUF and SF beating SEA; then ``coming``."""

    def __init__(self, coming: dict[int, str | None]) -> None:
        self.coming = coming

    def now(self) -> datetime:
        return NOW

    async def pairs(self, season: int, week: int) -> list[tuple[str, str, datetime]]:
        if week <= 2:
            past = NOW - timedelta(days=7 * (3 - week))
            return [("KC", "BUF", past), ("SF", "SEA", past)]
        other = self.coming.get(week)
        return [] if other is None else [("KC", other, NOW + timedelta(days=7 * week))]


def _stats(weeks: int = 2) -> SeasonStats:
    """A receiver of BUF's and one of KC's: what each gave the other."""
    return SeasonStats(
        points=tuple({"a": 20.0, "b": 3.0} for _ in range(weeks)),
        positions={"a": Position.WR, "b": Position.WR},
        teams_playing=tuple(frozenset() for _ in range(weeks)),
        teams_seen={"a": ((0, "KC"),), "b": ((0, "BUF"),)},
        preseason={},
    )


async def _facts(key: str | None, lines: Any = None, weeks: int = 2) -> dict[str, Any]:
    stats = None if lines is None else _stats(weeks)
    season = None if lines is None else SEASON
    found = await standsout.stands_out(REQUEST, key, lines=lines, season=season, stats=stats)
    return {f.kind: f for f in found or []}


AHEAD = Lines({3: "BUF", 4: "BUF", 5: "DEN"})


async def test_nothing_stands_out(monkeypatch: pytest.MonkeyPatch) -> None:
    _pages(monkeypatch)
    assert await standsout.stands_out(REQUEST, "wr") is None


async def test_the_touchdown_numbers_are_the_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = _pages(monkeypatch, listed=("wr",))
    facts = await _facts("wr")
    assert list(facts) == ["touchdowns"]
    td = facts["touchdowns"]
    assert (td.scored, td.expected, td.thrown, asked) == (9, 6.0, False, ["wr"])


async def test_a_quarterback_is_looked_up_thrown_first(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = _pages(monkeypatch, listed=("qb",))
    assert (await _facts("qb"))["touchdowns"].thrown is True
    assert asked == ["qb"]


async def test_last_seasons_file_says_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _pages(monkeypatch, listed=("wr",), season=SEASON - 1)
    assert await _facts("wr") == {}


async def test_the_role_is_the_playing_time_row(monkeypatch: pytest.MonkeyPatch) -> None:
    _pages(monkeypatch, role=True)
    role = (await _facts("wr"))["role"]
    assert (role.way, role.by, role.snaps_before, role.snaps_now) == ("up", "snaps", 55, 78)
    assert (role.targets_before, role.targets_now) == (4.0, 8.0)


async def test_a_small_move_in_snaps_is_listed_for_the_touches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _pages(monkeypatch)
    row = ROW.model_copy(update={"snaps_now": 57})

    async def roles(request: Any, position: Any, way: Any) -> nfl_roles.NflRolesOut:
        return nfl_roles.NflRolesOut(
            through=6, enough=True, starters_rest=False, rows=[row], new_team=[]
        )

    monkeypatch.setattr(nfl_roles, "nfl_roles", roles)
    assert (await _facts("wr"))["role"].by == "touches"


async def test_two_of_the_next_three_give_up_the_most(monkeypatch: pytest.MonkeyPatch) -> None:
    _pages(monkeypatch)
    ahead = (await _facts("wr", AHEAD))["ahead"]
    # With four defenses, all are among the ten: both ends would hold; the most is said.
    assert (ahead.way, ahead.count, ahead.of) == ("most", 2, 3)


async def test_a_bye_is_skipped_and_the_last_weeks_count_what_is_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _pages(monkeypatch)
    bye = (await _facts("wr", Lines({3: "BUF", 5: "SEA", 6: "SF"})))["ahead"]
    assert (bye.count, bye.of) == (3, 3)
    last = (await _facts("wr", Lines({18: "BUF"})))["ahead"]
    assert (last.count, last.of) == (1, 1)


async def test_no_ahead_after_the_season_or_too_early(monkeypatch: pytest.MonkeyPatch) -> None:
    _pages(monkeypatch)
    assert await _facts("wr", Lines({})) == {}
    assert await _facts("wr", AHEAD, weeks=1) == {}


async def test_all_three(monkeypatch: pytest.MonkeyPatch) -> None:
    _pages(monkeypatch, listed=("wr",), role=True)
    assert list(await _facts("wr", AHEAD)) == ["touchdowns", "role", "ahead"]


async def test_a_kicker_and_a_player_with_no_match_have_no_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = _pages(monkeypatch, listed=("k",), role=True)
    for key in ("k", "nobody", None):
        assert await standsout.stands_out(REQUEST, key) is None
    assert asked == []


async def test_a_slow_or_failed_part_is_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    _pages(monkeypatch, listed=("wr",))

    async def stuck(request: Any, position: Any, way: Any) -> None:
        await asyncio.sleep(60)

    monkeypatch.setattr(nfl_roles, "nfl_roles", stuck)
    monkeypatch.setattr(standsout, "PART_SECONDS", 0.05)
    assert list(await _facts("wr")) == ["touchdowns"]
