"""Finding a player past the first rows of an auction's sheet (#1683)."""

from __future__ import annotations

from collections.abc import Callable

from ontheclock.practice.drafts import search_form
from ontheclock.recommend.auction import advise_auction
from tests.unit.test_recommend_auction import ADP, BASELINES, auction, sold


def typed(name: str) -> Callable[[str], bool]:
    wanted = search_form(name)
    return lambda other: wanted in search_form(other)


def test_a_player_past_the_list_is_found_and_a_sold_one_is_not() -> None:
    engine = sold(auction(), ("q1", "m1", 30))
    sheet, *_ = advise_auction(engine, "m1", BASELINES, adp=ADP, options=2)
    assert len(sheet.options) == 2
    assert sheet.unlisted
    last = sheet.unlisted[-1]
    assert sheet.named(typed(last.name), 8) == (last,)
    assert sheet.named(typed("q1"), 8) == ()
    assert [row.name for row in sheet.named(typed("w"), 2)] == [
        row.name for row in (*sheet.options, *sheet.unlisted) if "w" in row.name.lower()
    ][:2]
