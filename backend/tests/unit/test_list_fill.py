"""Players the ADP table lacks, added from the draft room's own list.

A mock held in December for next season stands in last season's ADP table, which has
none of next season's rookies. The room's list (the platform's current draft order)
does, so they are given a place on the table's scale instead of being left off the
board: from the quantile map to the table, through the live report, to the reader that
builds the list from Sleeper's payload.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from ontheclock.adapters.sleeper.projections import (
    SleeperStatPlayer,
    SleeperStatRow,
    listed_places,
    listed_players,
)
from ontheclock.domain import Position
from ontheclock.domain.events import PickMade
from ontheclock.engine import DraftEngine
from ontheclock.prediction.adp import (
    FILL_MAX_PLACE,
    FILL_MIN_COVERED,
    FILL_MIN_OF_POSITION,
    FILL_MIN_SHARED,
    AdpEntry,
    AdpTable,
    ListedPlayer,
    RoomList,
    fill_from_list,
)
from ontheclock.prediction.live import REFRESH_SAME_SEASON, REFRESH_STAND_IN, LivePredictor
from ontheclock.prediction.universe import Universe
from tests.factories import make_context, make_pick, make_player
from tests.prediction_helpers import follower, make_table, position_of
from tests.unit.test_presence import two_ways
from tests.unit.test_room_list import LINEUP_LIST, FakePlatform, _reader, _sleeper

PLAYERS = 40


def table_players(size: int = PLAYERS, *, scale: float = 2.0) -> list[ListedPlayer]:
    """The table's players on a list at ``scale`` times their ADP (another scale, the
    same order)."""
    return [
        ListedPlayer(f"p{i:03d}", (i + 1) * scale, f"Player {i}", position_of(f"p{i:03d}"))
        for i in range(size)
    ]


def rookie(
    place: float, player_id: str = "r1", position: Position | None = Position.RB
) -> ListedPlayer:
    return ListedPlayer(player_id, place, "A Rookie", position, "CHI")


def entry(table: AdpTable, player_id: str) -> AdpEntry:
    return next(e for e in table.entries if e.player_id == player_id)


# --------------------------------------------------------------- the quantile map


def test_a_missing_player_gets_the_table_adp_at_his_place_on_the_list() -> None:
    table = make_table()
    filled = fill_from_list(table, [*table_players(), rookie(11.0)])
    added = entry(filled, "r1")
    # Place 11 on a list at twice the table's scale sits halfway between p004 (place
    # 10, ADP 5) and p005 (place 12, ADP 6).
    assert added.adp == pytest.approx(5.5)
    assert (added.name, added.position, added.nfl_team) == ("A Rookie", Position.RB, "CHI")
    assert added.sd == pytest.approx(3.0)  # the neighbours' spread
    assert added.drafted_share == 1.0
    # Everyone the table knows is exactly as it was, and the order stays by ADP.
    assert [e for e in filled.entries if e.player_id != "r1"] == list(table.entries)
    assert [e.adp for e in filled.entries] == sorted(e.adp for e in filled.entries)
    assert (filled.key, filled.drafts) == (table.key, table.drafts)
    Universe.from_adp(filled)  # a valid universe


def test_the_map_follows_the_order_not_the_scale_of_the_list() -> None:
    """Only ranks are compared: a list on a squashed, uneven scale gives the same ADP
    for a player between the same two neighbours."""
    table = make_table()
    uneven = [
        ListedPlayer(p.player_id, math.sqrt(p.place), p.name, p.position)
        for p in table_players(scale=1.0)
    ]
    between = (math.sqrt(5.0) + math.sqrt(6.0)) / 2
    filled = fill_from_list(table, [*uneven, rookie(between)])
    assert 5.0 < entry(filled, "r1").adp < 6.0


def test_the_spread_scale_widens_an_added_players_spread() -> None:
    table = make_table()
    wide = fill_from_list(table, [*table_players(), rookie(11.0)], sd_scale=2.0)
    assert entry(wide, "r1").sd == pytest.approx(6.0)


@pytest.mark.parametrize(
    "player",
    [
        rookie(11.0, position=None),  # no position: nothing to predict him as
        rookie(11.0, position=Position.LB),  # the models know no defensive players
        rookie(PLAYERS * 2 + 1.0),  # deeper than any player both share
        rookie(FILL_MAX_PLACE + 1.0),  # filler places
        rookie(0.0),
        rookie(-4.0),
        rookie(math.inf),
        rookie(math.nan),
    ],
)
def test_players_that_cannot_be_placed_are_not_added(player: ListedPlayer) -> None:
    table = make_table()
    assert fill_from_list(table, [*table_players(), player]) is table


def test_too_few_shared_players_add_nobody() -> None:
    table = make_table()
    few = table_players(FILL_MIN_SHARED - 1)
    assert fill_from_list(table, [*few, rookie(3.0)]) is table
    enough = table_players(FILL_MIN_SHARED)
    assert fill_from_list(table, [*enough, rookie(3.0)]) is not table


def test_shared_players_past_the_deepest_place_read_are_not_used_for_the_map() -> None:
    """A table player at a filler place on the list must not stretch the map."""
    table = make_table()
    listed = table_players()
    listed[-1] = ListedPlayer(listed[-1].player_id, 700.0, "", listed[-1].position)
    filled = fill_from_list(table, [*listed, rookie(11.0)])
    assert entry(filled, "r1").adp == pytest.approx(5.5)


def test_a_player_listed_twice_is_added_once_and_nobody_twice() -> None:
    table = make_table()
    filled = fill_from_list(table, [*table_players(), rookie(11.0), rookie(13.0)])
    assert [e.player_id for e in filled.entries].count("r1") == 1
    assert len({e.player_id for e in filled.entries}) == len(filled.entries) == PLAYERS + 1


def test_the_first_and_last_shared_places_bound_the_map() -> None:
    table = make_table()
    filled = fill_from_list(
        table, [*table_players(), rookie(0.5, "early"), rookie(PLAYERS * 2.0, "last")]
    )
    assert entry(filled, "early").adp == pytest.approx(1.0)
    assert entry(filled, "last").adp == pytest.approx(float(PLAYERS))


def test_many_missing_players_keep_the_order_of_the_list() -> None:
    table = make_table()
    rookies = [rookie(3.0 + 7 * k, f"r{k}") for k in range(10)]
    filled = fill_from_list(table, [*table_players(), *reversed(rookies)])
    order = [e.player_id for e in filled.entries if e.player_id.startswith("r")]
    assert order == [f"r{k}" for k in range(10)]


# --------------------------------------------------------------- the room's list


def test_a_room_list_reads_as_the_places_of_its_players() -> None:
    listed = RoomList([rookie(4.0), *table_players(3)])
    assert dict(listed) == {"r1": 4.0, "p000": 2.0, "p001": 4.0, "p002": 6.0}
    assert len(listed) == 4
    assert "r1" in listed
    assert "x" not in listed
    assert listed.players[0].name == "A Rookie"
    assert repr(listed) == "RoomList(4 players)"
    # The universe takes it like any mapping of places.
    universe = Universe.from_adp(make_table(4)).with_list(listed)
    assert universe.list_order is not None


def test_sleepers_rows_give_the_players_with_their_places() -> None:
    rows = [
        SleeperStatRow(
            player_id="11",
            stats={"adp_ppr": 12.5},
            player=SleeperStatPlayer(first_name="New", last_name="Guy", position="WR", team="kc"),
        ),
        SleeperStatRow(player_id="12", stats={"adp_ppr": 999.0}),  # nobody drafts him
        SleeperStatRow(player_id="13", stats={"adp_ppr": 3.0}),  # no player block
        SleeperStatRow(player_id="11", stats={"adp_ppr": 1.0}),  # the same player again
    ]
    players = listed_players(rows, "adp_ppr")
    assert players == [
        ListedPlayer("11", 12.5, "New Guy", Position.WR, "KC"),
        ListedPlayer("13", 3.0, "13", None, None),
    ]
    assert {p.player_id for p in players} == set(listed_places(rows, "adp_ppr"))


async def test_the_sleeper_reader_gives_a_list_that_names_its_players() -> None:
    rows = [
        SleeperStatRow(
            player_id=f"p{n:03d}",
            stats={"adp_ppr": n + 1.0, "adp_std": n + 1.0},
            player=SleeperStatPlayer(position="RB", last_name=f"N{n}"),
        )
        for n in range(80)
    ]
    listed = await _reader(FakePlatform(s2027=rows))(_sleeper())
    assert isinstance(listed, RoomList)
    assert len(listed.players) == 80
    assert listed.players[0].position is Position.RB


# ------------------------------------------------------------- the live report


def _engine(*taken: str) -> DraftEngine:
    context = make_context(teams=4, rounds=6, lineup=LINEUP_LIST)
    engine = DraftEngine(context)
    for n, pid in enumerate(taken, start=1):
        position = Position.RB if pid.startswith("r") else position_of(pid)
        engine.apply(PickMade(pick=make_pick(context, n, make_player(pid, position))))
    return engine


def _predictor() -> LivePredictor:
    return LivePredictor(two_ways(), make_table(), runs=300, team_range=None)


def test_a_rookie_on_the_list_is_on_the_board_and_his_pick_is_known() -> None:
    listed = RoomList([*table_players(), rookie(3.0)])
    engine = _engine("p000")
    plain = _predictor().predict(engine, "m1", rng=np.random.default_rng(2))
    filled = _predictor().predict(engine, "m1", rng=np.random.default_rng(2), room_list=listed)
    assert "r1" not in {p.player_id for p in plain.players}
    odds = {p.player_id: p for p in filled.players}
    assert odds["r1"].position is Position.RB
    assert odds["r1"].adp == 1.0  # 12-team ADP 1.5 is pick 1 of a 4-team draft
    assert odds["r1"].p_next < 0.5  # an early player is not expected to last
    assert (plain.players_from_list, filled.players_from_list) == (0, 1)
    # Once he is taken, the pick counts as a known player's.
    taken = _engine("p000", "r1")
    before = _predictor().predict(taken, "m1", rng=np.random.default_rng(2))
    after = _predictor().predict(taken, "m1", rng=np.random.default_rng(2), room_list=listed)
    assert (before.unknown_players_drafted, after.unknown_players_drafted) == (1, 0)
    assert "r1" not in {p.player_id for p in after.players}


def test_a_list_that_adds_nobody_gives_the_same_report_as_a_plain_list() -> None:
    engine = _engine("p000", "p002")
    places = {p.player_id: p.place for p in table_players()}
    rng = np.random.default_rng
    plain = _predictor().predict(engine, "m1", rng=rng(5), room_list=places)
    listed = _predictor().predict(engine, "m1", rng=rng(5), room_list=RoomList(table_players()))
    assert listed == plain


def test_only_a_list_that_names_its_players_changes_the_table() -> None:
    live = _predictor()
    listed = RoomList([*table_players(), rookie(3.0)])
    assert live.table_for(listed) == live.table_for(listed)  # the same answer each time
    assert "r1" in {e.player_id for e in live.table_for(listed).entries}
    assert live.table_for({"r1": 3.0}) is live.adp  # a plain mapping names nobody
    assert live.table_for(None) is live.adp
    assert live.table_for(RoomList([])) is live.adp


def test_a_model_without_an_autopick_style_still_sees_the_rookie() -> None:
    listed = RoomList([*table_players(), rookie(3.0)])
    live = LivePredictor(follower(2.0), make_table(), runs=200, team_range=None)
    report = live.predict(_engine("p000"), "m1", rng=np.random.default_rng(1), room_list=listed)
    assert "r1" in {p.player_id for p in report.players}
    assert not report.room_list_used


# ------------------------------------------------------------ refreshing the board


def test_refresh_moves_the_known_players_to_the_lists_order() -> None:
    table = make_table()
    backwards = [
        ListedPlayer(f"p{i:03d}", float(PLAYERS - i), "", position_of(f"p{i:03d}"))
        for i in range(PLAYERS)
    ]
    whole = fill_from_list(table, backwards, refresh=1.0)
    assert [e.player_id for e in whole.entries] == [f"p{i:03d}" for i in reversed(range(PLAYERS))]
    # On the table's own scale: the first on the list gets the table's best ADP.
    assert [e.adp for e in whole.entries] == [e.adp for e in table.entries]
    assert all(e.sd == 3.0 for e in whole.entries)  # spreads stay
    half = fill_from_list(table, backwards, refresh=0.5)
    by_id = {e.player_id: e.adp for e in half.entries}
    assert by_id["p000"] == pytest.approx((1.0 + PLAYERS) / 2)
    assert by_id["p010"] == pytest.approx((11.0 + 30.0) / 2)
    # No refresh and nobody to add: the same table back.
    assert fill_from_list(table, backwards) is table


def test_refresh_leaves_players_the_list_does_not_place_where_they_were() -> None:
    table = make_table()
    listed = table_players(PLAYERS - 5, scale=1.0)[::-1]
    listed = [
        ListedPlayer(p.player_id, float(len(listed) - k), "", p.position)
        for k, p in enumerate(listed)
    ]
    refreshed = fill_from_list(table, listed, refresh=1.0)
    by_id = {e.player_id: e.adp for e in refreshed.entries}
    assert [by_id[f"p{i:03d}"] for i in range(PLAYERS - 5, PLAYERS)] == [
        36.0,
        37.0,
        38.0,
        39.0,
        40.0,
    ]


# ------------------------------------------------- players the list no longer places


DEEP = FILL_MIN_COVERED + 30


def _deep_table(**positions: Position) -> AdpTable:
    """A table longer than a list must be for its silence to count: running backs but
    for ``positions``."""
    table = make_table(DEEP)
    return table.model_copy(
        update={
            "entries": tuple(
                e.model_copy(update={"position": positions.get(e.player_id, Position.RB)})
                for e in table.entries
            )
        }
    )


def _listed(table: AdpTable, *unlisted: str) -> list[ListedPlayer]:
    """The table's players in its order, without ``unlisted``."""
    kept = [e for e in table.entries if e.player_id not in unlisted]
    return [ListedPlayer(e.player_id, float(n), "", e.position) for n, e in enumerate(kept, 1)]


