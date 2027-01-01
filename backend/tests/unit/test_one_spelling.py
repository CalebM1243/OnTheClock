"""One spelling for each player: the table of average picks comes from past drafts, whose
names lack a "Jr." or "III" that the room's list and the advice have."""

from __future__ import annotations

import pytest

from ontheclock.adapters.espn.players import PlayerResolver, SleeperIndex, catalog_from
from ontheclock.adapters.espn.rankings import room_places
from ontheclock.domain import Position
from ontheclock.practice.drafts import _as_advised, name_matches
from ontheclock.prediction.adp import FILL_MIN_SHARED, ListedPlayer, fill_from_list
from tests.factories import make_player
from tests.prediction_helpers import make_table, position_of
from tests.unit.test_espn_rankings import ranked


def listed(count: int) -> list[ListedPlayer]:
    return [
        ListedPlayer(f"p{i:03d}", (i + 1) * 2.0, f"Player {i} Jr.", position_of(f"p{i:03d}"))
        for i in range(count)
    ]


@pytest.mark.parametrize("count", [3, FILL_MIN_SHARED + 5])
def test_the_lists_spelling_is_taken_and_no_number_changes(count: int) -> None:
    table = make_table()
    filled = fill_from_list(table, listed(count))
    assert [e.name for e in filled.entries[:count]] == [f"Player {i} Jr." for i in range(count)]
    # A player only the table knows keeps its spelling.
    assert [e.name for e in filled.entries[count:]] == [e.name for e in table.entries[count:]]
    assert [e.model_dump(exclude={"name"}) for e in filled.entries] == [
        e.model_dump(exclude={"name"}) for e in table.entries
    ]


def test_a_list_without_a_name_keeps_the_tables() -> None:
    table = make_table()
    filled = fill_from_list(table, [ListedPlayer("p000", 1.0)])
    assert filled.entries == table.entries


def test_an_espn_list_is_spelled_as_the_advice_spells_it() -> None:
    players = ranked({4430807: {"PPR": 1}})
    matched = SleeperIndex.from_payload(
        {
            "9509": {
                "player_id": "9509",
                "full_name": "Bijan Robinson III",
                "position": "RB",
                "espn_id": 4430807,
            }
        }
    )
    resolver = PlayerResolver(matched, catalog_from(players))
    by_id = {p.player_id: p for p in room_places(players, resolver, "PPR", matched).players}
    assert by_id["9509"].name == "Bijan Robinson III"
    # Without Sleeper's list at hand, ESPN's spelling stays.
    plain = {p.player_id: p for p in room_places(players, resolver, "PPR").players}
    assert plain["9509"].name == "Bijan Robinson"


def test_the_practice_list_takes_the_advices_name() -> None:
    player = make_player("1", Position.RB).model_copy(update={"name": "James Cook"})
    advised = player.model_copy(update={"name": "James Cook III"})
    assert _as_advised(player, advised).name == "James Cook III"
    assert _as_advised(player, None) is player
    # An advice name that is only the id is no name.
    bare = player.model_copy(update={"name": player.platform_id})
    assert _as_advised(player, bare).name == "James Cook"


@pytest.mark.parametrize(
    ("typed", "name"),
    [
        ("etienne", "Travis Etienne Jr."),
        ("etienne jr", "Travis Etienne Jr."),
        ("james cook", "James Cook III"),
    ],
)
def test_the_search_still_finds_him(typed: str, name: str) -> None:
    assert name_matches(typed, name)
