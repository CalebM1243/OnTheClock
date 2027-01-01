"""Who is close to a mark (#2219), worked by hand. Players, clubs and numbers are made up."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest

from ontheclock.lineups import milestones as worked
from ontheclock.lineups.career_build import built, listed
from ontheclock.lineups.milestone_reads import Reads, parse_people
from ontheclock.lineups.milestone_stats import (
    STATS,
    Career,
    Counts,
    Game,
    Past,
    kept_career,
    parse_week,
)
from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _api, league

__all__ = ["league"]  # the Sleeper fixture, used by name

NOBODY = Career(2025, {})


def counts(**made: int) -> Counts:
    return tuple(made.get(name, 0) for name in STATS)


def game(team: str = "GB", **made: int) -> dict[str, Game]:
    return {"p": Game(team, counts(**made))}


def season(*weekly: int, stat: str = "rush_yd") -> list[dict[str, Game]]:
    return [{"p": Game("GB", counts(**{stat: yards}))} for yards in weekly]


def person(**more: Any) -> dict[str, worked.Person]:
    given = {"name": "Al Stone", "position": "RB", "team": "GB", "years": 1, **more}
    return {"p": worked.Person(**given)}


def club(left: int = 3, over: bool = False, on: bool = False, opponent: str | None = "CHI") -> Any:
    return {"GB": worked.Club(left, over, on, opponent)}


def said(found: Sequence[worked.Mark]) -> list[tuple[str, str, int, int]]:
    return [(m.kind, m.stat, m.mark, m.missing) for m in found]


def marks(
    weeks: list[dict[str, Game]],
    clubs: Any = None,
    career: Career = NOBODY,
    people: Mapping[str, worked.Person] | None = None,
) -> list[worked.Mark]:
    return worked.marks(people or person(years=None), clubs or club(), weeks, career, 2026)


# Fifteen weeks of games and then the one being played: week 16.
def late(before: int, live: int) -> list[dict[str, Game]]:
    each, rest = divmod(before, 15)
    return [*season(*[each] * 14, each + rest), game(rush_yd=live)]


@pytest.mark.parametrize(("live", "missing"), [(0, 40), (39, 1), (40, 0), (41, 0)])
def test_one_yard_short_exactly_there_and_just_past(live: int, missing: int) -> None:
    [found] = marks(late(960, live))
    assert (found.mark, found.have, found.missing) == (1000, 960 + live, missing)
    assert found.average == 64.0  # 960 in 15: the game still on isn't in it


def test_a_loss_of_yards_takes_the_mark_back() -> None:
    assert said(marks(late(960, 42))) == [("season", "rush_yd", 1000, 0)]
    assert said(marks(late(960, 38))) == [("season", "rush_yd", 1000, 2)]


def test_a_mark_passed_in_an_earlier_week_is_not_said_again() -> None:
    assert marks(late(1001, 5)) == []


def test_within_reach_is_two_of_his_games() -> None:
    # 64 a game: 128 short is in reach, 129 isn't.
    assert [m.missing for m in marks(late(872, 0), career=NOBODY)] == []
    weeks = [*season(*[60] * 15), game()]
    assert [m.missing for m in marks(weeks)] == [100]
    assert marks([*season(*[57] * 15), game()]) == []  # 145 short of 1,000


def test_one_touchdown_is_always_in_reach_for_a_man_who_has_scored() -> None:
    weeks = [*season(3, 3, 3, *[0] * 12, stat="rush_td"), game(rec_td=0)]
    weeks[3] = game(rec_td=0, rush_td=0)
    [found] = marks(weeks)
    assert (found.stat, found.mark, found.missing, found.average) == ("td", 10, 1, 0.6)


def test_a_finished_game_counts_in_his_average_and_not_in_the_games_left() -> None:
    [found] = marks(late(896, 64), clubs=club(left=2, over=True))
    assert (found.missing, found.average, found.games_left) == (40, 60.0, 2)


def test_nothing_is_within_reach_with_no_game_left() -> None:
    assert marks(late(960, 0), clubs=club(left=0, over=True)) == []
    assert said(marks(late(960, 40), clubs=club(left=0, over=True))) == [
        ("season", "rush_yd", 1000, 0)
    ]


def test_a_club_on_its_bye_still_has_games_left() -> None:
    weeks = [*season(*[64] * 14), {}, {}]
    [found] = marks(weeks, clubs=club(left=2, opponent=None))
    assert (found.missing, found.average, found.games_left) == (104, 64.0, 2)


def test_week_18_is_the_last_game() -> None:
    weeks = [*season(*[57] * 17), game(rush_yd=10)]
    [found] = marks(weeks, clubs=club(left=1))
    assert (found.mark, found.missing, found.games_left) == (1000, 21, 1)


def test_two_clubs_in_one_season_add_up() -> None:
    weeks = [*season(*[64] * 7), *[game("CHI", rush_yd=64)] * 8, game()]
    assert [(m.have, m.missing) for m in marks(weeks)] == [(960, 40)]


def test_before_week_12_a_season_mark_is_only_a_pace() -> None:
    weeks = [*season(100, 100, 100, 100), game()]  # week 5
    found = marks(weeks, clubs=club(left=13))
    # 400 and 13 games of 100: past 1,500, short of 2,000.
    assert said(found) == [("pace", "rush_yd", 1500, 1100)]


def test_there_is_no_pace_from_three_games() -> None:
    assert marks([*season(150, 150, 150), game()]) == []


def past(*seasons: int, stat: str = "rush_yd", clubs: tuple[str, ...] = ("GB",)) -> Career:
    kept = {2025 - i: counts(**{stat: yards}) for i, yards in enumerate(seasons)}
    return Career(2025, {"p": Past(kept, frozenset(clubs))})


def test_a_career_number_and_his_best_season() -> None:
    weeks = [*season(*[80] * 14, 80), game()]  # 1,200 so far
    found = marks(weeks, career=past(1249, 2500), people=person(years=2))
    # 3,749 before and 1,200 now: 51 short of 5,000. His best is 2,500, far off.
    assert said(found) == [("career", "rush_yd", 5000, 51)]
    found = marks(weeks, career=past(1249, 900), people=person(years=2))
    assert said(found) == [("best", "rush_yd", 1250, 50)]


@pytest.mark.parametrize("years", [None, 18])
def test_a_career_older_than_the_stats_gets_no_career_number(years: int | None) -> None:
    weeks = [*season(*[80] * 15), game()]
    assert marks(weeks, career=past(1249, 2500), people=person(years=years)) == []


def test_a_file_from_an_older_season_says_no_career_number() -> None:
    weeks = [*season(*[80] * 15), game()]
    old = Career(2024, past(1249, 2500).players)
    assert marks(weeks, career=old, people=person(years=2)) == []


def test_a_rookie_has_his_whole_career_without_the_file() -> None:
    weeks = [*season(*[330] * 15), game()]  # 4,950 passing... of rushing, for the test
    found = marks(weeks, people=person(years=0))
    assert ("career", "rush_yd", 5000, 50) in said(found)


def test_the_nearest_is_first_and_what_is_reached_before_it() -> None:
    weeks = [*season(*[64] * 15), game()]
    other = {"q": Game("GB", counts(rec_yd=99))}
    weeks = [{**week, **other} for week in weeks[:-1]] + [
        {**weeks[-1], "q": Game("GB", counts(rec_yd=15))}
    ]
    people = {**person(years=None), "q": worked.Person("Bo", "WR", "GB")}
    found = marks(weeks, people=people)
    assert [(m.player_id, m.mark, m.missing) for m in found] == [("q", 1500, 0), ("p", 1000, 40)]


@pytest.mark.parametrize(
    ("born", "today", "turns"),
    [
        (date(2000, 12, 27), date(2026, 12, 27), (date(2026, 12, 27), 26)),
        (date(2000, 1, 2), date(2026, 12, 28), (date(2027, 1, 2), 27)),
        (date(2000, 1, 4), date(2026, 12, 28), None),
        (date(2000, 2, 29), date(2027, 2, 26), (date(2027, 2, 28), 27)),
        (date(2000, 2, 29), date(2028, 2, 26), (date(2028, 2, 29), 28)),
    ],
)
def test_birthdays_of_the_next_seven_days(
    born: date, today: date, turns: tuple[date, int] | None
) -> None:
    found = worked.birthdays(person(born=born), season(120), today)
    assert [(b.on, b.age) for b in found] == ([turns] if turns else [])


def test_a_player_who_has_done_little_is_not_named() -> None:
    today = date(2026, 12, 27)
    assert worked.birthdays(person(born=today), season(99), today) == []


@pytest.mark.parametrize(
    ("weeks", "clubs_kept", "opponent", "named"),
    [
        (season(120), ("CHI",), "CHI", True),
        ([game("CHI", rush_yd=120), game()], (), "CHI", True),  # traded in season
        (season(120), ("DET",), "CHI", False),  # never played for it
        (season(120), ("GB",), None, False),  # a bye
    ],
)
def test_a_game_against_a_former_club(
    weeks: list[dict[str, Game]], clubs_kept: tuple[str, ...], opponent: str | None, named: bool
) -> None:
    career = past(10, clubs=clubs_kept)
    found = worked.former_clubs(person(), club(opponent=opponent), weeks, career)
    assert [f.club for f in found] == ([opponent] if named else [])


def row(player_id: str = "p", team: str = "GB", **stats: float) -> dict[str, Any]:
    return {"player_id": player_id, "team": team, "stats": {"gp": 1, **stats}}


def test_only_who_played_is_read_from_a_week() -> None:
    rows = [row(rush_yd=12.0, rec=2), row("bench", gp=0), {"player_id": "x"}, "junk"]
    assert parse_week(rows) == {"p": Game("GB", counts(rush_yd=12, rec=2))}
    with pytest.raises(ValueError, match="rows"):
        parse_week([row()] * 10_001)


def test_the_player_list_keeps_skill_players_on_a_club() -> None:
    player = {"position": "RB", "team": "GB", "full_name": "Al Stone", "years_exp": 2}
    raw = {
        "p": {**player, "birth_date": "2000-05-01", "injury_status": "Out"},
        "k": {**player, "position": "K"},
        "free": {**player, "team": None},
    }
    assert parse_people(raw) == {
        "p": worked.Person("Al Stone", "RB", "GB", date(2000, 5, 1), 2, "Out")
    }


def test_the_career_file_is_built_from_the_weeks() -> None:
    wanted = listed({"p": {"position": "RB", "team": "GB"}, "old": {"position": "RB"}})
    weeks = [(2024, game("CHI", rush_yd=10)), (2024, game(rush_yd=5)), (2025, game(rec=1))]
    assert built(2025, weeks, wanted)["players"] == {
        "p": [
            {"2024": list(counts(rush_yd=15)), "2025": list(counts(rec=1))},
            ["CHI", "GB"],
        ]
    }


def test_the_file_that_ships_has_the_totals_of_the_record() -> None:
    career = kept_career()
    henry = career.players["3198"].seasons.values()
    assert career.through == 2025
    assert sum(season[0] for season in henry) == 13_018  # his rushing yards after 2025


def test_a_week_is_kept_and_an_old_copy_stands_in() -> None:
    now = 0.0
    asked: list[int] = []
    down = False

    async def week(season: int, number: int) -> object:
        asked.append(number)
        if down:
            raise OSError("down")
        return [row(rush_yd=number)]

    async def players() -> object:
        raise OSError("down")

    async def run() -> None:
        nonlocal now, down
        reads = Reads(week, players, monotonic=lambda: now)
        assert [w["p"].counts[0] for w in await reads.before(2026, 3)] == [1, 2]
        await reads.before(2026, 3)
        assert sorted(asked) == [1, 2]
        now, down = 7 * 3600.0, True
        assert len(await reads.before(2026, 3)) == 2
        with pytest.raises(OSError, match="down"):
            await reads.before(2026, 4)
        with pytest.raises(OSError, match="down"):
            await reads.people()

    asyncio.run(run())


class _Schedule:
    async def pairs(self, season: int, week: int) -> list[tuple[str, str, datetime]]:
        return [("GB", "CHI", datetime(2030, 1, 1, tzinfo=UTC))] if week >= 9 else []


class _Clock:
    async def games(self, season: int, week: int) -> None:
        return None


def _serve(league: FakeSleeperAPI, missing: int | None = None) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 9}
    league.responses["/players/nfl"] = {
        "p": {"position": "RB", "team": "GB", "full_name": "Al Stone", "years_exp": 0}
    }

    def week(request: httpx.Request) -> httpx.Response:
        number = int(request.url.path.rsplit("/", 1)[1])
        if number == missing:
            return httpx.Response(404)
        return httpx.Response(200, json=[row(rush_yd=120)] if number < 9 else [])

    league.router.get(url__regex=r".*/stats/nfl/.*").mock(side_effect=week)


def _ask() -> tuple[int, dict[str, Any], str | None]:
    with _api() as api:
        api.app.state.game_lines = _Schedule()  # type: ignore[attr-defined]
        api.app.state.game_clock = _Clock()  # type: ignore[attr-defined]
        response = api.get("/api/v1/milestones")
    return response.status_code, response.json(), response.headers.get("cache-control")


def test_the_route_answers_without_a_key_and_is_kept(league: FakeSleeperAPI) -> None:
    _serve(league)
    status, body, cache = _ask()
    assert (status, body["week"], body["live"], cache) == (200, 9, False, "public, max-age=300")
    [first] = [m for m in body["marks"] if (m["kind"], m["stat"]) == ("pace", "rush_yd")]
    assert (first["player"]["name"], first["have"], first["gamesLeft"]) == ("Al Stone", 960, 10)
    assert first["mark"] == 2000  # 960 and ten games of 120: 2,160
    assert body["former"] == []


def test_a_week_that_cannot_be_read_is_no_answer(league: FakeSleeperAPI) -> None:
    _serve(league, missing=3)
    status, body, _ = _ask()
    assert (status, body["detail"]) == (503, "Couldn't read this week's numbers. Try again.")


def test_after_the_regular_season_the_lists_are_empty(league: FakeSleeperAPI) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "post", "week": 1}
    status, body, _ = _ask()
    assert (status, body["week"], body["marks"]) == (200, None, [])