def _order(table: AdpTable) -> list[str]:
    return [e.player_id for e in table.entries]


def test_an_unlisted_star_goes_behind_every_listed_player() -> None:
    table = _deep_table()
    moved = fill_from_list(table, _listed(table, "p000", "p050"), refresh=1.0)
    assert _order(moved)[-2:] == ["p000", "p050"]  # in the order they were in
    star, other = moved.entries[-2], moved.entries[-1]
    assert moved.entries[-3].adp < star.adp < other.adp
    assert (star.sd, star.drafted_share) == (3.0, 1.0)
    Universe.from_adp(moved)


def test_a_player_listed_past_the_deepest_place_read_counts_as_unlisted() -> None:
    table = _deep_table()
    listed = [*_listed(table, "p000"), ListedPlayer("p000", FILL_MAX_PLACE + 1, "", Position.RB)]
    assert _order(fill_from_list(table, listed, refresh=1.0))[-1] == "p000"


def test_unlisted_players_go_behind_an_added_player_too() -> None:
    table = _deep_table()
    listed = [*_listed(table, "p000"), rookie(float(DEEP - 1))]
    moved = fill_from_list(table, listed, refresh=1.0)
    assert _order(moved)[-1] == "p000"
    assert moved.entries[-1].adp > entry(moved, "r1").adp


