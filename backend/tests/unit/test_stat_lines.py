"""What each player has done in his game, on his row of a Sleeper league's lineups
(:mod:`ontheclock.lineups.stat_lines`, :mod:`ontheclock.api.stat_lines`). Made-up feeds,
and one real one cut to the fields read."""

from __future__ import annotations

import asyncio
import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from ontheclock.api.lineup import LineupPlayerOut
from ontheclock.api.stat_lines import any_scored, with_lines
from ontheclock.features import STAT_LINES
from ontheclock.lineups.stat_lines import KEEP, MOST_ROWS, STALE, StatLines, parse_lines
from ontheclock.waivers.player_games import stat_line
from tests.conftest import FakeSleeperAPI
from tests.unit.test_game_clock import _players
from tests.unit.test_lineup_api import _api, _matchups, league
from tests.unit.test_lineup_live import AFTER, THURSDAY, _games, _Lines
from tests.unit.test_trades_api import LEAGUE, ROUTE

__all__ = ["league"]  # the Sleeper fixture, used by name

AT = datetime(2026, 12, 27, 3, 0, tzinfo=UTC)
DOT = " \u00b7 "
BACK = {
    "rush_att": 13.0,
    "rush_yd": 78.0,
    "rush_td": 1.0,
    "rec": 1.0,
    "rec_tgt": 2.0,
    "rec_yd": 14.0,
}


def test_a_row_line_has_no_targets_and_no_snaps() -> None:
    stats = {**BACK, "off_snp": 30.0, "tm_off_snp": 40.0}
    assert stat_line(stats, short=True) == DOT.join(["13 car, 78 yds, 1 TD", "1 rec, 14 yds"])
    assert stat_line(stats) == DOT.join(
        ["13 car, 78 yds, 1 TD", "1 rec (2 tgt), 14 yds", "75% snaps"]
    )


def test_thrown_to_with_nothing_caught_is_no_row_line() -> None:
    thrown = {"rec_tgt": 2.0}
    assert stat_line(thrown, short=True) is None
    assert stat_line(thrown) == "0 rec (2 tgt), 0 yds"
    # With carries beside it, the carries are the line.
    assert stat_line({**thrown, "rush_att": 3.0, "rush_yd": 9.0}, short=True) == "3 car, 9 yds"


def test_each_kind_of_player_gets_a_row_line() -> None:
    passer = {"pass_att": 18.0, "pass_cmp": 14.0, "pass_yd": 97.0, "pass_int": 1.0}
    assert stat_line(passer, short=True) == "14/18 pass, 97 yds, 1 INT"
    assert stat_line({"fga": 2.0, "fgm": 1.0, "xpa": 1.0, "xpm": 1.0}, short=True) == (
        "1/2 FG, 1/1 XP"
    )
    assert stat_line({"pts_allow": 10.0, "sack": 2.0}, short=True) == "10 pts allowed, 2 sacks"


def test_rows_that_are_not_stats_are_left_out() -> None:
    raw: list[object] = [
        {"player_id": "1", "stats": BACK},
        {"player_id": "2", "stats": {"gms_active": 1.0}},  # nothing a line is made of
        {"player_id": "3", "stats": None},
        {"player_id": "4"},
        {"player_id": 5, "stats": BACK},
        {"player_id": "", "stats": BACK},
        {"stats": BACK},
        "words",
        None,
        {"player_id": "6", "stats": {"rec": True, "rec_yd": "many", "rush_att": float("nan")}},
        {"player_id": "7", "stats": {"rec": 2, "rec_yd": 30}},  # whole numbers count
    ]
    assert parse_lines(raw) == {
        "1": DOT.join(["13 car, 78 yds, 1 TD", "1 rec, 14 yds"]),
        "7": "2 rec, 30 yds",
    }
    assert parse_lines({"player_id": "1"}) == {}
    assert parse_lines(None) == {}


def test_a_feed_far_too_long_is_refused() -> None:
    with pytest.raises(ValueError, match="rows"):
        parse_lines([{}] * (MOST_ROWS + 1))


def test_the_feed_as_it_looked_during_a_live_game() -> None:
    """Sleeper's public week stats on 2026-12-27 03:00Z, Washington at Minnesota in its third
    quarter, cut to those clubs and the fields read."""
    path = Path(__file__).parents[1] / "fixtures" / "sleeper_week_stats" / "live-2026-12-27.json"
    lines = parse_lines(json.loads(path.read_text()))
    assert lines["MIN"] == "10 pts allowed, 2 sacks"
    assert lines["1166"] == DOT.join(["14/18 pass, 97 yds", "1 car, 1 yds, 1 TD"])
    assert all(len(line) <= 60 for line in lines.values())
    assert 15 <= len(lines) <= 52


