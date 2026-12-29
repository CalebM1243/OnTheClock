"""When a game is over, by the scores feed (docs/LINEUP.md, "During the games"): made-up
games on one Sunday."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast

import pytest

from ontheclock.api.lineup import get_lineups
from ontheclock.api.playoff_odds import _lines_of
from ontheclock.lineups.game_clock import KEEP, Clock, GameClock, Told
from ontheclock.lineups.game_ends import SETTLE, SHORTEST, as_told
from ontheclock.lineups.live import GAME, OVER, STILL_LEFT, live_week, share_left
from ontheclock.waivers.matchup import WeekLines
from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _api, _matchups
from tests.unit.test_lineup_live import SUNDAY_1, SUNDAY_4, _games, _Lines, _player, _week
from tests.unit.test_trades_api import LEAGUE, ROUTE, league

__all__ = ["league"]  # the Sleeper fixture, used by name

ENDED = SUNDAY_1 + timedelta(minutes=180)
"""Three hours after kickoff, as most games do."""
GAMES = _games(EAR=SUNDAY_1, LAT=SUNDAY_4)


def _on(time: str | None) -> Mapping[str, Clock]:
    return {"EAR": Clock("OPP", 10, 7, "on", time, SUNDAY_1)}


def _left(told: Told, now: datetime, read_at: datetime | None = None) -> float:
    games = as_told(GAMES, told, now, read_at)
    assert games is not None
    assert games.games["LAT"] is GAMES.games["LAT"]
    return share_left(games.games["EAR"].kickoff, read_at or now)


def test_a_finished_game_is_over_two_minutes_later() -> None:
    told = Told(over={"EAR": ENDED})
    assert _left(told, ENDED + SETTLE - timedelta(seconds=1)) > 0.0
    assert _left(told, ENDED + SETTLE) == 0.0
    assert _left(told, ENDED + timedelta(hours=9)) == 0.0


def test_a_game_nobody_told_about_stays_as_it_was() -> None:
    assert as_told(GAMES, Told(), ENDED) is GAMES
    assert as_told(None, Told(over={"EAR": ENDED}), ENDED) is None


def test_a_feed_that_ends_a_game_too_soon_is_not_believed() -> None:
    told = Told(over={"EAR": SUNDAY_1 + timedelta(minutes=5)})
    assert _left(told, SUNDAY_1 + timedelta(minutes=60)) > 0.5
    assert _left(told, SUNDAY_1 + SHORTEST) == 0.0


def test_first_seen_over_late_at_night_ends_it_no_later_than_before() -> None:
    """After a restart the server sees a noon game over at ten."""
    late = SUNDAY_1 + timedelta(hours=9)
    assert _left(Told(over={"EAR": late}), late) == 0.0


def test_points_read_before_the_end_go_with_the_game_as_it_was_then() -> None:
    """An ESPN league's points are as old as the last visit."""
    told = Told(over={"EAR": ENDED})
    now = ENDED + timedelta(minutes=30)
    for read_at in (SUNDAY_1 - timedelta(hours=1), SUNDAY_1 + timedelta(hours=1)):
        assert as_told(GAMES, told, now, read_at) is GAMES
    assert _left(told, now, ENDED + timedelta(minutes=10)) == 0.0


def test_a_game_held_up_past_four_hours_is_still_on() -> None:
    now = SUNDAY_1 + OVER + timedelta(minutes=10)
    assert _left(Told(clocks=_on("Q3 7:30")), now) == pytest.approx(22.5 / 60)
    assert _left(Told(clocks=_on("Q4 0:20")), now) == pytest.approx(STILL_LEFT)
    assert _left(Told(clocks=_on(None)), now) == pytest.approx(STILL_LEFT)
    # Not by the clock of now where the points are old.
    old = now - timedelta(minutes=30)
    assert as_told(GAMES, Told(clocks=_on("Q3 7:30")), now, old) is GAMES


def test_a_game_far_behind_its_time_counts_by_its_clock() -> None:
    now = SUNDAY_1 + timedelta(minutes=130)  # a third left by the kickoff
    assert _left(Told(clocks=_on("Q2 15:00")), now) == pytest.approx(0.75)
    assert as_told(GAMES, Told(clocks=_on("Q3 7:30")), now) is GAMES  # about on time
    assert as_told(GAMES, Told(clocks=_on("Q4 2:00")), now) is GAMES  # ahead of it
    # Held up before the first play: begun, so its players stay locked.
    held = as_told(GAMES, Told(clocks=_on("Q1 15:00")), now)
    assert held is not None
    assert held.games["EAR"].kickoff < now