def test_unlisted_players_stay_without_refresh_or_when_told_to() -> None:
    table = _deep_table()
    listed = _listed(table, "p000")
    assert fill_from_list(table, listed) is table
    stayed = fill_from_list(table, listed, refresh=1.0, unlisted_last=False)
    assert entry(stayed, "p000").adp == entry(table, "p000").adp


def test_a_short_list_says_nothing_about_who_it_leaves_out() -> None:
    table = _deep_table()
    listed = _listed(table, "p000")[: FILL_MIN_COVERED - 1]
    assert entry(fill_from_list(table, listed, refresh=1.0), "p000").adp == 1.0
    enough = _listed(table, "p000")[:FILL_MIN_COVERED]
    assert entry(fill_from_list(table, enough, refresh=1.0), "p000").adp > FILL_MIN_COVERED


@pytest.mark.parametrize("position", [Position.K, Position.DEF])
def test_a_list_with_hardly_any_of_a_sparse_position_leaves_them_alone(position: Position) -> None:
    ids = [f"p{i:03d}" for i in range(FILL_MIN_OF_POSITION + 1)]
    table = _deep_table(**dict.fromkeys(ids, position))
    hardly = ids[: FILL_MIN_OF_POSITION - 1]
    left = [pid for pid in ids if pid not in hardly]
    moved = fill_from_list(table, _listed(table, *left), refresh=1.0)
    assert entry(moved, left[0]).adp == entry(table, left[0]).adp
    # With enough of them listed, the ones left out move like anyone else.
    last = ids[FILL_MIN_OF_POSITION]
    moved = fill_from_list(table, _listed(table, last), refresh=1.0)
    assert _order(moved)[-1] == last


