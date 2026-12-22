"""Sleeper season projections into league baselines.

Every row here is made up, in the shape of Sleeper's payload (a list of rows with
``player_id``, ``player``, ``stats``, ``company``, ``season``, ``week``,
``updated_at``). Real payloads are never committed: the numbers belong to the company
that supplies them to Sleeper.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from ontheclock import cli, sleeper_cli
from ontheclock.adapters.errors import NotFoundError, UnexpectedPayloadError
from ontheclock.adapters.sleeper import SleeperDraftSource
from ontheclock.adapters.sleeper import client as client_module
from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL, SleeperClient
from ontheclock.adapters.sleeper.projections import (
    MAX_ROWS,
    STANDARD,
    STAT_ROWS,
    SleeperStatRow,
    league_points,
    league_table,
    position_of,
    season_baselines,
    standard_check,
)
from ontheclock.domain.enums import Position
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import ScoringSettings
from ontheclock.engine import DraftEngine
from ontheclock.recommend.live import advise_draft
from ontheclock.valuation.value import MAX_POINTS
from tests.conftest import FakeSleeperAPI, load_sleeper

QB, RB, WR, TE, K, DEF = (
    Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF
)  # fmt: skip


def raw_row(
    player_id: str,
    position: str | None,
    stats: dict[str, Any] | None,
    *,
    name: tuple[str, str] = ("Test", "Player"),
    fantasy_positions: list[str] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "player_id": player_id,
        "player": {
            "first_name": name[0],
            "last_name": name[1],
            "position": position,
            "fantasy_positions": fantasy_positions or ([position] if position else []),
            "team": "AAA",
        },
        "stats": stats,
        "company": "madeup",
        "category": "proj",
        "season": "2027",
        "season_type": "regular",
        "week": None,
        "updated_at": 1_800_000_000_000,
    } | extra


def with_standard_points(stats: dict[str, float]) -> dict[str, float]:
    """The stats plus the totals Sleeper would give them."""
    std = sum(STANDARD.get(key, 0.0) * amount for key, amount in stats.items())
    rec = stats.get("rec", 0.0)
    return stats | {"pts_std": std, "pts_half_ppr": std + rec / 2, "pts_ppr": std + rec}


# 1,000 yards (100), 8 touchdowns (48), one fumble lost (-2): 146 standard points.
CATCHER = with_standard_points(
    {"rec": 80.0, "rec_yd": 1000.0, "rec_td": 8.0, "rec_fd": 50.0, "fum_lost": 1.0, "gp": 17.0}
)
# 4,000 yards (160), 30 touchdowns (120), 10 interceptions (-10), 300 rushing (30): 300.
PASSER = with_standard_points(
    {"pass_yd": 4000.0, "pass_td": 30.0, "pass_int": 10.0, "rush_yd": 300.0}
)
END = with_standard_points({"rec": 60.0, "bonus_rec_te": 60.0, "rec_yd": 700.0, "rec_td": 5.0})
# Projected for sacks (40), interceptions (24) and fumble recoveries (16) only: 80.
DEFENSE = with_standard_points({"sack": 40.0, "int": 12.0, "fum_rec": 8.0, "gp": 1.0})
ROWS = [
    raw_row("11", "WR", CATCHER, name=("Wide", "Catcher")),
    raw_row("12", "QB", PASSER, name=("Pocket", "Passer")),
    raw_row("13", "TE", END, name=("Tight", "End")),
    raw_row("AAA", "DEF", DEFENSE, name=("Anytown", "Aces")),
    raw_row("14", "RB", {"adp_ppr": 999.0, "gp": 17.0}, name=("Deep", "Reserve")),
]


def parsed(rows: list[dict[str, Any]] | None = None) -> list[SleeperStatRow]:
    return STAT_ROWS.validate_python(ROWS if rows is None else rows)


def row(stats: dict[str, Any] | None, position: str | None = "WR") -> SleeperStatRow:
    return parsed([raw_row("1", position, stats)])[0]


def points_by_name(rows: list[SleeperStatRow], scoring: ScoringSettings) -> dict[str, float]:
    return {one.name: one.points for one in season_baselines(rows, scoring).baselines}


# -------------------------------------------------------------------------- payload


def test_rows_are_read_leniently() -> None:
    rows = STAT_ROWS.validate_python(
        [
            {"player_id": 4046, "stats": {"rec": 3, "pts_std": "12", "gp": None, "x": True}},
            {
                "player_id": "DEN",
                "stats": None,
                "player": {"first_name": None, "position": 7, "fantasy_positions": "WR"},
                "company": 5,
                "week": "",
                "updated_at": "1800000000000",
                "something_new": {"a": 1},
            },
            {"player_id": "9", "stats": {"rec_yd": float("inf"), "rec_td": float("nan")}},
        ]
    )
    assert rows[0].player_id == "4046"
    assert rows[0].stats == {"rec": 3.0}  # text, nulls and booleans are not amounts
    assert rows[0].player is None
    assert rows[1].stats == {}
    assert rows[1].player is not None
    assert (rows[1].player.position, rows[1].player.fantasy_positions) == (None, ())
    assert (rows[1].company, rows[1].week, rows[1].updated_at) == (None, None, 1_800_000_000_000)
    assert rows[2].stats == {}


def test_a_whole_number_too_large_to_be_a_number_is_dropped_not_an_error() -> None:
    huge = int("1" + "0" * 400)
    rows = STAT_ROWS.validate_python([{"player_id": "1", "stats": {"pts_std": 10, "rec": huge}}])
    assert rows[0].stats == {"pts_std": 10.0}
    as_json = '[{"player_id": "1", "stats": {"pts_std": 10, "rec": 1' + "0" * 400 + "}}]"
    assert STAT_ROWS.validate_json(as_json)[0].stats == {"pts_std": 10.0}


@pytest.mark.parametrize("bad", [{"stats": {}}, {"player_id": None}, {"player_id": ""}, "row"])
def test_a_row_without_a_player_id_is_not_a_row(bad: Any) -> None:
    with pytest.raises(ValidationError):
        STAT_ROWS.validate_python([bad])


def test_a_player_fills_one_of_the_lineups_positions_if_he_can() -> None:
    assert position_of(parsed([raw_row("1", "WR", {})])[0]) is WR
    # A fullback is listed as "FB" and plays as a running back.
    assert position_of(parsed([raw_row("1", "FB", {}, fantasy_positions=["RB"])])[0]) is RB
    # A cornerback who also plays receiver is a receiver in a league without IDP.
    both = parsed([raw_row("1", "DB", {}, fantasy_positions=["DB", "WR"])])[0]
    assert position_of(both) is WR
    assert position_of(parsed([raw_row("1", "DB", {})])[0]) is Position.DB
    assert position_of(parsed([raw_row("1", "P", {})])[0]) is None
    assert position_of(parsed([{"player_id": "1"}])[0]) is None


# -------------------------------------------------------------------------- scoring


def test_standard_labels_give_sleepers_own_totals() -> None:
    rows = parsed()
    for label_points, key in ((0.0, "pts_std"), (0.5, "pts_half_ppr"), (1.0, "pts_ppr")):
        table = league_table(ScoringSettings(points_per_reception=label_points))
        for one in rows[:4]:
            assert league_points(one, table) == pytest.approx(one.stats[key])
    assert league_points(rows[4], dict(STANDARD)) is None  # nobody projects him


def test_a_leagues_own_table_moves_points_by_what_it_pays_differently() -> None:
    # Half a point per catch, 7 for a receiving touchdown, a point per first down, and
    # a lost fumble costs 1 instead of 2.
    league = dict(STANDARD) | {"rec": 0.5, "rec_td": 7.0, "rec_fd": 1.0, "fum_lost": -1.0}
    points = points_by_name(parsed(), ScoringSettings(raw=league))
    # The first downs are the corrected ones (0.0418 a receiving yard), not the 50 listed.
    assert points["Wide Catcher"] == pytest.approx(146.0 + 40.0 + 8.0 + 41.8 + 1.0)
    assert points["Tight End"] == pytest.approx(100.0 + 30.0 + 5.0)
    assert points["Pocket Passer"] == pytest.approx(300.0)
    # The same as scoring his stats outright with the league's table.
    stats = CATCHER | {"rec_fd": 41.8}
    outright = sum(league.get(key, 0.0) * amount for key, amount in stats.items())
    assert points["Wide Catcher"] == pytest.approx(outright)


def test_the_named_settings_score_a_draft_that_has_no_league_table() -> None:
    mock = ScoringSettings(points_per_reception=1.0, passing_td_points=6.0, te_reception_bonus=0.5)
    points = points_by_name(parsed(), mock)
    assert points["Pocket Passer"] == pytest.approx(300.0 + 2.0 * 30.0)
    assert points["Tight End"] == pytest.approx(100.0 + 60.0 + 0.5 * 60.0)
    assert points["Wide Catcher"] == pytest.approx(146.0 + 80.0)


def test_a_defense_is_scored_like_everyone_else() -> None:
    assert points_by_name(parsed(), ScoringSettings())["Anytown Aces"] == 80.0
    generous = dict(STANDARD) | {"sack": 1.5, "int": 3.0}
    board = season_baselines(parsed(), ScoringSettings(raw=generous))
    aces = next(one for one in board.baselines if one.name == "Anytown Aces")
    assert aces.points == pytest.approx(80.0 + 0.5 * 40.0 + 1.0 * 12.0)
    assert (aces.player_id, aces.position) == ("sleeper:AAA", DEF)


def test_a_total_that_is_more_than_its_stats_is_adjusted_not_rebuilt() -> None:
    # A real season's defense: Sleeper's total has parts its row does not add up to.
    season = DEFENSE | {"pts_std": 150.0, "pts_allow_7_13": 5.0}
    rows = parsed([raw_row("AAA", "DEF", season, name=("Anytown", "Aces"), category="stat")])
    assert points_by_name(rows, ScoringSettings()) == {"Anytown Aces": 150.0}
    league = dict(STANDARD) | {"sack": 1.5, "pts_allow_7_13": 5.0}
    assert points_by_name(rows, ScoringSettings(raw=league)) == {
        "Anytown Aces": pytest.approx(150.0 + 0.5 * 40.0 + 1.0 * 5.0)
    }


def test_a_table_that_pays_individual_defenders_does_not_pay_a_two_way_player() -> None:
    # A receiver who also plays cornerback is projected for tackles. IDP formats are
    # not supported, so a table's rules for them never apply.
    stats = with_standard_points({"rec": 50.0, "rec_yd": 600.0}) | {"idp_tkl": 64.0}
    rows = parsed([raw_row("1", "DB", stats, fantasy_positions=["DB", "WR"])])
    league = dict(STANDARD) | {"idp_tkl": 1.0, "idp_int": 4.0}
    board = season_baselines(rows, ScoringSettings(raw=league))
    assert board.baselines[0].points == pytest.approx(60.0)
    assert board.baselines[0].position is WR
    assert board.rules_not_applied == {}


# 50 catches (0), 600 yards (60); as a defender 5 interceptions (10), one fumble
# recovery (2) and one forced fumble (1): Sleeper's total is 73.
OFFENSE = {"rec": 50.0, "rec_yd": 600.0}
AS_DEFENDER = {"idp_int": 5.0, "idp_fum_rec": 1.0, "idp_ff": 1.0}
TWO_WAY = OFFENSE | AS_DEFENDER | {"pts_std": 73.0}


def two_way_row(position: str | None, stats: dict[str, float], **extra: Any) -> SleeperStatRow:
    positions = ["DB", position] if position else ["DB"]
    return parsed([raw_row("1", "DB", stats, fantasy_positions=positions, **extra)])[0]


@pytest.mark.parametrize("position", ["QB", "RB", "WR", "TE", "K"])
@pytest.mark.parametrize("week", [None, 3])
def test_a_two_way_players_projection_leaves_out_his_pay_as_a_defender(
    position: str, week: int | None
) -> None:
    one = two_way_row(position, TWO_WAY, week=week)
    assert league_points(one, dict(STANDARD)) == pytest.approx(60.0)
    assert league_points(one, dict(STANDARD) | {"rec": 1.0}) == pytest.approx(110.0)
    if week is None:
        for rec, points in ((0.0, 60.0), (1.0, 110.0)):
            board = season_baselines([one], ScoringSettings(points_per_reception=rec))
            assert board.baselines[0].points == pytest.approx(points)


@pytest.mark.parametrize(
    ("position", "stats", "category"),
    [
        ("WR", OFFENSE | {"pts_std": 73.0}, "proj"),  # no defender stats to take off
        ("DEF", TWO_WAY, "proj"),
        (None, TWO_WAY, "proj"),  # no lineup position
        ("WR", TWO_WAY, "stat"),  # results
    ],
)
def test_other_rows_keep_sleepers_total(
    position: str | None, stats: dict[str, float], category: str
) -> None:
    one = two_way_row(position, stats, category=category)
    assert league_points(one, dict(STANDARD)) == pytest.approx(73.0)
    board = season_baselines([one], ScoringSettings())
    assert board.baselines[0].points == pytest.approx(73.0)


def test_the_standard_check_compares_sleepers_own_total() -> None:
    # The table explains his offense only, so the check sees the whole of the 13.
    assert standard_check([two_way_row("WR", TWO_WAY)]).worst == pytest.approx(13.0)


def test_long_field_goals_paid_by_the_split_keys_are_paid_at_the_50_to_59_rate() -> None:
    # Projections count every field goal of 50 yards and more under one key.
    projected = with_standard_points({"xpm": 40.0, "fgm_40_49": 9.0, "fgm_50p": 6.0})
    assert projected["pts_std"] == 40.0 + 36.0 + 30.0
    rows = parsed([raw_row("9", "K", projected, name=("Long", "Kicker"))])
    split = {key: pays for key, pays in STANDARD.items() if key != "fgm_50p"}
    same = split | {"fgm_50_59": 5.0, "fgm_60p": 5.0}
    board = season_baselines(rows, ScoringSettings(raw=same))
    assert board.baselines[0].points == pytest.approx(106.0)  # not 106 - 30
    assert board.rules_not_applied == {}
    assert "fgm_50p" in board.standard_stats_unpaid
    # A league that pays more from 60 yards: counted at the 50-to-59 rate, and the
    # 60-yard rule is named as not applied.
    richer = split | {"fgm_50_59": 6.0, "fgm_60p": 8.0}
    board = season_baselines(rows, ScoringSettings(raw=richer))
    assert board.baselines[0].points == pytest.approx(106.0 + 6.0)
    assert board.rules_not_applied == {"fgm_60p": 8.0}
    # A league that lists the one key is paid by it, whatever else it lists.
    both = dict(STANDARD) | {"fgm_50p": 7.0, "fgm_50_59": 100.0}
    assert points_by_name(rows, ScoringSettings(raw=both)) == {"Long Kicker": 106.0 + 12.0}
    # A row that has the split counts (a results payload) is paid by them, once.
    results = projected | {"fgm_50_59": 5.0, "fgm_60p": 1.0}
    rows = parsed([raw_row("9", "K", results, name=("Long", "Kicker"), category="stat")])
    assert points_by_name(rows, ScoringSettings(raw=richer)) == {
        "Long Kicker": pytest.approx(106.0 - 30.0 + 5 * 6.0 + 8.0)
    }
    # No split in the league either: long kicks pay nothing there.
    assert points_by_name(rows, ScoringSettings(raw=split)) == {"Long Kicker": 76.0}


def test_a_stat_the_league_does_not_list_pays_nothing() -> None:
    # This league's table has no kicking or defense in it and no fumbles.
    bare = {"pass_yd": 0.04, "pass_td": 4.0, "pass_int": -1.0, "rush_yd": 0.1, "rec_yd": 0.1}
    board = season_baselines(parsed(), ScoringSettings(raw=bare))
    points = {one.name: one.points for one in board.baselines}
    assert points["Wide Catcher"] == pytest.approx(100.0)  # yards only
    assert points["Pocket Passer"] == pytest.approx(300.0)
    assert points["Anytown Aces"] == pytest.approx(0.0)
    assert set(board.standard_stats_unpaid) == set(STANDARD) - set(bare)
    assert "rec_td" in board.standard_stats_unpaid


def test_a_league_rule_no_projection_has_a_stat_for_is_named_not_guessed() -> None:
    league = dict(STANDARD) | {
        "rec": 1.0,
        "bonus_rec_yd_100": 3.0,  # per 100-yard game: season projections have no such count
        "pts_allow_0": 5.0,  # differs from standard, and defenses carry no such stat
        "pass_sack": -1.0,
        "rush_att": 0.0,  # pays nothing, as in standard: nothing to say
        "pts_ppr": 2.0,  # a total, not a stat: never applied
    }
    board = season_baselines(parsed(), ScoringSettings(raw=league))
    assert board.rules_not_applied == {
        "bonus_rec_yd_100": 3.0,
        "pass_sack": -1.0,
        "pts_allow_0": 5.0,
    }
    assert board.standard_stats_unpaid == ()
    points = {one.name: one.points for one in board.baselines}
    assert points["Wide Catcher"] == pytest.approx(146.0 + 80.0)
    assert points["Anytown Aces"] == 80.0


def test_numbers_that_are_not_numbers_in_a_league_table_are_ignored() -> None:
    table = league_table(ScoringSettings(raw={"rec": 1.0, "rec_yd": float("inf")}))
    assert table == {"rec": 1.0}


# ---------------------------------------------------------------------------- board


def test_the_board_lists_the_projected_best_first_and_says_where_it_is_from() -> None:
    board = season_baselines(parsed(), ScoringSettings(points_per_reception=1.0))
    assert [one.name for one in board.baselines] == [
        "Pocket Passer", "Wide Catcher", "Tight End", "Anytown Aces"
    ]  # fmt: skip
    assert [one.position for one in board.baselines] == [QB, WR, TE, DEF]
    assert board.baselines[1].player_id == "sleeper:11"
    assert (board.season, board.source, board.rows) == ("2027", "madeup", 5)
    assert board.without_projection == 1
    assert board.as_of is not None
    assert board.as_of.isoformat() == "2027-01-15T08:00:00+00:00"
    assert (board.left_out, board.rules_not_applied) == ({}, {})


def test_rows_that_cannot_be_baselines_are_counted() -> None:
    rows = [
        *ROWS,
        raw_row("11", "WR", CATCHER, name=("Wide", "Again")),
        raw_row("15", "RB", {"pts_std": MAX_POINTS * 2}),
        raw_row("16", "RB", {"pts_std": 1.0, "rush_yd": 1e12}),
        {"player_id": "17", "stats": {"pts_std": 50.0}},
    ]
    board = season_baselines(parsed(rows), ScoringSettings(raw={"rush_yd": 0.2}))
    assert board.left_out == {"listed twice": 1, "points out of range": 2}
    nameless = next(one for one in board.baselines if one.player_id == "sleeper:17")
    assert (nameless.name, nameless.position) == ("17", None)
    assert [one.name for one in board.baselines].count("Wide Catcher") == 1


def test_an_empty_payload_is_an_empty_board() -> None:
    board = season_baselines([], ScoringSettings())
    assert (board.baselines, board.rows, board.season, board.source, board.as_of) == (
        (), 0, None, None, None
    )  # fmt: skip


def test_weekly_rows_are_not_a_seasons() -> None:
    weekly = parsed([raw_row("1", "QB", PASSER, week=1)])
    with pytest.raises(ValueError, match="weekly"):
        season_baselines(weekly, ScoringSettings())


def test_a_payload_far_too_long_is_refused() -> None:
    one = row({})
    with pytest.raises(ValueError, match="more than"):
        season_baselines([one] * (MAX_ROWS + 1), ScoringSettings())


def test_a_date_that_is_no_date_is_left_out() -> None:
    rows = parsed([raw_row("1", "QB", PASSER, updated_at=10**30)])
    assert season_baselines(rows, ScoringSettings()).as_of is None


# ---------------------------------------------------------------------------- check


def test_the_standard_table_is_checked_against_sleepers_own_totals() -> None:
    off = CATCHER | {"pts_std": CATCHER["pts_std"] + 6.0}  # as if a rule had changed
    kicker = with_standard_points({"xpm": 40.0, "fgm_40_49": 9.0, "fgm_50p": 5.0, "xpmiss": 2.0})
    rows = parsed(
        [
            *ROWS,
            raw_row("21", "WR", off),
            raw_row("22", "K", kicker),
            raw_row("23", "LB", {"pts_std": 80.0, "idp_tkl": 100.0}),
        ]
    )
    check = standard_check(rows)
    # The linebacker and the unprojected back are not counted.
    assert (check.rows, check.exact) == (6, 5)
    assert check.by_position == {QB: (1, 1), WR: (2, 1), TE: (1, 1), K: (1, 1), DEF: (1, 1)}
    assert check.worst == pytest.approx(6.0)
    assert check.share == pytest.approx(5 / 6)
    assert standard_check([]).share == 0.0
    # A real season's defense total does not add up from its row: not counted.
    season = raw_row("BBB", "DEF", DEFENSE | {"pts_std": 150.0}, category="stat")
    assert standard_check(parsed([season])).rows == 0


# --------------------------------------------------------------------------- client


def serve_projections(fake: FakeSleeperAPI, payload: Any, status: int = 200) -> list[httpx.URL]:
    seen: list[httpx.URL] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        if payload is None:
            return httpx.Response(status, content=b"null")  # Sleeper's "not found"
        return httpx.Response(status, json=payload)

    fake.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        side_effect=answer
    )
    return seen


async def test_the_client_asks_sleepers_app_endpoint_for_a_season(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    seen = serve_projections(fake_sleeper, ROWS)
    rows = await sleeper_client.get_season_projections("2027")
    assert [one.player_id for one in rows] == ["11", "12", "13", "AAA", "14"]
    (url,) = seen
    assert (url.host, url.path) == ("api.sleeper.com", "/projections/nfl/2027")
    assert url.params.get_list("position[]") == ["QB", "RB", "WR", "TE", "K", "DEF"]
    assert url.params["season_type"] == "regular"
    assert fake_sleeper.calls == []  # nothing went to the published API

    await sleeper_client.get_season_projections("2027", positions=["K"])
    assert seen[-1].params.get_list("position[]") == ["K"]


@pytest.mark.parametrize("season", ["27", "2027/../x", "", "20270"])
async def test_the_client_refuses_a_season_that_is_not_a_year(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient, season: str
) -> None:
    seen = serve_projections(fake_sleeper, ROWS)
    with pytest.raises(ValueError, match="not a season"):
        await sleeper_client.get_season_projections(season)
    assert seen == []


@pytest.mark.parametrize("positions", [[], ["LB"], ["QB", "x&y=1"]])
async def test_the_client_refuses_positions_it_does_not_know(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient, positions: list[str]
) -> None:
    seen = serve_projections(fake_sleeper, ROWS)
    with pytest.raises(ValueError, match="positions must be"):
        await sleeper_client.get_season_projections("2027", positions=positions)
    assert seen == []


async def test_the_payload_is_parsed_and_checked_off_the_event_loop(
    fake_sleeper: FakeSleeperAPI,
    sleeper_client: SleeperClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The real payload is 3 MB and thousands of rows: tens of milliseconds that every
    # live draft would wait for if it were done on the loop.
    serve_projections(fake_sleeper, ROWS)
    here = threading.current_thread()
    where: dict[str, threading.Thread] = {}
    read_json, check = httpx.Response.json, client_module._parse_list

    def reading(response: httpx.Response, **kwargs: Any) -> Any:
        if response.url.host == "api.sleeper.com":
            where["json"] = threading.current_thread()
        return read_json(response, **kwargs)

    def checking(*args: Any, **kwargs: Any) -> Any:
        where["rows"] = threading.current_thread()
        return check(*args, **kwargs)

    monkeypatch.setattr(httpx.Response, "json", reading)
    monkeypatch.setattr(client_module, "_parse_list", checking)
    assert len(await sleeper_client.get_season_projections("2027")) == 5
    assert set(where) == {"json", "rows"}
    assert here not in where.values()
    # The published API's small answers are parsed where they arrive.
    fake_sleeper.load_scenario("league_snake_3rr")
    where.clear()
    assert await sleeper_client.get_draft(load_sleeper("league_snake_3rr", "draft")["draft_id"])
    assert where == {}


async def test_a_payload_of_another_shape_is_an_adapter_error(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    serve_projections(fake_sleeper, {"error": "moved"})
    with pytest.raises(UnexpectedPayloadError, match="projections"):
        await sleeper_client.get_season_projections("2027")


async def test_a_payload_far_too_large_is_refused_before_it_is_parsed(
    fake_sleeper: FakeSleeperAPI,
    sleeper_client: SleeperClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    serve_projections(fake_sleeper, ROWS)
    monkeypatch.setattr(client_module, "MAX_PROJECTION_BYTES", 200)
    with pytest.raises(UnexpectedPayloadError, match=r"is \d+ bytes"):
        await sleeper_client.get_season_projections("2027")
    monkeypatch.undo()
    monkeypatch.setattr(client_module, "MAX_ROWS", 4)
    with pytest.raises(UnexpectedPayloadError, match="5 projection rows"):
        await sleeper_client.get_season_projections("2027")
    # The published API's calls have no such cap.
    fake_sleeper.load_scenario("league_snake_3rr")
    monkeypatch.setattr(client_module, "MAX_PROJECTION_BYTES", 1)
    assert await sleeper_client.get_draft(load_sleeper("league_snake_3rr", "draft")["draft_id"])


async def test_no_projections_for_a_season_is_not_found(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    serve_projections(fake_sleeper, None)
    with pytest.raises(NotFoundError):
        await sleeper_client.get_season_projections("2031")


# ------------------------------------------------------------------------------ cli

LEAGUE_ID = "1180000000000000001"


def test_the_command_prints_a_leagues_board(
    fake_sleeper: FakeSleeperAPI, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    serve_projections(fake_sleeper, ROWS)
    saved = tmp_path / "raw" / "projections.json"
    args = ["sleeper", "projections", "2027", "--league", LEAGUE_ID, "--save", str(saved)]
    assert cli.main(args) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == (
        f"season 2027 projections from madeup (updated 2027-01-15), scored for league {LEAGUE_ID}"
    )
    assert out[1] == "4 players projected of 5 listed"
    assert out[2] == (
        "standard scoring check: 4 of 4 rows add up to Sleeper's own points (largest gap 0.0)"
    )
    # The made-up league takes 2 per interception (not 1), pays 1 per catch and half a
    # point more per tight end catch, and its table lists no kicking or defense.
    assert out[3].startswith("standard stats this league's table does not list")
    assert "sack" in out[3]
    assert out[5:] == [
        "   1  QB1      290.0  Pocket Passer",
        "   2  WR1      226.0  Wide Catcher",
        "   3  TE1      190.0  Tight End",
        "   4  DEF1       0.0  Anytown Aces",
    ]
    assert json.loads(saved.read_text()) == ROWS

    # The saved payload gives the same board without asking Sleeper for it again.
    again = ["sleeper", "projections", "2027", "--from-file", str(saved), "--scoring", "std"]
    assert cli.main([*again, "--top", "1"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "   1  QB1      300.0  Pocket Passer"
    assert cli.main([*again, "--json"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    board = json.loads(captured.out)
    assert board["baselines"][0] == {
        "playerId": "sleeper:12", "name": "Pocket Passer", "position": "QB", "points": 300.0,
        "nflTeam": None,  # "AAA" is no NFL team
        "injury": None,
    }  # fmt: skip
    assert board["withoutProjection"] == 1


def test_the_command_says_when_a_file_is_for_another_season(
    fake_sleeper: FakeSleeperAPI, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    file = tmp_path / "p.json"
    file.write_text(json.dumps(ROWS))
    assert cli.main(["sleeper", "projections", "2026", "--from-file", str(file)]) == 0
    captured = capsys.readouterr()
    assert captured.err == "note: asked for 2026, but these projections are for 2027\n"
    assert captured.out.startswith("season 2027 projections")


def test_the_command_names_league_rules_it_could_not_apply(
    fake_sleeper: FakeSleeperAPI, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    league = fake_sleeper.responses[f"/league/{LEAGUE_ID}"]
    league["scoring_settings"] = dict(STANDARD) | {"bonus_rec_yd_100": 3.0}
    serve_projections(fake_sleeper, [*ROWS, raw_row("11", "WR", CATCHER)])
    assert cli.main(["sleeper", "projections", "2027", "--league", LEAGUE_ID]) == 0
    out = capsys.readouterr().out
    assert "league rules no projection has a stat for (not counted): bonus_rec_yd_100 3" in out
    assert "left out, listed twice: 1" in out


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ('{"not": "a list"}', "not a season projections payload (ValidationError)"),
        ("not json", "not a season projections payload"),
        (json.dumps([raw_row("1", "QB", PASSER, week=3)]), "weekly rows"),
    ],
)
def test_the_command_refuses_a_file_that_is_not_a_season_payload(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, payload: str, message: str
) -> None:
    file = tmp_path / "p.json"
    file.write_text(payload)
    with pytest.raises(SystemExit, match="not a season projections payload") as stopped:
        cli.main(["sleeper", "projections", "2027", "--from-file", str(file)])
    assert message in str(stopped.value)


def test_the_command_explains_what_went_wrong(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(SystemExit, match="--top must be"):
        cli.main(["sleeper", "projections", "2027", "--top", "0"])
    with pytest.raises(SystemExit, match="could not read or write the file"):
        cli.main(["sleeper", "projections", "2027", "--from-file", str(tmp_path / "none.json")])
    file = tmp_path / "p.json"
    file.write_text(json.dumps(ROWS))
    monkeypatch.setattr(sleeper_cli, "MAX_PROJECTION_FILE_BYTES", 10)
    with pytest.raises(SystemExit, match="too large"):
        cli.main(["sleeper", "projections", "2027", "--from-file", str(file)])
    monkeypatch.undo()
    with pytest.raises(SystemExit, match="no such league"):
        cli.main(["sleeper", "projections", "2027", "--from-file", str(file), "--league", "1"])
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.responses[f"/league/{LEAGUE_ID}"]["scoring_settings"] = {}
    with pytest.raises(SystemExit, match="no scoring table"):
        cli.main(
            ["sleeper", "projections", "2027", "--from-file", str(file), "--league", LEAGUE_ID]
        )
    serve_projections(fake_sleeper, {"error": "x"}, status=500)
    with pytest.raises(SystemExit, match="could not read from Sleeper"):
        cli.main(["sleeper", "projections", "2027"])
    with pytest.raises(SystemExit, match="not a season"):
        cli.main(["sleeper", "projections", "next"])


# ------------------------------------------------------------- through to the advice


async def test_baselines_from_sleeper_feed_the_pick_advice_for_a_sleeper_draft(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    """The keys line up end to end: the adapter's draft, the projections and the
    advice name players the same way."""
    fake_sleeper.load_scenario("league_snake_3rr")
    picks = load_sleeper("league_snake_3rr", "picks")
    source = SleeperDraftSource(
        sleeper_client, load_sleeper("league_snake_3rr", "draft")["draft_id"]
    )
    context = await source.load_context()
    engine = DraftEngine(context)
    for pick in await source.fetch_picks(context):
        engine.apply(PickMade(pick=pick))

    cycle = ["RB", "WR", "QB", "TE", "WR", "RB"]
    drafted = {pick["player_id"]: pick["metadata"]["position"] for pick in picks}
    payload = []
    for n in range(120):
        player_id = str(5000 + n)
        position = drafted.get(player_id, cycle[n % len(cycle)])
        stats = with_standard_points({"rec": 60.0 - n / 4, "rec_yd": 1200.0 - 8 * n})
        payload.append(raw_row(player_id, position, stats, name=("Player", player_id)))
    serve_projections(fake_sleeper, payload)
    board = season_baselines(await sleeper_client.get_season_projections("2027"), context.scoring)

    on_the_clock = engine.snapshot().on_the_clock
    assert on_the_clock is not None
    result = advise_draft(engine, on_the_clock.manager_id, board.baselines)
    assert result.roster_without_projection == ()  # every teammate was found by his key
    taken = engine.taken_player_keys()
    assert len(taken) == len(picks)
    options = result.advice.options
    assert options
    assert all(option.player_id not in taken for option in options)
    assert result.advice.candidates == sum(one.player_id not in taken for one in board.baselines)
    assert 80 < result.advice.candidates < 120
    # The league pays a point per catch: the best player left is worth his catches too.
    best_left = max(
        (one for one in board.baselines if one.player_id not in taken), key=lambda one: one.points
    )
    row_of = {f"sleeper:{one['player_id']}": one for one in payload}
    stats = row_of[best_left.player_id]["stats"]
    assert best_left.points == pytest.approx(stats["pts_std"] + stats["rec"])


def test_a_baseline_carries_the_players_nfl_team_when_it_is_a_real_one() -> None:
    def on(player_id: str, team: str | None) -> dict[str, Any]:
        one = raw_row(player_id, "WR", CATCHER, name=("Player", player_id))
        one["player"]["team"] = team
        return one

    rows = parsed([on("1", "KC"), on("2", "jac"), on("3", "<b>X"), on("4", None)])
    rows.append(parsed([raw_row("5", "WR", CATCHER) | {"player": None}])[0])
    teams = {
        one.player_id: one.nfl_team for one in season_baselines(rows, ScoringSettings()).baselines
    }
    assert teams == {
        "sleeper:1": "KC",
        "sleeper:2": "JAX",  # an old code, mapped
        "sleeper:3": None,  # not a team: never shown as it came
        "sleeper:4": None,
        "sleeper:5": None,
    }


@pytest.mark.parametrize(
    ("season", "positions", "message"),
    [
        ("2015", [], "positions"),
        ("2015", ["LB"], "positions"),
        ("2015", ["QB", "x&y=1"], "positions"),
        ("15", ["QB"], "not a season"),
        ("2015/../x", ["QB"], "not a season"),
    ],
)
async def test_season_stats_refuse_odd_seasons_and_positions(
    fake_sleeper: FakeSleeperAPI,
    sleeper_client: SleeperClient,
    season: str,
    positions: list[str],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        await sleeper_client.get_raw_season_stats(season, positions)
    assert fake_sleeper.calls == []


def test_a_baseline_carries_the_injury_status_and_the_sheet_lists_it() -> None:
    from ontheclock.domain.enums import Position
    from ontheclock.sessions.sheet import sheet_board

    sick = raw_row("21", "QB", PASSER, name=("Hurt", "Passer"))
    sick["player"]["injury_status"] = "  IR "
    blank = raw_row("22", "QB", PASSER, name=("Well", "Passer"))
    blank["player"]["injury_status"] = "  "
    odd = raw_row("23", "QB", PASSER, name=("Odd", "Passer"))
    odd["player"]["injury_status"] = ["IR"]  # not text: ignored, not a crash
    board = season_baselines(parsed([sick, blank, odd]), ScoringSettings())
    status = {one.player_id: one.injury for one in board.baselines}
    assert status == {"sleeper:21": "IR", "sleeper:22": None, "sleeper:23": None}
    assert [one.unavailable for one in board.baselines if one.player_id == "sleeper:21"] == [True]
    listed = sheet_board(board.baselines, {}, {Position.QB: 0.0}, set())
    assert {p.player_id: p.injury for p in listed} == status