def test_a_postponed_game_is_still_to_come() -> None:
    now = SUNDAY_1 + timedelta(hours=1)
    games = as_told(GAMES, Told(postponed=frozenset({"EAR"})), now)
    assert games is not None
    assert games.games["EAR"].postponed
    assert not games.as_played(now).started("EAR", now)


def test_the_odds_settle_when_the_last_game_ends() -> None:
    week = _week(
        [_player("a", "EAR", 12.0), _player("b", "EAR", 12.0)],
        ("a",),
        ("b",),
        scored={"a": 20.0, "b": 21.0},
    )
    now = ENDED + SETTLE
    before = live_week(week, GAMES, now).live
    after = live_week(week, as_told(GAMES, Told(over={"EAR": ENDED}), now), now).live
    assert before is not None
    assert after is not None
    assert (set(before.pending), set(before.finished)) == ({"a", "b"}, set())
    assert (set(after.pending), set(after.finished)) == (set(), {"a", "b"})
    assert set(after.share.values()) == {0.0}


# ---------------------------------------------------------------------- what is remembered


def _row(over: bool, **changes: object) -> dict[str, Any]:
    game = {
        "away_team": "KC", "home_team": "BUF", "away_score": 20, "home_score": 17,
        "is_over": over, "is_in_progress": not over, "quarter": "4", "quarter_num": 4,
        "time_remaining": "02:00", **changes,
    }  # fmt: skip
    return {"status": changes.get("status", "in_game"), "metadata": game}


class _Feed:
    def __init__(self) -> None:
        self.now = ENDED
        self.answer: object = [_row(False)]
        self.clock = GameClock(self._read, lambda: self.now)

    async def _read(self, season: int, week: int) -> object:
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def told(self, answer: object, week: int = 9) -> Told:
        self.answer, self.now = answer, self.now + KEEP
        return asyncio.run(self.clock.told(2026, week))


def test_the_end_is_when_it_was_first_seen_and_outlives_a_failed_read() -> None:
    feed = _Feed()
    assert feed.told([_row(False)]).over == {}
    first = feed.told([_row(True)])
    seen = feed.now
    assert first.over == {"KC": seen, "BUF": seen}
    assert feed.told([_row(True)]).over == first.over
    down = feed.told(RuntimeError("down"))
    assert (down.over, down.clocks) == (first.over, {})
    assert feed.told([_row(False)], week=10).over == {}
    # Said to be over by mistake: on again, and its real end counts.
    assert feed.told([_row(False)]).over == {}
    assert feed.told([_row(True)]).over == {"KC": feed.now, "BUF": feed.now}


def test_a_game_over_at_the_first_look_ended_before_it() -> None:
    """Somebody opens the app an hour after the noon games: nobody is left."""
    feed = _Feed()
    told = feed.told([_row(True)])
    assert told.over == {"KC": feed.now - SETTLE, "BUF": feed.now - SETTLE}
    late = _Feed()
    late.told([_row(False)])
    late.now += timedelta(hours=1)
    assert set(late.told([_row(True)]).over.values()) == {late.now - SETTLE}


def test_a_postponed_games_old_time_is_not_shown(league: FakeSleeperAPI) -> None:
    clubs = ("KC", "BUF", "SF", "DAL", "PHI", "MIA")
    games = _games(**{**dict.fromkeys(clubs, SUNDAY_1), "KC": SUNDAY_4, "BUF": SUNDAY_4})
    matchups = _matchups(["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"])
    league.responses[f"/league/{LEAGUE}/matchups/9"] = matchups

    def shown(status: str) -> set[str]:
        async def feed(season: int, week: int) -> object:
            return [_row(False, away_team="KC", home_team="BUF", status=status,
                         is_in_progress=False)]  # fmt: skip

        with _api() as api:
            api.app.state.game_lines = _Lines(games, SUNDAY_1 + timedelta(hours=1))  # type: ignore[attr-defined]
            api.app.state.game_clock = GameClock(feed)  # type: ignore[attr-defined]
            body = api.get(f"{ROUTE}/lineup", params={"user": "me_user"}).json()
        seats = [seat["player"] for seat in body["best"] if seat["player"]]
        return {p["team"] for p in seats if p.get("kickoff")}

    assert shown("pre_game") == {"KC"}
    assert shown("postponed") == set()


