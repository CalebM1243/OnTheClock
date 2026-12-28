"""The route around :mod:`ontheclock.waivers.allowed`: which weeks count."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from ontheclock.api.allowed import _answer, _unread
from ontheclock.domain.enums import Position
from ontheclock.waivers.stats import SeasonStats

NOW = datetime(2026, 10, 20, tzinfo=UTC)


class Lines:
    """Week 1 and 3 readable, week 2 not; week 3's late game still to be played."""

    def now(self) -> datetime:
        return NOW

    async def pairs(self, season: int, week: int) -> list[tuple[str, str, datetime]]:
        past = NOW - timedelta(days=7)
        later = NOW + timedelta(days=1)
        return {
            1: [("KC", "BUF", past)],
            3: [("SF", "SEA", past), ("KC", "BUF", later)],
            4: [("KC", "SF", later)],
        }.get(week, [])


def _stats(weeks: int) -> SeasonStats:
    return SeasonStats(
        points=tuple({"a": 5.0} for _ in range(weeks)),
        positions={"a": Position.RB},
        teams_playing=tuple(frozenset() for _ in range(weeks)),
        teams_seen={"a": ((0, "KC"),)},
        preseason={},
    )


async def test_unread_weeks_are_named_and_unfinished_games_wait() -> None:
    answer = await _answer(Lines(), 2026, _stats(3))  # type: ignore[arg-type]
    assert (answer.weeks, answer.missing, answer.week, answer.early) == (2, [2], 4, False)
    assert answer.opponents == {"KC": "SF", "SF": "KC"}
    rb = answer.positions[1]
    assert rb.position == "RB"
    # KC at BUF in week 3 isn't over, so BUF has one game.
    assert {d.team: d.games for d in rb.defenses} == {"BUF": 1, "KC": 1, "SEA": 1, "SF": 1}


async def test_one_finished_week_is_too_early() -> None:
    answer = await _answer(Lines(), 2026, _stats(1))  # type: ignore[arg-type]
    assert answer.early
    assert answer.positions == []


def test_an_unread_season_says_so() -> None:
    answer = _unread()
    assert answer.unread
    assert answer.positions == []