def test_the_live_table_moves_unlisted_players_only_for_a_stand_in() -> None:
    table = _deep_table()
    live = LivePredictor(two_ways(), table, runs=10, team_range=None)
    listed = RoomList(_listed(table, "p000"))
    assert live.table_for(listed, "2028").entries[-1].player_id == "p000"  # a stand-in
    own = live.table_for(listed, "2027")  # the table's own season
    assert entry(own, "p000").adp == 1.0


@pytest.mark.parametrize("bad", [-0.1, 1.1, math.nan])
def test_refresh_must_be_a_share(bad: float) -> None:
    with pytest.raises(ValueError, match="refresh"):
        fill_from_list(make_table(), table_players(), refresh=bad)


def _backwards_list() -> RoomList:
    return RoomList(
        ListedPlayer(f"p{i:03d}", float(PLAYERS - i), "", position_of(f"p{i:03d}"))
        for i in range(PLAYERS)
    )


@pytest.mark.parametrize(
    ("key", "refresh"), [("2026/std", REFRESH_STAND_IN), ("2027/std", REFRESH_SAME_SEASON)]
)
def test_a_stand_in_table_is_refreshed_more_than_the_seasons_own(key: str, refresh: float) -> None:
    live = LivePredictor(two_ways(), make_table(key=key), runs=200, team_range=None)
    listed = _backwards_list()
    table = live.table_for(listed, "2027")
    assert table == fill_from_list(live.adp, listed.players, refresh=refresh)
    assert REFRESH_STAND_IN > REFRESH_SAME_SEASON > 0
    # With no season to compare, the table is taken to be the season's own.
    unknown = live.table_for(listed)
    assert unknown == fill_from_list(live.adp, listed.players, refresh=REFRESH_SAME_SEASON)


def test_the_live_report_puts_a_stand_in_board_in_the_lists_order() -> None:
    engine = _engine("p000")
    assert engine.context.season == "2027"
    live = LivePredictor(two_ways(), make_table(key="2026/std"), runs=200, team_range=None)
    report = live.predict(engine, "m1", rng=np.random.default_rng(3), room_list=_backwards_list())
    # Players come best ADP first: the first on the list, last in last season's table.
    assert [p.player_id for p in report.players[:3]] == ["p039", "p038", "p037"]
    assert report.players_from_list == 0  # nobody added, only moved