def test_a_postponed_game_is_told() -> None:
    row = _row(False, status="postponed", is_in_progress=False)
    assert _Feed().told([row]).postponed == {"KC", "BUF"}


def test_the_weeks_remembered_are_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ontheclock.lineups.game_clock.MOST_WEEKS_OVER", 2)
    feed = _Feed()
    for week in (1, 2, 3):
        feed.told([_row(True)], week=week)
    assert feed.told(RuntimeError("down"), week=3).over
    assert feed.told(RuntimeError("down"), week=1).over == {}


# -------------------------------------------------------------------------------- the page


def _page(league: FakeSleeperAPI, games: WeekLines, now: datetime, over: bool) -> dict[str, Any]:
    matchups = _matchups(["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"])
    matchups[0]["players_points"] = {"q1": 21.5, "r1": 3.0, "w1": 7.0}
    matchups[1]["players_points"] = {"q2": 26.0, "r2": 1.0, "w2": 4.0}
    league.responses[f"/league/{LEAGUE}/matchups/9"] = matchups
    ended = now - timedelta(minutes=3)

    async def feed(season: int, week: int) -> object:
        pairs = (("KC", "BUF"), ("SF", "DAL"), ("PHI", "MIA"))
        return [_row(over, away_team=a, home_team=h) for a, h in pairs]

    clock = GameClock(feed, lambda: ended)
    with _api() as api:
        api.app.state.game_lines = _Lines(games, now)  # type: ignore[attr-defined]
        api.app.state.game_clock = clock  # type: ignore[attr-defined]
        asyncio.run(clock.told(2026, 9))
        response = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert response.status_code == 200, response.text
    found: dict[str, Any] = response.json()
    return found


@pytest.mark.parametrize("over", [True, False])
def test_nobody_is_left_once_every_game_is_final(league: FakeSleeperAPI, over: bool) -> None:
    games = _games(**{t: SUNDAY_1 for t in ("KC", "BUF", "SF", "DAL", "PHI", "MIA")})
    body = _page(league, games, SUNDAY_1 + GAME, over)
    if over:
        assert (body["live"]["left"], body["live"]["opponentLeft"]) == (0, 0)
        assert body["oddsSet"] == 1.0
    else:
        assert body["live"]["left"] > 0
        assert 0.5 < body["oddsSet"] < 1.0


def test_the_playoff_odds_end_a_game_by_the_same_feed(league: FakeSleeperAPI) -> None:
    """The odds read every team as the Lineup tab does, so the two can't disagree."""
    matchups = _matchups(["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"])
    for entry in matchups:
        entry["players_points"] = dict.fromkeys(entry["starters"], 5.0)
    league.responses[f"/league/{LEAGUE}/matchups/9"] = matchups
    clubs = ("KC", "BUF", "SF", "DAL", "PHI", "MIA")
    now = SUNDAY_1 + GAME

    def spread(over: bool) -> float:
        async def feed(season: int, week: int) -> object:
            pairs = zip(clubs[::2], clubs[1::2], strict=True)
            return [_row(over, away_team=a, home_team=h) for a, h in pairs]

        clock = GameClock(feed, lambda: now - timedelta(minutes=3))
        lines = _Lines(_games(**dict.fromkeys(clubs, SUNDAY_1)), now)
        with _api() as api:
            api.app.state.game_lines = lines  # type: ignore[attr-defined]
            api.app.state.game_clock = clock  # type: ignore[attr-defined]
            request: Any = SimpleNamespace(app=api.app)
            read: Any = _lines_of(get_lineups(request), cast("Any", lines), cast("Any", api.app))
            _, found, note = asyncio.run(read(LEAGUE))
        assert note is None
        assert found
        sides = [line.side for line in found.values() if line.side is not None]
        return float(sum(side.total().variance for side in sides))

    assert spread(over=False) > spread(over=True) == 0.0
