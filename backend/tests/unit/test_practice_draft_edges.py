"""Practice drafts: where players the ADP table lacks sit, the slot a pack without
one starts from, and the order kept players are listed in."""

from __future__ import annotations

from ontheclock.domain.models import Keeper
from ontheclock.practice.league import PracticeSettings
from tests.factories import make_context
from tests.unit.test_practice import SETTINGS, drafts
from tests.unit.test_practice_auction import _kickers


async def test_extra_players_follow_the_table_in_the_order_given() -> None:
    draft = await drafts().create(SETTINGS, owner=None, client="c")
    table = [p for p, _ in draft._pool]
    expected = {p.platform_id: at for p, at in draft._pool}
    draft._extra_given = tuple(_kickers(3))

    draft._set_pool(table, expected)

    last = draft._pool[-3:]
    assert [p.platform_id for p, _ in last] == ["x00", "x01", "x02"]
    at = [a for _, a in draft._pool]
    assert at == sorted(at)
    assert max(expected.values()) < last[0][1] < last[1][1] < last[2][1]


async def test_picks_carried_on_without_a_slot_are_for_the_first_team() -> None:
    draft = await drafts().from_picks(
        PracticeSettings(teams=4, bench=6), [], seed=1, owner=None, client="c"
    )

    assert (await draft.view()).slot == 1


async def test_kept_players_are_listed_by_round_then_those_that_cost_none() -> None:
    held = drafts()
    ids = [p.platform_id for p, _ in (await held.create(SETTINGS, owner=None, client="c"))._pool]
    context = make_context(
        keepers=(
            Keeper(manager_id="m1", player_platform_id=ids[0]),
            Keeper(manager_id="m2", player_platform_id=ids[1], round=3),
            Keeper(manager_id="m3", player_platform_id=ids[2], round=1),
            Keeper(manager_id="m4", player_platform_id="nobody-we-know", round=2),
        )
    )

    kept = await held._kept_players(context)

    assert [(manager, player.platform_id, rnd) for manager, player, rnd in kept] == [
        ("m3", ids[2], 1),
        ("m2", ids[1], 3),
        ("m1", ids[0], None),
    ]