class _Feed:
    def __init__(self) -> None:
        self.calls = 0
        self.fails = False
        self.now = AT
        self.yards = 78.0

    async def __call__(self, season: int, week: int) -> object:
        self.calls += 1
        await asyncio.sleep(0)
        if self.fails:
            raise OSError("down")
        return [{"player_id": "1", "stats": {"rush_att": 13.0, "rush_yd": self.yards}}]


def test_one_read_per_thirty_seconds_however_many_ask() -> None:
    feed = _Feed()
    lines = StatLines(feed, lambda: feed.now)

    async def many() -> None:
        found = await asyncio.gather(*(lines.week(2026, 16) for _ in range(200)))
        assert all(f == {"1": "13 car, 78 yds"} for f in found)

    async def run() -> None:
        await many()
        feed.now += KEEP - timedelta(seconds=1)
        await many()
        assert feed.calls == 1
        feed.now += timedelta(seconds=1)
        await many()
        assert feed.calls == 2

    asyncio.run(run())


def test_a_new_read_brings_the_new_line() -> None:
    feed = _Feed()
    lines = StatLines(feed, lambda: feed.now)

    async def run() -> None:
        assert await lines.week(2026, 16) == {"1": "13 car, 78 yds"}
        feed.now, feed.yards = feed.now + KEEP, 90.0
        assert await lines.week(2026, 16) == {"1": "13 car, 90 yds"}

    asyncio.run(run())


def test_a_feed_that_fails_keeps_the_last_read_for_three_minutes_then_nothing() -> None:
    feed = _Feed()
    lines = StatLines(feed, lambda: feed.now)

    async def run() -> None:
        good = await lines.week(2026, 16)
        feed.fails = True
        feed.now += KEEP
        assert await lines.week(2026, 16) == good
        assert await lines.week(2026, 16) == good
        assert feed.calls == 2  # a failure is kept too
        feed.now = AT + STALE - timedelta(seconds=1)
        assert await lines.week(2026, 16) == good
        feed.now = AT + STALE + KEEP  # the next read after that one's half minute
        assert await lines.week(2026, 16) == {}
        # And it comes back with the feed.
        feed.fails, feed.now = False, feed.now + KEEP
        assert await lines.week(2026, 16) == good

    asyncio.run(run())


def test_a_feed_that_never_answered_gives_nothing() -> None:
    feed = _Feed()
    feed.fails = True
    lines = StatLines(feed, lambda: feed.now)
    assert asyncio.run(lines.week(2026, 16)) == {}


def test_a_feed_that_hangs_costs_three_seconds_at_most() -> None:
    async def hangs(season: int, week: int) -> object:
        await asyncio.sleep(3600)
        return []

    async def run() -> dict[str, str]:
        return await asyncio.wait_for(StatLines(hangs).week(2026, 16), 5)

    assert asyncio.run(run()) == {}


def test_only_a_few_weeks_are_held() -> None:
    feed = _Feed()
    lines = StatLines(feed, lambda: feed.now)

    async def run() -> None:
        for week in range(1, 8):
            await lines.week(2026, week)
        assert len(lines._kept) <= 4

    asyncio.run(run())


def _man(player_id: str, scored: float | None) -> LineupPlayerOut:
    return LineupPlayerOut(
        player_id=player_id,
        name=player_id,
        position="RB",
        team="WAS",
        injury=None,
        projected=10.0,
        low=3.0,
        high=18.0,
        scored=scored,
    )


class _Seats(BaseModel):
    seats: list[LineupPlayerOut | None]
    note: str = ""


def test_a_line_goes_only_to_a_player_with_points() -> None:
    answer = _Seats(seats=[_man("1", 9.2), _man("2", None), None, _man("3", 0.0)])
    found = with_lines(answer, {"1": "13 car, 78 yds", "2": "never shown", "9": "nobody"})
    assert [p and p.line for p in found.seats] == ["13 car, 78 yds", None, None, None]
    # Nothing to add: the very same object.
    assert with_lines(answer, {}) is answer
    assert with_lines(answer, {"9": "nobody"}) is answer


def test_whether_anybody_has_points() -> None:
    assert not any_scored(_Seats(seats=[_man("2", None), None]))
    assert any_scored(_Seats(seats=[_man("2", None), _man("1", 0.0)]))
    assert not any_scored("words")


