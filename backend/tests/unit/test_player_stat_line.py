"""What a player did in one game, in a line (:func:`ontheclock.waivers.player_games.stat_line`),
and where the player view reads it from (:meth:`WeeklyStatsStore.stats_of`)."""

from __future__ import annotations

import math

import httpx

from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.waivers.live_form import WeeklyStatsStore
from ontheclock.waivers.player_games import played_weeks, stat_line
from ontheclock.waivers.stats import SeasonStats
from tests.conftest import FakeSleeperAPI

DOT = " \u00b7 "


def test_a_receiver_leads_with_his_catches_and_ends_with_his_snaps() -> None:
    line = stat_line(
        {
            "rec": 6.0,
            "rec_tgt": 8.0,
            "rec_yd": 94.0,
            "rec_td": 1.0,
            "rush_att": 1.0,
            "rush_yd": 12.0,
            "off_snp": 52.0,
            "tm_off_snp": 64.0,
        }
    )
    assert line == DOT.join(["6 rec (8 tgt), 94 yds, 1 TD", "1 car, 12 yds", "81% snaps"])


def test_a_back_leads_with_his_carries() -> None:
    line = stat_line(
        {"rush_att": 18.0, "rush_yd": 92.0, "rush_td": 2.0, "rec": 1.0, "rec_tgt": 1.0}
    )
    assert line == DOT.join(["18 car, 92 yds, 2 TD", "1 rec (1 tgt), 0 yds"])


def test_a_quarterback_has_his_passes_and_what_went_wrong() -> None:
    line = stat_line(
        {
            "pass_cmp": 24.0,
            "pass_att": 35.0,
            "pass_yd": 289.4,
            "pass_td": 2.0,
            "pass_int": 1.0,
            "rush_att": 4.0,
            "rush_yd": -3.0,
        }
    )
    assert line == DOT.join(["24/35 pass, 289 yds, 2 TD, 1 INT", "4 car, -3 yds"])


def test_a_kicker_and_a_clubs_defense_get_their_own() -> None:
    assert stat_line({"fgm": 3.0, "fga": 4.0, "xpm": 2.0, "xpa": 2.0}) == ("3/4 FG, 2/2 XP")
    assert stat_line({"xpm": 1.0}) == "1/1 XP"
    assert (
        stat_line({"pts_allow": 17.0, "sack": 3.0, "int": 1.0, "fum_rec": 1.0, "def_td": 1.0})
        == "17 pts allowed, 3 sacks, 2 takeaways, 1 TD"
    )
    assert stat_line({"pts_allow": 0.0, "sack": 1.0}) == "0 pts allowed, 1 sack"


def test_nothing_is_said_where_nothing_is_known() -> None:
    assert stat_line({}) is None
    assert stat_line({"pts_std": 4.0, "gms_active": 1.0}) is None
    assert stat_line({"idp_tkl": 7.0, "sack": 1.0}) is None  # a defender: not rated
    assert stat_line({"off_snp": 30.0, "tm_off_snp": 60.0}) is None  # snaps alone say little


def test_targets_and_snaps_that_cannot_be_right_are_left_out() -> None:
    assert stat_line({"rec": 5.0, "rec_tgt": 3.0, "rec_yd": 40.0}) == "5 rec, 40 yds"
    assert stat_line({"rec": 0.0, "rec_tgt": 2.0}) == "0 rec (2 tgt), 0 yds"
    assert stat_line({"rush_att": 2.0, "rush_yd": 9.0, "off_snp": 70.0, "tm_off_snp": 60.0}) == (
        "2 car, 9 yds"
    )
    assert stat_line({"rush_att": 2.0, "rush_yd": math.nan, "tm_off_snp": math.inf}) == (
        "2 car, 0 yds"
    )


def test_only_a_week_with_points_gets_its_line() -> None:
    stats = SeasonStats(
        points=({"a": 9.0}, {}),
        positions={},
        teams_playing=(frozenset(), frozenset()),
        teams_seen={},
        preseason={},
    )
    lines = {1: {"rush_att": 3.0, "rush_yd": 20.0}, 2: {"rush_att": 1.0}}
    assert [g.line for g in played_weeks(stats, "a", lines)] == ["3 car, 20 yds", None]
    assert [g.line for g in played_weeks(stats, "a")] == [None, None]


def _row(pid: str, **stats: float) -> dict[str, object]:
    return {"player_id": pid, "team": "KC", "stats": stats, "player": {"position": "RB"}}


async def test_the_store_gives_one_players_weeks_as_he_was_scored(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        week = int(request.url.path.rsplit("/", 1)[1])
        rows = [_row("other", rec=1.0), _row("him", rush_att=float(week)), _row("him", rec=9.0)]
        return httpx.Response(200, json=rows[:1] if week == 2 else rows)

    fake_sleeper.router.get(url__regex=r".*/stats/nfl/.*").mock(side_effect=answer)
    async with SleeperClient() as client:
        store = WeeklyStatsStore(client)
        assert store.stats_of("2026", 4, "him") == {}  # nothing read yet
        await store.read("2026", 4)
        assert store.stats_of("2026", 4, "him") == {1: {"rush_att": 1.0}, 3: {"rush_att": 3.0}}
        assert store.stats_of("2025", 4, "him") == {}  # another season is not this one
        assert store.stats_of("2026", 5, "him") == {}  # a week that is not held
        assert store.stats_of("2026", 4, "nobody") == {}