def _answer(league: FakeSleeperAPI, lines: StatLines, route: str = "lineup") -> dict[str, Any]:
    teams = {t: THURSDAY for t in ("KC", "BUF", "SF", "DAL", "PHI", "MIA")}
    matchups = _matchups(["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"])
    matchups[0]["players_points"] = {"q1": 21.5, "r1": 3.0, "w1": 7.0}
    matchups[1]["players_points"] = {"q2": 10.0, "r2": 1.0}
    league.responses[f"/league/{LEAGUE}/matchups/9"] = matchups
    with _api() as api:
        api.app.state.game_lines = _Lines(_games(**teams), AFTER)  # type: ignore[attr-defined]
        api.app.state.stat_lines = lines  # type: ignore[attr-defined]
        response = api.get(f"{ROUTE}/{route}{'&' if '?' in route else '?'}user=me_user")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    body.pop("projectionsAt", None)
    return body


async def _week(season: int, week: int) -> object:
    assert (season, week) == (2026, 9)
    return [
        {"player_id": "q1", "stats": {"pass_att": 30.0, "pass_cmp": 21.0, "pass_yd": 250.0}},
        {"player_id": "r2", "stats": {"rush_att": 4.0, "rush_yd": 9.0}},
        {"player_id": "nobody", "stats": BACK},
    ]


async def _down(season: int, week: int) -> object:
    raise OSError("down")


@pytest.mark.parametrize("route", ["lineup", "lineup/matchup"])
def test_the_answer_shows_the_lines_and_no_other_number_changes(
    league: FakeSleeperAPI, route: str
) -> None:
    without = _answer(league, StatLines(_down), route)
    with_them = _answer(league, StatLines(_week), route)
    assert not any("line" in p for p in _players(without))
    shown = {p["playerId"]: p["line"] for p in _players(with_them) if "line" in p}
    assert shown["q1"] == "21/30 pass, 250 yds"
    if route == "lineup/matchup":
        assert shown["r2"] == "4 car, 9 yds"  # the other side's players too
    assert all("scored" in p for p in _players(with_them) if "line" in p)
    stripped = copy.deepcopy(with_them)
    for extra in ("moments", "momentsSince"):  # "Just now" needs the same read
        stripped.pop(extra, None)
    for player in _players(stripped):
        player.pop("line", None)
    assert stripped == without


def test_the_feed_is_not_asked_before_anybody_has_points(league: FakeSleeperAPI) -> None:
    asked = 0

    async def counted(season: int, week: int) -> object:
        nonlocal asked
        asked += 1
        return []

    league.responses[f"/league/{LEAGUE}/matchups/9"] = _matchups(
        ["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"]
    )
    with _api() as api:
        api.app.state.stat_lines = StatLines(counted)  # type: ignore[attr-defined]
        response = api.get(f"{ROUTE}/lineup", params={"user": "me_user"})
    assert response.status_code == 200, response.text
    assert not any("scored" in p for p in _players(response.json()))
    assert asked == 0


def test_switched_off_nobody_has_a_line(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ONTHECLOCK_FEATURES", f"{STAT_LINES}=off")
    body = _answer(league, StatLines(_week))
    assert not any("line" in p for p in _players(body))


def test_just_now_names_what_changed_between_two_reads(league: FakeSleeperAPI) -> None:
    now = [AFTER]
    rows: list[dict[str, Any]] = [{"player_id": "q1", "stats": {}}]

    async def feed(season: int, week: int) -> object:
        return rows

    lines = StatLines(feed, now=lambda: now[0])
    first = _answer(league, lines, "lineup/matchup")
    assert first["moments"] == []  # a starting point, not a list of what was
    now[0] += KEEP
    rows = [
        {"player_id": "q1", "stats": {"rec": 3.0, "rec_yd": 40.0}},
        {"player_id": "r2", "stats": {"rec": 1.0, "rec_yd": 6.0}},  # under 2 points
        {"player_id": "w1", "stats": {"rec": 2.0, "rec_yd": 11.0}},
    ]
    body = _answer(league, lines, "lineup/matchup")
    assert [(m["playerId"], m["side"], m["words"], m["points"]) for m in body["moments"]] == [
        ("q1", "mine", "3 catches, 40 yards", 3.0),
        ("w1", "mine", "2 catches, 11 yards", 2.0),
    ]
    assert datetime.fromisoformat(body["momentsSince"]) == AFTER
    assert "moments" not in _answer(league, lines, "lineup")


def test_another_team_s_game_has_no_just_now(league: FakeSleeperAPI) -> None:
    lines = StatLines(_week)
    _answer(league, lines, "lineup/matchup")
    assert "moments" not in _answer(league, lines, "lineup/matchup?team=2")
